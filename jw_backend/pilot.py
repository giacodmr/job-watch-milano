"""One explicitly invoked, resumable pilot cycle. No cron, production binding or delivery."""
from dataclasses import asdict
from uuid import uuid4

from jd_retry import MAX_ATTEMPTS
from . import backend as b, budget, details, queries as q, semantic, service

# Retain the existing attempt ceiling. Only confirmed misses count.
TAKE = """INSERT INTO jw_recovery(revision,token,due)
SELECT j.revision,?1,unixepoch()+300
FROM jw_item j JOIN jw_source s ON s.day=j.day AND s.source=j.info->>'$.company'
JOIN jw_day d ON d.day=j.day LEFT JOIN jw_recovery r ON r.revision=j.revision
WHERE j.state='missing' AND j.lane='daily' AND d.sealed IS NULL AND j.day=?2
 AND s.status IN ('ok','partial','unavailable')
 AND coalesce(r.due,0)<=unixepoch() AND coalesce(r.failures,0)<cast(?3 AS INTEGER)
ORDER BY coalesce(r.due,0),j.id LIMIT 1
ON CONFLICT(revision) DO UPDATE SET token=excluded.token,due=excluded.due
RETURNING revision,failures"""
LOOKUP = """SELECT id FROM jw_item WHERE revision=? AND state='missing'"""
MISS = """UPDATE jw_recovery SET token=NULL,failures=failures+1,
 due=unixepoch()+min(3600,900*(1<<failures))
 WHERE token=? AND due>unixepoch() RETURNING failures"""
WAIT = """UPDATE jw_recovery SET token=NULL,due=max(unixepoch()+900,cast(?2 AS INTEGER))
 WHERE token=?1 AND due>unixepoch() RETURNING due"""
EXHAUSTED = """SELECT count(*) AS n FROM jw_recovery WHERE failures>=cast(? AS INTEGER)"""


def retry_one(turn, documents, day):
    """Retry a single eligible description. Terminal decisions remain explicit."""
    token = uuid4().hex
    rows = turn(b.command(TAKE,token,day,MAX_ATTEMPTS-1))
    if not rows:
        return 'idle'
    revision = rows[0]['revision']
    current = turn(b.command(LOOKUP,revision))
    if not current:
        return 'stale'
    try:
        outcome = documents.repair(current[0]['id'],revision)
    except details.Throttled as exc:
        turn(b.command(WAIT,token,exc.deadline))
        return 'throttled'
    if outcome in ('missing','changed'):
        count = turn(b.command(MISS,token))
        if not count:
            return 'stale'
        if count[0]['failures'] >= MAX_ATTEMPTS-1:
            return 'exhausted'
    return outcome


def step(client, store, snapshot, units, day, routes, evaluate):
    """Run after explicit collection.start. No implicit plan, send or terminal rejection."""
    turn = budget.reserve(client,store,snapshot,units)
    health = turn(b.command(q.HEALTH))
    if not health or health[0]['day'] != day:
        turn.finish()
        raise service.Paused('requested edition is not active')
    documents = turn.documents(routes)
    # Clear previous garbage even if subsequent work is interrupted.
    removed = documents.sweep()
    retry = retry_one(turn,documents,day) if health[0]['missing'] else 'idle'
    sources = turn.collect(day,routes,workers=1,limit=1)
    # A deferred reader claims work separately. A queued item still blocks SEAL.
    result = (service.process(turn,documents.read,evaluate,max_batches=1)
              if evaluate is not None else dict(confirmed=0))
    exhausted = turn(b.command(EXHAUSTED,MAX_ATTEMPTS-1))[0]['n']
    sealed = turn(b.command(q.SEAL,day))
    remaining = turn(b.command(q.HEALTH))
    used = turn.finish()
    return dict(collected=len(sources),confirmed=result['confirmed'],removed=removed,
                retry=retry,exhausted=exhausted,sealed=bool(sealed),health=remaining,
                used=asdict(used))


def present(client, store, snapshot, units, *, batch=None, size=5, lane='daily'):
    """Finish the budget turn before ChatGPT reads. Only the packet goes to the reader."""
    turn = budget.reserve(client,store,snapshot,units)
    reader = turn.documents({}).read
    packet = (semantic.issue(turn,reader,size=size,lane=lane) if batch is None
              else semantic.resume(turn,reader,batch))
    used = turn.finish()
    return packet,asdict(used)


def receive(client, store, snapshot, units, raw, *, day=None):
    """Use a fresh reservation. No collector, delivery or sealing during retries."""
    turn = budget.reserve(client,store,snapshot,units,day=day)
    try:
        receipt = semantic.accept(turn,turn.documents({}).read,raw)
    except ValueError:
        # Invalid model output must not burn the unused quota for a whole turn.
        turn.finish()
        raise
    health = turn(b.command(q.HEALTH))
    return dict(**receipt,health=health,used=asdict(turn.finish()))
