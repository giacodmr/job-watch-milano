"""Exercise automatic SELECT, artifact provenance and APPLY with synthetic vacancies."""
import io
import os
from pathlib import Path
import tempfile
from threading import Barrier, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from requests import Response

import enrich_semantic_jds as enrich
import job_watch_bridge as bridge
import pipeline_state
import prepare_job_watch_packet as automatic
from semantic_worker import batch_snapshot
from test_daily_pipeline import full_decision
from test_pipeline_resilience import Fixture

STAMP = '2026-10-03T06:30:00Z'
ORIGIN = {'workflow':automatic.COLLECTOR, 'head_sha':'a'*40}
RUN_ENV = {'GITHUB_RUN_ID':'123', 'GITHUB_RUN_ATTEMPT':'2', 'GITHUB_REPOSITORY':'owner/repo'}


class AutomaticPacket(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fixture = Fixture(self.root)
        self.enterContext(self.fixture.modules())
        self.enterContext(patch.object(bridge, 'ROOT', self.root))
        self.enterContext(patch.dict(os.environ, RUN_ENV))
        self.enterContext(patch.object(pipeline_state, 'now', return_value=STAMP))
        self.enterContext(patch.object(automatic, 'now', return_value=STAMP))
        self.fixture.put('job_watch_run_state.json', pipeline_state.snapshot(self.root))
        self.packet = self.root/'packet.json'

    def jobs(self, count, batch='jw3'):
        current = self.fixture.get(f'current_jobs_{batch}.json')
        current['companies'][0]['jobs'] = [
            dict(source_id=str(i), title='Business Analyst', location='Milan', fingerprint=f'fp{i}', status='STILL_OPEN',
                 canonical_url=f'https://{("a","a","b","c")[i%4]}.example/{i}', first_seen_at=STAMP)
            for i in range(count)
        ]
        current['summary']['target_jobs_open'] = count
        self.fixture.put(f'current_jobs_{batch}.json', current)
        self.fixture.put('job_watch_run_state.json', pipeline_state.snapshot(self.root))

    def build(self, failed=False, request_id="auto-123-2", after_batch=None):
        def fetch(args):
            records = enrich.fetch_candidates(args[3], int(args[5]), self.root)
            for row in records:
                row['jd'] = {'text':'Synthetic complete description', 'source_url':row['canonical_url']}
            if failed:
                records[0].pop('jd')
                records[0]['jd_error'] = 'HTTP 503'
            return {'batch':args[3], 'records':records, 'snapshot':batch_snapshot(args[3], self.root)}
        with patch.object(bridge, '_run_json_command', side_effect=fetch) as fetch_command:
            status, receipt = automatic.prepare(self.packet, STAMP, request_id, after_batch)
        self.assertEqual(status, 'prepared')
        fetch_command.assert_called_once()
        self.assertNotEqual(receipt, self.fixture.get(bridge.READY_PATH))
        return bridge.finalize_select(automatic.select_request(receipt), receipt, self.packet, 999, automatic=ORIGIN)

    def responses(self, **run_overrides):
        run = dict(id=123, run_attempt=2, head_branch='main', conclusion='success', path=ORIGIN['workflow'],
                   head_sha=ORIGIN['head_sha'], event='schedule', head_repository={'full_name':'owner/repo'})
        artifact = dict(id=999, name='job-watch-packet-123-2', expired=False)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,'w') as file:
            file.writestr('job-watch-packet.json', self.packet.read_bytes())
        return [SimpleNamespace(json=lambda: {**run, **run_overrides}),
                SimpleNamespace(json=lambda: {'artifacts':[artifact]}),
                SimpleNamespace(content=archive.getvalue())]

    def test_prepare_reuse_download_and_apply_keeps_other_reviews_when_one_jd_fails(self):
        self.jobs(11)
        receipt = self.build(failed=True)
        self.assertEqual(receipt['batch'], 'jw3')
        self.assertEqual(receipt['record_count'], 10)
        self.assertEqual(receipt['ready_count'], 9)
        self.assertEqual(receipt, self.fixture.get(bridge.READY_PATH))
        with patch.object(bridge,'actions_get',side_effect=self.responses()), patch.object(bridge,'select') as select:
            self.assertEqual(automatic.prepare(self.packet, STAMP, 'auto-124-1'), ('reused', None))
            select.assert_not_called()
        failed = next(iter(receipt['fetch_errors']))
        req = dict(version=bridge.VERSION, action='apply', request_id='review', batch='jw3',
                   parent_request_id=receipt['request_id'], select_run_id=123, packet_sha256=receipt['packet_sha256'],
                   patch=dict(batch='jw3',snapshot=receipt['snapshot'],
                              semantic_decisions={key:full_decision(fp) for key,fp in receipt['fingerprints'].items()
                                                  if key != failed}))
        self.assertNotIn('Synthetic complete description', (self.root/bridge.READY_PATH).read_text())
        downloaded = self.root/'downloaded.json'
        with patch.object(bridge,'actions_get',side_effect=self.responses()) as api:
            bridge.download_packet(req, downloaded)
            self.assertEqual([call.args[0] for call in api.call_args_list],
                             ['runs/123/attempts/2','runs/123/artifacts','artifacts/999/zip'])
        result = bridge.apply(req, self.root/'patch.json', self.root/'receipt.json', downloaded)
        self.assertEqual(result['applied_count'], 9)
        self.assertEqual(result['retry'], {failed:'jd_fetch_failed'})
        self.assertEqual(self.fixture.get('job_memory_jw3.json')['records'][failed]['jd_fetch']['status'], 'RETRY_PENDING')
        with self.assertRaisesRegex(ValueError,'automatic_packet_stale'):
            automatic.assert_current(receipt, STAMP)
        with patch.object(bridge,'actions_get') as api:
            self.assertEqual(bridge.download_packet(req, downloaded)['status'], 'REPLAY')
            api.assert_not_called()
        with patch.dict(os.environ, {'GITHUB_RUN_ID':'124', 'GITHUB_RUN_ATTEMPT':'1'}):
            next_receipt = self.build(request_id='auto-124-1', after_batch='jw3')
        self.assertEqual(next_receipt['record_count'], 1)
        self.assertEqual(next_receipt, self.fixture.get(bridge.READY_PATH))
        self.assertTrue(set(next_receipt['job_keys']).isdisjoint(receipt['job_keys']))

    def test_expiry_wrong_run_or_artifact_and_stale_snapshot(self):
        self.jobs(2)
        receipt = self.build()
        with self.assertRaisesRegex(ValueError,'automatic_packet_expired'):
            automatic.assert_current(receipt, '2026-10-04T06:30:00Z')
        with patch.object(bridge,'actions_get',side_effect=self.responses(run_attempt=3)):
            with self.assertRaisesRegex(ValueError,'select_run_not_verified'):
                automatic.verified_artifact(receipt)
        with patch.object(bridge,'actions_get',side_effect=[self.responses()[0], None]):
            with self.assertRaisesRegex(ValueError,'select_artifact_missing_or_expired'):
                automatic.verified_artifact(receipt)
        self.jobs(1)
        with self.assertRaisesRegex(ValueError,'automatic_packet_stale'):
            automatic.assert_current(receipt, STAMP)

    def test_empty_and_priority_selection(self):
        with patch.object(bridge, 'select') as select:
            self.assertEqual(automatic.prepare(self.packet, STAMP, 'auto-123-2'), ('empty', None))
            self.assertFalse(self.packet.exists())
            select.assert_not_called()
        self.jobs(1, 'jw3')
        self.jobs(1, 'jw4')
        self.fixture.put('daily_worklist.json',{'records':[{'batch':'JW4','job_key':'JW4::0','needs_semantic_review':True}]})
        self.assertEqual(automatic.next_batch(STAMP), 'jw4')
        self.fixture.put('daily_worklist.json',{'records':[]})
        self.assertEqual(automatic.next_batch(STAMP, after_batch='jw3'), 'jw4')

    def test_parallel_fetch_preserves_order_and_serializes_each_http_host(self):
        self.jobs(8)
        expected = [r['job_key'] for r in enrich.fetch_candidates('jw3', 8, self.root)]
        activity = Lock()
        first_two_hosts = Barrier(2)
        active = set()
        peak = []
        seen = set()

        def send(adapter, request, **kwargs):
            host = enrich.urlparse(request.url).hostname
            with activity:
                self.assertNotIn(host, active)
                active.add(host)
                peak.append(len(active))
                wait = host in {'a.example','b.example'} and host not in seen
                seen.add(host)
            if wait:
                first_two_hosts.wait(timeout=5)
            with activity:
                active.remove(host)
            response = Response()
            response.status_code = 200
            response._content = b'Synthetic complete description'
            response.url = request.url
            response.request = request
            return response

        def fetch(row, mapping):
            url = row['canonical_url']
            return enrich.get_text(url), url, 'fixture'

        with patch('requests.adapters.HTTPAdapter.send', autospec=True, side_effect=send), patch.object(enrich,'fetch_jd',side_effect=fetch):
            rows = enrich.fetch_candidates('jw3', 8, self.root, fetch=True)
        self.assertEqual([row['job_key'] for row in rows], expected)
        self.assertTrue(all('jd' in row for row in rows))
        self.assertGreaterEqual(max(peak), 2)
        self.assertLessEqual(max(peak), 3)


if __name__ == '__main__':
    unittest.main()
