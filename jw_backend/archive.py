"""Private JD storage for a dedicated Workers KV namespace and the isolated D1 backend."""
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
import re
from uuid import uuid4

from . import backend as b
from .service import Unconfirmed

MAX_BYTES = 128 * 1024
HANDLE = re.compile(r'jd1_([a-f0-9]{32})_([a-f0-9]{64})_[a-f0-9]{16}')
RESERVE = """INSERT INTO jw_document(handle,phase,due)
VALUES(?,'staged',unixepoch()+3600) RETURNING handle"""
LIVE = """SELECT unixepoch()-created AS age FROM jw_document
WHERE handle=? AND phase='live'"""
CLAIM = """UPDATE jw_document SET phase='deleting',due=unixepoch()+300
WHERE handle IN (
  SELECT handle FROM jw_document d WHERE due<=unixepoch()
  AND NOT EXISTS(SELECT 1 FROM jw_item WHERE info->>'$.document'=d.handle)
  AND NOT EXISTS(SELECT 1 FROM jw_personal WHERE info->>'$.document'=d.handle)
  ORDER BY due LIMIT cast(? AS INTEGER)
) RETURNING handle"""
CURRENT = """SELECT id,revision,fp,info,state FROM jw_item WHERE id=? AND revision=?"""
SAVED = """SELECT id,revision,fp,info FROM jw_personal WHERE id=? AND revision=?"""
REPAIR = """UPDATE jw_item SET info=json_set(info,'$.document',?1),fp=?2,
 state=CASE WHEN state IN ('missing','unavailable') THEN 'pending' ELSE state END
 WHERE id=?3 AND revision=?4 AND fp=?5 AND info=?6 AND lease IS NULL
 AND EXISTS (SELECT 1 FROM jw_day WHERE sealed IS NULL)
 RETURNING revision"""
RESTORE = """UPDATE jw_personal SET info=json_set(info,'$.document',?1)
 WHERE id=?3 AND revision=?4 AND fp=?2 AND fp=?5 AND info=?6
 AND NOT EXISTS(SELECT 1 FROM jw_item WHERE id=?3 AND revision=?4)
 RETURNING revision"""
REAPPEARED = """UPDATE jw_item SET state='pending'
 WHERE id=? AND revision=? AND info=? AND state IN ('missing','unavailable')
 AND EXISTS (SELECT 1 FROM jw_day WHERE sealed IS NULL)
 RETURNING revision"""
AUDIT = """SELECT handle FROM jw_document
 WHERE phase='live' AND handle>? ORDER BY handle LIMIT 20"""
OWNER = """SELECT id,revision FROM jw_item WHERE info->>'$.document'=?1
 UNION ALL SELECT id,revision FROM jw_personal WHERE info->>'$.document'=?1 LIMIT 1"""
MISSING = """SELECT id,revision FROM jw_item WHERE lane=? AND state='missing' AND id>?
ORDER BY id LIMIT 20"""


def validate(handle):
    match = HANDLE.fullmatch(handle or '')
    if not match:
        raise ValueError('invalid private handle')
    return match.groups()


class KV:
    """Server-only transport. No provisioning, listings, redirects or credential forwarding."""

    def __init__(self, account, namespace, token):
        if not all(re.fullmatch('[a-f0-9]{32}', v) for v in (account, namespace)):
            raise ValueError('invalid KV target')
        self._path = f'/client/v4/accounts/{account}/storage/kv/namespaces/{namespace}/values/'
        self._token = b.checked(token)

    def _request(self, method, handle, body=None):
        validate(handle)
        conn = HTTPSConnection('api.cloudflare.com', timeout=30)
        try:
            conn.request(method, self._path + handle, body, {
                'Authorization': 'Bearer ' + self._token,
                'Content-Type': 'application/octet-stream',
            })
            response = conn.getresponse()
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise Unconfirmed('oversize KV response')
            if method == 'GET' and response.status == 200:
                return raw
            data = json.loads(raw)
            if (response.status == 404 and method in ('GET','DELETE')
                    and data['errors'][0]['code'] == 10009):
                return None
            if method == 'GET' or response.status != 200 or data['success'] is not True:
                raise Unconfirmed('unconfirmed KV operation')
        except (OSError, HTTPException, ValueError, TypeError, IndexError, KeyError):
            raise Unconfirmed('KV response unavailable') from None
        finally:
            conn.close()

    def put(self, handle, data):
        self._request('PUT', handle, data)

    def get(self, handle):
        raw = self._request('GET', handle)
        if raw is None:
            raise FileNotFoundError('missing key')
        return raw

    def delete(self, handle):
        self._request('DELETE', handle)


def content(text):
    """Collapse layout whitespace only. Case, punctuation and numbers remain significant."""
    if not isinstance(text, str) or not text.strip() or '\x00' in text:
        raise FileNotFoundError('empty JD')
    raw = ' '.join(text.split()).encode()
    if len(raw) > MAX_BYTES:
        raise FileNotFoundError('oversize JD')
    return raw, sha256(raw).hexdigest()


