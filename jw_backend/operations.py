"""One private wake-up. D1 owns progress. No cron, notification or LLM client."""
from dataclasses import replace
from datetime import datetime
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from jd_retry import MAX_ATTEMPTS
from . import backend as b, budget, collection, daily, pages, pilot, queries as q, semantic, service

ROME = ZoneInfo('Europe/Rome')
ACQUIRE = """INSERT INTO jw_control(slot,owner,expires) VALUES(1,?1,unixepoch()+300)
 ON CONFLICT(slot) DO UPDATE SET owner=excluded.owner,expires=excluded.expires
 WHERE expires<=unixepoch() OR owner=excluded.owner
 RETURNING expires,(SELECT day FROM jw_day WHERE sealed IS NULL) AS active"""
RELEASE = 'DELETE FROM jw_control WHERE owner=?'
MANIFEST = """SELECT d.day,d.sealed,f.source,f.route FROM jw_day d
 LEFT JOIN jw_fetch f USING(day) WHERE d.day=?"""
# A confirmed miss after the last scheduled retry is unavailable, never a rejection.
EXHAUST = """UPDATE jw_item SET state='unavailable' WHERE day=?1 AND state='missing'
 AND lane='daily' AND revision IN (SELECT revision FROM jw_recovery
 WHERE failures>=cast(?2 AS INTEGER))"""
SOURCES = """SELECT s.source,s.status,f.code,f.attempts,f.observed,c.pages,
 max(coalesce(s.retry_at,0),coalesce(f.expires,0),
     coalesce((SELECT max(cooldown) FROM jw_fetch a WHERE a.bucket=f.bucket
               AND a.code='HTTP_429' AND a.cooldown>unixepoch()),0),
     coalesce((SELECT max(expires) FROM jw_fetch a WHERE a.bucket=f.bucket
               AND a.expires>unixepoch()),0)) AS resume
 FROM jw_source s JOIN jw_fetch f USING(day,source) LEFT JOIN jw_cursor c USING(day,source)
 WHERE s.day=? ORDER BY f.priority"""
SUMMARY = """SELECT d.day,d.due,d.sealed,d.partial,d.delivery,d.selected,p.frozen,p.started,p.advanced,
 coalesce(c.observed,p.observed) AS observed,coalesce(c.fresh,p.fresh) AS fresh,
 coalesce(c.modified,p.modified) AS modified,coalesce(c.unchanged,p.unchanged) AS unchanged,
 coalesce(c.filtered,p.filtered) AS filtered,coalesce(c.available,p.available) AS available,
 p.evaluations,p.second_reads,p.receipts,p.consumed,unixepoch() AS now,
 coalesce(h.unavailable,p.unavailable) AS unavailable,
 (SELECT count(*) FROM jw_day_packet a LEFT JOIN jw_packet k USING(token)
  LEFT JOIN jw_receipt r USING(token) WHERE a.day=d.day AND
    (k.token IS NULL OR (k.reply IS NULL)!=(r.digest IS NULL)
     OR (k.reply IS NOT NULL AND k.n IS NOT r.n))) AS inconsistent,
 coalesce(h.work,0) AS queued,coalesce(h.missing,0) AS missing,
 coalesce(h.ready,0) AS candidates,
 (SELECT min(r.due) FROM jw_recovery r JOIN jw_item j USING(revision)
   WHERE j.day=d.day AND j.state='missing') AS retry_jd,
 (SELECT count(*) FROM jw_item j WHERE j.day=d.day AND j.state='missing'
    AND NOT EXISTS(SELECT 1 FROM jw_recovery r WHERE r.revision=j.revision)
    AND EXISTS(SELECT 1 FROM jw_source s WHERE s.day=d.day AND s.source=j.info->>'$.company'
        AND s.status IN ('ok','partial','unavailable'))) AS recoverable,
 (SELECT count(*) FROM jw_item j WHERE j.day=d.day AND j.state IN ('pending','review')
    AND j.lane='daily' AND j.expires<=unixepoch()) AS expired,
 (SELECT min(j.expires) FROM jw_item j WHERE j.day=d.day AND j.state IN ('pending','review')
    AND j.lane='daily' AND j.expires>unixepoch()) AS lease_end
 FROM jw_day d LEFT JOIN jw_progress p USING(day) LEFT JOIN jw_counts c USING(day)
 LEFT JOIN jw_health h USING(day) WHERE d.day=?"""


