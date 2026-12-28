import asyncio
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from pydantic import ValidationError

from .documents import (
    build_combined_request_text,
    build_labelled_request_for_llm,
    resolve_evidence_provenance,
)
from .intelligence import (
    FLEXIBLE_BUDGET_RE,
    FUTURE_OR_OPTIONAL_LINE_RE,
    NON_PRODUCT_DELIVERABLE_TERMS,
    UNAPPROVED_OR_TENTATIVE_BUDGET_RE,
    _INLINE_ACTIVE_KEY_RE,
    _INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE,
    compute_acceptance_recommendation,
    compute_clarity_score,
    compute_feasibility_analysis,
    detect_conflicts,
    detect_missing_dependencies,
    extract_explicit_project_budget,
    extract_scope_partitions,
    strip_exclusion_phrases,
    unwrap_soft_line_wraps,
)
from .negotiation import (
    determine_recommended_scenario,
    run_rule_based_negotiation,
    sanitize_negotiation_response,
)
from .prompts import (
    NEGOTIATION_SYSTEM_PROMPT,
    SCOPE_CHECK_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_negotiation_user_prompt,
    build_scope_check_user_prompt,
    build_user_prompt,
)
from .schemas import (
    AnalyzeResponse,
    ClarificationQuestion,
    ConflictItem,
    DeliverableItem,
    MissingDependencyItem,
    NegotiationRequest,
    NegotiationResponse,
    ProjectBrief,
    RequirementItem,
    ScopeCheckRequest,
    ScopeCheckResponse,
    UploadedDocumentPayload,
)
from .scope_creep import run_rule_based_scope_check, sanitize_scope_check_response


def _find_verbatim_evidence(original_text: str, candidate: Optional[str]) -> Optional[str]:
    """Verify that evidence actually exists inside original_text and return the exact verbatim slice."""
    if not candidate or not candidate.strip():
        return None

    cleaned = candidate.strip().strip('"\'“”‘’')
    if not cleaned:
        return None

    if cleaned in original_text:
        return cleaned

    lower_orig = original_text.lower()
    lower_cand = cleaned.lower()
    idx = lower_orig.find(lower_cand)
    if idx != -1:
        return original_text[idx : idx + len(cleaned)]

    # Normalize internal whitespace runs and check regex match
    words = [re.escape(w) for w in cleaned.split() if w]
    if len(words) >= 2:
        pattern = r"\s+".join(words)
        match = re.search(pattern, original_text, flags=re.IGNORECASE)
        if match:
            return match.group(0)

    return None


def _clean_brief_list(items: List[str]) -> List[str]:
    cleaned = [item.strip() for item in items if item and item.strip()]
    return cleaned if cleaned else ["To be confirmed."]


def _is_tbc_str(value: str) -> bool:
    return (value or "").strip().lower().startswith("to be confirmed")


_HIGH_SEVERITY_CATEGORIES = {"timeline", "budget", "scope", "security", "integrations"}
_LOW_SEVERITY_CATEGORIES = {"responsibility"}


def _resolve_finding_metadata(
    item: Dict[str, Any],
    status: str,
    category: str,
    questions_by_topic: Dict[str, Dict[str, Any]],
) -> Tuple[str, str]:
    """Resolve valid severity (High/Medium/Low) and suggested_action for Unclear/Missing findings."""
    topic_key = str(item.get("name") or "").strip().lower()
    linked_q = questions_by_topic.get(topic_key) or {}
    cat_lower = (category or "scope").strip().lower()

    raw_sev = str(item.get("severity") or linked_q.get("priority") or "").strip().capitalize()
    if raw_sev in ("High", "Medium", "Low"):
        severity = raw_sev
    elif cat_lower in _HIGH_SEVERITY_CATEGORIES:
        severity = "High"
    elif cat_lower in _LOW_SEVERITY_CATEGORIES:
        severity = "Low"
    else:
        severity = "Medium"

    raw_action = str(item.get("suggested_action") or "").strip()
    if raw_action:
        return severity, raw_action

    q_text = str(linked_q.get("question") or "").strip()
    if q_text:
        prefix = "Clarify with the client:" if status == "Unclear" else "Request from the client:"
        return severity, f"{prefix} {q_text}"

    if status == "Unclear":
        return severity, f"Define measurable acceptance criteria for {item.get('name') or 'this expectation'} before development."
    return severity, f"Confirm missing {cat_lower} requirements with the client before locking scope or timeline."


def _norm_question_key(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _deduplicate_and_enrich_questions(
    raw_questions: List[Dict[str, Any]],
    unclear_items: List[RequirementItem],
    missing_items: List[RequirementItem],
) -> List[ClarificationQuestion]:
    """
    Build a deduplicated, prioritized list of relevant ClarificationQuestions derived from
    Unclear and Missing findings, avoiding duplicate wording/topics and redundant questions
    for already-answered items.
    """
    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    questions: List[ClarificationQuestion] = []
    seen_q_keys: set[str] = set()
    seen_topics: set[str] = set()
    answered_topics: set[str] = set()
    answered_q_keys: set[str] = set()

    # Pass 1: preserve any explicitly answered items first so pending duplicates are excluded
    ordered_raw = sorted(
        list(raw_questions or []),
        key=lambda item: 0
        if (str(item.get("answer") or "").strip() or item.get("status") == "Answered")
        else 1,
    )

    for idx, item in enumerate(ordered_raw, start=1):
        q_text = str(item.get("question") or "").strip()
        if not q_text:
            continue
        q_key = _norm_question_key(q_text)
        related_to = str(item.get("related_to") or "Project Scope").strip()
        topic_key = _norm_question_key(related_to)
        is_answered = bool(str(item.get("answer") or "").strip()) or item.get("status") == "Answered"

        if q_key in seen_q_keys:
            continue
        if topic_key and topic_key in seen_topics and not is_answered:
            continue
        if not is_answered and (
            q_key in answered_q_keys or (topic_key and topic_key in answered_topics)
        ):
            continue

        prio = item.get("priority", "Medium")
        if prio not in ("High", "Medium", "Low"):
            prio = "Medium"

        seen_q_keys.add(q_key)
        if topic_key:
            seen_topics.add(topic_key)
        if is_answered:
            answered_q_keys.add(q_key)
            if topic_key:
                answered_topics.add(topic_key)

        questions.append(
            ClarificationQuestion(
                id=str(item.get("id") or f"q-{len(questions) + 1}"),
                question=q_text,
                priority=prio,  # type: ignore[arg-type]
                related_to=related_to,
                reason=str(
                    item.get("reason")
                    or "Clarifies scope before implementation begins."
                ).strip(),
            )
        )

    # Pass 2: ensure every Unclear and Missing finding is covered by a relevant question
    has_timeline_date_q = any(
        any(k in q.related_to.lower() for k in ("ambiguous urgency", "ambiguous delivery", "exact delivery date"))
        or any(k in q.question.lower() for k in ("target launch date", "delivery date", "hard deadline"))
        for q in questions
    )

    for finding in list(unclear_items) + list(missing_items):
        topic = (finding.name or "").strip()
        topic_key = _norm_question_key(topic)
        if not topic or topic_key in seen_topics or topic_key in answered_topics:
            continue
        if (finding.category or "").strip().lower() == "timeline" and has_timeline_date_q:
            continue

        action = (finding.suggested_action or "").strip()
        cleaned_action = re.sub(
            r"^(?:Clarify with the client|Request from the client)\s*:\s*",
            "",
            action,
            flags=re.IGNORECASE,
        ).strip()
        if cleaned_action.endswith("?"):
            q_text = cleaned_action
        elif finding.status == "Unclear":
            q_text = f"Can you specify measurable criteria or examples for '{topic}'?"
        else:
            q_text = f"Could you clarify your requirements for '{topic}'?"

        q_key = _norm_question_key(q_text)
        if q_key in seen_q_keys or q_key in answered_q_keys:
            continue

        prio = finding.severity if finding.severity in ("High", "Medium", "Low") else "Medium"
        seen_q_keys.add(q_key)
        seen_topics.add(topic_key)
        if (finding.category or "").strip().lower() == "timeline":
            has_timeline_date_q = True

        questions.append(
            ClarificationQuestion(
                id=f"q-{len(questions) + 1}",
                question=q_text,
                priority=prio,  # type: ignore[arg-type]
                related_to=topic,
                reason=finding.explanation,
            )
        )

    questions.sort(key=lambda q: priority_rank.get(q.priority, 1))
    return questions


def _sanitize_and_validate_payload(
    raw_data: Dict[str, Any],
    original_request: str,
    analysis_mode: str,
    provider_info: str,
    notice: Optional[str] = None,
    manual_request: Optional[str] = None,
    uploaded_documents: Optional[List[UploadedDocumentPayload]] = None,
) -> AnalyzeResponse:
    """Validate LLM or fallback JSON with Pydantic and enforce strict verbatim evidence rules."""
    docs_list = list(uploaded_documents or [])
    manual_clean = (manual_request if manual_request is not None else ("" if docs_list else original_request)).strip()
    active_scope_text = _extract_active_scope_text(original_request)
    _, excluded_scope_text, _ = extract_scope_partitions(original_request)

    confirmed_items: List[RequirementItem] = []
    unclear_items: List[RequirementItem] = []
    missing_items: List[RequirementItem] = []
    preserved_quality_objectives: List[str] = []
    questions_by_topic: Dict[str, Dict[str, Any]] = {}
    for q in raw_data.get("clarification_questions", []):
        rel = str(q.get("related_to") or "").strip().lower()
        if rel and rel not in questions_by_topic:
            questions_by_topic[rel] = q

    for idx, item in enumerate(raw_data.get("confirmed", []), start=1):
        name_val = str(item.get("name") or "Confirmed Requirement").strip()
        cat_clean = str(item.get("category") or "Scope").strip()
        cat_low = cat_clean.lower()

        if cat_low == "metadata":
            evidence = _find_verbatim_evidence(original_request, item.get("evidence"))
        else:
            evidence = _find_contextual_evidence(original_request, active_scope_text, item.get("evidence"))

        if not evidence:
            # Never keep a Confirmed requirement without verifiable evidence in the appropriate active context
            continue
        if (
            _is_structural_heading_or_label(name_val)
            or _is_structural_heading_or_label(evidence)
            or _is_table_header_row(evidence)
            or evidence.strip().endswith("?")
        ):
            continue
        if cat_low != "metadata" and (
            _is_academic_or_admin_metadata_line(name_val)
            or _is_academic_or_admin_metadata_line(evidence)
            or _is_instruction_or_sample_line(name_val)
            or _is_instruction_or_sample_line(evidence)
            or _is_hypothetical_or_suggestion_clause(evidence)
            or _is_problem_or_current_state_clause(name_val)
            or _is_recommendation_or_advisory_clause(name_val)
            or _is_recommendation_or_advisory_clause(evidence)
        ):
            continue
        if cat_low in {"feature", "deliverable", "project type", "scope"} and (
            _is_pure_quality_expectation_phrase(name_val)
            or (
                _is_pure_quality_expectation_phrase(evidence)
                and not _canonical_req_tokens(_strip_vague_modifiers(name_val))
            )
        ):
            qual_note = f"Quality expectation (stated): {_title_case_phrase(evidence)}."
            if qual_note not in preserved_quality_objectives:
                preserved_quality_objectives.append(qual_note)
            continue
        if cat_low != "metadata" and _is_meaningless_fragment(name_val):
            continue
        if cat_low in {"feature", "deliverable", "project type"} and _is_pure_tech_phrase(name_val):
            continue
        if cat_low in {"deliverable", "project type"} and _is_database_storage_clause(name_val):
            continue
        if cat_low in {"feature", "scope"} and _is_database_storage_clause(name_val) and not re.search(
            r"\b(?:to\s+store|for\s+storing|must\s+(?:use|store)|backup)\b", name_val, flags=re.I
        ):
            continue
        if cat_low == "technical" and _is_proposed_or_unapproved_tech_line(evidence):
            continue
        if cat_low != "metadata" and _is_ungrounded_assumed_dependency(name_val, evidence):
            continue
        if name_val.lower().startswith("target audience:"):
            aud_part = name_val.split(":", 1)[1].strip()
            if _is_false_audience_phrase(aud_part) or _is_academic_or_admin_metadata_line(aud_part):
                continue
        if "budget" in name_val.lower() or (cat_low == "constraint" and "budget" in evidence.lower()):
            if FLEXIBLE_BUDGET_RE.search(evidence) or UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(evidence) or extract_explicit_project_budget(original_request) is None:
                continue
        if cat_low in {"deliverable", "project type"} and _is_non_output_brand_or_label(
            name_val, original_request, evidence
        ):
            continue
        source_type, source_document = resolve_evidence_provenance(
            evidence, manual_clean, docs_list, _find_verbatim_evidence
        )
        confirmed_items.append(
            RequirementItem(
                id=str(item.get("id") or f"conf-{idx}"),
                name=name_val,
                status="Confirmed",
                explanation=str(
                    item.get("explanation")
                    or "Explicitly stated in the original client request."
                ).strip(),
                evidence=evidence,
                category=cat_clean,
                source_type=source_type,
                source_document=source_document,
            )
        )

    for idx, item in enumerate(raw_data.get("unclear", []), start=1):
        evidence = _find_contextual_evidence(original_request, active_scope_text, item.get("evidence"))
        if not evidence:
            continue
        source_type, source_document = resolve_evidence_provenance(
            evidence, manual_clean, docs_list, _find_verbatim_evidence
        )
        cat_val = item.get("category") or "Scope"
        sev_val, action_val = _resolve_finding_metadata(item, "Unclear", cat_val, questions_by_topic)
        unclear_items.append(
            RequirementItem(
                id=str(item.get("id") or f"unc-{idx}"),
                name=str(item.get("name") or "Unclear Requirement").strip(),
                status="Unclear",
                explanation=str(
                    item.get("explanation")
                    or "Mentioned in the request but lacks measurable acceptance criteria."
                ).strip(),
                evidence=evidence,
                category=cat_val,
                severity=sev_val,  # type: ignore[arg-type]
                suggested_action=action_val,
                source_type=source_type,
                source_document=source_document,
            )
        )

    sanitized_active_low = strip_exclusion_phrases(active_scope_text).lower()
    has_ecom_ctx = _has_ecommerce_commerce_context(sanitized_active_low)
    has_ship_ctx = _has_physical_shipping_context(sanitized_active_low)
    for idx, item in enumerate(raw_data.get("missing", []), start=1):
        name_miss = str(item.get("name") or "Missing Requirement").strip()
        cat_val = item.get("category") or "Scope"
        if _is_excluded_missing_concept(name_miss, cat_val, excluded_scope_text):
            continue
        miss_low = name_miss.lower()
        if ("product catalog" in miss_low or "sku" in miss_low or "product variant" in miss_low) and not has_ecom_ctx:
            continue
        if ("shipping" in miss_low or "delivery region" in miss_low) and not (has_ship_ctx or has_ecom_ctx):
            continue
        sev_val, action_val = _resolve_finding_metadata(item, "Missing", cat_val, questions_by_topic)
        missing_items.append(
            RequirementItem(
                id=str(item.get("id") or f"miss-{idx}"),
                name=name_miss,
                status="Missing",
                explanation=str(
                    item.get("explanation")
                    or "This detail was not supplied in the client request."
                ).strip(),
                evidence=None,
                category=cat_val,
                severity=sev_val,  # type: ignore[arg-type]
                suggested_action=action_val,
            )
        )

    # Guard clarification questions against out-of-domain e-commerce hallucinations (e.g. shipping / variants in a non-commerce project)
    filtered_raw_questions: List[Dict[str, Any]] = []
    for q_raw in list(raw_data.get("clarification_questions", [])):
        q_blob = f"{q_raw.get('related_to') or ''} {q_raw.get('question') or ''}".lower()
        if ("product variant" in q_blob or "sku" in q_blob or ("product catalog" in q_blob and "variant" in q_blob)) and not has_ecom_ctx:
            continue
        if ("shipping" in q_blob or "delivery region" in q_blob or "countries/regions do you ship" in q_blob) and not (has_ship_ctx or has_ecom_ctx):
            continue
        filtered_raw_questions.append(q_raw)
    raw_data["clarification_questions"] = filtered_raw_questions

    # Extract explicit Project Title metadata from confirmed items or original header (used to rescue empty/corrupted deliverables & overview)
    sanitized_project_title: Optional[str] = None
    for c_item in confirmed_items:
        if (c_item.category or "").lower() != "metadata":
            continue
        pt_match = re.match(
            r"^Project Metadata:\s*(?:Project\s+(?:Name|Title)|Title|Document\s+Title|System\s+Name|Application\s+Name|Product\s+Name|Solution\s+Name)\s*\((.+)\)$",
            c_item.name.strip(),
            flags=re.IGNORECASE,
        )
        cand_pt: Optional[str] = None
        if pt_match and pt_match.group(1).strip():
            cand_pt = pt_match.group(1).strip()
        elif c_item.evidence:
            ev_single = re.sub(r"\s+", " ", c_item.evidence.strip())
            ev_m = METADATA_LINE_PREFIX_RE.match(ev_single)
            if ev_m and ev_m.group(1).strip().lower() in PROJECT_TITLE_KEYS:
                cand_pt = ev_m.group(2).strip(" .,:;-")
        if cand_pt and not _is_database_storage_clause(cand_pt) and not _is_recommendation_or_advisory_clause(cand_pt):
            sanitized_project_title = cand_pt
            break

    if not sanitized_project_title:
        unwrapped_lines = unwrap_soft_line_wraps(original_request).splitlines()
        for idx_u, u_ln in enumerate(unwrapped_lines):
            st_u = u_ln.strip()
            if not st_u:
                continue
            m_kv = METADATA_LINE_PREFIX_RE.match(st_u)
            if m_kv and m_kv.group(1).strip().lower() in PROJECT_TITLE_KEYS:
                cand_pt = m_kv.group(2).strip(" .,:;-")
                if cand_pt and not _is_database_storage_clause(cand_pt):
                    sanitized_project_title = cand_pt
                    break
            if re.match(
                r"^(?:[-*•]\s*)?(?:" + "|".join(re.escape(k) for k in PROJECT_TITLE_KEYS) + r")\s*[:\-]\s*$",
                st_u,
                flags=re.IGNORECASE,
            ) and idx_u + 1 < len(unwrapped_lines):
                nxt_u = unwrapped_lines[idx_u + 1].strip(" .,:;-")
                if nxt_u and 2 <= len(nxt_u.split()) <= 12 and not _is_database_storage_clause(nxt_u):
                    sanitized_project_title = nxt_u
                    break

    brief_raw = raw_data.get("project_brief") or {}
    timeline_val = str(brief_raw.get("timeline") or "").strip() or "To be confirmed."
    overview_val = (
        str(brief_raw.get("project_overview") or "").strip() or "To be confirmed."
    )
    raw_func = _clean_brief_list(brief_raw.get("functional_requirements") or brief_raw.get("confirmed_features") or [])
    raw_feat = _clean_brief_list(brief_raw.get("confirmed_features") or brief_raw.get("functional_requirements") or [])

    def _is_clean_brief_feature(entry: str) -> bool:
        if _is_tbc_str(entry):
            return True
        if (
            _is_structural_heading_or_label(entry)
            or _is_academic_or_admin_metadata_line(entry)
            or _is_instruction_or_sample_line(entry)
            or _is_hypothetical_or_suggestion_clause(entry)
            or _is_problem_or_current_state_clause(entry)
            or _is_recommendation_or_advisory_clause(entry)
            or _is_pure_quality_expectation_phrase(entry)
            or _is_pure_tech_phrase(entry)
            or _is_meaningless_fragment(entry)
            or _is_ungrounded_assumed_dependency(entry, active_scope_text)
        ):
            return False
        return True

    func_reqs_clean = [f for f in raw_func if _is_clean_brief_feature(f)] or ["To be confirmed."]
    conf_feat_clean = [f for f in raw_feat if _is_clean_brief_feature(f)] or ["To be confirmed."]
    if func_reqs_clean == ["To be confirmed."] and conf_feat_clean != ["To be confirmed."]:
        func_reqs_clean = list(conf_feat_clean)
    elif conf_feat_clean == ["To be confirmed."] and func_reqs_clean != ["To be confirmed."]:
        conf_feat_clean = list(func_reqs_clean)

    raw_objectives = _clean_brief_list(brief_raw.get("project_objectives") or [])
    if preserved_quality_objectives:
        existing_objs = [] if raw_objectives == ["To be confirmed."] else list(raw_objectives)
        seen_obj_low = {o.lower() for o in existing_objs}
        for qo in preserved_quality_objectives:
            if qo.lower() not in seen_obj_low:
                seen_obj_low.add(qo.lower())
                existing_objs.append(qo)
        raw_objectives = existing_objs or ["To be confirmed."]

    verified_budget = extract_explicit_project_budget(original_request)
    raw_constraints = _clean_brief_list(brief_raw.get("constraints") or [])
    safe_constraints: List[str] = []
    for c_entry in raw_constraints:
        c_low = c_entry.lower()
        if "budget" in c_low or re.search(r"[$₹€£]\s*\d|\b(?:USD|INR|EUR|GBP|Rs\.?)\s*\d", c_entry, re.I):
            if FLEXIBLE_BUDGET_RE.search(c_entry) or UNAPPROVED_OR_TENTATIVE_BUDGET_RE.search(c_entry):
                continue
            if "budget" in c_low and verified_budget is None:
                continue
            if verified_budget is None and re.search(r"[$₹€£]\s*\d|\b(?:USD|INR|EUR|GBP|Rs\.?)\s*\d", c_entry, re.I):
                continue
            # Also confirm any explicit currency token inside constraint exists verbatim in original_request
            money_m = re.search(r"(?:[$₹€£]\s*\d[\d,]*(?:\.\d+)?(?:\s*[kKmM])?|\b(?:USD|INR|EUR|GBP|Rs\.?)\s*\d[\d,]*(?:\.\d+)?)", c_entry, re.I)
            if money_m and not _find_verbatim_evidence(original_request, money_m.group(0)):
                continue
        if _is_ungrounded_assumed_dependency(c_entry, active_scope_text):
            continue
        safe_constraints.append(c_entry)
    if not safe_constraints:
        safe_constraints = ["To be confirmed."]

    raw_brief_delivs = _clean_brief_list(brief_raw.get("deliverables") or [])
    safe_brief_delivs = [
        d
        for d in raw_brief_delivs
        if _is_tbc_str(d)
        or (
            not _is_non_output_brand_or_label(d, original_request)
            and not _is_academic_or_admin_metadata_line(d)
            and not _is_pure_quality_expectation_phrase(d)
            and not _is_pure_tech_phrase(d)
            and not _is_database_storage_clause(d)
            and not _is_recommendation_or_advisory_clause(d)
            and not _is_meaningless_fragment(d)
            and not _is_ungrounded_assumed_dependency(d, active_scope_text)
        )
    ]

    if (
        not safe_brief_delivs or safe_brief_delivs == ["To be confirmed."]
    ) and sanitized_project_title and PRODUCT_OR_OUTPUT_NOUN_RE.search(sanitized_project_title):
        safe_brief_delivs = [_title_case_phrase(sanitized_project_title)]
    if not safe_brief_delivs:
        safe_brief_delivs = ["To be confirmed."]

    raw_tech_reqs = _clean_brief_list(brief_raw.get("technical_requirements") or [])
    confirmed_tech_set = {
        c.name.replace("Technology:", "").strip().lower()
        for c in confirmed_items
        if (c.category or "").lower() == "technical"
    }
    safe_tech_reqs = [
        t
        for t in raw_tech_reqs
        if _is_tbc_str(t)
        or (
            (not confirmed_tech_set or any(k in t.lower() for k in confirmed_tech_set))
            and not _is_proposed_or_unapproved_tech_line(t)
            and not _is_recommendation_or_advisory_clause(t)
        )
    ]
    if not safe_tech_reqs or (not confirmed_tech_set and any((u.category or "").lower() == "technical" for u in unclear_items)):
        safe_tech_reqs = ["To be confirmed."]

    if (
        _is_database_storage_clause(overview_val)
        or _is_recommendation_or_advisory_clause(overview_val)
        or re.match(r"^(?:build|create|use|implement)\s+(?:a|an|the)\s+(?:relational|sql|nosql|mysql|postgresql|database)\b", overview_val.strip(), flags=re.IGNORECASE)
    ):
        if sanitized_project_title:
            overview_val = f"Build the {sanitized_project_title} based on confirmed functional requirements. Unresolved timeline, budget, and technology decisions remain to be confirmed."
        else:
            overview_val = "Develop the requested software system based on confirmed requirements. Unresolved details remain to be confirmed."

    project_brief = ProjectBrief(
        project_overview=overview_val,
        project_objectives=raw_objectives,
        functional_requirements=func_reqs_clean,
        confirmed_features=conf_feat_clean,
        deliverables=safe_brief_delivs,
        technical_requirements=safe_tech_reqs,
        constraints=safe_constraints,
        priorities=_clean_brief_list(brief_raw.get("priorities") or []),
        timeline=timeline_val,
        responsibilities=_clean_brief_list(brief_raw.get("responsibilities") or []),
    )

    deliverables: List[DeliverableItem] = []
    seen_del_titles = set()
    for idx, item in enumerate(raw_data.get("deliverables", []), start=1):
        title = str(item.get("title") or "").strip()
        if not title or title.lower() in seen_del_titles:
            continue
        if str(item.get("category") or "").strip().lower() == "metadata":
            continue
        raw_ev = item.get("evidence")
        is_project_title_ev = False
        if raw_ev:
            evidence = _find_contextual_evidence(original_request, active_scope_text, str(raw_ev))
            if not evidence and PRODUCT_OR_OUTPUT_NOUN_RE.search(title):
                raw_ev_str = str(raw_ev).strip()
                pt_m = METADATA_LINE_PREFIX_RE.match(raw_ev_str)
                first_non_empty = next((ln.strip() for ln in original_request.splitlines() if ln.strip()), "")
                is_proj_line = bool(pt_m and pt_m.group(1).strip().lower() in PROJECT_TITLE_KEYS)
                is_proj_title_val = bool(
                    first_non_empty.lower() == raw_ev_str.lower()
                    or any(
                        _find_verbatim_evidence(original_request, f"{pk}: {raw_ev_str}")
                        for pk in PROJECT_TITLE_KEYS
                    )
                )
                if (is_proj_line or is_proj_title_val) and not _find_verbatim_evidence(excluded_scope_text, raw_ev_str):
                    evidence = _find_verbatim_evidence(original_request, raw_ev_str)
                    is_project_title_ev = bool(evidence)
        else:
            evidence = _find_contextual_evidence(original_request, active_scope_text, title)
        if not evidence:
            continue
        if (
            _is_non_output_brand_or_label(title, original_request, evidence)
            or _is_academic_or_admin_metadata_line(title)
            or _is_instruction_or_sample_line(title)
            or _is_hypothetical_or_suggestion_clause(evidence)
            or _is_pure_quality_expectation_phrase(title)
            or _is_pure_tech_phrase(title)
            or _is_database_storage_clause(title)
            or _is_meaningless_fragment(title)
            or _is_ungrounded_assumed_dependency(title, evidence or active_scope_text)
        ):
            continue
        if (
            (METADATA_LINE_PREFIX_RE.match(evidence.strip()) and not is_project_title_ev)
            or _is_non_deliverable_phrase(evidence.strip())
            or (_is_academic_or_admin_metadata_line(evidence.strip()) and not is_project_title_ev)
            or _is_instruction_or_sample_line(evidence.strip())
        ):
            continue
        seen_del_titles.add(title.lower())
        del_src_type, del_src_doc = resolve_evidence_provenance(
            evidence, manual_clean, docs_list, _find_verbatim_evidence
        )
        deliverables.append(
            DeliverableItem(
                id=str(item.get("id") or f"del-{idx}"),
                title=title,
                completed=False,
                evidence=evidence,
                source_type=del_src_type,
                source_document=del_src_doc,
            )
        )

    # If deliverables ended up empty (e.g., LLM only emitted a database recommendation) promote verified project title deliverable
    if not deliverables and sanitized_project_title and PRODUCT_OR_OUTPUT_NOUN_RE.search(sanitized_project_title):
        title_clean = _title_case_phrase(sanitized_project_title)
        ev_pt = _find_verbatim_evidence(original_request, sanitized_project_title)
        if ev_pt:
            pt_src_type, pt_src_doc = resolve_evidence_provenance(
                ev_pt, manual_clean, docs_list, _find_verbatim_evidence
            )
            deliverables.append(
                DeliverableItem(
                    id="del-1",
                    title=title_clean,
                    completed=False,
                    evidence=ev_pt,
                    source_type=pt_src_type,
                    source_document=pt_src_doc,
                )
            )
            if project_brief.deliverables == ["To be confirmed."]:
                project_brief.deliverables = [title_clean]

    questions = _deduplicate_and_enrich_questions(
        raw_questions=raw_data.get("clarification_questions", []),
        unclear_items=unclear_items,
        missing_items=missing_items,
    )

    # Merge deterministic conflict detection with LLM-detected conflicts (verbatim evidence required)
    deterministic_conflicts = detect_conflicts(
        original_request=original_request,
        confirmed=confirmed_items,
        deliverables=deliverables,
        evidence_finder=_find_verbatim_evidence,
    )
    merged_conflicts: List[ConflictItem] = list(deterministic_conflicts)
    seen_conflict_titles = {c.title.lower() for c in merged_conflicts}
    for idx, item in enumerate(raw_data.get("conflicts", []), start=1):
        title = str(item.get("title") or "").strip()
        if not title or title.lower() in seen_conflict_titles:
            continue
        raw_ev_list = item.get("supporting_evidence") or []
        verified_ev: List[str] = []
        for cand in raw_ev_list:
            ev = _find_verbatim_evidence(original_request, str(cand))
            if ev and ev not in verified_ev:
                verified_ev.append(ev)
        if len(verified_ev) < 2:
            continue
        sev = item.get("severity", "Medium")
        if sev not in ("Low", "Medium", "High"):
            sev = "Medium"
        seen_conflict_titles.add(title.lower())
        suggested_q = str(
            item.get("suggested_question")
            or "How should we prioritize or reconcile these conflicting requirements?"
        ).strip()
        suggested_act = str(
            item.get("suggested_action")
            or f"Pause conflicting architecture work and resolve with client: {suggested_q}"
        ).strip()
        merged_conflicts.append(
            ConflictItem(
                id=str(item.get("id") or f"conf-alert-{len(merged_conflicts) + idx}"),
                title=title,
                severity=sev,
                supporting_evidence=verified_ev,
                explanation=str(
                    item.get("explanation") or "Potential contradiction between stated requirements."
                ).strip(),
                suggested_question=suggested_q,
                suggested_action=suggested_act,
            )
        )

    # Merge deterministic missing dependencies with LLM suggestions (always is_confirmed=False)
    deterministic_deps = detect_missing_dependencies(
        original_request=original_request,
        evidence_finder=_find_verbatim_evidence,
    )
    merged_deps: List[MissingDependencyItem] = list(deterministic_deps)
    seen_dep_titles = {d.potential_dependency.lower() for d in merged_deps}
    for idx, item in enumerate(raw_data.get("missing_dependencies", []), start=1):
        dep_title = str(item.get("potential_dependency") or "").strip()
        if not dep_title or dep_title.lower() in seen_dep_titles:
            continue
        src_ev = _find_verbatim_evidence(original_request, item.get("evidence"))
        if item.get("evidence") and not src_ev:
            continue
        seen_dep_titles.add(dep_title.lower())
        merged_deps.append(
            MissingDependencyItem(
                id=str(item.get("id") or f"dep-{len(merged_deps) + idx}"),
                source_requirement=str(
                    item.get("source_requirement") or "Requested capability"
                ).strip(),
                potential_dependency=dep_title,
                category=str(item.get("category") or "Technical").strip(),
                rationale=str(
                    item.get("rationale")
                    or "Commonly required dependency that should be confirmed before estimation."
                ).strip(),
                is_confirmed=False,
                evidence=src_ev,
            )
        )

    clarity = compute_clarity_score(
        original_request=original_request,
        confirmed=confirmed_items,
        unclear=unclear_items,
        missing=missing_items,
        project_brief=project_brief,
        deliverables=deliverables,
    )

    feasibility = compute_feasibility_analysis(
        original_request=original_request,
        confirmed=confirmed_items,
        unclear=unclear_items,
        missing=missing_items,
        project_brief=project_brief,
        deliverables=deliverables,
        conflicts=merged_conflicts,
        missing_dependencies=merged_deps,
        evidence_finder=_find_verbatim_evidence,
    )

    acceptance = compute_acceptance_recommendation(
        clarity_score=clarity,
        feasibility_analysis=feasibility,
        conflicts=merged_conflicts,
        missing=missing_items,
        unclear=unclear_items,
        missing_dependencies=merged_deps,
        clarification_questions=questions,
        project_brief=project_brief,
    )

    return AnalyzeResponse(
        original_request=original_request,
        manual_request=manual_clean if docs_list else None,
        uploaded_documents=docs_list,
        analysis_mode=analysis_mode,  # type: ignore[arg-type]
        provider_info=provider_info,
        notice=notice,
        confirmed=confirmed_items,
        unclear=unclear_items,
        missing=missing_items,
        project_brief=project_brief,
        deliverables=deliverables,
        clarification_questions=questions,
        clarity_score=clarity,
        conflicts=merged_conflicts,
        missing_dependencies=merged_deps,
        feasibility_analysis=feasibility,
        acceptance_recommendation=acceptance,
    )


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


RETRYABLE_STATUS_CODES = {429, 503}
LLM_MAX_RETRIES = 2
LLM_BASE_BACKOFF_SECONDS = 0.5
LLM_MAX_RETRY_AFTER_SECONDS = 2.0


def _compute_retry_delay(response: Optional[httpx.Response], attempt: int) -> float:
    """Compute a bounded retry delay, honoring Retry-After when available."""
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                parsed = float(retry_after)
                if parsed > 0:
                    return min(parsed, LLM_MAX_RETRY_AFTER_SECONDS)
            except ValueError:
                pass
    return min(LLM_BASE_BACKOFF_SECONDS * (2**attempt), LLM_MAX_RETRY_AFTER_SECONDS)


async def _post_with_retry(
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    payload: Dict[str, Any],
) -> httpx.Response:
    """Execute an async POST request with bounded retries for 429/503 responses."""
    last_exc: Optional[Exception] = None
    async with httpx.AsyncClient(timeout=30.0) as client:
        for attempt in range(LLM_MAX_RETRIES + 1):
            try:
                resp = await client.post(url, params=params, headers=headers, json=payload)
                if resp.status_code in RETRYABLE_STATUS_CODES:
                    if attempt < LLM_MAX_RETRIES:
                        await asyncio.sleep(_compute_retry_delay(resp, attempt))
                        continue
                    resp.raise_for_status()
                resp.raise_for_status()
                return resp
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if (
                    exc.response is not None
                    and exc.response.status_code in RETRYABLE_STATUS_CODES
                    and attempt < LLM_MAX_RETRIES
                ):
                    await asyncio.sleep(_compute_retry_delay(exc.response, attempt))
                    continue
                raise
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
                if attempt < LLM_MAX_RETRIES:
                    await asyncio.sleep(_compute_retry_delay(None, attempt))
                    continue
                raise
    if last_exc:
        raise last_exc
    raise RuntimeError("LLM request failed after retries.")


async def _call_gemini(
    project_request: str,
    api_key: str,
    model: str,
    *,
    system_prompt: str = SYSTEM_PROMPT,
    user_prompt: Optional[str] = None,
) -> Dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {"role": "user", "parts": [{"text": user_prompt or build_user_prompt(project_request)}]}
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    resp = await _post_with_retry(url, params={"key": api_key}, payload=payload)
    data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini API returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts)
    return json.loads(_strip_json_fences(text))


