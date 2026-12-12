"""Read-only Job Watch diagnostics from published state and explicit receipts."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from collection_freshness import AMAZON_CITIES, ROME, collection_plan, workday, worker_snapshot_ready
from pipeline_state import BATCHES, COVERAGE_STATES, load, now, snapshot

STEPS = ("event", "run_created", "runner_started", "python_started", "collection_finished",
         "published", "report_ready", "delivered")
STATUS = sorted(COVERAGE_STATES | {"MISSING", "UNEXPECTED", "DUPLICATE", "INVALID"})
ACTIONS = {
    "publication": "Controlla il push e lo SHA remoto",
    "429": "Rispetta Retry-After e il budget S2",
    "missing": "Confronta mapping e inventario del batch",
    "coverage": "Controlla la fonte e la finestra di recupero",
    "consistency": "Confronta snapshot e proiezione prima di pubblicare",
}


def instant(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo is not None else None
    except (AttributeError, ValueError):
        return None


def timestamp(entry):
    stamp = instant(entry.get("at"))
    ref = entry.get("ref")
    if not stamp or not isinstance(ref, str) or not ref.strip():
        return None
    return stamp


def evidence(entry):
    stamp = timestamp(entry)
    if stamp is None:
        return "non osservabile"
    return {"at": entry["at"], "rome": stamp.astimezone(ROME).isoformat(), "ref": entry["ref"]}


def source_rows(root, at):
    plan = collection_plan(root, at)
    history = load("pipeline_execution.json", {}, root).get("collection_attempts", {})
    if history.get("workday") != str(workday(at)):
        history = {}
    excluded = set(load("job_watch_rules.json", {}, root).get("excluded_companies", []))
    for batch in (*BATCHES, "amazon"):
        if batch == "amazon":
            path = "amazon_target_check.json"
            expected = set(AMAZON_CITIES)
            rows = [{"company": name, **row} for name, row in load(path, {}, root).get("locations", {}).items()]
        else:
            path = f"current_jobs_{batch}.json"
            expected = {r["company"] for r in load(f"ats_mapping_{batch}.json", {}, root).get("companies", [])} - excluded
            rows = load(path, {}, root).get("companies", [])
        by_name = defaultdict(list)
        for row in rows:
            by_name[row["company"]].append(row)
        for name in sorted(expected | by_name.keys()):
            matches = by_name[name]
            row = matches[0] if len(matches) == 1 else {}
            coverage = row.get("coverage")
            eligibility = "none"
            if batch in plan and (plan[batch] is None or name in plan[batch]):
                eligibility = "batch" if plan[batch] is None else "source"
            elif name in history.get(batch, {}).get("retried", []) or history.get(batch, {}).get("full", 0) >= 2:
                eligibility = "exhausted" if coverage != "VERIFIED" else "none"
            yield {
                "batch": batch, "source": name, "evidence": path,
                "coverage": ("UNEXPECTED" if name not in expected else "DUPLICATE" if len(matches) > 1
                             else "MISSING" if not matches else coverage if coverage in COVERAGE_STATES else "INVALID"),
                "last_attempt_at": row.get("last_attempt_at", row.get("checked_at")),
                "last_verified_at": row.get("last_verified_at"),
                "http_429": bool(row.get("retry_after_at")) or bool(re.search(r"\b429\b", str(row.get("reason") or ""))),
                "retry_after_at": row.get("retry_after_at"), "retry": eligibility,
            }


def publication_coverage(root, entry, stamp):
    sha = entry.get("commit")
    checkout = entry.get("checkout")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha) or not isinstance(checkout, str):
        return None
    path = (root / checkout).resolve()
    try:
        def git(*args):
            return subprocess.check_output(["git", "-C", str(path), *args], text=True, stderr=subprocess.DEVNULL).strip()
        if git("rev-parse", "HEAD") != sha:
            return None
        files = list(snapshot(path)["source_sha256"]) + ["job_watch_run_state.json",
                 *(f"ats_mapping_{b}.json" for b in BATCHES)]
        if (set(git("ls-files", "--", *files).splitlines()) != set(files)
                or git("status", "--porcelain", "--", *files)):
            return None
        if not worker_snapshot_ready(path, stamp.isoformat()):
            return None
        token = snapshot(path)
        stamps = [*token["source_generated_at"].values(), token["priority_snapshot_at"]["Amazon"]]
        if any(instant(value) is None or instant(value) > stamp for value in stamps):
            return None
        counts = Counter(row["coverage"] for row in source_rows(path, stamp.isoformat()))
        if not (counts["VERIFIED"] or counts["PARTIAL"]):
            return None
        return "partial" if any(counts[k] for k in STATUS if k != "VERIFIED") else "verified"
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        return None


def verdict(stamp, day, cutoff):
    if stamp is None:
        return "unknown"
    return "on_time" if stamp <= datetime.combine(day, cutoff, ROME) else "late"


def day_line(day, runs, root, verify, observed_at):
    slots = [datetime.combine(day - timedelta(days=1), time(23, minute), ROME).isoformat()
             for minute in (7, 17, 32, 47)]
    publications, deliveries, notices, traces = [], [], [], []
    for run in runs:
        entries = {step: run.get(step, {}) for step in STEPS}
        stamps = {step: timestamp(value) for step, value in entries.items()}
        stamps = {step: value if value and value <= observed_at else None for step, value in stamps.items()}
        published = stamps["published"]
        if published and workday(published.isoformat()) == day:
            coverage = verify(root, run["published"], published)
            if coverage:
                publications.append((published, coverage))
        delivered = stamps["delivered"]
        mode = run.get("delivered", {}).get("mode")
        if delivered and workday(delivered.isoformat()) == day:
            if mode in {"ORDINARY", "DEGRADED"}:
                deliveries.append((delivered, mode))
            elif mode == "UNAVAILABLE":
                notices.append(evidence(run["delivered"]))
        intervals = {}
        for start, end in zip(STEPS, STEPS[1:]):
            a, b = stamps[start], stamps[end]
            intervals[f"{start}_to_{end}"] = (b - a).total_seconds() if a and b and a <= b else "non osservabile"
        traces.append({"id": run["id"], "events": {s: evidence(entries[s]) if stamps[s] else "non osservabile" for s in STEPS},
                       "interval_seconds": intervals})
    published, coverage = min(publications, default=(None, None))
    delivered, mode = min(deliveries, default=(None, None))
    return {"day": str(day), "expected_slots_rome": slots, "runs": traces,
            "collection": verdict(published, day, time(8, 45)), "collection_coverage": coverage,
            "daily": verdict(delivered, day, time(9)), "daily_mode": mode, "technical_notices": notices}


def alarm_changes(alarms, previous):
    result = []
    for cause, sources in sorted(alarms.items()):
        known = set(previous.get(cause, []))
        if set(sources) != known:
            result.append({"cause": cause, "affected": sorted(sources), "added": sorted(set(sources) - known),
                           "recovered": sorted(known - set(sources)), "action": ACTIONS[cause]})
    for cause in sorted(previous.keys() - alarms.keys()):
        if cause in ACTIONS:
            result.append({"cause": cause, "affected": [], "recovered": sorted(previous[cause]), "action": ACTIONS[cause]})
    return result


def build(root, at, records=(), previous=None, *, verify=publication_coverage):
    today = workday(at)
    sources = list(source_rows(root, at))
    health = load("job_watch_healthcheck.json", {}, root)
    work = load("daily_worklist.json", {}, root)
    token = snapshot(root)
    audit = load("job_watch_audit.json", {}, root)
    alarms = defaultdict(dict)
    for row in sources:
        scope = f'{row["batch"]}/{row["source"]}'
        cause = ("missing" if row["coverage"] in {"MISSING", "UNEXPECTED", "DUPLICATE", "INVALID"}
                 else "429" if row["http_429"] else "coverage" if row["coverage"] != "VERIFIED" else None)
        if cause:
            alarms[cause][scope] = row["evidence"]
    work_path = root / "daily_worklist.json"
    current_projection = (
        health.get("snapshot") == work.get("snapshot") == token
        and work_path.is_file()
        and health.get("worklist_sha256") == sha256(work_path.read_bytes()).hexdigest()
        and worker_snapshot_ready(root, at)
    )
    if not current_projection:
        alarms["consistency"]["Daily"] = "job_watch_healthcheck.json + daily_worklist.json"
    by_day = defaultdict(dict)
    publication_failures = {}
    for run in records:
        day = date.fromisoformat(run["day"])
        # Evidence revisions use distinct rows with the same id. Latest row wins.
        by_day[day][run["id"]] = run
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    for run in by_day[today].values():
        failure = run.get("publication_failure", {})
        if timestamp(failure) and timestamp(failure) <= instant(at) and workday(failure["at"]) == today:
            publication_failures[run["id"]] = evidence(failure)
            alarms["publication"][run["id"]] = failure["ref"]
    lines = [day_line(day, by_day[day].values(), root, verify, instant(at)) for day in days]
    indicators = {}
    for field, target in (("collection", 13), ("daily", 14)):
        counts = Counter(line[field] for line in lines)
        indicators[field] = {**{k: counts[k] for k in ("on_time", "late", "unknown")}, "target": target, "days": 14}
    grouped = defaultdict(Counter)
    for row in sources:
        grouped[row["batch"]][row["coverage"]] += 1
    return {"days": lines, "indicators": indicators, "coverage": grouped, "sources": sources,
            "projection": {"current": current_projection,
                "daily_pending": work.get("summary", {}).get("daily_semantic_pending") if current_projection else None,
                "historical_backlog": work.get("summary", {}).get("historical_backlog_remaining") if current_projection else None,
                "jd_unavailable": work.get("summary", {}).get("jd_unavailable") if current_projection else None},
            "freshness": {"source_generated_at": token["source_generated_at"], "priority_snapshot_at": token["priority_snapshot_at"],
                "audit_legacy_generated_at": audit.get("generated_at")},
            "publication_failures": publication_failures, "active_alarms": alarms,
            "alarm_changes": alarm_changes(alarms, previous or {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--at", default=None)
    parser.add_argument("--evidence", type=Path, help="JSON list of runs with date, id and timestamped evidence")
    parser.add_argument("--previous", type=Path, help="Previous monitor JSON for alarm changes")
    args = parser.parse_args()
    records = json.loads(args.evidence.read_text()) if args.evidence else []
    previous = json.loads(args.previous.read_text()).get("active_alarms", {}) if args.previous else {}
    print(json.dumps(build(args.root, args.at or now(), records, previous), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
