"""One inventory request per page, with a durable boundary after all writes."""
from hashlib import sha256
import json
import re
from urllib.parse import urljoin, urlsplit

import requests
import collector
from . import backend as b, collection as c, details

READ = 'SELECT cursor,observed FROM jw_cursor WHERE day=? AND source=?'
ADVANCE = """INSERT INTO jw_page_commit(token,cursor,observed,inventory_rows)
 VALUES(?,nullif(?,''),cast(? AS INTEGER),cast(? AS INTEGER))"""
WORKDAY_RETRY_SAVE = """INSERT INTO jw_cursor(day,source,pages,cursor,observed)
 SELECT f.day,f.source,0,json_set(?2,'$.detail_retry',json_array(j.revision,?4)),f.observed
 FROM jw_fetch f JOIN jw_item j ON j.id=?3
 WHERE f.token=?1 AND f.expires>unixepoch() AND f.code='HTTP_429'
   AND j.revision IS NOT NULL AND (j.fp=?4 OR substr(j.fp,1,length(?4)+1)=?4||':')
 ON CONFLICT(day,source) DO UPDATE SET cursor=excluded.cursor"""
WORKDAY_RETRY_READ = """SELECT j.id,j.info FROM jw_item j JOIN jw_fetch f ON f.token=?1
 WHERE j.revision=?2 AND (j.fp=?3 OR substr(j.fp,1,length(?3)+1)=?3||':')
   AND f.expires>unixepoch()
   AND j.info->>'$.company'=f.source
   AND (j.state IN ('missing','unavailable') OR NOT EXISTS (
     SELECT 1 FROM jw_seen s WHERE s.day=f.day AND s.id=j.id AND s.available=1))"""
PAGED = {'collect_workday','collect_amazon'}


def _request(turn, url, **kwargs):
    if 'json' in kwargs:
        details.pace_workday(urlsplit(url).hostname or '')
    turn.spend(inventory=3)  # two retries configured in SourceSession
    method = 'POST' if 'json' in kwargs else 'GET'
    response = collector.get_session().request(method,url,allow_redirects=False,
                                                timeout=collector.TIMEOUT,**kwargs)
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError('unexpected inventory status')
    return response.json()


def _workday(mapping, offset, send):
    host,tenant,site = collector.workday_config(mapping)
    if (not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.myworkdayjobs\.com',host)
            or not re.fullmatch(r'[a-zA-Z0-9_-]+',site)):
        raise ValueError('invalid route')
    root = 'https://' + host
    data = send(f'{root}/wday/cxs/{tenant}/{site}/jobs',
                json=dict(appliedFacets={},limit=20,offset=offset,searchText=''),
                headers={'Origin':root,'Referer':f'{root}/{site}','Accept':'application/json'})
    jobs = []
    for row in data['jobPostings']:
        path = row['externalPath']
        if not path.startswith('/job/') or '?' in path or '#' in path:
            raise ValueError('invalid path')
        url = f'{root}/{site}{path}'
        fields = row.get('bulletFields') or []
        employment = next((v for v in fields if isinstance(v,str) and re.search(
            r'\b(full[ -]?time|part[ -]?time|intern(?:ship)?|temporary|contract)\b',v,re.I)),None)
        jobs.append(collector.compact_job(mapping['company'],collector.workday_source_id(row,path),
            title=row['title'],location=row['locationsText'],employment_type=employment,
            published_at=row.get('postedOn'),updated_at=row.get('updatedOn'),canonical=url,apply_url=url))
    return data.get('total'), jobs


def _workday_retry(turn, lease, docs, marker):
    """Probe only the detail that blocked this page. Keep the result private to this turn."""
    if not isinstance(marker,list) or len(marker)!=2 or not all(
            isinstance(value,str) and value for value in marker):
        raise ValueError('bad detail retry cursor')
    rows = turn(b.command(WORKDAY_RETRY_READ,lease['token'],*marker))
    if not rows:
        return None
    row = rows[0]
    job = json.loads(row['info'])
    job['fingerprint'] = marker[1]
    try:
        text = docs.load(row['id'],job)
    except FileNotFoundError:
        text = None
    return row['id'],marker[1],text


