import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .intelligence import (
    _extract_budget_usd_approx,
    _extract_duration_days_approx,
    compute_acceptance_recommendation,
    compute_clarity_score,
    compute_feasibility_analysis,
    detect_conflicts,
    detect_missing_dependencies,
)
from .schemas import (
    AnalyzeResponse,
    ClarificationQuestion,
    ConflictItem,
    DeliverableItem,
    MissingDependencyItem,
    ProjectBrief,
    RequirementItem,
)

NON_COMMITTAL_PATTERN = re.compile(
    r"^(?:"
    r"tbd|tbc|to\s+be\s+(?:confirmed|decided|determined)|"
    r"not\s+sure|unsure|uncertain|no\s+idea|idk|i\s+don'?t\s+know|don'?t\s+know|"
    r"n/?a|none\s+yet|nothing\s+yet|later|will\s+(?:confirm|decide|share)\s+later|"
    r"pending|unknown|maybe|anything\s+is\s+fine|up\s+to\s+you"
    r")[\s.!?,]*$",
    flags=re.IGNORECASE,
)

VAGUE_TIMELINE_ONLY_PATTERN = re.compile(
    r"^(?:asap|a\.s\.a\.p\.|as\s+soon\s+as\s+possible|quickly|urgently|urgent|soon|immediately|right\s+away|fast)[\s.!?,]*$",
    flags=re.IGNORECASE,
)

CONCRETE_TIMELINE_PATTERN = re.compile(
    r"(?:"
    r"\b\d+\s*[-\s]?\s*(?:days?|weeks?|months?|hours?|years?)\b|"
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:days?|weeks?|months?)\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|"
    r"\b(?:next|this)\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
    r"\b(?:tomorrow|end\s+of\s+(?:the\s+)?(?:week|month|quarter|year)|q[1-4](?:\s+\d{4})?)\b"
    r")",
    flags=re.IGNORECASE,
)

CONCRETE_BUDGET_PATTERN = re.compile(
    r"(?:[$₹€£]\s*\d|\b(?:USD|INR|EUR|GBP|Rs\.?)\s*\d|\b\d[\d,]*(?:\.\d+)?\s*(?:k|usd|inr|eur|gbp|dollars?|rupees?)\b|"
    r"\bfixed[- ](?:price|fee)\b|\bmilestone[- ]based\b|\bhourly\b|\bretainer\b)",
    flags=re.IGNORECASE,
)


