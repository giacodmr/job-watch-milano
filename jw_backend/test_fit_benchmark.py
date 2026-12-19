"""Contract checks with scripted answers, never a model-quality estimate."""
from collections import Counter
import unittest

from . import fit_benchmark as fit
from .backend import encode


def reference():
    responses = []
    for packet, cases in fit.packets():
        rows = []
        for item, case in zip(packet['items'], cases, strict=True):
            flags = dict(ambiguous_pay=case.ambiguous_pay, excluded=case.excluded)
            for field, proof in [('years','years_quote'),('salary_ceiling','pay_quote')]:
                value = getattr(case,field)
                if value is not None:
                    flags[field] = value
                    flags[proof] = case.text.split('. ')[-1].rstrip('.')
            quote = next(k for k,v in item['quotes'].items() if case.text in v)
            score = {'keep':85,'drop':40,'review':66}[case.target]
            if case.company=='Amazon':
                score = 71
            if case.excluded or case.years and case.years>5 or case.salary_ceiling:
                score = 85
            rows.append([score,'analisi',quote,'cv','anni','ral','carriera',
                         'sfida','selezione','crescita',flags])
        responses.append(dict(batch=packet['batch'],rows=rows))
    return responses


class Grade(unittest.TestCase):
    def setUp(self):
        self.data = reference()

    def totals(self):
        return fit.grade(map(encode, self.data))['totals']

    def test_blind_packets_and_reference(self):
        self.assertEqual(len(fit.CASES),25)
        self.assertEqual(len(self.data),5)
        for packet, cases in fit.packets():
            self.assertEqual(set(packet),{'batch','items'})
            for item in packet['items']:
                self.assertEqual(set(item),{'ref','company','title','market','location','quotes'})
        self.assertEqual(self.totals()['all_checks'],25)
        self.assertEqual(Counter(c.target for c in fit.CASES),dict(keep=9,drop=11,review=5))

    def test_invalid_proof_rejects_batch(self):
        self.data[0]['rows'][0][-1]['years_quote'] = 'Required 2 years'
        self.assertEqual(self.totals()['valid'],20)

    def test_missing_duplicate_or_unknown_batch(self):
        with self.assertRaises(ValueError):
            fit.grade(map(encode,self.data[:-1]))
        with self.assertRaises(ValueError):
            fit.grade(map(encode,self.data+self.data[:1]))
        self.data[0]['batch'] = 'a'*32
        with self.assertRaises(ValueError):
            self.totals()

    def test_wrong_facts_and_distractor(self):
        row = self.data[0]['rows'][0]
        row[2] = 3-row[2]
        row[-1] = {}
        row[3] = row[4]
        report = self.totals()
        for key in ('correct_facts','relevant_quote','distinct_fields','all_checks'):
            self.assertEqual(report[key],24)
        self.assertEqual(report['matched'],25)

    def test_thresholds(self):
        self.data[0]['rows'][0][0] = 70
        self.data[1]['rows'][0][0] = 80
        self.assertEqual(self.totals()['matched'],25)
        self.data[0]['rows'][0][0] = 65
        self.data[1]['rows'][0][0] = 79
        self.assertEqual(self.totals()['extra_review'],2)
        self.data[0]['rows'][0][0] = 64
        self.data[1]['rows'][0][0] = 74
        self.data[0]['rows'][1][-1] = {}
        self.data[3]['rows'][0][0] = 69
        totals = self.totals()
        self.assertEqual((totals['false_drop'],totals['false_keep'],totals['missed_review']),(2,1,1))