async def _call_openai_compatible(
    project_request: str,
    api_key: str,
    model: str,
    base_url: str,
    *,
    system_prompt: str = SYSTEM_PROMPT,
    user_prompt: Optional[str] = None,
) -> Dict[str, Any]:
    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt or build_user_prompt(project_request)},
        ],
    }
    resp = await _post_with_retry(endpoint, headers=headers, payload=payload)
    data = resp.json()

    content = data["choices"][0]["message"]["content"]
    return json.loads(_strip_json_fences(content))


# ---------------------------------------------------------------------------
# Transparent Rule-Based NLP Fallback Analyzer
# ---------------------------------------------------------------------------

VAGUE_EXPRESSIONS: List[Tuple[str, str, str, str, str, str, str]] = [
    # (regex_pattern, display_name, category, explanation, question, severity, suggested_action)
    (
        r"\bmodern\b",
        "Vague visual style ('modern')",
        "Design",
        "The term 'modern' is subjective and does not specify colour palettes, layout references, typography, or UI style.",
        "Can you share 2-3 reference websites or design examples that reflect the 'modern' look you want?",
        "Medium",
        "Collect 2-3 visual reference links and confirm UI style direction before creating wireframes.",
    ),
    (
        r"\b(?:simple|minimal|minimalist|clean)\b",
        "Subjective simplicity expectation",
        "Design",
        "Descriptions like 'simple', 'minimal', or 'clean' do not define which screens, fields, or workflows can be omitted.",
        "What does 'simple/clean' mean for the interface—are there specific sections or steps you want kept minimal?",
        "Medium",
        "Confirm which screens and form fields are essential for Version 1 so design stays focused.",
    ),
    (
        r"\b(?:user[- ]friendly|intuitive|easy[- ]to[- ]use)\b",
        "Unmeasured usability expectation",
        "Quality",
        "Usability terms lack measurable criteria such as target user persona, accessibility standards, or onboarding flow.",
        "Who are the primary users and are there specific usability or accessibility requirements (e.g., mobile-first, WCAG)?",
        "Medium",
        "Define target user personas and measurable usability/accessibility acceptance criteria (e.g., WCAG level or key task flows).",
    ),
    (
        r"\b(?:attractive|beautiful|sleek|stunning|awesome|cool|nice|professional)\b",
        "Subjective aesthetic expectation",
        "Design",
        "Aesthetic adjectives vary widely by taste and require concrete brand guidelines or visual references.",
        "Do you have existing brand guidelines (logo, colours, fonts) or visual inspiration for the aesthetic style?",
        "Low",
        "Request brand guidelines (logo, palette, typography) or visual inspiration prior to UI design.",
    ),
    (
        r"\b(?:asap|a\.s\.a\.p\.|as soon as possible)\b",
        "Ambiguous urgency ('ASAP')",
        "Timeline",
        "'ASAP' expresses urgency without stating a target launch date, milestone schedule, or review turnaround.",
        "What is the exact target launch date or hard deadline you are aiming for?",
        "High",
        "Pin down an exact target launch date and milestone sign-off schedule before estimating or starting work.",
    ),
    (
        r"\b(?:quickly|urgently|urgent|(?<!as\s)soon(?!\s+as\s+possible)|immediately|right away|fast delivery)\b",
        "Ambiguous delivery timeframe",
        "Timeline",
        "Urgency words do not translate into calendar dates, sprint milestones, or delivery phases.",
        "Can you provide a specific delivery date or preferred milestone schedule?",
        "High",
        "Agree on calendar delivery dates and phased Version 1 vs. Phase 2 milestones.",
    ),
    (
        r"\b(?:whenever|flexible\s+timeline|no\s+rush|not\s+urgent|sometime\s+(?:next|this)\s+month|around\s+next\s+month)\b",
        "Open-ended timeline expectation",
        "Timeline",
        "Flexible or open-ended delivery phrasing still needs target review windows to schedule engineering capacity.",
        "Even with a flexible schedule, what target month or milestone review cadence works best for you?",
        "Low",
        "Propose an estimated target delivery window and client review checkpoints for sign-off.",
    ),
    (
        r"\b(?:(?:flexible|open|negotiable|rough|tentative|uncertain|undecided)\s+(?:project\s+)?budget|budget\s+(?:is|remains|can\s+be|will\s+be|seems)?\s*(?:flexible|open|negotiable|tbd|tbc|unclear|not\s+fixed)|low[- ]cost|cheap|affordable|cost[- ]effective|budget[- ]friendly|tight\s+budget|reasonable\s+price)\b",
        "Ambiguous budget expectation",
        "Budget",
        "Qualitative or flexible budget wording does not establish a concrete budget ceiling or engagement model.",
        "What specific budget range or fixed-price ceiling are you targeting for Version 1?",
        "High",
        "Confirm a numeric budget range or phased MVP budget cap before proposing technical architecture.",
    ),
    (
        r"\b(?:fast|high[- ]performance|quick|speedy)\b",
        "Unquantified performance expectation",
        "Technical",
        "Performance expectations were stated without measurable targets such as page load time or concurrent user volume.",
        "Are there expected traffic numbers, concurrent users, or page-load performance targets we should plan for?",
        "Medium",
        "Define quantitative performance targets (expected concurrent users, API latency, or page-load benchmarks).",
    ),
    (
        r"\b(?:scalable|robust|enterprise[- ]grade|seamless)\b",
        "Unquantified architecture quality",
        "Technical",
        "Quality attributes like 'scalable' or 'robust' need concrete user volume, uptime, and growth projections.",
        "What user volume or data growth do you expect over the next 6-12 months?",
        "Medium",
        "Confirm expected 6-12 month traffic/data volume and uptime targets to right-size infrastructure.",
    ),
    (
        r"\b(?:smart|intelligent|ai[- ]powered|next[- ]gen|cutting[- ]edge|world[- ]class|best[- ]in[- ]class)\b",
        "Unscoped smart/AI capability claim",
        "Technical",
        "Buzzwords like 'smart' or 'AI-powered' lack concrete definitions of inputs, automated outputs, accuracy, and fallback behavior.",
        "Which exact manual task should be automated or AI-assisted, and what inputs/outputs are expected?",
        "High",
        "Specify concrete functional inputs, expected model/automation outputs, and manual fallback rules.",
    ),
    (
        r"\b(?:many|lots\s+of|several|multiple|plenty\s+of|unlimited|various)\s+(?:pages|users|features|integrations|modules|screens|products)\b",
        "Unquantified scope volume",
        "Scope",
        "Open-ended volume words ('many', 'several', 'unlimited') leave deliverable boundaries undefined for estimation.",
        "Approximately how many specific pages, modules, or user types should be scoped for Version 1?",
        "High",
        "Convert open-ended quantities into an explicit Version 1 count or cap for pages, integrations, and roles.",
    ),
    (
        r"\b(?:etc\.?|and more|and so on|similar features|all features|basic features)\b",
        "Open-ended scope wording",
        "Scope",
        "Open-ended phrasing leaves feature boundaries undefined and creates a high risk of scope creep.",
        "Could you list the exact features required for Version 1 so nothing is left implied by open-ended wording?",
        "High",
        "Replace open-ended phrasing with an explicit, itemized Version 1 feature checklist signed off by the client.",
    ),
    (
        r"\b(?:mobile[- ]friendly|responsive)\b",
        "Unspecified device support scope",
        "Design",
        "Device responsiveness was mentioned without clarifying target breakpoints, mobile browsers, or mobile-specific layouts.",
        "Which devices and screen sizes are highest priority (desktop, tablet, mobile browsers)?",
        "Medium",
        "Confirm priority screen sizes and target browsers for responsive QA testing.",
    ),
    (
        r"\b(?:unlimited\s+revisions?|free\s+lifetime\s+(?:updates?|support|maintenance)|all\s+future\s+(?:changes|features)|any\s+other\s+(?:features?|changes?)\s+needed)\b",
        "Open-ended scope commitment",
        "Scope",
        "Unbounded post-delivery or unlimited-revision wording creates ongoing scope-creep exposure without fixed boundaries.",
        "Can we define a fixed revision count and separate ongoing maintenance/future features into a distinct support agreement?",
        "High",
        "Cap revision rounds and separate post-launch support or future enhancements from Version 1 scope.",
    ),
]

TECH_PATTERNS: List[Tuple[str, str]] = [
    (r"\bhtml5?\b", "HTML"),
    (r"\bcss3?\b", "CSS"),
    (r"\btailwind(?:\s*css)?\b", "Tailwind CSS"),
    (r"\bbootstrap\b", "Bootstrap"),
    (r"\bjquery\b", "jQuery"),
    (r"\bajax\b", "AJAX"),
    (r"\breact(?:\.js)?\b", "React"),
    (r"\bnext\.?js\b", "Next.js"),
    (r"\bvite\b", "Vite"),
    (r"\bvue(?:\.js)?\b", "Vue.js"),
    (r"\bangular\b", "Angular"),
    (r"\bsvelte(?:kit)?\b", "Svelte"),
    (r"\bjavascript\b", "JavaScript"),
    (r"\btypescript\b", "TypeScript"),
    (r"\bpython\b", "Python"),
    (r"\bfastapi\b", "FastAPI"),
    (r"\bdjango\b", "Django"),
    (r"\bflask\b", "Flask"),
    (r"\bnode\.?js\b", "Node.js"),
    (r"\bexpress(?:\.js)?\b", "Express"),
    (r"\bjava\b", "Java"),
    (r"\bspring\s+boot\b", "Spring Boot"),
    (r"(?<![\w])c\+\+(?![\w])", "C++"),
    (r"(?<![\w])c#", "C#"),
    (r"(?<![\w])\.net(?:\s+core)?\b|\basp\.net\b", ".NET"),
    (r"\bgolang\b", "Go"),
    (r"\brust\b", "Rust"),
    (r"\bdart\b", "Dart"),
    (r"\bphp\b", "PHP"),
    (r"\blaravel\b", "Laravel"),
    (r"\bruby\s+on\s+rails\b", "Ruby on Rails"),
    (r"\bswift(?:ui)?\b", "Swift"),
    (r"\bkotlin\b", "Kotlin"),
    (r"\bmysql\b", "MySQL"),
    (r"\bmariadb\b", "MariaDB"),
    (r"\bphpmyadmin\b", "phpMyAdmin"),
    (r"\bxampp\b", "XAMPP"),
    (r"\bwamp\b", "WAMP"),
    (r"\blamp\b", "LAMP"),
    (r"\bmamp\b", "MAMP"),
    (r"\bapache(?:\s+(?:http\s+)?server)?\b", "Apache"),
    (r"\bnginx\b", "Nginx"),
    (r"\bpostgresql|postgres\b", "PostgreSQL"),
    (r"\bmongodb\b", "MongoDB"),
    (r"\bsqlite\b", "SQLite"),
    (r"\bredis\b", "Redis"),
    (r"\belasticsearch\b", "Elasticsearch"),
    (r"\bsql\s+server\b", "SQL Server"),
    (r"\bsnowflake\b", "Snowflake"),
    (r"\bfirebase\b", "Firebase"),
    (r"\bsupabase\b", "Supabase"),
    (r"\baws\b", "AWS"),
    (r"\b(?:microsoft\s+)?azure\b", "Azure"),
    (r"\bgoogle\s+cloud|\bgcp\b", "Google Cloud"),
    (r"\bdocker\b", "Docker"),
    (r"\bkubernetes\b", "Kubernetes"),
    (r"\bgraphql\b", "GraphQL"),
    (r"\brest\s+api\b", "REST API"),
    (r"\bwordpress\b", "WordPress"),
    (r"\bshopify\b", "Shopify"),
    (r"\bstripe\b", "Stripe"),
    (r"\brazorpay\b", "Razorpay"),
    (r"\bpaypal\b", "PayPal"),
    (r"\btwilio\b", "Twilio"),
    (r"\bsendgrid\b", "SendGrid"),
    (r"\bauth0\b", "Auth0"),
    (r"\bpower\s+bi\b", "Power BI"),
    (r"\btableau\b", "Tableau"),
    (r"\btensorflow\b", "TensorFlow"),
    (r"\bpytorch\b", "PyTorch"),
    (r"\blangchain\b", "LangChain"),
    (r"\bflutter\b", "Flutter"),
    (r"\breact\s+native\b", "React Native"),
]

METADATA_ADMIN_KEYS = {
    "author", "authors", "prepared by", "submitted by", "created by", "written by",
    "developed by", "done by", "submitted to",
    "team", "team name", "team members", "team member", "team details", "project team",
    "group members", "members", "developers", "contributors",
    "student", "students", "student name", "student details", "name of student",
    "name of the student", "candidate name", "roll no", "roll number", "register no",
    "register number", "registration no", "registration number", "reg no", "reg. no",
    "reg number", "enrollment no", "enrollment number", "enrolment no", "usn",
    "hall ticket", "student id", "employee id", "member id",
    "batch", "semester", "branch", "course", "program", "degree", "academic year",
    "academic session", "academic details", "section", "class",
    "mentor", "mentored by", "guide", "project guide", "internal guide", "external guide",
    "guided by", "under the guidance of", "supervisor", "supervised by", "advisor",
    "faculty", "instructor", "reviewer",
    "institution", "college", "college name", "university", "school",
    "department", "department name", "dept", "institute", "institute name",
    "organization", "company", "client", "client name", "contact", "contact details",
    "email", "phone", "date", "document date", "submission date", "date of submission",
    "submitted on", "created on", "version", "document version", "document id", "doc id",
    "ref", "ref no", "reference", "reference id", "status", "confidentiality",
}

PROJECT_TITLE_KEYS = {
    "project title", "project name", "title", "document title", "subject",
    "system name", "application name", "product name", "solution name",
}

ALL_METADATA_KEYS = METADATA_ADMIN_KEYS | PROJECT_TITLE_KEYS | {"budget", "timeline", "deadline", "cost", "note", "notes"}

METADATA_LINE_PREFIX_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(" + "|".join(re.escape(k) for k in sorted(METADATA_ADMIN_KEYS | PROJECT_TITLE_KEYS, key=len, reverse=True)) + r")\s*[:\-]\s*(.+)$",
    flags=re.IGNORECASE,
)

OUT_OF_SCOPE_LINE_RE = re.compile(
    r"\b(?:out\s+of\s+scope|not\s+included|excluded(?:\s+features?)?|exclusions?)\s*[:\-]\s*[^\n]+",
    flags=re.IGNORECASE,
)