def _amazon_text(row, job, sid):
    """Use only the three full fields on the exact inventory row, never description_short."""
    if (not re.fullmatch('[0-9]+',sid) or str(collector._amazon_job_id(row))!=sid
            or collector._amazon_job_url(row)!=job['canonical_url']
            or not re.fullmatch(r'https://www[.]amazon[.]jobs/[a-z]{2}(?:-[a-zA-Z]{2})?/jobs/'+
                                re.escape(sid)+r'(?:/[^/?#]+)?/?',job['canonical_url'])
            or collector.clean_text(row.get('title'))!=job['title']):
        raise FileNotFoundError('unverified Amazon row')
    fields = ('description','basic_qualifications','preferred_qualifications')
    if not all(isinstance(row.get(k),str) for k in fields):
        raise FileNotFoundError('missing Amazon fields')
    text,basic,preferred = [details.clean_html(row[k]) for k in fields]
    if (len(text)<120 or not basic or not preferred or text.endswith(('...','…'))
            or text==details.clean_html(row.get('description_short'))):
        raise FileNotFoundError('incomplete Amazon fields')
    return ' '.join((text,'Basic Qualifications',basic,'Preferred Qualifications',preferred))


def _amazon(state, send, embedded=None):
    cities = list(collector.AMAZON_TARGETS)
    if not state.get('norms'):
        city = cities[state.get('city',0)]
        spec = collector.AMAZON_TARGETS[city]
        data = send(collector.AMAZON_API,params=dict(base_query=spec['probe'],offset=0,
                                                      result_limit=100,sort='relevant'))
        norms = {norm for j in data['jobs'] for norm in collector._amazon_norms(j)
                 if city.casefold() in norm.casefold()
                 and collector._amazon_country_ok(j,norm,spec['country_codes'])}
        if not norms or any(len(n)>256 for n in norms):
            raise ValueError('missing normalized location')
        return [],dict(state,norms=sorted(norms))
    params = {'normalized_location[]':state['norms'][0],'offset':state.get('offset',0),
              'base_query':'','result_limit':20,'sort':'relevant'}
    data = send(collector.AMAZON_API,params=params)
    jobs = []
    for row in data['jobs']:
        sid,url = collector._amazon_job_id(row),collector._amazon_job_url(row)
        if not sid or urlsplit(url or '').netloc!='www.amazon.jobs':
            raise ValueError('unverified job')
        jobs.append(collector.compact_job('Amazon',sid,title=row['title'],
            location=collector.clean_text(row.get('location')) or ', '.join(collector._amazon_norms(row)),
            department=row.get('job_category') or row.get('business_category'),
            published_at=row.get('posted_date') or row.get('posted_at'),
            updated_at=row.get('updated_time'),canonical=url,apply_url=url))
        if embedded is not None:
            embedded[collector.key('Amazon',sid)] = row
    following = _next(state,data['hits'],jobs)
    if following is None:
        city,norms = state.get('city',0),state['norms'][1:]
        if norms or city+1<len(cities):
            following = dict(city=city if norms else city+1,norms=norms)
    return jobs,following


def _next(state, total, jobs, *, limit=20):
    # Some Workday tenants report zero after the first page.
    if state.get('offset') and total in (None,0) and 'norms' not in state:
        total = state['total']
    if isinstance(total,str) and total.isdecimal():
        total = int(total)
    offset = state.get('offset',0)+len(jobs)
    seen = set(state.get('seen',[]))
    seen.update(sha256(j['source_id'].encode()).hexdigest()[:32] for j in jobs)
    if (type(total) is not int or total!=state.get('total',total) or total<offset
            or len(jobs)>limit or (not jobs and offset<total) or len(seen)!=offset
            or state.get('page',0)>=collector.MAX_PAGES or total>min(10000,limit*collector.MAX_PAGES)):
        raise ValueError('unreconciled inventory')
    if offset<total:
        return dict(state,offset=offset,total=total,seen=sorted(seen),page=state.get('page',0)+1)


SLOTS = """INSERT OR IGNORE INTO jw_sample(day,source,digest)
SELECT f.day,f.source,j.value FROM jw_fetch f,json_each(?2) j
WHERE f.token=?1 AND f.expires>unixepoch()
 AND NOT EXISTS (SELECT 1 FROM jw_sample a WHERE a.day=f.day AND a.source=f.source AND a.digest=j.value)
ORDER BY j.key LIMIT max(0,4-(SELECT count(*) FROM jw_sample x JOIN jw_fetch y USING(day,source)
 WHERE y.token=?1))"""
SAMPLE = 'SELECT digest FROM jw_sample WHERE day=? AND source=?'


