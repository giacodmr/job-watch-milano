"""Freshness and recovery guards for the Rome Job Watch workday.

The Collector and Worker deliberately answer different questions:
- ``worker_snapshot_ready`` checks whether persisted snapshots are fresh and
  internally coherent enough to analyse jobs that were actually collected.
- ``recovery_needed`` additionally asks whether the Collector should retry
  recoverable coverage gaps.

Coverage warnings must never become a global Worker deadlock.
"""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

ROME = ZoneInfo('Europe/Rome')
BATCHES = ('jw1', 'jw2', 'jw3', 'jw4')
AMAZON_CITIES = ('Milan', 'Rome', 'London', 'Luxembourg')
SNAPSHOT_KEYS = ('run_id', 'source_generated_at', 'priority_snapshot_at', 'rules_sha256', 'source_sha256')


def workday(stamp):
    value = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('Collection timestamp requires timezone')
    local = value.astimezone(ROME)
    return local.date() + timedelta(days=local.hour >= 23)


def _load(root, name):
    import json
    try:
        return json.loads((root / name).read_text())
    except (ValueError, OSError):
        return {}


def _same_workday(stamp, expected):
    try:
        return workday(stamp) == expected
    except (AttributeError, TypeError, ValueError):
        return False


def worker_snapshot_ready(root, at):
    """Return True when the Worker may safely analyse available inventory.

    Readiness requires both the correct Rome workday and exact persisted snapshot
    identity. Coverage quality is deliberately not part of this gate: PARTIAL,
    FAILED or NOT_CHECKED sources remain visible in health and may cause Collector
    recovery, but do not invalidate jobs successfully collected from other sources.
    """
    expected = workday(at)
    for batch in BATCHES:
        stamp = _load(root, f'current_jobs_{batch}.json').get('generated_at')
        if not _same_workday(stamp, expected):
            return False

    amazon_stamp = _load(root, 'amazon_target_check.json').get('checked_at')
    if not _same_workday(amazon_stamp, expected):
        return False

    return snapshot_matches(root)


def snapshot_matches(root):
    state = _load(root, 'job_watch_run_state.json')
    try:
        from pipeline_state import snapshot
        current = snapshot(root)
    except (ValueError, OSError, TypeError):
        return False
    return all(state.get(key) == current.get(key) for key in SNAPSHOT_KEYS)



def manual_collection_requested(event_name, event, changed_paths=()):
    """Recognize explicit workflow dispatch or a changed manual-run sentinel.

    A routine .job_watch_run push remains subject to the Rome workday
    freshness guard. Only the dedicated .job_watch_manual_run push should
    demand a same-day recovery re-collection.
    """
    if event_name == 'workflow_dispatch':
        inputs = event.get('inputs', {})
        mode = inputs.get('mode', 'manual')
        if mode == 'manual' and not inputs.get('recovery_day'):
            return True
        if mode == 'recovery' and inputs.get('recovery_day'):
            return False
        raise ValueError('Invalid collector dispatch mode or day')
    if event_name != 'push':
        return False
    if '.job_watch_manual_run' in set(changed_paths or ()):
        return True
    if not isinstance(event, dict):
        return False
    commits = event.get('commits') or []
    if not isinstance(commits,list):
        commits=[]
    head = event.get('head_commit')
    if isinstance(head,dict):
        commits = [*commits, head]
    for commit in commits:
        if not isinstance(commit,dict):
            continue
        for kind in ('modified','added'):
            changed=commit.get(kind) or []
            if isinstance(changed,list) and '.job_watch_manual_run' in changed:
                return True
    return False