# Normalized structural section heading -> semantic context role
STRUCTURAL_HEADING_CONTEXTS: Dict[str, str] = {
    "overview": "overview",
    "project overview": "overview",
    "executive summary": "overview",
    "summary": "overview",
    "introduction": "overview",
    "background": "overview",
    "problem statement": "problem_statement",
    "problem": "problem_statement",
    "problems": "problem_statement",
    "current problem": "problem_statement",
    "current issues": "problem_statement",
    "current system": "problem_statement",
    "existing system": "problem_statement",
    "existing challenges": "problem_statement",
    "pain points": "problem_statement",
    "challenges": "problem_statement",
    "proposed solution": "overview",
    "proposed system": "overview",
    "project description": "overview",
    "project details": "overview",
    "details": "overview",
    "context": "overview",
    "about the project": "overview",
    "scope": "scope",
    "in scope": "scope",
    "project scope": "scope",
    "core scope": "scope",
    "functional requirements": "functional",
    "functional requirement": "functional",
    "scope and functional requirements": "functional",
    "scope functional requirements": "functional",
    "functional and non functional requirements": "functional",
    "functional non functional requirements": "functional",
    "required features": "functional",
    "requested features": "functional",
    "feature list": "functional",
    "key features": "functional",
    "core features": "functional",
    "core requirements": "functional",
    "system requirements": "functional",
    "business requirements": "functional",
    "user requirements": "functional",
    "user stories": "functional",
    "functional specifications": "functional",
    "functional scope": "scope",
    "features": "functional",
    "capabilities": "functional",
    "deliverables": "deliverables",
    "expected deliverables": "deliverables",
    "deliverables list": "deliverables",
    "objectives": "objectives",
    "project objectives": "objectives",
    "goals": "objectives",
    "project goals": "objectives",
    "project goals and objectives": "objectives",
    "business goals": "objectives",
    "expectations": "expectations",
    "client expectations": "expectations",
    "platform expectations": "expectations",
    "design expectations": "design_expectations",
    "ui expectations": "design_expectations",
    "ux expectations": "design_expectations",
    "ui ux expectations": "design_expectations",
    "quality expectations": "design_expectations",
    "non functional requirements": "non_functional",
    "quality attributes": "non_functional",
    "performance": "non_functional",
    "security": "non_functional",
    "security and privacy": "non_functional",
    "technical specifications": "technical",
    "technical specs": "technical",
    "technical requirements": "technical",
    "tech stack": "technical",
    "technology stack": "technical",
    "technologies used": "technical",
    "tools and technologies": "technical",
    "tools & technologies": "technical",
    "software stack": "technical",
    "software requirements": "technical",
    "development tools": "technical",
    "system environment": "technical",
    "platform requirements": "technical",
    "architecture": "technical",
    "system architecture": "technical",
    "proposed technology options": "proposed_technical",
    "proposed technology options not yet approved": "proposed_technical",
    "proposed tech stack": "proposed_technical",
    "technology options": "proposed_technical",
    "tech options": "proposed_technical",
    "suggested technologies": "proposed_technical",
    "recommended technologies": "proposed_technical",
    "candidate technologies": "proposed_technical",
    "database recommendation": "proposed_technical",
    "database recommendations": "proposed_technical",
    "technical recommendation": "proposed_technical",
    "technical recommendations": "proposed_technical",
    "technology recommendation": "proposed_technical",
    "technology recommendations": "proposed_technical",
    "architecture recommendation": "proposed_technical",
    "recommended stack": "proposed_technical",
    "recommended tech stack": "proposed_technical",
    "recommended architecture": "proposed_technical",
    "suggested stack": "proposed_technical",
    "suggested architecture": "proposed_technical",
    "proposed database": "proposed_technical",
    "recommendation": "proposed_technical",
    "team": "metadata_block",
    "team members": "metadata_block",
    "project team": "metadata_block",
    "group members": "metadata_block",
    "team details": "metadata_block",
    "student details": "metadata_block",
    "academic details": "metadata_block",
    "submitted by": "metadata_block",
    "prepared by": "metadata_block",
    "developed by": "metadata_block",
    "done by": "metadata_block",
    "guided by": "metadata_block",
    "under the guidance of": "metadata_block",
    "project guide": "metadata_block",
    "guide details": "metadata_block",
    "authors": "metadata_block",
    "contributors": "metadata_block",
    "institution details": "metadata_block",
    "college details": "metadata_block",
    "department details": "metadata_block",
    "acknowledgement": "metadata_block",
    "acknowledgements": "metadata_block",
    "target audience": "roles",
    "user roles": "roles",
    "roles": "roles",
    "roles and permissions": "roles",
    "stakeholders": "roles",
    "personas": "roles",
    "actors": "roles",
    "constraints": "constraints",
    "constraints and assumptions": "constraints",
    "timeline": "timeline",
    "schedule": "timeline",
    "milestones": "timeline",
    "budget": "budget",
    "budget and timeline": "constraints",
    "timeline and budget": "constraints",
    "release plan": "phases",
    "phases": "phases",
    "phase 1": "scope",
    "mvp": "scope",
    "phase 2": "future_phase",
    "future scope": "future_phase",
    "future enhancements": "future_phase",
    "nice to have": "future_phase",
    "out of scope": "out_of_scope",
    "not included": "out_of_scope",
    "excluded": "out_of_scope",
    "excluded features": "out_of_scope",
    "exclusions": "out_of_scope",
    "unresolved questions": "questions",
    "open questions": "questions",
    "clarification questions": "questions",
    "questions": "questions",
    "questions to confirm": "questions",
    "assumptions": "non_confirmed",
    "risks": "non_confirmed",
    "notes": "non_confirmed",
    "instructions": "non_confirmed",
    "document instructions": "non_confirmed",
    "guidelines": "non_confirmed",
    "submission guidelines": "non_confirmed",
    "how to use": "non_confirmed",
    "template": "non_confirmed",
    "sample": "non_confirmed",
    "sample request": "non_confirmed",
    "sample description": "non_confirmed",
    "sample input": "non_confirmed",
    "example": "non_confirmed",
    "examples": "non_confirmed",
    "reference example": "non_confirmed",
    "suggested features": "non_confirmed",
    "recommended features": "non_confirmed",
    "optional features": "non_confirmed",
    "recommendations": "non_confirmed",
    "estimation": "non_confirmed",
    "cost estimation": "non_confirmed",
    "estimation notes": "non_confirmed",
    "budget assumptions": "non_confirmed",
    "budget assumption": "non_confirmed",
    "cost assumptions": "non_confirmed",
    "cost assumption": "non_confirmed",
    "assumptions and estimates": "non_confirmed",
    "references": "non_confirmed",
    "appendix": "non_confirmed",
    "table of contents": "non_confirmed",
    "acceptance criteria": "acceptance",
    "deployment": "deployment",
    "deployment and maintenance": "deployment",
}

NON_CONFIRMABLE_SECTIONS = {"out_of_scope", "questions", "future_phase", "non_confirmed"}

TABLE_HEADER_WORDS = {
    "item", "field", "feature", "requirement", "requirements", "module", "capability",
    "description", "details", "detail", "status", "priority", "notes", "note",
    "owner", "responsibility", "category", "phase", "release", "value", "type",
    "role", "deliverable", "deliverables", "specification", "specifications",
    "target", "question", "questions", "metric", "metrics", "milestone", "date", "section",
}

NON_DELIVERABLE_GENERIC_NOUNS = {
    "design", "layout", "look", "feel", "look and feel", "style", "aesthetic", "aesthetics",
    "appearance", "ui", "ux", "experience", "interface", "loading", "speed", "performance",
    "delivery", "timeline", "deadline", "schedule", "budget", "cost", "price", "pricing",
    "scope", "details", "requirements", "specifications", "specs", "expectations",
    "overview", "summary", "questions", "open questions", "unresolved questions", "notes",
    "features", "functionality", "criteria", "phase", "release", "stage", "step", "steps",
    "thing", "stuff", "items", "information", "project details", "design expectations",
    "technical specifications", "required features",
    "website completed", "project completed", "app completed", "system completed",
    "work completed", "cost estimate", "pricing estimate", "budget estimate",
}

FEATURE_ONLY_TERMS = {
    "account", "user account", "accounts", "log in", "login", "sign in",
    "sign up", "signup", "logout", "password",
}

NON_AUDIENCE_SYSTEM_NOUNS = {
    "admin", "panel", "dashboard", "portal", "website", "site", "app", "application",
    "system", "platform", "backend", "frontend", "api", "database", "store", "storefront",
    "cart", "checkout", "catalog", "catalogue", "inventory", "shipping", "tracking",
    "payment", "payments", "category", "categories", "module", "workflow", "interface",
    "server", "service", "browser", "desktop", "mobile", "tablet", "device", "devices",
    "experience", "browsing", "sales", "orders", "products", "items", "listings",
}

PRODUCT_OR_OUTPUT_NOUN_RE = re.compile(
    r"\b(?:"
    r"web\s*site|site|web\s+app(?:lication)?|web\s+portal|portal|platform|system|software|"
    r"app(?:lication)?|mobile\s+app|ios\s+app|android\s+app|desktop\s+app|storefront|store|"
    r"e-commerce|ecommerce|marketplace|saas|crm|erp|cms|lms|api|microservice|service|"
    r"dashboard|admin\s+panel|bot|chatbot|tool|extension|plugin|database|prototype|"
    r"wireframe|mockup|document(?:ation)?|guide|(?:user|training|reference|operations?|technical|installation|deployment|admin)\s+manual|specification|report|pdf|"
    r"spreadsheet|architecture|solution|product"
    r")\b",
    flags=re.IGNORECASE,
)

DELIVERABLE_OUTPUT_OR_MODULE_RE = re.compile(
    r"\b(?:"
    r"web\s*sites?|sites?|web\s+app(?:lication)?s?|web\s+portals?|portals?|platforms?|systems?|software|"
    r"app(?:lication)?s?|mobile\s+apps?|ios\s+apps?|android\s+apps?|desktop\s+apps?|storefronts?|stores?|"
    r"e-commerce|ecommerce|marketplaces?|saas|crm|erp|cms|lms|apis?|microservices?|services?|"
    r"dashboards?|panels?|bots?|chatbots?|tools?|extensions?|plugins?|databases?|prototypes?|"
    r"wireframes?|mockups?|documents?|documentation|guides?|(?:user|training|reference|operations?|technical|installation|deployment|admin)\s+manuals?|specifications?|specs?|reports?|pdfs?|"
    r"spreadsheets?|architecture|solutions?|products?|"
    r"galler(?:y|ies)|tracking|functionality|forms?|checkouts?|carts?|catalogs?|inventory|analytics|"
    r"integrations?|migrations?|workflows?|modules?|pipelines?|scripts?|datasets?|schemas?|interfaces?|"
    r"bookings?|scheduling|messaging|notifications?|search|filter(?:ing)?|exports?|imports?|auth(?:entication)?|"
    r"payments?|billing|invoicing|charts?|widgets?|chat|uploads?|downloads?|sync(?:hronization)?"
    r")\b",
    flags=re.IGNORECASE,
)

# Standalone outputs (mobile/desktop apps, docs, explicitly separated portals) allowed as additional deliverables in structured specs
INDEPENDENT_DELIVERABLE_OUTPUT_RE = re.compile(
    r"\b(?:"
    r"ios\s+app|android\s+app|mobile\s+app|desktop\s+app|cli\s+tool|browser\s+extension|"
    r"rest\s+api|graphql\s+api|api\s+(?:documentation|docs|spec(?:ification)?)|"
    r"deployment\s+guide|user\s+(?:guide|manual)|cost\s+estimate\s+(?:document|report|pdf)|"
    r"figma\s+(?:prototype|designs?|wireframes?)|design\s+system"
    r")\b",
    flags=re.IGNORECASE,
)

NON_AUDIENCE_STAGE_OR_TEAM_WORDS = {
    "release", "releases", "phase", "phases", "version", "versions", "stage", "stages",
    "sprint", "sprints", "iteration", "iterations", "milestone", "milestones",
    "mvp", "beta", "alpha", "pilot", "launch", "rollout", "deployment", "demo",
    "prototype", "v1", "v2", "v3", "q1", "q2", "q3", "q4",
    "week", "weeks", "month", "months", "year", "years", "quarter", "quarters",
    "reference", "example", "examples", "comparison", "clarification", "confirmation",
    "approval", "review", "scope", "timeline", "budget", "deadline",
    "developers", "engineers", "programmers", "coders",
}

NON_AUDIENCE_STAGE_MODIFIERS = {
    "first", "second", "third", "initial", "final", "next", "upcoming",
    "current", "early", "late", "future", "phase", "version", "beta", "alpha", "release",
}


def _normalize_heading_text(raw: str) -> str:
    cleaned = re.sub(r"^(?:#{1,6}\s*|\d+(?:\.\d+)*[.)]\s*|section\s+\d+\s*[:.\-]?\s*)", "", (raw or "").strip(), flags=re.IGNORECASE)
    cleaned = cleaned.rstrip(" :.-")
    return re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()


def _classify_structural_heading(line: str) -> Optional[str]:
    """Return semantic section key if line is a standalone structural heading/section label, else None."""
    s = (line or "").strip()
    if not s or len(s) > 85:
        return None
    norm = _normalize_heading_text(s)
    if norm in STRUCTURAL_HEADING_CONTEXTS:
        return STRUCTURAL_HEADING_CONTEXTS[norm]
    # Also detect explicit Markdown headings or colon-terminated short structural labels (not key: value sentences)
    if re.match(r"^#{1,6}\s+\S", s) and len(norm.split()) <= 6:
        return "generic_heading"
    if re.match(r"^\d+(?:\.\d+)+\s+[A-Za-z][A-Za-z\s/&\-]{2,45}$", s):
        return "generic_heading"
    if s.endswith(":") and len(norm.split()) <= 5 and not re.search(r"\b(?:build|create|users?|must|shall|can|will|should)\b", norm):
        return "generic_heading"
    return None


def _is_structural_heading_or_label(text_val: str) -> bool:
    """True only for unambiguous structural document headings/labels (not valid feature phrases like 'roles and permissions')."""
    s = (text_val or "").strip()
    if not s or len(s) > 85:
        return False
    norm = _normalize_heading_text(s)
    unambiguous_headings = {
        "overview", "project overview", "executive summary", "summary", "introduction",
        "background", "problem statement", "project description", "project details", "details",
        "about the project", "scope", "in scope", "project scope", "core scope",
        "functional requirements", "functional requirement", "required features",
        "requested features", "feature list", "key features", "core features",
        "core requirements", "system requirements", "business requirements", "user requirements",
        "user stories", "functional specifications", "functional scope",
        "expected deliverables", "deliverables list", "project objectives",
        "project goals", "project goals and objectives", "business goals",
        "expectations", "client expectations", "platform expectations", "design expectations",
        "ui expectations", "ux expectations", "ui ux expectations", "quality expectations",
        "non functional requirements", "quality attributes", "technical specifications",
        "technical specs", "technical requirements", "system architecture",
        "platform requirements", "budget and timeline", "timeline and budget",
        "constraints and assumptions",
        "unresolved questions", "open questions", "clarification questions", "questions",
        "questions to confirm", "out of scope", "not included", "excluded features",
        "exclusions", "future scope", "future enhancements", "table of contents",
        "references", "appendix", "acceptance criteria",
    }
    if norm in unambiguous_headings:
        return True
    if re.match(r"^#{1,6}\s+\S", s) and len(norm.split()) <= 6:
        return True
    if re.match(r"^\d+(?:\.\d+)+\s+[A-Za-z][A-Za-z\s/&\-]{2,45}$", s):
        return True
    if s.endswith(":") and len(norm.split()) <= 5 and not re.search(r"\b(?:build|create|users?|must|shall|can|will|should)\b", norm):
        return True
    return False


def _is_table_header_row(line: str) -> bool:
    """Detect extracted pipe-delimited table header rows like 'Feature | Priority | Status'."""
    s = (line or "").strip()
    if "|" not in s:
        return False
    if re.match(r"^(?:\|?\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$", s):
        return True
    cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
    if len(cells) < 2 or any(len(c.split()) > 3 for c in cells):
        return False
    header_hits = sum(
        1 for c in cells if re.sub(r"[^a-z\s]+", "", c.lower()).strip() in TABLE_HEADER_WORDS
    )
    return header_hits >= 2 or (header_hits == len(cells))


def _is_false_audience_phrase(aud: str) -> bool:
    """Reject release stages, project phases, system modules, timelines, and dev teams mistakenly parsed as target audiences."""
    words = [w.lower().strip(".,:;-") for w in (aud or "").split() if w.strip(".,:;-")]
    if not words:
        return True
    if words[0] in NON_AUDIENCE_FIRST_WORDS or words[0] in NON_AUDIENCE_STAGE_MODIFIERS:
        return True
    if any(w in NON_AUDIENCE_STAGE_OR_TEAM_WORDS for w in words):
        return True
    if words[-1] in NON_AUDIENCE_SYSTEM_NOUNS:
        return True
    if all(w in NON_AUDIENCE_SYSTEM_NOUNS or w in {"the", "a", "an", "our", "online"} for w in words):
        return True
    if re.match(r"^(?:phase|version|v|stage|sprint|milestone|release)\s*\d+$", " ".join(words), re.I):
        return True
    if words[-1] == "team" and any(
        m in words[:-1] for m in {"development", "dev", "engineering", "design", "qa", "testing", "project", "our", "the"}
    ):
        return True
    return False


_TRAILING_RELEASE_STAGE_RE = re.compile(
    r"\s+for\s+(?:the\s+)?(?:(?:first|second|third|initial|next|final|upcoming|beta|alpha)\s+(?:release|phase|version|launch)|"
    r"phase\s*\d+|version\s*\d+|v\d+|mvp)\b.*$",
    flags=re.IGNORECASE,
)


def _is_non_deliverable_phrase(phrase: str) -> bool:
    """Return True if phrase is only a heading, generic completion phrase, vague quality phrase, feature fragment, or non-doc cost estimate."""
    cleaned = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-")).lower()
    if not cleaned or len(cleaned) < 3:
        return True
    if cleaned.endswith("?") or _is_structural_heading_or_label(cleaned) or _is_table_header_row(cleaned):
        return True
    if cleaned in NON_DELIVERABLE_GENERIC_NOUNS:
        return True
    # Completion status phrases without real output framing (e.g., "Website completed", "Project finished ASAP")
    if re.match(
        r"^(?:the\s+)?(?:website|project|app|application|site|system|portal|platform|store|work|everything)\s+"
        r"(?:completed|finished|done|ready|delivered)(?:\s+asap|\s+soon.*)?$",
        cleaned,
    ):
        return True
    # Cost / pricing estimates unless explicitly requested as a separate document/output
    if re.search(r"\b(?:cost|price|pricing|budget)\s+(?:estimates?|quotes?|ballpark)\b", cleaned) and not re.search(
        r"\b(?:document|doc|report|pdf|spreadsheet|sheet|proposal|deliverable)\b", cleaned
    ):
        return True
    # Pure quality/aesthetic noun phrases (e.g. "aesthetic look", "visual style", "color palette", "loading speed")
    if re.match(
        r"^(?:[a-z]+\s+){0,2}(?:aesthetic|look|feel|style|appearance|palette|tone|tones|colors?|colours?|vibe|responsiveness|speed|loading)$",
        cleaned,
    ):
        return True
    # Pure release stage / phase descriptions
    if re.match(
        r"^(?:in\s+|for\s+|during\s+)?(?:(?:first|second|third|initial|next|final|beta|alpha)\s+(?:release|phase|version|launch|rollout)|"
        r"phase\s*\d+|version\s*\d+|v\d+|mvp|beta\s+release)(?:\s+(?:launch|release|rollout|phase|milestone))?(?:\s+(?:for|in|with|on)\s+.+)?$",
        cleaned,
    ):
        return True
    return False


def _is_non_output_brand_or_label(
    title: str,
    original_request: str,
    evidence: Optional[str] = None,
) -> bool:
    """Reject brand/client names, metadata values, and bare labels lacking deliverable/output semantics."""
    cleaned = re.sub(r"\s+", " ", (title or "").strip(" .,:;-"))
    if not cleaned:
        return True
    low = cleaned.lower()
    if low in NON_PRODUCT_DELIVERABLE_TERMS or low in FEATURE_ONLY_TERMS:
        return True
    if METADATA_LINE_PREFIX_RE.match(cleaned) or _is_non_deliverable_phrase(cleaned):
        return True
    if original_request and re.search(
        rf"(?:^|[\n.!?]\s*)(?:the\s+)?{re.escape(cleaned)}\s+(?:wants?|needs?|requires?|is\s+looking|seeks?|would\s+like|plans?|hopes?)\b",
        original_request,
        flags=re.IGNORECASE,
    ):
        return True
    if original_request and re.search(
        rf"(?:^|\n)\s*(?:company|brand|client|business|organization|org|customer\s+name|team|owner|author|contact)\s*[:\-]\s*{re.escape(cleaned)}(?:\s|$|[,.])",
        original_request,
        flags=re.IGNORECASE,
    ):
        return True
    if len(cleaned.split()) <= 5 and not DELIVERABLE_OUTPUT_OR_MODULE_RE.search(cleaned):
        ev_text = (evidence or "").strip()
        if not ev_text or not PRODUCT_OR_OUTPUT_NOUN_RE.search(ev_text):
            return True
    return False


QUALITY_EXPECTATION_TERMS = {
    "fast", "faster", "quick", "quicker", "speedy", "secure", "safer", "safe",
    "convenient", "organized", "well-organized", "well organized", "structured",
    "user-friendly", "user friendly", "easy-to-use", "easy to use", "easy",
    "intuitive", "simple", "simpler", "clean", "cleaner", "modern", "attractive",
    "beautiful", "sleek", "smooth", "smoother", "reliable", "efficient", "effective",
    "responsive", "scalable", "flexible", "accurate", "accessible", "professional",
    "robust", "seamless", "transparent", "better", "improved", "paperless",
    "hassle-free", "hassle free",
}

_FUNCTIONAL_VERB_OR_MODULE_GUARD_RE = re.compile(
    r"\b(?:login|log\s+in|sign\s+in|sign\s+up|auth(?:entication)?|password|account|cart|checkout|"
    r"payment|pay|billing|book(?:ing)?|track(?:ing)?|attendance|search|filter|sort|upload|download|"
    r"export|import|notify|notification|alert|message|chat|report|dashboard|analytics|admin|"
    r"database|api|webhook|encrypt(?:ion)?|aes|rbac|2fa|mfa|gdpr|hipaa|catalog|inventory|shipping|"
    r"gallery|contact\s+form|crud|create|edit|update|delete|submit|approve|schedule|generate|manage|view)\b",
    flags=re.IGNORECASE,
)


QUALITY_ATTRIBUTE_NOUNS = {
    "performance", "security", "usability", "reliability", "scalability",
    "maintainability", "availability", "accessibility", "efficiency", "convenience",
    "organization", "speed", "responsiveness", "consistency", "stability", "quality",
}


def _is_pure_quality_expectation_phrase(phrase: str) -> bool:
    """Return True if phrase only expresses qualitative adjectives or unquantified quality attributes rather than a concrete product or feature."""
    raw = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-!?"))
    if not raw or len(raw) < 3:
        return False
    if re.search(r"\d", raw) or _FUNCTIONAL_VERB_OR_MODULE_GUARD_RE.search(raw):
        return False
    norm = raw.lower()
    if norm in QUALITY_EXPECTATION_TERMS or norm in QUALITY_ATTRIBUTE_NOUNS:
        return True
    if re.match(r"^(?:ease\s+of\s+use|user\s+experience|high\s+quality|data\s+security)$", norm):
        return True
    is_copular_quality_stmt = bool(
        re.match(
            r"^(?:the\s+)?(?:system|platform|website|site|web\s+app|application|app|portal|software)\s+"
            r"(?:must|should|will|can|could|needs?\s+to|has\s+to|is|are)\s+(?:be|feel|look|remain|stay|become)\b",
            norm,
        )
    )
    # Never classify a noun phrase naming an actual product deliverable (e.g. 'modern, attractive website') as quality-only
    if PRODUCT_OR_OUTPUT_NOUN_RE.search(raw) and not is_copular_quality_stmt:
        return False
    stripped = norm
    if is_copular_quality_stmt:
        stripped = re.sub(
            r"^(?:the\s+)?(?:system|platform|website|site|web\s+app|application|app|portal|software)\s+"
            r"(?:must|should|will|can|could|needs?\s+to|has\s+to|is|are)\s+(?:be|feel|look|remain|stay|become)\b",
            " ",
            stripped,
        )
    stripped = re.sub(
        r"\b(?:interface|ui|ux|design|process|workflow|experience|operation|navigation|access|way|manner)\b",
        " ",
        stripped,
    )
    stripped = re.sub(
        r"\b(?:must|should|will|can|could|needs?\s+to|has\s+to|be|feel|look|remain|stay|become|keep|make|it|is|are|"
        r"high|higher|good|strong|great|max|maximum|ease|more|very|highly|extremely|really|also|and|or|to|of|for|a|an|the|in|with)\b",
        " ",
        stripped,
    )
    parts = [p.strip(" ,.;:-") for p in re.split(r"[,;/]+|\s+", stripped) if p.strip(" ,.;:-")]
    if not parts:
        return False
    qual_hits = sum(
        1
        for p in parts
        if p in QUALITY_EXPECTATION_TERMS
        or p in QUALITY_ATTRIBUTE_NOUNS
        or p in {"friendly", "use", "organized", "based"}
    )
    return qual_hits == len(parts)


def _is_pure_tech_phrase(phrase: str) -> bool:
    """Return True if phrase only lists technology/tool names (e.g. 'HTML', 'CSS', 'XAMPP') without functional action."""
    cleaned = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-"))
    if not cleaned:
        return False
    rem = cleaned
    for pat, _ in TECH_PATTERNS:
        rem = re.sub(pat, " ", rem, flags=re.IGNORECASE)
    rem = re.sub(
        r"\b(?:and|or|with|using|built|on|via|in|technology|technologies|tech|stack|frontend|backend|database|"
        r"server|local|tools?|plain|vanilla|standard|modern|relational|nosql|either|options?|approved|suggested|"
        r"recommended|proposed|candidates?|not|yet|preferred)\b",
        " ",
        rem,
        flags=re.IGNORECASE,
    )
    rem = re.sub(r"[,;/+&()\-\s]+", "", rem)
    return len(rem) == 0


