"""Acceptance tests with synthetic ATS payloads and private in-memory storage."""
from dataclasses import replace
from datetime import datetime
import sqlite3
import unittest
from unittest.mock import patch, Mock

from . import backend as b, budget, collection, daily, operations as op, pages
from . import queries as q, runner, semantic, service
from .test_archive import Memory
from .test_budget import BASE, WORK, Local, setup
from .test_collection import DAY, posting, route, blocked
from .test_semantic import answer


class Editions(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(self.db.close)
        setup(self.db)
        self.store = Memory()
        self.client = Local(self.db)
        self.routes = {'Test':route()}
        self.units = dict.fromkeys(('tick','preview','next','answer','maintain'),WORK)
        self.clock = BASE.observed
        self.enterContext(patch.object(budget,'sleep'))
        self.content = {}
        def load(key,job):
            return self.content.get(key,'strategy and analysis '*20)
        self.enterContext(patch.object(pages.details,'details',return_value=load))
        self.http = self.enterContext(patch.object(pages,'_request'))

    def measure(self):
        self.clock += 15
        self.client.now = self.clock
        return replace(BASE,observed=self.clock)

    def restart(self):
        return runner.Runner(self.client,self.store,self.measure,self.units)

    def cycle(self, rows, day=DAY, read=None, **kw):
        self.http.return_value = dict(total=len(rows),jobPostings=rows)
        return op.supervise(self.restart(),self.routes,day=day,
                            read=read or (lambda packet,i:b.encode(answer(packet))),**kw)

    def test_three_editions_rejection_text_only_metadata_and_personal_overlay(self):
        jobs = [posting(1),posting(2),posting(3),posting(4,'Internship')]
        def decide(packet,attempt):
            data = answer(packet)
            data['answers'][0]['score'] = 30
            return b.encode(data)
        first = self.cycle(jobs,read=decide)
        self.assertEqual(first['state'],'complete',first)
        self.assertEqual([first[k] for k in ('observed','fresh','filtered','available',
                         'evaluations','receipts','selected')],[4,4,1,3,3,1,2])
        self.assertEqual(first['removed'],1)
        self.assertGreater(first['consumed']['api'],0)
        old = first['preview']
        second = self.cycle(jobs,'2025-01-16')
        self.assertEqual([second[k] for k in ('observed','unchanged','evaluations','receipts',
                         'selected','available')],[4,4,0,0,0,3])
        self.assertEqual(second['preview']['new'],[])
        rejected, = self.client(b.command("SELECT id FROM jw_item WHERE state IS NULL AND instr(fp,':')>0"))
        keep,other = self.client(b.command("SELECT id,revision FROM jw_item WHERE state='keep' ORDER BY id"))
        self.content[rejected['id']] = 'new strategy work '*20
        jobs[int(keep['id'].split('::')[1])-1] = posting(keep['id'].split('::')[1],'Strategy Analyst')
        self.client(b.command(q.SAVE,'s',keep['id'],keep['revision'],'saved'))
        third = self.cycle(jobs,'2025-01-17')
        self.assertEqual([third[k] for k in ('modified','unchanged','evaluations','selected')],[2,2,2,2])
        self.client(b.command(q.SAVE,'a',other['id'],other['revision'],'applied'))
        self.client(b.command(q.CLOSE,other['id'],other['revision'],'confirmed_closed'))
        self.restart().maintain()
        self.client(b.command(q.SEND,DAY,'token'))
        self.client(b.command(q.CONFIRM,'token'))
        historic = daily.preview(self.client,day=DAY)
        self.assertEqual(historic['saved'][0]['current_state'],'changed')
        self.assertEqual(historic['already_handled'][0]['current_state'],'closed')
        self.assertEqual(historic['saved'][0]['title'],old['new'][0]['title'])
        self.assertNotIn('strategy and analysis',' '.join(self.db.iterdump()))
        self.assertFalse(self.db.execute('SELECT * FROM jw_seen').fetchall())
        self.assertFalse(self.db.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(self.db.execute('PRAGMA quick_check').fetchone()[0],'ok')
        self.assertRaises(sqlite3.IntegrityError,self.db.execute,'DELETE FROM jw_selection')
        self.assertEqual(self.restart().preview('2025-01-16')['new'],[])

    def test_large_incremental_feed_and_grouped_live_checks(self):
        self.routes = {'Test':route('Test','Greenhouse')}
        jobs = [collection.collector.compact_job('Test',i,title='Business Analyst',
                  location='Milan',canonical=f'https://example.invalid/{i}') for i in range(25)]
        seen = []
        self.db.set_trace_callback(seen.append)
        with patch.object(budget.Turn,'fetch',return_value=(dict(
                jobs=jobs,coverage='VERIFIED',inventory_count=len(jobs)),True)):
            first = self.cycle([])
            self.assertEqual(first['state'],'complete',first)
            self.assertEqual((first['selected'],first['receipts'],first['evaluations']),(25,5,25))
            self.assertEqual(sum('SELECT handle,unixepoch()-created' in sql for sql in seen),10)
            self.assertEqual(first['consumed']['gets'],50)
            second = self.cycle([],'2025-01-16')
            self.assertEqual((second['unchanged'],second['evaluations'],second['consumed']['puts']),(25,0,0))
            self.assertEqual(self.db.execute('SELECT count(*) FROM jw_item').fetchone()[0],25)

    def test_real_clock_boundaries_and_pre_migration_history(self):
        for day in ('2025-03-30','2025-10-26','2025-10-27'):
            self.client(b.plan(day,['X']))
            self.client(b.source(day,'X','ok'))
            at = datetime.fromisoformat(day).replace(tzinfo=op.ROME)
            for hour,minute,ok in ((0,0,False),(8,45,True),(10,0,True)):
                if minute==45 and day.endswith('27'):
                    continue
                now = int(at.replace(hour=hour,minute=minute).timestamp())-int(not ok)
                from .test_budget import execute
                sealed = execute(self.db,b.command(q.SEAL,day),now)
                self.assertEqual(bool(sealed),ok)
                if ok:
                    self.assertEqual(bool(execute(self.db,b.command(q.SEND,day,day),now)),hour>=9)
                    break
        from contextlib import closing
        with closing(sqlite3.connect(':memory:')) as db:
            statements = list(b.migrations())
            split = next(i for i,s in enumerate(statements) if 'CREATE TABLE IF NOT EXISTS jw_progress' in s)
            for sql in statements[:split]:
                db.execute(sql)
            db.execute("INSERT INTO jw_day VALUES('2020-01-01',1,2,0,1,'ready',NULL,NULL)")
            for sql in statements[split:]:
                db.execute(sql)
            with self.assertRaisesRegex(service.Paused,'snapshot unavailable'):
                daily.preview(lambda cmd:b.local(db,cmd),day='2020-01-01')

    def test_restart_expiry_lost_ack_and_second_read(self):
        pending = self.cycle([posting()],read=lambda *_:'NEXT')
        self.assertEqual((pending['state'],pending['complete']),('invalid_reply',False))
        self.db.execute('UPDATE jw_packet SET expires=0')
        self.db.execute('UPDATE jw_item SET expires=0')
        turn = self.restart().turn('preview')
        self.assertEqual(op.report(turn,DAY)['state'],'expired_batch')
        turn.finish()
        actual = self.client.measured
        lost = []
        def measured(req):
            out = actual(req)
            if req['sql']==semantic.ACCEPT and not lost:
                lost.append(1)
                raise service.Unconfirmed
            return out
        read = Mock(side_effect=lambda packet,i:b.encode(answer(packet,68)))
        with patch.object(self.client,'measured',side_effect=measured):
            final = self.cycle([],day='2025-01-16',read=read)
        self.assertEqual((final['day'],final['state']),(DAY,'complete'),final)
        self.assertEqual((read.call_count,final['evaluations'],final['second_reads'],final['receipts']),(2,2,1,2))
        self.assertEqual(self.http.call_count,1)
        self.assertEqual(len(lost),1)

    def test_backoff_missing_exhaustion_and_partial(self):
        self.http.side_effect = [blocked()]
        wait = self.cycle([])
        self.assertEqual(wait['state'],'backoff')
        self.assertGreater(wait['next_attempt'],0)
        self.assertFalse(self.cycle([])['complete'])
        self.assertEqual(self.http.call_count,1)
        self.http.side_effect = None
        self.db.execute('UPDATE jw_source SET retry_at=0')
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.content['Test::1'] = None
        waiting = self.cycle([posting()])
        self.assertEqual(waiting['state'],'missing_jd',waiting)
        self.assertTrue(waiting['next_attempt'])
        self.db.execute('UPDATE jw_recovery SET due=0')
        self.content.clear()
        ready = self.cycle([])
        self.assertEqual((ready['selected'],ready['available']),(1,1))
        self.content['Test::2'] = None
        self.cycle([posting(2)],'2025-01-16')
        self.db.execute('UPDATE jw_recovery SET due=0,failures=3')
        result = self.cycle([],'2025-01-16')
        self.assertEqual((result['state'],result['complete']),('partial',False))
        self.assertTrue(result['preview']['partial'])
        self.assertEqual(self.db.execute("SELECT state FROM jw_item WHERE id='Test::2'").fetchone()[0],'unavailable')

    def test_competing_start_and_quota_stop(self):
        def other(*args,**kwargs):
            second = op.supervise(self.restart(),self.routes,day=DAY)
            self.assertEqual(second['state'],'busy')
            return dict(total=1,jobPostings=[posting()])
        self.http.side_effect = other
        result = self.cycle([],steps=1)
        self.assertEqual(result['state'],'processing')
        self.assertFalse(result['complete'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM jw_day').fetchone()[0],1)
        self.units['tick'] = replace(WORK,puts=1001)
        self.assertEqual(self.cycle([])['state'],'quota_paused')

    def test_configured_scope_has_no_trial_slots(self):
        targets = ['Amazon','Qonto','Adyen','Mastercard','Visa','Nike','Roland Berger']
        routes = op.routes_for(targets)
        self.assertEqual(list(routes),targets)
        self.assertFalse(any(r.mapping.get('jw_sample') for r in routes.values()))
        self.assertEqual(routes['Qonto'].adapter,'collect_ashby')
        self.assertRaises(ValueError,op.routes_for,['unknown'])

    def test_receipt_discrepancy_prevents_seal(self):
        self.cycle([posting()],steps=1)
        self.db.execute('DELETE FROM jw_receipt')
        state = self.cycle([])
        self.assertEqual((state['state'],state['reason']),('integrity_error','missing_receipt'))
        self.assertIsNone(state['sealed'])

    def test_operator_trial_requires_application_success(self):
        from . import scheduled
        self.units = dict.fromkeys(self.units,scheduled.LIMIT)
        from .test_runner import Cloud
        routes = runner.shortlist(companies=scheduled.SOURCES)
        def inventory(turn,url,**kwargs):
            if 'ashbyhq' in url:
                return dict(jobs=[Cloud.ashby(i) for i in range(4)])
            if 'smartrecruiters' in url:
                return dict(totalFound=4,content=[dict(id=str(i),name='Business Analyst',
                            location=dict(city='Milano')) for i in range(4)])
            if kwargs['params']['base_query']:
                return dict(jobs=[dict(normalized_location='Milan, IT')])
            return dict(hits=4,jobs=[dict(Cloud.amazon_row(),id_icims=str(i),
                        job_path=f'/en/jobs/{i}/business-analyst') for i in range(1,5)])
        self.http.side_effect = inventory
        def fetch(mapping):
            jobs = [collection.collector.compact_job(mapping['company'],i,title='Business Analyst',
                    location='Milano',canonical=f'https://example.invalid/{i}') for i in range(4)]
            return dict(jobs=jobs,coverage='VERIFIED',inventory_count=4),True
        def read(op,packet):
            self.assertEqual(op,'read')
            self.assertNotIn('document',b.encode(packet))
            return [[80 if i else 35,'fit',1,'cv','junior','unknown','career',
                     'challenge','possible','learning'] for i,_ in enumerate(packet['items'])]
        with patch.object(budget.Turn,'fetch',side_effect=fetch), \
                patch.object(scheduled,'exchange',return_value=[]):
            stopped = scheduled.acceptance(self.restart(),DAY,routes)
        self.assertEqual((stopped['state'],stopped['accepted']),('invalid_reply',False))
        with patch.object(scheduled,'exchange',side_effect=read):
            done = scheduled.acceptance(self.restart(),DAY,routes)
        self.assertTrue(done['accepted'],done)
        self.assertFalse(done['complete'])
        self.assertEqual((done['observed'],done['receipts'],done['removed']),(20,4,4))
        self.assertLess(done['consumed']['api'],490)

    def test_drift_in_large_inventory_is_partial_and_does_not_repeat(self):
        self.routes = {'Test':route('Test','Greenhouse')}
        jobs = [collection.collector.compact_job('Test',i,title='Intern',
                location='Milan',canonical=f'https://example.invalid/{i}') for i in range(25)]
        with patch.object(budget.Turn,'fetch',side_effect=[
                (dict(jobs=jobs,coverage='VERIFIED'),True),
                (dict(jobs=jobs[1:],coverage='VERIFIED'),True)]):
            result = self.cycle([])
        self.assertEqual(result['state'],'partial')
        self.assertEqual(result['observed'],20)
        self.assertEqual(result['sources'][0]['code'],'INVENTORY_DRIFT')

    def test_trial_wait_is_bounded_by_original_preflight(self):
        from . import scheduled
        config = dict(day=DAY,observed=1000)
        waiting = dict(state='backoff',next_attempt=1900,accepted=False)
        with patch.object(scheduled,'acceptance',side_effect=[
                waiting,dict(accepted=True),dict(waiting,next_attempt=3000)]), \
                patch.object(scheduled.time,'time',side_effect=[1000,1901,1000]), \
                patch.object(scheduled,'exchange',return_value=True) as wait:
            self.assertTrue(scheduled.timed_trial(None,config,{})['continued'])
            self.assertFalse(scheduled.timed_trial(None,config,{})['accepted'])
            wait.assert_called_once_with('wait',1900)

    def test_lost_document_in_active_batch_returns_to_recovery(self):
        self.cycle([posting()],read=lambda *_:'NEXT')
        self.store.data.clear()
        self.db.execute('UPDATE jw_document SET created=0')
        ready = self.cycle([])
        self.assertEqual((ready['state'],ready['evaluations'],ready['receipts']),('complete',1,1))
        self.assertEqual(self.http.call_count,1)
