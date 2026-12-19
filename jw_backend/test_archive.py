"""Synthetic, in-memory checks. No external API or filesystem for documents."""
import json
import sqlite3
import unittest
from unittest.mock import Mock, patch

from . import archive as a, backend as b, collection as c, details as d, queries as q, service
from .test_collection import DAY, posting, route, blocked


class Memory:
    def __init__(self):
        self.data = {}

    def put(self, key, value):
        assert key not in self.data
        self.data[key] = value

    def get(self, key):
        if key not in self.data:
            raise FileNotFoundError
        return self.data[key]

    def delete(self, key):
        self.data.pop(key, None)


def evaluate(data, text, review):
    assert set(data) == {'company','title','market','location'}
    return dict(score=90,reason='match',cv='x',seniority='x',salary='x',career='x',
                ambition='x',screening='x',growth='x',evidence='strategy')


def reply(data):
    response = Mock(status_code=200)
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.iter_content.return_value = [json.dumps(data).encode()]
    return response


class Documents(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        for _ in range(2):
            for statement in b.migrations():
                self.db.execute(statement)
        self.store = Memory()
        self.body = 'strategy ' + ' '.join(['private'] * 4)
        self.load = Mock(return_value=self.body)
        self.arc = a.Archive(self.runq, self.store, self.load)
        self.routes = {'Test':route()}
        self.key = 'Test::1'

    def tearDown(self):
        self.assertFalse(self.runq('PRAGMA foreign_key_check'))
        self.assertEqual(self.runq('PRAGMA quick_check'), [{'quick_check':'ok'}])
        self.assertNotIn('private', ' '.join(self.db.iterdump()))

    def runq(self, request, *args):
        return b.local(self.db, b.command(request, *args) if isinstance(request,str) else request)

    def collect(self, day=DAY, jobs=None, plan=True):
        if plan:
            self.runq(c.start(day, self.routes))
        jobs = jobs if jobs is not None else [posting()]
        with patch.object(c.collector,'post_json',return_value=dict(total=len(jobs),jobPostings=jobs)):
            return c.collect(self.runq, day, self.routes, self.arc)[0]

    def current(self):
        row = self.runq('SELECT * FROM jw_item WHERE id=?', self.key)[0]
        return row['revision'], json.loads(row['info'] or '{}').get('document')

    def process(self, score=90):
        return service.process(self.runq,self.arc.read,lambda *args:dict(evaluate(*args),score=score))

    def test_text_only_change_and_personal_snapshot(self):
        self.collect(jobs=[posting(),posting(2,title='Software Engineer')])
        self.assertEqual(self.load.call_count,1)
        rev, old = self.current()
        self.runq(q.SAVE,'s',self.key,rev,'applied')
        self.assertEqual(self.process()['confirmed'],1)
        self.runq(q.SEAL,DAY)
        self.load.return_value = self.body.replace(' ', '\n  ')
        self.collect('2025-01-16')
        self.assertEqual(self.current(),(rev,old))
        self.assertEqual(len(self.store.data),1)
        self.runq(q.SEAL,'2025-01-16')
        self.load.return_value += ' changed'
        self.collect('2025-01-17')
        new, handle = self.current()
        self.assertNotEqual(new,rev)
        self.assertEqual(self.process()['confirmed'],1)
        self.runq(q.CLOSE,self.key,new,'confirmed_closed')
        self.assertEqual(self.arc.sweep(),1)
        self.assertNotIn(handle,self.store.data)
        self.assertEqual(self.arc.read(old),dict(text=self.body,revision=rev))
        self.assertEqual(self.runq(a.SAVED,self.key,rev)[0]['revision'],rev)
        self.assertEqual(self.current(),(None,None))
        self.assertRaises(sqlite3.IntegrityError,self.runq,q.SAVE,'late',self.key,new,'saved')

    def test_semantic_drop_reopens_only_for_change(self):
        self.collect()
        rev, handle = self.current()
        self.process(10)
        self.assertEqual(self.current(),(None,None))
        self.assertRaises(FileNotFoundError,self.arc.read,handle)
        self.assertEqual(self.arc.sweep(),1)
        self.assertFalse(self.store.data)
        self.runq(q.SEAL,DAY)
        self.collect('2025-01-16')
        self.assertFalse(self.store.data)
        self.runq(q.SEAL,'2025-01-16')
        self.load.return_value += ' changed'
        self.collect('2025-01-17')
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],1)

    def test_disappearing_detail_cannot_replace_keep(self):
        self.collect()
        first = self.current()
        self.process()
        self.runq(q.SEAL,DAY)
        self.load.return_value = None
        self.assertEqual(self.collect('2025-01-16')['outcome'],'partial')
        self.assertEqual(first,self.current())
        self.assertEqual(self.arc.sweep(),0)

    def test_missing_after_source_finished_and_saved(self):
        self.load.return_value = None
        self.collect()
        rev, handle = self.current()
        self.assertIsNone(handle)
        self.runq(q.SAVE,'s',self.key,rev,'saved')
        self.assertFalse(self.runq(q.SEAL,DAY))
        self.assertEqual(self.runq(a.MISSING,'daily',''),[dict(id=self.key,revision=rev)])
        self.assertEqual(self.arc.repair(self.key,rev),'missing')
        self.load.return_value = self.body
        self.assertEqual(self.arc.repair(self.key,rev),'restored')
        self.assertEqual(self.current()[0],rev)
        self.assertEqual(self.process(15)['confirmed'],1)
        self.runq(q.CLOSE,self.key,rev,'confirmed_closed')
        saved = self.runq(a.SAVED,self.key,rev)[0]
        doc = json.loads(saved['info'])['document']
        self.assertEqual(self.arc.sweep(),0)
        self.assertEqual(self.arc.read(doc)['text'],self.body)

    def test_corrupt_content_never_reaches_evaluator(self):
        self.collect()
        rev, handle = self.current()
        self.store.data[handle] = b'wrong'
        never = Mock(side_effect=AssertionError)
        self.assertEqual(service.process(self.runq,self.arc.read,never)['missing'],1)
        self.load.return_value += ' changed'
        self.assertEqual(self.arc.repair(self.key,rev),'changed')
        self.load.return_value = self.body
        self.assertEqual(self.arc.repair(self.key,rev),'restored')
        self.assertNotEqual(self.current()[1],handle)
        self.assertEqual(self.arc.sweep(),1)
        self.assertEqual(self.process()['confirmed'],1)

    def test_personal_repair_cannot_substitute_new_text(self):
        self.collect()
        rev, handle = self.current()
        self.runq(q.SAVE,'s',self.key,rev,'applied')
        self.runq(q.CLOSE,self.key,rev,'confirmed_closed')
        del self.store.data[handle]
        self.db.execute('UPDATE jw_document SET created=0')
        self.load.return_value += ' change'
        self.assertEqual(self.arc.repair(self.key,rev),'changed')
        self.load.return_value = self.body
        self.assertEqual(self.arc.repair(self.key,rev),'restored')
        self.assertEqual(self.arc.sweep(),1)
        self.assertEqual(self.arc.read(next(iter(self.store.data)))['text'],self.body)

    def test_transient_read_and_quota_are_not_missing(self):
        self.collect()
        rev, handle = self.current()
        del self.store.data[handle]
        self.assertRaises(service.Unconfirmed, self.process)
        self.assertEqual(self.runq(q.HEALTH)[0]['missing'],0)
        self.db.execute('UPDATE jw_document SET created=0')
        self.db.execute('UPDATE jw_item SET expires=0')
        self.assertEqual(self.process()['missing'],1)
        self.assertEqual(self.arc.repair(self.key,rev),'restored')
        with patch.object(self.store,'get',side_effect=service.Unconfirmed):
            self.assertRaises(service.Unconfirmed, self.process)
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],1)

    def test_failed_publication_delete_retry_and_stale_writer(self):
        self.runq(c.start(DAY,self.routes))
        lease = c.take(self.runq,DAY)
        raw = dict(source_id='1',company='Test',title='Strategy',location='Milano',
                   canonical_url='https://example.invalid/1')
        found, _ = c.normalize(self.routes['Test'],[raw])
        sent = []
        def block(req):
            if req['sql'] == c.WRITE:
                sent.append(req)
                raise service.Unconfirmed
            return self.runq(req)
        self.assertRaises(service.Unconfirmed,c.ingest,block,lease,found,self.arc)
        self.assertEqual(self.arc.sweep(),0)
        self.db.execute('UPDATE jw_document SET due=0')
        with patch.object(self.store,'delete',side_effect=service.Unconfirmed):
            self.assertRaises(service.Unconfirmed,self.arc.sweep)
        self.assertRaises(sqlite3.IntegrityError,self.runq,sent[0])
        self.assertEqual(self.arc.sweep(),0)
        self.db.execute('UPDATE jw_document SET due=0')
        self.assertEqual(self.arc.sweep(),1)
        self.assertFalse(self.store.data)
        self.assertRaises(sqlite3.IntegrityError,self.runq,sent[0])

    def test_unconfirmed_put_and_unconfirmed_publication(self):
        put = self.store.put
        def lose(*args):
            put(*args)
            raise service.Unconfirmed
        with patch.object(self.store,'put',side_effect=lose):
            self.assertRaises(service.Unconfirmed,self.collect)
        self.assertFalse(self.runq(q.HEAD,self.key))
        self.db.execute('UPDATE jw_document SET due=0')
        self.assertEqual(self.arc.sweep(),1)
        self.db.execute('UPDATE jw_fetch SET expires=0')
        def uncertain(req):
            result = self.runq(req)
            if req['sql'] == c.WRITE:
                raise service.Unconfirmed
            return result
        with patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])):
            self.assertRaises(service.Unconfirmed,c.collect,uncertain,DAY,self.routes,self.arc)
        self.assertEqual(self.arc.sweep(),0)
        self.assertEqual(self.process()['confirmed'],1)

    def test_repair_race_and_bounded_gc(self):
        self.load.return_value = None
        self.collect()
        rev, _ = self.current()
        def race(*args):
            self.runq(q.CLOSE,self.key,rev,'confirmed_closed')
            return self.body
        self.load.side_effect = race
        self.assertEqual(self.arc.repair(self.key,rev),'stale')
        self.db.execute('UPDATE jw_document SET due=0')
        self.assertEqual(self.arc.sweep(),1)
        self.assertRaises(ValueError,self.arc.sweep,21)

    def test_large_batch_review_and_retention(self):
        self.collect(jobs=[posting(i) for i in range(43)])
        self.assertEqual(self.process(68)['confirmed'],86)
        self.assertEqual([self.arc.sweep() for _ in range(4)],[20,20,3,0])
        self.assertFalse(self.store.data)

    def test_full_echo_and_invalid_text(self):
        self.collect()
        self.assertRaises(ValueError,service.process,self.runq,self.arc.read,
                          lambda *args:dict(evaluate(*args),reason=self.body))
        for bad in (None,'  ','a\x00b','x'*(a.MAX_BYTES+1)):
            self.assertRaises(FileNotFoundError,a.content,bad)

    def test_workday_and_greenhouse_http(self):
        self.arc.load = d.details(self.runq,self.routes)
        body = 'strategy ' + 'private ' * 20
        payload = dict(jobPostingInfo=dict(jobReqId='1',jobDescription=f'<p>{body}</p>'))
        with patch.object(d.requests,'get',return_value=reply(payload)) as get:
            self.collect()
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        self.assertIn('/wday/cxs/test/Careers/job/',get.call_args.args[0])
        self.assertEqual(self.arc.read(self.current()[1])['text'],body.strip())
        self.routes['Test'] = route('Test','Greenhouse')
        result = dict(id=1,content=f'&lt;p&gt;{body}&lt;/p&gt;<script>hidden</script>')
        with patch.object(d.requests,'get',return_value=reply(result)):
            self.assertEqual(self.arc.load(self.key,dict(company='Test')),body.strip())
        with patch.object(d.requests,'get',return_value=reply(dict(result,id=2))):
            self.assertRaises(FileNotFoundError,self.arc.load,self.key,dict(company='Test'))
        self.assertRaises(FileNotFoundError,d.endpoint,route(),self.key,
                          dict(canonical_url='https://bad.invalid/Careers/job/1'))

    def test_mapped_lever_and_smartrecruiters(self):
        text = self.body * 5
        for family, host, payload in (
            ('Lever','api.eu.lever.co',dict(descriptionPlain=text,lists=[dict(content='salary')])),
            ('SmartRecruiters','api.smartrecruiters.com',dict(jobAd=dict(sections=dict(
                jobDescription=dict(text=text),qualifications=dict(text='salary')))))):
            self.routes['Test'] = route('Test',family,host='jobs.eu.lever.co')
            load = d.details(self.runq,self.routes)
            with patch.object(d.requests,'get',return_value=reply(dict(payload,id=1))) as http:
                self.assertIn('salary',load(self.key,dict(company='Test')))
                self.assertTrue(http.call_args.args[0].startswith('https://' + host + '/'))
            with patch.object(d.requests,'get',return_value=reply(dict(payload,id=2))):
                self.assertRaises(FileNotFoundError,load,self.key,dict(company='Test'))
        self.assertRaises(ValueError,d.extract,'collect_greenhouse',dict(id=1,content='short'),'1',{})

    def test_detail_throttle_survives_restart(self):
        self.arc.load = d.details(self.runq,self.routes)
        response = reply({})
        response.status_code = 429
        response.headers = {'Retry-After':'1800'}
        with patch.object(d.requests,'get',return_value=response) as get:
            self.assertEqual(self.collect(jobs=[posting(),posting(2)])['outcome'],'retry')
            self.assertEqual(get.call_count,1)
            self.assertIsNone(c.take(self.runq,DAY))
            self.arc.load = d.details(self.runq,self.routes)
            self.assertRaises(d.Throttled,self.arc.repair,self.key,self.current()[0])
            self.assertEqual(get.call_count,1)

    def test_inventory_429_skips_private_http(self):
        self.runq(c.start(DAY,self.routes))
        with patch.object(c.collector,'post_json',side_effect=[
                dict(total=2,jobPostings=[posting()]),blocked()]):
            c.collect(self.runq,DAY,self.routes,self.arc)
        self.load.assert_not_called()
        self.assertEqual(self.runq(q.HEALTH)[0]['missing'],1)
        self.arc.load = d.details(self.runq,self.routes)
        with patch.object(d.requests,'get',side_effect=AssertionError):
            self.assertRaises(d.Throttled,self.arc.recover)

    def test_audit_and_reappearing_copy(self):
        self.collect()
        rev, handle = self.current()
        self.db.execute('UPDATE jw_document SET created=0')
        data = self.store.data.pop(handle)
        self.assertEqual(self.arc.audit()['issues'],[dict(id=self.key,revision=rev)])
        self.assertEqual(self.process()['missing'],1)
        self.store.data[handle] = data
        self.assertEqual(self.arc.recover()[0]['result'],'restored')
        self.assertEqual(self.current(),(rev,handle))
        self.load.assert_called_once()
        self.assertEqual(self.arc.audit()['issues'],[])
        self.assertEqual(self.process()['confirmed'],1)

    def test_recovery_cursor_and_saved_without_active_item(self):
        self.load.return_value = None
        self.collect(jobs=[posting(i) for i in range(24)])
        self.load.return_value = self.body
        page = self.arc.recover()
        self.assertEqual(len(page),20)
        self.assertEqual(len(self.arc.recover(after=page[-1]['id'])),4)
        self.assertFalse(self.arc.recover())
        rev, handle = self.current()
        self.runq(q.SAVE,'s',self.key,rev,'saved')
        self.runq(q.CLOSE,self.key,rev,'confirmed_closed')
        self.store.data[handle] = b'wrong'
        first = self.arc.audit()
        second = self.arc.audit(first['after'])
        self.assertEqual(first['checked']+second['checked'],24)
        self.assertEqual(first['issues']+second['issues'],[dict(id=self.key,revision=rev)])

    def test_source_retry_completes_saved_missing_revision(self):
        self.runq(c.start(DAY,self.routes))
        with patch.object(c.collector,'post_json',side_effect=[
                dict(total=2,jobPostings=[posting()]),blocked()]):
            c.collect(self.runq,DAY,self.routes,self.arc)
        rev, _ = self.current()
        self.runq(q.SAVE,'s',self.key,rev,'saved')
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.db.execute('UPDATE jw_source SET retry_at=0')
        self.collect(plan=False)
        self.assertEqual(rev,self.current()[0])
        self.assertEqual(self.current()[1],json.loads(self.runq(a.SAVED,self.key,rev)[0]['info'])['document'])
        self.assertEqual(self.process()['confirmed'],1)


class Transport(unittest.TestCase):
    @patch.object(a,'HTTPSConnection')
    def test_kv_transport(self, connection):
        kv = a.KV('a'*32,'b'*32,'fixture')
        handle = 'jd1_'+'c'*32+'_'+'d'*64+'_'+'e'*16
        conn = connection.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"success":true}'
        kv.put(handle,b'body')
        kv.delete(handle)
        response.read.return_value = b'body'
        self.assertEqual(kv.get(handle),b'body')
        self.assertRaises(ValueError,kv.get,'../foreign')
        for status in (301,403,404,429,500):
            response.status = status
            response.read.return_value = b'{"errors":[{"code":1}]}'
            self.assertRaises(service.Unconfirmed,kv.get,handle)
        response.status = 404
        response.read.return_value = b'{"errors":[{"code":10009}]}'
        self.assertRaises(FileNotFoundError,kv.get,handle)
        kv.delete(handle)
        self.assertEqual(conn.request.call_count,10)
        self.assertEqual(conn.close.call_count,10)
