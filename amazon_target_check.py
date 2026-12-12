import hashlib
import json
import re
from difflib import SequenceMatcher
from datetime import datetime, timezone
from pathlib import Path

import requests
from collection_freshness import cooling_down, throttle_deadline

API = "https://www.amazon.jobs/en/search.json"
OUTPUT = Path(__file__).resolve().parent / "amazon_target_check.json"
from pipeline_state import atomic_json, record_error
HEADERS = {
    "User-Agent": "Mozilla/5.0 JobWatch/2.0",
    "Accept": "application/json,text/plain,*/*",
}

TARGETS = {
    "Milan": {"probe": "Milan", "country_codes": {"ITA", "IT"}},
    "Rome": {"probe": "Rome", "country_codes": {"ITA", "IT"}},
    "Luxembourg": {"probe": "Luxembourg", "country_codes": {"LUX", "LU"}},
    "London": {"probe": "London", "country_codes": {"GBR", "GB", "UK"}},
}

BUSINESS_CATEGORY_TERMS = (
    "buying", "planning", "instock", "business", "merchant", "finance", "accounting",
    "project", "program", "product management", "sales", "advertising", "account management",
    "supply chain", "transportation", "operations management", "customer service",
)

BUSINESS_TITLE_TERMS = (
    "marketplace consultant", "marketplace manager", "strategic account manager",
    "new accounts manager", "seller services", "vendor manager", "vendor specialist",
    "brand specialist", "brand manager", "category manager", "strategic brand",
    "product manager", "program manager", "project manager", "portfolio manager",
    "customer success", "customer solutions", "customer experience", "account manager",
    "business development", "partnership", "amazon business", "merchant", "retail",
    "buyer", "buying", "instock", "in-stock", "business analyst", "financial analyst",
    "finance", "fp&a", "strategy", "strategic", "business operations", "business planning",
    "commercial", "growth manager", "planning", "operations analyst", "supply chain",
    "capacity planning", "procurement", "economist", "chief of staff",
)

TECHNICAL_TITLE_EXCLUSIONS = (
    "software development engineer", "software engineer", "systems development engineer",
    "data engineer", "applied scientist", "research scientist", "machine learning",
    "security engineer", "network engineer", "hardware", "front end engineer",
    "quality assurance engineer", "solutions architect", " engineer", "architect",
    "scientist", "designer", "engineering manager", "maintenance", "construction",
    "realty", "tax manager", "tax analyst", "counsel", "legal", "talent acquisition",
    "recruit", "human resources", "hr business partner", "marketing", "marketer",
    "advertising", "sales account manager", "account executive", "design & innovation",
    "pathways operations manager",
)

INTERNSHIP_TERMS = ("intern", "internship", "apprentice", "apprenticeship")
OPEN_STATUSES = {"NEW", "UPDATED", "STILL_OPEN"}


def get_json(params):
    r = requests.get(API, params=params, headers=HEADERS, timeout=45)
    r.raise_for_status()
    return r.json(), r.url


def value(job, *keys):
    for key in keys:
        v = job.get(key)
        if v not in (None, "", []):
            return v
    return None


def normalized_values(job):
    v = job.get("normalized_location")
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [str(x) for x in v if x]
    return []


def country_ok(job, norm, codes):
    hay = " | ".join([
        str(job.get("country_code") or ""), str(job.get("country") or ""),
        str(norm or ""), str(job.get("location") or ""),
    ]).upper()
    return any(re.search(rf"(^|[^A-Z]){re.escape(c)}([^A-Z]|$)", hay) for c in codes)


def discover_norms(city, spec):
    data, probe_url = get_json({
        "base_query": spec["probe"], "offset": 0, "result_limit": 100, "sort": "relevant",
    })
    norms = set()
    for job in data.get("jobs", []):
        for norm in normalized_values(job):
            if city.lower() in norm.lower() and country_ok(job, norm, spec["country_codes"]):
                norms.add(norm)
    return sorted(norms), probe_url, int(data.get("hits") or 0)


