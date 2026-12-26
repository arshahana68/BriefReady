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
    compute_acceptance_recommendation,
    compute_clarity_score,
    compute_feasibility_analysis,
    detect_conflicts,
    detect_missing_dependencies,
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

    confirmed_items: List[RequirementItem] = []
    unclear_items: List[RequirementItem] = []
    missing_items: List[RequirementItem] = []
    questions_by_topic: Dict[str, Dict[str, Any]] = {}
    for q in raw_data.get("clarification_questions", []):
        rel = str(q.get("related_to") or "").strip().lower()
        if rel and rel not in questions_by_topic:
            questions_by_topic[rel] = q

    for idx, item in enumerate(raw_data.get("confirmed", []), start=1):
        evidence = _find_verbatim_evidence(original_request, item.get("evidence"))
        if not evidence:
            # Never keep a Confirmed requirement without verifiable evidence in original text
            continue
        source_type, source_document = resolve_evidence_provenance(
            evidence, manual_clean, docs_list, _find_verbatim_evidence
        )
        confirmed_items.append(
            RequirementItem(
                id=str(item.get("id") or f"conf-{idx}"),
                name=str(item.get("name") or "Confirmed Requirement").strip(),
                status="Confirmed",
                explanation=str(
                    item.get("explanation")
                    or "Explicitly stated in the original client request."
                ).strip(),
                evidence=evidence,
                category=item.get("category") or "Scope",
                source_type=source_type,
                source_document=source_document,
            )
        )

    for idx, item in enumerate(raw_data.get("unclear", []), start=1):
        evidence = _find_verbatim_evidence(original_request, item.get("evidence"))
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

    for idx, item in enumerate(raw_data.get("missing", []), start=1):
        cat_val = item.get("category") or "Scope"
        sev_val, action_val = _resolve_finding_metadata(item, "Missing", cat_val, questions_by_topic)
        missing_items.append(
            RequirementItem(
                id=str(item.get("id") or f"miss-{idx}"),
                name=str(item.get("name") or "Missing Requirement").strip(),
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

    brief_raw = raw_data.get("project_brief") or {}
    timeline_val = str(brief_raw.get("timeline") or "").strip() or "To be confirmed."
    overview_val = (
        str(brief_raw.get("project_overview") or "").strip() or "To be confirmed."
    )
    raw_func = brief_raw.get("functional_requirements") or brief_raw.get("confirmed_features") or []
    raw_feat = brief_raw.get("confirmed_features") or brief_raw.get("functional_requirements") or []
    func_reqs_clean = _clean_brief_list(raw_func)
    conf_feat_clean = _clean_brief_list(raw_feat)
    if func_reqs_clean == ["To be confirmed."] and conf_feat_clean != ["To be confirmed."]:
        func_reqs_clean = list(conf_feat_clean)
    elif conf_feat_clean == ["To be confirmed."] and func_reqs_clean != ["To be confirmed."]:
        conf_feat_clean = list(func_reqs_clean)

    project_brief = ProjectBrief(
        project_overview=overview_val,
        project_objectives=_clean_brief_list(brief_raw.get("project_objectives") or []),
        functional_requirements=func_reqs_clean,
        confirmed_features=conf_feat_clean,
        deliverables=_clean_brief_list(brief_raw.get("deliverables") or []),
        technical_requirements=_clean_brief_list(
            brief_raw.get("technical_requirements") or []
        ),
        constraints=_clean_brief_list(brief_raw.get("constraints") or []),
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
        evidence = _find_verbatim_evidence(original_request, item.get("evidence"))
        if item.get("evidence") and not evidence:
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
        r"\b(?:quickly|urgently|urgent|soon|immediately|right away|fast delivery)\b",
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
        r"\b(?:low[- ]cost|cheap|affordable|cost[- ]effective|budget[- ]friendly|tight\s+budget|reasonable\s+price)\b",
        "Ambiguous budget expectation",
        "Budget",
        "Qualitative cost terms do not establish an actual budget ceiling or acceptable engagement model.",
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
]

TECH_PATTERNS: List[Tuple[str, str]] = [
    (r"\breact(?:\.js)?\b", "React"),
    (r"\bnext\.?js\b", "Next.js"),
    (r"\bvue(?:\.js)?\b", "Vue.js"),
    (r"\bangular\b", "Angular"),
    (r"\bpython\b", "Python"),
    (r"\bfastapi\b", "FastAPI"),
    (r"\bdjango\b", "Django"),
    (r"\bflask\b", "Flask"),
    (r"\bnode\.?js\b", "Node.js"),
    (r"\bexpress\b", "Express"),
    (r"\btypescript\b", "TypeScript"),
    (r"\bjavascript\b", "JavaScript"),
    (r"\btailwind(?:\s*css)?\b", "Tailwind CSS"),
    (r"\bpostgresql|postgres\b", "PostgreSQL"),
    (r"\bmysql\b", "MySQL"),
    (r"\bmongodb\b", "MongoDB"),
    (r"\bsqlite\b", "SQLite"),
    (r"\bfirebase\b", "Firebase"),
    (r"\bsupabase\b", "Supabase"),
    (r"\baws\b", "AWS"),
    (r"\bwordpress\b", "WordPress"),
    (r"\bshopify\b", "Shopify"),
    (r"\bstripe\b", "Stripe"),
    (r"\brazorpay\b", "Razorpay"),
    (r"\bpaypal\b", "PayPal"),
    (r"\bflutter\b", "Flutter"),
    (r"\breact\s+native\b", "React Native"),
]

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
    "intuitive",
    "attractive",
    "beautiful",
    "sleek",
    "professional",
    "nice",
    "good",
    "new",
    "custom",
    "basic",
    "full",
    "complete",
    "scalable",
    "fast",
    "responsive",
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


def _split_and_preserving_cohesive(text_chunk: str) -> List[str]:
    """Split on 'and' unless 'and' joins cohesive pairs or shared-object verb phrases."""
    tokens = re.split(r"\s+\band\b\s+", text_chunk.strip(), flags=re.IGNORECASE)
    if len(tokens) <= 1:
        return [text_chunk.strip()] if text_chunk.strip() else []

    merged: List[str] = [tokens[0].strip()]
    for nxt in tokens[1:]:
        nxt_clean = nxt.strip()
        if not nxt_clean:
            continue
        if _should_merge_and_pair(merged[-1], nxt_clean):
            merged[-1] = f"{merged[-1]} and {nxt_clean}"
        else:
            merged.append(nxt_clean)
    return merged


def _split_feature_clauses(clause_text: str) -> List[str]:
    """Split feature clauses cleanly while preserving cohesive 'and' & non-temporal 'by' phrases."""
    major_parts = re.split(
        r"\s*(?:,\s*(?:and\b)?|\bplus\b|\bas well as\b|&)\s*",
        clause_text,
        flags=re.IGNORECASE,
    )
    results = []
    for major in major_parts:
        for part in _split_and_preserving_cohesive(major):
            p = part.strip(" .,:;-")
            p = re.sub(r"^(?:and|plus)\s+", "", p, flags=re.IGNORECASE).strip()
            p = re.sub(r"^(?:an|a|the|some)\s+", "", p, flags=re.IGNORECASE).strip()
            p = _clean_temporal_tail(p)
            if len(p) >= 3:
                results.append(p)
    return results


def _split_product_clauses(product_text: str) -> List[str]:
    """Split multi-clause product requests (e.g. 'an iOS app, Android app, and admin portal')."""
    major_parts = re.split(
        r"\s*(?:,\s*(?:and\b)?|\bplus\b|\bas well as\b|&)\s*",
        product_text,
        flags=re.IGNORECASE,
    )
    results = []
    for major in major_parts:
        for part in _split_and_preserving_cohesive(major):
            p = part.strip(" .,:;-")
            p = re.sub(r"^(?:and|plus)\s+", "", p, flags=re.IGNORECASE).strip()
            p = re.sub(r"^(?:an|a|the)\s+", "", p, flags=re.IGNORECASE).strip()
            p = _clean_temporal_tail(p)
            if len(p) >= 3:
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
    lower = text.lower()

    confirmed: List[Dict[str, Any]] = []
    unclear: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    deliverables: List[Dict[str, Any]] = []
    questions: List[Dict[str, Any]] = []

    seen_confirmed_names = set()
    seen_evidence = set()

    def add_confirmed(name: str, evidence: str, explanation: str, category: str) -> None:
        norm = name.lower().strip()
        verified = _find_verbatim_evidence(text, evidence)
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

    # 1. Extract core product / deliverable from action verbs
    product_pattern = re.compile(
        r"\b(?:build|create|develop|design|make|implement|need|want|looking\s+for|deliver|launch)\s+"
        r"(?:us\s+|me\s+)?(?:(?:an|a|the)\s+)?"
        r"([^.!?\n;]+?)(?=\s+(?:with|featuring|having|including|that\s+(?:has|includes|supports)|using|by\s+\d|before\s+\w|within\s+\d)|,\s*(?:budget|launch\s+(?:by|within|on|in)|deadline)\b|\s*[.!?\n;]|$)",
        flags=re.IGNORECASE,
    )
    core_products: List[str] = []
    for match in product_pattern.finditer(text):
        raw_span = match.group(1).strip(" .,:;-")
        # Ignore generic sentence starters or pure timeline/budget clauses (e.g. "launch within 4 weeks")
        if raw_span.lower() in {"it", "this", "that", "it asap", "this asap"}:
            continue
        if re.match(
            r"^(?:within|by|before|on|in)\s+(?:\d+|next|this|tomorrow|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b",
            raw_span,
            flags=re.IGNORECASE,
        ):
            continue
        for clause in _split_product_clauses(raw_span):
            if re.search(
                r"^(?:within|by|before|budget\b|[$₹€£]\s*\d)",
                clause,
                flags=re.IGNORECASE,
            ):
                continue
            stripped = _strip_vague_modifiers(clause)
            stripped_lower = stripped.lower()
            if (
                len(stripped) < 3
                or stripped.isdigit()
                or stripped_lower in {"it", "this", "that", "something", "anything", "everything", "them"}
                or re.match(r"^(?:it|this|that)\s+", stripped_lower)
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
                explanation=f"The client explicitly requested '{evidence_span}' as a core deliverable to be built.",
                category="Deliverable",
            )
            deliverables.append(
                {
                    "id": f"del-{len(deliverables) + 1}",
                    "title": title,
                    "completed": False,
                    "evidence": _find_verbatim_evidence(text, evidence_span),
                }
            )
    if not core_products:
        # Handle noun-phrase-first requests without leading action verbs (e.g. "Search and filter functionality with category filtering.")
        noun_head = re.match(
            r"^\s*(?:a|an|the)?\s*([^.!?\n;]+?)(?=\s+(?:with|including|featuring|having|but)\b|\s*[.!?\n;]|$)",
            text,
            flags=re.IGNORECASE,
        )
        if noun_head:
            raw_head = noun_head.group(1).strip(" .,:;-")
            for clause in _split_product_clauses(raw_head):
                stripped = _strip_vague_modifiers(clause)
                if len(stripped) < 3 or stripped.lower() in {"it", "this", "that"}:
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
                        "evidence": _find_verbatim_evidence(text, evidence_span),
                    }
                )
    core_product_name = core_products[0] if core_products else None

    # 2. Extract explicit target audience ("for a photographer", "for students", "for our clinic")
    audience_pattern = re.compile(
        r"\bfor\s+(?:a|an|the|our|my)?\s*([a-zA-Z][a-zA-Z\s-]{2,35}?)(?=\s+(?:with|who|that|including|and|to|in|by|before|within)|[.,!?\n;]|$)",
        flags=re.IGNORECASE,
    )
    audience_phrase = None
    for audience_match in audience_pattern.finditer(text):
        prefix_words = text[: audience_match.start()].strip().split()
        prev_word = prefix_words[-1].lower().strip(".,:;-") if prefix_words else ""
        if prev_word in NON_AUDIENCE_PRECEDING_VERBS:
            continue

        aud = audience_match.group(1).strip()
        aud_words = [w.lower() for w in aud.split() if w]
        if not aud_words:
            continue
        first_word = aud_words[0]
        if first_word in NON_AUDIENCE_FIRST_WORDS:
            continue
        # Reject gerund/purpose clauses like "for tracking sales" or "for managing students"
        if first_word.endswith("ing") and first_word not in {"engineering", "accounting", "marketing", "consulting", "staffing"}:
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

    # 3. Extract explicit features after "with", "including", "featuring", "having", "supports", "needs"
    feature_clause_pattern = re.compile(
        r"\b(?:with|including|featuring|having|supports?|requires?|needs?|must\s+have|contains?)\s+([^.!?\n;]+)",
        flags=re.IGNORECASE,
    )
    extracted_features: List[str] = []
    for match in feature_clause_pattern.finditer(text):
        clause = match.group(1).strip()
        # Trim trailing budget/launch/tech clauses attached after comma or 'using'
        clause = re.split(
            r"\s*(?:,\s*(?:budget|launch\s+(?:by|within|on|in)|deadline)\b|\s+using\s+(?:react|next\.?js|vue|angular|python|fastapi|django|flask|node\.?js|flutter|wordpress|shopify)\b)",
            clause,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip()
        # Avoid re-capturing trailing "for a photographer" if it precedes "with ..."
        for feat in _split_feature_clauses(clause):
            clean_feat = _strip_vague_modifiers(feat) or feat
            if len(clean_feat) < 3:
                continue
            # Ensure we don't treat pure tech words twice, vague-only phrases, or budget/deadline/negations as features
            if clean_feat.lower() in {"etc", "more", "features"}:
                continue
            if re.search(r"[$₹€£]\s*\d|\bbudget\b|\bdeadline\b|\b(?:one|two|three|four|five|six|seven|\d+)[-\s]days?\b|\bwithin\s+\d+\s+(?:days?|weeks?|months?)\b", clean_feat, flags=re.IGNORECASE):
                continue
            if re.match(r"^(?:no|without)\s+", clean_feat, flags=re.IGNORECASE):
                continue
            evidence_span = feat if _find_verbatim_evidence(text, feat) else clean_feat
            title = _title_case_phrase(clean_feat)
            if title.lower() in seen_confirmed_names:
                continue
            add_confirmed(
                name=title,
                evidence=evidence_span,
                explanation=f"Explicitly listed by the client as a required feature ('{evidence_span}').",
                category="Feature",
            )
            extracted_features.append(title)
            deliverables.append(
                {
                    "id": f"del-{len(deliverables) + 1}",
                    "title": title,
                    "completed": False,
                    "evidence": _find_verbatim_evidence(text, evidence_span),
                }
            )

    # 3b. Extract explicit bulleted requirement lines inside multi-line specs / documents
    if "\n" in text:
        for bullet_match in re.finditer(
            r"^\s*(?:[-*•]|\d+[.)])\s+([^\n]{3,90})$",
            text,
            flags=re.MULTILINE,
        ):
            raw_bullet = bullet_match.group(1).strip(" .,:;-")
            if ":" in raw_bullet:
                prefix, remainder = raw_bullet.split(":", 1)
                if prefix.strip().lower() in {"budget", "timeline", "deadline", "cost", "note", "notes", "client"}:
                    continue
                raw_bullet = remainder.strip(" .,:;-") or raw_bullet
            clean_bullet = _strip_vague_modifiers(raw_bullet) or raw_bullet
            if len(clean_bullet) < 3 or clean_bullet.lower().startswith("to be confirmed"):
                continue
            if re.search(r"[$₹€£]\s*\d|\bwithin\s+\d+\s+(?:days?|weeks?|months?)\b", clean_bullet, flags=re.IGNORECASE):
                continue
            evidence_span = raw_bullet if _find_verbatim_evidence(text, raw_bullet) else clean_bullet
            title = _title_case_phrase(clean_bullet)
            if title.lower() in seen_confirmed_names:
                continue
            add_confirmed(
                name=title,
                evidence=evidence_span,
                explanation=f"Explicitly listed in requirement line items ('{evidence_span}').",
                category="Feature",
            )
            if title not in extracted_features:
                extracted_features.append(title)
            deliverables.append(
                {
                    "id": f"del-{len(deliverables) + 1}",
                    "title": title,
                    "completed": False,
                    "evidence": _find_verbatim_evidence(text, evidence_span),
                }
            )

    # 3c. Extract functional capability sentences ("Users can ...", "Admins should be able to ...")
    functional_cap_pattern = re.compile(
        r"\b(?:users?|customers?|clients?|students?|teachers?|admins?|administrators?|staff|members?|visitors?|patients?|vendors?)"
        r"\s+(?:can|could|should|must|will|need\s+to)\s+(?:be\s+able\s+to\s+)?"
        r"([^.!?\n;]{4,85})",
        flags=re.IGNORECASE,
    )
    for cap_match in functional_cap_pattern.finditer(text):
        cap_full = cap_match.group(0).strip(" .,:;-")
        cap_action = cap_match.group(1).strip(" .,:;-")
        cap_action = _clean_temporal_tail(cap_action)
        if not cap_action or len(cap_action) < 4:
            continue
        if re.search(r"^(?:be\s+confirmed|provide|supply)\b", cap_action, flags=re.IGNORECASE):
            continue
        title = _title_case_phrase(cap_full)
        if title.lower() in seen_confirmed_names:
            continue
        add_confirmed(
            name=title,
            evidence=cap_full,
            explanation=f"Explicit functional requirement stated by the client ('{cap_full}').",
            category="Feature",
        )
        if title not in extracted_features:
            extracted_features.append(title)

    # 3d. Extract explicit Deliverables clause ("Deliverables: ...")
    explicit_deliv_match = re.finditer(
        r"\bdeliverables?\s*[:\-]\s*([^\n.;]+)",
        text,
        flags=re.IGNORECASE,
    )
    for dm in explicit_deliv_match:
        for raw_d in _split_feature_clauses(dm.group(1)):
            clean_d = _strip_vague_modifiers(raw_d) or raw_d
            if len(clean_d) < 3:
                continue
            d_title = _title_case_phrase(clean_d)
            ev_d = raw_d if _find_verbatim_evidence(text, raw_d) else clean_d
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
                        "evidence": _find_verbatim_evidence(text, ev_d),
                    }
                )

    # 4. Extract explicit technical stack mentions
    confirmed_tech: List[str] = []
    for pattern, label in TECH_PATTERNS:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            confirmed_tech.append(label)
            add_confirmed(
                name=f"Technology: {label}",
                evidence=m.group(0),
                explanation=f"The client explicitly specified '{m.group(0)}' as part of the technical stack or integration.",
                category="Technical",
            )

    # 5. Extract explicit deadlines (concrete dates or numeric/word durations)
    timeline_str = "To be confirmed."
    deadline_match = re.search(
        r"\b(?:(?:by|before|within|deadline(?:\s+is)?|timeline(?:\s*[:is]+)?|target\s+(?:date|launch)(?:\s*[:is]+)?|launch\s+on)\s+"
        r"(\d+\s+(?:days?|weeks?|months?)|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:,?\s+\d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})"
        r"|((?:one|two|three|four|five|six|seven|\d+)[-\s]days?\s+deadline))",
        text,
        flags=re.IGNORECASE,
    )
    if deadline_match:
        timeline_str = deadline_match.group(0).strip()
        label_val = (deadline_match.group(1) or deadline_match.group(2) or timeline_str).strip()
        add_confirmed(
            name=f"Target Timeline ({label_val})",
            evidence=timeline_str,
            explanation="An explicit delivery timeframe or target date was provided in the request.",
            category="Timeline",
        )

    # 6. Extract explicit budget, compliance, and scope constraints
    constraints_list: List[str] = []
    budget_match = re.search(
        r"(?:budget\s*(?:is|of|:)?\s*)?(?:[$₹€£]\s*\d[\d,]*(?:\.\d+)?(?:\s*[kKmM])?|\b(?:USD|INR|EUR|GBP|Rs\.?)\s*\d[\d,]*(?:\s*[kKmM])?)",
        text,
        flags=re.IGNORECASE,
    )
    if budget_match:
        b_span = budget_match.group(0).strip()
        constraints_list.append(f"Stated budget: {b_span}")
        add_confirmed(
            name=f"Budget Constraint ({b_span})",
            evidence=b_span,
            explanation="The client explicitly stated a budget figure.",
            category="Constraint",
        )

    compliance_match = re.findall(
        r"\b(?:GDPR|HIPAA|PCI[- ]DSS|WCAG(?:\s+2\.[012])?|SOC\s*2|CCPA)\b",
        text,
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
        for cm in re.finditer(cp, text, flags=re.IGNORECASE):
            c_span = (cm.group(1) if cm.lastindex else cm.group(0)).strip(" .,:;-")
            if not c_span or len(c_span) < 4:
                continue
            formatted_c = f"Constraint: {_title_case_phrase(c_span)}"
            if formatted_c.lower() not in {x.lower() for x in constraints_list}:
                constraints_list.append(formatted_c)

    # 7. Extract explicit client/team responsibilities
    responsibilities_list: List[str] = []
    resp_match = re.search(
        r"\b(?:we|client|i)\s+will\s+(?:provide|supply|handle|send|manage)\s+([^.!?\n;]+)",
        text,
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

    # Fallback if request was unusually phrased and nothing matched yet
    if not confirmed:
        first_sentence = re.split(r"[.!?\n]", text)[0].strip()
        if first_sentence:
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

    # 8. Detect UNCLEAR requirements (vague adjectives, urgency words, open-ended terms)
    seen_unclear_evidence = set()
    for pattern, disp_name, category, explanation, q_text, sev, action_text in VAGUE_EXPRESSIONS:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            ev = m.group(0)
            if ev.lower() in seen_unclear_evidence:
                continue
            seen_unclear_evidence.add(ev.lower())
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

    # 9. Detect MISSING requirements dynamically based on domain & absent details
    def add_missing(
        name: str,
        category: str,
        explanation: str,
        question: str,
        priority: str = "High",
        reason: str = "",
        severity: Optional[str] = None,
        suggested_action: Optional[str] = None,
    ) -> None:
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

    # Always check core project pillars if absent
    if timeline_str == "To be confirmed.":
        has_urgency_q = any(q["related_to"].startswith("Ambiguous") for q in questions)
        add_missing(
            name="Exact Delivery Date & Milestones",
            category="Timeline",
            explanation="No concrete deadline, launch date, or phased milestone schedule was supplied in the request.",
            question="What is your exact target delivery date and are there interim milestones (e.g., design approval, beta, launch)?",
            priority="High",
            reason="Prevents unrealistic scheduling assumptions and establishes clear review checkpoints.",
            suggested_action="Confirm an exact target delivery date and review milestones before locking sprint capacity.",
        )
        if has_urgency_q:
            # Keep the specific date question concise without duplicating
            questions.pop()

    if not budget_match:
        add_missing(
            name="Budget Range & Engagement Model",
            category="Budget",
            explanation="No budget range, pricing cap, or payment milestone structure was supplied.",
            question="What is your target budget range for this project?",
            priority="High",
            reason="Aligns technical architecture and scope options with available resources.",
            suggested_action="Obtain a target budget range or preferred milestone billing model before detailed scoping.",
        )

    # Domain-specific missing checks
    if any(k in lower for k in ["payment", "checkout", "billing", "subscription", "pay"]):
        if not any(g in lower for g in ["stripe", "razorpay", "paypal", "upi", "square", "paytm"]):
            add_missing(
                name="Payment Gateway & Supported Methods",
                category="Integrations",
                explanation="Payment functionality was requested, but no payment provider (e.g., Stripe, Razorpay, PayPal), currency, or checkout flow was supplied.",
                question="Which payment gateway (e.g., Stripe, Razorpay, PayPal) and payment methods/currencies should be integrated?",
                priority="High",
                reason="Payment provider choice affects backend webhooks, compliance, fees, and supported regions.",
                suggested_action="Confirm preferred payment provider, supported currencies, and refund workflow.",
            )

    if any(k in lower for k in ["e-commerce", "ecommerce", "store", "shop", "cart", "product"]):
        add_missing(
            name="Product Catalog, Cart & Order Management Scope",
            category="Scope",
            explanation="Details on product count, variants, inventory tracking, tax/shipping rules, and admin order management were not supplied.",
            question="Roughly how many products/categories will you sell, and do you need inventory tracking, shipping rules, or an admin order dashboard?",
            priority="High",
            reason="Catalog complexity and admin tooling significantly change database and UI effort.",
            suggested_action="Confirm product volume, SKU variants, shipping/tax rules, and admin order workflows.",
        )

    if any(k in lower for k in ["website", "portal", "landing", "portfolio", "site"]):
        if not re.search(r"\b\d+\s+pages?\b", lower):
            add_missing(
                name="Page Count & Sitemap Structure",
                category="Scope",
                explanation="The exact number of pages or navigation structure (e.g., Home, About, Services, Pricing, Contact) was not supplied.",
                question="How many pages are required and what sections should appear on each page?",
                priority="High",
                reason="Page count directly determines design, content, and frontend development scope.",
                suggested_action="Agree on an explicit page count and sitemap outline before UI design.",
            )

    if any(k in lower for k in ["login", "auth", "sign in", "signup", "account", "user"]):
        if not any(k in lower for k in ["oauth", "google", "sso", "otp", "role", "admin", "rbac"]):
            add_missing(
                name="Authentication Rules & User Roles",
                category="Security",
                explanation="Login was requested, but user roles, permissions, signup approval flow, and auth methods (email/password, OAuth, OTP) were not supplied.",
                question="Which user roles need login access (e.g., Admin, Staff, Customer/Student), and what login method do you prefer (email/password, Google OAuth, OTP)?",
                priority="High",
                reason="Role-based permissions affect every protected screen and API endpoint.",
                suggested_action="Document user roles, permission boundaries, and login method before backend API design.",
            )

    if any(k in lower for k in ["attendance", "management system", "crm", "erp", "tracking"]):
        add_missing(
            name="Workflow Rules, Reporting & Data Exports",
            category="Scope",
            explanation="Operational rules (e.g., permissions, audit history, CSV/PDF exports, notifications) were not supplied.",
            question="What specific reports, notifications, or export formats (CSV/PDF) do users need from the system?",
            priority="Medium",
            reason="Clarifies daily operational workflows before database schema design.",
            suggested_action="Confirm core operational rules, reporting needs, and export formats (CSV/PDF).",
        )

    if any(k in lower for k in ["dashboard", "analytics", "charts", "metrics", "reports"]):
        add_missing(
            name="Dashboard Metrics & Data Visualizations",
            category="Scope",
            explanation="A dashboard was requested without specifying which KPIs, filters, charts, or user views it must display.",
            question="Which key metrics, charts, and date/status filters should be visible on the dashboard?",
            priority="Medium",
            reason="Avoids building generic charts that miss real decision-making needs.",
            suggested_action="List exact dashboard KPIs, filter controls, and chart views with the client.",
        )

    if any(k in lower for k in ["gallery", "portfolio", "photo", "photographer", "video", "media"]):
        add_missing(
            name="Media Volume, Categories & Content Ownership",
            category="Content",
            explanation="Details on image/album count, whether the client supplies final edited photos, and whether a CMS is needed to upload new media were not supplied.",
            question="How many images or albums will the gallery showcase initially, and do you need an admin interface to upload new photos yourself?",
            priority="High",
            reason="Determines whether a static gallery suffices or a CMS/storage pipeline is needed.",
            suggested_action="Confirm initial media count and whether self-serve CMS uploads are required.",
        )

    if any(k in lower for k in ["contact form", "form", "inquiry", "booking"]):
        add_missing(
            name="Form Fields & Submission Routing",
            category="Integrations",
            explanation="The required form fields, destination email/CRM, auto-replies, and spam protection were not supplied.",
            question="Which fields should the contact form collect, and where should submissions be sent (email address, CRM, or database)?",
            priority="Medium",
            reason="Ensures form submissions reach the client reliably without spam.",
            suggested_action="Collect required form fields, destination email/CRM, and anti-spam preferences.",
        )

    if re.search(r"\b(?:third[- ]party|webhook|external\s+api|api\s+integration|sync)\b", lower) and not any(
        k in lower for k in ["stripe", "razorpay", "paypal", "twilio", "sendgrid", "shopify", "oauth", "rest api docs", "swagger"]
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

    if re.search(r"\b(?:patient|medical|clinic|health|healthcare|finance|banking|legal|personal\s+data|kyc)\b", lower) and not re.search(
        r"\b(?:gdpr|hipaa|pci[- ]dss|soc\s*2|ccpa|encryption|privacy\s+policy|compliance)\b", lower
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

    if re.search(r"\b(?:notifications?|alerts?|reminders?|messaging)\b", lower) and not re.search(
        r"\b(?:email|sms|push|in[- ]app|whatsapp|slack)\b", lower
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

    if not audience_phrase and not re.search(
        r"\b(?:customer|user|student|teacher|patient|doctor|photographer|admin|staff|client|member|buyer|seller|employee|vendor|merchant|guest|visitor)\b",
        lower,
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

    if not any(k in lower for k in ["brand", "logo", "color", "colour", "figma", "design system", "theme"]):
        add_missing(
            name="Brand Assets & Design References",
            category="Design",
            explanation="No brand colours, logos, typography, wireframes, or reference links were supplied.",
            question="Do you have an existing logo, brand colours, or reference websites you'd like the design to align with?",
            priority="Medium",
            reason="Reduces visual revision cycles during UI design.",
            suggested_action="Request logo files, brand colours/fonts, or reference links prior to UI mockups.",
        )

    if not responsibilities_list:
        add_missing(
            name="Content & Asset Responsibilities",
            category="Responsibility",
            explanation="It was not specified who will provide copywriting, images, legal pages, and third-party API accounts.",
            question="Will you supply the written copy, images, and third-party accounts (hosting, payment gateway), or should we handle those?",
            priority="Low",
            reason="Prevents launch delays caused by waiting on client-provided assets.",
            suggested_action="Assign clear ownership for copywriting, imagery, legal pages, and third-party accounts.",
        )

    # 10. Assemble Project Brief strictly from Confirmed items ONLY
    overview_parts = []
    if core_products:
        formatted_prods = []
        for idx, prod in enumerate(core_products):
            prod_lower = prod.lower() if not prod.isupper() else prod
            if idx == 0:
                article = "an" if prod_lower[0].lower() in "aeiou" else "a"
                formatted_prods.append(f"{article} {prod_lower}")
            else:
                formatted_prods.append(prod_lower)
        if len(formatted_prods) == 1:
            overview_parts.append(f"Build {formatted_prods[0]}")
        elif len(formatted_prods) == 2:
            overview_parts.append(f"Build {formatted_prods[0]} and {formatted_prods[1]}")
        else:
            overview_parts.append(
                f"Build {', '.join(formatted_prods[:-1])}, and {formatted_prods[-1]}"
            )
    if audience_phrase:
        overview_parts.append(f"for {audience_phrase}")
    if extracted_features:
        overview_parts.append(f"including {', '.join(f.lower() for f in extracted_features)}")

    project_overview = (
        " ".join(overview_parts).strip() + "."
        if overview_parts
        else "To be confirmed."
    )
    if project_overview != "To be confirmed.":
        project_overview = project_overview[0].upper() + project_overview[1:]
        project_overview += " All unspecified scope, design, and timeline details remain to be confirmed."

    objectives = []
    # Extract explicit client goals/objectives stated directly in the request
    goal_patterns = [
        r"\b(?:objective|goal|aim|purpose)\s*(?:is|are|:)\s*([^\n.!?]+)",
        r"\b(?:in\s+order\s+to|so\s+that|designed\s+to|aimed\s+at)\s+([^\n.!?,;]{6,95})",
    ]
    seen_obj_lower = set()
    for gp in goal_patterns:
        for gm in re.finditer(gp, text, flags=re.IGNORECASE):
            raw_obj = gm.group(1).strip(" .,:;-")
            if len(raw_obj) >= 6:
                formatted_obj = _title_case_phrase(raw_obj) + "."
                if formatted_obj.lower() not in seen_obj_lower:
                    seen_obj_lower.add(formatted_obj.lower())
                    objectives.append(formatted_obj)

    if core_product_name:
        core_obj = f"Deliver the requested {core_product_name.lower()} based on confirmed scope."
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
        [core_product_name] if core_product_name else ["To be confirmed."]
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
        for hm in re.finditer(hp, text, flags=re.IGNORECASE):
            val = hm.group(1).strip(" .,:;-")
            if val and not re.match(r"^(?:is|are|to|be)$", val, flags=re.IGNORECASE):
                _add_priority(f"High Priority / Phase 1 (stated): {_title_case_phrase(val)}")

    low_prio_patterns = [
        r"\b(?:nice[- ]to[- ]have|optional|secondary|phase\s*2|v2|later\s+phase)\s*[:\-]?\s*([^\n.!?;]{4,90})",
    ]
    for lp in low_prio_patterns:
        for lm in re.finditer(lp, text, flags=re.IGNORECASE):
            val = lm.group(1).strip(" .,:;-")
            if val:
                _add_priority(f"Secondary / Phase 2 (stated): {_title_case_phrase(val)}")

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
