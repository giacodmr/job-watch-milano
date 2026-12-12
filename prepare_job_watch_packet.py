"""Prepare one Bridge v2 packet under the Collector/Bridge's shared Actions writer."""
import argparse
from datetime import datetime, timedelta
import json
import os
import subprocess
import sys
from pathlib import Path

import job_watch_bridge as bridge
from collection_freshness import ROME, workday, worker_snapshot_ready
from pipeline_state import BATCHES, load, now, transaction
from semantic_worker import batch_snapshot
from sync_analysis_state import project_batch

COLLECTOR = '.github/workflows/collect_jobs.yml'
BRIDGE = '.github/workflows/chatgpt_job_watch_bridge.yml'
WORKFLOW_EVENTS = {COLLECTOR: {'schedule', 'push', 'workflow_dispatch'}, BRIDGE: {'push'}}
LIMIT = 10


def select_request(receipt):
    return dict(version=bridge.VERSION, action='select', request_id=receipt['request_id'],
                batch=receipt['batch'], limit=LIMIT, fetch=True)


def assert_current(receipt, at=None):
    """Use the one published packet, within its artifact lifetime and input snapshot."""
    at = at or now()
    ready = load(bridge.READY_PATH, {}, bridge.ROOT)
    if ready != receipt or not receipt.get('ready_count'):
        raise ValueError('automatic_packet_not_current')
    created = datetime.fromisoformat(receipt['created_at'])
    if not created <= datetime.fromisoformat(at) < created + timedelta(days=1):
        raise ValueError('automatic_packet_expired')
    if (workday(receipt['created_at']) != workday(at)
            or not worker_snapshot_ready(bridge.ROOT, at)
            or receipt['snapshot'] != batch_snapshot(receipt['batch'], bridge.ROOT)):
        raise ValueError('automatic_packet_stale')


def verified_artifact(receipt):
    """Verify the originating workflow attempt and its pinned artifact in this repository."""
    run_id, attempt = receipt['select_run_id'], receipt['select_run_attempt']
    origin = receipt['automatic']
    if (receipt['request_id'] != f'auto-{run_id}-{attempt}'
            or receipt['request_sha256'] != bridge.digest(select_request(receipt))
            or receipt['artifact_name'] != f'job-watch-packet-{run_id}-{attempt}'
            or type(receipt['artifact_id']) is not int or receipt['artifact_id'] <= 0):
        raise ValueError('automatic_select_binding_mismatch')
    response = bridge.actions_get(f'runs/{run_id}/attempts/{attempt}', missing_ok=True)
    if response is None:
        raise ValueError('select_run_not_verified')
    run = response.json()
    if (run.get('id') != run_id or run.get('run_attempt') != attempt
            or run.get('head_branch') != 'main' or run.get('conclusion') != 'success'
            or run.get('path') != origin['workflow'] or run.get('head_sha') != origin['head_sha']
            or run.get('event') not in WORKFLOW_EVENTS.get(origin['workflow'], ())
            or (run.get('head_repository') or {}).get('full_name') != os.environ['GITHUB_REPOSITORY']):
        raise ValueError('select_run_not_verified')
    response = bridge.actions_get(f'runs/{run_id}/artifacts', missing_ok=True)
    artifacts = response.json()['artifacts'] if response is not None else []
    matches = [artifact for artifact in artifacts if artifact.get('id') == receipt['artifact_id']
               and artifact.get('name') == receipt['artifact_name'] and artifact.get('expired') is False]
    if len(matches) != 1:
        raise ValueError('select_artifact_missing_or_expired')
    return matches[0]


def next_batch(at, after_batch=None):
    """Prefer processable Daily entries, then rotate the existing JW order."""
    from daily_worklist import action_reason

    root = bridge.ROOT
    rules = load('job_watch_rules.json', {}, root)
    assigned = {(r['batch'].lower(), r['job_key']) for r in load('daily_worklist.json', {}, root).get('records', [])
                if r.get('needs_semantic_review') and not r.get('review_deferred')}
    day = workday(at)
    local = datetime.fromisoformat(at).astimezone(ROME)
    second_slot = local.date() == day and (local.hour, local.minute) >= (6, 30)
    start = (0 if day.day % 2 else 2) + second_slot
    if after_batch:
        start = (BATCHES.index(after_batch) + 1) % len(BATCHES)
    available = []
    for batch in BATCHES[start:] + BATCHES[:start]:
        state = project_batch(batch, root, at=at)
        if not state['queue']:
            continue
        if any((batch, row['job_key']) in assigned
               or action_reason(state['records'][row['job_key']], at, rules) for row in state['queue']):
            return batch
        available.append(batch)
    return available[0] if available else None


