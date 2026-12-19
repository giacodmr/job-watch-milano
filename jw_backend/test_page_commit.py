"""Offline recovery, accounting and Workday pacing. SQLite only."""
import sqlite3
import time
import unittest
from unittest.mock import patch

from . import backend as b, collection as c, details, operations, pages, scheduled
from . import test_scale
from .test_collection import DAY, posting, route
from .test_budget import setup


class PageCommit(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        setup(self.db)
        self.runq = lambda request: b.local(self.db, request)
        self.runq(c.start(DAY, {'Test':route()}))

    def stats(self):
        return self.db.execute('SELECT rows_seen,pages,checkpoints FROM jw_scale_source').fetchone()

    def test_bad_cursor_rolls_back_metrics_and_release(self):
        lease = c.take(self.runq,DAY)
        self.assertRaises(sqlite3.IntegrityError, self.runq,
                          b.command(pages.ADVANCE,lease['token'],'{',0,20))
        self.assertEqual(self.stats(), (0,0,0))
        self.assertIsNone(c.take(self.runq,DAY))
        self.runq(b.command(pages.ADVANCE,lease['token'],'{"offset":20}',2,20))
        self.assertEqual(self.stats(), (20,1,1))

    def test_cursor_survives_lost_claim_and_stale_final_replay(self):
        first = c.take(self.runq,DAY)
        self.runq(b.command(pages.ADVANCE,first['token'],'{"offset":20}',2,20))

        def lost(request):
            rows = self.runq(request)
            if request['sql']==c.TAKE:
                raise c.Unconfirmed
            return rows

        second = c.take(lost,DAY)
        self.assertEqual((second['page_cursor'],second['observed']),('{"offset":20}',2))
        done = b.command(pages.ADVANCE,second['token'],'',4,10)
        self.runq(done)
        self.assertRaises(sqlite3.IntegrityError,self.runq,done)
        self.assertIsNone(c.take(self.runq,DAY))
        self.assertEqual(self.stats(),(30,2,2))
        self.assertEqual(self.runq(b.command(c.SUMMARY,DAY))[0]['status'],'ok')
        self.assertFalse(self.runq(b.command(pages.READ,DAY,'Test')))

    def test_host_spacing_is_local_and_independent(self):
        with patch.object(details,'_workday_next',{}), patch.object(details,'sleep') as sleep, \
                patch.object(details,'monotonic',side_effect=[0,0.1,0.25,1.0]):
            details.pace_workday('a.myworkdayjobs.com')
            details.pace_workday('b.myworkdayjobs.com')
            details.pace_workday('a.myworkdayjobs.com')
            details.pace_workday('example.invalid')
        sleep.assert_called_once_with(0.75)


class WorkdayRetry(unittest.TestCase):
    def exercise(self, drift=False):
        lab = test_scale.Scale('test_throttle_is_counted_and_isolated')
        self.addCleanup(lab.doCleanups)
        lab.setUp()
        # Synthetic last pages at three different offsets, five missing details.
        plan = {'Mastercard':(0,3),'Visa':(240,1),'Nike':(320,1)}
        routes = operations.routes_for(list(plan))
        hosts = {v.bucket:k for k,v in routes.items()}
        delayed = set()
        fetched = {n:[] for n in plan}

        def feed(turn,url,**kw):
            name = hosts[url.split('/')[2]]
            offset = kw['json']['offset']
            fetched[name].append(offset)
            pos,n = plan[name]
            change = drift and name=='Visa' and name in delayed
            return dict(total=pos+20+int(change),jobPostings=[
                posting(i+1,location='Milano' if pos<=i<pos+n else 'Paris')
                for i in range(offset,offset+20)])

        def fetch(key,job):
            if job['company'] not in delayed:
                delayed.add(job['company'])
                raise details.Throttled(int(time.time()+900))
            return 'Synthetic consulting strategy '*15

        def read(pkt,attempt):
            return scheduled.envelope(pkt['batch'],lab.read('read',pkt),scheduled.excerpts(pkt))

        def run():
            return operations.supervise(lab.host,routes,day=DAY,window=lambda:True,read=read,steps=96)

        lab.send.side_effect = feed
        with patch.object(details,'details',return_value=fetch):
            first = run()
            self.assertEqual((first['missing'],first['evaluations']),(5,0))
            self.assertEqual(lab.db.execute('SELECT sum(throttled) FROM jw_scale_source').fetchone(),(3,))
            fetched = {n:[] for n in plan}
            self.assertEqual(run()['missing'],5)
            self.assertFalse(any(fetched.values()))
            # Advance only the simulated cooldown in this in-memory database.
            lab.db.execute('UPDATE jw_source SET retry_at=0')
            lab.db.execute('UPDATE jw_fetch SET cooldown=0')
            result = run()
            self.assertEqual(fetched,{n:[pos] for n,(pos,_) in plan.items()})
            self.assertEqual((result['observed'],result['evaluations'],result['missing'],
                              result['inconsistent']),(5,5,0,0))
            return result

    def test_resume_only_interrupted_pages(self):
        self.assertTrue(self.exercise()['complete'])

    def test_total_changed_during_pause_is_partial(self):
        report = self.exercise(drift=True)
        self.assertEqual(report['state'],'partial')
        self.assertEqual(next(r['code'] for r in report['sources'] if r['source']=='Visa'),
                         'INVENTORY_DRIFT')
