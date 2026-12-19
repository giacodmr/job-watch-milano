"""Opt-in detail reads for mapped ATS. Never fetch the URL supplied by a posting."""
from datetime import datetime
from html import unescape
import json
import re
from threading import Lock
from time import monotonic, sleep
from urllib.parse import quote, unquote, urlsplit

import requests

import collector
from enrich_semantic_jds import clean_html
from . import backend as b, postings


# Conservative spacing between application-level Workday dispatches. A single
# scheduled process owns the collection; D1 still enforces 429 across restarts.
_workday_next = {}
_workday_lock = Lock()


def pace_workday(host):
    if not host.endswith('.myworkdayjobs.com'):
        return
    while True:
        with _workday_lock:
            now = monotonic()
            delay = _workday_next.get(host, now) - now
            if delay <= 0:
                _workday_next[host] = now + 1.0
                return
        sleep(delay)


class Throttled(Exception):
    def __init__(self, deadline):
        self.deadline = deadline
        super().__init__('detail request throttled')


PAUSED = """SELECT max(deadline) AS until_at FROM (
  SELECT until_at AS deadline FROM jw_detail_pause WHERE host=?1
  UNION ALL
  SELECT cooldown FROM jw_fetch WHERE bucket=?2 AND code='HTTP_429' AND cooldown>unixepoch()
) HAVING max(deadline)>unixepoch()"""
PAUSE = """INSERT INTO jw_detail_pause(host,until_at) VALUES(?,max(unixepoch()+900,cast(? AS INTEGER)))
ON CONFLICT(host) DO UPDATE SET until_at=max(until_at,excluded.until_at) RETURNING until_at"""


QONTO_PATH = '/posting-api/job-board/qonto'


def qonto_rows(data):
    """Ashby includes private-to-the-runner descriptions in its public board response."""
    rows = data['jobs']
    if not isinstance(rows,list) or not rows:
        raise ValueError('empty board')
    listed = {}
    for row in rows:
        if row.get('isListed') is False:
            continue
        sid = row['id']
        if (row.get('isListed') is not True or not re.fullmatch('[a-zA-Z0-9_-]+',sid)
                or sid in listed or row['jobUrl']!='https://jobs.ashbyhq.com/qonto/'+sid):
            raise ValueError('unverified posting')
        listed[sid] = row
    if not listed:
        raise ValueError('no public postings')
    return listed


def qonto_text(row):
    text = row.get('descriptionPlain')
    if not isinstance(text,str) or len(' '.join(text.split()))<120:
        raise FileNotFoundError('missing description')
    return text


def endpoint(route, key, job):
    prefix = route.mapping['company'] + '::'
    if not key.startswith(prefix):
        raise FileNotFoundError('inconsistent identity')
    sid = key[len(prefix):]
    if route.adapter=='collect_ashby' and prefix=='Qonto::':
        return 'api.ashbyhq.com', QONTO_PATH, sid
    if route.adapter in postings.ADAPTERS:
        return postings.endpoint(route,job,sid)
    if route.adapter == 'collect_greenhouse':
        token = collector.greenhouse_token(route.mapping)
        if token and token not in ('.','..') and re.fullmatch('[0-9]+', sid):
            return 'boards-api.greenhouse.io', f'/v1/boards/{token}/jobs/{sid}', sid
    if route.adapter in ('collect_lever','collect_smartrecruiters'):
        ats = route.mapping['ats']
        lever = route.adapter == 'collect_lever'
        tenant = ats.get('tenant') if lever else collector.sr_identifier(ats)
        if (re.fullmatch('[a-zA-Z0-9_-]+', tenant or '')
                and re.fullmatch('[a-zA-Z0-9_-]+', sid)):
            if lever:
                eu = urlsplit(ats.get('inventory_url') or '').hostname == 'jobs.eu.lever.co'
                host = 'api.eu.lever.co' if eu else 'api.lever.co'
                return host, f'/v0/postings/{tenant}/{sid}?mode=json', sid
            return 'api.smartrecruiters.com', f'/v1/companies/{tenant}/postings/{sid}', sid
    if route.adapter == 'collect_workday':
        host, tenant, site = collector.workday_config(route.mapping)
        parsed = urlsplit(job['canonical_url'])
        path = unquote(parsed.path)
        if (re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.myworkdayjobs\.com', host)
                and parsed.netloc == host and parsed.scheme == 'https'
                and re.fullmatch('[a-zA-Z0-9_-]+', site) and path.startswith(f'/{site}/job/')
                and not set(path.split('/')) & {'.','..'} and not re.search(r'[\\%\x00-\x1f]', path)):
            return host, f'/wday/cxs/{tenant}' + quote(path), sid
    raise FileNotFoundError('no verified detail route')


