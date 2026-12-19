"""No network. Exercise all ten mappings with private, synthetic content."""
import sqlite3
import time
import unittest
from unittest.mock import patch

from . import backend as b, budget, collection, operations, pages, runner, scheduled
from .test_archive import Memory
from .test_budget import BASE, Local, setup
from .test_collection import posting, blocked
from . import test_runner
from dataclasses import replace


class Scale(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        setup(self.db)
        self.client = Local(self.db)
        self.client.calls = 0
        self.store = Memory()
        self.start = BASE.observed
        limits = dict.fromkeys(('next','answer','preview','maintain'),scheduled.LIMIT)
        limits['tick'] = scheduled.SCALE_TICK
        self.host = runner.Runner(self.client,self.store,self.snapshot,limits)
        self.enterContext(patch.object(budget,'sleep'))
        self.enterContext(patch.object(pages.details,'details',
            return_value=lambda k,j:'Private consulting strategy '*15))
        self.send = self.enterContext(patch.object(pages,'_request',side_effect=self.inventory))
        self.enterContext(patch.object(budget.Turn,'fetch',side_effect=self.feed))
        self.reader = self.enterContext(patch.object(scheduled,'exchange',side_effect=self.read))

    def snapshot(self):
        self.start += 25
        self.client.now = self.start
        return replace(BASE,observed=self.start)

    def cycle(self,day):
        return scheduled.scale(self.host,day,self.client,int(time.time()))

    def feed(self,mapping):
        jobs = [collection.collector.compact_job(mapping['company'],i,title='Business Analyst',
                location='Milan',canonical=f'https://example.invalid/{i}') for i in range(6)]
        return dict(jobs=jobs,coverage='VERIFIED',inventory_count=28),True

    def inventory(self,turn,url,**kwargs):
        if 'myworkdayjobs' in url:
            i = kwargs['json']['offset']
            return dict(total=3,jobPostings=[posting(i+1,location='Paris' if i<2 else 'Milano')])
        if 'ashbyhq' in url:
            return dict(jobs=[test_runner.Cloud.ashby(i) for i in range(6)])
        if 'smartrecruiters' in url:
            return dict(totalFound=1,content=[dict(id='1',name='Business Analyst',
                        location=dict(city='Milano'))])
        params = kwargs['params']
        for city,spec in collection.collector.AMAZON_TARGETS.items():
            country=next(iter(spec['country_codes']))
            if params['base_query']==spec['probe']:
                return dict(jobs=[dict(normalized_location=f'{city}, {country}')])
        if params['normalized_location[]'].startswith('Milan'):
            return dict(hits=1,jobs=[test_runner.Cloud.amazon_row()])
        return dict(hits=0,jobs=[])

    def read(self,op,packet):
        self.assertEqual(op,'read')
        return [[80,'fit',1,'cv','junior','unknown','career','challenge','ok','learning']
                for _ in packet['items']]

    def test_two_days_restart_mid_collection_and_monitor(self):
        self.client.calls=540
        limited = self.cycle('2025-12-19')
        self.assertEqual(limited['reason'],'window_limit')
        self.client.calls=0
        first = self.cycle('2025-12-19')
        self.assertEqual(first['state'],'complete',first['sources'])
        self.assertEqual((first['expected'],first['fresh'],first['selected']),(10,30,30))
        self.assertEqual(self.reader.call_count,6)
        self.assertNotIn('preview',first)
        second = self.cycle('2025-12-20')
        self.assertEqual((second['state'],second['unchanged'],second['evaluations']),('complete',30,0))
        self.assertEqual(second['consumed']['puts'],0)
        self.assertEqual(len(self.store.data),30)
        self.assertEqual(self.reader.call_count,6)
        stats = self.db.execute('SELECT rows_seen,pages,checkpoints FROM jw_scale_source')
        observed = stats.fetchall()
        self.assertEqual(len(observed),20)
        self.assertTrue(all(p==n for _,p,n in observed))
        self.assertEqual(sum(r for r,_,_ in observed),204)
        self.assertEqual(self.db.execute('SELECT count(*) FROM jw_selection').fetchone()[0],30)
        self.assertFalse(self.db.execute('PRAGMA foreign_key_check').fetchall())

    def test_throttle_is_counted_and_isolated(self):
        self.send.side_effect = [blocked()]
        scope = operations.routes_for(['Mastercard'])
        first = operations.supervise(self.host,scope,day='2025-12-19',window=lambda:True)
        self.assertEqual(first['state'],'backoff')
        self.assertEqual(self.db.execute('SELECT attempts,throttled,rows_seen FROM jw_scale_source').fetchone(),(1,1,0))
        self.db.execute('UPDATE jw_source SET retry_at=0')
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.send.side_effect = self.inventory
        recovered=operations.supervise(self.host,scope,day='2025-12-19',window=lambda:True)
        self.assertEqual(recovered['state'],'evaluate')
        self.assertEqual(self.db.execute('SELECT attempts,throttled,rows_seen FROM jw_scale_source').fetchone(),(4,1,3))
