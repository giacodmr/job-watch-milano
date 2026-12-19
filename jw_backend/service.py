"""One-statement transport and resumable processing. No credentials in configuration files."""
from http.client import HTTPSConnection, HTTPException
import json
import re
from uuid import uuid4

from . import backend as b, queries as q


class Paused(RuntimeError):
    """Stop the turn. Never report success, bypass the gate or immediately retry."""


class Unconfirmed(RuntimeError):
    """Stop, reconcile by token, never blindly retry."""


class D1:
    """Optional server-side D1 REST transport. No redirects, retries or implicit provisioning."""

    def __init__(self, account, database, token):
        if not re.fullmatch('[a-f0-9]{32}', account) or not re.fullmatch(
                '[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', database):
            raise ValueError('invalid D1 target')
        self.path = f'/client/v4/accounts/{account}/d1/database/{database}/query'
        self._token = b.checked(token)

    def __call__(self, request):
        return self.measured(request)[0]

    def measured(self, request):
        """Keep provider row metrics for the shared budget, separate from domain rows."""
        conn = HTTPSConnection('api.cloudflare.com', timeout=30)
        try:
            conn.request('POST', self.path, b.encode(request).encode(), {
                'Authorization': 'Bearer '+self._token,
                'Content-Type': 'application/json',
            })
            response = conn.getresponse()
            if response.status != 200:
                raise Unconfirmed(f'D1 HTTP {response.status}')
            data = json.loads(response.read())
            if not data['success'] or len(data['result']) != 1 or not data['result'][0]['success']:
                raise Unconfirmed('D1 did not confirm the command')
            result = data['result'][0]
            return result['results'], result.get('meta')
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            raise Unconfirmed('D1 response unavailable') from None
        finally:
            conn.close()


def commit(run, token, answers):
    request = b.submit(token, answers)
    try:
        run(request)
    except Unconfirmed:
        pass
    receipt = run(b.command(q.RECEIPT, token))
    if (len(receipt) != 1 or receipt[0]['digest'] != request['params'][1]
            or receipt[0]['n'] != len(answers)):
        raise Unconfirmed('missing or conflicting batch receipt')
    return receipt[0]['n']


def validate(row, text, result):
    """Use one validation path for callbacks and delayed replies."""
    if type(result) is not dict:
        raise ValueError('invalid evaluation')
    required = {'cv','seniority','salary','career','ambition','screening','growth','evidence'}
    if not required.issubset(result):
        raise ValueError('incomplete evaluation')
    evidence = ' '.join(b.checked(result['evidence'],280).casefold().split())
    normalized = ' '.join(text.casefold().split())
    if evidence not in normalized:
        raise ValueError('unverified evidence')
    answer = b.assess(row, **result)
    if any(normalized in ' '.join(v.casefold().split()) for v in result.values()
           if isinstance(v, str)):
        raise ValueError('full document in evaluation')
    return answer


def process(run, read_document, evaluate, *, lane='daily', max_batches=10):
    """Pass only normalized business fields to a private, unprivileged semantic evaluator.
    Documents and answers are transient. Quota exhaustion propagates; leases expire in D1.
    """
    totals = dict(confirmed=0, missing=0, batches=0)
    for _ in range(max_batches):
        token = uuid4().hex
        try:
            rows = run(b.claim(token, lane))
        except Unconfirmed:
            rows = run(b.command(q.RESUME, token))
            if not rows:
                raise
        if not rows:
            break
        totals['batches'] += 1
        answers = []
        for row in rows:
            try:
                text = b.resolve(row, read_document)
            except (FileNotFoundError, ValueError):
                if not run(b.command(q.LOST, row['revision'], token)):
                    raise Unconfirmed('document resolution raced another revision') from None
                totals['missing'] += 1
                continue
            info = json.loads(row['info'])
            data = {k:info[k] for k in ('company','market','title','location')}
            result = evaluate(data, text, row['state']=='review')
            answers.append(validate(row,text,result))
        if answers:
            totals['confirmed'] += commit(run, token, answers)
    totals['health'] = run(b.command(q.HEALTH))
    return totals
