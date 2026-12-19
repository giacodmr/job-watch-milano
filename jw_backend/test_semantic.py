"""Private packet, delayed replies, evidence and recovery, all synthetic and offline."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from . import backend as b, challenge, pilot, queries as q, semantic as s, service
from .test_archive import Memory, reply
from .test_budget import BASE, WORK, Local, setup
from .test_collection import route, posting, DAY


def answer(packet,score=85):
    answers = [dict(ref=item['ref'],score=score,reason='test',cv='fit',seniority='unknown',
                    evidence=item['text'].split()[0],salary='unknown',career='business',
                    ambition='high',screening='unknown',growth='business',
                    years=None,years_quote=None,salary_ceiling=None,pay_quote=None,
                    excluded=False,ambiguous_pay=False) for item in packet['items']]
    return dict(schema=packet['schema'],batch=packet['batch'],answers=answers)


class Semantic(unittest.TestCase):
    def setUp(self):
        lab = self.lab = challenge.Exercise()
        self.addCleanup(lab.db.close)
        self.runq,self.reader=lab.run,lab.documents.get
        for sql in b.migrations():
            self.runq(b.command(sql))
        self.packet = lab.packet()
        self.payload = answer(self.packet)
        self.items = self.payload['answers']

    def submit(self):
        return s.accept(self.runq,self.reader,b.encode(self.payload))

    def test_blind_second_pass(self):
        self.items[0]['score']=68
        self.assertEqual(self.submit()['confirmed'],8)
        second=self.lab.packet()
        self.assertNotEqual(second['batch'],self.packet['batch'])
        self.assertEqual(second['items'],self.packet['items'][:1])
        self.assertEqual(set(second['items'][0]),{'ref','company','title','market','location','text'})
        self.assertNotIn('example.invalid',b.encode(second))
        self.assertNotIn('synthetic-',b.encode(second))
        s.accept(self.runq,self.reader,b.encode(answer(second,68)))
        self.assertIsNone(self.lab.packet())
        self.assertEqual(self.runq(b.command(q.SEAL,DAY))[0]['selected'],7)

    def test_replay_survives_drop_and_gc(self):
        for item in self.items:
            item['score']=10
        receipt=self.submit()
        self.lab.documents.clear()
        self.items.reverse()
        self.assertEqual(self.submit(),receipt)
        self.items[0]['score']=11
        self.assertRaises(ValueError,self.submit)
        self.assertFalse(self.runq(b.command('SELECT id FROM jw_item WHERE info IS NOT NULL')))
        dump=' '.join(self.lab.db.iterdump())
        self.assertNotIn('Model pricing scenarios',dump)
        self.assertNotIn('Cold call',dump)

    def test_bad_shape_and_evidence_atomic(self):
        for bad in [dict(ref=2),dict(ref=True),dict(evidence='not in source'),dict(score=101),
                    dict(score=False),dict(decision='keep'),dict(excluded='no'),
                    dict(reason=self.packet['items'][-1]['text']),dict(cv=''),dict(ref=0)]:
            old=self.items[-1]
            self.items[-1]=dict(old,**bad)
            self.assertRaises(ValueError,self.submit)
            self.items[-1]=old
        self.items.pop()
        self.assertRaises(ValueError,self.submit)
        self.assertEqual(self.runq(b.command(q.HEALTH))[0]['work'],8)
        self.assertFalse(self.runq(b.command('SELECT * FROM jw_receipt')))

    def test_no_arbitrary_instructions_or_ids(self):
        raw=b.encode(self.payload)
        for bad in (raw+' trailing', raw.replace('"ref":1','"ref":1,"ref":1'),
                    raw.replace('"score":85','"score":NaN'), '[]', 'x'*(s.MAX_REPLY+1)):
            self.assertRaises(ValueError,s.accept,self.runq,self.reader,bad)
        self.payload['batch']='a'*32
        self.assertRaises(ValueError,self.submit)

    def test_numeric_evidence_and_seniority(self):
        self.items[0].update(years=2,years_quote='Minimum 2 years required')
        self.items[1].update(years=7,years_quote='7 years of consulting experience preferred')
        self.assertRaises(ValueError,self.submit)
        self.items[1].update(years=None,years_quote=None)
        self.items[2].update(salary_ceiling=32000,pay_quote='Annual fixed base capped at EUR 32,000')
        self.items[4].update(years=8,years_quote='At least 8 years required')
        self.items[6]['ambiguous_pay']=True
        self.assertEqual(self.submit()['confirmed'],8)
        rows=self.runq(b.command('SELECT state FROM jw_item ORDER BY id'))
        self.assertEqual([x['state'] for x in rows],['keep','keep',None,'keep',None,'keep','review','keep'])

    def test_unsupported_numeric_claims(self):
        for phrase in ('Minimum fixed salary EUR 32000','Maximum fixed salary USD 32000',
                       'Maximum bonus EUR 32000','Maximum fixed salary EUR 41000'):
            self.assertRaises(ValueError,s._proof,32000,phrase,phrase,'pay')
        self.assertRaises(ValueError,s._proof,8,'8 years required','18 years preferred','years')
        self.assertRaises(ValueError,s._proof,None,'2 years','2 years','years')

        for phrase,context in [('8 years required','18 years required'),
                               ('Minimum 8 years','Minimum 8 years preferred'),
                               ('8 years not required','8 years not required')]:
            self.assertRaises(ValueError,s._proof,8,phrase,context,'years')

    def test_expiry_and_stale_packet(self):
        self.assertEqual(s.resume(self.runq,self.reader,self.packet['batch']),self.packet)
        self.runq(b.command('UPDATE jw_item SET expires=0'))
        self.assertRaises(ValueError,self.submit)
        second=self.lab.packet()
        self.assertNotEqual(self.packet['batch'],second['batch'])
        self.assertRaises(ValueError,s.resume,self.runq,self.reader,self.packet['batch'])
        self.assertEqual(s.accept(self.runq,self.reader,b.encode(answer(second)))['confirmed'],8)

    def test_document_disappears_or_changes(self):
        del self.lab.documents['test_2']
        self.assertRaises(ValueError,self.submit)
        self.assertEqual(self.runq(b.command(q.HEALTH))[0]['missing'],1)
        new=self.lab.packet()
        self.assertEqual(len(new['items']),7)
        self.lab.documents['test_1']['text']+=' replaced text'
        self.assertRaises(ValueError,s.resume,self.runq,self.reader,new['batch'])
        self.assertFalse(self.runq(b.command('SELECT * FROM jw_receipt')))

    def test_stale_during_commit(self):
        def race(request):
            if request['sql']==s.ACCEPT:
                self.runq(b.command(q.CLOSE,'job1','synthetic-1','confirmed_closed'))
            return self.runq(request)
        self.assertRaises(sqlite3.IntegrityError,s.accept,race,self.reader,b.encode(self.payload))
        self.assertEqual(self.runq(b.command(q.HEALTH))[0]['work'],7)
        self.assertFalse(self.runq(b.command('SELECT * FROM jw_receipt')))

    def test_lost_ack_and_receipt_verification(self):
        def lose(request):
            rows=self.runq(request)
            if request['sql'] in (s.ACCEPT,s.REGISTER,q.CLAIM):
                raise service.Unconfirmed
            return rows
        self.runq(b.command('UPDATE jw_item SET expires=0'))
        pkt=s.issue(lose,self.reader)
        self.assertEqual(len(pkt['items']),5)
        raw=b.encode(answer(pkt))
        r=s.accept(lose,self.reader,raw)
        self.assertEqual(r,s.accept(self.runq,self.reader,raw))
        self.runq(b.command('DELETE FROM jw_receipt'))
        self.assertRaises(service.Unconfirmed,s.accept,self.runq,self.reader,raw)

    def test_packet_size_does_not_truncate(self):
        self.runq(b.command('UPDATE jw_item SET expires=0'))
        self.assertRaises(service.Paused,s.issue,self.runq,self.reader,limit=20)
        one=s.issue(self.runq,self.reader,limit=360)
        self.assertEqual(one['items'],self.packet['items'][:1])
        rest=s.issue(self.runq,self.reader,size=20)
        self.assertEqual(len(rest['items']),7)
        self.assertIsNone(s.issue(self.runq,self.reader))

    def test_minimal_retention(self):
        self.submit()
        self.runq(b.command('UPDATE jw_packet SET expires=0'))
        self.runq(b.command(s.PURGE))
        self.assertFalse(self.runq(b.command('SELECT * FROM jw_packet')))
        self.assertEqual(len(self.runq(b.command('SELECT * FROM jw_item'))),8)


class DelayedPilot(unittest.TestCase):
    def test_distinct_reservations_for_collection_reader_and_submit(self):
        db=sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(db.close)
        setup(db)
        client,store=Local(db),Memory()
        routes={'Test':route()}
        client(pilot.budget.collection.start(DAY,routes))
        args=client,store,BASE,WORK
        synthetic=reply(dict(jobPostingInfo=dict(jobReqId='1',jobDescription='strategy '*22)))
        with (patch.object(pilot.budget,'sleep'),
              patch.object(pilot.budget.collector,'post_json',return_value=dict(total=1,jobPostings=[posting()])),
              patch.object(pilot.details.requests,'get',return_value=synthetic)):
            self.assertFalse(pilot.step(*args,DAY,routes,None)['sealed'])
            packet,_=pilot.present(*args)
            self.assertEqual(pilot.present(*args,batch=packet['batch'])[0],packet)
            payload=answer(packet)
            client.now+=2
            result=pilot.receive(*args,b.encode(payload))
            self.assertEqual(result['confirmed'],1)
            self.assertEqual(pilot.receive(*args,b.encode(payload))['used']['gets'],0)
            self.assertTrue(pilot.step(*args,DAY,routes,None)['sealed'])
        self.assertEqual(client(b.command(q.NEXT))[0]['selected'],1)
        self.assertIsNone(client(b.command('SELECT delivery_token FROM jw_day'))[0]['delivery_token'])


class Preview(unittest.TestCase):
    def setUp(self):
        from . import daily
        self.lab = challenge.Exercise()
        self.addCleanup(self.lab.db.close)
        self.preview = lambda:daily.preview(self.lab.run)
        self.runq = self.lab.run
        self.packet = self.lab.packet()

    def seal(self,score):
        self.lab.submit(b.encode(answer(self.packet,score)))
        self.runq(b.command(q.SEAL,DAY))

    def test_preview_keeps_handled_out_and_never_sends(self):
        self.assertIsNone(self.preview())
        self.seal(90)
        self.runq(b.command(q.SAVE,'s','job1','synthetic-1','saved'))
        self.runq(b.command(q.SAVE,'a','job2','synthetic-2','applied'))
        report = self.preview()
        self.assertEqual((len(report['new']),len(report['saved']),report['handled']),(6,1,1))
        self.assertNotIn('document',b.encode(report))
        self.assertNotIn('synthetic-',b.encode(report))
        self.assertEqual(report,self.preview())
        self.assertEqual(self.runq(b.command('SELECT delivery FROM jw_day')),[dict(delivery='ready')])

    def test_closed_selection_remains_visible(self):
        self.seal(90)
        self.runq(b.command(q.CLOSE,'job1','synthetic-1','confirmed_closed'))
        report = self.preview()
        self.assertEqual(len(report['new']),8)
        self.assertEqual(sum(r['current_state']=='closed' for r in report['new']),1)

    def test_zero_is_an_edition(self):
        self.seal(20)
        self.assertEqual(self.preview()['new'],[])
