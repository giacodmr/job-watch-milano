"""Offline regressions of collection, diagnostics, and the CI network tripwire."""
from concurrent.futures import as_completed
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import requests

import collector
import pipeline_state
from collection_freshness import worker_snapshot_ready
from test_pipeline_resilience import Fixture
from tools import ats_live_diagnostics as live
from tools import offline_unittest


def job(source_id):
    return {"source_id": source_id, "title": "Analyst", "location": "Milan",
            "canonical_url": f"https://official.example/{source_id}"}


def result(coverage, jobs):
    return {"coverage": coverage, "collector": "fixture",
            "inventory_count": len(jobs), "jobs": jobs}


class SourceIsolation(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fixture = Fixture(self.root)
        self.enterContext(self.fixture.modules())
        self.names = ["JW1", "Mastercard"]
        current = self.fixture.get("current_jobs_jw1.json")
        for row in current["companies"]:
            row["jobs"] = [{**job("previous"), "status": "STILL_OPEN"}]
        self.fixture.put("current_jobs_jw1.json", current)
        self.fixture.put_users({"records": {"Mastercard::previous": {"decision": "INTERESTED"}}})

    def test_malformed_source_does_not_abort_batch_or_close_other_records(self):
        for malformed, expected in (
            (None, "FAILED"),
            ((result("UNRECOGNIZED", [job("seen")]), True), "PARTIAL"),
            ((result("VERIFIED", [job("seen"), None]), True), "PARTIAL"),
            (RuntimeError("future failed"), "FAILED"),
        ):
            with self.subTest(expected=expected, malformed=malformed):
                def collect(company):
                    if company["company"] == "JW1":
                        return result("VERIFIED", [job("new")]), True
                    if isinstance(malformed, Exception):
                        raise malformed
                    return malformed

                # Process the completed futures in both orders, independent of timing.
                for reverse in (False, True):
                    def completions(futures):
                        completed = list(as_completed(futures))
                        return reversed(completed) if reverse else iter(completed)

                    with patch.object(collector, "collect_company", side_effect=collect), \
                         patch.object(collector, "as_completed", side_effect=completions):
                        snap = collector.build_batch_snapshot("jw1", workers=2)
                    self.assertEqual([row["company"] for row in snap["companies"]], self.names)
                    self.assertEqual(snap["summary"]["VERIFIED"], 1)
                    self.assertEqual(snap["summary"][expected], 1)
                    rows = {row["company"]: row for row in snap["companies"]}
                    self.assertEqual([j["status"] for j in rows["JW1"]["jobs"]], ["NEW", "CLOSED"])
                    self.assertIn(("previous", "UNKNOWN"), [
                        (j["source_id"], j["status"]) for j in rows["Mastercard"]["jobs"]
                    ])
                    if expected == "PARTIAL":
                        self.assertIn("seen", [j["source_id"] for j in rows["Mastercard"]["jobs"]])
                    self.assertEqual(self.fixture.users()["records"]["Mastercard::previous"]["decision"],
                                     "INTERESTED")

    def test_generalized_outage_preserves_state_and_snapshot_readiness(self):
        with patch.object(collector, "collect_company", side_effect=requests.Timeout):
            first = collector.collect_batch("jw1")
            self.assertEqual(first["summary"]["FAILED"], 2)
            # First batch failed at its sources. A later batch can still succeed.
            with patch.object(collector, "collect_company", return_value=(result("VERIFIED", []), True)):
                self.assertEqual(collector.collect_batch("jw2")["summary"]["VERIFIED"], 1)
            for batch in pipeline_state.BATCHES:
                snap = collector.collect_batch(batch)
                self.assertEqual(snap["summary"]["FAILED"], len(snap["companies"]))
                self.assertEqual(snap["summary"]["CLOSED"], 0)
        # Freeze the synthetic workday for the readiness check.
        for batch in pipeline_state.BATCHES:
            path = f"current_jobs_{batch}.json"
            snap = self.fixture.get(path)
            snap["generated_at"] = "2026-10-03T06:30:00Z"
            self.fixture.put(path, snap)
        self.fixture.put("job_watch_run_state.json", pipeline_state.snapshot(self.root))
        self.assertTrue(worker_snapshot_ready(self.root, "2026-10-03T06:30:00Z"))
        self.assertEqual(self.fixture.users()["records"]["Mastercard::previous"]["decision"], "INTERESTED")

    def test_http_deadline_retains_previously_observed_record(self):
        clock = [10.0]
        session = collector.SourceSession()

        def send(_self, _request, **kwargs):
            self.assertEqual(kwargs["timeout"].total, 1.0)
            clock[0] += 1.0
            return requests.Response()

        def adapter(company):
            observed = job("first")
            collector.compact_job(company["company"], observed["source_id"],
                                  title=observed["title"], location=observed["location"],
                                  canonical=observed["canonical_url"])
            clock[0] += collector.SOURCE_TIMEOUT - 1
            session.send(requests.Request("GET", "https://official.example").prepare())
            self.fail("collection continued after source budget was exhausted")

        with patch.object(collector.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(requests.Session, "send", autospec=True, side_effect=send), \
             patch.object(collector, "choose", return_value=adapter):
            collected, _ = collector.collect_company({"company": "JW1"})
        self.assertEqual(collected["coverage"], "PARTIAL")
        self.assertEqual(collected["failure_kind"], "TIMEOUT")
        self.assertEqual([row["source_id"] for row in collected["jobs"]], ["first"])

    def test_large_server_retry_after_does_not_sleep(self):
        retry = collector.SourceRetry(respect_retry_after_header=True)
        with patch.object(collector._thread_local, "source_deadline", 10, create=True), \
             patch.object(collector.time, "monotonic", return_value=0), \
             patch.object(retry, "get_retry_after", return_value=100):
            with self.assertRaises(requests.Timeout):
                retry.sleep(object())


class DiagnosticContracts(unittest.TestCase):
    def test_distinguishes_verified_zero_from_partial_or_unattempted(self):
        for response, expected in (
            ((result("VERIFIED", []), True), ("PASS", "ZERO_VERIFIED")),
            ((result("PARTIAL", []), True), ("FAIL", "INCOMPLETE")),
            ((result("PARTIAL", []), False), ("FAIL", "NOT_RUN")),
        ):
            with self.subTest(expected=expected), patch.object(collector, "collect_company", return_value=response):
                self.assertEqual(live.collect("Revolut")[:2], expected)

    def test_caught_http_errors_stay_visible_without_payload(self):
        response = requests.Response()
        response.status_code = 429

        def discovery(*args, **kwargs):
            with requests.Session() as session:
                session.send(object())
            print('TEST {"total":7,"title":"discard this payload"}')

        with patch.object(requests.Session, "send", return_value=response), \
             patch.object(live.runpy, "run_path", side_effect=discovery):
            status, kind, details = live.legacy("ats_probe.py", True)
        self.assertEqual((status, kind), ("FAIL", "HTTP_429"))
        self.assertEqual(details["observations"], [{"check": "TEST", "total": 7}])

    def test_caught_network_attempt_fails_offline_runner(self):
        def fake_suite(**kwargs):
            try:
                socket.getaddrinfo("never-resolved.example", 443)
            except OSError:
                pass
            class Result:
                def wasSuccessful(self):
                    return True
            return type("Run", (), {"result": Result()})()

        out = StringIO()
        # Test the nested tripwire in isolation so the outer CI runner only
        # sees actual network attempts from suites.
        with patch.object(offline_unittest.unittest, "main", side_effect=fake_suite), redirect_stderr(out):
            self.assertEqual(offline_unittest.run(["offline_unittest.py"]), 1)
        self.assertIn("attempted network", out.getvalue())