def routes_for(companies, root=None):
    """Use only the requested, accounted adapters. Never count reachability probes."""
    if not companies or len(set(companies))!=len(companies):
        raise ValueError('explicit unique companies required')
    registry = collection.registry(root)
    result = {}
    for name in companies:
        route = registry.get(name)
        if not route or route.adapter not in budget.METERED:
            raise ValueError('unsupported daily source')
        if name=='Qonto' and route.adapter=='collect_lever':
            ats = dict(family='Ashby',tenant='qonto',inventory_url='https://jobs.ashbyhq.com/qonto')
            route = replace(route,adapter='collect_ashby',bucket='api.ashbyhq.com',
                            mapping=dict(route.mapping,ats=ats))
        result[name] = route
    return result


def report(turn, day):
    rows = turn(b.command(SUMMARY,day))
    if not rows:
        return dict(day=day,state='not_started',complete=False)
    m = rows[0]
    sources = turn(b.command(SOURCES,day))
    now = m.pop('now')
    m['consumed'] = json.loads(m['consumed']) if m['consumed'] else None
    m['caps'] = turn.caps
    m['sources'] = sources
    m['expected'] = len(sources)
    for name in ('ok','partial','unavailable','integrity'):
        m['sources_'+name] = sum(s['status']==name for s in sources)
    ongoing = [s for s in sources if s['status'] in ('waiting','retry')]
    m['collecting'] = len(ongoing)
    m['complete'] = bool(m['sealed'] and not m['partial'] and m['sources_ok']==len(sources))
    m['next_attempt'] = None
    m['reason'] = None
    if m['sealed'] and not m['frozen']:
        m.update(state='integrity_error',complete=False,reason='snapshot_unavailable')
    elif m['inconsistent']:
        m.update(state='integrity_error',complete=False,reason='missing_receipt')
    elif m['sealed']:
        m['state'] = 'complete' if m['complete'] else 'partial'
        if not m['complete']:
            m['reason'] = 'jd_exhausted' if m['unavailable'] else 'coverage_gap'
    elif any(s['resume']<=now for s in ongoing) or m['recoverable'] or (
            m['retry_jd'] is not None and m['retry_jd']<=now):
        m['state'] = 'processing'
    elif m['queued']:
        m['state'] = 'expired_batch' if m['expired'] else 'evaluate'
    elif m['sources_integrity']:
        m.update(state='integrity_error',reason='source_integrity')
    elif ongoing or m['missing']:
        timers = [s['resume'] for s in ongoing] + [m['retry_jd']]
        m.update(state='missing_jd' if m['missing'] else 'backoff',
                 next_attempt=min((t for t in timers if t and t>now),default=None),
                 reason='retry_after' if any(s['code']=='HTTP_429' for s in ongoing) else 'waiting')
    else:
        m['state'] = 'processing'
    return m


def _evaluate(host, day, read):
    try:
        packet = host.reader('NEXT',day=day)
    except ValueError as exc:
        # The semantic protocol has already released or invalidated this lease.
        if str(exc) in ('document changed or missing','expired or changed packet'):
            return 'reconcile'
        raise
    if packet is None:
        return 'no_batch'
    for attempt in range(3):
        try:
            raw = read(packet,attempt)
            # Never interpret a reader's output as an operator command, even NEXT.
            batch,_,_ = semantic._parse(raw)
            if batch!=packet['batch']:
                raise ValueError
            try:
                host.reader(raw,day=day)
            except service.Unconfirmed:
                # Replay exactly once against the durable digest on a new reservation.
                host.reader(raw,day=day)
            return 'confirmed'
        except ValueError:
            continue
    return 'invalid_reply'


