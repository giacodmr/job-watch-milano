#!/usr/bin/env python3
from __future__ import annotations

import json
import re
from harden_job_watch_state import semantic_decision_valid, queue_row, queue_sort_key
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BATCHES = ("jw1", "jw2", "jw3", "jw4")
OPEN_STATUSES = {"NEW", "STILL_OPEN", "UPDATED"}

# Exact operational titles only. Extra qualifications or mixed roles require review.
HANDS_ON_TITLE = re.compile(
    r"(?:data cent(?:er|re) engineering operations (?:senior )?technician(?: - aws owned dc, dceo)?|"
    r"critical facilities technician(?:, data cent(?:er|re) engineering operations \(dceo\))?|"
    r"data cent(?:er|re) technician(?:, dcc communities)?|"
    r"reliability maintenance engineering technician(?:, amzl)?|"
    r"warehouse (?:operative|associate)|magazziniere|addetto al magazzino|"
    r"manutentore (?:elettrico|meccanico)|maintenance (?:electrician|mechanic))",
    re.I,
)


def hands_on_role(job, decision, user):
    if user or decision or not HANDS_ON_TITLE.fullmatch(str(job.get("title") or "").strip()):
        return False
    return (not job.get("l68_evidence_hint") and not job.get("l68_requirement_location_hint")
            and all(job.get(field) in (None, "", "NO") for field in ("l68_status", "l68_status_hint")))