def _is_problem_or_current_state_clause(phrase: str) -> bool:
    """Detect problem-statement adjectives and current pre-software pain-point descriptions so they never become requested features."""
    raw = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-!?")).lower()
    if not raw or len(raw) < 3:
        return False
    if re.search(
        r"\b(?:error[- ]prone|time[- ]consuming|tedious|inefficient|outdated|paper[- ]based|"
        r"currently\s+(?:uses?|relies?|manages?|operates?|tracks?|charges?|spends?|pays?|maintains?)|"
        r"manual\s+(?:checking|process|processes|work|entry|entries|tracking|registers?|records?|logs?|ledgers?)|"
        r"hard\s+to\s+(?:track|find|manage|search|maintain)|difficult\s+to\s+(?:track|find|manage|search)|"
        r"prone\s+to\s+(?:errors?|mistakes?|delays?)|lack\s+of\s+(?:automation|visibility|tracking)|"
        r"causes?\s+(?:delays?|errors?))\b",
        raw,
    ):
        return True
    stripped = re.sub(r"\b(?:is|are|was|were|too|very|and|or|process|work)\b", " ", raw)
    tokens = [t.strip(".,;:-") for t in re.split(r"[,/\s]+", stripped) if t.strip(".,;:-")]
    if tokens and all(
        t in {"slow", "slower", "error-prone", "error", "prone", "manual", "tedious", "outdated", "inefficient", "paper-based", "consuming", "time-consuming"}
        for t in tokens
    ):
        return True
    return False


def _is_database_storage_clause(phrase: str) -> bool:
    """Return True if phrase describes backend database infrastructure/recommendations rather than a user-facing product deliverable."""
    raw = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-")).lower()
    if not raw:
        return False
    if not re.search(r"\b(?:databases?|rdbms|schema|data\s+model|tables?)\b", raw):
        return False
    # If explicitly naming an interactive product alongside database, allow as product deliverable
    if re.search(
        r"\b(?:web\s*site|site|web\s+app(?:lication)?|web\s+portal|portal|platform|dashboard|"
        r"storefront|marketplace|mobile\s+app|desktop\s+app|management\s+system|software\s+system|software\s+solution)\b",
        raw,
    ):
        return False
    return bool(
        re.match(
            r"^(?:(?:(?:the\s+)?system\s+(?:needs?|requires?|uses?|includes?)\s+)|"
            r"(?:use|build|create|design|implement|choose|select|adopt|a|an|the|recommended|proposed|suggested)\s+){0,4}"
            r"(?:[\w-]+\s+){0,3}(?:databases?|rdbms|database\s+(?:schema|design|architecture|engine|recommendation|layer|tier|backend))\b.*$",
            raw,
        )
    )


def _is_recommendation_or_advisory_clause(phrase: str) -> bool:
    """Detect advisory recommendations, rationale clauses, or estimation commentary rather than confirmed requirements."""
    raw = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-")).lower()
    if not raw or len(raw) < 3:
        return False
    return bool(
        re.search(
            r"^(?:recommendation|recommended|suggested|advisory|rationale|assumption|estimation)\s*[:\-]|"
            r"\b(?:we\s+(?:recommend|suggest|advise)|it\s+is\s+(?:recommended|advised|suggested)|"
            r"(?:can|could|may)\s+be\s+used\s+to\s+estimate|used\s+to\s+estimate|for\s+estimation\s+only|"
            r"not\s+yet\s+(?:approved|finalized|finalised|decided|confirmed)|is\s+recommended\s+(?:to|for))\b",
            raw,
        )
    )


