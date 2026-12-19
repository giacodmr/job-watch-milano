"""Offline-only checks for the two-day load lab."""
import socket
import unittest

from . import load_lab as lab, scheduled


class LoadLab(unittest.TestCase):
    def test_scope_and_routing(self):
        small, full = lab.cohort(30), lab.cohort(89)
        self.assertEqual(len(lab.ADDITIONS), 20)
        self.assertTrue(set(scheduled.SCALE) < small.keys() < full.keys())
        self.assertEqual(small['Qonto'].adapter, 'collect_ashby')
        self.assertEqual({r.adapter for r in small.values()}, {r.adapter for r in full.values()})
        self.assertRaises(ValueError, lab.cohort, 31)

    def test_swallowed_network_attempt_still_fails(self):
        with self.assertRaisesRegex(AssertionError, 'network attempt'):
            with lab.disconnected():
                with self.assertRaisesRegex(AssertionError, 'forbidden'):
                    socket.getaddrinfo('example.invalid', 443)

    def test_no_changes(self):
        original = scheduled.SCALE
        first, second = lab.scenario(30, False)['days']
        self.assertIs(scheduled.SCALE, original)
        self.assertEqual((first['sources_ok'], first['fresh'], first['put']), (30, 90, 90))
        self.assertEqual((second['unchanged'], second['evaluations'], second['put']), (90, 0, 0))
        self.assertEqual(second['calls'], second['query'])
        self.assertGreater(second['calls'], 0)

    def test_larger_inventories_with_text_only_changes(self):
        first, second = lab.scenario(89, True, 500)['days']
        self.assertEqual((first['fresh'], first['evaluations']), (267, 267))
        self.assertEqual((second['fresh'], second['modified'], second['unchanged']), (9, 9, 258))
        self.assertEqual((second['evaluations'], second['put'], second['delete']), (18, 18, 9))
        for d in (first, second):
            self.assertEqual(d['sources_ok'], 89)
            self.assertEqual(d['receipts'], d['batches'])
            self.assertEqual(d['calls'], sum(d['windows']))
            self.assertLessEqual(max(d['windows']), 720)
            self.assertLessEqual(d['min_windows'], len(d['windows']))