def prepare(packet_path, at, request_id, after_batch=None):
    root = bridge.ROOT
    if not worker_snapshot_ready(root, at):
        return 'stale', None
    ready = load(bridge.READY_PATH, {}, root)
    if ready.get('ready_count'):
        try:
            assert_current(ready, at)
            if bridge.existing_receipt(select_request(ready)) != ready:
                raise ValueError('automatic_receipt_mismatch')
            verified_artifact(ready)
        except ValueError:
            pass
        else:
            return 'reused', None
    batch = next_batch(at, after_batch)
    if batch is not None:
        data = select_request({'request_id':request_id, 'batch':batch})
        result = bridge.select(data, packet_path, persist=False)
        if result['record_count']:
            return 'prepared', result
    if ready.get('ready_count'):
        transaction({bridge.READY_PATH:{'status':'EMPTY'}}, root=root)
        return 'cleared', None
    return 'empty', None


def origin_from_environment():
    repo = os.environ['GITHUB_REPOSITORY']
    prefix = repo + '/'
    ref = os.environ['GITHUB_WORKFLOW_REF']
    suffix = '@refs/heads/main'
    if (os.environ.get('GITHUB_REF') != 'refs/heads/main'
            or not ref.startswith(prefix) or not ref.endswith(suffix)):
        raise ValueError('automatic_select_requires_main')
    workflow = ref[len(prefix):-len(suffix)]
    if os.environ.get('GITHUB_EVENT_NAME') not in WORKFLOW_EVENTS.get(workflow, ()):
        raise ValueError('automatic_select_workflow_invalid')
    return {'workflow':workflow, 'head_sha':os.environ['GITHUB_SHA']}


def publish(result=None):
    from job_watch_bridge_runner import git, publish as publish_checkpoint
    paths = [bridge.READY_PATH]
    if result:
        from job_watch import WORKER_DERIVED
        paths += [bridge.receipt_name(result), f"job_memory_{result['batch']}.json", *WORKER_DERIVED]
    git('add', '--', *paths)
    git('config', 'user.name', 'github-actions[bot]')
    git('config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    git('diff', '--cached', '--check')
    git('commit', '-m', 'Prepare Job Watch semantic packet')
    publish_checkpoint('main', bridge.receipt_name(result) if result else bridge.READY_PATH)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('--after-apply', action='store_true')
    parser.add_argument('--finalize', type=int)
    args = parser.parse_args()
    origin = origin_from_environment()
    args.directory.mkdir(parents=True, exist_ok=True)
    packet = args.directory/'job-watch-packet.json'
    receipt = args.directory/'job-watch-bridge-select-receipt.json'
    if args.finalize is not None:
        result = json.loads(receipt.read_text())
        result = bridge.finalize_select(select_request(result), result, packet, args.finalize, automatic=origin)
        for command in (('validate_job_watch_inputs.py',), ('job_watch.py', 'project'),
                        ('validate_job_watch_state.py', '--strict')):
            subprocess.run([sys.executable, *command], cwd=bridge.ROOT, check=True)
        publish(result)
        return

    previous_batch = None
    if args.after_apply:
        applied = json.loads(Path('/tmp/job-watch-bridge-apply-receipt.json').read_text())
        if not applied['applied_keys']:
            return
        previous_batch = applied['batch']
    request_id = 'auto-' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    status, result = prepare(packet, now(), request_id, previous_batch)
    if status == 'cleared':
        publish()
    if result and not result.get('replayed'):
        receipt.write_text(json.dumps(result))
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('upload=true', file=out)
    print('Automatic packet: ' + status)


if __name__ == '__main__':
    main()
