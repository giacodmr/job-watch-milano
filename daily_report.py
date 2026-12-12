"""Read-only morning briefing from a single published projection."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from collection_freshness import BATCHES, ROME, SNAPSHOT_KEYS, workday
from pipeline_state import COVERAGE_STATES, now


def unavailable(reason, day=None):
    return {"mode": "UNAVAILABLE", "message": reason, "source_day": day,
            "records": [], "snapshot": None}


def local_time(stamp):
    try:
        value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if value.tzinfo:
            return value.astimezone(ROME).strftime("%d/%m/%Y %H:%M %Z")
    except (ValueError, TypeError, AttributeError):
        pass
    return "non disponibile"


def display_row(row):
    link = None
    for url in (row.get("canonical_url"), row.get("apply_url")):
        if isinstance(url, str) and urlsplit(url).scheme in {"http", "https"} and urlsplit(url).hostname:
            link = url
            break
    if not link and row["action"] in {"NEW_INTERESTING", "REMINDER"}:
        return None
    return {**row, "official_link": link, "first_seen_rome": local_time(row.get("first_seen_at"))}


def briefing(work, health, rules_hash, work_hash, at):
    token = work["snapshot"]
    if (health["status"] == "BLOCKED_GLOBAL" or health.get("blocking_errors")
            or health.get("snapshot") != token or health.get("run_id") != token["run_id"]
            or not all(token.get(key) for key in SNAPSHOT_KEYS)
            or health.get("worklist_sha256") != work_hash
            or token["rules_sha256"] != rules_hash):
        return unavailable("Worklist, regole e stato della raccolta da riallineare.")
    hashes = token["source_sha256"]
    required = [f"current_jobs_{b}.json" for b in BATCHES] + [
        "amazon_target_check.json", "job_watch_rules.json", "job_watch_batches.json",
        "companies_job_watch_v2.json",
    ]
    identity = sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:24]
    if (hashes.get("job_watch_rules.json") != rules_hash or token["run_id"] != identity
            or any(not hashes.get(name) for name in required)):
        return unavailable("Identità della raccolta incompleta.")
    stamps = [token["source_generated_at"][b.upper()] for b in BATCHES]
    stamps.append(token["priority_snapshot_at"]["Amazon"])
    days = {workday(stamp) for stamp in stamps}
    if len(days) != 1:
        return unavailable("I batch appartengono a giornate operative diverse.")
    day = str(next(iter(days)))
    if workday(at) not in days:
        return unavailable(f"Raccolta fuori giornata. Ultima giornata nei dati: {day}.", day)
    if any(datetime.fromisoformat(t.replace("Z", "+00:00")) >
           datetime.fromisoformat(at.replace("Z", "+00:00")) for t in stamps):
        return unavailable("Orario di raccolta futuro.")
    if any(e.get("stage") in {"worklist", "validation", "snapshot", "metrics", "semantic_sync"}
           and e.get("category") == "BATCH_ERROR" for e in health.get("errors", [])):
        return unavailable("Proiezione o controlli di integrità incompleti.", day)

    totals = {key: 0 for key in COVERAGE_STATES}
    for batch in BATCHES:
        coverage = health["coverage"][batch.upper()]
        for key in totals:
            count = coverage[key]
            if type(count) is not int or count < 0:
                return unavailable("Conteggi di copertura non validi.", day)
            totals[key] += count
    summary = work["summary"]
    rows = work["records"]
    if not isinstance(rows, list) or len(rows) != summary["records"]:
        return unavailable("Proiezione incompleta.", day)
    if not totals["VERIFIED"] and not totals["PARTIAL"]:
        return unavailable("Nessuna fonte utilizzabile. Disponibilità delle offerte incerta.", day)

    items = []
    gaps = []
    if totals["PARTIAL"] or totals["FAILED"] or totals["NOT_CHECKED"]:
        gaps.append("copertura incompleta")
    if any(health["priority_checks"][name] != "VERIFIED" for name in ("Amazon", "Mastercard")):
        gaps.append("verifiche prioritarie incomplete")
    if summary["full_semantic_pending"] or summary["jd_unavailable"] or summary["jd_retry_deferred"]:
        gaps.append("analisi o descrizioni in sospeso")
    if health.get("errors") or work.get("tasks") or health.get("collection_status") != "COMPLETE":
        gaps.append("verifiche aperte")
    for row in rows:
        if row["action"] not in {"NEW_INTERESTING", "INTERESTED", "TO_REVIEW", "REMINDER"}:
            continue
        if row.get("user_decision") in {"APPLIED", "NOT_INTERESTED"}:
            continue
        item = display_row(row)
        if not item or not item["official_link"]:
            if "link da verificare" not in gaps:
                gaps.append("link da verificare")
        if item:
            items.append(item)
    if items:
        message = f"Posizioni da segnalare o aggiornare: {len(items)}."
    elif gaps:
        message = "Nessuna segnalazione pronta tra i risultati disponibili."
    else:
        message = "Nessuna opportunità da segnalare oggi."
    return {"mode": "DEGRADED" if gaps else "ORDINARY", "message": message,
            "source_day": day, "coverage": totals, "gaps": gaps,
            "snapshot": token, "records": items,
            "DAILY_COMPLETE": health["DAILY_COMPLETE"],
            "FULL_SEMANTIC_COMPLETE": health["FULL_SEMANTIC_COMPLETE"]}


def read_report(root, at=None):
    try:
        rules = (root / "job_watch_rules.json").read_bytes()
        raw = (root / "daily_worklist.json").read_bytes()
        health = json.loads((root / "job_watch_healthcheck.json").read_bytes())
        if not isinstance(json.loads(rules), dict):
            return unavailable("Regole non leggibili.")
        return briefing(json.loads(raw), health, sha256(rules).hexdigest(),
                        sha256(raw).hexdigest(), at or now())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return unavailable("Dati della Daily mancanti, incompleti o illeggibili.")


if __name__ == "__main__":
    print(json.dumps(read_report(Path(__file__).resolve().parent), ensure_ascii=False, indent=2))
