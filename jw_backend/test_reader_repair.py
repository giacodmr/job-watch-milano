"""Synthetic, offline checks of compact decoding and atomic scale repair."""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from . import backend as b, challenge, operations, scheduled, semantic, service


def row(evidence=1, score=85):
    return [score,'why',evidence,'cv','seniority','salary','career','scope','screening','growth']


class ReaderRepair(unittest.TestCase):
    def setUp(self):
        self.lab = challenge.Exercise()
        self.addCleanup(self.lab.db.close)
        self.packet = semantic.issue(self.lab.run,self.lab.documents.get,size=5)
        self.reader = scheduled.CompactReader()
        self.requests = []
        self.submissions = []

    def records(self):
        return self.lab.run(b.command('SELECT n FROM jw_receipt'))

    def host(self, raw, *, day):
        self.assertEqual(day,challenge.DAY)
        if raw=='NEXT':
            self.assertFalse(self.submissions)
            return self.packet
        self.submissions.append(raw)
        return semantic.accept(self.lab.run,self.lab.documents.get,raw)

    def evaluate(self, replies, host=None):
        def present(payload):
            self.assertFalse(self.records())
            self.requests.append(payload)
            result = next(replies)
            if isinstance(result,Exception):
                raise result
            return result
        return operations._evaluate(SimpleNamespace(reader=host or self.host),challenge.DAY,
                                    lambda packet,attempt:self.reader.read(packet,attempt,present))

    def test_only_canonical_existing_ascii_quote_indices(self):
        items = [dict(ref=1,quotes={1:'first',12:'twelfth'})]
        for number,quote in ((1,'first'),('1','first'),('12','twelfth')):
            with self.subTest(number=number):
                _,answers,_ = semantic._parse(scheduled.envelope(self.packet['batch'],[row(number)],items))
                self.assertEqual(answers[0]['evidence'],quote)
        for bad in (True,False,0,-1,1.0,'0','01','+1','-1','1.0','1e0','1\n',' 1',
                    '１','١','²','1\u200b','2','9'*10000,None,[],{},'first'):
            with self.subTest(number=repr(bad)[:40]), self.assertRaises(ValueError):
                scheduled.envelope(self.packet['batch'],[row(bad)],items)

    def test_repair_keeps_original_refs_and_one_atomic_submission(self):
        outcome = self.evaluate(iter((
            [row('1',82),[],row(1,84),row('01'),row(1,92)],
            [row('1',87),[1]],
            [row(1,94)],
        )))
        self.assertEqual(outcome,'confirmed')
        self.assertEqual([[p['ref'] for p in r['items']] for r in self.requests],
                         [[1,2,3,4,5],[2,4],[4]])
        self.assertEqual({r['batch'] for r in self.requests},{self.packet['batch']})
        self.assertEqual([r['error'] for r in self.requests],[None,'INVALID_REPLY','INVALID_REPLY'])
        self.assertEqual(len(self.submissions),1)
        batch,answers,_ = semantic._parse(self.submissions[0])
        self.assertEqual(batch,self.packet['batch'])
        self.assertEqual([answer['score'] for answer in answers],[82,87,84,94,92])
        self.assertEqual(self.records(),[dict(n=5)])

    def test_wrong_count_or_non_array_does_not_salvage_unmapped_rows(self):
        outcome = self.evaluate(iter((
            [row(),[],row(),row(),row()],
            [row(),row()],
            dict(rows=[row()]),
        )))
        self.assertEqual(outcome,'invalid_reply')
        self.assertEqual([[p['ref'] for p in r['items']] for r in self.requests],
                         [[1,2,3,4,5],[2],[2]])
        self.assertFalse(self.submissions)
        self.assertFalse(self.records())

    def test_unparseable_initial_reply_and_duplicate_keys(self):
        with patch.object(scheduled.sys,'stdout',io.StringIO()), \
                patch.object(scheduled.sys,'stdin',io.StringIO('[[{"years":1,"years":2}]]\n')):
            with self.assertRaises(ValueError):
                scheduled.exchange('read',{})
        outcome = self.evaluate(iter((
            ValueError('invalid frame'),
            [row(),row(),row(),row(),row()],
        )))
        self.assertEqual(outcome,'confirmed')
        self.assertEqual(len(self.requests[0]['items']),len(self.requests[1]['items']))

    def test_existing_server_proof_rejection_does_not_confirm_or_resend(self):
        invalid = row()+[dict(years=7,years_quote='7 years of consulting experience preferred')]
        outcome = self.evaluate(iter(([row(),invalid,row(),row(),row()],)))
        self.assertEqual(outcome,'invalid_reply')
        self.assertEqual(len(self.requests),1)
        self.assertEqual(len(self.submissions),1)
        self.assertFalse(self.records())

    def test_uncertain_ack_replays_identical_complete_envelope(self):
        def lost_ack(raw, *, day):
            receipt = self.host(raw,day=day)
            if raw!='NEXT' and len(self.submissions)==1:
                raise service.Unconfirmed('lost ack')
            return receipt
        outcome = self.evaluate(iter((
            [row(),[],row(),row(),row()],
            [row()],
        )),host=lost_ack)
        self.assertEqual(outcome,'confirmed')
        self.assertEqual(len(self.requests),2)
        self.assertEqual(len(self.submissions),2)
        self.assertEqual(self.submissions[0],self.submissions[1])
        self.assertEqual(self.records(),[dict(n=5)])

    def test_window_limit_applies_before_transport_including_retry(self):
        packet = self.packet
        host = SimpleNamespace(reader=lambda raw,**_:packet if raw=='NEXT' else None)
        calls = []
        def present(op,payload):
            calls.append([item['ref'] for item in payload['items']])
            return [row()]*len(payload['items']) if len(calls)<12 else [row(),[],row(),row(),row()]

        def supervise(host,routes,*,day,read,steps,window):
            for _ in range(11):
                self.assertTrue(window())
                self.assertEqual(operations._evaluate(host,day,read),'confirmed')
            self.assertTrue(window())
            state = operations._evaluate(host,day,read)
            self.assertFalse(window())
            self.assertEqual(state,'invalid_reply')
            return dict(state=state)

        with patch.object(operations,'routes_for',return_value={}), \
                patch.object(operations,'supervise',side_effect=supervise), \
                patch.object(scheduled,'exchange',side_effect=present), \
                patch.object(scheduled.time,'time',return_value=1):
            result = scheduled.scale(host,challenge.DAY,SimpleNamespace(calls=0),1)
        self.assertEqual(len(calls),12)
        self.assertEqual(result,dict(state='processing',reason='window_limit',reader_calls=12))

    def test_next_crossing_soft_limit_allows_first_presentation_but_no_retry(self):
        client = SimpleNamespace(calls=539)
        def acquire(raw, **kwargs):
            self.assertEqual(raw,'NEXT')
            client.calls = 550
            return self.packet
        host = SimpleNamespace(reader=acquire)
        def supervise(host,routes,*,day,read,steps,window):
            self.assertTrue(window())
            state = operations._evaluate(host,day,read)
            self.assertFalse(window())
            return dict(state=state)
        with patch.object(operations,'routes_for',return_value={}), \
                patch.object(operations,'supervise',side_effect=supervise), \
                patch.object(scheduled,'exchange',return_value=[row(),[],row(),row(),row()]) as exchange, \
                patch.object(scheduled.time,'time',return_value=1):
            result = scheduled.scale(host,challenge.DAY,client,1)
        self.assertEqual(exchange.call_count,1)
        self.assertEqual(result,dict(state='processing',reason='window_limit',reader_calls=1))
