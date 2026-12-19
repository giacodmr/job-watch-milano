"""Private, bounded runner. No public socket, scheduler, secret in a packet, or delivery."""
from dataclasses import asdict, replace
import socket
import struct
from time import monotonic

from jd_retry import MAX_ATTEMPTS
from . import archive, backend as b, budget, collection, daily, pages, pilot
from . import queries as q, semantic, service, usage

ACTIVE = """SELECT batch FROM jw_packet p
 WHERE reply IS NULL AND expires>unixepoch()
 AND n=(SELECT count(*) FROM jw_item j WHERE j.lease=p.token AND j.expires>unixepoch()
        AND j.lane='daily' AND j.state IN ('pending','review'))
 ORDER BY expires,batch LIMIT 1"""
STATUS = """SELECT s.source,s.status,f.code,f.observed,f.attempts,f.expires,
 s.retry_at,c.pages,c.cursor->>'$.offset' AS position,c.cursor->>'$.total' AS total
 FROM jw_source s JOIN jw_fetch f USING(day,source) LEFT JOIN jw_cursor c USING(day,source)
 WHERE s.day=? ORDER BY f.priority"""
EDITION = 'SELECT day,sealed,partial,selected,delivery FROM jw_day WHERE day=?'
RECOVERY = """SELECT count(*) AS tracked,
 count(*) FILTER(WHERE failures>=cast(? AS INTEGER)) AS exhausted,
 min(CASE WHEN failures<cast(? AS INTEGER) THEN due END) AS next_retry
 FROM jw_recovery"""
TARGETS = ('Mastercard','Amazon','Prima Assicurazioni','Visa','Nike')
EXTENSION = {'Qonto':'collect_lever','Wise':'collect_smartrecruiters',
             'Roland Berger':'collect_smartrecruiters','Scalapay':'collect_greenhouse',
             'N26':'collect_greenhouse','Adyen':'collect_greenhouse'}


def shortlist(root=None, *, companies=TARGETS):
    """Fixed allowlist, at most five companies per isolated edition."""
    if (not isinstance(companies,(tuple,list)) or not 1<=len(companies)<=5
            or len(set(companies))!=len(companies)):
        raise service.Paused('invalid pilot size')
    routes = collection.registry(root)
    result = {}
    for name in companies:
        route = routes.get(name)
        expected = EXTENSION.get(name)
        if name in TARGETS:
            expected = {'Amazon':'collect_amazon','Prima Assicurazioni':'collect_prima_official'}.get(
                name,'collect_workday')
        if not route or not expected or route.adapter!=expected:
            raise service.Paused('pilot mapping changed')
        if name=='Qonto':
            # Only the pilot follows the new board. Never change the legacy registry in place.
            ats = dict(family='Ashby',tenant='qonto',inventory_url='https://jobs.ashbyhq.com/qonto')
            route = replace(route,adapter='collect_ashby',bucket='api.ashbyhq.com',
                            mapping=dict(route.mapping,ats=ats))
        result[name] = replace(route,mapping=dict(route.mapping,jw_sample=True))
    return result


def remote(account, database, namespace, *, d1_token, kv_token, analytics_token,
           plan, margin, units):
    """For the isolated operator process only. Plan must be independently verified."""
    client = service.D1(account,database,d1_token)
    store = archive.KV(account,namespace,kv_token)
    read = usage.analytics(analytics_token)
    return Runner(client,store,lambda:usage.snapshot(
        read,account,database,namespace,plan=plan,margin=margin),units)


def compare_sample(turn, day, reference):
    """Compare a separately adjudicated in-memory sample, never treat missing as rejected."""
    if (not isinstance(reference,dict) or not 10<=len(reference)<=20
            or any(type(k) is not str or type(v) is not bool for k,v in reference.items())):
        raise ValueError('10-20 independently labelled keys required')
    rows = turn(b.command("""SELECT id,state FROM jw_item
      WHERE day=? AND id IN (SELECT value FROM json_each(?))""",day,b.encode(list(reference))))
    states = {row['id']:row['state'] for row in rows}
    counts = dict(tp=0,tn=0,fp=0,fn=0,unresolved=0)
    for key,expected in reference.items():
        state = states.get(key,'absent')
        if state=='keep':
            counts['tp' if expected else 'fp'] += 1
        elif state is None:
            counts['fn' if expected else 'tn'] += 1
        else:
            counts['unresolved'] += 1
    return counts