def _find_verbatim_in_corpus(corpus: str, candidate: Optional[str]) -> Optional[str]:
    if not candidate or not candidate.strip():
        return None
    cleaned = candidate.strip().strip('"\'“”‘’')
    if not cleaned:
        return None
    if cleaned in corpus:
        return cleaned
    idx = corpus.lower().find(cleaned.lower())
    if idx != -1:
        return corpus[idx : idx + len(cleaned)]
    words = [re.escape(w) for w in cleaned.split() if w]
    if len(words) >= 2:
        match = re.search(r"\s+".join(words), corpus, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def is_substantive_answer(answer_text: Optional[str]) -> bool:
    if not answer_text or not isinstance(answer_text, str):
        return False
    cleaned = answer_text.strip()
    if len(cleaned) < 2:
        return False
    if NON_COMMITTAL_PATTERN.match(cleaned):
        return False
    return True


def _is_valid_answer_for_topic(topic: str, category: str, answer: str) -> bool:
    if not is_substantive_answer(answer):
        return False
    t_lower = topic.lower()
    c_lower = category.lower()

    if c_lower == "timeline" or any(
        k in t_lower for k in ("timeline", "delivery date", "urgency", "deadline", "timeframe")
    ):
        if VAGUE_TIMELINE_ONLY_PATTERN.match(answer.strip()):
            return False
        # Require either concrete date/duration or a clear schedule milestone explanation (>= 4 chars)
        return bool(CONCRETE_TIMELINE_PATTERN.search(answer)) or len(answer.strip()) >= 8

    if c_lower == "budget" or any(
        k in t_lower for k in ("budget", "pricing", "engagement model")
    ):
        # Reject flexible/qualitative budget wording unless accompanied by an actual concrete figure/billing model
        if re.match(r"^(?:cheap|affordable|low|minimal|flexible|tight|open|negotiable|budget\s+is\s+flexible)[\s.!?,]*$", answer.strip(), re.I):
            return False
        if re.search(r"\bflexible\b|\btbd\b|\bnegotiable\b", answer, re.I) and not CONCRETE_BUDGET_PATTERN.search(answer):
            return False
        return bool(CONCRETE_BUDGET_PATTERN.search(answer))

    return True


def _classify_topic(related_to: str, question: str) -> str:
    # Check related_to topic first so parenthetical examples in question don't shadow category
    for text in (related_to.lower(), f"{related_to} {question}".lower()):
        if any(k in text for k in ("responsibilit", "content & asset", "supply the written copy")):
            return "Responsibility"
        if any(k in text for k in ("timeline", "delivery date", "launch date", "urgency", "deadline", "timeframe", "milestone")):
            return "Timeline"
        if any(k in text for k in ("budget", "pricing", "engagement model", "cost")):
            return "Budget"
        if any(k in text for k in ("payment gateway", "stripe", "razorpay", "paypal", "payment method")):
            return "Integrations"
        if any(k in text for k in ("technical stack", "technology", "hosting", "domain", "architecture", "performance", "responsive", "device support")):
            return "Technical"
        if any(k in text for k in ("authentication", "login", "user role", "rbac", "security", "permission")):
            return "Security"
        if any(k in text for k in ("brand", "design", "visual style", "modern", "aesthetic", "simplicity", "usability", "figma")):
            return "Design"
        if any(k in text for k in ("gallery", "image", "photo", "media")):
            return "Content"
        if any(k in text for k in ("form", "submission routing", "inquiry")):
            return "Integrations"
    return "Scope"


def _append_unique(target: List[str], new_item: str) -> None:
    cleaned = new_item.strip()
    if not cleaned:
        return
    if len(target) == 1 and target[0].strip().lower().startswith("to be confirmed"):
        target.clear()
    norm = cleaned.lower()
    if not any(norm == existing.strip().lower() for existing in target):
        target.append(cleaned)


def _normalize_answer_records(
    raw_answers: Any,
    questions: List[ClarificationQuestion],
) -> Dict[str, Dict[str, str]]:
    """Accept dict or list of answer objects and return normalized {question_id: record}."""
    records: Dict[str, Dict[str, str]] = {}
    q_lookup = {q.id: q for q in questions}

    def ingest(item: Dict[str, Any], key_hint: str = "") -> None:
        qid = str(item.get("question_id") or item.get("questionId") or item.get("id") or key_hint).strip()
        if not qid:
            return
        ans = str(item.get("answer") or "").strip()
        if not ans:
            return
        q_obj = q_lookup.get(qid)
        records[qid] = {
            "question_id": qid,
            "question": str(item.get("question") or (q_obj.question if q_obj else "")).strip(),
            "related_to": str(item.get("related_to") or item.get("relatedTo") or (q_obj.related_to if q_obj else "Project Scope")).strip(),
            "answer": ans,
            "answered_by": "Creator" if str(item.get("answered_by") or item.get("answeredBy") or "Client") == "Creator" else "Client",
            "answered_at": str(item.get("answered_at") or item.get("answeredAt") or item.get("updatedAt") or item.get("recordedAt") or ""),
        }

    if isinstance(raw_answers, dict):
        for k, v in raw_answers.items():
            if hasattr(v, "model_dump"):
                ingest(v.model_dump(), key_hint=str(k))
            elif isinstance(v, dict):
                ingest(v, key_hint=str(k))
    elif isinstance(raw_answers, list):
        for v in raw_answers:
            if hasattr(v, "model_dump"):
                ingest(v.model_dump())
            elif isinstance(v, dict):
                ingest(v)

    return records


def reconcile_analysis_with_answers(
    baseline: AnalyzeResponse,
    raw_answers: Any,
) -> AnalyzeResponse:
    """
    Re-synthesize an existing BriefReady analysis using the original baseline request/documents
    PLUS verified client/creator clarification answers.

    Guarantees:
    - Original request, manual text, and uploaded documents remain strictly untouched.
    - Non-committal or empty answers are never converted into confirmed facts.
    - Resolved missing/unclear items move to Confirmed with 'clarification' provenance.
    - Project brief sections, deliverables checklist, counts, clarity score, conflicts,
      feasibility, and acceptance recommendation stay completely synchronized.
    """
    base_questions = [q.model_copy(deep=True) for q in (baseline.clarification_questions or [])]
    answer_map = _normalize_answer_records(raw_answers, base_questions)

    def _norm_q(val: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (val or "").lower()).strip()

    # Keep answered questions first, then deduplicate pending questions by wording & topic
    updated_questions: List[ClarificationQuestion] = []
    seen_q_texts: set[str] = set()
    seen_q_topics: set[str] = set()
    for q in sorted(base_questions, key=lambda item: 0 if item.id in answer_map else 1):
        q_key = _norm_q(q.question)
        t_key = _norm_q(q.related_to)
        is_ans = q.id in answer_map
        if q_key in seen_q_texts and not is_ans:
            continue
        if t_key and t_key in seen_q_topics and not is_ans:
            continue
        seen_q_texts.add(q_key)
        if t_key:
            seen_q_topics.add(t_key)
        updated_questions.append(q.model_copy(deep=True))

    # Preserve original ordering rank where answered items keep original question order
    order_idx = {q.id: idx for idx, q in enumerate(base_questions)}
    updated_questions.sort(key=lambda q: order_idx.get(q.id, 999))

    # Start from non-clarification baseline confirmed items (preserving exact original evidence)
    confirmed_items: List[RequirementItem] = [
        item.model_copy(deep=True)
        for item in (baseline.confirmed or [])
        if item.source_type != "clarification" and not item.id.startswith("conf-clar-")
    ]
    seen_confirmed_ids = {c.id for c in confirmed_items}

    remaining_unclear: List[RequirementItem] = [
        item.model_copy(deep=True) for item in (baseline.unclear or [])
    ]
    remaining_missing: List[RequirementItem] = [
        item.model_copy(deep=True) for item in (baseline.missing or [])
    ]

    brief = baseline.project_brief.model_copy(deep=True)
    brief.project_objectives = list(brief.project_objectives)
    brief.functional_requirements = list(
        getattr(brief, "functional_requirements", None) or brief.confirmed_features
    )
    brief.confirmed_features = list(brief.confirmed_features)
    brief.deliverables = list(brief.deliverables)
    brief.technical_requirements = list(brief.technical_requirements)
    brief.constraints = list(brief.constraints)
    brief.priorities = list(getattr(brief, "priorities", None) or ["To be confirmed."])
    brief.responsibilities = list(brief.responsibilities)

    deliverables_list: List[DeliverableItem] = [
        d.model_copy(deep=True)
        for d in (baseline.deliverables or [])
        if d.source_type != "clarification" and not d.id.startswith("del-clar-")
    ]

    clarified_text_chunks: List[str] = []
    resolved_topics_count = 0

    for q in updated_questions:
        rec = answer_map.get(q.id)
        if not rec:
            continue
        ans_text = rec["answer"]
        answered_by = rec["answered_by"]
        topic = rec["related_to"] or q.related_to
        category = _classify_topic(topic, q.question)

        if not _is_valid_answer_for_topic(topic, category, ans_text):
            continue

        clarified_text_chunks.append(ans_text)
        resolved_topics_count += 1

        # Match & resolve Baseline Unclear / Missing items
        topic_lower = topic.strip().lower()
        next_unclear: List[RequirementItem] = []
        matched_any = False
        for u in remaining_unclear:
            u_name_lower = u.name.strip().lower()
            u_cat = (u.category or "").strip().lower()
            is_match = (
                u_name_lower == topic_lower
                or (category == "Timeline" and u_cat == "timeline")
                or (category == "Design" and u_cat == "design" and any(k in topic_lower for k in ("modern", "aesthetic", "visual", "simplicity", "design")))
            )
            if is_match:
                matched_any = True
            else:
                next_unclear.append(u)
        remaining_unclear = next_unclear

        next_missing: List[RequirementItem] = []
        for m in remaining_missing:
            m_name_lower = m.name.strip().lower()
            m_cat = (m.category or "").strip().lower()
            is_match = (
                m_name_lower == topic_lower
                or topic_lower in m_name_lower
                or m_name_lower in topic_lower
                or (category == "Timeline" and m_cat == "timeline")
                or (category == "Budget" and m_cat == "budget")
                or (category == "Responsibility" and m_cat == "responsibility")
            )
            if is_match:
                matched_any = True
            else:
                next_missing.append(m)
        remaining_missing = next_missing

        # Add Confirmed Requirement Card from verified client answer
        conf_id = f"conf-clar-{q.id}"
        if conf_id not in seen_confirmed_ids:
            seen_confirmed_ids.add(conf_id)
            clean_label = f"{topic}: {ans_text}" if len(ans_text) <= 70 else f"{topic} (Clarified)"
            confirmed_items.append(
                RequirementItem(
                    id=conf_id,
                    name=clean_label,
                    status="Confirmed",
                    explanation=(
                        f"Confirmed via {answered_by} answer to clarification question "
                        f"on '{topic}'."
                    ),
                    evidence=ans_text,
                    category=category,
                    source_type="clarification",
                    source_document=f"Client Q&A ({answered_by})",
                )
            )

        # Update Project Brief & Deliverables strictly from the verified answer
        if category == "Timeline":
            brief.timeline = f"{ans_text} (Confirmed via {answered_by} Q&A)"
            _append_unique(brief.constraints, f"Timeline target ({answered_by} Q&A): {ans_text}")
            _append_unique(brief.project_objectives, f"Deliver agreed scope on confirmed schedule ({ans_text}).")
        elif category == "Budget":
            _append_unique(brief.constraints, f"Confirmed budget ({answered_by} Q&A): {ans_text}")
        elif category == "Responsibility":
            _append_unique(brief.responsibilities, f"{answered_by} Q&A: {ans_text}")
        elif category == "Design":
            design_entry = f"Design & UI preferences ({answered_by} Q&A): {ans_text}"
            _append_unique(brief.confirmed_features, design_entry)
            _append_unique(brief.functional_requirements, design_entry)
            _append_unique(brief.project_objectives, f"Align UI/UX design with client reference ({ans_text}).")
            if any(k in ans_text.lower() for k in ("client will", "we will provide", "we have logo", "existing logo", "brand kit")):
                _append_unique(brief.responsibilities, f"Brand/design assets ({answered_by} Q&A): {ans_text}")
        elif category == "Technical":
            _append_unique(brief.technical_requirements, f"{topic} ({answered_by} Q&A): {ans_text}")
        elif topic.lower().startswith("payment") or "payment gateway" in topic.lower():
            _append_unique(brief.technical_requirements, f"Payment integration ({answered_by} Q&A): {ans_text}")
            pay_feat = f"Supported payment gateway & methods: {ans_text}"
            _append_unique(brief.confirmed_features, pay_feat)
            _append_unique(brief.functional_requirements, pay_feat)
            if not any(d.title.lower().startswith("payment gateway") for d in deliverables_list):
                deliverables_list.append(
                    DeliverableItem(
                        id=f"del-clar-{q.id}",
                        title=f"Payment integration ({ans_text})",
                        completed=False,
                        evidence=ans_text,
                        source_type="clarification",
                        source_document=f"Client Q&A ({answered_by})",
                    )
                )
        elif category == "Security":
            sec_feat = f"Access control & roles ({answered_by} Q&A): {ans_text}"
            _append_unique(brief.confirmed_features, sec_feat)
            _append_unique(brief.functional_requirements, sec_feat)
            _append_unique(brief.technical_requirements, f"Authentication setup ({answered_by} Q&A): {ans_text}")
        elif "form" in topic.lower():
            form_feat = f"Form requirements ({answered_by} Q&A): {ans_text}"
            _append_unique(brief.confirmed_features, form_feat)
            _append_unique(brief.functional_requirements, form_feat)
            _append_unique(brief.technical_requirements, f"Submission routing ({answered_by} Q&A): {ans_text}")
        else:
            misc_feat = f"{topic} ({answered_by} Q&A): {ans_text}"
            _append_unique(brief.confirmed_features, misc_feat)
            _append_unique(brief.functional_requirements, misc_feat)
            if any(k in topic.lower() for k in ("page", "sitemap", "catalog", "dashboard", "report", "gallery", "media")):
                _append_unique(brief.deliverables, f"{topic}: {ans_text}")
                deliverables_list.append(
                    DeliverableItem(
                        id=f"del-clar-{q.id}",
                        title=f"{topic}: {ans_text}" if len(ans_text) <= 65 else f"{topic} ({ans_text[:62].rstrip()}...)",
                        completed=False,
                        evidence=ans_text,
                        source_type="clarification",
                        source_document=f"Client Q&A ({answered_by})",
                    )
                )

        if re.search(r"\b(?:phase\s*[12]|mvp|must[- ]have|priority|nice[- ]to[- ]have)\b", ans_text, re.I):
            _append_unique(brief.priorities, f"{topic} ({answered_by} Q&A): {ans_text}")

        # Also check if an answer explicitly specifies user personas/roles to ensure Target Audience updates cleanly
        if re.search(r"\b(?:admin|staff|student|teacher|customer|buyer|seller|photographer|patient|doctor|vendor|merchant|user\s+roles?)\b", ans_text, re.I):
            if not any(c.name.lower().startswith("target audience") for c in confirmed_items):
                aud_id = "conf-clar-audience"
                if aud_id not in seen_confirmed_ids:
                    seen_confirmed_ids.add(aud_id)
                    confirmed_items.append(
                        RequirementItem(
                            id=aud_id,
                            name=f"Target Audience: {ans_text[:60]}",
                            status="Confirmed",
                            explanation=f"User roles/audience clarified via {answered_by} Q&A.",
                            evidence=ans_text,
                            category="Scope",
                            source_type="clarification",
                            source_document=f"Client Q&A ({answered_by})",
                        )
                    )

    # Refresh Project Overview truthfully without overwriting original core product sentence
    if resolved_topics_count > 0:
        unresolved_count = len(remaining_missing) + len(remaining_unclear)
        base_overview = brief.project_overview.strip()
        suffix_old = " All unspecified scope, design, and timeline details remain to be confirmed."
        if base_overview.endswith(suffix_old):
            base_overview = base_overview[: -len(suffix_old)].strip()
        if base_overview.lower().startswith("to be confirmed") and confirmed_items:
            base_overview = f"Project requirements clarified with {len(confirmed_items)} confirmed item(s)."
        if unresolved_count == 0:
            brief.project_overview = (
                f"{base_overview} All {resolved_topics_count} clarification item(s) have been confirmed via client Q&A."
            ).strip()
        else:
            brief.project_overview = (
                f"{base_overview} Updated with {resolved_topics_count} client clarification(s); {unresolved_count} item(s) remain to be confirmed."
            ).strip()

    # Build combined corpus strictly in-memory for intelligence/clarity recalculation ONLY
    # (original_request on AnalyzeResponse remains untouched!)
    signal_corpus = (
        baseline.original_request
        + ("\n\n" + "\n".join(clarified_text_chunks) if clarified_text_chunks else "")
    )

    conflicts = detect_conflicts(
        original_request=signal_corpus,
        confirmed=confirmed_items,
        deliverables=deliverables_list,
        evidence_finder=_find_verbatim_in_corpus,
    )
    missing_deps = detect_missing_dependencies(
        original_request=signal_corpus,
        evidence_finder=_find_verbatim_in_corpus,
    )
    clarity = compute_clarity_score(
        original_request=baseline.original_request,
        confirmed=confirmed_items,
        unclear=remaining_unclear,
        missing=remaining_missing,
        project_brief=brief,
        deliverables=deliverables_list,
        signal_corpus=signal_corpus,
    )
    feasibility = compute_feasibility_analysis(
        original_request=baseline.original_request,
        confirmed=confirmed_items,
        unclear=remaining_unclear,
        missing=remaining_missing,
        project_brief=brief,
        deliverables=deliverables_list,
        conflicts=conflicts,
        missing_dependencies=missing_deps,
        evidence_finder=_find_verbatim_in_corpus,
        signal_corpus=signal_corpus,
    )
    acceptance = compute_acceptance_recommendation(
        clarity_score=clarity,
        feasibility_analysis=feasibility,
        conflicts=conflicts,
        missing=remaining_missing,
        unclear=remaining_unclear,
        missing_dependencies=missing_deps,
        clarification_questions=updated_questions,
        project_brief=brief,
    )

    return AnalyzeResponse(
        original_request=baseline.original_request,
        manual_request=baseline.manual_request,
        uploaded_documents=list(baseline.uploaded_documents or []),
        analysis_mode=baseline.analysis_mode,
        provider_info=baseline.provider_info,
        notice=baseline.notice,
        confirmed=confirmed_items,
        unclear=remaining_unclear,
        missing=remaining_missing,
        project_brief=brief,
        deliverables=deliverables_list,
        clarification_questions=updated_questions,
        clarity_score=clarity,
        conflicts=conflicts,
        missing_dependencies=missing_deps,
        feasibility_analysis=feasibility,
        acceptance_recommendation=acceptance,
    )
