from datetime import datetime
from pathlib import Path
import subprocess
import tempfile
import unittest

import audit_job_watch
import job_watch_monitor as monitor
from test_pipeline_resilience import Fixture


class MonitorTests(unittest.TestCase):
    at = "2026-10-03T07:10:00Z"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.f = Fixture(self.root)
        self.enterContext(self.f.modules())

    @staticmethod
    def receipt(at, **fields):
        return {"at": at, "ref": "synthetic:receipt", **fields}

    def test_exact_cutoffs_duplicates_and_14_day_denominator(self):
        run = {"id": "same", "day": "2026-10-03",
               "published": self.receipt("2026-10-03T06:45:00Z"),
               "delivered": self.receipt("2026-10-03T07:00:00Z", mode="DEGRADED")}
        verify = lambda *_: "partial"
        report = monitor.build(self.root, self.at, [run, run], verify=verify)
        self.assertEqual(len(report["days"][-1]["runs"]), 1)
        for k, target in [("collection", 13), ("daily", 14)]:
            self.assertEqual(report["indicators"][k], {"on_time": 1, "late": 0, "unknown": 13,
                                                       "target": target, "days": 14})
        run["published"]["at"] = "2026-10-03T06:45:01Z"
        run["delivered"]["at"] = "2026-10-03T07:00:01Z"
        report = monitor.build(self.root, self.at, [run], verify=verify)
        self.assertEqual(report["days"][-1]["collection"], "late")
        self.assertEqual(report["days"][-1]["daily"], "late")

    def test_evening_publication_counts_for_next_rome_day(self):
        run = {"id": "night", "day": "2026-10-03",
               "published": self.receipt("2026-10-02T21:30:00Z"),
               "delivered": self.receipt("2026-10-03T07:11:00Z", mode="ORDINARY")}
        row = monitor.build(self.root, self.at, [run], verify=lambda *_: "verified")["days"][-1]
        self.assertEqual((row["collection"], row["daily"]), ("on_time", "unknown"))

    def test_report_available_without_delivery_or_publication(self):
        run = {"id": "run", "day": "2026-10-03", "run_created": self.receipt("2026-10-03T06:01:00Z"),
               "report_ready": self.receipt("2026-10-03T07:00:00Z"),
               "delivered": self.receipt("2026-10-03T07:00:01Z", mode="UNAVAILABLE"),
               "publication_failure": self.receipt("2026-10-03T06:47:00Z")}
        row = monitor.build(self.root, self.at, [run])["days"][-1]
        self.assertEqual((row["collection"], row["daily"]), ("unknown", "unknown"))
        self.assertEqual(len(row["technical_notices"]), 1)
        self.assertEqual(row["runs"][0]["events"]["runner_started"], "non osservabile")
        self.assertEqual(row["runs"][0]["interval_seconds"]["run_created_to_runner_started"], "non osservabile")

    def test_distinguishes_rome_offset_across_clock_change(self):
        run = {"id": "dst", "day": "2026-10-25",
               "published": self.receipt("2026-10-25T07:45:00Z"),
               "delivered": self.receipt("2026-10-25T08:00:00Z", mode="ORDINARY")}
        report = monitor.build(self.root, "2026-10-25T08:30:00Z", [run], verify=lambda *_: "verified")
        row = report["days"][-1]
        self.assertTrue(row["expected_slots_rome"][0].endswith("+02:00"))
        self.assertTrue(row["runs"][0]["events"]["published"]["rome"].endswith("+01:00"))
        self.assertEqual((row["collection"], row["daily"]), ("on_time", "on_time"))

    def test_legacy_audit_stamp_never_drives_collection_time(self):
        self.f.put("job_watch_audit.json", {"generated_at": "2026-10-03T00:00:00Z", "batches": {}})
        cur = self.f.get("current_jobs_jw1.json")
        cur["generated_at"] = "2026-12-12T07:00:00Z"
        self.f.put("current_jobs_jw1.json", cur)
        row = audit_job_watch.write_batch_metrics("jw1")
        self.assertEqual(row["source_generated_at"], cur["generated_at"])
        self.assertNotIn("generated_at", self.f.get("job_watch_audit.json"))

    def test_alarm_changes_reports_only_new_and_resolved_sources(self):
        self.assertEqual(monitor.alarm_changes({"429": {"jw1/X": "proof"}}, {"429": {"jw1/X": "old"}}), [])
        self.assertEqual(monitor.alarm_changes({}, {"429": {"jw1/X": "old"}})[0]["recovered"], ["jw1/X"])
        cur = self.f.get("current_jobs_jw1.json")
        cur["companies"].pop()
        self.f.put("current_jobs_jw1.json", cur)
        report = monitor.build(self.root, self.at)
        self.assertEqual(report["coverage"]["jw1"]["MISSING"], 1)
        self.assertIn("jw1/Mastercard", report["active_alarms"]["missing"])

    def test_publication_requires_matching_clean_checkout_and_fresh_sources(self):
        from pipeline_state import snapshot
        self.f.put("job_watch_run_state.json", snapshot(self.root))

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True, stderr=subprocess.DEVNULL).strip()

        git("init")
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "-qm", "Snapshot")
        proof = self.receipt("2026-10-03T06:44:00Z", commit=git("rev-parse", "HEAD"), checkout=".")
        self.assertEqual(monitor.publication_coverage(self.root, proof, datetime.fromisoformat(proof["at"])), "verified")
        self.assertIsNone(monitor.publication_coverage(self.root, proof, datetime.fromisoformat("2026-10-04T06:44:00Z")))
        self.f.put("current_jobs_jw1.json", {"changed": True})
        self.assertIsNone(monitor.publication_coverage(self.root, proof, datetime.fromisoformat(proof["at"])))
