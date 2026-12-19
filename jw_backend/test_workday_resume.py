"""Synthetic SQLite and HTTP fixtures for Workday detail-first recovery."""
import json
import sqlite3
import time
import unittest
from unittest.mock import patch

from . import backend as b, budget, collection as c, details, pages
from .test_archive import Memory, reply
from .test_budget import BASE, WORK, Local, setup
from .test_collection import DAY, posting, route


class WorkdayResume(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        setup(self.db)
        self.client, self.store = Local(self.db), Memory()
        self.routes = {'Test':route()}
        self.client(c.start(DAY,self.routes))
        self.events = []
        self.rows = [posting(1),posting(2),posting(3,location='Paris'),posting(4)]
        self.throttles = 2
        self.enterContext(patch.object(budget,'sleep'))
        self.enterContext(patch.object(details,'pace_workday'))
        session = self.enterContext(patch.object(pages.collector,'get_session'))
        session.return_value.request.side_effect = self.inventory
        self.enterContext(patch.object(details.requests,'get',side_effect=self.detail))

    def inventory(self, method, url, **kwargs):
        self.assertEqual(method,'POST')
        self.assertEqual(kwargs['json'],dict(appliedFacets={},limit=20,offset=0,searchText=''))
        self.events.append(('inventory',0))
        response = reply({})
        response.json.return_value = dict(total=len(self.rows),jobPostings=self.rows)
        return response

    def detail(self, url, **kwargs):
        sid = int(url.rpartition('_R')[2])
        self.events.append(('detail',sid))
        response = reply(dict(jobPostingInfo=dict(jobReqId=str(sid),
                            jobDescription='Synthetic description with strategy and analysis. '*6)))
        if sid==2 and self.throttles:
            self.throttles -= 1
            response.status_code = 429
            response.headers = {'Retry-After':'2100'}
        return response

    def collect(self):
        turn = budget.reserve(self.client,self.store,BASE,WORK)
        result = pages.collect(turn,DAY,self.routes)
        return result,turn.finish()

    def advance_clock(self):
        # Move only the in-memory cooldown records past the simulated deadline.
        self.db.execute("UPDATE jw_source SET retry_at=0 WHERE status='retry'")
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.db.execute('UPDATE jw_detail_pause SET until_at=0')

    def test_sustained_throttle_skips_inventory_until_detail_recovers(self):
        first, used = self.collect()
        self.assertEqual(first['outcome'],'retry')
        self.assertGreaterEqual(first['cooldown'],int(time.time())+2099)
        self.assertEqual(self.events,[('inventory',0),('detail',1),('detail',2)])
        self.assertEqual((used.inventory,used.detail),(3,2))
        self.assertIsNone(self.collect()[0])
        cursor = self.client(b.command(pages.READ,DAY,'Test'))[0]['cursor']
        marker = json.loads(cursor)['detail_retry']
        self.assertEqual(len(marker),2)
        self.assertEqual(self.client(b.command('SELECT revision FROM jw_item WHERE id=?','Test::2')),
                         [dict(revision=marker[0])])
        self.assertNotIn('Business Analyst',cursor)
        self.advance_clock()
        second, used = self.collect()
        self.assertEqual(second['outcome'],'retry')
        self.assertEqual((used.inventory,used.detail),(0,1))
        self.assertEqual(self.events[-1],('detail',2))
        self.assertEqual(self.db.execute('SELECT rows_seen,pages FROM jw_scale_source').fetchone(),(0,0))
        self.advance_clock()
        third, used = self.collect()
        self.assertEqual((third['outcome'],third['observed']),('ok',3))
        self.assertEqual((used.inventory,used.detail),(3,2))
        self.assertEqual(self.events,[('inventory',0),('detail',1),('detail',2),('detail',2),
                                      ('inventory',0),('detail',2),('detail',4)])
        self.assertEqual(self.db.execute('SELECT rows_seen,pages,checkpoints FROM jw_scale_source').fetchone(),
                         (4,1,1))
        self.assertFalse(self.client(b.command(pages.READ,DAY,'Test')))
        self.assertNotIn('Synthetic description',' '.join(self.db.iterdump()))

    def test_changed_metadata_requires_a_fresh_validated_detail(self):
        self.throttles = 1
        self.collect()
        self.rows[1] = posting(2,title='New title at the same identity')
        self.advance_clock()
        result, used = self.collect()
        self.assertEqual((result['outcome'],result['observed']),('ok',3))
        self.assertEqual((used.inventory,used.detail),(3,3))
        self.assertEqual(self.events[3:],[('detail',2),('inventory',0),('detail',2),('detail',4)])

    def test_replaced_full_page_defers_excess_detail_without_overrun(self):
        self.throttles = 1
        self.collect()
        self.rows = [posting(i) for i in range(10,30)]
        self.advance_clock()
        from .scheduled import SCALE_TICK
        turn = budget.reserve(self.client,self.store,BASE,SCALE_TICK)
        result = pages.collect(turn,DAY,self.routes)
        used = turn.finish()
        self.assertEqual((result['outcome'],used.detail),('ok',20))
        self.assertEqual(self.db.execute(
            "SELECT count(*) FROM jw_item WHERE state='missing' AND CAST(substr(id,7) AS INTEGER)>=10"
        ).fetchone(),(1,))

    def test_malformed_marker_stops_before_http(self):
        self.collect()
        self.db.execute("""UPDATE jw_cursor SET cursor='{"detail_retry":["invalid"]}'""")
        self.advance_clock()
        self.events.clear()
        result, _ = self.collect()
        self.assertEqual(result['code'],'SCHEMA_CHANGED')
        self.assertFalse(self.events)

    def test_third_throttle_respects_attempt_ceiling(self):
        self.throttles = 3
        first, _ = self.collect()
        self.advance_clock()
        second, _ = self.collect()
        # A newly eligible row remains visible on the final partial attempt.
        self.rows[2] = posting(3)
        self.advance_clock()
        third, _ = self.collect()
        results = (first,second,third)
        self.assertEqual([r['outcome'] for r in results],['retry','retry','partial'])
        self.assertEqual(self.events.count(('inventory',0)),2)
        self.assertEqual(self.db.execute('SELECT state FROM jw_item WHERE id=?',('Test::3',)).fetchone(),
                         ('missing',))
        self.assertEqual(self.db.execute('SELECT rows_seen,pages,throttled FROM jw_scale_source').fetchone(),
                         (0,0,3))
        self.assertFalse(self.client(b.command(pages.READ,DAY,'Test')))


class WorkdayFacetExperiment(unittest.TestCase):
    def test_primary_facets_and_text_queries_can_miss_locally_eligible_rows(self):
        # Facet IDs and matching behavior model a hypothetical tenant.
        rows = [
            (posting(1), 'city-a'),
            (posting(2,location='London'), 'city-b'),
            (posting(3,location='Paris | Milano'), 'city-c'),
            (posting(4,location='Milano'), None),
            (posting(5,location='Paris'), 'city-c'),
        ]
        workday = route()

        def get_ids(*, facets=(), search=''):
            def send(url, *, json, **kwargs):
                # Simulate city facets indexing primary locations only and text
                # search indexing titles but omitting locationsText.
                match = [row for row, primary in rows
                         if (not facets or primary in facets)
                         and search.casefold() in row['title'].casefold()]
                return dict(total=len(match),jobPostings=match)

            _, jobs = pages._workday(workday.mapping,0,send)
            ids, bad = c.normalize(workday,jobs)
            self.assertFalse(bad)
            return set(ids)

        exhaustive = get_ids()
        self.assertEqual(exhaustive,{'Test::1','Test::2','Test::3','Test::4'})
        selected = get_ids(facets=('city-a',)) | get_ids(facets=('city-b',))
        self.assertEqual(exhaustive-selected,{'Test::3','Test::4'})
        self.assertEqual(get_ids(search='Milan') | get_ids(search='London'),set())