# Conservative, unambiguous title-only exclusions. Queue-noise policy refreshed 2026-10-01. There is deliberately no
# positive-title whitelist and no Manager/Senior/Lead exclusion.
HARD_EXCLUSION_RULES = (
    ("internship", re.compile(r"\b(?:intern|internship|stage|tirocinio)\b", re.I)),
    ("m_and_a_title_user_exclusion", re.compile(r"\bM\s*(?:&|&amp;)\s*A\b", re.I)),
    # Narrow job-family exclusions vetted against the 2026-10-01 historical queue.
    # No generic Manager/Senior/Director, Sales, Engineering or BD keyword rule.
    # Priority Amazon/Mastercard and L.68/99 postings still require JD review,
    # except the separately authorized global M&A title exclusion above.
    ("specialist_tax", re.compile(r"\b(?:tax|vat)\b", re.I)),
    ("specialist_legal", re.compile(r"\b(?:legal\s+(?:specialist|consultant|advisor)|commercial legal|legal public sector|paralegal)\b", re.I)),
    ("technical_engineering_narrow", re.compile(
        r"\b(?:ai|python|web|forward deployed|integration|implementation|solutions?|applications support|"
        r"electrical design|civil marine|packaging r&d|mlops|growth|account risk|project|product design|"
        r"ai specification|ai-enabled threat defense|senior android|senior ios|senior software java)\s+"
        r"(?:(?:\w+|&)\s+){0,3}(?:engineer|engineering)\b|"
        r"\b(?:engineering (?:lead|manager|director)|lead analytics engineer|analytics engineering|"
        r"global ai engineering|ai scientist|machine learning engineer|"
        r"project hse (?:manager|coordinator)|corporate safety manager)\b", re.I,
    )),
    ("technical_architecture_narrow", re.compile(
        r"\b(?:application|cloud|it|erp ecosystem|data\s*&\s*ai|security|enterprise\s*&\s*it|"
        r"solutions?|technical)\s+architect\b|\b(?:senior network architect|architecture lead)\b", re.I,
    )),
    ("pure_content_creative_narrow", re.compile(
        r"\b(?:content marketing|seo content|content specialist|content designer|content editor|"
        r"brand marketing designer|creative strategy\s*&\s*integrated campaigns|"
        r"media, channels\s*&\s*content|senior designer offices|staff content designer)\b", re.I,
    )),
    ("frontline_warehouse_store_narrow", re.compile(
        r"\b(?:cold.chain warehouse manager|warehouse manager hazardous goods|device maintenance|"
        r"facilities\s*&\s*maintenance manager|in[- ]store\s+(?:crm|high.end|training)\s+manager|"
        r"deputy store director|in store artisan|in store trainer|store training manager)\b", re.I,
    )),
    ("hr_administration_narrow", re.compile(r"\b(?:benefits program manager|hr director|hr administrator)\b", re.I)),
    ("pure_sales_narrow", re.compile(
        r"\b(?:sales development representative|manager, sales development|head of payout sales|"
        r"director, sales|senior sales manager|financial institution financing sales|"
        r"electronic investment solutions sales|sales\s*-\s*derivatives|"
        r"services sales solution director)\b", re.I,
    )),
    ("generic_non_vacancy", re.compile(
        r"\b(?:candidatura spontanea|talent pool|general application|non trovi posizioni aperte)\b", re.I,
    )),
    # Additional explicitly out-of-scope title families from reviewed open backlog.
    ("admin_clerical_narrow", re.compile(
        r"\b(?:executive assistant|administrative senior professional|pa & internal engagement assistant|"
        r"share plans administrator|mortgage administrator|sales and service administrator|"
        r"speculative applications - mortgage administrator|addetto/a inserimento dati|"
        r"contabilit[aà] fornitori)\b", re.I,
    )),
    ("frontline_store_narrow", re.compile(
        r"\b(?:caf[eè] team member|tecnico audioprotesista|stock manager|responsabile vendite/athlete|"
        r"responsabile vendite\s*-|athlete nike|ma[iî]tre|skincare specialist|"
        r"digital client service advisor)\b", re.I,
    )),
    ("clinical_narrow", re.compile(
        r"\b(?:clinical quality manager|statistical programming|health improvement coordinator|"
        r"infermiere|dermatology nurses|isf specialist|product specialist biosurgery|"
        r"clinical outcome assessment)\b", re.I,
    )),
    ("technical_speciality_narrow", re.compile(
        r"\b(?:specialista ingegneria civile|responsabile topografia|specialista progettazione impianti|"
        r"it infrastructure service manager|signal processing manager|technical leader|"
        r"senior techops|systems integrator)\b", re.I,
    )),
    ("specialist_trading_narrow", re.compile(
        r"\b(?:fx options trader|bond trader|ficc sales vice president)\b", re.I,
    )),
    ("hr_business_partner_narrow", re.compile(
        r"\b(?:hrbp|jdl-hrbp|jdl hrbp|total rewards\s*&\s*mobility policies)\b", re.I,
    )),
    ("generic_or_translator_narrow", re.compile(
        r"\b(?:we.re always on the lookout|freelance translators|freelance-\s*translators|"
        r"freelance\s*translators)\b", re.I,
    )),
    ("field_maintenance_dispatch_narrow", re.compile(
        r"\b(?:delivery station supervisor|gas dispatcher|addetto/a alla manutenzione elettrica|"
        r"assistente alla manutenzione idraulica|manutentore idraulico)\b", re.I,
    )),
    ("internship", re.compile(r"\b(intern|internship|stage|apprentice|apprenticeship)\b|(?<=_)internship(?=_)", re.I)),
    ("software_engineering", re.compile(r"\b(software|backend|frontend|front-end|full[ -]?stack|mobile|platform|systems?)\s+(engineer|developer)\b|\bdeveloper\b", re.I)),
    ("technical_engineering", re.compile(r"\b(data engineer|machine learning engineer|ml engineer|security engineer|network engineer|cloud engineer|devops|site reliability engineer|solutions architect|solution architect|enterprise architect|data architect)\b", re.I)),
    ("data_science", re.compile(r"\b(data scientist|applied scientist|research scientist|machine learning scientist)\b", re.I)),
    ("hr_recruiting", re.compile(r"\b(recruiter|recruiting|talent acquisition|human resources|people partner|hr business partner)\b", re.I)),
    ("legal", re.compile(r"\b(counsel|lawyer|legal counsel|legal advisor|attorney)\b", re.I)),
    ("pure_sales", re.compile(r"\b(account executive|sales representative|sales executive|sales account|inside sales|field sales|telesales)\b", re.I)),
    ("insurance_technical", re.compile(r"\b(underwriter|underwriting|claims|actuarial|actuary)\b", re.I)),
    # Front-line retail/hospitality roles are unambiguously outside the user's
    # Business/Strategy/Finance target. Keep this list concrete: do not infer
    # seniority or exclude generic Manager titles.
    ("frontline_retail_hospitality", re.compile(
        r"\b(client advisor|sales advisor|fashion advisor|beauty advisor|sales assistant|"
        r"stockist|stock keeper|tailor|bartender|barman|cameriere|chef de rang|chef de partie|"
        r"hostess|hospitality assistant|hospitality host|makeup artist|"
        r"fragrance (?:consultant|specialist|expert)|barista|waiter|waitress)\b",
        re.I,
    )),
    # Hands-on trade/maintenance titles that cannot plausibly meet the target
    # profile. Generic Project/Operations/Manager wording is intentionally not
    # included.
    ("field_trade_maintenance", re.compile(
        r"\b(giuntista|cable jointer|cable jointing helper|motorista|manutentore|"
        r"maintenance electrician|maintenance mechanic|field service technician)\b",
        re.I,
    )),
    # Clinical/scientific delivery roles are outside the business target even
    # when they contain Analyst/Manager wording.
    ("clinical_scientific", re.compile(
        r"\b(clinical research associate|clinical science associate|medical scientific liaison|"
        r"\bmsl\b|biostatistic(?:ian|s)?|statistical programmer|translational medicine|"
        r"research associate(?:\s+i{1,3})?|medical affairs manager|medical manager|medical head)\b",
        re.I,
    )),
    ("creative_design", re.compile(
        r"\b(product|ux|ui|visual|fashion|graphic)\s+(?:senior\s+)?designer\b",
        re.I,
    )),
    ("frontline_retail_hospitality", re.compile(
        r"\b(sales associate|store associate|retail associate|shop assistant|store advisor|beauty consultant|"
        r"beauty therapist|beautician|cashier|store cashier|floor manager|store manager|assistant store manager|"
        r"restaurant manager|restaurant supervisor|front office agent|receptionist|concierge)\b", re.I,
    )),
    ("clinical_scientific", re.compile(
        r"\b(informatore scientifico|pharmacist|pharmacy advisor|nurse|nursing|physician|doctor|clinical coding|"
        r"clinical coder|clinical auditor|clinical trial|clinical operations|clinical development|clinical safety|"
        r"drug safety|pharmacovigilance|medical science|health technology assessment|hta|health economist)\b", re.I,
    )),
    ("creative_content", re.compile(
        r"\b(copywriter|art director|creative strategist|creative director|content creator|graphic artist|"
        r"visual merchandis(?:er|ing)|stylist|styling)\b", re.I,
    )),
    ("facilities_property", re.compile(
        r"\b(facilities manager|facility manager|workplace service|workplace services|building manager|property maintenance)\b", re.I,
    )),
    ("technical_it_specialist", re.compile(
        r"\b(cybersecurity|cyber security|security architect|cloudops|cloud ops|sre expert|penetration testing|"
        r"red team|technical specialist|it support|service desk|network specialist|infrastructure engineer)\b", re.I,
    )),
    ("accounting_payroll", re.compile(
        r"\b(accountant|accounting specialist|accounts payable|accounts receivable|payroll specialist|general ledger specialist|"
        r"tax compliance specialist|tax accountant|bookkeeper)\b", re.I,
    )),
    ("customer_service_frontline", re.compile(
        r"\b(customer care representative|customer service associate|customer service representative|assistenza clienti|"
        r"welcomist|stock assistant|stock supervisor|showroom dresser|catering supervisor)\b", re.I,
    )),
    ("pure_marketing_communications", re.compile(
        r"\b(brand ambassador|paid media expert|performance marketing|content marketing specialist|corporate communications|"
        r"brand ambassador assistant|paid media specialist)\b", re.I,
    )),
)

