"""Offline decision aid for the pinned scale experiment. Run with --demo."""

import argparse
import json
from collections import deque
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Literal


LOCAL = timezone(timedelta(hours=1))  # scale.js applies a fixed +3600 offset.
DAILY_WINDOWS = 8
MIN_START_GAP = 1850
PYTHON_WORK_CALLS = 540
PYTHON_WORK_SECONDS = 1200
PYTHON_READER_CALLS = 12
JS_WINDOW_CALLS = 720
JS_WINDOW_SECONDS = 1500
JS_FIVE_MINUTE_CALLS = 500


def _timestamp(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=LOCAL).timestamp())


RUN_HOURS = tuple(
    (_timestamp(start), _timestamp(end)) for start, end in (
        ('2026-12-19T16:00', '2026-12-19T23:55'),
        ('2026-12-20T04:00', '2026-12-20T12:40'),
    )
)
CLOSE_FROM = _timestamp('2026-12-20T13:00')


@dataclass(frozen=True)
class Snapshot:
    """Evidence available before deciding on a new window, in Unix seconds."""

    work: Literal['ready', 'waiting', 'sealed', 'unknown']
    headroom: Literal['confirmed', 'insufficient', 'unknown'] = 'unknown'
    next_attempt: int | None = None  # earliest retry when all known work is waiting
    recent_start: int | None = None  # latest start across both days
    starts_today: int | None = None  # starts whose requested date is today's date
    lease_until: int | None = None  # active lease if evidenced
    integrity_stop: bool | None = None
    cleanup_pending: bool | None = None  # any non-live jw_document, not just this edition


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    earliest: int | None = None  # necessary time condition, never a scheduled wakeup


def decide(now, snapshot):
    """Recommend a new scale window only when confirmed work can advance."""
    interval = next(((start, end) for start, end in RUN_HOURS if start <= now < end), None)
    if interval is None:
        return Decision('skip', 'outside_window')
    if snapshot.integrity_stop:
        return Decision('stop', 'integrity_error_or_failed')
    if snapshot.integrity_stop is None:
        return Decision('hold', 'integrity_unknown')
    if snapshot.work == 'sealed' and snapshot.cleanup_pending is False:
        return Decision('skip', 'already_sealed_and_clean')
    if snapshot.headroom != 'confirmed':
        return Decision('hold', 'headroom_' + snapshot.headroom)
    if snapshot.starts_today is None or snapshot.starts_today < 0:
        return Decision('hold', 'window_history_unknown')
    if snapshot.starts_today >= DAILY_WINDOWS:
        return Decision('skip', 'daily_window_limit')
    if ((snapshot.starts_today and snapshot.recent_start is None)
            or (snapshot.recent_start is not None and snapshot.recent_start > now)):
        return Decision('hold', 'window_history_unknown')
    if snapshot.work not in ('ready', 'waiting', 'sealed') or (
            snapshot.work == 'sealed' and snapshot.cleanup_pending is None):
        return Decision('hold', 'work_unknown')
    if snapshot.work == 'waiting' and snapshot.next_attempt is None:
        return Decision('hold', 'retry_time_unknown')

    blockers = []
    if snapshot.recent_start is not None:
        blockers.append((snapshot.recent_start + MIN_START_GAP, 'overlap'))
    if snapshot.lease_until is not None:
        blockers.append((snapshot.lease_until, 'active_lease'))
    if snapshot.work == 'waiting':
        blockers.append((snapshot.next_attempt, 'retry_not_due'))
    due, reason = max(blockers, default=(now, ''))
    if due >= interval[1]:
        return Decision('skip', 'no_room_before_day_cutoff')
    if due > now:
        return Decision('hold', reason, due)
    if snapshot.work == 'sealed' and snapshot.cleanup_pending:
        return Decision('cleanup', 'sealed_with_nonlive_documents')
    return Decision('run', 'retry_due' if snapshot.work == 'waiting' else 'work_ready')


def closing_inspection(now, lease_until, *, lease_confirmed=False):
    """Report timing for the separate close mode without authorizing deletion."""
    if now < CLOSE_FROM:
        return Decision('hold', 'early_cleanup', CLOSE_FROM)
    if not lease_confirmed:
        return Decision('hold', 'cleanup_lock_unknown')
    if lease_until is not None and lease_until > now:
        return Decision('hold', 'active_lock', lease_until)
    return Decision('inspect', 'closing_window_and_lock_conditions_met')


