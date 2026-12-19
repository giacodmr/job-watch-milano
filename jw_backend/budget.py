"""Opt-in, shared admission for short, isolated Job Watch turns on Workers Free."""
from dataclasses import asdict, dataclass, fields
from threading import Lock
from time import monotonic, sleep
from uuid import uuid4
from urllib.parse import urlsplit

import collector
from . import backend as b, collection, details, postings
from .archive import Archive
from .service import Paused, Unconfirmed


@dataclass(frozen=True)
class Units:
    reads: int = 0          # D1 rows, not query count
    writes: int = 0
    gets: int = 0           # KV keys
    puts: int = 0
    deletes: int = 0
    storage: int = 0        # new KV bytes, no credit for deletes
    growth: int = 0         # new D1 bytes
    api: int = 0            # D1 + KV REST attempts
    inventory: int = 0      # outbound inventory attempts, including retry allowance
    detail: int = 0

    def __post_init__(self):
        if any(type(n) is not int or n < 0 or n > 10**10 for n in asdict(self).values()):
            raise ValueError('invalid budget units')


# Project ceilings, not extra entitlements. Leave room for administration and drift.
FREE = Units(5_000_000,100_000,100_000,1_000,1_000,1_000_000_000,500_000_000,1200,0,0)
CEILING = Units(4_000_000,80_000,80_000,800,800,800_000_000,400_000_000,900,5000,2000)


@dataclass(frozen=True)
class Snapshot:
    """Trusted runner input. Outside includes other workloads' usage and reserved headroom."""
    plan: str
    observed: int
    outside: Units
    database_bytes: int
    account_bytes: int
    kv_bytes: int

    def caps(self):
        if self.plan != 'workers_free':
            raise Paused('Workers Free not confirmed')
        if (not isinstance(self.outside, Units) or
                any(type(n) is not int or not 0 <= n <= 10**10
                    for n in (self.observed,self.database_bytes,self.account_bytes,self.kv_bytes))
                or self.database_bytes > self.account_bytes):
            raise ValueError('invalid usage snapshot')
        available = asdict(FREE)
        available['growth'] = min(500_000_000-self.database_bytes,5_000_000_000-self.account_bytes)
        available['storage'] -= self.kv_bytes
        for key in ('inventory','detail'):
            available[key] = getattr(CEILING,key)
        return {key:max(0,min(getattr(CEILING,key),value-getattr(self.outside,key)))
                for key,value in available.items()}


# Only static dataclass field names enter SQL. All numbers and times are bound.
# Count the entire reservation until five minutes after its last possible use.
def _condition(name):
    period = 'expires>=unixepoch()-300' if name == 'api' else "started>=unixepoch('now','start of day')"
    path = "'$." + name + "'"
    return f"""coalesce(sum(units->>{path}) FILTER(WHERE {period}),0) + (?2->>{path})
        <= min(?3->>{path},coalesce(min(caps->>{path}) FILTER(WHERE {period}),?3->>{path}))"""


RESERVE = """INSERT INTO jw_budget(token,started,expires,units,caps)
SELECT ?1,unixepoch(),unixepoch()+240,?2,?3 FROM (
 SELECT count(*) FILTER(WHERE expires>=unixepoch()-1) AS active,
        coalesce(max(blocked),0) AS frozen,
        """ + '\n    AND '.join(_condition(f.name) for f in fields(Units)) + """ AS fits
 FROM jw_budget WHERE started>=min(unixepoch('now','start of day'),unixepoch()-540)
)
WHERE cast(?4 AS INTEGER) BETWEEN max(unixepoch()-300,unixepoch('now','start of day')) AND unixepoch()
  AND unixepoch()+270<unixepoch('now','start of day','+1 day')
  AND active<4 AND frozen=0 AND fits
RETURNING token,started,expires"""
BLOCK = 'UPDATE jw_budget SET blocked=1 WHERE token=?'
SETTLE = """UPDATE jw_budget SET units=?2, expires=unixepoch()
 WHERE token=?1 AND blocked=0 AND expires>unixepoch()
 AND NOT EXISTS (SELECT 1 FROM json_each(units) j
                 WHERE json_extract(?2,'$.'||j.key) IS NULL
                    OR json_extract(?2,'$.'||j.key)>j.value)
 RETURNING token"""
PURGE = "DELETE FROM jw_budget WHERE started<unixepoch('now','start of day','-2 days')"
# The admission query, possible emergency stop and metadata variance have reserved room.
CONTROL = dict(api=2, reads=2048, writes=16, growth=16384)


def _charge(units):
    requested = asdict(units)
    for k,v in CONTROL.items():
        requested[k] += v
    return requested


def admission(snapshot, units, token):
    caps = snapshot.caps()
    if not isinstance(units,Units) or not any(asdict(units).values()):
        raise ValueError('empty turn')
    requested = _charge(units)
    if any(n > caps[k] for k,n in requested.items()):
        raise Paused('insufficient account headroom')
    return b.command(RESERVE, token, b.encode(requested), b.encode(caps), snapshot.observed)


def _metrics(meta):
    names = ('rows_read','rows_written','size_after')
    if not isinstance(meta,dict) or any(type(meta.get(k)) is not int or meta[k]<0 for k in names):
        raise Paused('missing D1 metering')
    return tuple(meta[k] for k in names)