# Marketing/CRM words are not sufficient for a hard exclusion when the title itself
# also signals a broader strategy, analytics, commercial-planning or transformation role.
MARKETING_CRM_REVIEW_EXCEPTIONS = re.compile(
    r"\b(trade marketing|shopper marketing|marketing strategy|category(?: management| development)?|"
    r"commercial excellence|commercial strategy|revenue growth management|net revenue management|"
    r"revenue management|pricing|monetization|sales strategy|sales operations|commercial operations|"
    r"business insights?|customer insights?|business planning|commercial planning|strategy|strategic|"
    r"marketplace|seller|e-?commerce|go[- ]to[- ]market|route[- ]to[- ]market|\bgtm\b|\brtm\b|"
    r"business excellence|business integration|customer strategy|transformation)\b",
    re.I,
)

SEMANTIC_FIELDS = (
    "decision",
    "material_change",
    "reason",
    "fit_score",
    "experience_required",
    "mandatory_years_experience",
    "preferred_years_experience",
    "mandatory_vs_preferred_requirements",
    "people_management_required",
    "direct_reports_or_team_lead_scope",
    "individual_contributor_possible",
    "decision_scope_and_ownership",
    "budget_or_p_and_l_ownership",
    "domain_experience_required",
    "education_or_certifications_required",
    "role_level_assessment",
    "seniority_evidence",
    "final_experience_status",
    "l68_status",
    "l68_evidence",
    "l68_requirement_location",
    "ordinary_twin_found",
    "ordinary_twin_job_id",
    "ordinary_twin_url",
    "ordinary_twin_similarity",
    "protected_twin_found",
    "protected_twin_job_id",
    "protected_twin_url",
    "protected_twin_similarity",
    "salary",
    "salary_source",
    "reportable",
    "rationale",
    "analyzed_at",
)


