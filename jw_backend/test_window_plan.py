import unittest
from dataclasses import replace

from jw_backend import window_plan as plan


class WindowPlanTests(unittest.TestCase):
    start, end = plan.RUN_HOURS[1]
    ready = plan.Snapshot('ready', 'confirmed', starts_today=0, integrity_stop=False)

    def test_calendar_boundaries(self):
        for start, end in plan.RUN_HOURS:
            with self.subTest(start=start):
                self.assertEqual(plan.decide(start - 1, self.ready).reason, 'outside_window')
                self.assertEqual(plan.decide(start, self.ready).action, 'run')
                self.assertEqual(plan.decide(end - 1, self.ready).action, 'run')
                self.assertEqual(plan.decide(end, self.ready).reason, 'outside_window')

    def test_latest_blocker_wins_and_exact_boundary_allows_start(self):
        waiting = replace(self.ready, work='waiting', starts_today=1, recent_start=self.start,
                          next_attempt=self.start + 1800, lease_until=self.start + 1820)
        self.assertEqual(plan.decide(self.start + 1849, waiting),
                         plan.Decision('hold', 'overlap', self.start + 1850))
        self.assertEqual(plan.decide(self.start + 1850, waiting).reason, 'retry_due')
        later = replace(waiting, lease_until=self.start + 2000)
        self.assertEqual(plan.decide(self.start + 1850, later).reason, 'active_lease')
        self.assertEqual(plan.decide(self.start + 2000, later).action, 'run')

    def test_waits_until_retry_due_and_respects_day_cutoff(self):
        waiting = replace(self.ready, work='waiting', next_attempt=self.start + 60)
        self.assertEqual(plan.decide(self.start + 59, waiting),
                         plan.Decision('hold', 'retry_not_due', self.start + 60))
        self.assertEqual(plan.decide(self.start + 60, waiting).action, 'run')
        expired = replace(waiting, next_attempt=self.end)
        self.assertEqual(plan.decide(self.start, expired).reason, 'no_room_before_day_cutoff')
        unknown = replace(waiting, next_attempt=None)
        self.assertEqual(plan.decide(self.start, unknown).reason, 'retry_time_unknown')
        other_work = replace(waiting, work='ready')
        self.assertEqual(plan.decide(self.start, other_work).reason, 'work_ready')

    def test_quota_and_integrity_fail_closed(self):
        for changes, reason in (
            ({'headroom': 'unknown'}, 'headroom_unknown'),
            ({'headroom': 'insufficient'}, 'headroom_insufficient'),
            ({'starts_today': None}, 'window_history_unknown'),
            ({'starts_today': 1}, 'window_history_unknown'),
            ({'starts_today': 8}, 'daily_window_limit'),
            ({'integrity_stop': None}, 'integrity_unknown'),
            ({'integrity_stop': True, 'headroom': 'unknown'}, 'integrity_error_or_failed'),
            ({'work': 'unknown'}, 'work_unknown'),
        ):
            with self.subTest(reason=reason):
                decision = plan.decide(self.start, replace(self.ready, **changes))
                self.assertEqual(decision.reason, reason)
                self.assertIsNone(decision.earliest)

    def test_only_sealed_and_clean_can_skip_by_seal(self):
        sealed = replace(self.ready, work='sealed')
        self.assertEqual(plan.decide(self.start, sealed).reason, 'work_unknown')
        dirty = replace(sealed, cleanup_pending=True)
        self.assertEqual(plan.decide(self.start, dirty).action, 'cleanup')
        self.assertEqual(plan.decide(self.start, replace(dirty, headroom='unknown')).action, 'hold')
        clean = replace(sealed, cleanup_pending=False)
        self.assertEqual(plan.decide(self.start, clean).reason, 'already_sealed_and_clean')

    def test_closing_requires_observed_lock_state(self):
        close = plan.CLOSE_FROM
        self.assertEqual(plan.closing_inspection(close - 1, None).reason, 'early_cleanup')
        self.assertEqual(plan.closing_inspection(close, None).reason, 'cleanup_lock_unknown')
        self.assertEqual(plan.closing_inspection(close, close + 1, lease_confirmed=True).reason,
                         'active_lock')
        self.assertEqual(plan.closing_inspection(close, close, lease_confirmed=True).action, 'inspect')

    def test_window_caps_and_rolling_five_minute_boundary(self):
        summed = plan.call_limits(539, 720)
        self.assertFalse(summed['python_soft_stop_reached'])
        self.assertFalse(summed['js_window_cap_exceeded'])
        self.assertIsNone(summed['js_five_minute_cap_exceeded'])
        over = plan.call_limits(540, 721)
        self.assertTrue(over['python_soft_stop_reached'])
        self.assertTrue(over['js_window_cap_exceeded'])
        for last, exceeded in ((299_999, True), (300_000, False)):
            result = plan.call_limits(500, 501, [0] * 500 + [last])
            self.assertEqual(result['js_five_minute_cap_exceeded'], exceeded)
        for events in ((0,), (1, 0), (0, 0.1)):
            with self.assertRaises(ValueError):
                plan.call_limits(2, 2, events)

    def test_demo_distinguishes_hypothetical_and_actual_wakeup_savings(self):
        report = plan.demo()
        self.assertEqual(report['fixed_wakeups'], 12)
        self.assertEqual(report['adaptive_wakeups_if_supported'], 3)
        self.assertEqual(report['potentially_avoidable_wakeups'], 9)
        self.assertEqual(report['actual_wakeups_with_fixed_schedule'], 12)
        self.assertEqual(report['actual_wakeup_savings_with_fixed_schedule'], 0)
        rates = report['rate_examples_same_total']
        self.assertIsNone(rates['aggregate_only']['js_peak_in_five_minutes'])
        self.assertEqual(rates['burst']['js_peak_in_five_minutes'], 550)
        self.assertEqual(rates['spread']['js_peak_in_five_minutes'], 300)
