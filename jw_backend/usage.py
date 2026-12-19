"""Read-only account measurements for a trusted runner. Never assume a missing counter is zero."""
from dataclasses import asdict
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
import json
import re
import time

from . import budget, service

QUERY = """query Usage($tag:String!,$day:Date!) {
 viewer { accounts(filter:{accountTag:$tag}) {
 d1AnalyticsAdaptiveGroups(limit:1,filter:{date:$day}){sum{rowsRead rowsWritten}}
 kvOperationsAdaptiveGroups(limit:20,filter:{date:$day}){dimensions{actionType} sum{requests}}
 kvStorageAdaptiveGroups(limit:1000,filter:{date:$day}){dimensions{namespaceId} max{byteCount}}
 }}}"""


def _list(data, field):
    rows = data['result']
    if (data['success'] is not True or len(rows)!=data['result_info']['total_count']
            or len({r[field] for r in rows})!=len(rows)):
        raise ValueError('incomplete account list')
    return rows


def _count(n):
    if type(n) is not int or n<0:
        raise ValueError('missing counter')
    return n


def snapshot(request, account, database, namespace, *, plan, margin, now=None):
    """request returns (envelope, Ratelimit header). Input plan is an independent attestation."""
    observed = int(time.time()) if now is None else now
    day = datetime.fromtimestamp(observed,timezone.utc).date().isoformat()
    if plan!='workers_free' or not isinstance(margin,budget.Units):
        raise service.Paused('Free plan and explicit margin required')
    prefix = '/accounts/'+account
    try:
        data,_ = request('/graphql',dict(query=QUERY,variables=dict(tag=account,day=day)))
        spaces = _list(request(prefix+'/storage/kv/namespaces')[0],'id')
        catalog,rate = request(prefix+'/d1/database')
        dbs = _list(catalog,'uuid')
        sizes = {r['uuid']:_count(r['file_size']) for r in dbs}
        ids = {r['id'] for r in spaces}
        if namespace not in ids or database not in sizes:
            raise ValueError
        if data.get('errors'):
            raise ValueError
        group, = data['data']['viewer']['accounts']
        d1, = group['d1AnalyticsAdaptiveGroups']
        costs = dict(reads=_count(d1['sum']['rowsRead']),writes=_count(d1['sum']['rowsWritten']))
        actions = group['kvOperationsAdaptiveGroups']
        if not actions or len(actions)>=20:
            raise ValueError
        # A nonempty, complete grouped result only includes actions with activity.
        for r in actions:
            kind = {'read':'gets','write':'puts','delete':'deletes','list':None}[r['dimensions']['actionType']]
            if kind:
                costs[kind] = costs.get(kind,0)+_count(r['sum']['requests'])
        storage = group['kvStorageAdaptiveGroups']
        if {s['dimensions']['namespaceId'] for s in storage}!=ids or len(storage)!=len(ids):
            raise ValueError
        size = sum(_count(s['max']['byteCount']) for s in storage)
        remaining = [int(x) for x in re.findall(r'(?:^|;)\s*r=(\d+)(?=;|,|$)',rate or '')]
        if not remaining or min(remaining)>budget.FREE.api:
            raise ValueError
        costs['api'] = budget.FREE.api-min(remaining)
        outside = budget.Units(**{k:n+costs.get(k,0) for k,n in asdict(margin).items()})
        return budget.Snapshot(plan,observed,outside,sizes[database],sum(sizes.values()),size)
    except (KeyError,ValueError,TypeError,AttributeError,IndexError):
        raise service.Paused('incomplete Cloudflare usage or rate headers') from None


def analytics(token):
    """Dedicated runner-only analytics token. Never return credentials, redirects or API errors."""
    def request(path, body=None):
        conn = HTTPSConnection('api.cloudflare.com',timeout=15)
        try:
            conn.request('POST' if body else 'GET','/client/v4'+path,
                         json.dumps(body) if body else None,
                         {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
            response = conn.getresponse()
            if response.status!=200:
                raise service.Paused('usage endpoint unavailable')
            return json.loads(response.read()),response.getheader('Ratelimit')
        except (ValueError,OSError,HTTPException):
            raise service.Paused('usage measurement unavailable') from None
        finally:
            conn.close()
    return request