class Archive:
    """Supply as collection.collect's document argument. load(key, job) returns private text."""

    def __init__(self, run, store, load):
        self.run, self.store, self.load = run, store, load

    def _stage(self, revision, raw, digest):
        handle = f'jd1_{revision}_{digest}_{uuid4().hex[:16]}'
        validate(handle)
        if self.run(b.command(RESERVE, handle)) != [{'handle':handle}]:
            raise Unconfirmed('reservation not confirmed')
        self.store.put(handle, raw)
        return handle

    def prepare(self, key, job, revision, old):
        raw, digest = content(self.load(key, job))
        fp = job['fingerprint'] + ':' + digest
        if old.get('fp') == fp and old['state'] not in ('missing','unavailable'):
            return fp, None, None
        if (old.get('state') in ('missing','unavailable')
                and old['fp'] in (job['fingerprint'], fp)):
            # An early save follows completion of this same unfinished revision.
            revision = old['version']
        return fp, revision, self._stage(revision, raw, digest)

    def batch_reader(self, rows):
        """One live-set check per packet. Still validate each binding, size and digest."""
        keys = [json.loads(r['info'])['document'] for r in rows]
        live = self.run(b.command("""SELECT handle,unixepoch()-created AS age FROM jw_document
            WHERE phase='live' AND handle IN (SELECT value FROM json_each(?))""", b.encode(keys)))
        ages = {r['handle']:r['age'] for r in live}

        def read(handle):
            if handle not in ages:
                raise FileNotFoundError('inactive document')
            return self._verified(handle, ages[handle])
        return read

    def read(self, handle):
        validate(handle)
        rows = self.run(b.command(LIVE, handle))
        if not rows:
            raise FileNotFoundError('inactive document')
        return self._verified(handle, rows[0]['age'])

    def _verified(self, handle, age):
        revision, digest = validate(handle)
        try:
            raw = self.store.get(handle)
        except FileNotFoundError:
            if age < 180:
                raise Unconfirmed('KV propagation pending') from None
            raise
        if not raw or len(raw) > MAX_BYTES or sha256(raw).hexdigest() != digest:
            raise ValueError('damaged document')
        return dict(text=raw.decode(), revision=revision)

    def repair(self, key, revision):
        """Refetch after source completion. Never relabel changed content as a historical JD."""
        rows = self.run(b.command(CURRENT, key, revision))
        target = REPAIR if rows else RESTORE
        if not rows:
            rows = self.run(b.command(SAVED, key, revision))
        if not rows:
            return 'stale'
        row = rows[0]
        job = json.loads(row['info'])
        previous = job.pop('document')
        meta, _, digest = row['fp'].partition(':')
        job['fingerprint'] = meta
        if previous:
            validate(previous)
            try:
                self.read(previous)
            except (FileNotFoundError, ValueError):
                pass
            else:
                if row.get('state') not in ('missing','unavailable'):
                    return 'intact'
                updated = self.run(b.command(REAPPEARED, key, revision, row['info']))
                return 'restored' if updated else 'stale'
        elif target == RESTORE:
            return 'unverifiable'
        try:
            raw, actual = content(self.load(key, job))
        except FileNotFoundError:
            return 'missing'
        if digest and digest != actual:
            return 'changed'
        handle = self._stage(revision, raw, actual)
        updated = self.run(b.command(target, handle, meta + ':' + actual,
                                     key, revision, row['fp'], row['info']))
        return 'restored' if updated else 'stale'

    def recover(self, lane='daily', after=''):
        """One page, no implicit retries or terminal decisions. Resume after the last id."""
        if lane not in ('daily','history'):
            raise ValueError('invalid lane')
        return [dict(row, result=self.repair(row['id'], row['revision']))
                for row in self.run(b.command(MISSING, lane, after))]

    def audit(self, after=''):
        """Check one page of live references, including saved copies. No ATS traffic."""
        rows = self.run(b.command(AUDIT, after))
        issues = []
        for row in rows:
            handle = row['handle']
            try:
                self.read(handle)
            except (FileNotFoundError, ValueError):
                issues.extend(self.run(b.command(OWNER, handle)))
        return dict(checked=len(rows), after=rows[-1]['handle'] if rows else None, issues=issues)

    def sweep(self, limit=20):
        """Claim atomically. Failed deletes remain retryable after five minutes."""
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError('invalid sweep bound')
        rows = self.run(b.command(CLAIM, limit))
        for row in rows:
            handle = row['handle']
            validate(handle)
            self.store.delete(handle)
        if rows:
            self.run(b.command("DELETE FROM jw_document WHERE phase='deleting' "
                               "AND handle IN (SELECT value FROM json_each(?))",
                               b.encode([r['handle'] for r in rows])))
        return len(rows)
