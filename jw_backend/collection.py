"""Collector integration for the isolated backend. No legacy stage, log or snapshot writes."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

import collector
from location_policy import geographies

from . import backend as b
from .archive import Archive
from .details import Throttled
from .service import Paused, Unconfirmed

START = 'INSERT INTO jw_collection(day,due,routes) VALUES(?,cast(? AS INTEGER),?)'
# Cursor belongs to a different table, stable for the duration of this claim.
# Recovery after a lost RETURNING response must return the same cursor.
CLAIM_FIELDS = """day,source,route,token,attempts,expires,observed,
 (SELECT p.cursor FROM jw_cursor p WHERE p.day=jw_fetch.day AND p.source=jw_fetch.source) AS page_cursor"""
TAKE = """UPDATE jw_fetch SET token=?2, expires=unixepoch()+?3, attempts=attempts+1
WHERE day=?1 AND source=(
  SELECT source FROM jw_due WHERE day=?1 ORDER BY priority LIMIT 1
) RETURNING """ + CLAIM_FIELDS
OWNED = "SELECT " + CLAIM_FIELDS + """ FROM jw_fetch
WHERE token=? AND expires>unixepoch()"""
HEADS = """SELECT id,fp,state,
 EXISTS(SELECT 1 FROM jw_seen s WHERE s.day=?2 AND s.id=jw_item.id AND s.available=1) AS checked,
 coalesce(revision,'drop:'||fp,'closed') AS version