class Runner:
    def __init__(self, client, store, measure, units):
        self.client,self.store = client,store
        self.measure,self.units = measure,units

    def turn(self, operation, *, day=None):
        return budget.reserve(self.client,self.store,self.measure(),self.units[operation],day=day)

    def tick(self, day, routes):
        """One operator invocation. Reconcile before planning, even after an uncertain ACK."""
        start = monotonic()
        turn = self.turn('tick')
        current = turn(b.command(q.HEALTH))
        if current and current[0]['day']<day:
            day = current[0]['day']
        if current and current[0]['day']!=day:
            turn.finish()
            raise service.Paused('resume the open edition first')
        if current:
            manifest = turn(b.command('SELECT source,route FROM jw_fetch WHERE day=?',day))
            if {r['source']:r['route'] for r in manifest}!={k:v.signature for k,v in routes.items()}:
                turn.finish()
                raise service.Paused('resume with the original source manifest')
        if not current and not turn(b.command(EDITION,day)):
            turn(collection.start(day,routes))
        health = turn(b.command(q.HEALTH))
        retry,source = 'idle',None
        if health:
            if health[0]['missing']:
                retry = pilot.retry_one(turn,turn.documents(routes),day)
            if health[0]['blockers']:
                source = pages.collect(turn,day,routes)
            turn(b.command(q.SEAL,day))
        status = self.status(turn,day)
        return dict(**status,retry=retry,source=source,used=asdict(turn.finish()),
                    seconds=round(monotonic()-start,3))

    def advance(self, day, routes, *, turns=12):
        """Bounded operator loop. Stop at a reader, timer, error or quota boundary."""
        if type(turns) is not int or not 1<=turns<=100:
            raise ValueError('invalid turn bound')
        stats = []
        for _ in range(turns):
            result = self.tick(day,routes)
            day = result['edition'][0]['day']
            stats.append(dict(seconds=result['seconds'],used=result['used']))
            if not result['health']:
                reason = 'sealed'
                break
            health = result['health'][0]
            if health['work']:
                reason = 'evaluate'
                break
            if result['source'] is None and result['retry']=='idle':
                reason = ('exhausted' if result['recovery']['exhausted'] else
                          'integrity' if any(r['status']=='integrity' for r in result['sources'])
                          else 'waiting')
                break
        else:
            reason = 'turn_limit'
        return dict(stop=reason,status=result,turns=stats)

    @staticmethod
    def status(turn,day):
        return dict(edition=turn(b.command(EDITION,day)),health=turn(b.command(q.HEALTH)),
                    sources=turn(b.command(STATUS,day)),
                    recovery=turn(b.command(RECOVERY,MAX_ATTEMPTS-1,MAX_ATTEMPTS-1))[0])

    def maintain(self, *, day=None):
        turn = self.turn('maintain',day=day)
        removed = turn.documents({}).sweep(limit=20)
        for sql in (semantic.PURGE,q.PURGE,budget.PURGE):
            turn(b.command(sql))
        return dict(removed=removed,used=asdict(turn.finish()))

    def preview(self, day=None):
        turn = self.turn('preview')
        report = daily.preview(turn,day=day)
        if report is not None:
            report['sources'] = turn(b.command(STATUS,report['day']))
        turn.finish()
        return report

    def reader(self, raw, *, day=None):
        """Only two accepted inputs. The host gives the reader no operator commands."""
        if raw=='NEXT':
            turn = self.turn('next',day=day)
            previous = turn(b.command(ACTIVE))
            read = turn.documents({}).read
            try:
                packet = (semantic.resume(turn,read,previous[0]['batch']) if previous
                          else semantic.issue(turn,read,size=5))
            except ValueError:
                turn.finish()
                raise
            turn.finish()
            return packet
        semantic._parse(raw)  # Reject unknown verbs and malformed envelopes before reserving.
        receipt = pilot.receive(self.client,self.store,self.measure(),self.units['answer'],raw,day=day)
        return {key:receipt[key] for key in ('confirmed','digest')}


