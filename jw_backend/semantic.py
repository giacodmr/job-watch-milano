"""Two-phase evaluation for a trusted runner and an unprivileged ChatGPT reader."""
from hashlib import sha256
import json
import re
from uuid import uuid4

from . import backend as b, queries as q, service
from .archive import Archive

SCHEMA = 'jw.fit.1'
MAX_PACKET = 280_000
MAX_REPLY = 100_000
KEYS = {'ref','score','reason','evidence','cv','seniority','salary','career','ambition',
        'screening','growth','years','years_quote','salary_ceiling','pay_quote',
        'ambiguous_pay','excluded'}
REGISTER = """INSERT INTO jw_packet(batch,token,n,expires)
 SELECT ?1,?2,count(*),min(expires) FROM jw_item
 WHERE lease=?2 AND expires>unixepoch() HAVING count(*)=cast(?3 AS INTEGER)
 RETURNING batch"""
LOOKUP = """SELECT p.token,p.n,p.reply,r.digest,r.n AS confirmed
 FROM jw_packet p LEFT JOIN jw_receipt r USING(token) WHERE batch=?"""
RELEASE = """UPDATE jw_item SET lease=NULL,expires=NULL WHERE lease=?1
 AND revision NOT IN (SELECT value FROM json_each(?2))"""
ACCEPT = 'INSERT INTO jw_accept(batch,reply,digest,answers) VALUES(?,?,?,?)'
PURGE = "DELETE FROM jw_packet WHERE expires<unixepoch()-604800"


def _hash(value):
    return sha256(b.encode(value).encode()).hexdigest()


def _packet(token, pairs):
    items = []
    for ref, (row, text) in enumerate(pairs,1):
        info = json.loads(row['info'])
        fields = {k:info[k] for k in ('company','market','title','location')}
        items.append(dict(ref=ref, text=text, **fields))
    # Bind the complete input without disclosing lease, IDs or first-pass decisions.
    batch = _hash([SCHEMA,token,[r['revision'] for r,_ in pairs],items])[:32]
    return dict(schema=SCHEMA,batch=batch,items=items)


def _read(run, reader, token, rows, limit):
    owner = getattr(reader, '__self__', None)
    if len(rows)>1 and isinstance(owner,Archive) and reader==owner.read:
        reader = owner.batch_reader(rows)
    pairs = []
    for row in sorted(rows,key=lambda r:r['revision']):
        try:
            text = b.resolve(row,reader)
        except (ValueError,FileNotFoundError):
            if not run(b.command(q.LOST,row['revision'],token)):
                raise service.Unconfirmed('stale missing document') from None
            continue
        candidate = pairs + [(row,text)]
        if len(b.encode(_packet(token,candidate)).encode()) > limit:
            # Release the tail, never truncate a requirement or silently drop a JD.
            run(b.command(RELEASE,token,b.encode([r['revision'] for r,_ in pairs])))
            if not pairs:
                raise service.Paused('first document exceeds packet limit')
            break
        pairs = candidate
    return pairs


def issue(run, reader, *, lane='daily', size=5, seconds=900, limit=MAX_PACKET):
    """Claim once and return only the public packet. None is not a completion signal."""
    if (type(size) is not int or type(seconds) is not int or type(limit) is not int
            or not 1 <= limit <= MAX_PACKET):
        raise ValueError('invalid packet bounds')
    token = uuid4().hex
    try:
        rows = run(b.claim(token,lane,size,seconds))
    except service.Unconfirmed:
        rows = run(b.command(q.RESUME,token))
        if not rows:
            raise
    pairs = _read(run,reader,token,rows,limit)
    if not pairs:
        return None
    packet = _packet(token,pairs)
    batch = packet['batch']
    try:
        if run(b.command(REGISTER,batch,token,len(pairs))) != [dict(batch=batch)]:
            raise service.Unconfirmed('registration failed')
    except service.Unconfirmed:
        ticket = run(b.command(LOOKUP,batch))
        if not ticket or ticket[0]['token'] != token:
            raise
    return packet


def _restore(run, reader, ticket, batch):
    token = ticket['token']
    rows = run(b.command(q.RESUME,token))
    if len(rows) != ticket['n']:
        raise ValueError('expired or changed packet')
    pairs = _read(run,reader,token,rows,MAX_PACKET)
    if len(pairs) != len(rows) or _packet(token,pairs)['batch'] != batch:
        run(b.command(RELEASE,token,'[]'))
        raise ValueError('document changed or missing')
    return pairs


def resume(run, reader, batch):
    ticket = run(b.command(LOOKUP,b.checked(batch,32)))
    if not ticket or ticket[0]['reply'] is not None:
        raise ValueError('unknown or completed packet')
    return _packet(ticket[0]['token'],_restore(run,reader,ticket[0],batch))


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('duplicate JSON key')
    return data


