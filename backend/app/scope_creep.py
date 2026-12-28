import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .intelligence import (
    _extract_budget_usd_approx,
    _extract_duration_days_approx,
)
from .schemas import ScopeChangeItem, ScopeCheckRequest, ScopeCheckResponse

VALID_CHANGE_CATEGORIES = {
    "New Feature",
    "Expanded Scope",
    "New Platform",
    "New Integration",
    "Additional Deliverable",
    "Timeline Change",
    "Budget Change",
    "Contradiction",
}

NO_CHANGE_PATTERNS = re.compile(
    r"^\s*(?:thanks|thank you|sounds good|looks good|great|ok|okay|noted|confirmed|approved|"
    r"please proceed|go ahead|let me know|keep me posted|all good)\b",
    flags=re.IGNORECASE,
)

# (regex, label, category, severity)
PLATFORM_CATALOG: List[Tuple[str, str, str, str]] = [
    (r"\bandroid\s+app(?:lication)?\b|\bandroid\b", "Android mobile app", "New Platform", "High"),
    (r"\bios\s+app(?:lication)?\b|\biphone\s+app\b|\bios\b", "iOS mobile app", "New Platform", "High"),
    (r"\bmobile\s+app(?:lication)?\b", "Mobile application", "New Platform", "High"),
    (r"\bdesktop\s+app(?:lication)?\b", "Desktop application", "New Platform", "High"),
    (r"\badmin\s+(?:panel|portal|dashboard)\b", "Admin dashboard / panel", "Additional Deliverable", "Medium"),
    (r"\bvendor\s+(?:portal|dashboard)\b", "Vendor portal / dashboard", "Additional Deliverable", "High"),
    (r"\bcustomer\s+portal\b", "Customer portal", "Additional Deliverable", "Medium"),
]

# (regex, label, category, severity)
INTEGRATION_CATALOG: List[Tuple[str, str, str, str]] = [
    (r"\bai\s+chat\s*bot\b|\bchat\s*bot\b|\bvirtual\s+assistant\b", "AI chatbot integration", "New Integration", "High"),
    (r"\bpayment\s+(?:gateway|integration|processing|functionality)\b|\bpayments?\b", "Payment gateway integration", "New Integration", "High"),
    (r"\bstripe\b", "Stripe payment integration", "New Integration", "High"),
    (r"\brazorpay\b", "Razorpay payment integration", "New Integration", "High"),
    (r"\bpaypal\b", "PayPal payment integration", "New Integration", "High"),
    (r"\bcrm\b", "CRM integration", "New Integration", "Medium"),
    (r"\bsms\s+(?:alerts?|notifications?|integration)\b|\btwilio\b", "SMS notification integration", "New Integration", "Medium"),
    (r"\bwhatsapp\s+(?:integration|bot|notifications?|alerts?)\b", "WhatsApp integration", "New Integration", "Medium"),
    (r"\boauth\b|\bsso\b|\bgoogle\s+login\b|\bsocial\s+login\b", "OAuth / SSO authentication", "New Integration", "Medium"),
    (r"\bemail\s+(?:marketing|automation|notifications?)\b|\bmailchimp\b|\bsendgrid\b", "Email automation integration", "New Integration", "Low"),
    (r"\bgoogle\s+analytics\b|\banalytics\s+integration\b", "Analytics integration", "New Integration", "Low"),
    (r"\bmulti[- ]language\b|\bi18n\b|\blocalization\b|\btranslation\b", "Multi-language localization", "Expanded Scope", "Medium"),
    (r"\bmulti[- ]currency\b", "Multi-currency support", "Expanded Scope", "Medium"),
    (r"\bdark\s+mode\b", "Dark mode theme support", "New Feature", "Low"),
    (r"\bpush\s+notifications?\b", "Push notifications", "New Feature", "Medium"),
    (r"\breal[- ]time\s+chat\b|\blive\s+chat\b", "Real-time live chat", "New Feature", "High"),
    (r"\bpdf\s+export\b|\bcsv\s+export\b|\bexport\s+reports?\b", "Report / data export functionality", "New Feature", "Medium"),
    (r"\bsubscriptions?\b|\brecurring\s+billing\b", "Recurring subscription billing", "Expanded Scope", "High"),
    (r"\bseo\b|\bsearch\s+engine\s+optimization\b", "SEO optimization deliverables", "Additional Deliverable", "Low"),
    (r"\binventory\s+management\b|\bstock\s+tracking\b", "Inventory management module", "New Feature", "High"),
    (r"\bmulti[- ]vendor\b|\bvendor\s+marketplace\b", "Multi-vendor marketplace expansion", "Expanded Scope", "High"),
    (r"\b(?:booking\s+calendar|appointment\s+scheduling)\b", "Appointment booking / calendar", "New Feature", "Medium"),
    (r"\b(?:blog\s+(?:section|module)|cms\b)\b", "Blog / CMS management module", "Additional Deliverable", "Medium"),
    (r"\b(?:reviews?\s+and\s+ratings?|customer\s+reviews?|star\s+ratings?)\b", "Reviews & ratings system", "New Feature", "Low"),
    (r"\baudit\s+logs?\b|\bactivity\s+logs?\b", "Audit & activity logging", "New Feature", "Medium"),
    (r"\b(?:2fa|two[- ]factor\s+authentication|mfa)\b", "Two-factor authentication (2FA)", "Expanded Scope", "Medium"),
    (r"\b(?:public\s+api|webhook\s+integration|rest\s+api\s+access)\b", "External API / webhook access", "New Integration", "High"),
]