def reserve(client, store, snapshot, units, *, day=None):
    """One fresh token per attempt. A timeout is charged, never replay a local balance."""
    token = (day+'/' if day else '') + uuid4().hex
    request = admission(snapshot, units, token)
    start = monotonic()
    rows, meta = client.measured(request)
    if not rows:
        raise Paused('capacity unavailable or stale snapshot')
    if len(rows)!=1 or rows[0].get('token')!=token:
        raise Unconfirmed('unconfirmed reservation')
    reads, writes, size = _metrics(meta)
    if (reads > CONTROL['reads'] or writes > CONTROL['writes']
            or size > min(500_000_000,5_000_000_000-snapshot.account_bytes+snapshot.database_bytes)):
        client(b.command(BLOCK,token))
        raise Paused('control cost exceeded')
    turn = Turn(client,store,token,units,start+240,size)
    turn.caps = snapshot.caps()
    return turn


METERED = postings.ADAPTERS | {'collect_lever','collect_smartrecruiters',
                               'collect_greenhouse','collect_workday'}


class Turn:
    """A local balance backed by a durable reservation. No serialization or reuse after restart."""
    def __init__(self, client, store, token, units, deadline, size):
        self._client, self._store, self._token = client, store, token
        self._deadline, self._size = deadline, size
        self._lock, self._dispatch = Lock(), Lock()
        self._remaining = asdict(units)
        self._used = asdict(Units())
        self._next, self._stop = 0, False

    @property
    def used(self):
        with self._lock:
            return Units(**self._used)

    def spend(self, **cost):
        with self._lock:
            if (self._stop or monotonic() >= self._deadline or
                    any(type(v) is not int or v<0 or v>self._remaining[k] for k,v in cost.items())):
                self._stop = True
                raise Paused('turn stopped or exhausted')
            for k,v in cost.items():
                self._remaining[k] -= v
                self._used[k] += v

    def finish(self):
        """Close once after all work joins. Never refund a crashed or uncertain turn."""
        with self._dispatch:
            with self._lock:
                if self._stop or monotonic() >= self._deadline:
                    raise Paused('closed turn')
                self._stop = True
                used = Units(**self._used)
            result = self._client(b.command(SETTLE,self._token,b.encode(_charge(used))))
            if result != [dict(token=self._token)]:
                raise Unconfirmed('settlement not confirmed')
            return used

    def _api(self, **cost):
        # At most four admitted turns, each pacing its serialized Cloudflare dispatch.
        delay = self._next - monotonic()
        if delay > 0:
            sleep(delay)
        self.spend(api=1, **cost)
        self._next = monotonic()+0.04

    def __call__(self, request):
        with self._dispatch:
            if not self._remaining['reads'] or not self._remaining['writes'] or not self._remaining['growth']:
                self._stop = True
                raise Paused('D1 headroom exhausted')
            self._api()
            try:
                rows, meta = self._client.measured(request)
                reads,writes,size = _metrics(meta)
                cost = dict(reads=reads,writes=writes,growth=max(0,size-self._size))
                if any(n > self._remaining[k] for k,n in cost.items()):
                    raise Paused('measured D1 overrun')
            except Paused:
                self._stop = True
                self._client(b.command(BLOCK,self._token))
                raise
            except Unconfirmed:
                self._stop = True
                raise
            self.spend(**cost)
            self._size = max(self._size,size)
            return rows

    def _kv(self, operation, args, **cost):
        with self._dispatch:
            self._api(**cost)
            try:
                return operation(*args)
            except Unconfirmed:
                self._stop = True
                raise

    def put(self, handle, data):
        return self._kv(self._store.put,(handle,data),puts=1,storage=len(data)+len(handle))

    def get(self, handle):
        return self._kv(self._store.get,(handle,),gets=1)

    def delete(self, handle):
        return self._kv(self._store.delete,(handle,),deletes=1)

    def documents(self, routes):
        return Archive(self,self,details.details(self,routes,before=lambda:self.spend(detail=1)))

    def fetch(self, mapping):
        # Only reviewed parsers using the thread-local HTTP session.
        # Reserve all configured retries before each send, including each redirect.
        adapter = collector.choose(mapping).__name__
        if adapter not in METERED:
            raise Paused('unmetered adapter')
        host = urlsplit(mapping['ats'].get('inventory_url') or '').hostname
        deadline = None
        session = collector.get_session()
        send = session.send

        def guarded(request, **kwargs):
            nonlocal deadline
            if deadline:
                raise collector.NotCheckable('inventory paused')
            if adapter in postings.ADAPTERS:
                target = urlsplit(request.url)
                if target.scheme!='https' or target.netloc!=host:
                    raise collector.NotCheckable('inventory host changed')
            self.spend(inventory=3)
            response = send(request, **kwargs)
            if response.status_code == 429:
                deadline = collector.throttle_deadline(
                    collector.requests.HTTPError(response=response),collector.utc_now())
            return response

        session.send = guarded
        try:
            result = collector.collect_company(mapping)
            self.spend()  # The legacy collector catches transport exceptions.
            if deadline:
                result[0].update(failure_kind='HTTP_429',retry_after_at=deadline)
            return result
        finally:
            session.send = send

    def collect(self, day, routes, *, workers=1, limit=1):
        return collection.collect(self,day,routes,self.documents(routes),
                                  workers=workers,limit=limit,fetch=self.fetch)
