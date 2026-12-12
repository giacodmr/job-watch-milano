"""Exercise the same read-only projection used by the morning task."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import certify_job_watch
import daily_report
import daily_worklist
import job_watch
from test_pipeline_resilience import Fixture


class MorningReport(unittest.TestCase):
    at = "2026-10-03T07:00:00Z"

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.f = Fixture(self.root)
        self.enterContext(self.f.modules())
        self.work = daily_worklist.build_worklist(at=self.at)
        self.health = self.publish(self.work)

    def publish(self, work):
        self.f.put("daily_worklist.json", work)
        health = certify_job_watch.certify(self.root)
        health.update(status="COMPLETE", DAILY_COMPLETE=True, FULL_SEMANTIC_COMPLETE=True)
        health["coverage"] = {
            b.upper(): {"VERIFIED": 1, "FAILED": 0, "PARTIAL": 0, "NOT_CHECKED": 0}
            for b in daily_worklist.BATCHES
        }
        return health

    def read(self, at=None):
        self.f.put("job_watch_healthcheck.json", self.health)
        return daily_report.read_report(self.root, at or self.at)

    def test_verified_empty_vs_all_failed(self):
        self.assertEqual(self.read()["mode"], "ORDINARY")
        for cov in self.health["coverage"].values():
            cov.update(VERIFIED=0, FAILED=1)
        report = self.read()
        self.assertEqual(report["mode"], "UNAVAILABLE")
        self.assertIsNone(report["snapshot"])
        self.assertEqual(report["records"], [])

    def test_degraded_preserves_valid_rows_and_excludes_candidates_and_suppressed(self):
        row = {"action": "NEW_INTERESTING", "apply_url": "https://official.example/role",
               "first_seen_at": "2026-10-02T22:10:00Z"}
        self.work["records"] = [row, {**row, "action": "NEW_CANDIDATE"},
                                {**row, "user_decision": "APPLIED"},
                                {**row, "user_decision": "NOT_INTERESTED"}]
        self.work["summary"].update(records=4, full_semantic_pending=1)
        self.health = self.publish(self.work)
        self.health["coverage"]["JW1"].update(VERIFIED=0, PARTIAL=1)
        report = self.read()
        self.assertEqual(report["mode"], "DEGRADED")
        self.assertEqual(len(report["records"]), 1)
        self.assertEqual(report["records"][0]["official_link"], row["apply_url"])
        self.assertEqual(report["records"][0]["first_seen_rome"], "03/10/2026 00:10 CEST")

    def test_workday_cutoff_and_snapshot_mismatch(self):
        self.assertEqual(self.read("2026-10-03T20:59:59Z")["mode"], "ORDINARY")
        self.assertEqual(self.read("2026-10-03T21:00:00Z")["mode"], "UNAVAILABLE")
        self.health["snapshot"]["rules_sha256"] = "stale"
        self.assertEqual(self.read()["mode"], "UNAVAILABLE")

    def test_unavailable_on_missing_or_replaced_projection(self):
        self.work["tasks"].append({"action": "AUTONOMOUS_SEARCH"})
        self.f.put("daily_worklist.json", self.work)
        self.assertEqual(self.read()["mode"], "UNAVAILABLE")
        (self.root / "daily_worklist.json").unlink()
        self.assertEqual(self.read()["mode"], "UNAVAILABLE")

    def test_health_cannot_certify_changed_rules(self):
        self.f.put("job_watch_rules.json", {"changed": True})
        self.assertIsNone(self.read()["snapshot"])

    def test_pending_review_is_not_a_delivery(self):
        current = self.f.get("current_jobs_jw3.json")
        current["companies"][0]["jobs"] = [{
            "company": "JW3", "source_id": "1", "title": "Analyst",
            "status": "NEW", "location": "Milan", "fingerprint": "abc",
            "canonical_url": "https://official.example/1", "first_seen_at": self.at,
        }]
        self.f.put("current_jobs_jw3.json", current)
        work = daily_worklist.build_worklist(at=self.at)
        self.assertEqual(work["records"][0]["action"], "NEW_CANDIDATE")
        self.f.put("daily_updates.json", {"snapshot": work["snapshot"],
            "surfaced_jobs": {"jw3": {"JW3::1": {"fingerprint": "abc",
                "surfaced_at": self.at, "surfaced_status": "NEW"}}}})
        job_watch.apply_updates()
        self.assertNotIn("surfacing", self.f.get("job_memory_jw3.json")["records"].get("JW3::1", {}))
        self.assertIn("JW3::1", self.f.get("rejected_daily_updates.json")["surfaced_jobs"]["jw3"])

    def test_both_active_choices_visible_even_outside_selection(self):
        for decision in ("INTERESTED", "TO_REVIEW"):
            with self.subTest(decision=decision):
                cur = self.f.get("current_jobs_jw3.json")
                cur["companies"][0]["jobs"] = [{
                    "source_id": "1", "title": "Analyst", "location": "Milan",
                    "status": "STILL_OPEN", "fingerprint": "abc",
                    "canonical_url": "https://official.example/1",
                }]
                self.f.put("current_jobs_jw3.json", cur)
                self.f.put_users({"records": {"JW3::1": {"decision": decision, "decided_at": self.at}}})
                work = daily_worklist.build_worklist(backlog_limit=0, at=self.at)
                self.assertEqual([row["action"] for row in work["records"]], [decision])
                self.assertTrue(work["records"][0]["review_deferred"])
                self.assertEqual(work["summary"]["daily_semantic_pending"], 0)
                self.assertFalse(daily_worklist.remember_pending(work))

    def test_repeated_reminder_is_suppressed_on_the_same_rome_day(self):
        record = {"current_open": True, "reportable": True, "fit_score": 90,
                  "surfacing": {"first_surfaced_at": "2026-10-02T07:00:00Z",
                                "last_surfaced_at": "2026-10-02T07:00:00Z"}}
        self.assertEqual(daily_worklist.action_reason(record, at=self.at), "REMINDER")
        record["surfacing"]["last_surfaced_at"] = self.at
        self.assertIsNone(daily_worklist.action_reason(record, at="2026-10-03T08:00:00Z"))
