"""Read-only live ATS checks. Emit allowlisted evidence, never source payloads."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from contextlib import redirect_stdout, redirect_stderr

import requests

ROOT = Path(__file__).resolve().parents[1]
APPROVED_PARTIAL = {"Nexi", "Mollie", "Worldline"}
COUNTS = {
    "total", "count", "rows", "total_rows", "reported_total", "unique",
    "unique_ids", "unique_nonempty_ids", "list_len", "italy_country_only",
    "country_only_italy_count", "validated_target_job_count", "global_total",
    "expected", "records", "same_total", "first_page_same_ids", "stable_snapshot",
    "geography_certified", "page_size", "size", "pages", "public_list_count",
    "ats_list_count", "id_intersection_count", "heading_count", "next_data_count",
    "checked", "target_city_confirmed", "details_unavailable", "italy_count", "missing_ids",
    "jobs", "http", "status", "null_ids", "id_in_html", "totalJobs",
}
REASONS = {
    "HTTP_403": "Access denied by source",
    "HTTP_429": "Source rate limit",
    "HTTP_5XX": "Upstream server error",
    "HTTP_ERROR": "Unexpected HTTP response",
    "TIMEOUT": "Probe or source exceeded its time budget",
    "UNREACHABLE": "Could not establish a connection",
    "SCHEMA_CHANGED": "Source structure did not satisfy the adapter",
    "INCOMPLETE": "Full inventory or geographic coverage was not proven",
    "NOT_RUN": "Probe did not attempt the source",
    "INTERNAL_ERROR": "Unexpected error in the diagnostic or adapter",
    "ZERO_VERIFIED": "Complete check confirmed zero target vacancies",
    "VERIFIED": "Complete source check passed",
    "OBSERVED": "Discovery observations only",
}


def failure_kind(exc):
    while exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if isinstance(status, int) and status >= 400:
            return http_kind(status)
        if isinstance(exc, requests.Timeout):
            return "TIMEOUT"
        if isinstance(exc, requests.ConnectionError):
            return "UNREACHABLE"
        exc = exc.__cause__
    return "INTERNAL_ERROR"


def http_kind(status):
    if status in {403, 429}:
        return f"HTTP_{status}"
    if status >= 500:
        return "HTTP_5XX"
    return "HTTP_ERROR"


def numeric_fields(value):
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if k in COUNTS and type(v) in {int, bool}}


def collect(source):
    import collector

    config = json.loads((ROOT / "ats_mapping_jw1.json").read_text())
    company = next(row for row in config["companies"] if row["company"] == source)
    result, attempted = collector.collect_company(company)
    coverage = result.get("coverage")
    jobs = result.get("jobs") or []
    total = result.get("inventory_count")
    kind = result.get("failure_kind", "INCOMPLETE")
    if not attempted or coverage == "NOT_CHECKED":
        kind = "NOT_RUN"
    elif coverage == "VERIFIED":
        valid = type(total) is int and total >= len(jobs)
        if source == "FinecoBank":
            valid = valid and total == len(jobs)
        if source == "PayPal":
            valid = valid and all("Italy" in job["location"] for job in jobs)
        kind = ("VERIFIED" if jobs else "ZERO_VERIFIED") if valid else "SCHEMA_CHANGED"
    elif coverage == "PARTIAL" and source in APPROVED_PARTIAL and kind == "INCOMPLETE":
        valid = bool(jobs)
        if source == "Nexi":
            valid = type(total) is int and total == result.get("reconciliation", {}).get("global_total")
        if source == "Worldline":
            valid = valid and result.get("collector") == "worldline_sf_official_recruiting_partial_validated_details_v1"
        if valid:
            return "PARTIAL", "INCOMPLETE", {
                "inventory": total, "target": len(jobs), **numeric_fields(result.get("reconciliation"))
            }
    return ("PASS" if kind in {"VERIFIED", "ZERO_VERIFIED"} else "FAIL"), kind, {
        "inventory": total if type(total) is int else None,
        "target": len(jobs),
        **numeric_fields(result.get("reconciliation")),
    }


class ProbeOutput:
    """Keep numeric evidence emitted by the existing probes without raw text."""

    def __init__(self):
        self.evidence = []
        self.errors = Counter()

    def write(self, chunk):
        for line in chunk.splitlines():
            prefix, _, payload = line.partition("{")
            prefix = prefix.strip()
            if not re.fullmatch(r"[A-Z0-9_]*", prefix):
                continue
            if any(marker in prefix for marker in ("_ERR", "_REFUSED", "_ERROR")):
                self.errors["INCOMPLETE"] += 1
            if not payload:
                continue
            try:
                obj = json.loads("{" + payload)
            except ValueError:
                continue
            counts = numeric_fields(obj)
            if prefix == "WORLDLINE_SCAN" and (
                counts.get("records") != counts.get("total")
                or counts.get("records") != counts.get("unique")
                or counts.get("missing_ids")
            ):
                self.errors["INCOMPLETE"] += 1
            if prefix == "WORLDLINE_RECHECK" and not all(
                counts.get(key) is True for key in ("same_total", "first_page_same_ids")
            ):
                self.errors["INCOMPLETE"] += 1
            if counts and len(self.evidence) < 40:
                self.evidence.append({"check": prefix, **counts})

    def flush(self):
        pass


def legacy(path, exploration):
    from unittest.mock import patch

    output = ProbeOutput()
    original = requests.Session.send
    attempted = False

    def observe(session, request, **kwargs):
        nonlocal attempted
        attempted = True
        try:
            response = original(session, request, **kwargs)
        except requests.RequestException as exc:
            output.errors[failure_kind(exc)] += 1
            raise
        if response.status_code in {403, 429} or response.status_code >= 500:
            output.errors[http_kind(response.status_code)] += 1
        return response

    with redirect_stdout(output), redirect_stderr(output), patch.object(requests.Session, "send", observe):
        try:
            runpy.run_path(str(ROOT / "tools" / path), run_name="__main__")
        except SystemExit as exc:
            if exc.code:
                output.errors["INCOMPLETE"] += 1
        except Exception as exc:
            kind = failure_kind(exc)
            if kind == "INTERNAL_ERROR" and isinstance(exc, (ValueError, RuntimeError)):
                kind = "SCHEMA_CHANGED"
            output.errors[kind] += 1
    counts = {"observations": output.evidence, "errors": dict(output.errors)}
    if not attempted and not output.errors:
        return "FAIL", "NOT_RUN", counts
    if output.errors:
        kind = next((k for k in output.errors if k != "INCOMPLETE"), "INCOMPLETE")
        return "FAIL", kind, counts
    return ("DISCOVERY" if exploration else "PASS"), ("OBSERVED" if exploration else "VERIFIED"), counts


def emit(source, check, status, kind, counts):
    record = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source, "check": check, "status": status, "class": kind,
        "counts": counts, "reason": REASONS[kind],
    }
    value = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    print(value, flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            # Encode as a code block. Source and check are fixed workflow arguments.
            handle.write(f"\n```json\n{value}\n```\n")
    return int(status == "FAIL")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--probe", choices=sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tools").glob("ats_*_*.py")
                                                  if p.name != Path(__file__).name))
    parser.add_argument("--explore", action="store_true")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        try:
            # Suppress any ancillary collector output.
            if args.probe:
                result = legacy(Path(args.probe).name, args.explore)
            else:
                with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
                    result = collect(args.source)
        except Exception as exc:
            result = "FAIL", failure_kind(exc), {}
        print(json.dumps(result))
        return 0

    # Each diagnostic has a wall limit and a separate process. A timed-out
    # probe cannot prevent the next diagnostic step from starting.
    try:
        run = subprocess.run([sys.executable, __file__, *sys.argv[1:], "--child"],
                             capture_output=True, text=True, timeout=120)
        status, kind, counts = json.loads(run.stdout) if run.returncode == 0 else ("FAIL", "INTERNAL_ERROR", {})
    except subprocess.TimeoutExpired:
        status, kind, counts = "FAIL", "TIMEOUT", {}
    except (OSError, ValueError):
        status, kind, counts = "FAIL", "INTERNAL_ERROR", {}
    return emit(args.source, args.probe or "collector", status, kind, counts)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