# Feature / deliverable extraction phrases specific to follow-up requests
FOLLOWUP_ADDITION_PATTERN = re.compile(
    r"\b(?:also\s+(?:add|need|want|include|build|create|support|integrate)|"
    r"can\s+(?:we|you|it)\s+(?:also\s+)?(?:add|include|build|create|integrate|support)|"
    r"could\s+(?:we|you|it)\s+(?:also\s+)?(?:add|include|support)|"
    r"please\s+(?:also\s+)?(?:add|include|build|integrate|support)|"
    r"we\s+(?:also\s+)?(?:need|want|require)|"
    r"in\s+addition(?:,)?\s+(?:we\s+need|add|include)?|"
    r"additionally(?:,)?\s+(?:we\s+need|add|include)?|"
    r"one\s+more\s+thing\s*[:\-]?\s*|"
    r"don'?t\s+forget\s+(?:to\s+(?:add|include|build)\s+)?|"
    r"what\s+about\s+(?:adding|including)?|"
    r"let'?s\s+(?:also\s+)?(?:add|include|build|switch\s+to)|"
    r"expand\s+(?:the\s+)?(?:scope|project)\s+(?:with|to\s+include)|"
    r"with\s+(?:an?\s+)?(?:additional|extra|new))\s+([^.!?\n;]+)",
    flags=re.IGNORECASE,
)

STOP_TOKENS = {
    "a", "an", "the", "and", "or", "for", "with", "to", "in", "on", "of",
    "also", "please", "add", "include", "new", "additional", "extra", "we",
    "need", "want", "our", "my", "this", "that", "it", "system", "feature",
    "functionality", "integration", "support", "capability",
}

NON_SCOPE_META_CLAUSE_RE = re.compile(
    r"^(?:"
    r"clarify|confirm|discuss|review|check|send\s+(?:the\s+)?(?:invoice|contract|link|email|details|files?)|"
    r"share\s+(?:an?\s+)?update|schedule\s+(?:a\s+)?(?:call|meeting)|"
    r"(?:add|cc|invite)\s+[a-z]+\s+to\s+(?:the\s+)?(?:call|meeting|email|thread|slack|repo)|"
    r"look\s+(?:modern|clean|nice|good|professional|great|better)|"
    r"keep\s+it\s+(?:simple|clean|minimal|user[- ]friendly|fast|affordable)|"
    r"proceed\s+as\s+(?:planned|discussed)|stay\s+in\s+touch|thanks|thank\s+you"
    r")\b",
    flags=re.IGNORECASE,
)

GENERIC_DESCRIPTOR_ONLY_RE = re.compile(
    r"^(?:good|nice|great|better|best|modern|clean|simple|user[- ]friendly|intuitive|"
    r"professional|fast|reliable|scalable|quality|smooth|responsive|details|clarification|update|feedback)$",
    flags=re.IGNORECASE,
)