def _sample(turn,lease,found):
    keyed = {sha256(k.encode()).hexdigest():k for k in found}
    turn(b.command(SLOTS,lease['token'],b.encode(list(keyed))))
    slots = turn(b.command(SAMPLE,lease['day'],lease['source']))
    return {keyed[x['digest']]:found[keyed[x['digest']]] for x in slots if x['digest'] in keyed},len(slots)


def _prima(turn, route, lease):
    """The legacy Prima parser visits every detail to identify cities. Bound that first pass too."""
    name = lease['source']
    url = route.mapping['ats']['inventory_url']
    def fetch(target):
        if urlsplit(target).netloc!='www.helloprima.com' or urlsplit(target).scheme!='https':
            raise ValueError('invalid Prima host')
        turn.spend(inventory=3)
        response = collector.get_session().get(target,allow_redirects=False,timeout=collector.TIMEOUT)
        response.raise_for_status()
        if response.status_code!=200:
            raise ValueError('unverified Prima redirect')
        parser = collector.BasicTextLinkParser()
        parser.feed(response.text)
        return parser

    links = {}
    for link in fetch(url).links:
        canonical = urljoin(url,link.get('href') or '')
        path = urlsplit(canonical)
        match = re.fullmatch('/it/carriere/offerte-lavoro/([a-zA-Z0-9_-]+)/?',path.path)
        if (match and path.netloc==route.bucket and path.scheme=='https'
                and not (path.query or path.fragment) and link.get('text')):
            links[collector.key(name,match[1])] = (match[1],canonical,link['text'])
    if not links:
        raise ValueError('missing Prima inventory')
    selected,_ = _sample(turn,lease,links)
    jobs = []
    for sid,canonical,title in selected.values():
        parts = fetch(canonical).text_parts
        location = next((v for v in parts if len(v)<=100 and collector.TARGET_LOCATION_RE.search(v)),None)
        if location:
            jobs.append(collector.compact_job(name,sid,title=title,location=location,
                                              canonical=canonical,apply_url=canonical))
    return jobs


def _smart(mapping, state, send):
    tenant = collector.sr_identifier(mapping['ats'])
    if not re.fullmatch('[a-zA-Z0-9_-]+',tenant or ''):
        raise ValueError('invalid tenant')
    url = f'https://api.smartrecruiters.com/v1/companies/{tenant}/postings'
    data = send(url,params=dict(limit=100,offset=state.get('offset',0),destination='PUBLIC'))
    jobs = []
    for row in data['content']:
        sid = str(row.get('id') or row.get('uuid') or '')
        if not re.fullmatch('[a-zA-Z0-9_-]+',sid):
            raise ValueError('invalid posting')
        loc = row['location']
        location = ', '.join(loc[k] for k in ('city','region','country') if loc.get(k))
        canonical = f'https://jobs.smartrecruiters.com/{tenant}/{sid}'
        jobs.append(collector.compact_job(mapping['company'],sid,title=row['name'],
            location=location,department=(row.get('department') or {}).get('label'),
            employment_type=(row.get('typeOfEmployment') or {}).get('label'),
            published_at=row.get('releasedDate'),updated_at=row.get('updatedDate') or row.get('lastUpdatedDate'),
            canonical=canonical,apply_url=canonical))
    if not data['totalFound']:
        raise ValueError('unverified total')
    return jobs,_next(state,data["totalFound"],jobs,limit=100)


def _qonto(send, docs):
    rows = details.qonto_rows(send('https://api.ashbyhq.com'+details.QONTO_PATH))
    jobs = []
    for sid,row in rows.items():
        locations = [row['location']]+[x['location'] for x in row.get('secondaryLocations') or []]
        jobs.append(collector.compact_job('Qonto',sid,title=row['title'],location=' | '.join(locations),
            department=row.get('department'),team=row.get('team'),employment_type=row.get('employmentType'),
            published_at=row.get('publishedAt'),updated_at=row.get('updatedAt'),canonical=row['jobUrl']))
    # Only the current turn owns this archive. Never serialize the board to the cursor.
    docs.load = lambda key,job: details.qonto_text(rows[key.removeprefix('Qonto::')])
    return jobs