def enumerate_norm(norm):
    jobs, urls = [], []
    offset, page_size, hits = 0, 100, None
    while hits is None or offset < hits:
        params = [
            ("base_query", ""), ("normalized_location[]", norm), ("offset", offset),
            ("result_limit", page_size), ("sort", "recent"),
        ]
        data, url = get_json(params)
        urls.append(url)
        page = data.get("jobs", []) or []
        jobs.extend(page)
        hits = int(data.get("hits") or len(page))
        if not page or len(page) < page_size:
            break
        offset += len(page)
        if offset > 5000:
            raise RuntimeError(f"Pagination safety limit exceeded for {norm}: hits={hits}")
    if hits is not None and len(jobs) != hits:
        raise RuntimeError(f"Amazon count mismatch for {norm}: retrieved={len(jobs)} hits={hits}")
    return jobs, hits or 0, urls


def norm_text(v):
    if isinstance(v, (list, tuple, set)):
        return " | ".join(str(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v or "")


def is_business_role(job):
    title = " ".join(str(value(job, "title") or "").casefold().split())
    category = " ".join(str(value(job, "job_category", "category") or "").casefold().split())
    business_category = " ".join(str(value(job, "business_category") or "").casefold().split())
    if any(term in title for term in INTERNSHIP_TERMS):
        return False, "internship"
    if any(term in title for term in TECHNICAL_TITLE_EXCLUSIONS):
        return False, "technical_title"
    if any(term in title for term in BUSINESS_TITLE_TERMS):
        return True, "business_title"
    hay = f"{category} | {business_category}"
    if any(term in hay for term in BUSINESS_CATEGORY_TERMS):
        return True, "business_category"
    return False, "outside_business_scope"



L68_MENTION_RE = re.compile(
    r"(?:l\.?\s*68\s*/\s*99|law\s*68\s*/\s*99|protected categor(?:y|ies)|categorie protette|categoria protetta)",
    re.I,
)
L68_PREFERRED_RE = re.compile(
    r"(?:preferably\s+intended|preferably\s+(?:for|reserved|targeted)|preferibilmente\s+(?:rivolt|destinat|riservat))",
    re.I,
)
L68_INVITED_RE = re.compile(
    r"(?:encouraged\s+to\s+apply|we\s+(?:invite|encourage).{0,40}protected categor|"
    r"si\s+invitano\s+a\s+candidarsi|invitiamo.{0,40}candid)",
    re.I,
)
L68_RESERVED_RE = re.compile(
    r"(?:reserved\s+(?:exclusively|only)|exclusively\s+(?:for|reserved)|"
    r"riservat[aoie]\s+esclusivamente|esclusivamente\s+riservat|solo\s+(?:a|agli|alle).{0,40}(?:categorie protette|l\.?\s*68))",
    re.I,
)
L68_REQUIRED_RE = re.compile(
    r"(?:must\s+(?:belong|be\s+(?:a\s+)?member)|membership.{0,30}required|"
    r"(?:registration|enrollment).{0,30}(?:l\.?\s*68|protected categor).{0,20}required|"
    r"iscrizione.{0,30}(?:l\.?\s*68|categorie protette).{0,20}richiest|"
    r"appartenenza.{0,30}(?:l\.?\s*68|categorie protette).{0,20}richiest)",
    re.I,
)


def l68_classification(job):
    title = str(value(job, "title") or "")
    description = str(value(job, "description", "job_description", "description_short", "body") or "")
    basic = str(value(job, "basic_qualifications") or "")
    pref = str(value(job, "preferred_qualifications") or "")
    combined = "\n".join((title, description, basic, pref))
    if not L68_MENTION_RE.search(combined):
        return "NO", None, None

    # Explicit must-have/reservation language outranks preference/invitation.
    if L68_MENTION_RE.search(basic):
        return "REQUIRED", "L.68/99 / protected-category membership appears in Basic Qualifications", "BASIC_QUALIFICATIONS"
    if L68_RESERVED_RE.search(combined):
        return "RESERVED", "Official JD uses reserved/exclusive protected-category wording", "DESCRIPTION"
    if L68_REQUIRED_RE.search(combined):
        return "REQUIRED", "Official JD uses explicit required/must-have protected-category wording", "DESCRIPTION"
    if L68_PREFERRED_RE.search(description) or L68_PREFERRED_RE.search(pref):
        return "PREFERRED", "Official JD states that the position is preferably intended/preferred for protected-category candidates", "DESCRIPTION"
    if L68_INVITED_RE.search(description) or L68_INVITED_RE.search(pref):
        return "INVITED", "Official JD invites/encourages protected-category candidates without making membership a requirement", "DESCRIPTION"

    # A protected-category phrase in the title alone is deliberately ambiguous,
    # never REQUIRED by inference.
    return "AMBIGUOUS", "Protected-category wording detected but requirement level is not explicit in the fields exposed by the inventory API", "TITLE_OR_DESCRIPTION"


def ordinary_title(title):
    t = str(title or "")
    t = re.sub(
        r"\s*[-–—,:]?\s*(?:protected\s+categories?|categorie\s+protette|categoria\s+protetta)"
        r"(?:\s*\([^)]*(?:68\s*/\s*99|68/99)[^)]*\))?.*$",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+", " ", t).strip(" -–—,:")
    return t.casefold()


def twin_similarity(protected, ordinary):
    if ordinary_title(protected.get("title")) != ordinary_title(ordinary.get("title")):
        return 0.0
    if protected.get("target_city") != ordinary.get("target_city"):
        return 0.0
    basic_a = re.sub(r"\s+", " ", str(protected.get("basic_qualifications") or "")).casefold()
    basic_b = re.sub(r"\s+", " ", str(ordinary.get("basic_qualifications") or "")).casefold()
    pref_a = re.sub(r"\s+", " ", str(protected.get("preferred_qualifications") or "")).casefold()
    pref_b = re.sub(r"\s+", " ", str(ordinary.get("preferred_qualifications") or "")).casefold()
    basic_score = SequenceMatcher(None, basic_a, basic_b).ratio() if basic_a and basic_b else 0.0
    pref_score = SequenceMatcher(None, pref_a, pref_b).ratio() if pref_a and pref_b else 0.0
    # Exact normalized title + city carries most of the signal; qualifications
    # disambiguate parallel requisitions and protect against false twins.
    return round(0.60 + 0.25 * basic_score + 0.15 * pref_score, 4)


def link_ordinary_twins(items):
    ordinary = [x for x in items if x.get("l68_status") == "NO"]
    for protected in items:
        if protected.get("l68_status") == "NO":
            protected.update({
                "ordinary_twin_found": False,
                "ordinary_twin_job_id": None,
                "ordinary_twin_url": None,
                "ordinary_twin_similarity": None,
            })
            continue
        candidates = []
        for item in ordinary:
            score = twin_similarity(protected, item)
            if score >= 0.80:
                candidates.append((score, item))
        if not candidates:
            protected.update({
                "ordinary_twin_found": False,
                "ordinary_twin_job_id": None,
                "ordinary_twin_url": None,
                "ordinary_twin_similarity": None,
            })
            continue
        score, twin = max(candidates, key=lambda pair: pair[0])
        protected.update({
            "ordinary_twin_found": True,
            "ordinary_twin_job_id": twin.get("job_id"),
            "ordinary_twin_url": twin.get("apply_url"),
            "ordinary_twin_similarity": score,
        })
        existing_score = twin.get("protected_twin_similarity") or 0.0
        if score >= existing_score:
            twin.update({
                "protected_twin_found": True,
                "protected_twin_job_id": protected.get("job_id"),
                "protected_twin_url": protected.get("apply_url"),
                "protected_twin_similarity": score,
            })


def years_mentions(text):
    text = re.sub(r"(?i)(\d{1,2})\s*(?:-|–|—|to)\s*(\d{1,2})\s*(?:years?|yrs?)", r"\1 years", text or "")
    vals = []
    for m in re.finditer(r"(?i)(?<![\d\-–—])(\d{1,2})\s*\+?\s*(?:years?|yrs?)", text):
        n = int(m.group(1))
        if 0 < n < 30:
            vals.append(n)
    return sorted(set(vals))


def experience_bucket(job):
    raw = value(job, "industry_experience", "experience", "experience_level")
    return norm_text(raw) or None


def experience_decision(job):
    basic = str(value(job, "basic_qualifications") or "")
    pref = str(value(job, "preferred_qualifications") or "")
    required = years_mentions(basic)
    preferred = years_mentions(pref)
    required_min = min(required) if required else None
    bucket = experience_bucket(job)
    bucket_l = (bucket or "").casefold()
    if required and all(x > 5 for x in required):
        status = "OUT"
        reason = f"all numeric Basic Qualifications experience requirements exceed 5 years: {required}"
    elif required and any(x > 5 for x in required) and any(x <= 5 for x in required):
        status = "REVIEW"
        reason = (
            f"mixed numeric Basic Qualifications experience mentions {required}; "
            "full-JD semantic review required to determine AND/OR/alternative requirement logic"
        )
    elif required:
        status = "TARGET"
        reason = f"numeric Basic Qualifications experience requirements are within 0-5 years: {required}"
    elif any(x in bucket_l for x in ("seven_plus", "7+", "7 plus", "7 or more")):
        status = "OUT"
        reason = "Amazon industry-experience bucket is 7+ years"
    elif bucket:
        status = "REVIEW"
        reason = f"no numeric minimum in basic qualifications; Amazon bucket={bucket}"
    else:
        status = "REVIEW"
        reason = "no numeric minimum exposed in basic qualifications"
    return required, preferred, required_min, bucket, status, reason


def job_id(job):
    # Prefer the numeric public requisition embedded in /jobs/<id>/ because
    # search.json's opaque `id` UUID is not a stable vacancy identity.
    path = str(value(job, "job_path", "url") or "")
    m = re.search(r"/jobs/(\d+)(?:/|$)", path, re.I)
    if m:
        return m.group(1)
    return str(value(job, "id_icims", "job_id", "requisition_id", "id") or path or "")


def canonical_url(job):
    path = value(job, "job_path", "url")
    if not path:
        return None
    path = str(path)
    return path if path.startswith("http") else "https://www.amazon.jobs" + path


def role_family(title):
    t = str(title or "").casefold()
    if any(x in t for x in ("marketplace consultant", "marketplace manager", "seller services", "strategic account manager", "new accounts manager")):
        return "Marketplace / Seller Services / Strategic Accounts"
    if any(x in t for x in ("vendor", "category", "brand", "retail", "buyer", "buying", "instock", "in-stock")):
        return "Retail / Vendor / Category / Brand"
    if any(x in t for x in ("product manager", "program manager", "project manager", "portfolio manager")):
        return "Product / Program / Project"
    if any(x in t for x in ("customer", "account manager", "business development", "partnership", "amazon business", "merchant", "growth manager")):
        return "Customer / Account / Business Development"
    if any(x in t for x in ("finance", "financial", "fp&a", "economist")):
        return "Finance / Economics"
    if any(x in t for x in ("strategy", "strategic", "business operations", "business planning", "business analyst", "commercial")):
        return "Strategy / Business / Commercial"
    if any(x in t for x in ("supply chain", "operations", "planning", "procurement")):
        return "Operations / Supply Chain / Planning"
    return "Other Business"


def compact_job(job, city, norm, scope_reason):
    basic = str(value(job, "basic_qualifications") or "")
    pref = str(value(job, "preferred_qualifications") or "")
    required, preferred, required_min, bucket, exp_status, exp_reason = experience_decision(job)
    l68_status, l68_evidence, l68_location = l68_classification(job)
    return {
        "job_id": job_id(job),
        "title": value(job, "title"),
        "role_family": role_family(value(job, "title")),
        "business_scope_reason": scope_reason,
        "location": value(job, "location") or norm,
        "target_city": city,
        "normalized_location": norm,
        "company": value(job, "company_name", "company"),
        "job_category": value(job, "job_category", "category"),
        "business_category": value(job, "business_category"),
        "industry_experience": bucket,
        "posted_date": value(job, "posted_date", "posted_at", "updated_time"),
        "apply_url": canonical_url(job),
        "required_years_mentions": required,
        "preferred_years_mentions": preferred,
        "required_min_years": required_min,
        "experience_status": exp_status,
        "experience_reason": exp_reason,
        "basic_qualifications": basic,
        "preferred_qualifications": pref,
        "description": str(value(job, "description", "job_description", "description_short", "body") or ""),
        "l68_status": l68_status,
        "l68_evidence": l68_evidence,
        "l68_requirement_location": l68_location,
        "ordinary_twin_found": False,
        "ordinary_twin_job_id": None,
        "ordinary_twin_url": None,
        "ordinary_twin_similarity": None,
        "protected_twin_found": False,
        "protected_twin_job_id": None,
        "protected_twin_url": None,
        "protected_twin_similarity": None,
    }


def fingerprint(job):
    # Preserve historical fingerprints for ordinary vacancies so adding the
    # L.68/99 feature does not mark the entire Amazon inventory UPDATED once.
    keys = (
        "title", "role_family", "location", "target_city", "company", "job_category", "business_category",
        "industry_experience", "posted_date", "apply_url", "required_years_mentions", "preferred_years_mentions",
        "required_min_years", "experience_status", "basic_qualifications", "preferred_qualifications",
    )
    payload = {k: job.get(k) for k in keys}
    if job.get("l68_status") and job.get("l68_status") != "NO":
        payload.update({
            "l68_status": job.get("l68_status"),
            "l68_evidence": job.get("l68_evidence"),
            "l68_requirement_location": job.get("l68_requirement_location"),
            "ordinary_twin_found": job.get("ordinary_twin_found"),
            "ordinary_twin_job_id": job.get("ordinary_twin_job_id"),
            "ordinary_twin_url": job.get("ordinary_twin_url"),
            "ordinary_twin_similarity": job.get("ordinary_twin_similarity"),
        })
    if job.get("protected_twin_found"):
        payload.update({
            "protected_twin_found": True,
            "protected_twin_job_id": job.get("protected_twin_job_id"),
            "protected_twin_url": job.get("protected_twin_url"),
            "protected_twin_similarity": job.get("protected_twin_similarity"),
        })
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def load_previous():
    if not OUTPUT.exists():
        return {}
    try:
        old = json.loads(OUTPUT.read_text(encoding="utf-8"))
        return {str(j.get("job_id")): j for j in old.get("target_jobs", []) if j.get("job_id")}
    except Exception:
        return {}


def strip_full_jds(result):
    from job_memory import JD_FIELDS
    for section in ('target_jobs','excluded_business_jobs','excluded_nonbusiness_jobs'):
        for row in result.get(section, []):
            for field in JD_FIELDS: row.pop(field, None)
    return result


def main(only=None):
    previous = load_previous()
    prior = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    if only is not None and (not only or not set(only) <= TARGETS.keys()):
        raise ValueError('Invalid Amazon recovery scope')
    result = {
        "version": "2.0",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "source": "Amazon Jobs public /en/search.json API",
        "scope": ["Milan", "Rome", "Luxembourg", "London"],
        "experience_policy": "Business roles are included when Basic Qualifications do not explicitly require >5 years. Unknown numeric requirements are retained for manual review to avoid false negatives. Amazon's 4-6 years bucket is therefore reviewed from the JD rather than excluded wholesale.",
        "global_coverage": "NOT_CHECKED",
        "global_coverage_reason": "All official Amazon Jobs inventory is exhausted for Milan, Rome, Luxembourg and London, but worldwide inventory is intentionally not certified.",
        "locations": {}, "target_jobs": [], "excluded_business_jobs": [], "excluded_nonbusiness_jobs": [],
    }

    current_by_id = {}
    excluded_by_id = {}
    nonbusiness_by_id = {}
    all_open_ids = set()
    for city, spec in TARGETS.items():
        if only is not None and city not in only:
            result['locations'][city] = prior.get('locations', {}).get(city, {'coverage': 'NOT_CHECKED'})
            continue
        prior_city = prior.get('locations', {}).get(city, {})
        if cooling_down(prior_city, result['checked_at']):
            result['locations'][city] = prior_city
            continue
        city_jobs = []
        try:
            norms, probe_url, probe_hits = discover_norms(city, spec)
            city_jobs, total_inventory, search_urls = [], 0, []
            seen_city = set()
            for norm in norms:
                jobs, hits, urls = enumerate_norm(norm)
                total_inventory += hits
                search_urls.extend(urls)
                for job in jobs:
                    jid = job_id(job)
                    if not jid or jid in seen_city:
                        continue
                    seen_city.add(jid)
                    all_open_ids.add(jid)
                    city_jobs.append((job, norm))

            business_count = target_count = excluded_exp_count = 0
            for job, norm in city_jobs:
                in_scope, scope_reason = is_business_role(job)
                if not in_scope:
                    item = compact_job(job, city, norm, scope_reason)
                    item["fingerprint"] = fingerprint(item)
                    nonbusiness_by_id.setdefault(item["job_id"], item)
                    continue
                business_count += 1
                item = compact_job(job, city, norm, scope_reason)
                item["fingerprint"] = fingerprint(item)
                if item["experience_status"] == "OUT":
                    excluded_exp_count += 1
                    excluded_by_id[item["job_id"]] = item
                    continue
                old = previous.get(item["job_id"])
                if old is None:
                    item["status"] = "NEW"
                elif old.get("fingerprint") and old.get("fingerprint") != item["fingerprint"]:
                    item["status"] = "UPDATED"
                else:
                    item["status"] = "STILL_OPEN"
                current_by_id.setdefault(item["job_id"], item)
                target_count += 1

            result["locations"][city] = {
                "coverage": "VERIFIED",
                "last_attempt_at": result['checked_at'],
                "last_verified_at": result['checked_at'],
                "normalized_locations": norms,
                "probe_hits": probe_hits,
                "inventory_count": len(city_jobs),
                "api_reported_hits_sum": total_inventory,
                "business_jobs_count": business_count,
                "target_or_review_jobs_count": target_count,
                "excluded_explicit_gt5_count": excluded_exp_count,
                "probe_url": probe_url,
                "search_urls": search_urls,
            }
        except Exception as exc:
            record_error('SOURCE_ERROR','amazon','CITY_INVENTORY_FAILED',exc,root=OUTPUT.parent,company='Amazon',city=city)
            result['locations'][city] = {'coverage':'PARTIAL' if city_jobs else 'FAILED','reason':str(exc),'inventory_count':len(city_jobs) if city_jobs else None,'api_reported_hits_sum':None}
            old_city = prior.get('locations', {}).get(city, {})
            last_verified = old_city.get('last_verified_at')
            if not last_verified and old_city.get('coverage') == 'VERIFIED':
                last_verified = prior.get('checked_at')
            result['locations'][city].update(
                last_attempt_at=result['checked_at'], last_verified_at=last_verified,
                retry_after_at=throttle_deadline(exc, result['checked_at']),
            )
            for raw,norm in city_jobs:
                try:
                    item = compact_job(raw,city,norm,is_business_role(raw)[1])
                    item['fingerprint'] = fingerprint(item)
                    if is_business_role(raw)[0] and item['experience_status'] != 'OUT':
                        old = previous.get(item['job_id'])
                        item['status'] = 'NEW' if old is None else 'UPDATED' if old.get('fingerprint') != item['fingerprint'] else 'STILL_OPEN'
                        current_by_id.setdefault(item['job_id'],item)
                except Exception as record_exc:
                    record_error('LOCAL_RECORD_ERROR','amazon','INVALID_AMAZON_RECORD',record_exc,root=OUTPUT.parent,company='Amazon',job_key='Amazon::'+str(job_id(raw)))

    city_rank = {"Milan": 0, "Rome": 1, "Luxembourg": 2, "London": 3}
    deduped = {}
    for item in current_by_id.values():
        jid = item["job_id"]
        prev_item = deduped.get(jid)
        if prev_item is None or city_rank.get(item["target_city"], 99) < city_rank.get(prev_item["target_city"], 99):
            deduped[jid] = item
    current_by_id = deduped

    # Link protected-category requisitions to substantially equivalent
    # ordinary requisitions before final status/fingerprint reconciliation.
    all_business_items = list(current_by_id.values()) + list(excluded_by_id.values())
    link_ordinary_twins(all_business_items)
    for item in all_business_items:
        item["fingerprint"] = fingerprint(item)

    # Reconcile status after twin linkage because the twin relationship is part
    # of the semantic freshness signal.
    for jid, item in current_by_id.items():
        old = previous.get(jid)
        if old is None:
            item["status"] = "NEW"
        elif old.get("fingerprint") and old.get("fingerprint") != item.get("fingerprint"):
            item["status"] = "UPDATED"
        else:
            item["status"] = "STILL_OPEN"

    if only is not None:
        # Stored rows have already been compacted. Recomputing their fingerprints
        # or statuses would invalidate decisions for cities we did not query.
        result['checked_at'] = prior['checked_at']
        for section, rows in (('target_jobs', current_by_id),
                              ('excluded_business_jobs', excluded_by_id),
                              ('excluded_nonbusiness_jobs', nonbusiness_by_id)):
            for item in prior.get(section, []):
                if item.get('target_city') not in only and item['job_id'] not in all_open_ids:
                    rows[item['job_id']] = item

    result["target_jobs"] = list(current_by_id.values())
    result["excluded_business_jobs"] = list(excluded_by_id.values())
    result["excluded_nonbusiness_jobs"] = list(nonbusiness_by_id.values())

    for jid, old in previous.items():
        if jid not in current_by_id and jid not in all_open_ids:
            closed = dict(old)
            closed["status"] = "CLOSED" if old.get("status") == "CLOSED" or all(r.get("coverage") == "VERIFIED" for r in result["locations"].values()) else "UNKNOWN"
            result["target_jobs"].append(closed)

    result["target_jobs"].sort(key=lambda x: (city_rank.get(x.get("target_city"), 99), x.get("status") or "", (x.get("title") or "").casefold(), x.get("job_id") or ""))
    result["excluded_business_jobs"].sort(key=lambda x: (city_rank.get(x.get("target_city"), 99), (x.get("title") or "").casefold(), x.get("job_id") or ""))
    result["excluded_nonbusiness_jobs"].sort(key=lambda x: (city_rank.get(x.get("target_city"), 99), (x.get("title") or "").casefold(), x.get("job_id") or ""))
    active = [x for x in result["target_jobs"] if x.get("status") in OPEN_STATUSES]
    result["summary"] = {
        "target_jobs_open": len(active),
        "TARGET_explicit_le5": sum(x.get("status") in OPEN_STATUSES and x.get("experience_status") == "TARGET" for x in result["target_jobs"]),
        "REVIEW_no_numeric_minimum": sum(x.get("status") in OPEN_STATUSES and x.get("experience_status") == "REVIEW" for x in result["target_jobs"]),
        "excluded_explicit_gt5": len(result["excluded_business_jobs"]),
        "NEW": sum(x.get("status") == "NEW" for x in result["target_jobs"]),
        "UPDATED": sum(x.get("status") == "UPDATED" for x in result["target_jobs"]),
        "STILL_OPEN": sum(x.get("status") == "STILL_OPEN" for x in result["target_jobs"]),
        "CLOSED": sum(x.get("status") == "CLOSED" for x in result["target_jobs"]),
        "Milan": sum(x.get("target_city") == "Milan" and x.get("status") in OPEN_STATUSES for x in result["target_jobs"]),
        "Rome": sum(x.get("target_city") == "Rome" and x.get("status") in OPEN_STATUSES for x in result["target_jobs"]),
        "Luxembourg": sum(x.get("target_city") == "Luxembourg" and x.get("status") in OPEN_STATUSES for x in result["target_jobs"]),
        "London": sum(x.get("target_city") == "London" and x.get("status") in OPEN_STATUSES for x in result["target_jobs"]),
        "L68_PREFERRED": sum(x.get("status") in OPEN_STATUSES and x.get("l68_status") == "PREFERRED" for x in result["target_jobs"]),
        "L68_REQUIRED": sum(x.get("status") in OPEN_STATUSES and x.get("l68_status") == "REQUIRED" for x in result["target_jobs"]),
        "L68_RESERVED": sum(x.get("status") in OPEN_STATUSES and x.get("l68_status") == "RESERVED" for x in result["target_jobs"]),
        "L68_INVITED": sum(x.get("status") in OPEN_STATUSES and x.get("l68_status") == "INVITED" for x in result["target_jobs"]),
        "L68_AMBIGUOUS": sum(x.get("status") in OPEN_STATUSES and x.get("l68_status") == "AMBIGUOUS" for x in result["target_jobs"]),
    }

    strip_full_jds(result)
    atomic_json(OUTPUT,result)
    print("AMAZON", json.dumps(result["summary"], ensure_ascii=False))
    for x in result["target_jobs"]:
        if x.get("status") in {"NEW", "UPDATED", "CLOSED"}:
            print(f"  {x.get('status')} | {x.get('target_city')} | {x.get('experience_status')} | L68={x.get('l68_status')} | {x.get('title')} | {x.get('apply_url')}")


if __name__ == "__main__":
    main()
