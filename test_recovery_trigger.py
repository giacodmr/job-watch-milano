"""Synthetic clock, in-memory dispatch and isolated local checkpoints."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import job_watch
import pipeline_state as ps
from collection_freshness import collection_request, workday
from recovery_trigger import SimulatedDispatch, observe
from test_pipeline_resilience import Fixture


class RecoveryTriggerTests(unittest.TestCase):
    at = "2026-10-03T06:00:00Z"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fixture = Fixture(self.root)
        self.enterContext(self.fixture.modules())
        self.client = SimulatedDispatch()
        for batch in ps.BATCHES:
            name = f"current_jobs_{batch}.json"
            data = self.fixture.get(name)
            data["generated_at"] = "2026-10-03T05:00:00Z"
            self.fixture.put(name, data)
        amazon = self.fixture.get("amazon_target_check.json")
        amazon["checked_at"] = "2026-10-03T05:00:00Z"
        self.fixture.put("amazon_target_check.json", amazon)
        self.update()

    def update(self, **changes):
        data = self.fixture.get("current_jobs_jw1.json")
        data.update(changes)
        self.fixture.put("current_jobs_jw1.json", data)
        self.fixture.put("job_watch_run_state.json", ps.snapshot(self.root))

    def guards(self, inputs, expected, at=None, enabled=True):
        at = at or self.at
        payload = {"inputs": inputs}
        self.assertEqual(collection_request("workflow_dispatch", payload, [], self.root, at, enabled), expected)
        path = self.root / "dispatch.json"
        path.write_text(json.dumps(payload))
        env = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_EVENT_PATH": str(path),
               "RECOVERY_ENABLED": "true" if enabled else "false"}
        with patch.dict(os.environ, env), patch.object(ps, "now", return_value=at):
            self.assertEqual(job_watch.published_collection_request(), expected)

    def test_racing_ticks_and_late_runner(self):
        self.update(generated_at="2026-10-02T05:00:00Z")
        self.assertEqual(observe(self.root, self.at, "idle", "none").due, "initial")
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: self.client.check(self.root, self.at), range(2)))
        self.assertEqual(len(self.client.calls), 1)
        inputs = self.client.calls[0]["inputs"]
        self.guards(inputs, "planned")
        self.guards(inputs, "skip", enabled=False)
        self.guards(inputs, "skip", at="2026-10-03T06:25:00Z")
        self.guards(inputs, "skip", at="2026-10-04T06:00:00Z")
        self.update(generated_at=self.at)
        self.guards(inputs, "skip")

    def test_queue_unknown_reply_and_publication_are_distinct(self):
        self.update(generated_at="2026-10-02T05:00:00Z")
        for state in ("queued", "in_progress", "unknown"):
            self.client.check(self.root, self.at, state)
        self.assertFalse(self.client.calls)
        self.assertEqual(self.client.check(self.root, self.at, lose_reply=True), "unknown")
        self.assertEqual(self.client.check(self.root, self.at), "reconcile")
        for state in ("queued", "in_progress", "published"):
            self.assertEqual(self.client.check(self.root, self.at, state), state)
        self.assertEqual(len(self.client.calls), 1)

    def test_selective_retry_after_cooldown(self):
        data = self.fixture.get("current_jobs_jw1.json")
        data["companies"][1].update(coverage="FAILED", retry_after_at="2026-10-03T06:05:00Z")
        data["summary"].update(VERIFIED=1, FAILED=1)
        self.update(**data)
        self.assertEqual(self.client.check(self.root, self.at), "idle")
        due = "2026-10-03T06:05:00Z"
        self.assertEqual(observe(self.root, due, "idle", "none").due, "retry")
        self.assertEqual(self.client.check(self.root, due), "accepted")
        inputs = self.client.calls[0]["inputs"]
        self.guards(inputs, "planned", at=due)
        from collection_freshness import collection_plan
        self.assertEqual(collection_plan(self.root, due), {"jw1": {"Mastercard"}})
        self.fixture.put("pipeline_execution.json", {"collection_attempts": {
            "workday": str(workday(due)), "jw1": {"retried": ["Mastercard"], "full": 1}}})
        self.guards(inputs, "skip", at=due)

    def test_manual_and_invalid_modes(self):
        self.guards({"stage": "collect", "mode": "manual"}, "force", enabled=False)
        for inputs in ({"mode": "recovery"}, {"mode": "typo"}, {"recovery_day": "2026-10-03"}):
            with self.assertRaises(ValueError):
                collection_request("workflow_dispatch", {"inputs": inputs}, [], self.root, self.at)
        self.assertEqual(self.client.check(self.root, self.at), "idle")
        self.assertFalse(self.client.calls)

    def test_rome_clock_across_dst_and_cutoff(self):
        for instant in ("2026-03-29T06:00:00Z", "2026-10-25T07:00:00Z"):
            self.assertEqual(self.client.check(self.root, instant), "accepted")
        for instant in ("2026-10-03T05:59:59Z", "2026-10-03T06:15:00Z",
                        "2026-10-03T06:45:00Z", "2026-10-03T07:00:00Z"):
            self.assertEqual(self.client.check(self.root, instant), "outside_window")
        self.assertEqual(len(self.client.calls), 2)