def collect(turn, day, routes, *, send=None):
    """Retry only the current page. Earlier committed observations remain valid."""
    lease = c.take(turn,day)
    if not lease:
        return None
    route = routes.get(lease['source'])
    if not route or route.signature!=lease['route']:
        return c.finish(turn,lease,'integrity','ROUTE_CHANGED')
    docs = turn.documents(routes)
    sample = route.mapping.get('jw_sample') is True
    prima = sample and route.adapter=='collect_prima_official'
    smart = route.adapter=='collect_smartrecruiters'
    greenhouse = sample and route.adapter=='collect_greenhouse'
    qonto = route.adapter=='collect_ashby' and lease['source']=='Qonto'
    inventory_rows = None
    feed = None
    workday = route.adapter=='collect_workday'
    retry_detail = None
    if route.adapter not in PAGED and not (prima or smart or greenhouse or qonto):
        if sample:
            raise ValueError('unsupported sample adapter')
        pair = turn.fetch(route.mapping)
        if (not isinstance(pair,tuple) or len(pair)!=2 or pair[1] is not True
                or not isinstance(pair[0],dict) or not isinstance(pair[0].get('jobs'),list)
                or pair[0].get('coverage')!='VERIFIED' or pair[0].get('failure_kind')
                or pair[0].get('retry_after_at') or pair[0].get('record_errors')):
            return c.accept(turn,lease,route,pair,docs)
        # Single-feed adapters can still have more JD than one turn can reserve.
        feed = pair[0]['jobs']
        inventory_rows = pair[0].get('inventory_count')
    saved = lease['page_cursor']
    state,count = (json.loads(saved),lease['observed']) if saved is not None else ({},0)
    if send is None:
        def send(url,**kwargs):
            return _request(turn,url,**kwargs)

    def failure(code,deadline=0):
        status = 'partial' if saved or count else 'unavailable'
        if lease['attempts']<3 and code in ('HTTP_429','UNREACHABLE','HTTP_5XX','TIMEOUT'):
            status = 'retry'
        return c.finish(turn,lease,status,code,count,deadline)

    try:
        if feed is not None:
            jobs,following = feed,None
        elif smart:
            jobs,following = _smart(route.mapping,state,send)
        elif qonto:
            jobs,following = _qonto(send,docs),None
        elif greenhouse:
            result,valid = turn.fetch(route.mapping)
            if valid is not True or not isinstance(result,dict):
                return c.finish(turn,lease,'integrity','INVALID_RESULT')
            if result.get('coverage')!='VERIFIED' or result.get('failure_kind')=='HTTP_429' or result.get('retry_after_at'):
                # Preserve transport errors and backoff without ingesting unbounded partial rows.
                return c.accept(turn,lease,route,(dict(result,jobs=[]),True),docs)
            if result.get('record_errors') or result.get('failure_kind'):
                return failure('BAD_RECORD')
            total = result.get('inventory_count')
            if (type(total) is not int or total<=0 or not isinstance(result.get('jobs'),list)
                    or len(result['jobs'])>total):
                return failure('SCHEMA_CHANGED')
            jobs,following = result['jobs'],None
        elif prima:
            jobs,following = _prima(turn,route,lease),None
        elif workday:
            marker = state.pop('detail_retry',None)
            # Re-read inventory first on the last attempt to preserve partial observation.
            if marker is not None and lease['attempts']<3:
                try:
                    retry_detail = _workday_retry(turn,lease,docs,marker)
                except details.Throttled as exc:
                    return failure('HTTP_429',exc.deadline)
            total,jobs = _workday(route.mapping,state.get('offset',0),send)
            if (state.get('offset') and type(total) is int and total>0
                    and total!=state.get('total')):
                return failure('INVENTORY_DRIFT')
            following = _next(state,total,jobs)
        else:
            embedded = {}
            jobs,following = _amazon(state,send,embedded)
            original = docs.load
            def load(key,job):
                try:
                    return _amazon_text(embedded[key],job,key.removeprefix('Amazon::'))
                except FileNotFoundError:
                    return original(key,job)
            docs.load = load
        found,errors = c.normalize(route,jobs)
    except requests.RequestException as exc:
        status = getattr(exc.response,'status_code',0)
        if status==429:
            deadline = c.retry_deadline(collector.throttle_deadline(exc,collector.utc_now()))
            return failure('HTTP_429',deadline)
        if status==403:
            return failure('HTTP_403')
        return failure('HTTP_5XX' if status>=500 else 'UNREACHABLE')
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,collector.CollectorError):
        return failure('SCHEMA_CHANGED')
    if sample and not prima:
        found,slots = _sample(turn,lease,found)
    if not sample and (feed is not None or qonto or smart):
        # Re-read the same inventory page on continuation. Never persist postings in D1.
        # Refuse to skip a changed prefix. A new snapshot is needed on drift.
        keys = sorted(found)
        stamp = sha256(b.encode([(k,found[k][0]['fingerprint']) for k in keys]).encode()).hexdigest()
        if state.get('stamp',stamp)!=stamp:
            return failure('INVENTORY_DRIFT')
        start = state.get('index',0)
        if start+20<len(keys):
            following = dict(state,index=start+20,stamp=stamp)
        elif following:
            following.pop('index',None)
            following.pop('stamp',None)
        found = {k:found[k] for k in keys[start:start+20]}
    if inventory_rows is None:
        inventory_rows = len(jobs)
    if type(inventory_rows) is not int or inventory_rows<len(jobs):
        return failure('INVALID_COUNT')
    if state.get('index',0)>0:
        inventory_rows = 0  # Re-reading a large feed is not additional coverage.
    blocked = None
    if workday:
        load_detail = docs.load
        detail_slots = 20 - int(retry_detail is not None)

        def load(key,job):
            nonlocal blocked,detail_slots
            marker = (key,job['fingerprint'])
            if retry_detail and retry_detail[:2]==marker:
                if retry_detail[2] is None:
                    raise FileNotFoundError('detail unavailable')
                return retry_detail[2]
            # A changed full page can invalidate the probe and need 20 new GETs.
            # Leave any excess JD to the regular missing-document queue.
            if detail_slots==0:
                raise FileNotFoundError('deferred detail')
            detail_slots -= 1
            try:
                return load_detail(key,job)
            except details.Throttled:
                blocked = marker
                raise

        docs.load = load
    bad,deadline = c.ingest(turn,lease,found,docs)
    if deadline:
        if blocked and lease['attempts']==1:
            # Keep the same inventory offset and coverage counters until revalidation.
            turn(b.command(WORKDAY_RETRY_SAVE,lease['token'],b.encode(state),*blocked))
        return failure('HTTP_429',deadline)
    count = slots if sample and not prima else count+len(found)
    if errors or bad:
        return failure('BAD_RECORD')
    if sample and (count>=4 or following is None):
        return c.finish(turn,lease,'partial','SAMPLE',count)
    if sample:
        # Sample pages are excluded from the full-inventory counters.
        turn(b.command("INSERT INTO jw_advance(token,cursor,observed) VALUES(?,?,cast(? AS INTEGER))",
                       lease['token'],b.encode(following),count))
    else:
        turn(b.command(ADVANCE,lease['token'],'' if following is None else b.encode(following),
                       count,inventory_rows))
    if following is None:
        return dict(source=lease['source'],outcome='ok',code='VERIFIED',observed=count,cooldown=None)
    return dict(source=lease['source'],outcome='waiting',code='CONTINUE',observed=count)


