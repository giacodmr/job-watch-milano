"""Only synthetic fixtures. No network or operational checkout writes."""
import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from . import backend as b, queries as q

DAY = '2025-01-15'
COMPANY = 'Example'


def observe(i, fp='f', title='Business Analyst', *, day=DAY, **kw):
    job = dict(company=COMPANY,location='Milan',title=title,status='NEW',
               canonical_url='https://example.invalid/job/'+str(i),fingerprint=fp,
               description='NEVER COPY',user_decision='not an instruction')
    return b.observation(day,'j'+str(i),job,expected=kw.pop('expected',None),
                         market=kw.pop('market','milan'),document=kw.pop('document','d'+str(i)),
                         revision=kw.pop('revision',fp+str(i)),**kw)


def answers(rows, score=85):
    return [b.assess(r,score,'Example rationale',cv='Example fit') for r in rows]


class Queue(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        for _ in range(2):
            for statement in b.migrations():
                self.db.execute(statement)
        self.runq(b.plan(DAY,[COMPANY]))

    def runq(self, request, *args):
        return b.local(self.db,b.command(request,*args) if isinstance(request,str) else request)

    def test_45_and_one_delivery(self):
        for i in range(45):
            self.runq(observe(i))
        self.runq(b.source(DAY,COMPANY,'ok'))
        for token,n in [('a',20),('b',20),('c',5)]:
            rows = self.runq(b.claim(token))
            self.assertEqual(len(rows),n)
            self.assertEqual(self.runq(q.SEAL,DAY),[])
            self.assertEqual(self.runq(b.claim(token)),[])
            self.assertEqual(len(self.runq(q.RESUME,token)),n)
            cmd = b.submit(token,answers(rows))
            self.runq(cmd)
            self.runq(cmd)
            self.assertEqual(self.runq(q.RECEIPT,token)[0]['n'],n)
            self.assertRaises(sqlite3.IntegrityError,self.runq,b.submit(token,answers(rows,88)))
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['selected'],45)
        self.assertEqual(len(self.runq(q.REPORT,DAY)),45)
        self.assertEqual(self.runq(q.SEAL,DAY),[])
        self.assertTrue(self.runq(q.SEND,DAY,'delivery'))
        self.assertTrue(self.runq(q.UNKNOWN,'delivery'))
        self.assertFalse(self.runq(q.SEND,DAY,'another'))
        self.assertTrue(self.runq(q.CONFIRM,'delivery'))
        self.assertFalse(self.runq(q.CONFIRM,'delivery'))

    def test_expiry_and_stale(self):
        self.runq(observe(1))
        rows = self.runq(b.claim('a'))
        self.assertFalse(self.runq(b.claim('b')))
        self.db.execute('UPDATE jw_item SET expires=unixepoch()')
        self.assertRaises(sqlite3.IntegrityError,self.runq,b.submit('a',answers(rows)))
        self.assertEqual(len(self.runq(b.claim('b'))),1)
        self.runq(observe(1,'g',expected='f1'))
        self.assertRaises(sqlite3.IntegrityError,self.runq,b.submit('b',answers(rows)))
        self.assertRaises(sqlite3.IntegrityError,self.runq,observe(1,'h',expected='f1'))
        self.assertEqual(self.runq(b.claim('c'))[0]['revision'],'g1')

    def test_bad_batch_is_atomic(self):
        self.runq(observe(1))
        self.runq(observe(2))
        rows = self.runq(b.claim('a'))
        for bad in [answers(rows[:1])*2,answers(rows)[:-1]+[dict(answers(rows)[1],score=101)]]:
            self.assertRaises(sqlite3.IntegrityError,self.runq,b.submit('a',bad))
            self.assertFalse(self.runq(q.RECEIPT,'a'))
            self.assertEqual(len(self.runq(q.RESUME,'a')),2)
        self.runq(b.submit('a',answers(rows)))

    def test_minimal_retention(self):
        self.runq(observe(1,title='Software Engineer'))
        self.runq(observe(2,mandatory_years=6))
        self.runq(observe(3,title='Senior Strategy Manager'))
        rows = self.runq(b.claim('a'))
        self.assertEqual(len(rows),1)
        self.assertNotIn('NEVER COPY',str(rows))
        self.runq(b.submit('a',answers(rows,20)))
        for row in self.runq('SELECT * FROM jw_item'):
            self.assertEqual({k for k,v in row.items() if v is not None},{'id','fp','day'})
        self.runq(observe(3,expected='drop:f'))
        self.assertFalse(self.runq(b.claim('b')))
        self.runq(observe(3,'g',expected='drop:f'))
        self.assertEqual(len(self.runq(b.claim('b'))),1)

    def test_close_and_personal_snapshot(self):
        for i in range(3):
            self.runq(observe(i))
        rows = self.runq(b.claim('a'))
        self.runq(q.SAVE,'s','j1','f1','saved')
        self.runq(q.SAVE,'app','j2','f2','applied')
        self.runq(b.submit('a',[b.assess(r,10 if r['id']=='j2' else 90,'Test') for r in rows]))
        self.assertFalse(self.runq(q.CLOSE,'j0','f0','timeout'))
        for i in range(3):
            self.assertTrue(self.runq(q.CLOSE,'j'+str(i),'f'+str(i),'confirmed_closed'))
        self.assertEqual(self.runq('SELECT count(assessment) AS n FROM jw_personal')[0]['n'],2)
        self.runq(q.SAVE,'interview','j2','f2','interview')
        self.assertEqual(self.runq('SELECT count(*) n FROM jw_decision')[0]['n'],3)
        self.assertRaises(sqlite3.IntegrityError,self.runq,q.SAVE,'late','j0','f0','saved')
        for row in self.runq('SELECT * FROM jw_item'):
            self.assertEqual([k for k,v in row.items() if v is not None],['id'])

    def test_second_read(self):
        self.runq(observe(1))
        first = self.runq(b.claim('a'))
        self.runq(b.submit('a',answers(first,66)))
        self.runq(b.source(DAY,COMPANY,'ok'))
        self.assertFalse(self.runq(q.SEAL,DAY))
        second = self.runq(b.claim('b'))
        self.assertEqual(second[0]['state'],'review')
        self.assertNotIn('assessment',second[0])
        self.assertEqual(answers(second,66)[0]['decision'],'drop')
        self.runq(b.submit('b',answers(second,72)))
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['selected'],1)

    def test_policy(self):
        row = dict(revision='x',state='pending',info=b.encode(dict(
            threshold=80,company='Amazon',market='london')))
        self.assertEqual(b.assess(row,71,'x')['decision'],'review')
        self.assertEqual(b.assess(row,85,'x',years=6)['decision'],'drop')
        row['info']=b.encode(dict(threshold=70,company=COMPANY,market='rome'))
        self.assertEqual(b.assess(row,88,'x',salary_ceiling=32000)['decision'],'drop')
        self.assertEqual(b.assess(row,59,'x',ambiguous_pay=True)['decision'],'review')
        self.assertRaises(ValueError,b.assess,row,85,'x',jd='forbidden')
        self.assertRaises(ValueError,b.assess,row,True,'x')

    def test_source_retry_integrity_and_missing(self):
        self.runq(observe(1,document=None))
        self.runq(b.source(DAY,COMPANY,'retry',12345))
        self.assertFalse(self.runq(q.SEAL,DAY))
        self.runq(b.source(DAY,COMPANY,'integrity'))
        self.assertFalse(self.runq(q.SEAL,DAY))
        self.runq(b.source(DAY,COMPANY,'partial'))
        self.assertFalse(self.runq(q.SEAL,DAY))
        self.runq(q.UNAVAILABLE,'f1')
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['partial'],1)
        self.assertRaises(sqlite3.IntegrityError,self.runq,observe(2))

    def test_recover_document(self):
        self.runq(observe(1,document=None))
        self.runq(observe(1,expected='f1',revision='retry'))
        row = self.runq(b.claim('a'))[0]
        self.assertRaises(ValueError,b.resolve,row,lambda k:dict(text='wrong',revision='old'))
        self.assertEqual(b.resolve(row,lambda k:dict(text='body',revision='retry')),'body')

    def test_history_and_clock(self):
        self.runq(observe(1,lane='history'))
        self.runq(b.source(DAY,COMPANY,'ok'))
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['selected'],0)
        rows=self.runq(b.claim('a','history'))
        self.runq(b.submit('a',answers(rows)))
        next_day='2025-01-16'
        self.runq(b.plan(next_day,[COMPANY]))
        self.runq(b.source(next_day,COMPANY,'ok'))
        self.assertEqual(self.runq(q.SEAL,next_day)[0]['selected'],1)
        self.runq(b.plan('2099-06-01',[COMPANY]))
        self.runq(b.source('2099-06-01',COMPANY,'ok'))
        self.assertFalse(self.runq(q.SEAL,'2099-06-01'))
        for day,hour in [('2025-07-01',7),(DAY,8)]:
            self.assertEqual(int(b.plan(day,[COMPANY])['params'][1])%86400,3600*hour)

    def test_parallel_claims(self):
        # Shared in-memory DB, two independent connections and a bounded retry for SQLITE_LOCKED.
        uri='file:queue?mode=memory&cache=shared'
        with sqlite3.connect(uri,uri=True,isolation_level=None) as shared:
            self.db.backup(shared)
            for i in range(40):
                b.local(shared,observe(i))
            gate=Barrier(2)
            def take(token):
                con=sqlite3.connect(uri,uri=True,isolation_level=None)
                try:
                    gate.wait(timeout=5)
                    try:
                        return b.local(con,b.claim(token))
                    except sqlite3.OperationalError as exc:
                        if 'locked' not in str(exc):
                            raise
                        return None
                finally:
                    con.close()
            with ThreadPoolExecutor(2) as pool:
                results=list(pool.map(take,['a','b']))
            for i,rows in enumerate(results):
                if rows is None:
                    results[i]=b.local(shared,b.claim('ab'[i]))
            self.assertEqual(len({r['id'] for group in results for r in group}),40)
        shared.close()

    def test_service_lost_ack_and_document(self):
        from .service import process, Unconfirmed
        for i in range(46):
            self.runq(observe(i))
        def documents(key):
            if key=='d9':
                raise FileNotFoundError
            return dict(text='Corporate strategy and planning', revision='f'+key[1:])
        def evaluate(data,text,review):
            self.assertNotIn('document',data)
            return dict(score=85, reason='Match', evidence='Corporate strategy',
                        cv='x',seniority='x',salary='x',career='x',ambition='x',screening='x',growth='x')
        def lose(request):
            rows=self.runq(request)
            if request['sql']==q.SUBMIT or (request['sql']==q.CLAIM and rows):
                raise Unconfirmed
            return rows
        totals=process(lose,documents,evaluate)
        self.assertEqual(totals['confirmed'],45)
        self.assertEqual(totals['missing'],1)
        self.assertEqual(totals['health'][0]['missing'],1)
        self.assertEqual(totals['batches'],3)

    def test_quota_block_is_not_completion(self):
        from .service import process
        self.runq(observe(1))
        self.runq(b.source(DAY,COMPANY,'ok'))
        def exhausted(*args):
            raise RuntimeError('quota')
        self.assertRaises(RuntimeError,process,self.runq,
                          lambda k:dict(text='Description',revision='f1'),exhausted)
        self.assertFalse(self.runq(q.SEAL,DAY))
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],1)

    def test_changed_frozen_list_blocks_delivery(self):
        self.runq(observe(1))
        self.runq(b.submit('a',answers(self.runq(b.claim('a')))))
        self.runq(b.source(DAY,COMPANY,'ok'))
        self.runq(q.SEAL,DAY)
        self.assertTrue(self.runq(q.NEXT))
        self.runq(q.CLOSE,'j1','f1','confirmed_closed')
        self.assertFalse(self.runq(q.SEND,DAY,'t'))

    def test_no_unknown_payload(self):
        self.assertRaises(ValueError,b.submit,'a',[dict(revision='r',jd='not allowed')])
        self.assertRaises(ValueError,b.observation,DAY,'k',dict(status='UNKNOWN'),
                          market='rome',expected=None)

    def test_transport(self):
        from unittest.mock import patch
        from .service import D1, Unconfirmed
        with patch('jw_backend.service.HTTPSConnection') as connection:
            client=D1('a'*32, 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'synthetic')
            response=connection.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=b'{"success":true,"result":[{"success":true,"results":[]}]}'
            request=b.command(q.HEAD,"test'quoted")
            self.assertEqual(client(request),[])
            self.assertEqual(json.loads(connection.return_value.request.call_args.args[2]),request)
            response.status=429
            self.assertRaises(Unconfirmed,client,request)
            self.assertEqual(connection.return_value.request.call_count,2)

    def test_bad_evidence_does_not_consume(self):
        from .service import process
        self.runq(observe(1))
        def evaluate(*args):
            return dict(score=85, reason='Match', evidence='not present',
                        cv='x',seniority='x',salary='x',career='x',ambition='x',screening='x',growth='x')
        self.assertRaises(ValueError,process,self.runq,
                          lambda k:dict(text='Description',revision='f1'),evaluate)
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],1)

    def test_ats_mapping_is_not_coverage(self):
        from unittest.mock import patch
        def fake(path, **kw):
            if path.name.startswith('companies'):
                return b.encode(dict(companies=[dict(company=COMPANY),dict(company='No route')]))
            batch=path.stem[-1]
            return b.encode(dict(companies=[dict(company=COMPANY,batch='JW1',ats=dict(family='fake'),
                                                verification=dict(level='OPAQUE'))] if batch=='1' else []))
        with patch.object(b.Path,'read_text',fake):
            routes,missing=b.mappings('.')
            self.assertEqual(routes[COMPANY][2],'OPAQUE')
            self.assertEqual(missing,{'No route'})