def _parse(raw):
    if not isinstance(raw,str) or len(raw)>MAX_REPLY or len(raw.encode())>MAX_REPLY:
        raise ValueError('invalid reply size')
    try:
        reply = json.loads(raw,object_pairs_hook=_unique)
        if (type(reply) is not dict or set(reply)!={'schema','batch','answers'}
                or reply['schema']!=SCHEMA or not isinstance(reply['batch'],str)
                or not re.fullmatch('[a-f0-9]{32}',reply['batch'])
                or type(reply['answers']) is not list or not 1<=len(reply['answers'])<=20):
            raise ValueError
        answers = reply['answers']
        for item in answers:
            if type(item) is not dict or set(item)!=KEYS or type(item['ref']) is not int:
                raise ValueError
        answers.sort(key=lambda x:x['ref'])
        if [a['ref'] for a in answers] != list(range(1,len(answers)+1)):
            raise ValueError
        return reply['batch'],answers,_hash(reply)
    except (ValueError,TypeError,RecursionError):
        raise ValueError('invalid semantic reply') from None


def _proof(value, quote, text, kind):
    if value is None:
        if quote is not None:
            raise ValueError('unexpected numeric evidence')
        return
    if type(value) is not int or value<0:
        raise ValueError('invalid numeric evidence')
    phrase = ' '.join(b.checked(quote,240).casefold().split())
    normalized = ' '.join(text.casefold().split())
    if not re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',normalized):
        raise ValueError('unverified numeric evidence')
    if kind=='years':
        if (not re.search(rf'(?<![\d.,]){value}\s*\+?\s*(?:years?|anni|anno)\b',phrase)
                or not re.search(r'\b(required|must|minimum|at least|obbligatori\w*|richiest\w*|almeno|minimo)\b',phrase)
                or re.search(r'prefer|nice to have|plus\b|gradit|desiderabil|\b(not|non|no)\b',phrase)
                or len(re.findall(r'\d+',phrase)) != 1
                or re.search(re.escape(phrase)+r'\s+(?:is |are )?(?:prefer|gradit|desiderabil)',normalized)):
            raise ValueError('unverified mandatory experience')
    else:
        amounts = re.sub(r'(?<=\d)[., ](?=\d{3}\b)','',phrase)
        if (not re.search(rf'(?<!\d){value}(?!\d)',amounts)
                or not re.search(r'€|\beur\b',phrase)
                or not re.search(r'\b(fixed|base|ral|fissa|fisso)\b',phrase)
                or not re.search(r'\b(cap|capped|maximum|max|up to|massimo|fino a)\b',phrase)
                or re.search(r'bonus|variable|variabile|equity|ote\b|\b(not|non|no)\b',phrase)
                or len(re.findall(r'\d+',amounts)) != 1):
            raise ValueError('unverified fixed pay ceiling')


def _answer(row, text, item):
    fields = dict(item)
    fields.pop('ref')
    _proof(fields['years'],fields.pop('years_quote'),text,'years')
    _proof(fields['salary_ceiling'],fields.pop('pay_quote'),text,'pay')
    if fields['ambiguous_pay'] and fields['salary_ceiling'] is not None:
        raise ValueError('ambiguous ceiling')
    return service.validate(row,text,fields)


def _receipt(ticket, fingerprint):
    if ticket['reply'] != fingerprint:
        raise ValueError('conflicting reply')
    if ticket['confirmed'] != ticket['n'] or not ticket['digest']:
        raise service.Unconfirmed('receipt not verified')
    return dict(confirmed=ticket['n'],digest=ticket['digest'])


def accept(run, reader, raw):
    """Re-read and validate the entire packet before one atomic submission."""
    batch, items, fingerprint = _parse(raw)
    tickets = run(b.command(LOOKUP,batch))
    if not tickets or tickets[0]['n'] != len(items):
        raise ValueError('unknown or incomplete packet')
    ticket = tickets[0]
    if ticket['reply'] is not None:
        return _receipt(ticket,fingerprint)
    pairs = _restore(run,reader,ticket,batch)
    answers = [_answer(row,text,item) for (row,text),item in zip(pairs,items,strict=True)]
    _,digest,payload = b.submit(ticket['token'],answers)['params']
    try:
        run(b.command(ACCEPT,batch,fingerprint,digest,payload))
    except service.Unconfirmed:
        # A metered transport is frozen after a timeout. Reconcile on a fresh turn.
        try:
            saved = run(b.command(LOOKUP,batch))
        except service.Paused:
            raise service.Unconfirmed('unconfirmed semantic submission') from None
    else:
        saved = run(b.command(LOOKUP,batch))
    if not saved or saved[0]['digest'] != digest:
        raise service.Unconfirmed('retry identical reply with a fresh budget')
    return _receipt(saved[0],fingerprint)