def supervise(host, routes, *, day=None, read=None, steps=32, trial=False, window=None):
    """Resume the oldest open day. read is a trusted transport to the isolated reader."""
    if type(steps) is not int or not 1<=steps<=500 or not routes:
        raise ValueError('invalid invocation')
    if any(bool(r.mapping.get('jw_sample'))!=trial for r in routes.values()):
        raise ValueError('mixed operating modes')
    today = datetime.now(ROME).date().isoformat()
    day = day or today
    if day>today:
        raise ValueError('future edition')
    owner = uuid4().hex
    state = dict(day=day,complete=False)
    locked = False
    try:
        # This small admission is global. Attribute all subsequent work to the resumed day.
        turn = host.turn('preview')
        lock = turn(b.command(ACQUIRE,owner))
        turn.finish()
        if not lock:
            return dict(state, state='busy', reason='another_supervisor')
        locked = True
        day = lock[0]['active'] or day
        state['day'] = day
        no_batch = False
        for index in range(steps):
            if index and window and not window():
                state.update(state='processing',reason='window_limit')
                break
            turn = host.turn('tick',day=day)
            renewed = turn(b.command(ACQUIRE,owner))
            if not renewed:
                turn.finish()
                return dict(state,state='busy',reason='lost_ownership')
            lock = renewed
            if index==0:
                manifest = turn(b.command(MANIFEST,day))
                if not manifest:
                    turn(collection.start(day,routes))
                elif not manifest[0]['sealed'] and (
                        {r['source']:r['route'] for r in manifest}!={n:r.signature for n,r in routes.items()}):
                    turn.finish()
                    return dict(state,state='integrity_error',reason='manifest_changed')
            health = turn(b.command(q.HEALTH))
            if health and health[0]['day']==day:
                if health[0]['missing']:
                    turn(b.command(EXHAUST,day,MAX_ATTEMPTS-1))
                    retry = pilot.retry_one(turn,turn.documents(routes),day)
                    turn(b.command(EXHAUST,day,MAX_ATTEMPTS-1))
                drain = window and read and health[0]['work']>=20 and not no_batch
                if health[0]['blockers'] and not drain and (not health[0]['missing'] or retry=='idle'):
                    collected = pages.collect(turn,day,routes)
                    # In scale mode continue well-bounded, sparse Workday pages in one
                    # reservation. Every page still commits its cursor before the next.
                    if window:
                        for _ in range(5):
                            if (not collected or collected['code']!='CONTINUE'
                                    or routes[collected['source']].adapter!='collect_workday'
                                    or turn.used.api>32 or turn.used.puts or turn.used.detail
                                    or not window()):
                                break
                            collected = pages.collect(turn,day,routes)
                if not health[0]['work']:
                    turn(b.command(q.SEAL,day))
            state = report(turn,day)
            turn.finish()
            if state.get('sealed') and state['state']!='integrity_error':
                removed = host.maintain(day=day)['removed']
                last = removed
                for _ in range(min(steps-index-1,4)):
                    if last<20 or (window and not window()):
                        break
                    last = host.maintain(day=day)['removed']
                    removed += last
                out = host.turn('preview')
                state = report(out,day)
                state['preview'] = daily.preview(out,day=day)
                out.finish()
                state['removed'] = removed
                state['more_cleanup'] = last==20
                break
            if window and read and state['state']=='processing' and state['queued']>=20 and not no_batch:
                state['state'] = 'evaluate'
            if state['state'] in ('evaluate','expired_batch') and read:
                if no_batch:
                    state.update(state='backoff',reason='lease',next_attempt=state['lease_end'])
                    break
                if window and not window():
                    state['reason'] = 'window_limit'
                    break
                result = _evaluate(host,day,read)
                if result=='invalid_reply':
                    state.update(state=result,reason='reader_validation')
                    break
                no_batch = result=='no_batch'
            elif state['state']!='processing':
                break
        else:
            turn = host.turn('preview')
            state = report(turn,day)
            turn.finish()
            if state['state']=='processing':
                state['reason'] = 'step_limit'
    except service.Paused as exc:
        # Fail closed. Never echo provider payloads, reader content or exception details.
        if str(exc).startswith(('historical snapshot','edition changed','invalid application')):
            state.update(state='integrity_error',complete=False,reason='snapshot')
        else:
            state.update(state='quota_paused',complete=False,reason='capacity_or_metering')
    except service.Unconfirmed:
        state.update(state='unconfirmed',complete=False,reason='check_persisted_state')
    except (TimeoutError,ConnectionError):
        state.update(state='temporary_error',complete=False,reason='transport')
    except (ValueError,KeyError,TypeError):
        state.update(state='failed',complete=False,reason='invalid_data_or_configuration')
    finally:
        if locked and state.get('state') in ('quota_paused','unconfirmed'):
            state['next_attempt'] = lock[0]['expires']
            state['lock_release'] = 'expires_automatically'
        if locked and state.get('state') not in ('quota_paused','unconfirmed'):
            try:
                turn = host.turn('preview')
                turn(b.command(RELEASE,owner))
                turn.finish()
            except (service.Paused,service.Unconfirmed):
                state['lock_release'] = 'expires_automatically'
    return state