def _is_negated_in_context(text: str, start_idx: int, end_idx: Optional[int] = None) -> bool:
    """Check whether a matched keyword occurs inside an explicit negation/exclusion context."""
    prefix = text[max(0, start_idx - 45) : start_idx].lower()
    if re.search(
        r"\b(?:no|not|don'?t\s+need|do\s+not\s+need|without|skip|exclude|excluding|"
        r"out\s+of\s+scope|remove|cancel|drop|avoid|no\s+longer\s+need)\b\s*(?:an?\s+|the\s+|any\s+)?$",
        prefix,
    ) or re.search(
        r"\b(?:don'?t\s+need|do\s+not\s+need|out\s+of\s+scope|exclude|not\s+needed)\b",
        prefix,
    ):
        return True
    if end_idx is not None:
        suffix = text[end_idx : min(len(text), end_idx + 40)].lower()
        if re.match(
            r"^\s*(?:is|are|will\s+be)?\s*(?:not\s+needed|not\s+required|out\s+of\s+scope|excluded|won'?t\s+be\s+needed)\b",
            suffix,
        ):
            return True
    return False


def _tokenize_significant(text: str) -> Set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {t for t in tokens if len(t) >= 2 and t not in STOP_TOKENS}


def _is_covered_by_baseline(
    candidate_label: str,
    evidence_text: str,
    original_request: str,
    confirmed_scope: List[str],
) -> bool:
    """Return True if candidate_label or evidence_text is already part of the original baseline."""
    orig_lower = original_request.lower()
    scope_joined = " | ".join(confirmed_scope).lower()
    baseline_text = f"{orig_lower} {scope_joined}"

    cand_lower = candidate_label.lower().strip()
    ev_lower = evidence_text.lower().strip()

    if ev_lower and len(ev_lower) >= 4 and ev_lower in baseline_text:
        return True
    if cand_lower and len(cand_lower) >= 4 and cand_lower in baseline_text:
        return True

    # Token overlap check against each confirmed scope item and original request
    ev_tokens = _tokenize_significant(evidence_text)
    cand_tokens = _tokenize_significant(candidate_label)
    probe_tokens = ev_tokens or cand_tokens
    if not probe_tokens:
        return False

    for scope_item in confirmed_scope:
        scope_tokens = _tokenize_significant(scope_item)
        if not scope_tokens:
            continue
        overlap = probe_tokens & scope_tokens
        if len(overlap) == len(probe_tokens) or (
            len(overlap) >= 1 and len(overlap) / max(1, len(probe_tokens)) >= 0.85
        ):
            return True

    # Also check exact significant token coverage inside original_request
    orig_tokens = _tokenize_significant(original_request)
    if probe_tokens and probe_tokens.issubset(orig_tokens):
        # Verify the tokens aren't just generic words like "app" while platform changed (e.g. Android vs Web)
        if len(probe_tokens) >= 2 or not any(
            p in {"android", "ios", "chatbot", "stripe", "razorpay", "paypal"}
            for p in probe_tokens
        ):
            return True

    return False


def _qualitative_impacts(category: str, severity: str) -> Tuple[str, str]:
    """Generate qualitative-only timeline and budget impacts (never invent days or costs)."""
    if category == "New Platform":
        return (
            "Likely extends the delivery schedule because a separate platform requires dedicated UI, build setup, and device testing.",
            "Increases engineering scope and testing effort beyond the original baseline budget.",
        )
    if category == "Timeline Change":
        return (
            "Compresses available development, QA, and review buffers relative to the baseline timeline.",
            "May require reprioritizing features into Phase 2 or adjusting sprint capacity to meet the compressed date.",
        )
    if category == "Budget Change":
        return (
            "May require reducing or phasing deliverables if total effort exceeds the revised budget constraint.",
            "Directly alters commercial alignment and requires updated milestone or scope sign-off.",
        )
    if category == "Contradiction":
        return (
            "Blocks implementation until conflicting architectural or scope instructions are resolved.",
            "Prevents wasted engineering rework by confirming the intended behavior before coding.",
        )
    if category == "New Integration":
        return (
            "Adds API setup, credential configuration, webhook/error handling, and integration testing effort.",
            "Introduces additional development and third-party account/integration overhead outside the baseline scope.",
        )
    if category in {"Expanded Scope", "Additional Deliverable", "New Feature"}:
        if severity == "High":
            return (
                "Adds substantial design, backend/frontend implementation, and QA cycles beyond the original scope.",
                "Expands total effort beyond the confirmed baseline and should be reviewed for a scope addendum.",
            )
        return (
            "Introduces incremental implementation and verification tasks to the current schedule.",
            "Adds moderate effort beyond the confirmed baseline deliverables.",
        )
    return (
        "May affect delivery sequencing depending on final implementation details.",
        "Requires scope review to confirm whether it fits within the agreed budget.",
    )


