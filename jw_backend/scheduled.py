"""One operator-supervised, disposable connector pilot. Never run on production resources."""
import json
import re
import sys
import time
from dataclasses import replace

from . import archive, backend as b, budget, collection, daily, pages, pilot, queries as q
from . import operations, runner, semantic, service

SOURCES = ('Amazon','Roland Berger','Scalapay','Adyen','Qonto')
LIMIT = budget.Units(reads=60000,writes=1500,gets=12,puts=4,deletes=20,
                     storage=600000,growth=1000000,api=80,inventory=24,detail=5)
FIELDS = ('score','reason','evidence','cv','seniority','salary','career','ambition','screening','growth')
DEFAULTS = dict(years=None,years_quote=None,salary_ceiling=None,pay_quote=None,
                ambiguous_pay=False,excluded=False)


def exchange(op, data):
    # Private host framing only. The supervisor must never print frames or accept SQL from a reader.
    line = json.dumps([op,data],ensure_ascii=True,separators=(',',':'))
    sys.stdout.write(line+'\n')
    sys.stdout.flush()
    reply = sys.stdin.readline(1_500_000)
    if not reply.endswith('\n'):
        raise service.Unconfirmed('interrupted transport')
    try:
        return json.loads(reply,object_pairs_hook=semantic._unique if op=='read' else None)
    except RecursionError:
        if op!='read':
            raise
        raise ValueError('invalid reader JSON') from None


class Connector:
    """No credentials. Only the ephemeral host owns the authenticated connection."""
    def measured(self, request):
        rows,meta = exchange('query',request)
        return rows,meta

    def __call__(self, request):
        return self.measured(request)[0]

    def get(self, key):
        archive.validate(key)
        return exchange('get',key).encode()

    def put(self, key, value):
        archive.validate(key)
        if exchange('put',[key,value.decode()]) is not True:
            raise service.Unconfirmed('unconfirmed write')

    def delete(self, key):
        archive.validate(key)
        if exchange('delete',key) is not True:
            raise service.Unconfirmed('unconfirmed delete')


def _compact_answer(source, values):
    if not isinstance(values,list) or len(values) not in (10,11):
        raise ValueError('expected ten fields plus optional flags')
    extra = values[10] if len(values)==11 else {}
    if not isinstance(extra,dict) or extra.keys()-DEFAULTS.keys():
        raise ValueError('unsupported option')
    item = dict(zip(FIELDS,values[:10],strict=True))
    number = item['evidence']
    quotes = source['quotes']
    if isinstance(number,str) and re.fullmatch('[1-9][0-9]*',number):
        number = next((key for key in quotes if str(key)==number),None)
    if type(number) is not int or number<=0 or number not in quotes:
        raise ValueError('choose an existing integer quote number')
    item['evidence'] = quotes[number]
    return dict(item,ref=source['ref'],**(DEFAULTS | extra))


def _encode_answers(batch, answers):
    return b.encode(dict(schema=semantic.SCHEMA,batch=batch,answers=answers))


def envelope(batch, rows, items):
    if not isinstance(rows,list) or not 1<=len(rows)<=5 or len(rows)!=len(items):
        raise ValueError('invalid count')
    answers = []
    for i,(source,values) in enumerate(zip(items,rows,strict=True),1):
        if type(source['ref']) is not int or source['ref']!=i:
            raise ValueError('invalid reference')
        answers.append(_compact_answer(source,values))
    return _encode_answers(batch,answers)


class CompactReader:
    """Hold decoded rows only while the supervisor retries the same leased batch."""
    def __init__(self):
        self.batch = None
        self.items = {}
        self.answers = {}

    def read(self, packet, attempt, present):
        if attempt==0:
            self.batch = None
            self.answers = {}
            items = excerpts(packet)
            if not 1<=len(items)<=5 or any(type(item['ref']) is not int or item['ref']!=i
                                            for i,item in enumerate(items,1)):
                raise ValueError('invalid reference')
            self.items = {item['ref']:item for item in items}
            self.batch = packet['batch']
        if self.batch!=packet['batch']:
            raise ValueError('invalid repair batch')
        pending = [item for ref,item in self.items.items() if ref not in self.answers]
        if not pending:
            # A server rejection after assembly does not identify a repairable row.
            raise ValueError('reader reply rejected')
        rows = present(dict(batch=self.batch,items=pending,
                            error='INVALID_REPLY' if attempt else None))
        if not isinstance(rows,list) or len(rows)!=len(pending):
            raise ValueError('invalid count')
        for source,values in zip(pending,rows,strict=True):
            try:
                answer = _compact_answer(source,values)
                self._validate_fields(answer)
            except ValueError:
                continue
            self.answers[source['ref']] = answer
        if len(self.answers)!=len(self.items):
            raise ValueError('invalid compact rows')
        return _encode_answers(self.batch,[self.answers[ref] for ref in self.items])

    @staticmethod
    def _validate_fields(answer):
        if type(answer['score']) is not int or not 0<=answer['score']<=100:
            raise ValueError('invalid score')
        b.checked(answer['reason'],500)
        for field in FIELDS[2:]:
            b.checked(answer[field],280)
        for flag in ('ambiguous_pay','excluded'):
            if type(answer[flag]) is not bool:
                raise ValueError('invalid flag')
        for value,quote in (('years','years_quote'),('salary_ceiling','pay_quote')):
            if answer[value] is None and answer[quote] is None:
                continue
            if type(answer[value]) is not int or answer[value]<0:
                raise ValueError('invalid numeric field')
            b.checked(answer[quote],240)
        if answer['ambiguous_pay'] and answer['salary_ceiling'] is not None:
            raise ValueError('ambiguous ceiling')


