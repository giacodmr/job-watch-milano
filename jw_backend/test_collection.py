"""Offline integration. Synthetic payloads cross the real ATS parsers and SQL triggers."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import requests

from . import backend as b, collection as c, queries as q

DAY = '2025-01-15'


def route(name='Test', family='Workday', tier='A', host=None):
    host = host or name.lower() + '.wd1.myworkdayjobs.com'
    ats = dict(inventory_url=f'https://{host}/Careers', family=family, tenant='example')
    entry = dict(company=name, ats=ats, verification=dict(level='FULL'), batch='JW1')
    adapter = c.collector.choose(entry).__name__
    return c.Route(entry, ('Milan','London'), tier, adapter, host)


def posting(i=1, title='Business Analyst', location='Milano'):
    return dict(jobReqId=str(i), title=title, locationsText=location,
                externalPath=f'/job/Milan/Business-Analyst_R{i}', postedOn='Posted Yesterday')


def blocked(seconds='1800'):
    response = requests.Response()
    response.status_code = 429
    response.headers['Retry-After'] = seconds
    return requests.HTTPError('PRIVATE_ERROR', response=response)


def doc(key, job, revision):
    return 'd_' + revision


class Integration(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        for _ in range(2):
            for statement in b.migrations():
                self.db.execute(statement)
        self.routes = {'Test':route()}

    def runq(self, request, *args):
        return b.local(self.db, b.command(request, *args) if isinstance(request,str) else request)

    def plan(self, routes=None, day=DAY):
        if routes:
            self.routes = routes
        self.runq(c.start(day, self.routes))

    def collect(self, **kw):
        return c.collect(self.runq, DAY, self.routes, kw.pop('document',doc), **kw)

    def test_workday_partial_429_restart(self):
        self.plan()
        with patch.object(c.collector, 'post_json', side_effect=[
                dict(total=2, jobPostings=[posting()]), blocked()]) as http:
            result = self.collect()
        self.assertEqual(http.call_count, 2)
        self.assertEqual(result[0]['outcome'], 'retry')
        self.assertEqual(result[0]['code'], 'HTTP_429')
        self.assertEqual(self.runq(q.HEALTH)[0]['work'], 1)
        self.assertFalse(self.runq(q.SEAL, DAY))
        second = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(second.close)
        self.db.backup(second)
        self.assertIsNone(c.take(lambda req:b.local(second,req), DAY))
        self.assertNotIn('PRIVATE_ERROR', ' '.join(second.iterdump()))
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.db.execute('UPDATE jw_source SET retry_at=0 WHERE retry_at IS NOT NULL')
        with patch.object(c.collector,'post_json',return_value=dict(
                total=2,jobPostings=[posting(),posting(2)])):
            self.assertEqual(self.collect()[0]['outcome'],'ok')
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],2)
        self.assertEqual(self.runq(c.SUMMARY,DAY)[0]['attempts'],2)

    def test_same_host_and_late_result(self):
        self.plan({'A':route('A',host='shared.invalid'),
                   'B':route('B',host='shared.invalid')})
        a = c.take(self.runq, DAY)
        self.assertIsNone(c.take(self.runq, DAY))
        self.db.execute('UPDATE jw_fetch SET expires=0 WHERE token=?',(a['token'],))
        successor = c.take(self.runq, DAY)
        self.assertEqual(successor['source'],a['source'])
        self.assertRaises(sqlite3.IntegrityError, self.runq, c.WRITE, a['token'], '[]', '[["test","new",0,0]]')
        self.assertRaises(c.Unconfirmed, c.finish, self.runq, a, 'ok', 'VERIFIED')
        c.finish(self.runq, successor, 'unavailable','HTTP_429', deadline=4102444800)
        self.assertIsNone(c.take(self.runq, DAY))

    def test_cross_day_rate_limit_and_finite_retry(self):
        self.plan()
        for attempt in range(3):
            self.db.execute('UPDATE jw_fetch SET cooldown=0')
            self.db.execute('UPDATE jw_source SET retry_at=0 WHERE retry_at IS NOT NULL')
            with patch.object(c.collector,'post_json',side_effect=blocked('invalid')) as http:
                result = self.collect()
            self.assertEqual(http.call_count,1)
            self.assertEqual(result[0]['outcome'], 'retry' if attempt < 2 else 'unavailable')
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['partial'],1)
        self.plan(day='2025-01-16')
        self.assertIsNone(c.take(self.runq,'2025-01-16'))

    def test_greenhouse_workday_bounded_and_no_legacy_writes(self):
        self.plan({'Test':route(), 'Green':route('Green','Greenhouse')})
        data = dict(jobs=[dict(id=11,title='Strategy',location=dict(name='Milano'),
                               absolute_url='https://green.example/jobs/11',content='PRIVATE_BODY')])
        jobs = [posting(i) for i in range(45)] + [
            posting(0),posting(51,location='New London, CT, US'),
            posting(52,title='Software Engineer'),posting(53,location='Rome, GA, US')]
        with (patch.object(c.collector,'post_json',return_value=dict(total=len(jobs),jobPostings=jobs)),
              patch.object(c.collector,'get_json',return_value=data),
              patch.object(c.collector,'write_json',side_effect=AssertionError),
              patch.object(c.collector,'record_error',side_effect=AssertionError)):
            result = self.collect(workers=2)
        self.assertEqual(sorted(r['outcome'] for r in result),['ok','ok'])
        self.assertEqual(self.runq(q.HEALTH)[0]['work'],46)
        self.assertNotIn('PRIVATE_BODY',' '.join(self.db.iterdump()))
        self.assertEqual(self.runq(q.HEAD,'Test::52')[0]['state'],None)
        self.assertEqual(len(self.runq(b.claim('a'))),20)
        self.assertEqual(len(self.runq(b.claim('b'))),20)
        self.assertEqual(len(self.runq(b.claim('c'))),6)

    def test_no_false_close_or_unchanged_requeue(self):
        self.plan()
        with patch.object(c.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])):
            self.collect()
        row = self.runq(b.claim('a'))[0]
        self.runq(b.submit('a',[b.assess(row,90,'Test')]))
        self.runq(q.SEAL,DAY)
        for day, jobs in [('2025-01-16',[]), ('2025-01-17',[dict(posting(),postedOn='Posted Today')]),
                          ('2025-01-18',[posting(title='Pricing Analyst')])]:
            self.plan(day=day)
            with patch.object(c.collector,'post_json',return_value=dict(total=len(jobs),jobPostings=jobs)):
                c.collect(self.runq,day,self.routes,doc)
            head = self.runq(q.HEAD,'Test::1')[0]
            if day.endswith('18'):
                self.assertEqual(head['state'],'pending')
                self.assertNotEqual(head['version'],row['revision'])
            else:
                self.assertEqual(head['state'],'keep')
                self.assertTrue(self.runq(q.SEAL,day))

    def test_jd_missing_and_bad_row(self):
        self.plan()
        with patch.object(c.collector,'post_json',return_value=dict(
                total=2,jobPostings=[posting(),posting(2,title=None)])):
            result = self.collect(document=lambda *args:None)
        self.assertEqual(result[0]['code'],'BAD_RECORD')
        self.assertEqual(self.runq(q.HEALTH)[0]['missing'],1)
        self.assertFalse(self.runq(q.SEAL,DAY))

    def test_probe_never_claims_full_coverage(self):
        self.plan({'Test':route('Test','Unknown')})
        result = self.collect(fetch=lambda _: (dict(jobs=[],coverage='VERIFIED'),True))
        self.assertEqual(result[0]['code'],'SITE_ONLY')
        self.assertEqual(self.runq(q.SEAL,DAY)[0]['partial'],1)

    def test_route_change_cannot_run(self):
        self.plan()
        self.routes['Test']=route(host='another.invalid')
        with patch.object(c.collector,'post_json') as http:
            self.assertEqual(self.collect()[0]['outcome'],'integrity')
            http.assert_not_called()
        self.assertFalse(self.runq(q.SEAL,DAY))

    def test_registry_full_metadata_and_drift(self):
        with tempfile.TemporaryDirectory() as root:
            def save(file, value):
                (Path(root)/file).write_text(json.dumps(value))
            save('companies_job_watch_v2.json',dict(companies=[dict(company='Test',tier=None)]))
            save('job_watch_rules.json',dict(excluded_companies=[]))
            batches = {}
            for part in c.collector.BATCHES:
                entries=[route().mapping] if part=='jw1' else []
                save(f'ats_mapping_{part}.json',dict(batch=part.upper(),companies=entries))
                batches[part.upper()]=dict(companies=[r['company'] for r in entries])
            save('job_watch_batches.json',dict(batches=batches))
            self.assertEqual(c.registry(root)['Test'].adapter,'collect_workday')
            batches['JW1']['companies'].append('missing')
            save('job_watch_batches.json',dict(batches=batches))
            self.assertRaises(ValueError,c.registry,root)

    def test_recover_lost_ack(self):
        self.plan()
        def lose(request):
            rows=self.runq(request)
            if request['sql'] in (c.TAKE,c.FINISH) and rows:
                raise c.Unconfirmed
            return rows
        with patch.object(c.collector,'post_json',return_value=dict(total=0,jobPostings=[])):
            result=c.collect(lose,DAY,self.routes,doc)
        self.assertEqual(result[0]['outcome'],'ok')
        self.assertEqual(self.runq(c.SUMMARY,DAY)[0]['attempts'],1)

    def test_interruption_after_429_during_document_lookup(self):
        self.plan()
        with patch.object(c.collector, 'post_json', side_effect=[
                dict(total=2, jobPostings=[posting()]), blocked('7200')]):
            def interrupt(*args):
                raise RuntimeError('interrupted')
            self.assertRaises(RuntimeError, self.collect, document=interrupt)
        self.db.execute('UPDATE jw_fetch SET expires=0')
        self.assertIsNone(c.take(self.runq, DAY))
        self.assertGreater(self.runq('SELECT cooldown-unixepoch() AS delay FROM jw_fetch')[0]['delay'],7100)
        self.assertFalse(self.runq(q.SEAL,DAY))

    def test_lost_document_and_closed_or_unknown_not_imported(self):
        self.plan()
        def missing(*args):
            raise FileNotFoundError
        with patch.object(c.collector, 'post_json', return_value=dict(total=1, jobPostings=[posting()])):
            self.collect(document=missing)
        self.assertEqual(self.runq(q.HEALTH)[0]['missing'],1)
        sample = dict(company='Test',source_id='1',location='Milan',title='Title',
                      canonical_url='https://example.invalid/1')
        found, errors = c.normalize(route(), [dict(sample,status=s) for s in ('CLOSED','UNKNOWN')])
        self.assertEqual((len(found),errors),(0,2))