def _is_proposed_or_unapproved_tech_line(line_text: str, line_ctx: str = "") -> bool:
    """Detect unapproved, tentative, or mutually exclusive ('X or Y') technology options."""
    if line_ctx == "proposed_technical":
        return True
    s = re.sub(r"\s+", " ", (line_text or "").strip())
    if not s:
        return False
    if re.search(
        r"\b(?:not\s+(?:yet\s+)?approved|unapproved|proposed\s+(?:technology|tech|options?|stack)|"
        r"technology\s+options?|tech\s+options?|option\s+for|subject\s+to\s+approval|"
        r"to\s+be\s+(?:decided|approved|chosen|selected|confirmed)|could\s+use|may\s+use|either\b[^.\n;]{1,60}\bor\b)\b",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    # Detect explicit alternative choice lists among known technologies (e.g. 'React or Angular', 'MySQL or PostgreSQL')
    if re.search(r"\bor\b", s, flags=re.IGNORECASE):
        tech_matches = []
        for pat, _ in TECH_PATTERNS:
            for tm in re.finditer(pat, s, flags=re.IGNORECASE):
                tech_matches.append((tm.start(), tm.end()))
        if len(tech_matches) >= 2:
            tech_matches.sort()
            for idx in range(len(tech_matches) - 1):
                between = s[tech_matches[idx][1] : tech_matches[idx + 1][0]]
                if re.search(r"\bor\b", between, flags=re.IGNORECASE):
                    return True
    return False


def _is_academic_or_admin_metadata_line(text_val: str) -> bool:
    """Detect team rosters, student names, registration numbers, colleges, departments, and project guide lines."""
    s = re.sub(r"\s+", " ", (text_val or "").strip())
    if not s:
        return False
    if METADATA_LINE_PREFIX_RE.match(s):
        return True
    if re.match(
        r"^(?:[-*•]\s*)?(?:guided|mentored|supervised|submitted|prepared|developed|done)\s+by\b",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    if re.search(r"\bunder\s+the\s+guidance\s+of\b", s, flags=re.IGNORECASE):
        return True
    if re.search(
        r"\b(?:reg(?:ister|istration)?\.?\s*(?:no\.?|number|#)|roll\s*(?:no\.?|number)|enrol(?:l)?ment\s*(?:no\.?|number)|usn|hall\s+ticket)\b",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    # Student / academic ID codes like 21CS045, 7376222IT101, 2021CSE042 alongside a name/bullet
    has_software_action = bool(
        re.search(
            r"\b(?:build|create|develop|design|implement|portal|website|web\s+app|application|software|login|dashboard|tracking|manage|store|e-commerce|ecommerce|api)\b",
            s,
            flags=re.IGNORECASE,
        )
    )
    if not has_software_action:
        if re.search(r"\b\d{2,4}[A-Z]{2,5}\d{2,5}\b|\b[A-Z]{2,5}\d{4,}\b", s):
            return True
        if re.match(r"^(?:[-*•]\s*)?(?:department|dept\.?)\s+of\s+[a-z]", s, flags=re.IGNORECASE):
            return True
        if re.search(
            r"\b(?:engineering\s+college|college\s+of\s+(?:engineering|technology|arts|science)|"
            r"institute\s+of\s+technology|polytechnic)\b",
            s,
            flags=re.IGNORECASE,
        ):
            return True
        if re.search(
            r"\b(?:project\s+guide|internal\s+guide|external\s+guide|assistant\s+professor|associate\s+professor|\bhod\b|head\s+of\s+(?:the\s+)?department)\b",
            s,
            flags=re.IGNORECASE,
        ):
            return True
        # Pipe-delimited table rows containing student/team metadata or emails
        if "|" in s and re.search(r"@|\b(?:cse|ece|it|mech|civil|eee|semester|batch|guide|dept)\b", s, flags=re.I):
            return True
    return False


def _is_ungrounded_assumed_dependency(claim: str, evidence: str) -> bool:
    """
    Prevent inferred advisory dependencies (RBAC, cloud storage, password recovery, webhooks,
    captcha/spam protection) from being promoted into Confirmed requirements unless explicitly mentioned.
    """
    c_low = (claim or "").lower()
    ev_low = (evidence or "").lower()
    guards = [
        (
            r"\b(?:rbac|role[- ]based\s+(?:access|permissions?)|permissions?\s+matrix)\b",
            r"\b(?:rbac|role[- ]based|roles?\s+and\s+permissions?|permissions?\s+matrix)\b",
        ),
        (
            r"\b(?:cloud\s+storage|object\s+storage|\bs3\b|cloudinary|\bcdn\b|mime\s+validation|file\s+size\s+limits?)\b",
            r"\b(?:cloud\s+storage|object\s+storage|storage\s+bucket|\bs3\b|cloudinary|\bcdn\b|mime|file\s+size\s+limit)\b",
        ),
        (
            r"\b(?:password\s+recovery|forgot\s+password|password\s+reset)\b",
            r"\b(?:password\s+recovery|forgot\s+password|password\s+reset|reset\s+password)\b",
        ),
        (
            r"\b(?:webhook\s+verification)\b",
            r"\bwebhooks?\b",
        ),
        (
            r"\b(?:captcha|recaptcha|turnstile|spam\s+protection)\b",
            r"\b(?:captcha|recaptcha|turnstile|spam\s+protection|anti[- ]spam)\b",
        ),
    ]
    for claim_pat, ev_pat in guards:
        if re.search(claim_pat, c_low) and not re.search(ev_pat, ev_low):
            return True
    return False


def _is_instruction_or_sample_line(text_val: str) -> bool:
    """Detect template instructions, form guidelines, placeholders, and illustrative sample descriptions."""
    s = re.sub(r"\s+", " ", (text_val or "").strip())
    if not s:
        return False
    if re.match(
        r"^(?:[-*•]\s*)?(?:instructions?|document\s+instructions?|guidelines?|submission\s+guidelines?|"
        r"how\s+to\s+use(?:\s+this\s+template)?|template\s+(?:note|instructions?)|"
        r"note\s+to\s+(?:client|author|reviewer|user|applicant)|"
        r"sample(?:\s+(?:request|description|input|project|output|brief|response|example))?|"
        r"example(?:\s+(?:request|description|input|project|output))?)\s*[:\-]\s*.+$",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    if re.match(
        r"^(?:[-*•]\s*)?(?:for\s+example|for\s+instance|e\.g\.)\s*[,:\-]\s*.+$",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    if re.match(
        r"^(?:[-*•]\s*)?(?:please\s+)?(?:fill\s+in|describe\s+your|enter\s+your|provide\s+a\s+brief\s+description|"
        r"list\s+your|leave\s+blank\s+if|do\s+not\s+edit|replace\s+this(?:\s+text)?\s+with|attach\s+relevant)\b",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    if re.match(r"^(?:\[(?:insert|enter|add|describe|your)[^\]]{2,}\]|<(?:insert|enter|add|your)[^>]{2,}>|\{\{[^}]{2,}\}\})$", s, flags=re.IGNORECASE):
        return True
    return False


def _is_hypothetical_or_suggestion_clause(text_val: str) -> bool:
    """Return True when phrasing expresses tentative suggestions, guesses, or hypothetical examples rather than confirmed commitments."""
    s = re.sub(r"\s+", " ", (text_val or "").strip())
    if not s:
        return False
    return bool(
        re.search(
            r"\b(?:maybe|perhaps|ideally|optionally|if\s+possible|nice[- ]to[- ]have|could\s+consider|"
            r"might\s+(?:want|need|also|be\s+useful|be\s+helpful)|may\s+(?:want|need|also|consider)|"
            r"suggested?\s+(?:feature|features|option|tool|approach)|recommended?\s+(?:for\s+future|option|addition)|"
            r"would\s+be\s+(?:nice|great|helpful|good)\s+to|in\s+a\s+later\s+phase|future\s+consideration)\b",
            s,
            flags=re.IGNORECASE,
        )
    )


_MEANINGLESS_SINGLE_WORDS = {
    "view", "edit", "delete", "create", "update", "approve", "reject", "archive", "assign", "cancel",
    "verify", "publish", "add", "remove", "submit", "save", "close", "open", "send", "receive",
    "name", "email", "phone", "status", "date", "category", "price", "type", "role", "item", "items",
    "daily", "weekly", "monthly", "yearly", "annual", "hourly",
    "pdf", "docx", "txt", "csv", "xlsx", "png", "jpg", "jpeg", "json", "xml",
    "etc", "more", "other", "others", "all", "both", "any", "some", "none", "details", "info",
    "data", "records", "files", "student", "book", "user", "order", "product", "page",
    "slow", "manual", "error-prone", "modern", "faster", "simple", "clean", "flexible",
}

_STANDALONE_SINGLE_WORD_FEATURES = {
    "login", "logout", "auth", "authentication", "search", "filter", "filtering", "sort", "sorting",
    "dashboard", "analytics", "reporting", "reports", "checkout", "payment", "payments", "billing",
    "invoicing", "inventory", "catalog", "catalogue", "notification", "notifications", "chat",
    "messaging", "calendar", "scheduling", "booking", "bookings", "gallery", "uploads", "downloads",
    "export", "import", "backup", "backups", "tracking", "attendance", "cart", "wishlist",
    "review", "reviews", "profile", "profiles", "settings", "rbac", "2fa", "mfa", "sso", "oauth",
    "encryption", "seo", "cms", "crm", "erp", "lms", "api", "gdpr", "hipaa", "ecommerce", "e-commerce",
    "payroll", "telehealth", "sitemap", "responsive", "multi-language", "multilingual", "localization",
}


def _is_meaningless_fragment(phrase: str) -> bool:
    """Reject tiny orphaned words, truncated demonstratives/verbs, negative-only fragments, or dangling connector fragments."""
    cleaned = re.sub(r"\s+", " ", (phrase or "").strip(" .,:;-!?()[]"))
    if not cleaned or len(cleaned) < 3:
        return True
    low = cleaned.lower()
    if re.match(r"^(?:and|or|plus|via|with|by|for|to|from|in|on|at|of|as|into)\b(?:\s+\w{1,12})?$", low) and len(low.split()) <= 2:
        if low.startswith(("and ", "or ", "via ", "with ", "by ", "to ", "from ")):
            return True
    # Reject dangling participle/infinitive/contrast fragments without a complete requirement clause
    if re.match(
        r"^(?:used\s+to\b|used\s+for\b|meant\s+to\b|intended\s+to\b|supposed\s+to\b|expected\s+to\b|"
        r"never\s+(?!expire|delete)|not\s+(?:a|an|the|plain|stored|saved|exposed|shared|sent)\b|"
        r"rather\s+than\b|instead\s+of\b|unlike\b|such\s+as\b|e\.g\.|i\.e\.)",
        low,
    ):
        return True
    # Reject truncated sentences ending on an unresolved demonstrative, article, preposition, or modal/transitive stub
    words = [w.lower().strip(".,:;!?()[]") for w in cleaned.split() if w.strip(".,:;!?()[]")]
    if not words:
        return True
    if words[-1] in {
        "these", "those", "this", "that", "such", "the", "a", "an", "some", "any",
        "my", "our", "their", "your", "its", "make", "makes", "do", "does",
        "should", "must", "can", "will", "could", "would", "shall", "with", "for", "from", "by", "of", "to", "in", "on", "into",
    }:
        return True
    if len(words) == 1:
        w = words[0]
        if w in _MEANINGLESS_SINGLE_WORDS:
            return True
        if w not in _STANDALONE_SINGLE_WORD_FEATURES:
            return True
    # Reject 2-3 word participle+infinitive stubs with no object (e.g. 'Used to estimate', 'Designed to store')
    if len(words) <= 3 and words[0] in {"used", "meant", "intended", "designed", "needed", "required", "built", "made"} and len(words) >= 2 and words[1] == "to":
        return True
    return False


_FALSE_ECOMMERCE_STRIP_RE = re.compile(
    r"\b(?:"
    r"(?:book|library|course|subject|curriculum|journal|research|document|specimen|asset|component|service|talent|employee|patient|medical)\s+(?:catalog(?:ue)?|inventory|products?|stock|records?)|"
    r"(?:catalog(?:ue)?|inventory)\s+(?:of|for)\s+(?:books?|journals?|members?|students?|patients?|courses?|assets?|equipment|rooms?)|"
    r"(?:this|our|the|new|software|digital|final|finished)\s+product|"
    r"product\s+(?:owner|manager|management|requirements?|brief|spec(?:ification)?|roadmap|backlog|scope)|"
    r"delivery\s+(?:of\s+(?:the\s+)?(?:project|software|system|app|website|application|code|mvp|brief)|date|timeline|milestone|phase|schedule)"
    r")\b",
    flags=re.IGNORECASE,
)


def _has_ecommerce_commerce_context(text_low: str) -> bool:
    """True only when project genuinely involves commercial online retail / selling products."""
    cleaned = _FALSE_ECOMMERCE_STRIP_RE.sub(" ", text_low or "")
    if re.search(
        r"\b(?:e-commerce|ecommerce|online\s+store|retail\s+store|online\s+shop|web\s*shop|storefront|"
        r"shopping\s+cart|cart\s+and\s+checkout|add\s+to\s+cart|marketplace|merchandise|sku|"
        r"product\s+variants?|size\s+and\s+color)\b",
        cleaned,
    ):
        return True
    has_commercial_catalog = bool(re.search(r"\b(?:products?|product\s+catalog(?:ue)?|catalog(?:ue)?|inventory)\b", cleaned))
    has_retail_tx = bool(re.search(r"\b(?:cart|checkout|buy|purchase|sell(?:ing)?|customer\s+orders?|online\s+orders?|retail)\b", cleaned))
    return has_commercial_catalog and has_retail_tx


def _has_physical_shipping_context(text_low: str) -> bool:
    """True only when physical goods delivery / carrier shipping applies (never software delivery dates or library lending)."""
    cleaned = _FALSE_ECOMMERCE_STRIP_RE.sub(" ", text_low or "")
    return bool(
        re.search(
            r"\b(?:shipping|ship\s+(?:to|items?|orders?|goods|products?)|courier|parcel|postal|freight|"
            r"delivery\s+(?:tracking|zones?|rates?|regions?|address|charges?))\b",
            cleaned,
        )
    )


def _is_excluded_missing_concept(name: str, category: str, excluded_text: str) -> bool:
    """Return True if a Missing finding concerns a capability or constraint explicitly excluded by the client."""
    excl = (excluded_text or "").lower()
    if not excl.strip():
        return False
    topic = f"{name} {category}".lower()
    concept_patterns = [
        (("payment", "gateway"), r"\b(?:payments?|payment\s+gateway|checkout|billing|stripe|razorpay|paypal|paid)\b"),
        (("authentication", "login", "user role"), r"\b(?:login|log\s+in|auth(?:entication)?|user\s+accounts?|sign[- ]?in|sign[- ]?up|password)\b"),
        (("dashboard", "analytics"), r"\b(?:dashboard|analytics|charts?|metrics|reporting)\b"),
        (("form fields", "submission routing"), r"\b(?:contact\s+form|inquiry\s+form|booking\s+form|forms?)\b"),
        (("notification",), r"\b(?:notifications?|alerts?|reminders?|sms|push)\b"),
        (("shipping",), r"\b(?:shipping|delivery\s+(?:tracking|zones?|rates?|regions?)|carriers?)\b"),
        (("catalog", "inventory"), r"\b(?:inventory|sku|variants?|catalog)\b"),
        (("media volume", "gallery"), r"\b(?:image\s+gallery|photo\s+gallery|gallery|uploads?|media\s+library)\b"),
        (("third-party", "integration"), r"\b(?:third[- ]party|external\s+apis?|webhooks?|integrations?)\b"),
        (("brand assets", "design references"), r"\b(?:brand(?:ing)?|logo|custom\s+design|visual\s+design|design\s+assets?|ui\s+theme|plain\s+ui)\b"),
        (("page count", "sitemap"), r"\b(?:sitemap|page\s+count|multi[- ]page|multiple\s+pages)\b"),
        (("deployment environment",), r"\b(?:hosting|deployment|deploy(?:ed)?|cloud|domain|maintenance)\b"),
        (("delivery date", "timeline"), r"\b(?:fixed\s+deadline|hard\s+deadline|deadline|timeline|launch\s+date)\b"),
        (("budget",), r"\b(?:fixed\s+budget|numeric\s+budget|budget\s+is\s+(?:out\s+of\s+scope|not\s+applicable|n/?a)|no\s+budget|unpaid|non[- ]commercial)\b"),
    ]
    for triggers, excl_re in concept_patterns:
        if any(t in topic for t in triggers) and re.search(excl_re, excl):
            return True
    return False


def _extract_active_scope_text(raw_text: str) -> str:
    """Return active current-scope lines (excluding metadata, headings, instructions, samples, future/optional & out-of-scope sections)."""
    current_scope, _, _ = extract_scope_partitions(raw_text)
    lines_out: List[str] = []
    for raw_ln in current_scope.splitlines():
        st = raw_ln.strip()
        if not st:
            lines_out.append("")
            continue
        if _is_table_header_row(st) or _classify_structural_heading(st) is not None:
            continue
        if _is_academic_or_admin_metadata_line(st) or _is_instruction_or_sample_line(st):
            continue
        lines_out.append(raw_ln)
    return "\n".join(lines_out).strip()


def _find_contextual_evidence(
    original_text: str,
    active_scope_text: str,
    candidate: Optional[str],
) -> Optional[str]:
    """Verify verbatim evidence within the active scope context first before accepting it."""
    if not candidate or not candidate.strip():
        return None
    if active_scope_text:
        matched_active = _find_verbatim_evidence(active_scope_text, candidate)
        if matched_active:
            return _find_verbatim_evidence(original_text, matched_active) or matched_active
        return None
    return _find_verbatim_evidence(original_text, candidate)


_REQ_STOPWORDS = {
    "a", "an", "the", "to", "and", "or", "for", "of", "in", "on", "with", "their", "our",
    "customers", "customer", "users", "user", "clients", "client", "students", "student",
    "teachers", "teacher", "staff", "members", "visitors", "patients", "vendors", "buyers",
    "sellers", "admins", "administrators", "must", "should", "can", "could", "will", "shall",
    "be", "able", "system", "platform", "app", "application", "website", "need", "needs",
}


def _canonical_req_tokens(phrase: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", (phrase or "").lower())
    return {t for t in tokens if len(t) >= 2 and t not in _REQ_STOPWORDS}

MODIFIER_STOPWORDS = {
    "a",
    "an",
    "the",
    "modern",
    "simple",
    "clean",
    "minimal",
    "minimalist",
    "user-friendly",
    "user friendly",
    "easy-to-use",
    "easy to use",
    "intuitive",
    "attractive",
    "beautiful",
    "sleek",
    "professional",
    "nice",
    "good",
    "better",
    "new",
    "custom",
    "basic",
    "full",
    "complete",
    "scalable",
    "fast",
    "faster",
    "quicker",
    "responsive",
    "convenient",
    "organized",
    "well-organized",
    "reliable",
    "efficient",
    "effective",
    "smooth",
    "smoother",
    "secure",
}


BARE_ACTION_VERBS = {
    "search",
    "filter",
    "sort",
    "create",
    "edit",
    "update",
    "delete",
    "manage",
    "view",
    "add",
    "track",
    "import",
    "export",
    "upload",
    "download",
    "share",
    "drag",
    "drop",
    "send",
    "receive",
}

COHESIVE_AND_PAIRS = {
    ("drag", "drop"),
    ("search", "filter"),
    ("sort", "filter"),
    ("roles", "permissions"),
    ("terms", "conditions"),
    ("questions", "answers"),
    ("import", "export"),
    ("upload", "download"),
    ("backup", "restore"),
    ("dark", "light"),
}

TEMPORAL_BY_PATTERN = re.compile(
    r"\s+\bby\s+(?:"
    r"tomorrow|today|tonight|eod|eow|end\s+of\s+(?:the\s+)?(?:week|month|year|day)|"
    r"next\s+(?:week|month|friday|monday|tuesday|wednesday|thursday|saturday|sunday)|"
    r"this\s+(?:week|month|friday|monday|tuesday|wednesday|thursday|saturday|sunday)|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d+\s+(?:days?|weeks?|months?)"
    r")\b.*$",
    flags=re.IGNORECASE,
)

NON_AUDIENCE_FIRST_WORDS = {
    "us",
    "me",
    "you",
    "them",
    "him",
    "her",
    "it",
    "now",
    "free",
    "mobile",
    "web",
    "desktop",
    "speed",
    "performance",
    "scale",
    "scalability",
    "seo",
    "security",
    "auth",
    "authentication",
    "payment",
    "payments",
    "checkout",
    "testing",
    "production",
    "internal",
    "external",
    "example",
    "instance",
    "reference",
    "details",
    "more",
    "now",
    "delivery",
    "launch",
    "release",
    "category",
    "categories",
    "date",
    "status",
    "email",
    "sms",
    "otp",
}

NON_AUDIENCE_PRECEDING_VERBS = {
    "looking",
    "waiting",
    "asking",
    "searching",
    "filtering",
    "designed",
    "built",
    "optimized",
    "optimised",
    "used",
    "ready",
    "scheduled",
    "planned",
    "needed",
    "required",
    "responsible",
    "intended",
}


def _title_case_phrase(phrase: str) -> str:
    cleaned = re.sub(r"\s+", " ", phrase.strip(" .,:;-"))
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def _strip_vague_modifiers(phrase: str) -> str:
    tokens = phrase.strip().split()
    while tokens and tokens[0].lower().strip(",.") in MODIFIER_STOPWORDS:
        tokens.pop(0)
    return " ".join(tokens).strip(" .,:;-")


def _clean_temporal_tail(phrase: str) -> str:
    cleaned = TEMPORAL_BY_PATTERN.sub("", phrase).strip(" .,:;-")
    cleaned = re.split(
        r"\b(?:complete it|finish it|deliver it|needed|asap|quickly|urgently|soon)\b",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" .,:;-")
    return cleaned


def _should_merge_and_pair(left: str, right: str) -> bool:
    left_words = [w.lower() for w in left.strip().split() if w]
    right_words = [w.lower() for w in right.strip().split() if w]
    if not left_words or not right_words:
        return False

    # Cohesive lexical pairs (e.g. "drag and drop builder", "roles and permissions", "search and filter by category")
    if (left_words[-1], right_words[0]) in COHESIVE_AND_PAIRS:
        return True

    # Two bare action verbs sharing a trailing object/preposition ("create and edit tasks", "search and filter by category")
    if (
        len(left_words) == 1
        and left_words[0] in BARE_ACTION_VERBS
        and right_words[0] in BARE_ACTION_VERBS
        and len(right_words) >= 2
    ):
        return True

    return False


def _split_top_level_delimiters(text_chunk: str, split_and_word: bool = False) -> List[str]:
    """Split on top-level commas / '&' / 'plus' / 'as well as' outside parentheses '()'."""
    s = (text_chunk or "").strip()
    if not s:
        return []
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    i = 0
    n = len(s)
    sep_re = re.compile(
        r"^(?:,\s*(?:and\b|or\b)?\s*|\s+(?:plus|as\s+well\s+as"
        + (r"|and" if split_and_word else "")
        + r")\s+|\s*&\s*)",
        flags=re.IGNORECASE,
    )
    while i < n:
        ch = s[i]
        if ch == "(":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == ")":
            if depth > 0:
                depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0:
            m = sep_re.match(s[i:])
            if m:
                piece = "".join(buf).strip()
                if piece:
                    parts.append(piece)
                buf = []
                i += m.end()
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_and_preserving_cohesive(text_chunk: str) -> List[str]:
    """Split on top-level 'and' unless 'and' joins cohesive pairs, shared-object verbs, or short fragments."""
    tokens = _split_top_level_delimiters(text_chunk, split_and_word=True)
    # _split_top_level_delimiters only splits on top-level 'and' / delimiters; re-isolate bare top-level 'and' splits cleanly:
    if len(tokens) <= 1:
        return [text_chunk.strip()] if text_chunk.strip() else []

    merged: List[str] = [tokens[0].strip()]
    for nxt in tokens[1:]:
        nxt_clean = nxt.strip()
        if not nxt_clean:
            continue
        if _should_merge_and_pair(merged[-1], nxt_clean) or _is_meaningless_fragment(nxt_clean):
            merged[-1] = f"{merged[-1]} and {nxt_clean}"
        else:
            merged.append(nxt_clean)
    return merged


def _has_shared_modifier_or_orphan_list(raw_clause: str, candidate_parts: List[str]) -> bool:
    """Detect coordinated lists that share one verb/preposition/noun (e.g. 'daily, weekly, and monthly reports' or 'filter by name, email, or phone')."""
    if len(candidate_parts) <= 1:
        return False
    # If any part starts with 'or ' (exclusive shared option) or is a 1-word generic attribute/verb fragment
    for idx, p in enumerate(candidate_parts):
        cleaned = re.sub(r"^(?:and|or|plus)\s+", "", p.strip(" .,:;-"), flags=re.IGNORECASE).strip()
        if idx > 0 and re.match(
            r"^(?:or|never|not|without|instead\s+of|rather\s+than|unlike|used\s+to|meant\s+to|intended\s+to|such\s+as|e\.g\.)\b",
            cleaned,
            flags=re.IGNORECASE,
        ):
            return True
        if _is_meaningless_fragment(cleaned):
            return True
    # Check if clause uses a shared preposition or infinitive purpose followed by multiple short items
    if re.search(r"\b(?:by|via|for|between|such\s+as|like)\s+[^,()]+,\s*[^,()]+$", raw_clause.strip(), flags=re.IGNORECASE):
        if all(len(p.split()) <= 2 for p in candidate_parts[1:]):
            return True
    if re.search(
        r"\b(?:to\s+(?:store|manage|track|handle|support|display|show|capture|export|process)|"
        r"for\s+(?:storing|managing|tracking|handling)|searchable\s+by|filtered\s+by|sorted\s+by)\b",
        candidate_parts[0],
        flags=re.IGNORECASE,
    ) and all(len(p.split()) <= 5 for p in candidate_parts[1:]):
        return True
    return False


def _split_feature_clauses(clause_text: str) -> List[str]:
    """Split feature clauses cleanly while preserving cohesive 'and', parenthetical groups, and complete coordinated requirements."""
    major_parts = _split_top_level_delimiters(clause_text, split_and_word=False)
    if _has_shared_modifier_or_orphan_list(clause_text, major_parts):
        whole = _clean_temporal_tail(clause_text.strip(" .,:;-"))
        whole = re.sub(r"^(?:an|a|the|some)\s+", "", whole, flags=re.IGNORECASE).strip()
        return [whole] if len(whole) >= 3 else []

    results = []
    for major in major_parts:
        sub_parts = _split_and_preserving_cohesive(major)
        if len(sub_parts) > 1 and any(_is_meaningless_fragment(re.sub(r"^(?:and|or|plus)\s+", "", sp, flags=re.I)) for sp in sub_parts):
            sub_parts = [major]
        for part in sub_parts:
            p = part.strip(" .,:;-")
            p = re.sub(r"^(?:and|or|plus)\s+", "", p, flags=re.IGNORECASE).strip()
            p = re.sub(r"^(?:an|a|the|some)\s+", "", p, flags=re.IGNORECASE).strip()
            p = _clean_temporal_tail(p)
            if len(p) >= 3 and not _is_meaningless_fragment(p):
                results.append(p)
    return results


def _split_product_clauses(product_text: str) -> List[str]:
    """Split multi-clause product requests (e.g. 'an iOS app, Android app, and admin portal') while keeping parentheticals and shared-object lists intact."""
    major_parts = _split_top_level_delimiters(product_text, split_and_word=False)
    if _has_shared_modifier_or_orphan_list(product_text, major_parts):
        whole = _clean_temporal_tail(product_text.strip(" .,:;-"))
        whole = re.sub(r"^(?:an|a|the)\s+", "", whole, flags=re.IGNORECASE).strip()
        return [whole] if len(whole) >= 3 and not _is_meaningless_fragment(whole) else []
    results = []
    for major in major_parts:
        for part in _split_and_preserving_cohesive(major):
            p = part.strip(" .,:;-")
            p = re.sub(r"^(?:and|or|plus)\s+", "", p, flags=re.IGNORECASE).strip()
            p = re.sub(r"^(?:an|a|the)\s+", "", p, flags=re.IGNORECASE).strip()
            p = _clean_temporal_tail(p)
            if len(p) >= 3 and not _is_meaningless_fragment(p):
                results.append(p)
    return results


def run_rule_based_analysis(
    project_request: str,
    *,
    manual_request: Optional[str] = None,
    uploaded_documents: Optional[List[UploadedDocumentPayload]] = None,
) -> AnalyzeResponse:
    """
    Transparent, general-purpose NLP/rule-based requirement analyzer used when no
    LLM API key is configured or when the external LLM service is unavailable.
    Never uses hardcoded responses; dynamically parses any client request and
    extracts verified verbatim substrings from the input.
    """
    text = project_request.strip()
    unwrapped_text = unwrap_soft_line_wraps(text)

    # Separate administrative/document metadata, structural headings, table headers, and non-confirmable sections
    metadata_entries: List[Tuple[str, str, str]] = []  # (key_label, value, verbatim_line)
    metadata_project_title: Optional[str] = None
    active_lines: List[str] = []
    # Tagged active items: (clean_text, section_context)
    section_tagged_lines: List[Tuple[str, str]] = []
    current_section = "general"

    section_inline_prefix_re = re.compile(
        r"^(?:[-*•]\s*)?(?:\d+(?:\.\d+)*[.)]\s*)?("
        r"project\s+(?:overview|summary|description|background|details)|problem\s+statement|"
        r"overview|summary|background|scope|description|objective|goal|expectations|design\s+expectations"
        r")\s*[:\-]\s+(.+)$",
        flags=re.IGNORECASE,
    )
    _proj_title_standalone_label_re = re.compile(
        r"^(?:[-*•]\s*)?(" + "|".join(re.escape(k) for k in sorted(PROJECT_TITLE_KEYS, key=len, reverse=True)) + r")\s*[:\-]\s*$",
        flags=re.IGNORECASE,
    )

    # Fallback: detect standalone document title on the first non-empty line before section headings/metadata
    for raw_line in unwrapped_text.splitlines():
        st_first = re.sub(r"^(?:#{1,6}\s*|\*{2}|\d+\.\s+)", "", raw_line.strip()).strip("* ").strip()
        if not st_first:
            continue
        if (
            not metadata_project_title
            and ":" not in st_first
            and not st_first.endswith((".", "?", "!"))
            and 2 <= len(st_first.split()) <= 10
            and PRODUCT_OR_OUTPUT_NOUN_RE.search(st_first)
            and not _is_database_storage_clause(st_first)
            and not _is_academic_or_admin_metadata_line(st_first)
            and not _is_instruction_or_sample_line(st_first)
            and _classify_structural_heading(st_first) is None
        ):
            metadata_project_title = st_first.strip(" .,:;-")
        break

    raw_unwrapped_lines = unwrapped_text.splitlines()
    saw_blank_in_meta = False
    pending_proj_title_key: Optional[str] = None
    for raw_line in raw_unwrapped_lines:
        stripped_line = raw_line.strip()
        if not stripped_line:
            if current_section == "metadata_block":
                saw_blank_in_meta = True
            active_lines.append("")
            continue

        if pending_proj_title_key is not None:
            cand_title = re.sub(r"^[#*•\-\s]+|[#*•\-\s]+$", "", stripped_line).strip()
            pending_key_used = pending_proj_title_key
            pending_proj_title_key = None
            if (
                cand_title
                and 2 <= len(cand_title.split()) <= 12
                and ":" not in cand_title
                and not _classify_structural_heading(cand_title)
                and not _is_academic_or_admin_metadata_line(cand_title)
            ):
                combined_ev = _find_verbatim_evidence(text, f"{pending_key_used}: {cand_title}") or cand_title
                metadata_entries.append((pending_key_used, cand_title, combined_ev))
                if not metadata_project_title:
                    metadata_project_title = cand_title.strip(" .,:;-")
                continue

        standalone_title_key_m = _proj_title_standalone_label_re.match(stripped_line)
        if standalone_title_key_m:
            pending_proj_title_key = standalone_title_key_m.group(1).strip()
            continue

        if _is_table_header_row(stripped_line):
            continue

        heading_ctx = _classify_structural_heading(stripped_line)
        if heading_ctx is not None:
            current_section = heading_ctx
            saw_blank_in_meta = False
            continue

        if current_section == "problem_statement" and _is_problem_or_current_state_clause(stripped_line):
            continue

        if _is_recommendation_or_advisory_clause(stripped_line):
            continue

        if OUT_OF_SCOPE_LINE_RE.search(stripped_line) or FUTURE_OR_OPTIONAL_LINE_RE.search(stripped_line) or _INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE.search(stripped_line):
            # Strip inline exclusion, future-phase, or optional clauses from current-version active parsing
            cleaned_line = OUT_OF_SCOPE_LINE_RE.sub("", stripped_line)
            cleaned_line = FUTURE_OR_OPTIONAL_LINE_RE.sub("", cleaned_line)
            cleaned_line = _INLINE_FUTURE_OR_OPTIONAL_SENTENCE_RE.sub("", cleaned_line).strip(" .,:;-")
            if cleaned_line and len(cleaned_line) >= 3:
                active_lines.append(cleaned_line)
                section_tagged_lines.append((cleaned_line, current_section))
            continue

        meta_match = METADATA_LINE_PREFIX_RE.match(stripped_line)
        if meta_match:
            m_key = meta_match.group(1).strip()
            m_val = meta_match.group(2).strip()
            if m_val:
                metadata_entries.append((m_key, m_val, stripped_line))
                if m_key.lower() in PROJECT_TITLE_KEYS and not metadata_project_title:
                    metadata_project_title = m_val.strip(" .,:;-")
            continue

        if current_section == "metadata_block":
            is_meta_or_bullet = (
                _is_academic_or_admin_metadata_line(stripped_line)
                or bool(re.match(r"^(?:[-*•]|\d+[.)])\s+", stripped_line))
                or len(stripped_line.split()) <= 5
            )
            if saw_blank_in_meta and not is_meta_or_bullet:
                current_section = "general"
                saw_blank_in_meta = False
            else:
                continue

        if _is_academic_or_admin_metadata_line(stripped_line) or _is_instruction_or_sample_line(stripped_line):
            continue

        # Skip content beneath non-confirmable sections unless an explicit inline active key (e.g. Timeline:, Budget:) resets section context
        if current_section in NON_CONFIRMABLE_SECTIONS:
            if _INLINE_ACTIVE_KEY_RE.match(stripped_line):
                current_section = "general"
            else:
                continue

        inline_m = section_inline_prefix_re.match(stripped_line)
        if inline_m:
            inline_label = _normalize_heading_text(inline_m.group(1))
            inline_ctx = STRUCTURAL_HEADING_CONTEXTS.get(inline_label, current_section)
            current_section = inline_ctx
            line_body = inline_m.group(2).strip()
            active_lines.append(line_body)
            section_tagged_lines.append((line_body, current_section))
        else:
            active_lines.append(raw_line)
            section_tagged_lines.append((stripped_line, current_section))

    parse_text = "\n".join(active_lines).strip()
    lower = parse_text.lower()
    _non_func_contexts = {"objectives", "technical", "proposed_technical", "problem_statement", "design_expectations", "constraints", "timeline", "budget", "non_functional", "metadata_block"}
    functional_scope_text = "\n".join(
        ln for ln, ctx in section_tagged_lines if ctx not in _non_func_contexts
    ).strip() or parse_text
    technical_scope_text = "\n".join(
        ln for ln, ctx in section_tagged_lines if ctx == "technical"
    ).strip()
    proposed_tech_lines: List[Tuple[str, str]] = [
        (ln, ctx)
        for ln, ctx in section_tagged_lines
        if _is_proposed_or_unapproved_tech_line(ln, ctx)
    ]
    approved_tech_text = "\n".join(
        ln
        for ln, ctx in section_tagged_lines
        if ctx != "proposed_technical" and not _is_proposed_or_unapproved_tech_line(ln, ctx)
    ).strip()
    quality_objectives: List[str] = []

    def _record_quality_objective(raw_phrase: str) -> None:
        cleaned_q = re.sub(r"\s+", " ", (raw_phrase or "").strip(" .,:;-"))
        if len(cleaned_q) < 4:
            return
        entry = (
            f"Quality expectation (stated): {_title_case_phrase(cleaned_q)} "
            "(measurable acceptance criteria to be confirmed)."
        )
        if entry.lower() not in {q.lower() for q in quality_objectives}:
            quality_objectives.append(entry)

    confirmed: List[Dict[str, Any]] = []
    unclear: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    deliverables: List[Dict[str, Any]] = []
    questions: List[Dict[str, Any]] = []

    seen_confirmed_names = set()
    seen_evidence = set()

    def add_confirmed(name: str, evidence: str, explanation: str, category: str) -> None:
        norm = name.lower().strip()
        if category == "Metadata":
            verified = _find_verbatim_evidence(text, evidence)
        else:
            verified = _find_verbatim_evidence(parse_text, evidence)
        if not verified or not norm or norm in seen_confirmed_names:
            return
        seen_confirmed_names.add(norm)
        seen_evidence.add(verified.lower())
        confirmed.append(
            {
                "id": f"conf-{len(confirmed) + 1}",
                "name": _title_case_phrase(name),
                "status": "Confirmed",
                "explanation": explanation,
                "evidence": verified,
                "category": category,
            }
        )

    # Record concise grounded document metadata items (never added to deliverables checklist)
    for m_key, m_val, m_line in metadata_entries[:6]:
        add_confirmed(
            name=f"Project Metadata: {_title_case_phrase(m_key)} ({m_val})",
            evidence=m_line,
            explanation=f"Administrative or document metadata ('{m_key}') separated from functional requirements and deliverables.",
            category="Metadata",
        )

    # Helper for adding confirmed items & deduplicating overlapping functional requirements
    extracted_features: List[str] = []

    def add_confirmed_feature(name: str, evidence: str, explanation: str) -> Optional[str]:
        """Add a confirmed Feature requirement while rejecting fragments and merging semantic duplicates cleanly."""
        norm_title = _title_case_phrase(name)
        if not norm_title or norm_title.lower() in seen_confirmed_names:
            return None
        if (
            _is_meaningless_fragment(norm_title)
            or _is_hypothetical_or_suggestion_clause(evidence)
            or _is_problem_or_current_state_clause(norm_title)
            or _is_problem_or_current_state_clause(evidence)
            or _is_recommendation_or_advisory_clause(norm_title)
            or _is_recommendation_or_advisory_clause(evidence)
        ):
            return None
        verified = _find_verbatim_evidence(functional_scope_text, evidence) or _find_verbatim_evidence(parse_text, evidence)
        if not verified:
            return None
        cand_tokens = _canonical_req_tokens(norm_title)
        if cand_tokens:
            for existing in list(confirmed):
                if existing.get("category") != "Feature":
                    continue
                ex_tokens = _canonical_req_tokens(existing.get("name") or "")
                if not ex_tokens:
                    continue
                # If candidate is a smaller fragment wholly contained within an already-captured fuller requirement, keep the fuller one
                if cand_tokens.issubset(ex_tokens):
                    return None
                # If an existing item is a smaller fragment strictly subsumed by this fuller requirement, upgrade it cleanly
                if ex_tokens.issubset(cand_tokens) and len(cand_tokens) > len(ex_tokens):
                    old_name = existing["name"]
                    seen_confirmed_names.discard(old_name.lower().strip())
                    existing["name"] = norm_title
                    existing["evidence"] = verified
                    existing["explanation"] = explanation
                    seen_confirmed_names.add(norm_title.lower())
                    for i, ef in enumerate(extracted_features):
                        if ef.lower() == old_name.lower():
                            extracted_features[i] = norm_title
                    return norm_title
        add_confirmed(
            name=norm_title,
            evidence=verified,
            explanation=explanation,
            category="Feature",
        )
        if norm_title not in extracted_features:
            extracted_features.append(norm_title)
        return norm_title

    def _is_inside_capability_or_vague_clause(match_start: int, matched_verb: str) -> bool:
        """Return True if action verb appears inside a user behavior clause ('Customers must be able to create...') or vague expectation."""
        line_start = functional_scope_text.rfind("\n", 0, match_start) + 1
        sent_start = max(
            line_start,
            functional_scope_text.rfind(".", 0, match_start) + 1,
            functional_scope_text.rfind("!", 0, match_start) + 1,
            functional_scope_text.rfind("?", 0, match_start) + 1,
        )
        clause_prefix = functional_scope_text[sent_start:match_start].strip()
        if re.search(
            r"\b(?:able\s+to|allowed\s+to|permission\s+to|ability\s+to|option\s+to|how\s+to|"
            r"can|could|should|must|shall|will|may|might)\s+(?:be\s+able\s+to\s+)?(?:also\s+)?$",
            clause_prefix,
            flags=re.IGNORECASE,
        ):
            return True
        if matched_verb in {"create", "make", "implement", "build", "design", "need", "needs", "require", "requires"} and re.search(
            r"\b(?:users?|customers?|clients?|students?|teachers?|admins?|staff|members?|visitors?|patients?|vendors?|buyers?|sellers?|(?:the\s+)?system)$",
            clause_prefix,
            flags=re.IGNORECASE,
        ):
            return True
        if matched_verb in {"want", "wants", "need", "needs"} and re.search(
            r"\b(?:it|this|design|ui|ux|site|website|app)\s+to\s+(?:look|be|feel)\b",
            functional_scope_text[match_start : match_start + 60],
            flags=re.IGNORECASE,
        ):
            return True
        return False

    # 1. Extract core product / deliverable from root client request verbs
    product_pattern = re.compile(
        r"\b(?:(?:wants?|needs?|requires?|plans?|planning|hoping|aiming)\s+to\s+(?:build|create|develop|design|make|implement|launch|have)|"
        r"would\s+like\s+to\s+(?:build|create|develop|design|make|implement|launch|have)|looking\s+(?:for|to\s+build)|"
        r"build|create|develop|design|make|implement|needs?|wants?|requires?|deliver|launch)\s+"
        r"(?:us\s+|me\s+)?(?:also\s+)?(?:(?:an|a|the)\s+)?"
        r"([^.!?\n;]+?)(?=\s+(?:with|featuring|having|including|that\s+(?:has|includes|supports)|using|by\s+\d|before\s+\w|within\s+\d)|,\s*(?:budget|launch\s+(?:by|within|on|in)|deadline)\b|\s*[.!?\n;]|$)",
        flags=re.IGNORECASE,
    )
    core_products: List[str] = []
    secondary_features_from_needs: List[Tuple[str, str]] = []
    for match in product_pattern.finditer(functional_scope_text):
        # Ignore noun-phrase occurrences like "Phase 1 launch in Beta release" or capability verbs ("create an account")
        prefix_tail = functional_scope_text[max(0, match.start() - 25) : match.start()].lower().strip().split()
        matched_verb = match.group(0).split()[0].lower()
        if matched_verb == "launch" and prefix_tail and prefix_tail[-1] in {
            "phase", "1", "2", "3", "first", "initial", "soft", "beta", "alpha", "target", "mvp", "pre", "post"
        }:
            continue
        if _is_inside_capability_or_vague_clause(match.start(), matched_verb):
            continue

        raw_span = match.group(1).strip(" .,:;-")
        # Ignore generic sentence starters, prepositional fragments, infinitive vague desires, or pure timeline/budget clauses
        if raw_span.lower() in {"it", "this", "that", "it asap", "this asap"}:
            continue
        if re.match(
            r"^(?:to\s+(?:look|be|feel|have)|in|on|at|during|within|by|before|after|into|next|this|tomorrow|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b",
            raw_span,
            flags=re.IGNORECASE,
        ):
            continue
        # Strip trailing completion phrases like "completed ASAP" and stray leading infinitives ("to build a ...")
        raw_span = re.sub(
            r"^(?:to\s+(?:build|create|develop|design|make|implement|launch|have)\s+(?:an?\s+|the\s+)?)",
            "",
            raw_span,
            flags=re.IGNORECASE,
        ).strip(" .,:;-")
        raw_span = re.sub(r"\s+(?:completed|finished|done|ready)\b.*$", "", raw_span, flags=re.I).strip(" .,:;-")
        for clause in _split_product_clauses(raw_span):
            clause = _TRAILING_RELEASE_STAGE_RE.sub("", clause).strip(" .,:;-")
            if not clause or re.search(
                r"^(?:within|by|before|budget\b|[$₹€£]\s*\d)",
                clause,
                flags=re.IGNORECASE,
            ):
                continue
            if _is_academic_or_admin_metadata_line(clause) or _is_pure_tech_phrase(clause):
                continue
            if _is_pure_quality_expectation_phrase(clause):
                _record_quality_objective(clause)
                continue
            stripped = _strip_vague_modifiers(clause)
            stripped_lower = stripped.lower()
            if (
                len(stripped) < 3
                or stripped.isdigit()
                or stripped_lower in {"it", "this", "that", "something", "anything", "everything", "them"}
                or stripped_lower in FEATURE_ONLY_TERMS
                or _is_non_deliverable_phrase(stripped)
                or _is_pure_quality_expectation_phrase(stripped)
                or _is_pure_tech_phrase(stripped)
                or re.match(r"^(?:it|this|that)\s+", stripped_lower)
            ):
                continue
            if _is_recommendation_or_advisory_clause(stripped) or _is_recommendation_or_advisory_clause(raw_span):
                continue
            evidence_span = stripped if _find_verbatim_evidence(text, stripped) else clause
            title = _title_case_phrase(stripped)

            # Secondary "We also need <feature>" or database storage infrastructure clauses -> Feature, not top-level Deliverable
            is_secondary_addition = bool(
                core_products
                and matched_verb in {"need", "needs", "want", "wants", "require", "requires"}
                and not INDEPENDENT_DELIVERABLE_OUTPUT_RE.search(stripped)
            )
            if _is_database_storage_clause(stripped):
                if re.search(r"\b(?:to\s+store|for\s+storing|must\s+store|should\s+store)\b", stripped, flags=re.I):
                    secondary_features_from_needs.append((title, evidence_span))
                continue
            has_output_noun = bool(PRODUCT_OR_OUTPUT_NOUN_RE.search(stripped))
            if is_secondary_addition or (not has_output_noun and core_products):
                secondary_features_from_needs.append((title, evidence_span))
                continue
            if not has_output_noun and stripped.lower() not in {"search and filter functionality"}:
                secondary_features_from_needs.append((title, evidence_span))
                continue

            if title not in core_products:
                core_products.append(title)
            if title.lower() in seen_confirmed_names:
                continue
            add_confirmed(
                name=title,
                evidence=evidence_span,
                explanation=f"The client explicitly requested '{evidence_span}' as a core deliverable to be built.",
                category="Deliverable",
            )
            deliverables.append(
                {
                    "id": f"del-{len(deliverables) + 1}",
                    "title": title,
                    "completed": False,
                    "evidence": _find_verbatim_evidence(functional_scope_text, evidence_span) or _find_verbatim_evidence(text, evidence_span),
                }
            )
    if not core_products and functional_scope_text:
        # Handle noun-phrase-first requests without leading action verbs ONLY when it names a valid product/output
        noun_head = re.match(
            r"^\s*(?:a|an|the)?\s*([^.!?\n;]+?)(?=\s+(?:with|including|featuring|having|but)\b|\s*[.!?\n;]|$)",
            functional_scope_text,
            flags=re.IGNORECASE,
        )
        if noun_head:
            raw_head = noun_head.group(1).strip(" .,:;-")
            is_greeting = bool(re.match(r"^(?:hi|hello|hey|dear\s+team|good\s+(?:morning|afternoon|evening)|thanks)\b", raw_head, flags=re.I))
            is_capability_or_storage_sentence = bool(
                re.match(
                    r"^(?:(?:the\s+)?(?:system|app|application|platform|portal|website|users?|admins?|clients?|staff)\s+"
                    r"(?:needs?|requires?|must|should|can|will|has|stores?|uses?|allows?))\b",
                    raw_head,
                    flags=re.IGNORECASE,
                )
            )
            has_noun_output = bool(PRODUCT_OR_OUTPUT_NOUN_RE.search(raw_head)) or "functionality" in raw_head.lower()
            if (
                not is_greeting
                and not is_capability_or_storage_sentence
                and has_noun_output
                and ":" not in raw_head
                and "?" not in raw_head
                and not _is_non_deliverable_phrase(raw_head)
                and not _is_academic_or_admin_metadata_line(raw_head)
                and not _is_database_storage_clause(raw_head)
            ):
                for clause in _split_product_clauses(raw_head):
                    if _is_pure_quality_expectation_phrase(clause):
                        _record_quality_objective(clause)
                        continue
                    stripped = _strip_vague_modifiers(clause)
                    if (
                        len(stripped) < 3
                        or stripped.lower() in {"it", "this", "that"}
                        or _is_non_deliverable_phrase(stripped)
                        or _is_pure_tech_phrase(stripped)
                        or _is_database_storage_clause(stripped)
                        or _is_recommendation_or_advisory_clause(stripped)
                    ):
                        continue
                    evidence_span = stripped if _find_verbatim_evidence(text, stripped) else clause
                    title = _title_case_phrase(stripped)
                    if title not in core_products:
                        core_products.append(title)
                    if title.lower() in seen_confirmed_names:
                        continue
                    add_confirmed(
                        name=title,
                        evidence=evidence_span,
                        explanation=f"The client explicitly requested '{evidence_span}' as a core requirement.",
                        category="Deliverable",
                    )
                    deliverables.append(
                        {
                            "id": f"del-{len(deliverables) + 1}",
                            "title": title,
                            "completed": False,
                            "evidence": _find_verbatim_evidence(functional_scope_text, evidence_span) or _find_verbatim_evidence(text, evidence_span),
                        }
                    )
    core_product_name = core_products[0] if core_products else metadata_project_title

    # 2. Extract explicit target audience & user roles ("for a photographer", "User Roles: Admin, Buyer")
    audience_pattern = re.compile(
        r"\bfor\s+(?:a|an|the|our|my)?\s*([a-zA-Z][a-zA-Z\s-]{2,35}?)(?=\s+(?:with|who|that|including|and|to|in|by|before|within)|[.,!?\n;]|$)",
        flags=re.IGNORECASE,
    )
    audience_phrase = None
    for audience_match in audience_pattern.finditer(functional_scope_text):
        prefix_words = functional_scope_text[: audience_match.start()].strip().split()
        prev_word = prefix_words[-1].lower().strip(".,:;-") if prefix_words else ""
        if prev_word in NON_AUDIENCE_PRECEDING_VERBS:
            continue

        aud = audience_match.group(1).strip()
        aud_words = [w.lower() for w in aud.split() if w]
        if not aud_words:
            continue
        if _is_false_audience_phrase(aud) or _is_academic_or_admin_metadata_line(aud):
            continue
        first_word = aud_words[0]
        # Reject gerund/purpose clauses like "for tracking sales" or "for managing students"
        if first_word.endswith("ing") and first_word not in {"engineering", "accounting", "marketing", "consulting", "staffing"}:
            continue
        # Reject purpose/function nouns that describe what the system does rather than who uses it
        if aud_words[-1] in {
            "management", "tracking", "monitoring", "automation", "processing",
            "analytics", "operations", "reporting", "scheduling", "billing",
            "onboarding", "deployment", "storage", "integration", "sync", "dispatch",
            "search", "lookup", "catalog", "catalogue", "browsing", "checkout",
            "booking", "ordering", "sharing", "discovery", "routing", "indexing",
        }:
            continue
        # Reject phrases starting with adjectives that matched a product ("for a modern website")
        if first_word in MODIFIER_STOPWORDS and len(aud_words) > 1 and aud_words[-1] in {"website", "app", "portal", "system", "platform", "site", "store"}:
            continue

        audience_phrase = aud
        add_confirmed(
            name=f"Target Audience: {_title_case_phrase(aud)}",
            evidence=audience_match.group(0).strip(),
            explanation=f"The client explicitly identified '{aud}' as the intended audience or client domain.",
            category="Scope",
        )
        break

    extracted_roles: List[str] = []
    role_clause_pattern = re.compile(
        r"(?:^|(?<=[.!?\n;])\s*)(?:user\s+roles?|roles?|stakeholders?|actors?|target\s+users?|user\s+types?)\s*(?::\s*|\s+-\s+)([^\n.;]+)",
        flags=re.IGNORECASE,
    )
    for rmatch in role_clause_pattern.finditer(parse_text):
        for r_raw in re.split(r"\s*(?:,|/|\band\b)\s*", rmatch.group(1).strip(), flags=re.I):
            r_clean = r_raw.strip(" .,:;-")
            if len(r_clean) < 2 or r_clean.lower() in {"to be confirmed", "tbd", "none"}:
                continue
            r_title = _title_case_phrase(r_clean)
            if r_title.lower() not in {x.lower() for x in extracted_roles}:
                extracted_roles.append(r_title)
            add_confirmed(
                name=f"User Role: {r_title}",
                evidence=r_clean,
                explanation=f"Explicitly defined user role or stakeholder ('{r_clean}').",
                category="User Role",
            )

    # 3. Extract complete functional capability sentences FIRST so prose requirements subsume fragmented bullets cleanly
    is_compact_prompt = "\n" not in parse_text and len(parse_text) < 220

    for sec_title, sec_ev in secondary_features_from_needs:
        add_confirmed_feature(
            name=sec_title,
            evidence=sec_ev,
            explanation=f"Explicitly requested capability ('{sec_ev}').",
        )

    # Capture clean verbatim line for metadata_project_title for grounded fallback deliverable promotion
    metadata_title_line: Optional[str] = next(
        (m_line for m_k, _, m_line in metadata_entries if m_k.lower() in PROJECT_TITLE_KEYS),
        metadata_project_title,
    )

    functional_cap_pattern = re.compile(
        r"(?:^|(?<=[.!?\n;])\s*)"
        r"(?:the\s+|all\s+|registered\s+|authenticated\s+|authorized\s+)?([a-z][a-z\s-]{2,28}?)"
        r"\s+(?:can|could|should|must|shall|will|needs?\s+to|allows?\s+(?:[a-z][a-z\s-]{2,20})\s+to)\s+(?:be\s+able\s+to\s+)?"
        r"((?:[^.!?\n;]|\b(?:e\.g|i\.e|etc|rs|vs|dr|mr|ms|no)\.(?=\s)|\.(?=\d)){4,340})",
        flags=re.IGNORECASE,
    )
    _CAP_SUBJECT_STOPWORDS = {
        "it", "this", "that", "there", "here", "they", "we", "you", "which", "who", "what",
        "these", "those", "such", "some", "many", "several", "one", "both", "each", "other",
        "options", "option", "technologies", "technology", "tools", "frameworks", "libraries",
        "problems", "problem", "issues", "issue", "challenges", "registers", "files", "records",
        "budget", "cost", "price", "timeline", "deadline", "document", "note", "notes",
        "example", "examples", "section", "process", "work", "checking", "tracking", "calculating",
        "manual", "slow", "proposed", "recommended", "suggested", "existing", "current",
        "figures", "figure", "numbers", "number", "estimates", "estimate", "values", "value",
    }
    platform_constraints_from_caps: List[Tuple[str, str]] = []
    for cap_match in functional_cap_pattern.finditer(functional_scope_text):
        cap_full = cap_match.group(0).strip(" .,:;-")
        cap_subj_raw = cap_match.group(1).strip().lower()
        cap_subj_words = cap_subj_raw.split()
        if (
            not cap_subj_words
            or cap_subj_raw in _CAP_SUBJECT_STOPWORDS
            or any(w in _CAP_SUBJECT_STOPWORDS for w in cap_subj_words)
            or cap_subj_words[0].endswith("ing")
        ):
            continue
        cap_action = cap_match.group(2).strip(" .,:;-")
        cap_action = _clean_temporal_tail(cap_action)
        if not cap_action or len(cap_action) < 4:
            continue
        # Check the containing line/sentence so prefix modifiers like 'Ideally,' or 'Optionally,' prevent false confirmation
        sent_start = max(
            0,
            functional_scope_text.rfind("\n", 0, cap_match.start()) + 1,
            functional_scope_text.rfind(".", 0, cap_match.start()) + 1,
        )
        full_sentence_ctx = functional_scope_text[sent_start : cap_match.end()].strip()
        if _is_academic_or_admin_metadata_line(cap_full) or _is_instruction_or_sample_line(full_sentence_ctx):
            continue
        if _is_hypothetical_or_suggestion_clause(full_sentence_ctx) or _is_hypothetical_or_suggestion_clause(cap_full):
            continue
        if _is_pure_quality_expectation_phrase(cap_action) or _is_pure_quality_expectation_phrase(cap_full):
            _record_quality_objective(cap_full)
            continue
        if re.search(r"^(?:be\s+confirmed|provide|supply|be\s+hosted|comply)\b", cap_action, flags=re.IGNORECASE):
            continue
        if re.search(r"^\d[\d,]*\s*(?:ms|seconds?|%|users?)\b", cap_action, flags=re.IGNORECASE):
            continue
        # Operational device restrictions belong in Constraints, not Functional Features
        if re.search(r"\b(?:desktop[- ]only|web[- ]only|browser[- ]only|mobile[- ]only)\b", cap_full, flags=re.IGNORECASE):
            platform_constraints_from_caps.append((cap_full, cap_full))
            continue

        # Only split multi-clause capability sentences when EVERY segment is a complete multi-word clause (never split 'view, edit, and delete records' into bare words)
        raw_top_parts = _split_top_level_delimiters(cap_action, split_and_word=False)
        serial_parts = [p.strip(" .,:;-") for p in raw_top_parts if p.strip()]
        can_split_serial = len(serial_parts) >= 2 and not _has_shared_modifier_or_orphan_list(cap_action, serial_parts)
        if can_split_serial:
            for p_idx, p_val in enumerate(serial_parts[1:], start=1):
                tail_cleaned = re.sub(r"^(?:and|or|to|then|also)\s+", "", p_val, flags=re.I).strip(" .,:;-")
                if len(tail_cleaned.split()) < 2 or _is_meaningless_fragment(tail_cleaned):
                    can_split_serial = False
                    break
        if can_split_serial:
            lead_prefix = cap_full[: cap_full.lower().find(cap_action.lower())].strip()
            first_tail = serial_parts[0]
            if _is_pure_quality_expectation_phrase(first_tail):
                _record_quality_objective(cap_full)
            elif not _is_pure_tech_phrase(first_tail):
                first_complete = f"{lead_prefix} {first_tail}".strip()
                add_confirmed_feature(
                    name=first_complete,
                    evidence=first_complete,
                    explanation=f"Explicit functional requirement stated by the client ('{first_complete}').",
                )
            for tail_part in serial_parts[1:]:
                clean_tail = re.sub(r"^(?:and|or|to|then|also)\s+", "", tail_part, flags=re.I).strip(" .,:;-")
                if len(clean_tail) < 4 or _is_non_deliverable_phrase(clean_tail) or _is_meaningless_fragment(clean_tail):
                    continue
                if _is_pure_quality_expectation_phrase(clean_tail):
                    _record_quality_objective(clean_tail)
                    continue
                if _is_pure_tech_phrase(clean_tail) or _is_academic_or_admin_metadata_line(clean_tail):
                    continue
                add_confirmed_feature(
                    name=clean_tail,
                    evidence=tail_part if _find_verbatim_evidence(functional_scope_text, tail_part) else clean_tail,
                    explanation=f"Explicit functional capability required for end users ('{clean_tail}').",
                )
        else:
            add_confirmed_feature(
                name=cap_full,
                evidence=cap_full,
                explanation=f"Explicit functional requirement stated by the client ('{cap_full}').",
            )

    # 3b. Extract explicit features after "with", "including", "featuring", "having", "supports", "needs"
    _non_feature_with_prev_re = re.compile(
        r"\b(?:replace|replaced|replacing|compare|compared|comply|compliant|associated|linked|connected|"
        r"integrated|filled|populated|stored|hashed|encrypted|protected|calculated|computed|estimated|"
        r"bundled|together|along|deal|deals|dealing|interact|communicate|written|coded|used|built|"
        r"students?|books?|records?|tables?|fines?|items?|cases?|days?|pages?|fields?|columns?|"
        r"consistent|compatible|familiar)\s+$",
        flags=re.IGNORECASE,
    )
    feature_clause_pattern = re.compile(
        r"\b(with|including|featuring|having|supports?|requires?|needs?|must\s+have|contains?)\s+"
        r"((?:[^.!?\n;]|\b(?:e\.g|i\.e|etc|rs|vs|dr|mr|ms|no)\.(?=\s)|\.(?=\d))+)",
        flags=re.IGNORECASE,
    )
    for match in feature_clause_pattern.finditer(functional_scope_text):
        lead_kw = match.group(1).lower().strip()
        line_start = functional_scope_text.rfind("\n", 0, match.start()) + 1
        sent_start = max(line_start, functional_scope_text.rfind(".", 0, match.start()) + 1)
        sentence_ctx = functional_scope_text[sent_start : match.end()].strip()
        if (
            _is_hypothetical_or_suggestion_clause(sentence_ctx)
            or _is_instruction_or_sample_line(sentence_ctx)
            or _is_recommendation_or_advisory_clause(sentence_ctx)
            or _is_problem_or_current_state_clause(sentence_ctx)
        ):
            continue
        before_match = functional_scope_text[sent_start : match.start()]
        if lead_kw in {"with", "having"}:
            if _non_feature_with_prev_re.search(before_match):
                continue
            # In long multi-paragraph specs, only extract 'with ...' when attached to a product/system noun phrase
            if "\n" in functional_scope_text and not PRODUCT_OR_OUTPUT_NOUN_RE.search(before_match):
                continue
        clause = match.group(2).strip()
        # Trim trailing budget/launch/tech/contrast/example clauses attached after comma or 'using'
        clause = re.split(
            r"\s*(?:,\s*(?:budget|launch\s+(?:by|within|on|in)|deadline|never\b|not\s+(?:a|an|the|plain)\b|instead\s+of\b|rather\s+than\b|used\s+to\b|such\s+as\b|e\.g\.)\b|\s+using\s+(?:html5?|css3?|xampp|wamp|lamp|react|next\.?js|vue|angular|python|fastapi|django|flask|node\.?js|flutter|wordpress|shopify|java|spring\s+boot|\.net|golang|php|laravel|mysql|postgresql)\b)",
            clause,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip()
        if _is_pure_quality_expectation_phrase(clause):
            _record_quality_objective(clause)
            continue
        for feat in _split_feature_clauses(clause):
            if (
                _is_academic_or_admin_metadata_line(feat)
                or _is_instruction_or_sample_line(feat)
                or _is_hypothetical_or_suggestion_clause(feat)
                or _is_pure_tech_phrase(feat)
                or _is_meaningless_fragment(feat)
            ):
                continue
            if _is_pure_quality_expectation_phrase(feat):
                _record_quality_objective(feat)
                continue
            clean_feat = _strip_vague_modifiers(feat) or feat
            if len(clean_feat) < 3:
                continue
            if (
                clean_feat.lower() in {"etc", "more", "features"}
                or _is_non_deliverable_phrase(clean_feat)
                or _is_pure_quality_expectation_phrase(clean_feat)
                or _is_pure_tech_phrase(clean_feat)
                or _is_academic_or_admin_metadata_line(clean_feat)
                or _is_meaningless_fragment(clean_feat)
            ):
                continue
            if re.search(r"[$₹€£]\s*\d|\bbudget\b|\bdeadline\b|\b(?:one|two|three|four|five|six|seven|\d+)[-\s]days?\b|\bwithin\s+\d+\s+(?:days?|weeks?|months?)\b", clean_feat, flags=re.IGNORECASE):
                continue
            if re.match(r"^(?:no|without)\s+", clean_feat, flags=re.IGNORECASE):
                continue
            evidence_span = feat if _find_verbatim_evidence(functional_scope_text, feat) else clean_feat
            added_title = add_confirmed_feature(
                name=clean_feat,
                evidence=evidence_span,
                explanation=f"Explicitly listed by the client as a required feature ('{evidence_span}').",
            )
            if not added_title:
                continue
            # Only mirror into Deliverables checklist for compact single-clause requests (excluding single-action auth verbs like Login) or independent deliverable outputs
            if (
                (is_compact_prompt and added_title.lower() not in FEATURE_ONLY_TERMS)
                or INDEPENDENT_DELIVERABLE_OUTPUT_RE.search(added_title)
            ) and not any(
                d["title"].lower() == added_title.lower() for d in deliverables
            ):
                deliverables.append(
                    {
                        "id": f"del-{len(deliverables) + 1}",
                        "title": added_title,
                        "completed": False,
                        "evidence": _find_verbatim_evidence(functional_scope_text, evidence_span) or _find_verbatim_evidence(text, evidence_span),
                    }
                )

    # 3c. Extract explicit bulleted requirement lines using section context (deduplicated against prose capabilities)
    section_extracted_objectives: List[str] = []
    if "\n" in parse_text:
        for tagged_line, line_ctx in section_tagged_lines:
            bullet_match = re.match(r"^(?:[-*•]|\d+[.)])\s+([^\n]{3,160})$", tagged_line.strip())
            if not bullet_match:
                continue
            raw_bullet = bullet_match.group(1).strip(" .,:;-")
            if "?" in raw_bullet:
                continue
            if (
                METADATA_LINE_PREFIX_RE.match(raw_bullet)
                or _is_academic_or_admin_metadata_line(raw_bullet)
                or _is_instruction_or_sample_line(raw_bullet)
                or _is_hypothetical_or_suggestion_clause(raw_bullet)
                or _is_structural_heading_or_label(raw_bullet)
                or _is_table_header_row(raw_bullet)
            ):
                continue
            if ":" in raw_bullet:
                prefix, remainder = raw_bullet.split(":", 1)
                if prefix.strip().lower() in ALL_METADATA_KEYS or prefix.strip().lower() in {
                    "user roles", "roles", "stakeholders", "example", "sample", "instructions", "note", "suggestion", "optional", "recommended",
                }:
                    continue
                raw_bullet = remainder.strip(" .,:;-") or raw_bullet

            if line_ctx == "objectives":
                formatted_obj = _title_case_phrase(raw_bullet) + "."
                if len(raw_bullet) >= 6 and formatted_obj not in section_extracted_objectives:
                    section_extracted_objectives.append(formatted_obj)
                continue
            if line_ctx in {"constraints", "timeline", "budget", "non_functional", "technical", "proposed_technical", "problem_statement", "design_expectations", "roles", "metadata_block"}:
                continue
            if _is_pure_quality_expectation_phrase(raw_bullet):
                _record_quality_objective(raw_bullet)
                continue
            if _is_pure_tech_phrase(raw_bullet) or _is_meaningless_fragment(raw_bullet):
                continue

            clean_bullet = _strip_vague_modifiers(raw_bullet) or raw_bullet
            if (
                len(clean_bullet) < 3
                or clean_bullet.lower().startswith("to be confirmed")
                or _is_non_deliverable_phrase(clean_bullet)
                or _is_pure_quality_expectation_phrase(clean_bullet)
                or _is_pure_tech_phrase(clean_bullet)
                or _is_meaningless_fragment(clean_bullet)
            ):
                continue
            if re.search(r"[$₹€£]\s*\d|\bwithin\s+\d+\s+(?:days?|weeks?|months?)\b", clean_bullet, flags=re.IGNORECASE):
                continue
            evidence_span = raw_bullet if _find_verbatim_evidence(functional_scope_text, raw_bullet) else clean_bullet
            added_title = add_confirmed_feature(
                name=clean_bullet,
                evidence=evidence_span,
                explanation=f"Explicitly listed in requirement line items ('{evidence_span}').",
            )
            if not added_title:
                continue
            if (line_ctx == "deliverables" or INDEPENDENT_DELIVERABLE_OUTPUT_RE.search(added_title)) and not any(
                d["title"].lower() == added_title.lower() for d in deliverables
            ):
                deliverables.append(
                    {
                        "id": f"del-{len(deliverables) + 1}",
                        "title": added_title,
                        "completed": False,
                        "evidence": _find_verbatim_evidence(functional_scope_text, evidence_span) or _find_verbatim_evidence(parse_text, evidence_span),
                    }
                )

    # 3d. Extract explicit Deliverables clause ("Deliverables: ...")
    explicit_deliv_match = re.finditer(
        r"\bdeliverables?\s*[:\-]\s*([^\n.;]+)",
        parse_text,
        flags=re.IGNORECASE,
    )
    for dm in explicit_deliv_match:
        for raw_d in _split_feature_clauses(dm.group(1)):
            if (
                _is_instruction_or_sample_line(raw_d)
                or _is_hypothetical_or_suggestion_clause(raw_d)
                or _is_meaningless_fragment(raw_d)
                or _is_pure_quality_expectation_phrase(raw_d)
            ):
                continue
            clean_d = _strip_vague_modifiers(raw_d) or raw_d
            if (
                len(clean_d) < 3
                or _is_non_deliverable_phrase(clean_d)
                or _is_meaningless_fragment(clean_d)
                or _is_database_storage_clause(clean_d)
                or _is_recommendation_or_advisory_clause(clean_d)
            ):
                continue
            d_title = _title_case_phrase(clean_d)
            ev_d = raw_d if _find_verbatim_evidence(parse_text, raw_d) else clean_d
            if not _find_verbatim_evidence(parse_text, ev_d):
                continue
            if d_title.lower() not in seen_confirmed_names:
                add_confirmed(
                    name=d_title,
                    evidence=ev_d,
                    explanation=f"Explicitly listed under deliverables ('{ev_d}').",
                    category="Deliverable",
                )
            if not any(d["title"].lower() == d_title.lower() for d in deliverables):
                deliverables.append(
                    {
                        "id": f"del-{len(deliverables) + 1}",
                        "title": d_title,
                        "completed": False,
                        "evidence": _find_verbatim_evidence(parse_text, ev_d),
                    }
                )

    # Promote explicit Project Name/Title as primary deliverable when extracted deliverables are empty or only generic placeholders
    _GENERIC_DELIV_PLACEHOLDER_RE = re.compile(
        r"^(?:(?:digital|online|custom|new)\s+)*(?:software\s+solution|solution|software\s+system|software|system|application|app)$",
        flags=re.IGNORECASE,
    )
    if (
        metadata_project_title
        and PRODUCT_OR_OUTPUT_NOUN_RE.search(metadata_project_title)
        and not _is_non_deliverable_phrase(metadata_project_title)
        and not _is_academic_or_admin_metadata_line(metadata_project_title)
        and not _is_database_storage_clause(metadata_project_title)
    ):
        clean_proj_deliv = _title_case_phrase(metadata_project_title)
        if not deliverables or all(_GENERIC_DELIV_PLACEHOLDER_RE.match(d["title"].strip()) for d in deliverables):
            existing_active_ev = next((d.get("evidence") for d in deliverables if d.get("evidence")), None)
            deliverables = [
                d
                for d in deliverables
                if not _GENERIC_DELIV_PLACEHOLDER_RE.match(d["title"].strip())
            ]
            ev_proj = (
                _find_verbatim_evidence(text, metadata_project_title)
                or existing_active_ev
                or _find_verbatim_evidence(text, metadata_title_line or metadata_project_title)
            )
            if ev_proj and not any(d["title"].lower() == clean_proj_deliv.lower() for d in deliverables):
                deliverables.insert(
                    0,
                    {
                        "id": f"del-{len(deliverables) + 1}",
                        "title": clean_proj_deliv,
                        "completed": False,
                        "evidence": ev_proj,
                    },
                )
            if not core_products or all(_GENERIC_DELIV_PLACEHOLDER_RE.match(cp.strip()) for cp in core_products):
                core_products = [clean_proj_deliv] + [
                    cp for cp in core_products if not _GENERIC_DELIV_PLACEHOLDER_RE.match(cp.strip())
                ]

    # 3e. Extract explicit Non-Functional Requirements (SLA, latency, capacity, security, backup)
    nfr_patterns: List[Tuple[str, str]] = [
        (r"\b\d{2,3}(?:\.\d+)?%\s*(?:uptime|availability|sla)\b", "Availability SLA"),
        (r"\b(?:under|below|less\s+than|<|<=|within|max(?:imum)?)\s+\d+(?:\.\d+)?\s*(?:ms|milliseconds?|secs?|seconds?)(?:\s+(?:response(?:\s+time)?|latency|load(?:\s+time)?))?", "Latency / Response Time Target"),
        (r"\b(?:support|handle|up\s+to|at\s+least)\s+\d[\d,]*(?:\s*[kKmM])?\s+(?:concurrent\s+)?(?:users?|requests?(?:\s+per\s+second)?|records?|transactions?)\b", "Concurrency & Capacity Target"),
        (r"\b(?:aes[- ]?\d+|tls\s*1?\.[23]|end[- ]to[- ]end\s+encryption|encrypted\s+at\s+rest|role[- ]based\s+access\s+control|\brbac\b|two[- ]factor\s+authentication|\b2fa\b|\bmfa\b)\b", "Security Control Requirement"),
        (r"\b(?:automated\s+daily\s+backups?|disaster\s+recovery)\b", "Backup & Recovery Requirement"),
    ]
    nfr_evidence_snippets: List[str] = []
    for nfr_pat, nfr_label in nfr_patterns:
        for nm in re.finditer(nfr_pat, parse_text, flags=re.IGNORECASE):
            n_ev = nm.group(0).strip(" .,:;-")
            if len(n_ev) < 3:
                continue
            add_confirmed(
                name=f"Non-Functional ({nfr_label}: {n_ev})",
                evidence=n_ev,
                explanation=f"Explicit non-functional quality or security requirement ('{n_ev}').",
                category="Non-Functional",
            )
            nfr_evidence_snippets.append(n_ev)
            if nfr_label in {"Security Control Requirement", "Backup & Recovery Requirement"}:
                sec_title = _title_case_phrase(n_ev)
                if sec_title.lower() not in {f.lower() for f in extracted_features}:
                    extracted_features.append(sec_title)

    # 4. Extract explicit technical stack mentions (confirmed ONLY from approved lines; flag proposed/alternative options as Unclear)
    confirmed_tech: List[str] = []
    tech_search_src = (
        "\n".join(ln for ln in (technical_scope_text, approved_tech_text) if ln)
        if approved_tech_text
        else technical_scope_text
    )
    for pattern, label in TECH_PATTERNS:
        m = (
            re.search(pattern, technical_scope_text, flags=re.IGNORECASE)
            if technical_scope_text
            else None
        ) or (re.search(pattern, tech_search_src, flags=re.IGNORECASE) if tech_search_src else None)
        if m:
            matched_src = (
                technical_scope_text
                if (technical_scope_text and re.search(pattern, technical_scope_text, flags=re.IGNORECASE))
                else tech_search_src
            )
            ln_start = matched_src.rfind("\n", 0, m.start()) + 1
            ln_end = matched_src.find("\n", m.end())
            if ln_end == -1:
                ln_end = len(matched_src)
            matched_line = matched_src[ln_start:ln_end].strip()
            if (
                _is_hypothetical_or_suggestion_clause(matched_line)
                or _is_instruction_or_sample_line(matched_line)
                or _is_proposed_or_unapproved_tech_line(matched_line)
            ):
                continue
            if re.search(rf"\b(?:for\s+example|for\s+instance|e\.g\.)\s*,?\s*[^.!?]*(?:{pattern})", matched_line, flags=re.IGNORECASE):
                continue
            confirmed_tech.append(label)
            add_confirmed(
                name=f"Technology: {label}",
                evidence=m.group(0),
                explanation=f"The client explicitly specified '{m.group(0)}' as part of the technical stack or integration.",
                category="Technical",
            )

    # Flag proposed / unapproved / alternative technology options as Unclear instead of Confirmed requirements
    seen_proposed_tech_ev: set = set()
    for p_line, p_ctx in proposed_tech_lines:
        clean_p_line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", p_line).strip()
        if not clean_p_line or len(clean_p_line) < 4:
            continue
        mentioned_labels = [
            lbl for pat, lbl in TECH_PATTERNS if re.search(pat, clean_p_line, flags=re.IGNORECASE)
        ]
        if not mentioned_labels:
            continue
        ver_p_ev = _find_verbatim_evidence(parse_text, clean_p_line)
        if not ver_p_ev or ver_p_ev.lower() in seen_proposed_tech_ev:
            continue
        seen_proposed_tech_ev.add(ver_p_ev.lower())
        layer_prefix = ""
        if ":" in clean_p_line:
            layer_cand = clean_p_line.split(":", 1)[0].strip()
            if 2 <= len(layer_cand) <= 28:
                layer_prefix = f"{_title_case_phrase(layer_cand)} "
        unclear.append(
            {
                "id": f"unc-{len(unclear) + 1}",
                "name": f"Unapproved {layer_prefix}Technology Options",
                "status": "Unclear",
                "explanation": (
                    f"Multiple proposed or unapproved technology options ({', '.join(mentioned_labels[:5])}) are listed "
                    "instead of an approved stack decision."
                ),
                "evidence": ver_p_ev,
                "category": "Technical",
                "severity": "High",
                "suggested_action": (
                    f"Confirm which single approved option from '{ver_p_ev}' should be used for implementation."
                ),
            }
        )
        q_layer = layer_prefix.lower().strip() or "technology"
        questions.append(
            {
                "id": f"q-{len(questions) + 1}",
                "question": f"Which specific {q_layer} option from '{ver_p_ev}' is officially approved for development?",
                "priority": "High",
                "related_to": f"Unapproved {layer_prefix}Technology Options",
                "reason": "Proposed or mutually exclusive technology alternatives cannot be treated as a confirmed technical stack.",
            }
        )

    # 5. Extract explicit deadlines (concrete dates or numeric/word durations)
    timeline_str = "To be confirmed."
    deadline_match = re.search(
        r"\b(?:(?:by|before|within|deadline(?:\s+is)?|timeline(?:\s*[:is]+)?|target\s+(?:date|launch)(?:\s*[:is]+)?|launch\s+on)\s+"
        r"(?:\d+\s+(?:days?|weeks?|months?)|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:,?\s+\d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})"
        r"|(?:one|two|three|four|five|six|seven|\d+)[-\s]days?\s+deadline)\b",
        parse_text,
        flags=re.IGNORECASE,
    )
    if deadline_match:
        timeline_str = deadline_match.group(0).strip()
        label_val = re.sub(
            r"^(?:by|before|within|deadline(?:\s+is)?|timeline(?:\s*[:is]+)?|target\s+(?:date|launch)(?:\s*[:is]+)?|launch\s+on)\s+",
            "",
            timeline_str,
            flags=re.IGNORECASE,
        ).strip()
        add_confirmed(
            name=f"Target Timeline ({label_val})",
            evidence=timeline_str,
            explanation="An explicit delivery timeframe or target date was provided in the request.",
            category="Timeline",
        )

    # 6. Extract explicit budget, compliance, and scope constraints (strictly grounded, never convert flexible budget or unrelated prices)
    constraints_list: List[str] = []
    budget_info = extract_explicit_project_budget(parse_text)
    if budget_info:
        b_span = budget_info[0].strip()
        constraints_list.append(f"Stated budget: {b_span}")
        add_confirmed(
            name=f"Budget Constraint ({b_span})",
            evidence=b_span,
            explanation="The client explicitly stated a numeric project budget figure.",
            category="Constraint",
        )
    for cap_c_title, cap_c_ev in platform_constraints_from_caps:
        formatted_cap_c = f"Constraint: {_title_case_phrase(cap_c_title)}"
        if formatted_cap_c.lower() not in {x.lower() for x in constraints_list}:
            constraints_list.append(formatted_cap_c)
        add_confirmed(
            name=f"Platform Constraint ({cap_c_title})",
            evidence=cap_c_ev,
            explanation=f"Explicit device or platform restriction stated by the client ('{cap_c_ev}').",
            category="Constraint",
        )

    compliance_match = re.findall(
        r"\b(?:GDPR|HIPAA|PCI[- ]DSS|WCAG(?:\s+2\.[012])?|SOC\s*2|CCPA)\b",
        parse_text,
        flags=re.IGNORECASE,
    )
    seen_compliance = set()
    for comp in compliance_match:
        norm_c = comp.strip().upper()
        if norm_c not in seen_compliance:
            seen_compliance.add(norm_c)
            constraints_list.append(f"Compliance requirement: {comp.strip()}")
            add_confirmed(
                name=f"Compliance Constraint ({comp.strip()})",
                evidence=comp.strip(),
                explanation=f"The client explicitly specified compliance with {comp.strip()}.",
                category="Constraint",
            )

    cap_constraint_patterns = [
        r"\b(?:must|should|has\s+to)\s+(?:run|work|use|support|deploy)\s+(?:on\s+|with\s+)?([^.!?\n;]{4,65})",
        r"\b(?:max(?:imum)?|up\s+to|no\s+more\s+than|at\s+most|under|within)\s+\d+\s+(?:pages?|users?|mb|seconds?|sec|ms)\b",
        r"\bconstraints?\s*[:\-]\s*([^\n.;]+)",
    ]
    for cp in cap_constraint_patterns:
        for cm in re.finditer(cp, parse_text, flags=re.IGNORECASE):
            c_span = (cm.group(1) if cm.lastindex else cm.group(0)).strip(" .,:;-")
            if not c_span or len(c_span) < 4:
                continue
            formatted_c = f"Constraint: {_title_case_phrase(c_span)}"
            if formatted_c.lower() not in {x.lower() for x in constraints_list}:
                constraints_list.append(formatted_c)
    for nfr_ev in nfr_evidence_snippets:
        nfr_constraint = f"Non-functional target: {nfr_ev}"
        if nfr_constraint.lower() not in {x.lower() for x in constraints_list}:
            constraints_list.append(nfr_constraint)

    # 7. Extract explicit client/team responsibilities
    responsibilities_list: List[str] = []
    resp_match = re.search(
        r"\b(?:we|client|i)\s+will\s+(?:provide|supply|handle|send|manage)\s+([^.!?\n;]+)",
        parse_text,
        flags=re.IGNORECASE,
    )
    if resp_match:
        r_span = resp_match.group(0).strip()
        responsibilities_list.append(r_span)
        add_confirmed(
            name="Stated Client Responsibility",
            evidence=r_span,
            explanation="The client explicitly noted what materials or tasks they will supply.",
            category="Responsibility",
        )

    # Fallback ONLY if non-metadata scope was unusually phrased and nothing matched yet
    non_meta_confirmed = [c for c in confirmed if c.get("category") != "Metadata"]
    is_insufficient_input = False
    if not non_meta_confirmed:
        meaningful_lines = [
            ln.strip()
            for ln in parse_text.splitlines()
            if ln.strip()
            and not re.match(r"^(?:hi|hello|hey|dear\s+team|good\s+(?:morning|afternoon|evening)|thanks|thank\s+you|please\s+help)[.!?\s]*$", ln.strip(), flags=re.I)
        ]
        first_sentence = re.split(r"[.!?\n]", meaningful_lines[0])[0].strip() if meaningful_lines else ""
        if len(first_sentence) >= 12 and not METADATA_LINE_PREFIX_RE.match(first_sentence):
            add_confirmed(
                name="Initial Project Request Scope",
                evidence=first_sentence,
                explanation="Captured from the client's primary statement; specific modules require further breakdown.",
                category="Scope",
            )
            deliverables.append(
                {
                    "id": "del-1",
                    "title": _title_case_phrase(first_sentence[:80]),
                    "completed": False,
                    "evidence": first_sentence,
                }
            )
        else:
            is_insufficient_input = True

    # 8. Detect UNCLEAR requirements (vague adjectives, urgency words, open-ended terms) with span-overlap protection
    seen_unclear_evidence = set()
    covered_unclear_spans: List[Tuple[int, int]] = []
    for pattern, disp_name, category, explanation, q_text, sev, action_text in VAGUE_EXPRESSIONS:
        for m in re.finditer(pattern, parse_text, flags=re.IGNORECASE):
            # Skip if this exact text span overlaps an already-captured ambiguity (e.g. 'as soon as possible' vs 'soon')
            if any(not (m.end() <= s or m.start() >= e) for s, e in covered_unclear_spans):
                continue
            # Skip flagging as ambiguous when the term is concretely quantified/defined in its local clause
            local_ctx = parse_text[max(0, m.start() - 25) : min(len(parse_text), m.end() + 75)]
            if disp_name in {"Unquantified performance expectation", "Unquantified architecture quality"} and re.search(
                r"\b(?:under|below|less\s+than|<|<=|within|up\s+to|at\s+least)?\s*\d[\d,.]*\s*(?:ms|milliseconds?|secs?|seconds?|rps|qps|fps|%|uptime|concurrent|users?|requests?)\b",
                local_ctx,
                flags=re.IGNORECASE,
            ):
                continue
            if disp_name == "Unspecified device support scope" and re.search(
                r"\b\d{3,4}\s*px\b", local_ctx, flags=re.IGNORECASE
            ):
                continue
            if disp_name == "Unquantified scope volume" and re.match(
                r"^\s*[:\-]\s*[a-z0-9][^.!?\n]{2,},",
                parse_text[m.end() : m.end() + 60],
                flags=re.IGNORECASE,
            ):
                continue

            ev = m.group(0)
            if ev.lower() in seen_unclear_evidence:
                continue
            seen_unclear_evidence.add(ev.lower())
            covered_unclear_spans.append((m.start(), m.end()))
            unclear.append(
                {
                    "id": f"unc-{len(unclear) + 1}",
                    "name": disp_name,
                    "status": "Unclear",
                    "explanation": explanation,
                    "evidence": ev,
                    "category": category,
                    "severity": sev,
                    "suggested_action": action_text,
                }
            )
            questions.append(
                {
                    "id": f"q-{len(questions) + 1}",
                    "question": q_text,
                    "priority": sev,
                    "related_to": disp_name,
                    "reason": explanation,
                }
            )
            break

    # 9. Detect MISSING requirements dynamically based on domain & absent details (never flagging explicitly excluded/future items)
    _, excluded_scope_text, _ = extract_scope_partitions(text)
    missing_eval_lower = strip_exclusion_phrases(parse_text).lower()

    def add_missing(
        name: str,
        category: str,
        explanation: str,
        question: str,
        priority: str = "High",
        reason: str = "",
        severity: Optional[str] = None,
        suggested_action: Optional[str] = None,
    ) -> Optional[bool]:
        if _is_excluded_missing_concept(name, category, excluded_scope_text):
            return False
        sev_val = severity if severity in ("High", "Medium", "Low") else priority
        action_val = suggested_action or f"Request from client: {question}"
        missing.append(
            {
                "id": f"miss-{len(missing) + 1}",
                "name": name,
                "status": "Missing",
                "explanation": explanation,
                "evidence": None,
                "category": category,
                "severity": sev_val,
                "suggested_action": action_val,
            }
        )
        questions.append(
            {
                "id": f"q-{len(questions) + 1}",
                "question": question,
                "priority": priority,
                "related_to": name,
                "reason": reason or explanation,
            }
        )
        return True

    is_headless_backend_only = bool(
        re.search(
            r"\b(?:rest\s+api|graphql\s+api|backend\s+(?:service|api|system)|microservice|cli\s+tool|command[- ]line|"
            r"data\s+pipeline|etl\s+pipeline|sdk|automation\s+script|python\s+script|cron\s+job|worker\s+service|"
            r"database\s+migration|npm\s+package|python\s+package|software\s+library|code\s+library|client\s+library|daemon)\b",
            missing_eval_lower,
        )
        and not re.search(
            r"\b(?:website|web\s+app|web\s+portal|portal|dashboard|mobile\s+app|ui|ux|frontend|gallery|portfolio|landing\s+page|storefront|e-commerce|ecommerce)\b",
            missing_eval_lower,
        )
    )

    if is_insufficient_input:
        add_missing(
            name="Substantive Project Requirements & Scope",
            category="Scope",
            explanation="The supplied input lacks actionable functional requirements or product deliverables (for example, it only contains metadata or brief greetings).",
            question="What software product or system should be built, who are the primary users, and what core features are required?",
            priority="High",
            reason="Insufficient evidence prevents reliable scoping, estimation, or deliverable planning.",
            suggested_action="Request a clear problem statement, core features, and target deliverables from the client.",
        )

    # Always check core project pillars when substantive scope exists and detail was not explicitly excluded
    if not is_insufficient_input:
        if timeline_str == "To be confirmed.":
            has_urgency_q = any(q["related_to"].startswith("Ambiguous") for q in questions)
            added_tl = add_missing(
                name="Exact Delivery Date & Milestones",
                category="Timeline",
                explanation="No concrete deadline, launch date, or phased milestone schedule was supplied in the request.",
                question="What is your exact target delivery date and are there interim milestones (e.g., design approval, beta, launch)?",
                priority="High",
                reason="Prevents unrealistic scheduling assumptions and establishes clear review checkpoints.",
                suggested_action="Confirm an exact target delivery date and review milestones before locking sprint capacity.",
            )
            if added_tl and has_urgency_q:
                # Keep the specific date question concise without duplicating
                questions.pop()

        if not budget_info:
            add_missing(
                name="Budget Range & Engagement Model",
                category="Budget",
                explanation="No concrete numeric budget range, pricing cap, or payment milestone structure was supplied.",
                question="What is your target budget range for this project?",
                priority="High",
                reason="Aligns technical architecture and scope options with available resources.",
                suggested_action="Obtain a target budget range or preferred milestone billing model before detailed scoping.",
            )

        # Domain-specific missing checks (strict word-boundary & exclusion-aware matching on current scope)
        if re.search(r"\b(?:payments?|checkout|billing|subscriptions?|payment\s+functionality)\b", missing_eval_lower):
            if not re.search(r"\b(?:stripe|razorpay|paypal|upi|square|paytm)\b", missing_eval_lower):
                add_missing(
                    name="Payment Gateway & Supported Methods",
                    category="Integrations",
                    explanation="Payment functionality was requested, but no payment provider (e.g., Stripe, Razorpay, PayPal), currency, or checkout flow was supplied.",
                    question="Which payment gateway (e.g., Stripe, Razorpay, PayPal) and payment methods/currencies should be integrated?",
                    priority="High",
                    reason="Payment provider choice affects backend webhooks, compliance, fees, and supported regions.",
                    suggested_action="Confirm preferred payment provider, supported currencies, and refund workflow.",
                )

        is_ecommerce_scope = _has_ecommerce_commerce_context(missing_eval_lower)
        if is_ecommerce_scope:
            if not re.search(r"\b(?:sku|inventory\s+(?:tracking|rules|sync)|out\s+of\s+stock|variants?\s+(?:and|like|such\s+as))\b", missing_eval_lower):
                add_missing(
                    name="Product Catalog, Inventory & Variant Details",
                    category="Scope",
                    explanation="Details on product categories, SKU variants (e.g., sizes/colours), inventory tracking rules, and tax configuration were not supplied.",
                    question="Which product variants (e.g., sizes, colours), inventory tracking rules, and admin catalog management features are needed?",
                    priority="High",
                    reason="Catalog complexity and inventory management directly shape database design and admin workflows.",
                    suggested_action="Confirm product variant structure, inventory tracking rules, and catalog management requirements.",
                )
        if (is_ecommerce_scope and not re.search(r"\b(?:digital\s+products?\s+only|downloadable\s+only|no\s+shipping)\b", missing_eval_lower)) or _has_physical_shipping_context(missing_eval_lower):
            if not re.search(r"\b(?:fedex|ups|dhl|usps|shiprocket|shipping\s+(?:rates?|zones?|regions?|carriers?)|flat[- ]rate\s+shipping)\b", missing_eval_lower):
                add_missing(
                    name="Shipping Rules & Delivery Regions",
                    category="Scope",
                    explanation="Shipping, delivery, or online retail scope was requested without specifying supported delivery regions, carrier integrations, or shipping rate rules.",
                    question="Which countries/regions do you ship to, and how should shipping rates and carrier tracking integrations work?",
                    priority="High",
                    reason="Shipping zones, carrier APIs, and rate calculations affect checkout flows and fulfillment integrations.",
                    suggested_action="Confirm supported delivery regions, shipping pricing rules, and carrier/tracking provider.",
                )

        has_explicit_page_spec = bool(
            re.search(r"\b\d+\s+(?:pages?|screens?|views?)\b|\bsitemap\b|\bpages?\s*[:\-]\s*[^,\n]+(?:,\s*[^,\n]+)+", missing_eval_lower)
        )
        if re.search(r"\b(?:website|web\s+site|portal|landing\s+page|portfolio)\b", missing_eval_lower) and not is_headless_backend_only:
            if not has_explicit_page_spec:
                add_missing(
                    name="Page Count & Sitemap Structure",
                    category="Scope",
                    explanation="The exact number of pages or navigation structure (e.g., Home, About, Services, Pricing, Contact) was not supplied.",
                    question="How many pages are required and what sections should appear on each page?",
                    priority="High",
                    reason="Page count directly determines design, content, and frontend development scope.",
                    suggested_action="Agree on an explicit page count and sitemap outline before UI design.",
                )

        has_auth_request = bool(
            re.search(r"\b(?:login|log\s+in|auth(?:entication)?|sign[- ]?in|sign[- ]?up|create\s+an\s+account|user\s+accounts?|password)\b", missing_eval_lower)
        )
        has_auth_method = bool(re.search(r"\b(?:oauth|google\s+login|sso|otp|jwt|mfa|2fa|saml|email/password|auth0|keycloak)\b", missing_eval_lower))
        has_roles_spec = bool(extracted_roles) or bool(re.search(r"\b(?:role[- ]based|rbac|roles\s+and\s+permissions|admin\s+and\s+\w+)\b", missing_eval_lower))
        if has_auth_request:
            if not (has_auth_method and has_roles_spec) and not re.search(
                r"\b(?:oauth|sso|otp|rbac|role[- ]based)\b", missing_eval_lower
            ):
                add_missing(
                    name="Authentication Rules & User Roles",
                    category="Security",
                    explanation="Account creation or login was requested, but authentication method (email/password, OAuth, OTP), password recovery, and role permissions were not supplied.",
                    question="What login method do you prefer (email/password, Google OAuth, OTP), and what permissions should each user role have?",
                    priority="High",
                    reason="Role-based permissions and auth mechanisms affect every protected screen and API endpoint.",
                    suggested_action="Document user roles, permission boundaries, and login method before backend API design.",
                )

        if re.search(r"\b(?:attendance(?:\s+tracking)?|time\s+tracking|student\s+management|management\s+system|crm|erp)\b", missing_eval_lower):
            if not (re.search(r"\b(?:csv|pdf)\b", missing_eval_lower) and re.search(r"\b(?:notifications?|alerts?|email|sms)\b", missing_eval_lower)):
                add_missing(
                    name="Workflow Rules, Reporting & Data Exports",
                    category="Scope",
                    explanation="Operational rules (e.g., permissions, audit history, CSV/PDF exports, notifications) were not supplied.",
                    question="What specific reports, notifications, or export formats (CSV/PDF) do users need from the system?",
                    priority="Medium",
                    reason="Clarifies daily operational workflows before database schema design.",
                    suggested_action="Confirm core operational rules, reporting needs, and export formats (CSV/PDF).",
                )

        has_explicit_dashboard_metrics = bool(
            re.search(r"\b(?:kpis?|metrics\s+(?:include|are|:)|charts?\s+(?:for|showing)|revenue\s+and\s+)\b", missing_eval_lower)
        )
        if re.search(r"\b(?:dashboard|analytics|charts?|metrics|reporting\s+module)\b", missing_eval_lower) and not has_explicit_dashboard_metrics:
            add_missing(
                name="Dashboard Metrics & Data Visualizations",
                category="Scope",
                explanation="A dashboard or analytics view was requested without specifying which KPIs, filters, charts, or user views it must display.",
                question="Which key metrics, charts, and date/status filters should be visible on the dashboard?",
                priority="Medium",
                reason="Avoids building generic charts that miss real decision-making needs.",
                suggested_action="List exact dashboard KPIs, filter controls, and chart views with the client.",
            )

        if re.search(r"\b(?:image\s+gallery|photo\s+gallery|gallery|portfolio|photos?|photographer|videos?|media\s+library)\b", missing_eval_lower):
            if not re.search(r"\b\d+\s+(?:images?|photos?|albums?|videos?)\b", missing_eval_lower):
                add_missing(
                    name="Media Volume, Categories & Content Ownership",
                    category="Content",
                    explanation="Details on image/album count, whether the client supplies final edited photos, and whether a CMS is needed to upload new media were not supplied.",
                    question="How many images or albums will the gallery showcase initially, and do you need an admin interface to upload new photos yourself?",
                    priority="High",
                    reason="Determines whether a static gallery suffices or a CMS/storage pipeline is needed.",
                    suggested_action="Confirm initial media count and whether self-serve CMS uploads are required.",
                )

        if re.search(r"\b(?:contact\s+form|inquiry\s+form|feedback\s+form|booking\s+form|lead\s+form|inquiries)\b", missing_eval_lower):
            if not (re.search(r"\bfields?\s*[:\-]\s*[^,\n]+,", missing_eval_lower) and re.search(r"\bsend\s+to\b|@", missing_eval_lower)):
                add_missing(
                    name="Form Fields & Submission Routing",
                    category="Integrations",
                    explanation="The required form fields, destination email/CRM, auto-replies, and spam protection were not supplied.",
                    question="Which fields should the contact form collect, and where should submissions be sent (email address, CRM, or database)?",
                    priority="Medium",
                    reason="Ensures form submissions reach the client reliably without spam.",
                    suggested_action="Collect required form fields, destination email/CRM, and anti-spam preferences.",
                )

        if re.search(r"\b(?:third[- ]party|webhook|external\s+api|api\s+integration|sync)\b", missing_eval_lower) and not any(
            k in missing_eval_lower for k in ["stripe", "razorpay", "paypal", "twilio", "sendgrid", "shopify", "oauth", "rest api docs", "swagger"]
        ):
            add_missing(
                name="Third-Party API & Integration Specifications",
                category="Integrations",
                explanation="External APIs, webhooks, or data syncing were referenced without naming specific providers, authentication keys, or documentation.",
                question="Which third-party APIs or external systems must be integrated, and do you have API docs and sandbox credentials?",
                priority="High",
                reason="Third-party API quirks, rate limits, and auth flows directly govern backend integration risk.",
                suggested_action="Request exact third-party service names, API documentation, and sandbox credentials.",
            )

        if re.search(r"\b(?:patient|medical|clinic|health|healthcare|finance|banking|legal|personal\s+data|kyc)\b", missing_eval_lower) and not re.search(
            r"\b(?:gdpr|hipaa|pci[- ]dss|soc\s*2|ccpa|encryption|privacy\s+policy|compliance)\b", missing_eval_lower
        ):
            add_missing(
                name="Security, Privacy & Compliance Requirements",
                category="Security",
                explanation="Sensitive domain data (healthcare, finance, legal, or personal records) appears involved without specifying regulatory compliance or encryption rules.",
                question="Are there specific regulatory or data-privacy standards required (e.g., HIPAA, GDPR, PCI-DSS, encryption, audit logging)?",
                priority="High",
                reason="Compliance rules determine hosting region, data retention, encryption, and audit controls.",
                suggested_action="Confirm applicable compliance standards (GDPR/HIPAA/PCI) and data handling policies before architecture lock.",
            )

        if re.search(r"\b(?:notifications?|alerts?|reminders?|messaging)\b", missing_eval_lower) and not re.search(
            r"\b(?:email|sms|push|in[- ]app|whatsapp|slack)\b", missing_eval_lower
        ):
            add_missing(
                name="Notification Channels & Trigger Rules",
                category="Integrations",
                explanation="Alerts or reminders were requested without specifying delivery channels (email, SMS, push, in-app) or trigger timing.",
                question="Which notification channels (email, SMS, in-app, push) should be used and what events trigger each alert?",
                priority="Medium",
                reason="SMS and push gateways add external account setup and per-message cost considerations.",
                suggested_action="Specify notification channels (email, SMS, push, in-app) and event triggers.",
            )

        if (
            not audience_phrase
            and not extracted_roles
            and not re.search(
                r"\b(?:customer|user|student|teacher|patient|doctor|photographer|admin|staff|client|member|buyer|seller|employee|vendor|merchant|guest|visitor|manager|analyst|driver|operator|tenant|recruiter|candidate)\b",
                missing_eval_lower,
            )
        ):
            add_missing(
                name="Target Audience & User Personas",
                category="Scope",
                explanation="No explicit target users, buyer persona, or customer segment was identified in the request.",
                question="Who are the primary users/customers of this product and what distinct user roles are needed?",
                priority="Medium",
                reason="Target personas shape UX complexity, onboarding, and access permissions.",
                suggested_action="Confirm primary user groups and distinct permission roles.",
            )

        if not confirmed_tech:
            add_missing(
                name="Technical Stack, Hosting & Domain Setup",
                category="Technical",
                explanation="No preferred technology stack, CMS, hosting platform, or domain ownership details were supplied.",
                question="Do you have any preferred technologies/platforms, and do you already own a domain name and hosting account?",
                priority="Medium",
                reason="Clarifies infrastructure ownership and deployment constraints early.",
                suggested_action="Confirm preferred stack constraints, domain ownership, and target hosting environment.",
            )

        if is_headless_backend_only:
            if not has_auth_method:
                add_missing(
                    name="API Authentication, Rate Limits & Error Contracts",
                    category="Security",
                    explanation="An API/backend system was requested without specifying API authentication (API keys, JWT, OAuth), rate limits, or payload contracts.",
                    question="What authentication mechanism (API keys, JWT, OAuth) and rate-limiting or error-handling standards should the API enforce?",
                    priority="High",
                    reason="API security and contract specifications determine backend architecture and client integration.",
                    suggested_action="Confirm API authentication scheme, rate limits, and OpenAPI/schema expectations.",
                )
        elif not any(k in missing_eval_lower for k in ["brand", "logo", "color", "colour", "figma", "design system", "theme"]):
            add_missing(
                name="Brand Assets & Design References",
                category="Design",
                explanation="No brand colours, logos, typography, wireframes, or reference links were supplied.",
                question="Do you have an existing logo, brand colours, or reference websites you'd like the design to align with?",
                priority="Medium",
                reason="Reduces visual revision cycles during UI design.",
                suggested_action="Request logo files, brand colours/fonts, or reference links prior to UI mockups.",
            )

        # Contextual checks for detailed multi-requirement specifications / documents
        is_detailed_spec = len(parse_text) >= 240 or ("\n" in parse_text and len(non_meta_confirmed) >= 4)
        if is_detailed_spec:
            if not re.search(r"\b(?:hosting|deploy(?:ment)?|aws|azure|gcp|vercel|netlify|heroku|docker|kubernetes|on[- ]premise|local|xampp|ci/cd)\b", missing_eval_lower):
                add_missing(
                    name="Deployment Environment & Ongoing Maintenance",
                    category="Deployment",
                    explanation="The specification outlines a multi-module build without specifying hosting infrastructure, CI/CD, or post-launch maintenance ownership.",
                    question="Where will the system be deployed (cloud provider or on-premise), and who handles post-launch maintenance?",
                    priority="Medium",
                    reason="Deployment target and support expectations directly affect DevOps setup and handover.",
                    suggested_action="Confirm target hosting environment, CI/CD responsibilities, and post-launch support terms.",
                )
            if not re.search(r"\b(?:acceptance\s+criteria|definition\s+of\s+done|uat|unit\s+tests?|integration\s+tests?|qa\s+sign[- ]?off)\b", missing_eval_lower):
                add_missing(
                    name="Acceptance Criteria & QA Sign-Off",
                    category="Acceptance Criteria",
                    explanation="No measurable acceptance criteria, UAT process, or quality sign-off definition was provided for completion.",
                    question="What measurable acceptance criteria or user-acceptance testing (UAT) sign-off steps define project completion?",
                    priority="Medium",
                    reason="Clear acceptance criteria prevent subjective sign-off disputes at delivery.",
                    suggested_action="Document measurable acceptance criteria and UAT sign-off rules before milestone 1.",
                )

        if not responsibilities_list and not is_headless_backend_only:
            add_missing(
                name="Content & Asset Responsibilities",
                category="Responsibility",
                explanation="It was not specified who will provide copywriting, images, legal pages, and third-party API accounts.",
                question="Will you supply the written copy, images, and third-party accounts (hosting, payment gateway), or should we handle those?",
                priority="Low",
                reason="Prevents launch delays caused by waiting on client-provided assets.",
                suggested_action="Assign clear ownership for copywriting, imagery, legal pages, and third-party accounts.",
            )

    # 10. Assemble clean, concise, grammatically complete Project Brief strictly from Confirmed items ONLY
    def _with_article(noun_phrase: str) -> str:
        low_p = noun_phrase.lower() if not noun_phrase.isupper() else noun_phrase
        use_an = bool(re.match(r"^(?:[aeio]|u(?![ns]?i[tv]|se)|h(?:our|onest))", low_p))
        return f"{'an' if use_an else 'a'} {low_p}"

    overview_sentences: List[str] = []
    first_sentence_parts: List[str] = []
    dedup_products: List[str] = []
    _web_syn_re = re.compile(r"\b(?:web\s*site|site|web\s+app(?:lication)?|web\s+portal|portal)\b", re.I)
    for prod in core_products:
        p_tokens = _canonical_req_tokens(prod) - {"web"}
        if any(p_tokens and p_tokens.issubset(_canonical_req_tokens(ex) - {"web"}) for ex in dedup_products):
            continue
        if not p_tokens and _web_syn_re.search(prod) and any(_web_syn_re.search(ex) for ex in dedup_products):
            continue
        dedup_products = [
            ex
            for ex in dedup_products
            if not ((_canonical_req_tokens(ex) - {"web"}).issubset(p_tokens) and (_canonical_req_tokens(ex) - {"web"} or _web_syn_re.search(prod)))
        ]
        dedup_products.append(prod)

    if dedup_products:
        formatted_prods = []
        for idx, prod in enumerate(dedup_products[:3]):
            formatted_prods.append(_with_article(prod) if idx == 0 else (prod.lower() if not prod.isupper() else prod))
        if len(formatted_prods) == 1:
            first_sentence_parts.append(f"Build {formatted_prods[0]}")
        elif len(formatted_prods) == 2:
            first_sentence_parts.append(f"Build {formatted_prods[0]} and {formatted_prods[1]}")
        else:
            first_sentence_parts.append(
                f"Build {', '.join(formatted_prods[:-1])}, and {formatted_prods[-1]}"
            )
    elif metadata_project_title and non_meta_confirmed:
        first_sentence_parts.append(f"Develop {metadata_project_title}")
    elif non_meta_confirmed:
        first_sentence_parts.append("Develop the requested software system")

    if first_sentence_parts:
        joined_prods_low = " ".join(dedup_products).lower()
        if audience_phrase and audience_phrase.lower() not in joined_prods_low:
            first_sentence_parts.append(f"for {audience_phrase}")
        s1 = " ".join(first_sentence_parts).strip() + "."
        overview_sentences.append(s1[0].upper() + s1[1:])

    # Summarize complete confirmed capabilities without joining ungrammatical fragments
    concise_feat_labels: List[str] = []
    for f_item in extracted_features:
        f_trimmed = f_item.strip()
        actor_cap_m = re.match(
            r"^(?:the\s+|all\s+|registered\s+|authenticated\s+|authorized\s+)?([a-z][a-z\s-]{1,24})\s+"
            r"(?:can|could|should|must|shall|will|needs?\s+to)\s+(?:be\s+able\s+to\s+)?(.+)$",
            f_trimmed,
            flags=re.IGNORECASE,
        )
        if actor_cap_m:
            actor_part = actor_cap_m.group(1).strip().lower()
            action_part = actor_cap_m.group(2).strip(" .,:;-")
            if actor_part in {"system", "app", "application", "platform", "software", "portal", "website", "solution", "tool", "service"}:
                f_clean = action_part
            else:
                f_clean = f"allowing {actor_part} to {action_part}"
        else:
            f_clean = re.sub(
                r"^(?:(?:the\s+)?(?:system|app(?:lication)?|platform|software|portal|website|solution|tool|service)|"
                r"customers?|users?|clients?|students?|teachers?|admins?|administrators?|staff|hr\s+managers?|recruiters?)\s+"
                r"(?:can|could|should|must|shall|will|needs?\s+to)\s+(?:be\s+able\s+to\s+)?",
                "",
                f_trimmed,
                flags=re.IGNORECASE,
            ).strip(" .,:;-")
        words_f = f_clean.split()
        if (
            not f_clean
            or len(words_f) > 22
            or re.match(r"^(?:to|and|or|with|for|in|by|on)\b", f_clean, flags=re.IGNORECASE)
            or _is_structural_heading_or_label(f_clean)
            or _is_pure_quality_expectation_phrase(f_clean)
            or _is_problem_or_current_state_clause(f_clean)
            or _is_academic_or_admin_metadata_line(f_clean)
            or _is_meaningless_fragment(f_clean)
        ):
            continue
        # Avoid ungrammatical "include create ..." or "include make these ..." when system-subject left a bare verb
        if re.match(r"^(?:make)\b", f_clean, flags=re.IGNORECASE):
            f_clean = f"making {f_clean[4:].strip()}"
        elif re.match(r"^(?:create|manage|add|update|delete|remove|view|track|search|build|generate|send|hash)\b", f_clean, flags=re.IGNORECASE):
            f_clean = f"support to {f_clean[0].lower() + f_clean[1:]}"
        formatted_cap = f_clean[0].upper() + f_clean[1:] if f_clean.lower().startswith(("allowing ", "making ", "support to ")) else _title_case_phrase(f_clean)
        if formatted_cap.lower() not in {c.lower() for c in concise_feat_labels}:
            concise_feat_labels.append(formatted_cap)
        if len(concise_feat_labels) >= 4:
            break

    if overview_sentences and concise_feat_labels:
        if len(concise_feat_labels) == 1:
            overview_sentences.append(f"Confirmed core capability: {concise_feat_labels[0]}.")
        elif len(concise_feat_labels) == 2:
            overview_sentences.append(
                f"Confirmed core capabilities include {concise_feat_labels[0].lower()} and {concise_feat_labels[1].lower()}."
            )
        else:
            overview_sentences.append(
                f"Confirmed core capabilities include {concise_feat_labels[0].lower()}"
                + "".join(f", {c.lower()}" for c in concise_feat_labels[1:-1])
                + f", and {concise_feat_labels[-1].lower()}."
            )

    if overview_sentences:
        tbc_areas = []
        if timeline_str == "To be confirmed." and not _is_excluded_missing_concept("timeline", "Timeline", excluded_scope_text):
            tbc_areas.append("timeline")
        if not budget_info and not _is_excluded_missing_concept("budget", "Budget", excluded_scope_text):
            tbc_areas.append("budget")
        if not responsibilities_list and not is_headless_backend_only:
            tbc_areas.append("responsibilities")
        if tbc_areas:
            if len(tbc_areas) == 1:
                tbc_joined = tbc_areas[0].capitalize()
            elif len(tbc_areas) == 2:
                tbc_joined = f"{tbc_areas[0].capitalize()} and {tbc_areas[1]}"
            else:
                tbc_joined = ", ".join(tbc_areas[:-1]).capitalize() + f", and {tbc_areas[-1]}"
            overview_sentences.append(
                f"{tbc_joined} details remain to be confirmed."
            )
        else:
            overview_sentences.append("Any unspecified acceptance criteria remain to be confirmed.")
        project_overview = " ".join(overview_sentences)
    else:
        project_overview = "To be confirmed."

    objectives = []
    # Extract explicit client goals/objectives stated directly in the request
    goal_patterns = [
        r"\b(?:objective|goal|aim|purpose)\s*(?:is|are|:)\s*([^\n.!?]+)",
        r"\b(?:in\s+order\s+to|so\s+that|designed\s+to|aimed\s+at)\s+([^\n.!?,;]{6,95})",
    ]
    seen_obj_lower = set()
    for s_obj in section_extracted_objectives:
        if s_obj.lower() not in seen_obj_lower:
            seen_obj_lower.add(s_obj.lower())
            objectives.append(s_obj)
    for q_obj in quality_objectives:
        if q_obj.lower() not in seen_obj_lower:
            seen_obj_lower.add(q_obj.lower())
            objectives.append(q_obj)
    for gp in goal_patterns:
        for gm in re.finditer(gp, parse_text, flags=re.IGNORECASE):
            raw_obj = gm.group(1).strip(" .,:;-")
            if len(raw_obj) >= 6:
                formatted_obj = _title_case_phrase(raw_obj) + "."
                if formatted_obj.lower() not in seen_obj_lower:
                    seen_obj_lower.add(formatted_obj.lower())
                    objectives.append(formatted_obj)

    if core_products:
        core_obj = f"Deliver the requested {core_products[0].lower()} based on confirmed scope."
        if core_obj.lower() not in seen_obj_lower:
            seen_obj_lower.add(core_obj.lower())
            objectives.append(core_obj)
    for feat in extracted_features:
        feat_obj = f"Implement {feat.lower()} as explicitly requested by the client."
        if feat_obj.lower() not in seen_obj_lower:
            seen_obj_lower.add(feat_obj.lower())
            objectives.append(feat_obj)
    if not objectives:
        objectives = ["To be confirmed."]

    brief_features = extracted_features if extracted_features else (
        [core_products[0]] if core_products else ["To be confirmed."]
    )
    brief_deliverables = [d["title"] for d in deliverables] if deliverables else ["To be confirmed."]

    # 11. Extract explicit client priorities (Must-Have / Phase 1 vs. Phase 2 / urgency)
    priorities_list: List[str] = []
    seen_prio_lower = set()

    def _add_priority(entry: str) -> None:
        cleaned_p = entry.strip()
        if cleaned_p and cleaned_p.lower() not in seen_prio_lower:
            seen_prio_lower.add(cleaned_p.lower())
            priorities_list.append(cleaned_p)

    high_prio_patterns = [
        r"\b(?:top\s+priority|highest\s+priority|priority\s*(?:is|1|high)?|must[- ]have|essential|critical|phase\s*1|v1|mvp)\s*[:\-]?\s*([^\n.!?;]{4,90})",
        r"\bfocus\s+first\s+on\s+([^\n.!?;]{4,90})",
    ]
    for hp in high_prio_patterns:
        for hm in re.finditer(hp, parse_text, flags=re.IGNORECASE):
            val = hm.group(1).strip(" .,:;-")
            if val and not re.match(r"^(?:is|are|to|be)$", val, flags=re.IGNORECASE):
                _add_priority(f"High Priority / Phase 1 (stated): {_title_case_phrase(val)}")

    _, _, future_opt_scope = extract_scope_partitions(text)
    low_prio_corpus = f"{parse_text}\n{future_opt_scope}".strip()
    low_prio_patterns = [
        r"\b(?:nice[- ]to[- ]have|optional|secondary|phase\s*2|v2|later\s+phase|future\s+enhancements?)\s*[:\-]?\s*([^\n.!?;]{4,90})",
    ]
    for lp in low_prio_patterns:
        for lm in re.finditer(lp, low_prio_corpus, flags=re.IGNORECASE):
            val = lm.group(1).strip(" .,:;-")
            if val:
                _add_priority(f"Secondary / Phase 2 (stated): {_title_case_phrase(val)}")
    if future_opt_scope:
        for opt_ln in future_opt_scope.splitlines():
            opt_clean = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", opt_ln.strip()).strip(" .,:;-")
            opt_clean = re.sub(
                r"^(?:future\s+(?:scope|enhancements?|phase)|phase\s*2|optional(?:\s+features?)?|nice[- ]to[- ]have)\s*[:\-]?\s*",
                "",
                opt_clean,
                flags=re.IGNORECASE,
            ).strip(" .,:;-")
            if len(opt_clean) >= 4 and not any(opt_clean.lower() in p.lower() for p in priorities_list):
                _add_priority(f"Secondary / Future Scope (stated): {_title_case_phrase(opt_clean)}")

    if not priorities_list:
        for u_item in unclear:
            if (u_item.get("category") or "").lower() == "timeline" and u_item.get("evidence"):
                _add_priority(
                    f"Urgency stated ('{u_item['evidence']}') — exact launch schedule and feature priority ranking to be confirmed."
                )

    raw_payload = {
        "confirmed": confirmed,
        "unclear": unclear,
        "missing": missing,
        "project_brief": {
            "project_overview": project_overview,
            "project_objectives": objectives,
            "functional_requirements": brief_features,
            "confirmed_features": brief_features,
            "deliverables": brief_deliverables,
            "technical_requirements": confirmed_tech if confirmed_tech else ["To be confirmed."],
            "constraints": constraints_list if constraints_list else ["To be confirmed."],
            "priorities": priorities_list if priorities_list else ["To be confirmed."],
            "timeline": timeline_str,
            "responsibilities": responsibilities_list if responsibilities_list else ["To be confirmed."],
        },
        "deliverables": deliverables,
        "clarification_questions": questions,
    }

    return _sanitize_and_validate_payload(
        raw_data=raw_payload,
        original_request=text,
        analysis_mode="rule_based_fallback",
        provider_info="Demo Rule-Based Analyzer",
        notice=(
            "Running in transparent Rule-Based Demo Mode because no live LLM API key "
            "(GEMINI_API_KEY or OPENAI_API_KEY) is currently configured on the server."
        ),
        manual_request=manual_request,
        uploaded_documents=uploaded_documents,
    )


async def analyze_project_request(
    project_request: str = "",
    documents: Optional[List[UploadedDocumentPayload]] = None,
) -> AnalyzeResponse:
    """Analyze manually typed client requirements and any uploaded document texts."""
    docs_list = list(documents or [])
    manual_clean = (project_request or "").strip()
    cleaned_request = build_combined_request_text(manual_clean, docs_list)
    llm_input = build_labelled_request_for_llm(manual_clean, docs_list)

    force_fallback = os.getenv("FORCE_FALLBACK", "false").lower() == "true"

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1"

    if not force_fallback and gemini_key:
        try:
            raw_json = await _call_gemini(llm_input, gemini_key, gemini_model)
            return _sanitize_and_validate_payload(
                raw_data=raw_json,
                original_request=cleaned_request,
                analysis_mode="llm",
                provider_info=f"Google Gemini ({gemini_model})",
                notice=None,
                manual_request=manual_clean,
                uploaded_documents=docs_list,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            fallback = run_rule_based_analysis(
                cleaned_request,
                manual_request=manual_clean,
                uploaded_documents=docs_list,
            )
            fallback.notice = (
                f"Gemini LLM call failed ({type(exc).__name__}); transparently fell back "
                "to the Rule-Based Analyzer."
            )
            return fallback

    if not force_fallback and openai_key:
        try:
            raw_json = await _call_openai_compatible(
                llm_input, openai_key, openai_model, openai_base_url
            )
            return _sanitize_and_validate_payload(
                raw_data=raw_json,
                original_request=cleaned_request,
                analysis_mode="llm",
                provider_info=f"OpenAI Compatible ({openai_model})",
                notice=None,
                manual_request=manual_clean,
                uploaded_documents=docs_list,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            fallback = run_rule_based_analysis(
                cleaned_request,
                manual_request=manual_clean,
                uploaded_documents=docs_list,
            )
            fallback.notice = (
                f"LLM API call failed ({type(exc).__name__}); transparently fell back "
                "to the Rule-Based Analyzer."
            )
            return fallback

    return run_rule_based_analysis(
        cleaned_request,
        manual_request=manual_clean,
        uploaded_documents=docs_list,
    )


async def analyze_scope_creep(request: ScopeCheckRequest) -> ScopeCheckResponse:
    """Compare a follow-up client message against baseline scope using LLM or rule-based fallback."""
    force_fallback = os.getenv("FORCE_FALLBACK", "false").lower() == "true"

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1"

    user_prompt = build_scope_check_user_prompt(
        original_request=request.original_request,
        confirmed_scope=request.confirmed_scope,
        original_timeline=request.original_timeline or "To be confirmed.",
        original_budget=request.original_budget or "To be confirmed.",
        follow_up_message=request.follow_up_message,
    )

    if not force_fallback and gemini_key:
        try:
            raw_json = await _call_gemini(
                request.follow_up_message,
                gemini_key,
                gemini_model,
                system_prompt=SCOPE_CHECK_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            return sanitize_scope_check_response(
                raw_data=raw_json,
                request=request,
                analysis_mode="llm",
                provider_info=f"Google Gemini ({gemini_model})",
                evidence_finder=_find_verbatim_evidence,
                notice=None,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            fallback = run_rule_based_scope_check(request, _find_verbatim_evidence)
            fallback.notice = (
                f"Gemini LLM call failed ({type(exc).__name__}); transparently fell back "
                "to the Rule-Based Scope Analyzer."
            )
            return fallback

    if not force_fallback and openai_key:
        try:
            raw_json = await _call_openai_compatible(
                request.follow_up_message,
                openai_key,
                openai_model,
                openai_base_url,
                system_prompt=SCOPE_CHECK_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            return sanitize_scope_check_response(
                raw_data=raw_json,
                request=request,
                analysis_mode="llm",
                provider_info=f"OpenAI Compatible ({openai_model})",
                evidence_finder=_find_verbatim_evidence,
                notice=None,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            fallback = run_rule_based_scope_check(request, _find_verbatim_evidence)
            fallback.notice = (
                f"LLM API call failed ({type(exc).__name__}); transparently fell back "
                "to the Rule-Based Scope Analyzer."
            )
            return fallback

    return run_rule_based_scope_check(request, _find_verbatim_evidence)


async def generate_negotiation_message(request: NegotiationRequest) -> NegotiationResponse:
    """Draft a client negotiation message grounded in existing analysis and scope-check evidence."""
    force_fallback = os.getenv("FORCE_FALLBACK", "false").lower() == "true"

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1"

    resolved_scenario = (
        determine_recommended_scenario(request)
        if request.scenario == "auto"
        else request.scenario
    )

    unclear_lines = [
        f'{u.name} (evidence: "{u.evidence or "n/a"}"): {u.explanation or ""}'.strip()
        for u in request.unclear_items
    ]
    conflict_lines = [
        f'{c.name} (evidence: "{c.evidence or "n/a"}"): {c.explanation or ""}'.strip()
        for c in request.conflicts
    ]
    scope_change_lines = [
        f'{sc.description} [{sc.category}, {sc.severity}] (evidence: "{sc.evidence or "n/a"}")'.strip()
        for sc in request.scope_changes
    ]

    user_prompt = build_negotiation_user_prompt(
        scenario=resolved_scenario,
        tone=request.tone,
        original_request=request.original_request,
        confirmed_scope=request.confirmed_scope,
        unclear_lines=unclear_lines,
        missing_items=request.missing_items,
        clarification_questions=request.clarification_questions,
        conflict_lines=conflict_lines,
        scope_change_lines=scope_change_lines,
        follow_up_message=request.follow_up_message,
        original_timeline=request.original_timeline or "To be confirmed.",
        original_budget=request.original_budget or "To be confirmed.",
        custom_notes=request.custom_notes,
    )

    if not force_fallback and gemini_key:
        try:
            raw_json = await _call_gemini(
                request.original_request,
                gemini_key,
                gemini_model,
                system_prompt=NEGOTIATION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            return sanitize_negotiation_response(
                raw_data=raw_json,
                request=request,
                analysis_mode="llm",
                provider_info=f"Google Gemini ({gemini_model})",
                evidence_finder=_find_verbatim_evidence,
                notice=None,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            return run_rule_based_negotiation(
                request,
                _find_verbatim_evidence,
                notice=(
                    f"Gemini LLM call failed ({type(exc).__name__}); transparently fell back "
                    "to the Rule-Based Negotiation Assistant."
                ),
            )

    if not force_fallback and openai_key:
        try:
            raw_json = await _call_openai_compatible(
                request.original_request,
                openai_key,
                openai_model,
                openai_base_url,
                system_prompt=NEGOTIATION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            return sanitize_negotiation_response(
                raw_data=raw_json,
                request=request,
                analysis_mode="llm",
                provider_info=f"OpenAI Compatible ({openai_model})",
                evidence_finder=_find_verbatim_evidence,
                notice=None,
            )
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            return run_rule_based_negotiation(
                request,
                _find_verbatim_evidence,
                notice=(
                    f"LLM API call failed ({type(exc).__name__}); transparently fell back "
                    "to the Rule-Based Negotiation Assistant."
                ),
            )

    return run_rule_based_negotiation(request, _find_verbatim_evidence)
