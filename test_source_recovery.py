"""Offline source recovery and publication tests, with isolated Git remotes."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import requests
import amazon_target_check as amazon
import collector
from collection_freshness import collection_plan, recovery_needed, throttle_deadline
import job_watch
import pipeline_state as ps
from test_pipeline_resilience import Fixture


def throttled(header='600'):
    response = requests.Response()
    response.status_code = 429
    response.headers['Retry-After'] = header
    return requests.HTTPError('HTTP 429', response=response)


class SourceRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.f = Fixture(self.root)
        self.enterContext(self.f.modules())
        self.enterContext(redirect_stdout(StringIO()))
        self.start = '2026-10-03T06:20:00Z'
        self.due = '2026-10-03T06:30:00Z'
        mapping = self.f.get('ats_mapping_jw1.json')
        mapping['companies'][-1]['ats'] = {
            'family': 'Workday', 'inventory_url': 'https://test.wd3.myworkdayjobs.com/Careers',
        }
        self.f.put('ats_mapping_jw1.json', mapping)
        self.f.put('job_watch_run_state.json', ps.snapshot(self.root))

    def run_stage(self, at, stage='collect'):
        with patch.object(ps, 'now', return_value=at), patch.object(collector, 'utc_now', return_value=at):
            with ps.writer_lock(self.root):
                self.assertTrue(job_watch.stage(stage))

    def test_persistent_429_only_retries_mastercard_once_even_across_sync(self):
        old = self.f.get('current_jobs_jw1.json')
        old['generated_at'] = '2026-10-02T12:00:00Z'
        old['companies'][-1]['jobs'] = [
            {'source_id':'R12345', 'title':'Analyst', 'location':'Milan', 'status':'NEW',
             'fingerprint':'prior', 'canonical_url':'https://example.org/job/R12345'},
        ]
        self.f.put('current_jobs_jw1.json', old)
        calls = Counter()

        def adapter(company):
            calls[company['company']] += 1
            if company['company'] == 'Mastercard':
                raise throttled()
            return {'coverage':'VERIFIED', 'collector':'mock', 'inventory_count':0, 'jobs':[]}

        with patch.object(collector, 'choose', return_value=adapter), \
             patch('reconcile_workday_target_paths.targeted_workday_search') as targeted, \
             patch.object(amazon, 'main') as amazon_check:
            self.run_stage(self.start)
            baseline = self.f.get('current_jobs_jw1.json')
            self.assertFalse(recovery_needed(self.root, '2026-10-03T06:29:59Z'))
            self.assertEqual(collection_plan(self.root, self.due), {'jw1': {'Mastercard'}})
            self.run_stage(self.due)
            self.run_stage(self.due, 'sync')
            self.run_stage('2026-10-03T06:44:00Z')
            self.assertFalse(recovery_needed(self.root, '2026-10-03T06:44:00Z'))
            self.assertEqual(calls, {'JW1': 1, 'Mastercard': 2})
            targeted.assert_not_called()
            amazon_check.assert_not_called()
        current = self.f.get('current_jobs_jw1.json')
        self.assertEqual(current['companies'][0], baseline['companies'][0])
        self.assertEqual(current['generated_at'], baseline['generated_at'])
        failed = current['companies'][-1]
        self.assertEqual(failed['jobs'][0]['status'], 'UNKNOWN')
        self.assertEqual(failed['last_verified_at'], old['generated_at'])
        self.assertEqual(failed['last_attempt_at'], self.due)
        self.assertEqual(current['summary']['FAILED'], 1)
        self.assertEqual(self.f.get('job_watch_healthcheck.json')['priority_checks']['Mastercard'], 'FAILED')

    def test_recovered_company_clears_only_its_error_and_duplicates_no_rows(self):
        current = self.f.get('current_jobs_jw1.json')
        current['companies'][-1]['coverage'] = 'FAILED'
        current['summary'].update(FAILED=1, VERIFIED=1)
        self.f.put('current_jobs_jw1.json', current)
        self.f.put('job_watch_run_state.json', ps.snapshot(self.root))
        for company in ['Mastercard', 'JW2']:
            ps.record_error('SOURCE_ERROR','collection','SOURCE_FAILED','offline',company=company,
                            batch='JW1' if company=='Mastercard' else 'JW2',root=self.root)
        success = {'coverage':'VERIFIED','collector':'mock','inventory_count':1,
                   'jobs':[{'source_id':'1','title':'Business Analyst','location':'Milan',
                            'canonical_url':'https://example.org/1'}]}
        success['jobs'].append(dict(success['jobs'][0]))
        with patch.object(collector,'collect_company',return_value=(success, True)) as collect:
            self.run_stage(self.start)
            self.run_stage(self.due)
            collect.assert_called_once()
        saved = self.f.get('current_jobs_jw1.json')
        self.assertEqual(saved['summary']['VERIFIED'], 2)
        self.assertEqual(len(saved['companies'][-1]['jobs']), 1)
        errors = self.f.get('pipeline_execution.json')['errors']
        self.assertEqual([e['company'] for e in errors if e['stage']=='collection'], ['JW2'])

    def test_retry_after_and_daily_cutoff(self):
        self.assertFalse(collector.get_session().get_adapter('https://example.org').max_retries.is_retry('POST',429,True))
        self.assertEqual(throttle_deadline(throttled('Sat, 03 Oct 2026 06:42:00 GMT'),self.start),
                         '2026-10-03T06:42:00+00:00')
        self.assertEqual(throttle_deadline(throttled('bad'),self.start),'2026-10-03T06:35:00+00:00')
        current = self.f.get('current_jobs_jw1.json')
        current['companies'][-1].update(coverage='FAILED', retry_after_at='2026-10-03T06:45:00Z')
        self.f.put('current_jobs_jw1.json', current)
        self.assertEqual(collection_plan(self.root,'2026-10-03T06:45:00Z'), {})
        self.assertEqual(set(collection_plan(self.root,'2026-10-03T21:07:00Z')), {*ps.BATCHES,'amazon'})

    def test_stale_failed_batch_only_has_one_recovery(self):
        old = self.f.get('current_jobs_jw2.json')
        old['generated_at'] = '2026-10-02T12:00:00Z'
        self.f.put('current_jobs_jw2.json', old)
        with patch.object(collector, 'collect_batch', side_effect=ValueError('bad mapping')) as collect, \
             patch('reconcile_workday_target_paths.reconcile_batch') as reconcile:
            self.run_stage(self.start)
            self.assertEqual(collection_plan(self.root, self.due), {'jw2': None})
            self.run_stage(self.due)
            self.assertFalse(recovery_needed(self.root, self.due))
            self.run_stage(self.due)
            self.assertEqual([c.args for c in collect.call_args_list], [('jw2',), ('jw2',)])
            reconcile.assert_not_called()

    def test_uncheckpointed_edit_blocks_targeted_recollection(self):
        current = self.f.get('current_jobs_jw1.json')
        current['companies'][-1]['coverage'] = 'FAILED'
        self.f.put('current_jobs_jw1.json', current)
        with patch.object(collector, 'collect_batch') as collect:
            with self.assertRaisesRegex(RuntimeError, 'identity changed'):
                self.run_stage(self.start)
            collect.assert_not_called()

    def test_amazon_recovery_queries_only_failed_city(self):
        prior = self.f.get('amazon_target_check.json')
        prior['locations']['Rome']['coverage'] = 'FAILED'
        prior['target_jobs'] = [{'job_id':'A','target_city':'London','status':'NEW','title':'Analyst',
                                 'fingerprint':'unchanged'}]
        self.f.put('amazon_target_check.json', prior)
        self.f.put('job_watch_run_state.json', ps.snapshot(self.root))
        with patch.object(amazon,'discover_norms',return_value=([], 'https://example.org', 0)) as discover, \
             patch.object(collector,'collect_batch') as collect:
            self.run_stage(self.start)
            self.run_stage(self.due)
            discover.assert_called_once_with('Rome', amazon.TARGETS['Rome'])
            collect.assert_not_called()
        after = self.f.get('amazon_target_check.json')
        self.assertEqual(after['target_jobs'], prior['target_jobs'])
        self.assertEqual(after['locations']['London'], prior['locations']['London'])
        self.assertEqual(after['locations']['Rome']['coverage'], 'VERIFIED')


class Publication(unittest.TestCase):
    def test_concurrent_trigger_preserves_both_commits_without_refetch(self):
        self.concurrent_edit('.job_watch_run', True)

    def test_input_change_stops_without_overwriting_or_refetching(self):
        self.concurrent_edit('job_watch_rules.json', False)

    def concurrent_edit(self, path, allowed):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, worker, trigger = root/'remote', root/'worker', root/'trigger'

            def git(repo, *args):
                return subprocess.check_output(['git', *args], cwd=repo, text=True,
                                               stderr=subprocess.DEVNULL).strip()

            git(root, 'init', '--bare', '-b', 'main', str(remote))
            for repo in (worker, trigger):
                git(root, 'clone', str(remote), str(repo))
                git(repo, 'config', 'user.name', 'Test')
                git(repo, 'config', 'user.email', 'test@example.invalid')
                if repo == worker:
                    (repo/'current.json').write_text('before')
                    git(repo,'add','.')
                    git(repo,'commit','-m','initial')
                    git(repo,'push','origin','main')
            (trigger/path).write_text('scheduled')
            git(trigger,'add','.')
            git(trigger,'commit','-m','trigger')
            git(trigger,'push','origin','main')
            (worker/'current.json').write_text('after')
            with patch.object(job_watch, 'ROOT', worker), patch.object(job_watch,'regenerate') as regenerate:
                if allowed:
                    job_watch.publish_collection('collect',['current.json'])
                else:
                    with self.assertRaisesRegex(SystemExit, 'inputs changed'):
                        job_watch.publish_collection('collect',['current.json'])
                regenerate.assert_not_called()
            self.assertEqual(git(remote,'show','main:current.json'), 'after' if allowed else 'before')
            self.assertEqual(git(remote,'show','main:'+path), 'scheduled')
            self.assertEqual((worker/'current.json').read_text(), 'after')