def extract(adapter, data, sid, job):
    if adapter == 'collect_workday':
        posting = data['jobPostingInfo']
        external = '/' + unquote(urlsplit(job['canonical_url']).path).split('/', 2)[2]
        if str(posting.get('jobReqId') or '') != sid and unquote(sid) != external:
            raise ValueError('inconsistent identity')
        parts = [posting.get(k) for k in ('jobDescription','description',
                                          'additionalInformation','jobRequisitionInfo')]
    elif str(data.get('id') or data.get('uuid') or '') != sid:
        raise ValueError('inconsistent identity')
    elif adapter == 'collect_greenhouse':
        parts = [unescape(data['content'])]
    elif adapter == 'collect_lever':
        parts = [data.get('descriptionPlain') or data.get('description')]
        for item in data.get('lists') or []:
            parts.extend([item.get('text'),item.get('content')])
        parts.append(data.get('additionalPlain') or data.get('additional'))
    elif adapter == 'collect_smartrecruiters':
        sections = data['jobAd']['sections']
        parts = [sections.get(k,{}).get('text') for k in (
            'jobDescription','qualifications','additionalInformation','companyDescription')]
    else:
        raise ValueError('unsupported detail')
    text = ' '.join(dict.fromkeys(clean_html(x) for x in parts if isinstance(x,str)))
    if len(' '.join(text.split())) < 120:
        raise ValueError('insufficient detail')
    return text


def details(run, routes, *, before=None):
    """Build a private loader. Only invoking it makes a bounded request, without redirects."""
    def load(key, job):
        route = routes.get(job['company'])
        if not route:
            raise FileNotFoundError('unknown route')
        host, path, sid = endpoint(route, key, job)
        pause = run(b.command(PAUSED, host, route.bucket))
        if pause:
            raise Throttled(pause[0]['until_at'])
        structured = route.adapter in postings.ADAPTERS
        if route.adapter == 'collect_workday':
            pace_workday(host)
        if before is not None:
            before()
        try:
            with requests.get('https://' + host + path, timeout=10, stream=True,
                              allow_redirects=False, headers={'Accept':'text/html' if structured else 'application/json'}) as response:
                if response.status_code == 429:
                    deadline = collector.throttle_deadline(
                        requests.HTTPError(response=response), collector.utc_now())
                    stamp = datetime.fromisoformat(deadline).timestamp()
                    until = run(b.command(PAUSE, host, int(stamp) + 1))[0]['until_at']
                    raise Throttled(until)
                if response.status_code != 200:
                    raise FileNotFoundError('detail unavailable')
                raw = bytearray()
                for block in response.iter_content(16384):
                    raw.extend(block)
                    if len(raw) > (8 if route.adapter=='collect_ashby' else 1) * 1024 * 1024:
                        raise FileNotFoundError('oversize detail')
            if structured:
                return postings.extract(raw,job,sid)
            data = json.loads(raw)
            if route.adapter=='collect_ashby':
                return qonto_text(qonto_rows(data)[sid])
            return extract(route.adapter, data, sid, job)
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError,
                AssertionError, RecursionError):
            raise FileNotFoundError('unverified detail') from None
    return load