def sanitize_scope_check_response(
    raw_data: Dict[str, Any],
    request: ScopeCheckRequest,
    analysis_mode: str,
    provider_info: str,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
    notice: Optional[str] = None,
) -> ScopeCheckResponse:
    """Validate LLM or fallback scope-check payload with strict verbatim evidence & deduplication."""
    follow_up = request.follow_up_message.strip()
    baseline_items = [
        item.strip()
        for item in request.confirmed_scope
        if item and item.strip() and not item.strip().lower().startswith("to be confirmed")
    ]

    changes: List[ScopeChangeItem] = []
    seen_descriptions: Set[str] = set()
    seen_evidence_norm: Set[str] = set()

    for idx, item in enumerate(raw_data.get("changes", []), start=1):
        desc = str(item.get("description") or "").strip()
        if not desc:
            continue
        ev = evidence_finder(follow_up, item.get("evidence"))
        if not ev:
            continue
        desc_key = re.sub(r"\s+", " ", desc.lower())
        ev_key = re.sub(r"\s+", " ", ev.lower())
        if desc_key in seen_descriptions or ev_key in seen_evidence_norm:
            continue

        cat = item.get("category", "New Feature")
        if cat not in VALID_CHANGE_CATEGORIES:
            cat = "New Feature"

        sev = item.get("severity", "Medium")
        if sev not in ("Low", "Medium", "High"):
            sev = "Medium"

        if cat in {"New Feature", "New Platform", "New Integration", "Additional Deliverable"}:
            if GENERIC_DESCRIPTOR_ONLY_RE.match(ev.strip()) or NON_SCOPE_META_CLAUSE_RE.match(ev.strip()):
                continue
            if _is_covered_by_baseline(desc, ev, request.original_request, baseline_items):
                continue

        seen_descriptions.add(desc_key)
        seen_evidence_norm.add(ev_key)

        default_tl, default_bud = _qualitative_impacts(cat, sev)
        action_text = str(
            item.get("recommended_action")
            or item.get("suggested_action")
            or "Confirm with the client whether to include this in a formal scope change addendum or defer to Phase 2."
        ).strip()
        changes.append(
            ScopeChangeItem(
                id=str(item.get("id") or f"sc-{len(changes) + 1}"),
                description=desc,
                category=cat,  # type: ignore[arg-type]
                severity=sev,  # type: ignore[arg-type]
                evidence=ev,
                included_in_original_scope=bool(item.get("included_in_original_scope", False)),
                explanation=str(
                    item.get("explanation")
                    or "Newly introduced requirement identified in the client follow-up message."
                ).strip(),
                timeline_impact=str(item.get("timeline_impact") or default_tl).strip(),
                budget_impact=str(item.get("budget_impact") or default_bud).strip(),
                recommended_action=action_text,
                suggested_action=action_text,
            )
        )

    sev_rank = {"High": 3, "Medium": 2, "Low": 1}
    if not changes:
        scope_creep_detected = False
        overall_risk = "None"
        summary = (
            "No scope expansion was identified. The follow-up message does not introduce new "
            "features, platforms, integrations, or conflicting timeline/budget changes beyond the original scope."
        )
        new_items: List[str] = []
    else:
        scope_creep_detected = True
        max_rank = max(sev_rank.get(c.severity, 1) for c in changes)
        if max_rank == 3 or len(changes) >= 3:
            overall_risk = "High"
        elif max_rank == 2 or len(changes) == 2:
            overall_risk = "Medium"
        else:
            overall_risk = "Low"
        new_items = [c.description for c in changes]
        summary = str(raw_data.get("summary") or "").strip()
        if not summary or "no scope expansion" in summary.lower():
            summary = (
                f"Detected {len(changes)} scope change(s) in the follow-up message "
                f"that expand or alter the original confirmed baseline ({overall_risk} risk)."
            )

    return ScopeCheckResponse(
        original_request=request.original_request,
        follow_up_message=follow_up,
        analysis_mode=analysis_mode,  # type: ignore[arg-type]
        provider_info=provider_info,
        notice=notice,
        scope_creep_detected=scope_creep_detected,
        overall_creep_risk=overall_risk,  # type: ignore[arg-type]
        summary=summary,
        original_scope_items=baseline_items,
        new_scope_items=new_items,
        changes=changes,
    )