def serve_one(runner, channel, *, reader_uid):
    """One bounded frame on an inherited Linux AF_UNIX stream. No terminal or stdout."""
    if channel.family!=socket.AF_UNIX or channel.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_STREAM:
        raise PermissionError('private stream required')
    cred = channel.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i'))
    pid,uid,_ = struct.unpack('3i',cred)
    if pid<=0 or uid!=reader_uid:
        raise PermissionError('unauthorized peer')
    channel.settimeout(15)
    with channel.makefile('rb') as stream:
        raw = stream.readline(semantic.MAX_REPLY+2)
        try:
            if not raw.endswith(b'\n') or len(raw)>semantic.MAX_REPLY+1:
                raise ValueError
            response = runner.reader(raw[:-1].decode('utf-8'))
        except (ValueError,RecursionError):
            response = dict(error='INVALID_REPLY')
        except service.Unconfirmed:
            response = dict(error='UNCONFIRMED')
        except service.Paused:
            response = dict(error='PAUSED')
        channel.sendall(b.encode(response).encode()+b'\n')


def main():
    """Run one private operator action or one reader request with inherited descriptors only."""
    from . import operations
    import argparse
    import json
    import os
    from datetime import datetime
    from zoneinfo import ZoneInfo
    parser = argparse.ArgumentParser(description='Private Job Watch operator, no provisioning or delivery')
    parser.add_argument('action',choices=['daily','monitor','advance','reader','maintain','preview','status'])
    parser.add_argument('--day',default=datetime.now(ZoneInfo('Europe/Rome')).date().isoformat())
    parser.add_argument('--company',action='append')
    parser.add_argument('--config-fd',required=True,type=int)
    parser.add_argument('--channel-fd',required=True,type=int)
    args = parser.parse_args()
    if min(args.config_fd,args.channel_fd)<3 or args.channel_fd==args.config_fd:
        parser.error('separate inherited descriptors required')
    with os.fdopen(args.config_fd,'rb') as stream:
        config = json.load(stream)
    reader_uid = config.pop('reader_uid')
    if type(reader_uid) is not int or reader_uid in (0,os.getuid()):
        raise PermissionError('separate unprivileged reader required')
    config['units'] = {k:budget.Units(**v) for k,v in config['units'].items()}
    config['margin'] = budget.Units(**config['margin'])
    host = remote(**config)
    if args.action=='reader':
        with socket.socket(fileno=args.channel_fd) as channel:
            serve_one(host,channel,reader_uid=reader_uid)
        return
    with os.fdopen(args.channel_fd,'wb') as out:
        if out.isatty():
            raise PermissionError('private channel required')
        if args.action=='daily':
            value = operations.supervise(host,operations.routes_for(args.company),day=args.day)
        elif args.action=='monitor':
            turn = host.turn('preview')
            value = operations.report(turn,args.day)
            turn.finish()
        elif args.action=='advance':
            value = host.advance(args.day,shortlist(companies=args.company or TARGETS))
        elif args.action=='status':
            turn = host.turn('preview')
            value = host.status(turn,args.day)
            turn.finish()
        elif args.action=='maintain':
            value = host.maintain()
        else:
            value = host.preview(args.day)
        out.write(b.encode(value).encode()+b'\n')


if __name__=='__main__':
    try:
        main()
    except service.Paused:
        raise SystemExit('PAUSED') from None
    except service.Unconfirmed:
        raise SystemExit('UNCONFIRMED') from None
    except Exception:
        raise SystemExit('RUNNER_ERROR') from None
