"""Python collector adapter and parameterized D1 command builder. No implicit network."""
from datetime import date, datetime, time
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import queries as sql


def migrations():
    for path in sorted(Path(__file__).with_name('migrations').glob('*.sql')):
        for statement in path.read_text(encoding='utf-8').split('-- statement-breakpoint'):
            if statement.strip():
                yield statement.strip()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def command(statement, *values):
    if statement == sql.SEAL:
        # The local day may contain 23 or 25 hours. Never subtract nine hours from due.
        midnight = datetime.combine(date.fromisoformat(values[0]), time(), ZoneInfo('Europe/Rome'))
        values = (*values, int(midnight.timestamp()))
    return {'sql': statement, 'params': [str(v) for v in values]}


def local(db, request):
    rows = db.execute(request['sql'], request['params'])
    return [dict(zip([c[0] for c in rows.description], row)) for row in rows]


def checked(value, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
        raise ValueError('invalid field')
    return value


def plan(day, sources):
    due = datetime.combine(date.fromisoformat(day), time(9), ZoneInfo('Europe/Rome'))
    sources = [checked(s) for s in sources]
    if not sources or len(set(sources)) != len(sources) or due.date().isoformat() != day:
        raise ValueError('invalid manifest')
    return command(sql.PLAN, day, int(due.timestamp()), encode(sources))


def source(day, company, status, retry_at=None):
    if (status == 'retry') != (retry_at is not None):
        raise ValueError('retry timestamp required only on retry')
    return command(sql.SOURCE, day, company, status, '' if retry_at is None else int(retry_at))


def mappings(root):
    """Reuse the existing registry and four ATS maps, without writing projections."""
    def read(name):
        return json.loads((Path(root) / name).read_text(encoding='utf-8'))
    active = {r['company'] for r in read('companies_job_watch_v2.json')['companies']}
    routes = {}
    for batch in range(1, 5):
        for row in read(f'ats_mapping_jw{batch}.json')['companies']:
            name = row['company']
            if name in active:
                if name in routes:
                    raise ValueError('ambiguous ATS route')
                routes[name] = (row['batch'], row['ats'], row['verification']['level'])
    return routes, active - routes.keys()


# Keep ambiguous titles, adjacent functions and generic seniority for semantic screening.
OUT = re.compile(r'\b(?:internship|intern|tirocinio|stagista|pasticcier[ea]|'
                 r'software engineer|software developer|account executive)\b|\bm\s*&\s*a\b', re.I)


def observation(day, job_key, job, *, expected, market, document=None,
                lane='daily', mandatory_years=None, revision=None):
    """Use the upstream resolved identity and fingerprint. Never synthesize aliases.
    mandatory_years is only for verified minimums. A missing JD remains outstanding.
    """
    if job.get('status') not in ('OPEN','STILL_OPEN','NEW','UPDATED','REOPENED'):
        raise ValueError('only verified open positions')
    if market not in ('milan','rome','london','luxembourg') or lane not in ('daily','history'):
        raise ValueError('unresolved scope')
    url = urlsplit(checked(job['canonical_url'], 1500))
    if url.scheme != 'https' or not url.hostname or url.username or url.password or url.fragment:
        raise ValueError('invalid canonical URL')
    if mandatory_years is not None and (type(mandatory_years) is not int or mandatory_years < 0):
        raise ValueError('invalid minimum')
    if document is not None and not re.fullmatch('[a-zA-Z0-9_-]{1,128}', document):
        raise ValueError('opaque document handle required')
    fields = {k:checked(job[k], size) for k,size in (
        ('company',180),('title',350),('location',300),('canonical_url',1500))}
    fields.update(market=market,threshold=70 if market in ('milan','rome') else 80,
                  document=document)
    reject = OUT.search(fields['title']) or (mandatory_years or 0) > 5
    state = 'reject' if reject else ('pending' if document else 'missing')
    return command(sql.OBSERVE,checked(job_key,1500),checked(job['fingerprint']),day,
                   revision or uuid4().hex,encode(fields),lane,state,expected or '',fields['company'])


def claim(token, lane='daily', size=20, seconds=900):
    if not 1 <= size <= 20 or not 1 <= seconds <= 3600 or lane not in ('daily','history'):
        raise ValueError('invalid lease')
    return command(sql.CLAIM,checked(token),seconds,lane,size)


def resolve(row, read_document):
    """Call only in the private processor. Verify revision-specific bytes before use."""
    info = json.loads(row['info'])
    document = read_document(info['document'])
    if (not document or document.get('revision') != row['revision']
            or not isinstance(document.get('text'),str) or not document['text'].strip()):
        raise ValueError('document missing or superseded')
    return document['text']


def assess(row, score, reason, *, years=None, salary_ceiling=None,
           ambiguous_pay=False, excluded=False, **analysis):
    """Apply deterministic limits to model evidence. Second reads cannot loop."""
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError('invalid score')
    for value in (years,salary_ceiling):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError('invalid numeric evidence')
    if type(ambiguous_pay) is not bool or type(excluded) is not bool:
        raise ValueError('invalid exclusion')
    info = json.loads(row['info'])
    threshold = info['threshold']
    hard = excluded or (years or 0)>5 or (
        not ambiguous_pay and salary_ceiling is not None and salary_ceiling < 33000
        and info['market'] in ('milan','rome'))
    near = score >= threshold-5 or (info['company']=='Amazon' and score>=70)
    decision = 'keep' if score >= threshold and not hard else 'drop'
    if row['state']=='pending' and not hard and (ambiguous_pay or (near and decision=='drop')):
        decision = 'review'
    permitted = {'cv','seniority','salary','career','ambition','screening','growth','evidence'}
    if analysis.keys()-permitted:
        raise ValueError('unsupported assessment field')
    return dict(revision=row['revision'], decision=decision,score=score,reason=checked(reason,500),
                years=years,salary_ceiling=salary_ceiling,excluded=excluded,ambiguous_pay=ambiguous_pay,
                **{k:checked(v,280) for k,v in analysis.items()})


def submit(token, answers):
    if not 1 <= len(answers) <= 20:
        raise ValueError('invalid batch')
    allowed = {'revision','decision','score','reason','years','salary_ceiling','excluded',
               'ambiguous_pay','cv','seniority','salary','career','ambition','screening',
               'growth','evidence'}
    if any(a.keys()-allowed for a in answers):
        raise ValueError('unsupported submission field')
    payload = encode(sorted(answers, key=lambda a:a['revision']))
    return command(sql.SUBMIT,checked(token),sha256(payload.encode()).hexdigest(),payload)
