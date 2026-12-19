"""Offline cross-component tests. No real credentials, sites, production data or clocks for quota."""
import json
import os
import socket
import sqlite3
import unittest
from unittest.mock import patch, Mock

from . import backend as b, budget, collection as c, pages, queries as q, runner, service, usage
from .test_archive import Memory, reply
from .test_budget import BASE, WORK, Local, setup
from .test_collection import DAY, posting, route, blocked
from .test_semantic import answer
from .test_postings import fixture, CASES


class Cloud(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(self.db.close)
        setup(self.db)
        self.store = Memory()
        self.routes = {'Test':route()}
        self.now = BASE.observed
        self.measure = Mock(side_effect=self.snapshot)
        self.restart()
        self.patcher = patch.object(budget,'sleep')
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def snapshot(self):
        from dataclasses import replace
        self.now += 2
        self.host.client.now = self.now
        return replace(BASE,observed=self.now)

    def restart(self):
        self.host = runner.Runner(Local(self.db),self.store,self.measure,
                                 dict.fromkeys(('tick','next','answer','preview','maintain'),WORK))

    def submit(self, raw, uid=None):
        left,right = socket.socketpair()
        with left,right:
            right.sendall(raw.encode()+b'\n')
            runner.serve_one(self.host,left,reader_uid=os.getuid() if uid is None else uid)
            return json.loads(right.recv(65536))

    def step(self, data, i=1):
        detail = reply(dict(jobPostingInfo=dict(jobReqId=str(i),jobDescription='private strategy '*12)))
        with patch.object(pages,'_request',side_effect=[data]) as send, \
                patch('requests.get',return_value=detail):
            result = self.host.tick(DAY,self.routes)
        return result,send

    def test_complete_recovery_private_channel_and_cleanup(self):
        first,_ = self.step(dict(total=2,jobPostings=[posting()]))
        self.assertEqual(first['sources'][0]['position'],1)
        self.assertEqual(first['health'][0]['blockers'],1)
        self.restart()
        last,send = self.step(dict(total=0,jobPostings=[posting(2)]),2)
        self.assertEqual(send.call_args.kwargs['json']['offset'],1)
        self.assertEqual(last['source']['observed'],2)
        self.assertEqual(last['health'][0]['work'],2)
        packet = self.submit('NEXT')
        self.assertEqual(len(packet['items']),2)
        self.restart()
        self.assertEqual(packet,self.submit('NEXT'))
        answers = answer(packet)
        answers['answers'][0]['score']=40
        raw = b.encode(answers)
        receipt = self.submit(raw)
        self.assertIn('confirmed',receipt,receipt)
        self.assertEqual(receipt['confirmed'],2)
        self.restart()
        self.assertEqual(self.submit(raw),receipt)
        self.assertIsNone(self.submit('NEXT'))
        self.assertEqual(self.host.tick(DAY,self.routes)['edition'][0]['selected'],1)
        self.assertEqual(self.host.tick(DAY,self.routes)['edition'][0]['delivery'],'ready')
        report = self.host.preview()
        self.assertEqual(len(report['new']),1)
        self.assertFalse(report['partial'])
        self.assertNotIn('private strategy',b.encode(report))
        self.assertEqual(self.host.maintain()['removed'],1)
        self.assertEqual(len(self.store.data),1)
        self.assertNotIn('private strategy',' '.join(self.db.iterdump()))
        self.assertFalse(self.db.execute('PRAGMA foreign_key_check').fetchall())

    def test_channel_denies_privileged_input_before_reservation(self):
        self.assertRaises(PermissionError,self.submit,'NEXT',os.getuid()+1)
        for msg in ('PREVIEW','TICK','SELECT 1','{"sql":"DELETE"}','{"batch":null}'):
            self.assertEqual(self.submit(msg),{'error':'INVALID_REPLY'})
        self.measure.assert_not_called()

    def test_429_cursor_and_resume(self):
        self.step(dict(total=2,jobPostings=[posting()]))
        second,_ = self.step(blocked())
        self.assertEqual(second['source']['code'],'HTTP_429')
        self.restart()
        self.assertIsNone(self.host.tick(DAY,self.routes)['source'])
        self.db.execute('UPDATE jw_fetch SET cooldown=0')
        self.db.execute('UPDATE jw_source SET retry_at=0')
        last,send = self.step(dict(total=2,jobPostings=[posting(2)]),2)
        self.assertEqual(send.call_args.kwargs['json']['offset'],1)
        self.assertEqual(last['source']['outcome'],'ok')

    def test_count_drift_and_duplicate_never_complete(self):
        self.step(dict(total=2,jobPostings=[posting()]))
        last,_ = self.step(dict(total=2,jobPostings=[posting()]))
        self.assertEqual(last['sources'][0]['status'],'partial')
        self.assertFalse(last['edition'][0]['sealed'])
        for total,rows in ((3,[dict(source_id='2')]),(2,[]),(5001,[])):
            self.assertRaises(ValueError,pages._next,dict(total=2,offset=1,seen=['a']),total,rows)

    def test_lost_after_ingest_replays_without_second_put(self):
        real = budget.Turn.__call__
        def interrupt(turn,req):
            if req['sql']==pages.ADVANCE:
                raise service.Unconfirmed
            return real(turn,req)
        data = dict(total=2,jobPostings=[posting()])
        with patch.object(budget.Turn,'__call__',interrupt):
            self.assertRaises(service.Unconfirmed,self.step,data)
        self.assertEqual(len(self.store.data),1)
        self.db.execute('UPDATE jw_fetch SET expires=0')
        self.restart()
        state,send = self.step(data)
        self.assertEqual(send.call_args.kwargs['json']['offset'],0)
        self.assertEqual(state['sources'][0]['position'],1)
        self.assertEqual(len(self.store.data),1)

    def test_stale_cursor_denied(self):
        run = self.host.client
        run(c.start(DAY,self.routes))
        lease = c.take(run,DAY)
        self.db.execute('UPDATE jw_fetch SET expires=0')
        c.take(run,DAY)
        self.assertRaises(sqlite3.IntegrityError,run,b.command(pages.ADVANCE,lease['token'],'{}',5))
        self.assertFalse(run(b.command(pages.READ,DAY,'Test')))

    def test_amazon_city_discovery_and_restart(self):
        self.routes = {'Amazon':fixture(*CASES[0])[0]}
        first,_ = self.step(dict(jobs=[dict(normalized_location='Milan, IT')]))
        self.assertEqual(first['source']['code'],'CONTINUE')
        self.restart()
        next_page,send = self.step(dict(hits=0,jobs=[]))
        self.assertEqual(send.call_args.kwargs['params']['normalized_location[]'],'Milan, IT')
        self.assertEqual(next_page['sources'][0]['pages'],2)
        _,send = self.step(dict(jobs=[dict(normalized_location='Rome, IT')]))
        self.assertEqual(send.call_args.kwargs['params']['base_query'],'Rome')

    def test_request_meter_before_failure(self):
        with patch.object(c.collector,'get_session') as session:
            turn = self.host.turn('tick')
            session.return_value.request.return_value.raise_for_status.side_effect = blocked()
            with self.assertRaises(c.collector.requests.HTTPError):
                pages._request(turn,'https://example.invalid')
            self.assertEqual(turn.used.inventory,3)
            self.assertFalse(session.return_value.request.call_args.kwargs['allow_redirects'])


    def test_isolated_sample_bound_and_partial_report(self):
        self.routes['Test'].mapping['jw_sample']=True
        data = dict(total=50,jobPostings=[posting(i,title='Software Engineer') for i in range(10)])
        last,_ = self.step(data)
        self.assertEqual(last['source']['code'],'SAMPLE')
        self.assertEqual(last['source']['observed'],4)
        self.assertEqual(self.db.execute('SELECT count(*) FROM jw_item').fetchone()[0],4)
        self.assertFalse(self.db.execute('SELECT * FROM jw_sample').fetchall())
        self.assertTrue(self.host.preview()['partial'])

    def test_prima_limits_location_probes(self):
        r = fixture(*CASES[1])[0]
        r.mapping['jw_sample']=True
        self.routes = {'Prima Assicurazioni':r}
        html = ''.join(f'<a href="/it/carriere/offerte-lavoro/job{i}">Intern</a>' for i in range(9))
        with patch.object(c.collector,'get_session') as session:
            fetch = session.return_value.get
            fetch.side_effect=[Mock(status_code=200,text=html)]+[Mock(status_code=200,text='Milano') for _ in range(4)]
            state = self.host.tick(DAY,self.routes)
        self.assertEqual(fetch.call_count,5)
        self.assertEqual(state['source']['observed'],4)
        self.assertTrue(self.host.preview()['partial'])

    def test_false_negative_and_unknown_are_distinct(self):
        data = dict(total=10,jobPostings=[posting(i,title='Intern') for i in range(10)])
        self.step(data)
        labels = {f'Test::{i}':i<2 for i in range(9)}
        labels['absent']=True
        self.assertEqual(runner.compare_sample(self.host.client,DAY,labels),
                         dict(tp=0,tn=7,fp=0,fn=2,unresolved=1))
        self.assertRaises(ValueError,runner.compare_sample,self.host.client,DAY,{})

    def test_manifest_cannot_expand_after_crash(self):
        self.step(dict(total=2,jobPostings=[posting()]))
        self.routes['Test'].mapping['jw_sample']=True
        self.assertRaises(service.Paused,self.host.tick,DAY,self.routes)

    def test_overdue_edition_resumed_and_preview_by_day(self):
        later='2025-01-16'
        self.step(dict(total=1,jobPostings=[posting()]))
        self.submit(b.encode(answer(self.submit('NEXT'))))
        state=self.host.advance(later,self.routes)
        self.assertEqual(state['status']['edition'][0]['day'],DAY)
        self.assertIsNone(self.host.preview(later))
        with patch.object(pages,'_request',return_value=dict(total=0,jobPostings=[])):
            self.assertEqual(self.host.advance(later,self.routes)['stop'],'sealed')
        self.assertEqual(self.host.preview(later)['new'],[])
        self.assertEqual(len(self.host.preview(DAY)['new']),1)
        self.assertEqual(self.host.preview()['day'],DAY)

    def test_operator_stops_for_reader_then_reaches_one_preview(self):
        data = [dict(total=2,jobPostings=[posting(1,location='Brussels')]),
                dict(total=2,jobPostings=[posting(2)])]
        detail = reply(dict(jobPostingInfo=dict(jobReqId='2',jobDescription='private strategy '*12)))
        with patch.object(pages,'_request',side_effect=data),patch('requests.get',return_value=detail):
            result = self.host.advance(DAY,self.routes)
        self.assertEqual(len(result['turns']),2)
        self.assertEqual(result['stop'],'evaluate')
        self.submit(b.encode(answer(self.submit('NEXT'))))
        self.assertEqual(self.host.advance(DAY,self.routes)['stop'],'sealed')
        self.assertEqual(len(self.host.preview()['new']),1)
        self.assertRaises(ValueError,self.host.advance,DAY,self.routes,turns=0)

    def test_sample_slots_survive_crash_and_changed_order(self):
        run = self.host.client
        run(c.start(DAY,self.routes))
        first = c.take(run,DAY)
        selected,n = pages._sample(run,first,{str(i):i for i in range(10)})
        self.assertEqual(n,4)
        self.db.execute('UPDATE jw_fetch SET expires=0')
        second = c.take(run,DAY)
        after,n = pages._sample(run,second,{str(i):i for i in reversed(range(10))})
        self.assertEqual(after,selected)
        self.assertEqual(n,4)

    def test_expired_reader_reissues_without_exposing_old_token(self):
        self.step(dict(total=1,jobPostings=[posting()]))
        old = self.submit('NEXT')
        self.db.execute('UPDATE jw_item SET expires=1')
        self.db.execute('UPDATE jw_packet SET expires=1')
        new = self.submit('NEXT')
        self.assertNotEqual(old['batch'],new['batch'])
        self.assertEqual(self.submit(b.encode(answer(old))),{'error':'INVALID_REPLY'})
        self.assertEqual(self.submit(b.encode(answer(new)))['confirmed'],1)

    def test_remote_composition_over_mock_https(self):
        # Exercise the actual REST serializers at the HTTP boundary and keep SQL in memory.
        import uuid
        from . import archive
        account,database,namespace = uuid.uuid4().hex,str(uuid.uuid4()),uuid.uuid4().hex
        d1,kv,analytics = [uuid.uuid4().hex for _ in range(3)]
        seen = set()
        provider = Usage()
        provider.setUp()
        provider.dbs['result'][0]['uuid']=database
        provider.ns['result'][0]['id']=namespace
        provider.group['kvStorageAdaptiveGroups'][0]['dimensions']['namespaceId']=namespace
        def connect(host,timeout):
            self.assertEqual(host,'api.cloudflare.com')
            conn = Mock()
            def handle(method,path,body,headers):
                response = conn.getresponse.return_value
                response.status = 200
                response.getheader.return_value = provider.rate
                if path.endswith('/query'):
                    seen.add('sql')
                    expected = d1
                    rows,meta = self.host.client.measured(json.loads(body))
                    data = dict(success=True,result=[dict(success=True,results=rows,meta=meta)])
                elif '/values/' in path:
                    expected = kv
                    seen.add(method)
                    key = path.rsplit('/',1)[1]
                    data = dict(success=True)
                    if method=='GET':
                        response.read.return_value = self.store.get(key)
                    elif method=='PUT':
                        self.store.put(key,body)
                    else:
                        self.assertEqual(method,'DELETE')
                        self.store.delete(key)
                else:
                    expected = analytics
                    seen.add('analytics')
                    data = provider.graph if method=='POST' else (
                        provider.dbs if path.endswith('/database') else provider.ns)
                self.assertEqual(headers['Authorization'],'Bearer '+expected)
                if method!='GET' or '/values/' not in path:
                    response.read.return_value = b.encode(data).encode()
            conn.request.side_effect=handle
            return conn
        host = runner.remote(account,database,namespace,d1_token=d1,kv_token=kv,
            analytics_token=analytics,plan='workers_free',margin=budget.Units(api=20),
            units=self.host.units)
        with patch.object(service,'HTTPSConnection',connect),patch.object(archive,'HTTPSConnection',connect), \
                patch.object(usage,'HTTPSConnection',connect),patch.object(usage.time,'time',side_effect=lambda:self.snapshot().observed), \
                patch.object(pages,'_request',return_value=dict(total=1,jobPostings=[posting()])), \
                patch('requests.get',return_value=reply(dict(jobPostingInfo=dict(jobReqId='1',
                    jobDescription='private strategy '*12)))):
            self.assertEqual(host.advance(DAY,self.routes)['stop'],'evaluate')
            packet=host.reader('NEXT')
            for secret in (d1,kv,analytics,database,namespace):
                self.assertNotIn(secret,b.encode(packet))
            host.reader(b.encode(answer(packet,score=30)))
            self.assertEqual(host.advance(DAY,self.routes)['stop'],'sealed')
            self.assertEqual(host.preview()['new'],[])
            self.assertEqual(host.maintain()['removed'],1)
        self.assertEqual(seen,{'analytics','sql','PUT','GET','DELETE'})

class Usage(unittest.TestCase):
    def setUp(self):
        self.dbs = dict(success=True,result_info=dict(total_count=1),result=[dict(uuid='db',file_size=10)])
        self.ns = dict(success=True,result_info=dict(total_count=1),result=[dict(id='kv')])
        self.group = dict(d1AnalyticsAdaptiveGroups=[dict(sum=dict(rowsRead=12,rowsWritten=23))],
            kvOperationsAdaptiveGroups=[dict(dimensions=dict(actionType='write'),sum=dict(requests=4))],
            kvStorageAdaptiveGroups=[dict(dimensions=dict(namespaceId='kv'),max=dict(byteCount=10))])
        self.graph = dict(data=dict(viewer=dict(accounts=[self.group])))
        self.rate = '"default";r=841;t=50'

    def measure(self):
        def read(path,body=None):
            data = self.graph if body else self.dbs if path.endswith('database') else self.ns
            return data,self.rate
        return usage.snapshot(read,'account','db','kv',plan='workers_free',
                              margin=budget.Units(api=50,puts=10),now=BASE.observed)

    def test_usage_and_margin(self):
        snapshot = self.measure()
        self.assertEqual(snapshot.outside.puts,14)
        self.assertEqual(snapshot.outside.reads,12)
        self.assertEqual(snapshot.caps()['api'],791)

    def test_no_invented_capacity(self):
        self.rate=None
        self.assertRaises(service.Paused,self.measure)
        self.rate='x;r=100;t=1'
        self.dbs['result_info']['total_count']=2
        self.assertRaises(service.Paused,self.measure)
        self.dbs['result_info']['total_count']=1
        self.group['kvStorageAdaptiveGroups']=[]
        self.assertRaises(service.Paused,self.measure)