def throttle_deadline(exc, at):
    """Keep delays out of the runner. Retry-After accepts seconds or an HTTP date."""
    response = getattr(exc, 'response', None)
    if getattr(response, 'status_code', None) != 429:
        return None
    stamp = datetime.fromisoformat(at.replace('Z', '+00:00'))
    header = (getattr(response, 'headers', {}) or {}).get('Retry-After', '').strip()
    try:
        if header.isdigit():
            deadline = stamp + timedelta(seconds=int(header))
        else:
            deadline = parsedate_to_datetime(header)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError, OverflowError):
        deadline = stamp + timedelta(minutes=15)
    return max(stamp, deadline).astimezone(timezone.utc).isoformat()


def cooling_down(source, at):
    deadline = source.get('retry_after_at')
    if not deadline:
        return False
    return datetime.fromisoformat(at.replace('Z', '+00:00')) < datetime.fromisoformat(deadline.replace('Z', '+00:00'))


def collection_plan(root, at):
    """Map each due batch to its failed sources. None denotes a first pass."""
    expected = workday(at)
    instant = datetime.fromisoformat(at.replace('Z', '+00:00'))
    local = instant.astimezone(ROME)
    allow_retry = local.hour == 23 or (local.hour, local.minute) < (8, 45)
    history = _load(root, 'pipeline_execution.json').get('collection_attempts', {})
    if history.get('workday') != str(expected):
        history = {}
    plan = {}
    for batch in (*BATCHES, 'amazon'):
        priority = batch == 'amazon'
        name = 'amazon_target_check.json' if priority else f'current_jobs_{batch}.json'
        data = _load(root, name)
        stamp = data.get('checked_at' if priority else 'generated_at')
        if not _same_workday(stamp, expected):
            # A failed batch has no new snapshot. Only that batch may run again.
            attempts = history.get(batch, {}).get('full', 0)
            if attempts == 0 or (attempts == 1 and allow_retry):
                plan[batch] = None
            continue
        if not allow_retry or history.get(batch, {}).get('full', 0) >= 2:
            continue
        if priority:
            rows = {city: data.get('locations', {}).get(city, {}) for city in AMAZON_CITIES}
        else:
            rows = {row['company']: row for row in data.get('companies', [])}
        retried = history.get(batch, {}).get('retried', [])
        due = set()
        for source, row in rows.items():
            coverage = row.get('coverage', 'NOT_CHECKED')
            if source in retried or coverage == 'VERIFIED':
                continue
            deadline = row.get('retry_after_at')
            if coverage == 'PARTIAL' and not priority and not deadline:
                continue
            if cooling_down(row, at):
                continue
            due.add(source)
        if due:
            plan[batch] = due
    return plan


def recovery_needed(root, at):
    if collection_plan(root, at):
        return True
    # A stale batch with an exhausted budget cannot be repaired by another
    # scheduled run. Worker readiness still rejects that stale snapshot.
    expected = workday(at)
    if not _same_workday(_load(root, 'amazon_target_check.json').get('checked_at'), expected):
        return False
    # Surface inconsistent checkpoints to the publisher without guessing which
    # company failed from a summary count alone.
    for batch in BATCHES:
        data = _load(root, f'current_jobs_{batch}.json')
        if not _same_workday(data.get('generated_at'), expected):
            return False
        for status in ('FAILED', 'NOT_CHECKED'):
            count = sum(c.get('coverage') == status for c in data.get('companies', []))
            if count != data.get('summary', {}).get(status, 0):
                return True
    return not worker_snapshot_ready(root, at)


def collection_request(event_name, event, changed_paths, root, at, enabled=False):
    """Return force, planned or skip at both checkout boundaries."""
    if manual_collection_requested(event_name, event, changed_paths):
        return 'force'
    if event_name == 'workflow_dispatch':
        local = datetime.fromisoformat(at.replace('Z', '+00:00')).astimezone(ROME)
        if (not enabled or event['inputs']['recovery_day'] != str(workday(at))
                or local.hour != 8 or local.minute >= 25):
            return 'skip'
        return 'planned' if collection_plan(root, at) else 'skip'
    return 'planned' if recovery_needed(root, at) else 'skip'