def call_limits(python_calls, js_calls, observed_ms=None):
    """Assess local counters. Timestamps are all JS calls in one window, if supplied."""
    if any(type(n) is not int or n < 0 for n in (python_calls, js_calls)):
        raise ValueError('Call totals must be non-negative integers.')
    result = {
        'python_soft_stop_reached': python_calls >= PYTHON_WORK_CALLS,
        'js_window_cap_exceeded': js_calls > JS_WINDOW_CALLS,
        'js_peak_in_five_minutes': None,
        'js_five_minute_cap_exceeded': None,
    }
    if observed_ms is not None:
        events = tuple(observed_ms)
        if (len(events) != js_calls or any(type(t) is not int for t in events)
                or any(a > b for a, b in zip(events, events[1:]))):
            raise ValueError('Supply one ordered integer timestamp per JS call.')
        recent = deque()
        peak = 0
        for event in events:
            while recent and event - recent[0] >= 300_000:
                recent.popleft()
            recent.append(event)
            peak = max(peak, len(recent))
        result.update(js_peak_in_five_minutes=peak,
                      js_five_minute_cap_exceeded=peak > JS_FIVE_MINUTE_CALLS)
    return result


def comparison(slots):
    """Hold observations fixed to isolate slot-selection savings in the simulation."""
    rows = []
    for name, now, snapshot in slots:
        decision = decide(now, snapshot)
        useful = decision.action in ('run', 'cleanup')
        rows.append(dict(scenario=name, time=datetime.fromtimestamp(now, LOCAL).isoformat(),
                         **asdict(decision), useful_for_scale=useful))
    fixed = len(rows)
    adaptive = sum(row['useful_for_scale'] for row in rows)
    return dict(rows=rows, fixed_wakeups=fixed, adaptive_wakeups_if_supported=adaptive,
                potentially_avoidable_wakeups=fixed - adaptive,
                actual_wakeups_with_fixed_schedule=fixed,
                actual_wakeup_savings_with_fixed_schedule=0)


def demo():
    morning = RUN_HOURS[1][0]
    ready = Snapshot('ready', 'confirmed', starts_today=0, integrity_stop=False)
    waiting = replace(ready, work='waiting', next_attempt=morning + 3800,
                      starts_today=1, recent_start=morning)
    sealed = replace(ready, work='sealed', cleanup_pending=True,
                     starts_today=2, recent_start=morning + 5400)
    slots = (
        ('work_available', morning, ready),
        ('overlap', morning + 1800, replace(ready, starts_today=1, recent_start=morning)),
        ('429_retry_after', morning + 3600, waiting),
        ('429_retry_due', morning + 5400, waiting),
        ('quota_insufficient', morning + 7200, replace(ready, headroom='insufficient')),
        ('sealed_cleanup_pending', morning + 9000, sealed),
        ('sealed_clean', morning + 10800, replace(sealed, cleanup_pending=False)),
        ('integrity_stop', morning + 12600, replace(ready, integrity_stop=True)),
        ('daily_limit', morning + 14400, replace(ready, starts_today=8)),
        ('429_after_cutoff', morning + 16200, replace(waiting, next_attempt=RUN_HOURS[1][1])),
        ('unknown_measurement', morning + 18000, replace(ready, headroom='unknown')),
        ('outside_window', RUN_HOURS[1][1], ready),
    )
    report = comparison(slots)
    report['separate_closing'] = {
        'too_early': asdict(closing_inspection(CLOSE_FROM - 1, None)),
        'active_lock': asdict(closing_inspection(CLOSE_FROM, CLOSE_FROM + 300, lease_confirmed=True)),
        'inspection_eligible': asdict(closing_inspection(CLOSE_FROM, None, lease_confirmed=True)),
    }
    report['rate_examples_same_total'] = {
        'aggregate_only': call_limits(550, 550),
        'burst': call_limits(550, 550, range(550)),
        'spread': call_limits(550, 550, range(0, 550_000, 1000)),
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo', action='store_true', required=True, help='Run synthetic scenarios.')
    parser.parse_args()
    print(json.dumps(demo(), indent=2))


if __name__ == '__main__':
    main()
