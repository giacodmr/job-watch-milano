"""Exercise the Python release locally with synthetic adapters and receipts."""
from collections import Counter
from contextlib import redirect_stdout
from datetime import date, datetime, time, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import requests

import amazon_target_check as amazon
import collector
from collection_freshness import ROME, collection_plan, collection_request, workday
from daily_report import read_report
from enrich_semantic_jds import fetch_candidates
from job_memory import load_memory
import job_watch
from job_watch_monitor import build
import pipeline_state as ps
from recovery_trigger import SimulatedDispatch
from semantic_worker import apply_packet, batch_snapshot
from test_daily_pipeline import full_decision
from test_pipeline_resilience import Fixture
from test_source_recovery import throttled


SCENARIOS = (
    "zero", "ordinary", "isolated", "simultaneous", "429", "second_pass",
    "outage", "runner_queued", "late", "inconsistent", "publish_conflict",
    "delivery_unconfirmed", "replay", "ordinary",
)
EXPECTED_ADVERSE_COLLECTION = ("on_time",) * 6 + ("unknown", "unknown", "late", "on_time",
                                                 "unknown", "on_time", "on_time", "on_time")
EXPECTED_ADVERSE_DAILY = ("on_time",) * 6 + ("unknown", "unknown", "on_time", "unknown",
                                            "unknown", "unknown", "on_time", "on_time")


def stamp(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), ROME).astimezone(timezone.utc).isoformat()