def hard_exclusion_reason(title: str | None) -> str | None:
    value = str(title or "")
    for reason, pattern in HARD_EXCLUSION_RULES:
        if pattern.search(value):
            # Customer-facing solution/pre-sales engineers can be consultative
            # business roles (rather than pure software engineering). Review
            # the full JD instead of title-excluding this ambiguous family.
            if reason == "technical_engineering_narrow" and re.search(
                r"\b(?:solutions?\s+engineer(?:ing)?|growth engineer|implementation engineer)\b",
                value, re.I,
            ):
                continue
            if reason == "marketing_crm" and MARKETING_CRM_REVIEW_EXCEPTIONS.search(value):
                # Route the role to semantic JD review instead of closing it from title only.
                continue
            return reason
    return None


def salary_below_floor(evidence: dict) -> bool:
    maximum = evidence.get("fixed_base_max_eur")
    return bool(isinstance(maximum, (int, float)) and not isinstance(maximum, bool)
                and 0 < maximum < 33000 and evidence.get("fixed_base_source_url")
                and evidence.get("fixed_base_documented") is True)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def write_json(path: Path, obj) -> None:
    from pipeline_state import stable_dump
    stable_dump(path.name,obj,path.parent)


def job_key(company: str, source_id) -> str:
    return f"{company}::{source_id}"


def canonical_key(url: str | None) -> str | None:
    if not url:
        return None
    return str(url).split("#", 1)[0].rstrip("/").casefold()


def threshold_for(location: str | None, root=None) -> int:
    from location_policy import geographies
    config = read_json((root or ROOT) / 'job_watch_rules.json', {}).get('reporting_thresholds_by_geography', {})
    city = next((c for c in ('Milan', 'Rome', 'Luxembourg', 'London') if c in geographies(location)), 'Milan')
    return config.get(city, 80 if city in {'London','Luxembourg'} else 70)


def decision_valid(
    decision: dict,
    fingerprint: str | None,
    *,
    title: str | None = None,
    priority_company: bool = False,
) -> bool:
    return semantic_decision_valid(decision, {"fingerprint": fingerprint, "title": title,
                                              "priority_company": priority_company})[0]


def add_standard_jobs(current: dict, root=None):
    current_all = {}
    current_open = {}
    url_to_key = {}
    for company in current.get("companies", []):
        company_name = company.get("company")
        if company_name == "ION Group":
            continue
        for job in company.get("jobs", []):
            if not isinstance(job,dict) or not company_name or job.get("source_id") is None:
                continue
            from location_policy import allowed
            if not allowed(company_name, job.get('location'), root or ROOT) and not (job.get('status') == 'UNKNOWN' and not job.get('location')): continue
            key = job_key(company_name, job.get("source_id"))
            item = dict(job)
            item["_company_name"] = company_name
            current_all[key] = item
            ckey = canonical_key(job.get("canonical_url") or job.get("url") or job.get("apply_url"))
            is_open = job.get("status") in OPEN_STATUSES
            # Historical CLOSED rows can share the exact URL with the current
            # stable-ID vacancy (notably after the Amazon UUID migration).
            # Never let a closed key shadow an open key in canonical matching.
            if ckey and (ckey not in url_to_key or is_open):
                url_to_key[ckey] = key
            if is_open:
                current_open[key] = item
    return current_all, current_open, url_to_key