def run_rule_based_scope_check(
    request: ScopeCheckRequest,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
) -> ScopeCheckResponse:
    """
    Deterministic rule-based scope creep detector comparing follow_up_message
    against original_request and confirmed_scope. Never fabricates changes.
    """
    orig = request.original_request.strip()
    orig_lower = orig.lower()
    follow_up = request.follow_up_message.strip()
    follow_lower = follow_up.lower()
    baseline_items = [
        item.strip()
        for item in request.confirmed_scope
        if item and item.strip() and not item.strip().lower().startswith("to be confirmed")
    ]

    raw_changes: List[Dict[str, Any]] = []
    seen_labels: Set[str] = set()
    covered_spans: List[Tuple[int, int]] = []

    def add_change(
        description: str,
        category: str,
        severity: str,
        raw_evidence: str,
        explanation: str,
        recommended_action: str,
        included_in_original_scope: bool = False,
        match_span: Optional[Tuple[int, int]] = None,
    ) -> None:
        ev = evidence_finder(follow_up, raw_evidence)
        if not ev:
            return
        key = description.lower().strip()
        if key in seen_labels:
            return
        seen_labels.add(key)
        if match_span:
            covered_spans.append(match_span)
        tl_impact, bud_impact = _qualitative_impacts(category, severity)
        raw_changes.append(
            {
                "id": f"sc-{len(raw_changes) + 1}",
                "description": description,
                "category": category,
                "severity": severity,
                "evidence": ev,
                "included_in_original_scope": included_in_original_scope,
                "explanation": explanation,
                "timeline_impact": tl_impact,
                "budget_impact": bud_impact,
                "recommended_action": recommended_action,
            }
        )

    # 1. Check for explicit new platforms & integrations from catalogs
    for pattern, label, category, severity in PLATFORM_CATALOG + INTEGRATION_CATALOG:
        m = re.search(pattern, follow_up, flags=re.IGNORECASE)
        if not m:
            continue
        if _is_negated_in_context(follow_up, m.start(), m.end()):
            continue
        ev_text = m.group(0).strip()

        # Check whether this exact platform or integration already existed in baseline
        if re.search(pattern, orig, flags=re.IGNORECASE) or any(
            re.search(pattern, s, flags=re.IGNORECASE) for s in baseline_items
        ):
            continue
        if _is_covered_by_baseline(label, ev_text, orig, baseline_items):
            continue

        # Detect if this expands an existing feature category (e.g., Stripe added to existing payment functionality)
        is_expansion = False
        if label in {"Stripe payment integration", "Razorpay payment integration", "PayPal payment integration", "Recurring subscription billing"} and (
            "payment" in orig_lower or any("payment" in s.lower() for s in baseline_items)
        ):
            is_expansion = True
            category = "Expanded Scope"

        add_change(
            description=label,
            category=category,
            severity=severity,
            raw_evidence=ev_text,
            included_in_original_scope=is_expansion,
            explanation=(
                f"'{ev_text}' expands existing payment scope with specific provider/billing requirements not in the original request."
                if is_expansion
                else f"The follow-up message introduces '{ev_text}', which was not part of the original confirmed scope."
            ),
            recommended_action=(
                "Confirm whether this should be added via a scope addendum or scheduled for Phase 2."
            ),
            match_span=(m.start(), m.end()),
        )

    # 2. Detect timeline reduction / new tighter deadline in follow-up
    new_dur = _extract_duration_days_approx(follow_up)
    orig_dur = _extract_duration_days_approx(orig)
    if not orig_dur and request.original_timeline and not request.original_timeline.lower().startswith("to be confirmed"):
        orig_dur = _extract_duration_days_approx(request.original_timeline)

    tl_reduction_phrase = re.search(
        r"\b(?:reduce\s+(?:the\s+)?(?:timeline|deadline)|move\s+(?:the\s+)?deadline\s+up|"
        r"earlier\s+(?:launch|delivery|deadline)|sooner|instead\s+of\s+\d+\s+(?:weeks?|months?)|"
        r"need\s+it\s+(?:by\s+(?:friday|monday|tomorrow|next\s+week|this\s+week)|asap|within\s+\d+\s+(?:days?|weeks?))|"
        r"complete\s+(?:it\s+)?(?:in|within)\s+\d+\s+(?:days?|weeks?))\b",
        follow_up,
        flags=re.IGNORECASE,
    )

    if new_dur:
        new_ev, new_days = new_dur
        is_shorter = orig_dur is None or new_days < orig_dur[1]
        same_as_orig = orig_dur is not None and new_days == orig_dur[1]
        if is_shorter and not same_as_orig:
            add_change(
                description=f"Timeline compressed to '{new_ev}'",
                category="Timeline Change",
                severity="High" if new_days <= 10 else "Medium",
                raw_evidence=new_ev,
                included_in_original_scope=False,
                explanation=(
                    f"Follow-up reduces or tightens delivery to '{new_ev}' compared to the baseline "
                    f"({request.original_timeline or 'To be confirmed.'})."
                ),
                recommended_action=(
                    "Re-evaluate deliverable priorities with the client or confirm a phased MVP release to match the shortened timeline."
                ),
            )
    elif tl_reduction_phrase:
        ev = tl_reduction_phrase.group(0).strip()
        if ev.lower() not in orig_lower:
            add_change(
                description="Requested timeline acceleration",
                category="Timeline Change",
                severity="High",
                raw_evidence=ev,
                included_in_original_scope=False,
                explanation=f"The follow-up requests an accelerated schedule ('{ev}') not agreed to in the original baseline.",
                recommended_action="Confirm exact calendar milestones and adjust Version 1 scope before agreeing to the accelerated date.",
            )

    # 3. Detect budget reduction / fixed-budget expansion conflict
    new_budget = _extract_budget_usd_approx(follow_up)
    orig_budget = _extract_budget_usd_approx(orig)
    if not orig_budget and request.original_budget and not request.original_budget.lower().startswith("to be confirmed"):
        orig_budget = _extract_budget_usd_approx(request.original_budget)

    same_budget_phrase = re.search(
        r"\b(?:same\s+budget|no\s+extra\s+budget|within\s+the\s+existing\s+budget|without\s+increasing\s+(?:the\s+)?budget)\b",
        follow_up,
        flags=re.IGNORECASE,
    )
    reduce_budget_phrase = re.search(
        r"\b(?:reduce\s+(?:the\s+)?budget|lower\s+(?:the\s+)?budget|cut\s+(?:the\s+)?budget|smaller\s+budget)\b",
        follow_up,
        flags=re.IGNORECASE,
    )

    if new_budget and (orig_budget is None or new_budget[1] < orig_budget[1]):
        b_ev, new_usd = new_budget
        add_change(
            description=f"Budget constraint introduced/reduced ({b_ev})",
            category="Budget Change",
            severity="High" if (orig_budget and new_usd < orig_budget[1]) else "Medium",
            raw_evidence=b_ev,
            included_in_original_scope=False,
            explanation=f"The follow-up specifies a budget constraint ('{b_ev}') that was not in the baseline or is lower than the baseline.",
            recommended_action="Review confirmed deliverables against the revised budget ceiling before proceeding.",
        )
    elif reduce_budget_phrase:
        ev = reduce_budget_phrase.group(0).strip()
        add_change(
            description="Requested budget reduction",
            category="Budget Change",
            severity="High",
            raw_evidence=ev,
            included_in_original_scope=False,
            explanation=f"The client asked to reduce the budget ('{ev}'), requiring scope alignment.",
            recommended_action="Identify features to defer so scope aligns with the reduced budget.",
        )
    elif same_budget_phrase and len(raw_changes) > 0:
        ev = same_budget_phrase.group(0).strip()
        add_change(
            description="New additions requested under original budget",
            category="Contradiction",
            severity="High",
            raw_evidence=ev,
            included_in_original_scope=False,
            explanation=f"The follow-up adds new scope while stating '{ev}', creating a commercial scope-vs-budget conflict.",
            recommended_action="Present a change-order estimate or swap out lower-priority features to stay within the original budget.",
        )

    # 4. Detect contradictions against original baseline (e.g., original had login/payments, follow-up says no login/static)
    if re.search(r"\b(?:no\s+login|without\s+login|no\s+auth(?:entication)?|remove\s+login)\b", follow_lower) and (
        re.search(r"\b(?:login|auth(?:entication)?|private\s+dashboard|user\s+accounts?)\b", orig_lower)
        or any("login" in s.lower() or "dashboard" in s.lower() for s in baseline_items)
    ):
        m_no_login = re.search(
            r"\b(?:no\s+login|without\s+login|no\s+auth(?:entication)?|remove\s+login)\b",
            follow_up,
            flags=re.IGNORECASE,
        )
        if m_no_login:
            add_change(
                description="Contradiction: Removing login vs. original authenticated scope",
                category="Contradiction",
                severity="High",
                raw_evidence=m_no_login.group(0),
                included_in_original_scope=False,
                explanation="The follow-up requests removing login/authentication, contradicting user-specific features in the original baseline.",
                recommended_action="Clarify which screens should remain public vs. protected before changing the auth architecture.",
            )

    # 5. Extract general newly added features/deliverables via addition clauses
    # Avoid duplicating spans already captured by Platform/Integration catalogs
    for match in FOLLOWUP_ADDITION_PATTERN.finditer(follow_up):
        clause = match.group(1).strip(" .,:;-")
        # Split on comma / 'and' cleanly
        parts = re.split(r"\s*(?:,|\band\b|\bplus\b|&)\s*", clause, flags=re.IGNORECASE)
        for part in parts:
            cand = re.sub(r"^(?:an|a|the|some|support\s+for)\s+", "", part.strip(" .,:;-"), flags=re.IGNORECASE).strip()
            if len(cand) < 4:
                continue
            if (
                NO_CHANGE_PATTERNS.match(cand)
                or NON_SCOPE_META_CLAUSE_RE.match(cand)
                or GENERIC_DESCRIPTOR_ONLY_RE.match(cand)
            ):
                continue
            if _is_negated_in_context(follow_up, match.start(), match.end()):
                continue
            # Skip pure temporal/budget phrases already handled above
            if re.search(r"^(?:within|by|before)\s+\d|\bbudget\b|\bdeadline\b|\bday|week|month", cand, flags=re.IGNORECASE):
                continue
            if _is_covered_by_baseline(cand, cand, orig, baseline_items):
                continue
            # Skip if already captured by catalog rule (overlapping span or substring)
            if any(
                cand.lower() in existing["evidence"].lower()
                or existing["evidence"].lower() in cand.lower()
                for existing in raw_changes
            ):
                continue

            ev = evidence_finder(follow_up, cand)
            if not ev:
                continue
            title = cand[0].upper() + cand[1:]
            add_change(
                description=title,
                category="New Feature",
                severity="Medium",
                raw_evidence=ev,
                included_in_original_scope=False,
                explanation=f"The follow-up introduces '{ev}', which is not present in the original confirmed scope.",
                recommended_action="Confirm acceptance criteria for this addition and clarify whether it is in Version 1 or Phase 2.",
            )

    return sanitize_scope_check_response(
        raw_data={
            "changes": raw_changes,
        },
        request=request,
        analysis_mode="rule_based_fallback",
        provider_info="Demo Rule-Based Scope Analyzer",
        evidence_finder=evidence_finder,
        notice=(
            "Running in transparent Rule-Based Demo Mode because no live LLM API key "
            "(GEMINI_API_KEY or OPENAI_API_KEY) is currently configured on the server."
        ),
    )