class ReleaseReplay(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.f = Fixture(self.root)
        self.enterContext(self.f.modules())
        self.logs = self.enterContext(redirect_stdout(io.StringIO()))
        self.dispatch = SimulatedDispatch()
        self.calls = Counter()
        self.failures = set()
        self.jobs = {}
        self.reviewed = set()
        self.records = []
        self.rows = []
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Replay fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.enterContext(patch.object(collector, "choose", return_value=self.adapter))
        self.enterContext(patch.object(amazon, "main", side_effect=self.amazon))
        self.enterContext(patch.object(ps, "now", side_effect=lambda: self.clock))
        self.enterContext(patch.object(collector, "utc_now", side_effect=lambda: self.clock))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True,
                                       stderr=subprocess.PIPE).strip()

    def adapter(self, company):
        source = company["company"]
        self.calls[source] += 1
        if source in self.failures:
            raise requests.ConnectionError("Synthetic portal outage")
        jobs = [collector.compact_job(source, sid, title="Strategy Analyst", location="Milan",
                                     canonical=f"https://official.example/{sid}")
                for sid in self.jobs.get(source, ())]
        if source == self.throttle:
            raise throttled("300")
        return {"coverage": "VERIFIED", "inventory_count": len(jobs), "jobs": jobs, "collector": "fixture"}

    def amazon(self, cities=None):
        self.calls["Amazon"] += 1
        data = self.f.get("amazon_target_check.json")
        data["checked_at"] = self.clock
        for city in cities or data["locations"]:
            data["locations"][city]["coverage"] = "FAILED" if self.failures == {"JW1", "JW2", "JW3", "JW4", "Mastercard"} else "VERIFIED"
        self.f.put("amazon_target_check.json", data)
        return True

    def stage(self, stage, at):
        self.clock = at
        with ps.writer_lock(self.root):
            self.assertTrue(job_watch.stage(stage))

    def publication(self, index, at):
        self.git("add", "*.json")
        self.git("commit", "-qm", f"Publish synthetic workday {index}")
        sha = self.git("rev-parse", "HEAD")
        target = self.root / f"proof-{index}"
        self.git("worktree", "add", "--detach", str(target), sha)
        return {"at": at, "ref": f"local:{sha}", "commit": sha, "checkout": target.name}

    def process_worker(self):
        for batch in ("jw1", "jw3"):
            selected = fetch_candidates(batch, root=self.root, limit=20, fetch=False)
            decisions = {row["job_key"]: {**full_decision(row["fingerprint"]), "analyzed_at": self.clock}
                         for row in selected}
            if decisions:
                payload = {"batch": batch, "snapshot": batch_snapshot(batch, self.root),
                           "semantic_decisions": decisions}
                self.assertEqual(apply_packet(batch, payload, self.root), len(decisions))
                self.assertEqual(apply_packet(batch, payload, self.root), 0)
                self.reviewed.update(decisions)

    def deliver(self, report):
        changes = {}
        for row in report["records"]:
            if row["action"] in {"NEW_INTERESTING", "REMINDER"}:
                changes.setdefault(row["batch"].lower(), {})[row["job_key"]] = {
                    "fingerprint": row["fingerprint"], "surfaced_status": row["action"],
                    "surfaced_at": self.clock,
                }
        if not changes:
            return
        payload = {"snapshot": report["snapshot"], "surfaced_jobs": changes}
        self.f.put("daily_updates.json", payload)
        self.stage("sync", self.clock)
        self.assertFalse((self.root / "daily_updates.json").exists())
        before = {b: load_memory(b, self.root)["records"] for b in changes}
        self.f.put("daily_updates.json", payload)
        self.stage("sync", self.clock)
        self.assertEqual(before, {b: load_memory(b, self.root)["records"] for b in changes})

    def exercise(self, adverse):
        start = date(2026, 10, 19)
        for index, scenario in enumerate(SCENARIOS):
            day = start + timedelta(days=index)
            at_9 = stamp(day, 9)
            first = stamp(day - timedelta(days=1), 23, 8)
            self.assertEqual(workday(first), day)
            self.assertEqual(workday(stamp(day - timedelta(days=1), 22, 59)), day - timedelta(days=1))
            observed = {"id": f"run-{index}", "day": str(day)}
            self.failures = set()
            self.throttle = {"429": "Mastercard", "second_pass": "JW1"}.get(scenario)
            before_publication = self.git("rev-parse", "HEAD") if index else None
            if scenario == "isolated":
                self.failures = {"JW1"}
            elif scenario == "simultaneous":
                self.failures = {"JW1", "JW2"}
            elif adverse and scenario == "outage":
                self.failures = {"JW1", "JW2", "JW3", "JW4", "Mastercard"}
            if index == 1:
                self.jobs["JW3"] = ["saved", "watch"]
            if scenario in {"second_pass", "replay"}:
                self.jobs.setdefault("JW1", []).append(scenario)
            self.calls.clear()
            if scenario == "runner_queued" and adverse:
                self.assertEqual(self.dispatch.check(self.root, stamp(day, 8), "queued"), "queued")
                self.assertFalse(self.calls)
            else:
                if scenario == "late":
                    first = stamp(day, 8, 36)
                self.stage("collect", first)
                initial_calls = Counter({"JW1": 1, "JW2": 1, "JW3": 1, "JW4": 1, "Mastercard": 1, "Amazon": 1})
                self.assertEqual(self.calls, initial_calls)
                observed["python_started"] = {"at": first, "ref": "fixture:collector"}
                if scenario == "429":
                    self.throttle = False
                    wake = stamp(day, 8, 5)
                    self.assertEqual(collection_plan(self.root, wake), {"jw1": {"Mastercard"}})
                    self.assertEqual(self.dispatch.check(self.root, wake), "accepted")
                    payload = {"inputs": self.dispatch.calls[-1]["inputs"]}
                    self.assertEqual(self.dispatch.check(self.root, wake), "accepted")
                    self.assertEqual(sum(m["inputs"]["recovery_day"] == str(day) for m in self.dispatch.calls), 1)
                    self.assertEqual(collection_request("workflow_dispatch", payload, [], self.root, wake, True), "planned")
                    self.stage("collect", wake)
                    self.assertEqual(collection_plan(self.root, wake), {})
                    self.assertEqual(self.calls, initial_calls + Counter(Mastercard=1))
                if scenario == "second_pass":
                    candidate = "JW1::second_pass"
                    pending = load_memory("jw1", self.root)["records"][candidate]["daily_pending_fingerprint"]
                    self.throttle = None
                    wake = stamp(day, 8, 7)
                    self.assertEqual(collection_plan(self.root, wake), {"jw1": {"JW1"}})
                    self.stage("collect", wake)
                    self.assertEqual(self.calls, initial_calls + Counter(JW1=1))
                    row = self.f.get("current_jobs_jw1.json")["companies"][0]["jobs"][0]
                    self.assertEqual((row["source_id"], row["status"]), ("second_pass", "STILL_OPEN"))
                    self.assertEqual(load_memory("jw1", self.root)["records"][candidate]["daily_pending_fingerprint"], pending)

                if scenario == "publish_conflict" and adverse:
                    observed["publication_failure"] = {"at": stamp(day, 8, 15), "ref": "fixture:changed-parent"}
                    # Represent the checkout the Daily can actually read after
                    # the rejected push. The S2 test exercises the Git conflict.
                    self.git("reset", "--hard", before_publication)
                else:
                    publication = stamp(day, 8, 50 if scenario == "late" else 20)
                    observed["published"] = self.publication(index, publication)
                if index == 1:
                    self.f.put_users({"records": {"JW3::saved": {"decision": "INTERESTED", "decided_at": at_9}}})
                if self.failures and "JW3" in self.failures:
                    self.assertEqual({j["status"] for c in self.f.get("current_jobs_jw3.json")["companies"]
                                      for j in c["jobs"]}, {"UNKNOWN"})
                self.clock = stamp(day, 8, 55)
                if not (scenario == "publish_conflict" and adverse):
                    self.process_worker()
                self.f.evidence()
                self.stage("sync", self.clock)
                if scenario == "inconsistent" and adverse:
                    work = self.f.get("daily_worklist.json")
                    work["snapshot"]["run_id"] = "concurrent-projection"
                    self.f.put("daily_worklist.json", work)
            report = read_report(self.root, at_9)
            if adverse and scenario in {"outage", "runner_queued", "inconsistent", "publish_conflict"}:
                self.assertEqual(report["mode"], "UNAVAILABLE")
                self.assertNotIn("Nessuna opportunità", report["message"])
                self.assertEqual(report["records"], [])
            else:
                self.assertIn(report["mode"], {"ORDINARY", "DEGRADED"}, report)
                self.assertEqual(len({r["job_key"] for r in report["records"]}), len(report["records"]))
                if scenario in {"isolated", "simultaneous"}:
                    self.assertEqual(report["mode"], "DEGRADED")
                    self.assertIn("copertura incompleta", report["gaps"])
                if index == 0:
                    self.assertEqual(report["mode"], "ORDINARY")
                    self.assertEqual(report["records"], [])
                else:
                    self.assertIn("JW3::saved", {r["job_key"] for r in report["records"]})
            observed["report_ready"] = {"at": at_9, "ref": "fixture:projection"}
            if not (adverse and scenario == "delivery_unconfirmed"):
                observed["delivered"] = {"at": at_9, "ref": "fixture:delivery", "mode": report["mode"]}
                if report["mode"] != "UNAVAILABLE":
                    self.clock = at_9
                    self.deliver(report)
            self.records.append(observed)
            self.rows.append({"day": str(day), "scenario": scenario, "mode": report["mode"],
                              "attempts": dict(self.calls), "publication": "published" in observed,
                              "receipt": "delivered" in observed})
            if index:
                self.assertEqual(self.f.users()["records"]["JW3::saved"]["decision"], "INTERESTED")
                self.assertEqual({j["source_id"] for c in self.f.get("current_jobs_jw3.json")["companies"]
                                  for j in c["jobs"]}, {"saved", "watch"})

        report = build(self.root, stamp(start + timedelta(days=13), 10), self.records)
        for idx, (line, row) in enumerate(zip(report["days"], self.rows, strict=True)):
            row.update(collection=line["collection"], daily=line["daily"])
            self.assertEqual(line["collection"], EXPECTED_ADVERSE_COLLECTION[idx] if adverse else
                             "late" if idx == 8 else "on_time")
            self.assertEqual(line["daily"], EXPECTED_ADVERSE_DAILY[idx] if adverse else "on_time")
        targets = {"collection": 13, "daily": 14}
        passed = all(report["indicators"][name]["on_time"] >= target for name, target in targets.items())
        self.assertEqual(passed, not adverse)
        self.assertIn("JW1::second_pass", self.reviewed)
        self.assertIn("JW1::replay", self.reviewed)
        self.assertIn("JW3::watch", self.reviewed)
        if os.environ.get("JOB_WATCH_REPLAY_TABLE") == "1":
            import sys
            print(json.dumps({"adverse": adverse, "days": self.rows, "metrics": report["indicators"]}), file=sys.stderr)

    def test_conforming_replay(self):
        self.exercise(adverse=False)

    def test_adverse_replay_fails_release_targets(self):
        self.exercise(adverse=True)