def overlay_amazon_priority(batch: str, current_all: dict, current_open: dict, url_to_key: dict):
    if batch != "jw2":
        return
    source = read_json(ROOT / "amazon_target_check.json", {})
    for raw in source.get("target_jobs", []):
        if not isinstance(raw,dict): continue
        from location_policy import allowed
        if not allowed('Amazon', raw.get('location') or raw.get('normalized_location') or raw.get('target_city'), ROOT): continue
        unknown = raw.get('status') == 'UNKNOWN'
        if raw.get("status") not in OPEN_STATUSES and not unknown:
            continue
        canonical = raw.get("apply_url")
        ckey = canonical_key(canonical)
        key = url_to_key.get(ckey) if ckey else None

        # Bridge historical UUID-based target-check rows to the stable public
        # Amazon requisition ID used by collector.py.
        stable_sid = None
        m = re.search(r"/jobs/(\d+)(?:/|$)", str(canonical or ""), re.I)
        if m:
            stable_sid = m.group(1)
            stable_key = job_key("Amazon", stable_sid)
            if key is None and stable_key in current_open:
                key = stable_key

        if unknown:
            item = current_open.get(key)
            # Retain the last verified JD fingerprint only if a separate official
            # inventory still verifies identical metadata. An unavailable detail
            # source cannot manufacture a material change or a new open role.
            if not item: continue
            if str(item.get('title') or '').casefold() != str(raw.get('title') or '').casefold(): continue
            if str(item.get('location') or '').casefold() != str(raw.get('location') or raw.get('normalized_location') or raw.get('target_city') or '').casefold(): continue
            item['_priority_jd_stale'] = True
        if key is None:
            sid = stable_sid or raw.get("job_id")
            if not sid:
                continue
            key = job_key("Amazon", sid)
            item = {
                "source_id": sid,
                "title": raw.get("title"),
                "location": raw.get("location") or raw.get("normalized_location") or raw.get("target_city"),
                "canonical_url": canonical,
                "apply_url": canonical,
                "fingerprint": raw.get("fingerprint"),
                "status": raw.get("status"),
                "_company_name": "Amazon",
                "first_seen_at": raw.get("first_seen_at") or source.get("checked_at"),
            }
            current_all[key] = item
            current_open[key] = item
            if ckey:
                url_to_key[ckey] = key
        item = current_open.get(key)
        if not item:
            continue
        item.update({
            "_priority_company": True,
            "target_city": raw.get("target_city"),
            "role_family": raw.get("role_family"),
            "job_category": raw.get("job_category"),
            "business_scope_reason": raw.get("business_scope_reason"),
            "required_years_mentions": raw.get("required_years_mentions"),
            "preferred_years_mentions": raw.get("preferred_years_mentions"),
            "required_min_years": raw.get("required_min_years"),
            "experience_status_hint": raw.get("experience_status"),
            "experience_reason_hint": raw.get("experience_reason"),
            "industry_experience": raw.get("industry_experience"),
            "l68_status_hint": raw.get("l68_status"),
            "l68_evidence_hint": raw.get("l68_evidence"),
            "l68_requirement_location_hint": raw.get("l68_requirement_location"),
            "ordinary_twin_found_hint": raw.get("ordinary_twin_found"),
            "ordinary_twin_job_id_hint": raw.get("ordinary_twin_job_id"),
            "ordinary_twin_url_hint": raw.get("ordinary_twin_url"),
            "ordinary_twin_similarity_hint": raw.get("ordinary_twin_similarity"),
            "protected_twin_found_hint": raw.get("protected_twin_found"),
            "protected_twin_job_id_hint": raw.get("protected_twin_job_id"),
            "protected_twin_url_hint": raw.get("protected_twin_url"),
            "protected_twin_similarity_hint": raw.get("protected_twin_similarity"),
        })
        # The dedicated Amazon fingerprint includes the qualifications and is
        # the correct freshness key for semantic analysis.
        if raw.get("fingerprint"):
            item["fingerprint"] = raw.get("fingerprint")
        if not unknown: item["status"] = raw.get("status")
        item["location"] = raw.get("location") or item.get("location")


