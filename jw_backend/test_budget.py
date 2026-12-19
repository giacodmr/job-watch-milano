"""Synthetic Free-plan admission checks, with an explicit UTC clock."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from . import backend as b, budget as g, collection as c, queries as q, service
from .test_archive import Memory, evaluate, reply
from .test_collection import route, posting, DAY

NOON = 1736942400
ZERO = g.Units()
BASE = g.Snapshot('workers_free',NOON,ZERO,100_000,20_000_000,3000)
WORK = g.Units(reads=50_000,writes=1500,gets=25,puts=25,deletes=25,
               storage=500_000,growth=1_000_000,api=250,inventory=24,detail=25)


def execute(db, request, now):
    sql = request['sql'].replace("unixepoch('now',",f"unixepoch({now},'unixepoch',")
    sql = sql.replace('unixepoch()',str(now))
    return b.local(db,dict(request,sql=sql))


class Local:
    def __init__(self,db):
        self.db = db
        self.now = NOON
        self.meta = dict(rows_read=10,rows_written=1,size_after=100_000)

    def __call__(self, req):
        return execute(self.db,req,self.now) if 'jw_budget' in req['sql'] else b.local(self.db,req)

    def measured(self, req):
        return self(req),self.meta


def setup(db):
    db.execute('PRAGMA foreign_keys=ON')
    for _ in range(2):
        for sql in b.migrations():
            db.execute(sql)


class Budget(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(db.close)
        setup(db)
        self.client,self.store = Local(db),Memory()
        patcher = patch.object(g,'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def turn(self,units=WORK,snapshot=BASE):
        return g.reserve(self.client,self.store,snapshot,units)

    def test_strict_inputs_and_missing_plan(self):
        for bad in (-1,1.1,True,'13'):
            self.assertRaises(ValueError,g.Units,api=bad)
        for plan in ('workers_paid','',None):
            self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,plan=plan))
        for at in (NOON-301,NOON+1):
            self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,observed=at))
        self.assertRaises(ValueError,self.turn,WORK,replace(BASE,kv_bytes=None))
        self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,account_bytes=4_999_999_999))
        self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,database_bytes=499_999_999,
                                                         account_bytes=499_999_999))
        self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,kv_bytes=999_999_999))
        self.assertFalse(self.client(b.command('SELECT * FROM jw_budget')))

    def test_every_dimension_aggregates(self):
        for key,cap in vars(g.CEILING).items():
            with self.subTest(key=key):
                self.client.db.execute('DELETE FROM jw_budget')
                cost = g.Units(**{key:cap//2+1})
                self.turn(cost)
                self.assertRaises(g.Paused,self.turn,cost)

    def test_race_for_last_capacity(self):
        with tempfile.TemporaryDirectory() as root:
            path=root+'/synthetic.db'
            db = sqlite3.connect(path,isolation_level=None)
            setup(db)
            db.close()
            gate = Barrier(2)
            def compete(i):
                conn = sqlite3.connect(path,isolation_level=None)
                try:
                    gate.wait(timeout=5)
                    return Local(conn)(g.admission(BASE,g.Units(puts=401),str(i)))
                finally:
                    conn.close()
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(compete,range(2)))
            self.assertEqual(sum(map(len,results)),1)

    def test_no_reset_by_new_runner_or_larger_snapshot(self):
        scarce = replace(BASE,outside=g.Units(puts=978))
        self.turn(replace(WORK,puts=22),scarce)
        self.client.now += 560
        self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,observed=self.client.now))
        self.client.now += 86400
        self.turn(WORK,replace(BASE,observed=self.client.now))

    def test_sliding_api_crosses_midnight(self):
        self.client.now = NOON+43200-310
        burst = replace(WORK,api=500)
        self.turn(burst,replace(BASE,observed=self.client.now))
        self.client.now += 100
        self.assertRaises(g.Paused,self.turn,WORK,replace(BASE,observed=self.client.now))
        self.client.now += 220
        self.assertRaises(g.Paused,self.turn,burst,replace(BASE,observed=self.client.now))
        self.client.now += 221
        self.turn(burst,replace(BASE,observed=self.client.now))

    def test_expires_and_lost_ack(self):
        with patch.object(self.client,'measured',side_effect=lambda req:(self.client(req),None)):
            self.assertRaises(g.Paused,self.turn,replace(WORK,api=650))
        self.assertRaises(g.Paused,self.turn)
        self.client.now+=600
        with patch.object(g,'monotonic',return_value=1):
            turn = self.turn(WORK,replace(BASE,observed=self.client.now))
        with patch.object(g,'monotonic',return_value=241):
            self.assertRaises(g.Paused,turn.put,'k',b'v')
        self.assertFalse(self.store.data)

    def test_control_reserve_and_active_cap(self):
        for _ in range(4):
            self.turn(g.Units(api=3))
        self.assertRaises(g.Paused,self.turn,g.Units(api=3))
        self.assertRaises(g.Paused,g.admission,BASE,g.Units(api=899),'x')

    def test_breach_latches_and_unconfirmed_stops(self):
        turn = self.turn()
        self.client.meta['rows_written']=WORK.writes+1
        self.assertRaises(g.Paused,turn,b.command(q.HEALTH))
        self.assertRaises(g.Paused,self.turn)
        self.assertRaises(g.Paused,turn.put,'k',b'v')

    def test_uncertain_put_or_d1_exhausts_local_turn(self):
        turn = self.turn()
        with patch.object(self.store,'put',side_effect=service.Unconfirmed):
            self.assertRaises(service.Unconfirmed,turn.put,'k',b'v')
        self.assertEqual(turn.used.puts,1)
        self.assertRaises(g.Paused,turn.put,'k',b'v')
        turn = self.turn()
        with patch.object(self.client,'measured',side_effect=service.Unconfirmed):
            self.assertRaises(service.Unconfirmed,turn,b.command(q.NEXT))
        self.assertRaises(g.Paused,turn,b.command(q.NEXT))

    def test_no_partial_spend_or_unmetered_reads(self):
        turn = self.turn(replace(WORK,storage=4))
        self.assertRaises(g.Paused,turn.put,'abc',b'xy')
        self.assertEqual(turn.used,ZERO)
        self.assertFalse(self.store.data)
        turn = self.turn(replace(WORK,api=1))
        turn.put('abc',b'xy')
        self.assertRaises(g.Paused,turn.delete,'abc')
        self.assertEqual(self.store.data,{'abc':b'xy'})

    def test_end_to_end_and_cleanup(self):
        turn = self.turn()
        routes = {'Test':route()}
        turn(c.start(DAY,routes))
        body = 'strategy ' + 'private ' * 20
        response = reply(dict(jobPostingInfo=dict(jobReqId='1',jobDescription=body)))
        with (patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])),
              patch.object(g.details.requests,'get',return_value=response)):
            self.assertEqual(turn.collect(DAY,routes)[0]['outcome'],'ok')
        docs=turn.documents(routes)
        self.assertEqual(service.process(turn,docs.read,evaluate)['confirmed'],1)
        revision=turn(b.command(q.HEAD,'Test::1'))[0]['version']
        turn(b.command(q.CLOSE,'Test::1',revision,'confirmed_closed'))
        self.assertEqual(docs.sweep(),1)
        self.assertFalse(self.store.data)
        self.assertEqual((turn.used.gets,turn.used.puts,turn.used.deletes,turn.used.detail),(1,1,1,1))
        self.assertEqual(turn.used.api,turn.used.writes+3)
        self.assertNotIn('private',' '.join(self.client.db.iterdump()))

    def test_ats_stop_is_not_a_bad_source(self):
        routes = {'Test':route()}
        turn = self.turn(replace(WORK,inventory=2))
        turn(c.start(DAY,routes))
        self.assertRaises(g.Paused,turn.collect,DAY,routes)
        row = self.client(b.command(c.SUMMARY,DAY))[0]
        self.assertEqual(row['status'],'waiting')
        self.assertFalse(self.client(b.command(q.SEAL,DAY)))

    def test_rest_metadata(self):
        with patch.object(service,'HTTPSConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=b.encode(dict(success=True,result=[dict(
                success=True,results=[],meta=self.client.meta)])).encode()
            d1 = service.D1('a'*32,'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb','fixture')
            self.assertEqual(d1.measured(b.command(q.NEXT)),([],self.client.meta))

    def test_settlement_returns_only_unused_allowance(self):
        big = replace(WORK,puts=799)
        turn = self.turn(big)
        turn.put('a',b'v')
        self.assertRaises(g.Paused,self.turn,big)
        self.assertEqual(turn.finish().puts,1)
        self.assertRaises(g.Paused,turn.finish)
        self.assertRaises(g.Paused,turn.delete,'a')
        self.turn(big)
        self.assertRaises(g.Paused,self.turn,g.Units(puts=1))

    def test_no_refund_when_uncertain(self):
        turn = self.turn(replace(WORK,puts=799))
        with patch.object(self.store,'put',side_effect=service.Unconfirmed):
            self.assertRaises(service.Unconfirmed,turn.put,'k',b'v')
        self.assertRaises(g.Paused,turn.finish)
        self.assertRaises(g.Paused,self.turn,WORK)

    def test_missing_retry_and_explicit_exhaustion(self):
        from . import pilot
        from . import archive as a
        turn = self.turn()
        routes = {'Test':route()}
        turn(c.start(DAY,routes))
        docs = a.Archive(turn,turn,lambda *args:None)
        with patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])):
            c.collect(turn,DAY,routes,docs)
        with patch.object(docs,'repair',side_effect=g.details.Throttled(NOON+3500)):
            self.assertEqual(pilot.retry_one(turn,docs,DAY),'throttled')
        self.assertEqual(turn(b.command('SELECT failures FROM jw_recovery')),[dict(failures=0)])
        for expected in ('missing','missing','exhausted'):
            turn(b.command('UPDATE jw_recovery SET due=0'))
            self.assertEqual(pilot.retry_one(turn,docs,DAY),expected)
            self.assertEqual(pilot.retry_one(turn,docs,DAY),'idle')
        turn(b.command('UPDATE jw_recovery SET due=0'))
        self.assertEqual(pilot.retry_one(turn,docs,DAY),'idle')
        self.assertFalse(turn(b.command(q.SEAL,DAY)))
        revision=turn(b.command(q.HEAD,'Test::1'))[0]['version']
        self.assertTrue(turn(b.command(q.UNAVAILABLE,revision)))
        self.assertFalse(turn(b.command('SELECT * FROM jw_recovery')))
        self.assertEqual(turn(b.command(q.SEAL,DAY))[0]['partial'],1)

    def test_pilot_resumes_one_missing_and_seals_without_delivery(self):
        from . import pilot
        routes = {'Test':route()}
        setup_turn = self.turn()
        setup_turn(c.start(DAY,routes))
        setup_turn.finish()
        def step():
            return pilot.step(self.client,self.store,BASE,WORK,DAY,routes,evaluate)
        with (patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])),
              patch.object(g.details.requests,'get',return_value=reply({}))):
            first = step()
        self.assertFalse(first['sealed'])
        self.assertEqual(first['health'][0]['missing'],1)
        self.assertEqual(first['used']['detail'],1)
        response = reply(dict(jobPostingInfo=dict(jobReqId='1',jobDescription='strategy '*22)))
        with patch.object(g.details.requests,'get',return_value=response):
            second = step()
        self.assertTrue(second['sealed'])
        self.assertEqual((second['retry'],second['confirmed']),('restored',1))
        self.assertEqual(self.client(b.command(q.NEXT))[0]['selected'],1)
        self.assertFalse(self.client(b.command('SELECT * FROM jw_recovery')))
        self.assertRaises(g.Paused,step)

    def test_recovery_claim_exclusive_after_crash(self):
        from . import pilot
        turn = self.turn()
        routes = {'Test':route()}
        turn(c.start(DAY,routes))
        with (patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])),
              patch.object(g.details.requests,'get',return_value=reply({}))):
            turn.collect(DAY,routes)
        self.assertTrue(turn(b.command(pilot.TAKE,'one',DAY,3)))
        self.assertFalse(turn(b.command(pilot.TAKE,'two',DAY,3)))
        turn(b.command('UPDATE jw_recovery SET due=0'))
        self.assertTrue(turn(b.command(pilot.TAKE,'two',DAY,3)))
        self.assertFalse(turn(b.command(pilot.MISS,'one')))
        self.assertEqual(turn(b.command(pilot.MISS,'two')),[dict(failures=1)])