def recover_amazon(turn, day, routes):
    """One bounded Milan inventory read for unresolved identities. No new observations."""
    route = routes['Amazon']
    missing = turn(b.command("""SELECT j.id,j.revision,j.fp FROM jw_item j
      JOIN jw_fetch f ON f.source='Amazon' AND f.day=j.day
      WHERE j.day=? AND j.state='missing' AND j.info->>'$.company'='Amazon'
        AND j.info->>'$.market'='milan' AND j.info->>'$.document' IS NULL
        AND f.route=? AND f.outcome='partial' AND f.code='SAMPLE' LIMIT 4""",day,route.signature))
    if not missing or turn(b.command(details.PAUSED,route.bucket,route.bucket)):
        return []
    def send(url,**kwargs):
        return _request(turn,url,**kwargs)
    city = list(collector.AMAZON_TARGETS).index('Milan')
    try:
        _,state = _amazon(dict(city=city),send)
        embedded = {}
        jobs,_ = _amazon(state,send,embedded)
    except requests.RequestException as exc:
        if getattr(exc.response,'status_code',0)==429:
            until = c.retry_deadline(collector.throttle_deadline(exc,collector.utc_now()))
            turn(b.command(details.PAUSE,route.bucket,until))
        return []
    found,_ = c.normalize(route,jobs)
    docs = turn.documents(routes)
    docs.load = lambda key,job: _amazon_text(embedded[key],job,key.removeprefix('Amazon::'))
    return [docs.repair(row['id'],row['revision']) for row in missing
            if row['id'] in found and found[row['id']][0]['fingerprint']==row['fp']]