def project_batch(batch: str, root=None, *, memory_override=None, at=None) -> dict:
    """Pure operational projection from official current state and durable memory."""
    from job_memory import load_memory
    current = read_json((root or ROOT) / f'current_jobs_{batch}.json', {})
    if not isinstance(current.get('companies'), list): raise ValueError('Invalid current inventory')
    memory = (load_memory(batch, root or ROOT) if memory_override is None else memory_override)['records']
    current_all, current_open, url_to_key = add_standard_jobs(current, root)
    from job_memory import resolve_identities
    effective, alias_keys = resolve_identities(current_all,memory)
    decisions = {k:r.get('semantic', {}) for k,r in effective.items()}
    surfaced_registry = {k:{**r.get('surfacing', {}), 'surfaced_at':r.get('surfacing', {}).get('last_surfaced_at'),
        'fingerprint':r.get('surfacing', {}).get('last_surfaced_fingerprint')} for k,r in effective.items()}
    user_decisions = {k:r.get('user', {}) for k,r in effective.items()}

    # Priority inventory is reconciled into current_jobs during sync, not read by projections.

    # Mastercard is collected through the standard Workday inventory, but it is
    # a priority company in JW1 just like Amazon is in JW2. Mark it explicitly
    # so queue ordering and reporting reconciliation apply the priority policy.
    if batch == "jw1":
        for item in current_open.values():
            if (item.get("_company_name") or "").casefold() == "mastercard":
                item["_priority_company"] = True

    records = {}
    preserved = 0

    for key, job in current_open.items():
        company_name = job.get("_company_name")
        fingerprint = job.get("fingerprint")
        priority_company = company_name == "Mastercard" or bool(job.get("_priority_company") or job.get("priority_company"))
        def safe_row(store):
            row = store.get(key) or {}
            if not isinstance(row,dict):
                from pipeline_state import record_error
                record_error('LOCAL_RECORD_ERROR','semantic_sync','INVALID_REGISTRY_RECORD','Ignore malformed row, retain registry history and reopen review',root=ROOT,batch=batch.upper(),job_key=key)
                return {}
            return row
        old = {**effective.get(key, {}).get("identity", {}), **safe_row(decisions)}
        exclusion = hard_exclusion_reason(str(job.get("title") or ""))
        # Exclude US London (Kentucky) rows already captured in this snapshot.
        loc = str(job.get("location") or "")
        if (re.search(r"\bLondon\s*,\s*(?:KY|Kentucky)\b", loc, re.I)
                and not re.search(r"\bLondon\s*,?\s*(?:UK|GB|England|United Kingdom)\b", loc, re.I)):
            exclusion = "outside_target_geography"
        decision = safe_row(decisions)
        if salary_below_floor(job) or (decision.get("fingerprint") == fingerprint and salary_below_floor(decision)):
            exclusion = "salary_below_floor"
        surfaced = safe_row(surfaced_registry)
        user_decision = safe_row(user_decisions)
        raw_user_decision = user_decision.get('decision')
        user_decision_fingerprint = user_decision.get('fingerprint')
        effective_user_decision = raw_user_decision

        rec = {
            "company": company_name,
            "source_id": str(job.get("source_id")),
            "title": job.get("title"),
            "location": job.get("location"),
            "target_city": job.get("target_city"),
            "priority_company": priority_company,
            "priority_jd_stale": bool(job.get("_priority_jd_stale") or job.get("priority_jd_stale")),
            "role_family": job.get("role_family"),
            "job_category": job.get("job_category"),
            "canonical_url": job.get("canonical_url") or job.get("url"),
            "apply_url": job.get("apply_url"),
            "fingerprint": fingerprint,
            "current_status": job.get("status"),
            "current_open": True,
            "threshold": threshold_for(str(job.get("target_city") or job.get("location") or ""),root),
            "first_seen_at": job.get("first_seen_at") or old.get("first_seen_at") or current.get("generated_at"),
            "last_seen_at": job.get("last_seen_at") or current.get("generated_at"),
            "surfaced_at": surfaced.get("surfaced_at") or old.get("surfaced_at"),
            "surfaced_status": surfaced.get("surfaced_status") or old.get("surfaced_status"),
            "user_decision": effective_user_decision,
            "user_decision_fingerprint": user_decision_fingerprint,
            "user_decision_reason": user_decision.get("reason"),
            "user_decided_at": user_decision.get("decided_at"),
            "suppress_from_apply_now": effective_user_decision in {"APPLIED", "NOT_INTERESTED"},
        }
        if 'historical_evidence' in decision:
            rec['requires_full_jd_review'] = True
            rec['guardrail_reason'] = 'historical_evidence_shortened'

        if surfaced.get("fingerprint") or old.get("surfaced_fingerprint"):
            rec["surfaced_fingerprint"] = surfaced.get("fingerprint") or old["surfaced_fingerprint"]
        if user_decision.get("rejection_reason"):
            rec["rejection_reason"] = user_decision["rejection_reason"]

        # Preserve Amazon structured JD hints in state/queue.
        for field in (
            "required_years_mentions", "preferred_years_mentions",
            "required_min_years", "experience_status_hint",
            "experience_reason_hint", "industry_experience",
            "business_scope_reason",
        ):
            if field in job:
                rec[field] = job.get(field)

        if not exclusion and hands_on_role(job, decision, user_decision):
            exclusion = "hands_on_operations_title"
        global_exclusions = {
            "m_and_a_title_user_exclusion", "outside_target_geography", "internship",
            "salary_below_floor", "hands_on_operations_title",
        }
        exclude_by_title = exclusion in global_exclusions or (
            exclusion and not priority_company and not re.search(
                r"(?:l\.?\s*68\s*/\s*99|law\s*68\s*/\s*99|protected categor|categorie protette|categoria protetta)",
                str(job.get("title") or ""), re.I,
            )
        )

        if effective_user_decision == "NOT_INTERESTED":
            rec.update({
                "needs_analysis": False,
                "analysis_status": "ANALYZED",
                "analysis_method": "user_decision_not_interested",
                "hard_exclusion_reason": None,
                "fit_score": old.get("fit_score"),
                "experience_required": old.get("experience_required"),
                "salary": old.get("salary"),
                "salary_source": old.get("salary_source"),
                "reportable": False,
                "rationale": user_decision.get("reason") or "Explicit user decision: not interested.",
                "analyzed_at": user_decision.get("decided_at"),
            })
            preserved += 1
        elif effective_user_decision == "APPLIED" and not decision_valid(
            decision,
            fingerprint,
            title=job.get("title"),
            priority_company=priority_company,
        ):
            rec.update({
                "needs_analysis": False,
                "analysis_status": "ANALYZED",
                "analysis_method": "user_decision_applied",
                "hard_exclusion_reason": None,
                "fit_score": old.get("fit_score"),
                "experience_required": old.get("experience_required"),
                "salary": old.get("salary"),
                "salary_source": old.get("salary_source"),
                "reportable": False,
                "rationale": user_decision.get("reason") or "Explicit user decision: already applied.",
                "analyzed_at": user_decision.get("decided_at"),
            })
            preserved += 1
        elif exclude_by_title:
            rec.update({
                "needs_analysis": False,
                "analysis_status": "ANALYZED",
                "analysis_method": "hard_rule_title",
                "hard_exclusion_reason": exclusion,
                "fit_score": 0,
                "experience_required": None,
                "salary": None,
                "salary_source": None,
                "reportable": False,
                "rationale": f"Hard-excluded by approved conservative title rule: {exclusion}.",
                "analyzed_at": old.get("analyzed_at") if old.get("fingerprint") == fingerprint and old.get("hard_exclusion_reason") == exclusion else current.get("generated_at"),
            })
            preserved += 1
        elif decision_valid(
            decision,
            fingerprint,
            title=job.get("title"),
            priority_company=priority_company,
        ):
            rec.update({
                "needs_analysis": False,
                "analysis_status": "ANALYZED",
                "analysis_method": decision.get("analysis_method") or "chatgpt_semantic",
                "hard_exclusion_reason": None,
            })
            for field in SEMANTIC_FIELDS:
                if field in decision:
                    rec[field] = decision.get(field)
            preserved += 1
        else:
            rec.update({
                "needs_analysis": True,
                "analysis_status": "PENDING",
                "analysis_method": None,
                "hard_exclusion_reason": None,
                "fit_score": None,
                "experience_required": None,
                "salary": None,
                "salary_source": None,
                "reportable": None,
                "rationale": None,
                "analyzed_at": None,
            })
        if decision.get("analysis_method") == "chatgpt_semantic_triage" and not rec["needs_analysis"]:
            rec.update(fit_score=0, reportable=False)
        from job_memory import material_signature
        history = effective.get(key, {}).get('surfacing', {})
        rec.update(surfacing=history, material_signature=material_signature(rec))
        from jd_retry import matching, eligible
        from pipeline_state import now
        technical = effective.get(key, {}).get('jd_fetch')
        if matching(technical, rec):
            rec['jd_fetch'] = technical
        rec['worker_eligible'] = bool(rec['needs_analysis'] and eligible(technical, rec, at or now()))
        rec['daily_pending'] = bool(
            rec['needs_analysis'] and fingerprint and
            effective.get(key, {}).get('daily_pending_fingerprint') == fingerprint
        )
        records[key] = rec

    for key, job in current_all.items():
        if key in records: continue
        user = user_decisions.get(key, {})
        records[key] = {**job, 'company':job.get('_company_name'), 'current_status':job.get('status'),
            'current_open':False, 'needs_analysis':False, 'user_decision':user.get('decision'),
            'surfacing':effective.get(key, {}).get('surfacing', {})}
    # Missing/closed identities with active choices remain visible, without a
    # historical inventory or archive read and without reopening semantic review.
    for key, mem in memory.items():
        from location_policy import allowed
        identity = mem.get('identity', {})
        if key not in records and key not in alias_keys and mem.get('user', {}).get('decision') in {'INTERESTED','TO_REVIEW'} and (allowed(identity.get('company'), identity.get('location'), root or ROOT) or not identity.get('location')):
            records[key] = {**mem.get('identity', {}), 'current_open':False, 'current_status':'CLOSED',
                'needs_analysis':False, 'user_decision':mem['user']['decision'], 'surfacing':mem.get('surfacing', {})}

    open_records = [r for r in records.values() if r.get("current_open")]
    pending_records = [(k, r) for k, r in records.items() if r.get("current_open") and r.get("needs_analysis")]
    analyzed = [r for r in open_records if r.get("analysis_status") == "ANALYZED" and not r.get("needs_analysis")]
    hard_rule_analyzed = [r for r in analyzed if r.get("analysis_method") == "hard_rule_title"]
    semantic_analyzed = [r for r in analyzed if r.get("analysis_method") != "hard_rule_title"]
    reportable = [
        r for r in analyzed
        if r.get("reportable") is True
        and r.get("user_decision") not in {"APPLIED", "NOT_INTERESTED"}
    ]
    active_shortlist = [
        r for r in open_records
        if r.get("user_decision") in {"TO_REVIEW", "INTERESTED"}
    ]
    surfaced = [r for r in reportable if r.get("surfaced_at")]

    queue_records = [queue_row(key, rec) for key, rec in pending_records if rec['worker_eligible']]
    # Keep the existing ranking within each group, including employer priority.
    queue_records.sort(key=lambda row: (
        not records[row['job_key']]['daily_pending'],
        queue_sort_key(row),
    ))

    payload = {
        "version": "2.0",
        "batch": batch.upper(),
        "source_generated_at": current.get("generated_at"),
        "summary": {
            "open_extracted": len(current_open),
            "open_state_records": len(open_records),
            "valid_current_analysis": preserved,
            "pending_analysis": len(pending_records),
            "processable_pending": len(queue_records),
            "jd_retry_deferred": sum(not r['worker_eligible'] and r.get('jd_fetch',{}).get('status') == 'RETRY_PENDING' for _,r in pending_records),
            "jd_unavailable": sum(r.get('jd_fetch',{}).get('status') == 'JD_UNAVAILABLE' for _,r in pending_records),
            "analyzed_current": len(analyzed),
            "hard_rule_analyzed": len(hard_rule_analyzed),
            "semantic_analyzed": len(semantic_analyzed),
            "reportable_current": len(reportable),
            "active_shortlist": len(active_shortlist),
            "applied_open": sum(1 for r in open_records if r.get("user_decision") == "APPLIED"),
            "not_interested_open": sum(1 for r in open_records if r.get("user_decision") == "NOT_INTERESTED"),
            "surfaced_current": len(surfaced),
        },
        "records": records,
    }
    payload['queue'] = queue_records
    return payload


def sync_batch(batch: str) -> dict:
    from state_maintenance import maintain_batch
    maintain_batch(batch, ROOT)
    return project_batch(batch)


def main() -> int:
    for batch in BATCHES:
        from pipeline_state import attempt
        p = attempt("semantic_sync",lambda:sync_batch(batch),batch=batch,root=ROOT)
        if p is None: continue
        s = p["summary"]
        print(
            f"{batch.upper()} open={s['open_extracted']} analyzed={s['analyzed_current']} "
            f"semantic={s['semantic_analyzed']} pending={s['pending_analysis']} "
            f"reportable={s['reportable_current']} surfaced={s['surfaced_current']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