FROM jw_item WHERE id IN (SELECT value FROM json_each(?1))"""
WRITE = 'INSERT INTO jw_scan(token,payload,seen) VALUES(?,?,?)'
HOLD = """UPDATE jw_fetch SET code='HTTP_429',
cooldown=max(cast(?2 AS INTEGER),unixepoch()+900)
WHERE token=?1 AND expires>unixepoch() RETURNING cooldown"""
FINISH = """UPDATE jw_fetch SET token=NULL,expires=NULL,last_token=?1,outcome=?2,code=?3,
cooldown=CASE WHEN ?4!='' THEN max(cast(?4 AS INTEGER),unixepoch()+cast(?5 AS INTEGER)) END,
observed=cast(?6 AS INTEGER)
WHERE token=?1 AND expires>unixepoch() RETURNING source,outcome,code,observed,cooldown"""
ACK = """SELECT source,outcome,code,observed,cooldown FROM jw_fetch
WHERE day=? AND source=? AND last_token=?"""
SUMMARY = """SELECT s.source,s.status,s.retry_at,f.attempts,f.code,f.observed,f.expires
FROM jw_source s JOIN jw_fetch f USING(day,source) WHERE s.day=? ORDER BY f.priority"""


@dataclass(frozen=True)
class Route:
    mapping: dict
    markets: tuple
    tier: str
    adapter: str
    bucket: str

    @property
    def signature(self):
        value = [self.mapping, self.markets, self.adapter, self.bucket]
        return sha256(b.encode(value).encode()).hexdigest()


def registry(root=None):
    """Check all four maps against the authoritative routing before any request."""
    root = Path(root or collector.ROOT)

    def read(name):
        return json.loads((root / name).read_text(encoding='utf-8'))

    rules = read('job_watch_rules.json')
    excluded = set(rules['excluded_companies'])
    companies = read('companies_job_watch_v2.json')['companies']
    active = {r['company']: r for r in companies}
    if len(active) != len(companies):
        raise ValueError('duplicate active company')
    batches = read('job_watch_batches.json')['batches']
    routes = {}
    seen = set()
    for part in collector.BATCHES:
        mapped = read(f'ats_mapping_{part}.json')
        batch = part.upper()
        names = [entry['company'] for entry in mapped['companies']]
        if mapped['batch'] != batch or sorted(names) != sorted(batches[batch]['companies']):
            raise ValueError('ATS routing drift')
        for entry in mapped['companies']:
            name = entry['company']
            if name in seen or name not in active or entry['batch'] != batch:
                raise ValueError('unknown, duplicate or misrouted company')
            seen.add(name)
            if name in excluded:
                continue
            ats = entry['ats']
            url = ats.get('inventory_url') or ats.get('career_site') or ''
            bucket = urlsplit(url).hostname or name
            routes[name] = Route(entry, tuple(active[name].get('allowed_locations', ())),
                                 active[name].get('tier') or 'Z', collector.choose(entry).__name__, bucket)
    if active.keys() - seen - excluded:
        raise ValueError('missing ATS route')
    return routes


def start(day, routes):
    names = sorted(routes, key=lambda n: (
        routes[n].adapter == 'probe_official_inventory', routes[n].tier, n))
    due = b.plan(day, names)['params'][1]
    manifest = [dict(name=n, route=routes[n].signature, bucket=routes[n].bucket) for n in names]
    return b.command(START, day, due, b.encode(manifest))


def take(run, day):
    token = uuid4().hex
    try:
        rows = run(b.command(TAKE, day, token, collector.SOURCE_TIMEOUT + 300))
    except Unconfirmed:
        rows = run(b.command(OWNED, token))
        if not rows:
            raise
    return rows[0] if rows else None


def market_for(route, location):
    # Reject the US homonym before applying the existing project location policy.
    clean = re.sub(r'\bnew london\b', '', location, flags=re.I)
    cities = geographies(clean) & ({'Milan','Rome'} | set(route.markets))
    return next((name.lower() for name in ('Milan','Rome','London','Luxembourg')
                 if name in cities), None)


def normalize(route, jobs):
    """Only direct observations. Absence, errors and probes never infer closure."""
    found = {}
    errors = 0
    company = route.mapping['company']
    for raw in jobs:
        try:
            if not isinstance(raw, dict) or raw['company'] != company:
                raise ValueError('identity mismatch')
            if type(raw['source_id']) not in (str, int):
                raise ValueError('invalid identifier')
            sid = b.checked(str(raw['source_id']), 1000)
            if (sid.strip().casefold() in ('none','null')
                    or raw.get('status') not in (None, 'NEW', 'UPDATED', 'STILL_OPEN', 'OPEN', 'REOPENED')):
                raise ValueError('unconfirmed identity')
            location = b.checked(raw['location'], 300)
            market = market_for(route, location)
            if not market:
                continue
            key = collector.key(company, sid)
            fp = collector.metadata_fingerprint(raw)
            if key in found:
                if found[key][0]['fingerprint'] != fp:
                    errors += 1
                continue
            job = dict(company=company, title=raw['title'], location=location,
                       canonical_url=collector.canonical_url(raw), fingerprint=fp,
                       status='STILL_OPEN')
            found[key] = job, market
        except (KeyError, TypeError, ValueError):
            errors += 1
    return found, errors


def ingest(run, lease, found, document, *, paused=False):
    """Keep legacy metadata callbacks intact. Private archives also check text changes."""
    archive = isinstance(document, Archive)
    throttle = 0
    errors = 0
    keys = list(found)
    for offset in range(0, len(keys), 20):
        page = keys[offset:offset+20]
        heads = {r['id']: r for r in run(b.command(HEADS, b.encode(page), lease['day']))}
        changes, seen = [], []
        for key in page:
            job, market = found[key]
            old = heads.get(key, {})
            previous = old.get('fp') or ''
            same = previous.partition(':')[0] == job['fingerprint']
            # Replay after a lost checkpoint may reuse this edition's verified detail.
            # Across days even an identical title and URL can hide changed requirements.
            kind = 'new' if not previous else ('unchanged' if same else 'modified')
            fact = [key, kind, 0, 0]
            seen.append(fact)
            if same and old['checked'] and old['state'] not in ('missing','unavailable'):
                fact[3] = 1
                continue
            try:
                request = b.observation(lease['day'], key, job, expected=old.get('version'),
                                        market=market)
            except ValueError:
                errors += 1
                continue
            if request['params'][6] == 'reject':
                fact[2] = 1
                if previous == job['fingerprint']:
                    continue
            else:
                if same and not archive and old['state'] not in ('missing','unavailable'):
                    fact[3] = 1
                    continue
                revision = request['params'][3]
                handle = None
                try:
                    if not archive:
                        handle = document(key, job, revision)
                    elif not paused and not throttle:
                        fp, revision, handle = document.prepare(key, job, revision, old)
                        fact[3] = 1
                        if handle is None:  # Both metadata and text match.
                            continue
                        job = dict(job, fingerprint=fp)
                except Throttled as exc:
                    hold = run(b.command(HOLD, lease['token'], exc.deadline))
                    if not hold:
                        raise Unconfirmed('lost lease during detail backoff') from None
                    throttle = hold[0]['cooldown']
                except FileNotFoundError:
                    pass
                if handle is not None:
                    fact[3] = 1
                    if previous and previous != job['fingerprint']:
                        fact[1] = 'modified'
                    request = b.observation(lease['day'], key, job, expected=old.get('version'),
                                            market=market, document=handle, revision=revision)
                elif same:
                    # An inconclusive refetch must not erase a valid copy or reopen a drop.
                    if old['state'] == 'unavailable' or (archive and old['state'] != 'missing'):
                        errors += 1
                    continue
            changes.append(request['params'])
        run(b.command(WRITE, lease['token'], b.encode(changes), b.encode(seen)))
    return errors, throttle


def retry_deadline(value):
    if not value:
        return 0
    stamp = datetime.fromisoformat(value.replace('Z','+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('missing offset')
    return int(stamp.timestamp()) + int(bool(stamp.microsecond))


def finish(run, lease, status, code, count=0, deadline=0):
    delay = min(3600, 900 * 2 ** min(lease['attempts']-1, 2))
    pause = deadline if deadline or status == 'retry' or code == 'HTTP_429' else ''
    try:
        result = run(b.command(FINISH, lease['token'], status, code, pause, delay, count))
    except Unconfirmed:
        result = run(b.command(ACK, lease['day'], lease['source'], lease['token']))
    if not result:
        raise Unconfirmed('source lease lost or completion uncertain')
    return result[0]


def accept(run, lease, route, pair, document):
    if (not isinstance(pair, tuple) or len(pair) != 2 or not isinstance(pair[0], dict)
            or pair[1] is not True):
        return finish(run, lease, 'integrity', 'INVALID_RESULT')
    result = pair[0]
    jobs, coverage = result.get('jobs'), result.get('coverage')
    if (not isinstance(jobs, list) or not isinstance(coverage, str)
            or coverage not in collector.COVERAGE_STATES):
        return finish(run, lease, 'integrity', 'INVALID_RESULT')
    try:
        deadline = retry_deadline(result.get('retry_after_at'))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return finish(run, lease, 'integrity', 'INVALID_DEADLINE')
    if deadline or result.get('failure_kind') == 'HTTP_429':
        # Persist the server's deadline before document lookup and chunk ingestion.
        hold = run(b.command(HOLD, lease['token'], deadline))
        if not hold:
            raise Unconfirmed('lost source lease before recording Retry-After')
        deadline = hold[0]['cooldown']
    found, errors = normalize(route, jobs)
    bad, throttle = ingest(run, lease, found, document, paused=bool(deadline))
    errors += bad
    deadline = max(throttle, deadline)
    code = result.get('failure_kind')
    if deadline or code == 'HTTP_429':
        code = 'HTTP_429'
    elif route.adapter == 'probe_official_inventory':
        code = 'SITE_ONLY'
    elif errors or result.get('record_errors'):
        code = 'BAD_RECORD'
    elif coverage == 'VERIFIED':
        return finish(run, lease, 'ok', 'VERIFIED', len(found))
    elif code not in ('HTTP_5XX','TIMEOUT','UNREACHABLE','HTTP_403','SCHEMA_CHANGED'):
        code = 'INCOMPLETE' if coverage == 'PARTIAL' else 'FAILED'
    transient = code in ('HTTP_429','TIMEOUT','HTTP_5XX','UNREACHABLE','FAILED')
    outcome = 'partial' if found or coverage == 'PARTIAL' or code == 'SITE_ONLY' else 'unavailable'
    if transient and lease['attempts'] < 3:
        outcome = 'retry'
    return finish(run, lease, outcome, code, len(found), deadline)


def collect(run, day, routes, document, *, workers=4, limit=20, fetch=collector.collect_company):
    """One bounded turn. Parallel HTTP, one database writer, no sleeping on backoff."""
    if not 1 <= workers <= collector.DEFAULT_WORKERS or not 1 <= limit <= 500:
        raise ValueError('invalid collection bounds')
    completed = []
    pending = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while len(completed) < limit:
            while len(pending) < workers and len(pending)+len(completed) < limit:
                lease = take(run, day)
                if not lease:
                    break
                route = routes.get(lease['source'])
                if not route or route.signature != lease['route']:
                    completed.append(finish(run, lease, 'integrity', 'ROUTE_CHANGED'))
                    continue
                pending[pool.submit(fetch, route.mapping)] = (lease, route)
            if not pending:
                break
            for future in wait(pending, return_when=FIRST_COMPLETED).done:
                lease, route = pending.pop(future)
                try:
                    pair = future.result()
                except Paused:
                    raise
                except Exception:
                    completed.append(finish(run, lease, 'integrity', 'ADAPTER_EXCEPTION'))
                    continue
                completed.append(accept(run, lease, route, pair, document))
    return completed