def excerpts(packet):
    """Only private excerpts reach the chat reader. Acceptance checks the full archived text."""
    items = []
    for item in packet['items']:
        body = item['text']
        # Retain requirements even in long adverts, omit boilerplate and never emit a complete JD.
        stop = max(1,len(body)-max(60,len(body)//12))
        parts = [body[:min(stop,2300)]]
        last = len(parts[0])+1
        for hit in re.finditer(r'qualifications|requirements|requisiti|experience|years|anni|salary|€|what you bring',
                               body,re.I):
            if hit.end()<=len(parts[0])-80:
                continue
            start = max(0,hit.start()-130)
            if start<last:
                continue
            last = min(len(body),start+680)
            parts.append(body[start:last])
            if len(parts)>=5:
                break
        quotes = {}
        for part in parts:
            while part:
                split = part.rfind(' ',120,220) if len(part)>220 else len(part)
                if split<0:
                    split = 220
                segment,part = part[:split].strip(),part[split:].strip()
                if segment:
                    quotes[len(quotes)+1] = segment
        items.append(dict(ref=item['ref'],company=item['company'],title=item['title'],
                          location=item['location'],market=item['market'],quotes=quotes))
    return items


def run(host, day, routes):
    timings = []
    turn = host.turn('tick')
    current = turn(b.command('SELECT source,route FROM jw_fetch WHERE day=?',day))
    if not current:
        turn(collection.start(day,routes))
    elif {r['source']:r['route'] for r in current}!={k:v.signature for k,v in routes.items()}:
        raise service.Paused('manifest changed')
    turn.finish()
    for _ in range(25):
        start = time.monotonic()
        turn = host.turn('tick')
        source = pages.collect(turn,day,routes)
        used = turn.finish()
        if not source:
            break
        timings.append(dict(source,seconds=round(time.monotonic()-start,2),detail=used.detail))
    turn = host.turn('tick')
    health = turn(b.command(q.HEALTH))
    if health and health[0]['missing'] and 'Amazon' in routes:
        pages.recover_amazon(turn,day,routes)
    if health and health[0]['missing']:
        pilot.retry_one(turn,turn.documents(routes),day)
    count = turn(b.command('SELECT count(*) n FROM jw_item'))[0]['n']
    turn.finish()
    if not 10<=count<=20:
        raise service.Paused('sample outside bounds')
    receipts = []
    for _ in range(12):
        packet = host.reader('NEXT')
        if packet is None:
            break
        if not receipts:
            # Drop the packet reference and recover it from the live D1 lease and KV.
            batch = packet['batch']
            del packet
            packet = host.reader('NEXT')
            if not packet or packet['batch']!=batch:
                raise service.Unconfirmed('resume mismatch')
        items = excerpts(packet)
        error = None
        for _ in range(3):
            data = exchange('read',dict(batch=packet['batch'],items=items,error=error))
            try:
                raw = envelope(packet['batch'],data,items)
                receipt = host.reader(raw)
            except ValueError as exc:
                error = str(exc)[:65]
                continue
            if not receipts and host.reader(raw)!=receipt:
                raise service.Unconfirmed('replay mismatch')
            receipts.append(receipt['confirmed'])
            break
        else:
            raise service.Paused('invalid answers: '+error)
    turn = host.turn('preview')
    turn(b.command(q.SEAL,day))
    status = host.status(turn,day)
    first = daily.preview(turn,day=day)
    if first!=daily.preview(turn,day=day):
        raise service.Unconfirmed('inconsistent preview')
    turn.finish()
    removed = host.maintain()['removed']
    return dict(status=status,count=count,receipts=receipts,timings=timings,
                preview=first,removed=removed)


def acceptance(host, day, routes):
    """Same supervisor as daily. Sampling and private numbered excerpts are trial-only."""
    def read(packet,attempt):
        items = excerpts(packet)
        data = exchange('read',dict(batch=packet['batch'],items=items,
                        error='INVALID_REPLY' if attempt else None))
        return envelope(packet['batch'],data,items)

    result = operations.supervise(host,routes,day=day,read=read,trial=True)
    # Scheduler completion is deliberately irrelevant. A sample is always partial.
    result['accepted'] = bool(result.get('sealed') and result.get('delivery')=='ready'
        and result.get('state')=='partial' and 15<=result['observed']<=20
        and not (result['queued'] or result['missing'] or result['unavailable']
                 or result['inconsistent'] or result['more_cleanup'])
        and result['evaluations']-result['second_reads']==result['observed']-result['filtered']
        and result['receipts'] and len(result['sources'])==len(SOURCES)
        and all(r['code']=='SAMPLE' for r in result['sources']))
    return result


def timed_trial(host, config, routes):
    """One optional automatic continuation, inside the original session and quota caps."""
    result = acceptance(host,config['day'],routes)
    due = result.get('next_attempt')
    if (result.get('state') in ('backoff','missing_jd') and type(due) is int
            and time.time()<due<=config['observed']+1500):
        if exchange('wait',due) is not True or time.time()<due:
            raise service.Unconfirmed('timer not confirmed')
        result = acceptance(host,config['day'],routes)
        result['continued'] = True
    return result


# Separate scale mode. Keep the previous trial and its bounds intact.
SCALE = ('Qonto','Adyen','Wise','Scalapay','N26','Roland Berger',
         'Mastercard','Visa','Nike','Amazon')
SCALE_TICK = budget.Units(reads=150000,writes=2500,gets=12,puts=20,deletes=20,
                          storage=2700000,growth=3000000,api=130,inventory=36,detail=20)


def scale(host, day, client, observed):
    # Finish smaller boards before the largest multi-market feed. Tier here only
    # affects the order of collection, never the fit criteria or location policy.
    routes = {k:replace(v,tier=f'{i:02d}') for i,(k,v) in enumerate(
        operations.routes_for(SCALE).items())}
    packets = 0
    limited = False
    reader = CompactReader()

    def room():
        return client.calls<540 and packets<12 and time.time()<observed+1200

    def present(payload):
        nonlocal packets,limited
        # NEXT may cross the soft admission threshold while opening this lease.
        # Finish its first presentation. A repair needs fresh headroom.
        if (packets>=12 or time.time()>=observed+1200
                or (payload['error'] and client.calls>=540)):
            limited = True
            raise ValueError('reader window exhausted')
        packets += 1
        return exchange('read',payload)

    def read(packet,attempt):
        return reader.read(packet,attempt,present)

    result = operations.supervise(host,routes,day=day,read=read,steps=96,window=room)
    if (result.get('sealed') and result['day']<day and room()
            and result['state'] in ('complete','partial') and not result.get('more_cleanup')):
        result = operations.supervise(host,routes,day=day,read=read,steps=96,window=room)
    if limited and result['state']=='invalid_reply':
        result.update(state='processing',reason='window_limit')
    result['reader_calls'] = packets
    result.pop('preview',None)  # Only the closing report projects the two selections.
    return result


class ScaleConnector(Connector):
    calls = 0

    def measured(self,request):
        self.calls += 1
        return super().measured(request)

    def get(self,key):
        self.calls += 1
        return super().get(key)

    def put(self,key,value):
        self.calls += 1
        return super().put(key,value)

    def delete(self,key):
        self.calls += 1
        return super().delete(key)


def main():
    config = exchange('init',None)
    if config['trial']!='temporary-free' or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',config['day']):
        raise service.Paused('invalid trial')
    def measure():
        # Dedicated pilot only. Daily headroom is checked by the supervisor. The API cap
        # is a local allowance, not a reading of the unavailable account rate header.
        stamp = int(time.time())-2
        if not config['observed']-5<=stamp<=config['observed']+1800:
            raise service.Paused('expired preflight')
        return budget.Snapshot('workers_free',stamp,budget.Units(**config['outside']),
                               config['db_bytes'],config['total_bytes'],config['kv_bytes'])
    if config.get('operation')=='scale':
        if config['day'] not in ('2026-12-19','2026-12-20'):
            raise service.Paused('outside test days')
        client = ScaleConnector()
        limits = dict.fromkeys(('next','answer','preview','maintain'), LIMIT)
        limits['tick'] = SCALE_TICK
        result = scale(runner.Runner(client,client,measure,limits),config['day'],
                       client,config['observed'])
        exchange('done',result)
        return
    client = Connector()
    host = runner.Runner(client,client,measure,
                         dict.fromkeys(('tick','next','answer','preview','maintain'),LIMIT))
    routes = runner.shortlist(companies=SOURCES)
    if config.get('operation')=='acceptance':
        result = timed_trial(host,config,routes)
    elif config.get('operation')=='recover_amazon':
        turn = host.turn('tick')
        outcomes = pages.recover_amazon(turn,config['day'],routes)
        result = dict(recovery=outcomes,api=turn.finish().api)
    else:
        result = run(host,config['day'],routes)
    exchange('done',result)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        exchange('stop',dict(kind=type(exc).__name__,reason=str(exc) if isinstance(
            exc,(service.Paused,service.Unconfirmed)) else 'trial interrupted'))
