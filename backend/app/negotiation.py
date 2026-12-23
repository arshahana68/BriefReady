import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .schemas import (
    NegotiationDraft,
    NegotiationRequest,
    NegotiationResponse,
    NegotiationScenarioType,
    NegotiationToneType,
)

SCENARIO_LABELS: Dict[str, str] = {
    "unclear_requirements": "Clarify Unclear Requirements",
    "added_scope": "Address Added Scope",
    "reduced_deadline": "Negotiate Reduced Deadline",
    "additional_work": "Handle Additional Work",
}

ALL_SCENARIOS: List[NegotiationScenarioType] = [
    "unclear_requirements",
    "added_scope",
    "reduced_deadline",
    "additional_work",
]

DEFAULT_ADVISORY_NOTE = (
    "Draft generated strictly from confirmed project evidence and flagged gaps. "
    "No unconfirmed pricing, delivery dates, or scope agreements were invented—review and customize before sending."
)

CURRENCY_RE = re.compile(
    r"(?:\$|€|£|₹|\bUSD\b|\bEUR\b|\bINR\b|\bGBP\b)\s*\d[\d,]*(?:\.\d+)?",
    flags=re.IGNORECASE,
)
DURATION_RE = re.compile(
    r"\b\d+\s+(?:extra\s+|additional\s+)?(?:business\s+)?(?:hours?|days?|weeks?|months?)\b",
    flags=re.IGNORECASE,
)


def _clean_tbc_list(items: List[str]) -> List[str]:
    return [
        item.strip()
        for item in items
        if isinstance(item, str)
        and item.strip()
        and not item.strip().lower().startswith("to be confirmed")
    ]


def _is_tbc(value: Optional[str]) -> bool:
    return not value or not value.strip() or value.strip().lower().startswith("to be confirmed")


def determine_recommended_scenario(request: NegotiationRequest) -> NegotiationScenarioType:
    """Select the highest-priority negotiation scenario from existing analysis & scope checks."""
    categories = {c.category.strip().lower() for c in request.scope_changes if c.category}

    if "timeline change" in categories or any(
        "deadline" in (c.description or "").lower()
        or "timeline" in (c.description or "").lower()
        or "compress" in (c.description or "").lower()
        for c in request.scope_changes
    ):
        return "reduced_deadline"

    if categories & {"new platform", "new feature", "new integration", "expanded scope"}:
        return "added_scope"

    if "additional deliverable" in categories or "budget change" in categories:
        return "additional_work"

    if any(
        "timeline" in (c.name or "").lower() or "deadline" in (c.name or "").lower()
        for c in request.conflicts
    ):
        return "reduced_deadline"

    if request.unclear_items or request.missing_items or request.clarification_questions:
        return "unclear_requirements"

    return "additional_work"


def _collect_verified_evidence(
    request: NegotiationRequest,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
    candidates: List[Optional[str]],
) -> List[str]:
    combined_source = "\n".join(
        part for part in [request.original_request, request.follow_up_message or ""] if part
    )
    seen = set()
    verified: List[str] = []
    for cand in candidates:
        match = evidence_finder(combined_source, cand)
        if match and match.lower() not in seen:
            seen.add(match.lower())
            verified.append(match)
    return verified[:6]


def _has_ungrounded_numbers(text: str, request: NegotiationRequest) -> bool:
    """Detect currency or duration numbers that do not appear in the client's source text."""
    allowed_source = " ".join(
        part
        for part in [
            request.original_request,
            request.follow_up_message or "",
            request.original_timeline or "",
            request.original_budget or "",
            request.custom_notes or "",
        ]
        if part
    ).lower()

    for match in CURRENCY_RE.findall(text):
        digits = re.sub(r"[^\d]", "", match)
        if digits and digits not in re.sub(r"[^\d]", "", allowed_source):
            return True

    for match in DURATION_RE.findall(text):
        num = re.search(r"\d+", match)
        if num and num.group(0) not in allowed_source:
            return True

    return False


def _tone_parts(tone: NegotiationToneType) -> Dict[str, str]:
    if tone == "firm":
        return {
            "greeting": "Hi [Client Name],",
            "thanks": "Thank you for sharing the project details.",
            "clarify_intro": (
                "Before we confirm estimates or begin implementation, we need written alignment "
                "on several open items so our delivery scope stays exact."
            ),
            "scope_intro": (
                "We reviewed your follow-up message alongside the confirmed Version 1 baseline "
                "and need to handle the newly requested items as an explicit scope update before proceeding."
            ),
            "deadline_intro": (
                "We reviewed the accelerated timeline request carefully. Based on the current scope, "
                "we want to be upfront about scope-versus-timeline trade-offs before locking in any commitment."
            ),
            "work_intro": (
                "Thank you for outlining the additional work. Because these items fall outside the "
                "confirmed core baseline, we want to separate them clearly before writing code."
            ),
            "closing": (
                "Please reply with your confirmation on the points above so we can finalize the "
                "updated brief and move forward cleanly without misunderstandings.\n\nBest regards,\n[Your Name]"
            ),
        }
    if tone == "executive":
        return {
            "greeting": "Hello [Client Name],",
            "thanks": "Thank you for the project brief and recent context.",
            "clarify_intro": (
                "To safeguard project quality, schedule predictability, and budget alignment, "
                "here is a concise summary of the items requiring confirmation prior to kickoff."
            ),
            "scope_intro": (
                "To protect the Version 1 schedule and budget boundaries, we have separated your "
                "original confirmed scope from the newly introduced requirements below."
            ),
            "deadline_intro": (
                "To ensure a reliable launch without compromising quality, here are the practical "
                "delivery options given the compressed timeframe."
            ),
            "work_intro": (
                "To keep Version 1 predictable while supporting your broader goals, we recommend "
                "structuring the additional work transparently as follows."
            ),
            "closing": (
                "Once you confirm your preferred direction on these items, we will reflect it in "
                "the formal project brief and share next steps.\n\nSincerely,\n[Your Name]"
            ),
        }
    # collaborative (default)
    return {
        "greeting": "Hi [Client Name],",
        "thanks": "Thanks again for sharing your vision for this project!",
        "clarify_intro": (
            "To make sure we build exactly what you have in mind—and avoid any surprises later—"
            "could we quickly align on a few details that are still open in your initial message?"
        ),
        "scope_intro": (
            "Thanks for sending over the latest ideas! We reviewed your follow-up alongside the "
            "original confirmed requirements so we can plan the smoothest path forward together."
        ),
        "deadline_intro": (
            "We really want to help you hit a successful launch. After checking the current requirements "
            "against the timeline expectations, there are a couple of practical options we should align on first."
        ),
        "work_intro": (
            "We'd love to support these additional capabilities. Since they go beyond the initial "
            "baseline scope we captured, let's decide together how best to sequence them."
        ),
        "closing": (
            "Let me know your thoughts on these points whenever you have a moment, and we'll update "
            "the project brief right away.\n\nWarm regards,\n[Your Name]"
        ),
    }


def _pick_project_label(request: NegotiationRequest, confirmed_scope: List[str]) -> str:
    if confirmed_scope:
        return confirmed_scope[0]
    snippet = request.original_request.strip().splitlines()[0]
    if len(snippet) > 65:
        return f"{snippet[:62].rstrip()}..."
    return snippet


def run_rule_based_negotiation(
    request: NegotiationRequest,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
    *,
    notice: Optional[str] = None,
) -> NegotiationResponse:
    """Generate a grounded, non-inventive client negotiation message using deterministic templates."""
    recommended = determine_recommended_scenario(request)
    chosen_scenario: NegotiationScenarioType = (
        recommended if request.scenario == "auto" else request.scenario
    )
    tone_cfg = _tone_parts(request.tone)
    confirmed_scope = _clean_tbc_list(request.confirmed_scope)
    project_label = _pick_project_label(request, confirmed_scope)
    questions = [q.strip() for q in request.clarification_questions if q and q.strip()][:5]
    missing_items = _clean_tbc_list(request.missing_items)[:5]
    custom_note = (request.custom_notes or "").strip()

    baseline_scope_summary = (
        ", ".join(confirmed_scope[:4])
        if confirmed_scope
        else "the core deliverables stated in your original request"
    )

    lines: List[str] = [tone_cfg["greeting"], "", tone_cfg["thanks"], ""]
    key_points: List[str] = []
    evidence_candidates: List[Optional[str]] = []

    if chosen_scenario == "unclear_requirements":
        subject = f"Quick Clarifications Before Kickoff: {project_label}"
        lines.append(tone_cfg["clarify_intro"])
        lines.append("")
        lines.append(f"Confirmed baseline so far: {baseline_scope_summary}.")
        key_points.append(f"Reaffirms confirmed baseline: {baseline_scope_summary}")

        if request.unclear_items:
            lines.append("")
            lines.append("Areas where your wording leaves options open:")
            for item in request.unclear_items[:4]:
                ev = item.evidence
                if ev:
                    evidence_candidates.append(ev)
                    lines.append(f'- You mentioned "{ev}" — {item.explanation or item.name}')
                else:
                    lines.append(f"- {item.name}: {item.explanation or 'Needs more detail.'}")
            key_points.append("Quotes ambiguous phrases from the original request for alignment")

        if missing_items:
            lines.append("")
            lines.append("Details currently marked 'To be confirmed':")
            for m in missing_items[:4]:
                lines.append(f"- {m}")
            key_points.append("Highlights critical unconfirmed gaps without guessing requirements")

        if questions:
            lines.append("")
            lines.append("Could you confirm the following so we can finalize scope and estimates?")
            for idx, q in enumerate(questions[:4], start=1):
                lines.append(f"{idx}. {q}")
            key_points.append(f"Includes {min(4, len(questions))} prioritized clarification question(s)")

    elif chosen_scenario == "added_scope":
        subject = f"Scope Update & Alignment: {project_label}"
        lines.append(tone_cfg["scope_intro"])
        lines.append("")
        lines.append(f"Original confirmed baseline: {baseline_scope_summary}.")
        key_points.append("Separates confirmed baseline deliverables from new requests")

        scope_changes = request.scope_changes
        if scope_changes:
            lines.append("")
            lines.append("New or expanded items noted in your follow-up:")
            for sc in scope_changes[:5]:
                if sc.evidence:
                    evidence_candidates.append(sc.evidence)
                    lines.append(
                        f'- {sc.description} ({sc.category}, "{sc.evidence}") — '
                        f"{sc.timeline_impact or 'adds design, development, and QA effort'}."
                    )
                else:
                    lines.append(
                        f"- {sc.description} ({sc.category}) — requires separate scoping."
                    )
            key_points.append(
                f"Documents {min(5, len(scope_changes))} scope change(s) with follow-up evidence"
            )
        else:
            lines.append("")
            lines.append(
                "No specific follow-up change report is attached yet, so any additions beyond "
                "the baseline above should be reviewed before implementation."
            )

        lines.extend(
            [
                "",
                "How would you like to proceed? We have two clean options:",
                "1. Keep Version 1 limited to the original confirmed baseline so timeline and estimate stay focused.",
                "2. Include the new item(s) via a written scope addendum once we confirm the updated timeline and budget impact.",
            ]
        )
        key_points.append("Offers clear Version 1 vs. written scope addendum options without inventing cost or dates")

        if not _is_tbc(request.original_budget):
            lines.append("")
            lines.append(
                f"Note: Your previously stated budget constraint ({request.original_budget}) "
                "would also need to be reviewed against any expanded scope."
            )
            evidence_candidates.append(request.original_budget)

    elif chosen_scenario == "reduced_deadline":
        subject = f"Timeline & Scope Alignment: {project_label}"
        lines.append(tone_cfg["deadline_intro"])

        timeline_changes = [
            sc
            for sc in request.scope_changes
            if "timeline" in (sc.category or "").lower()
            or "deadline" in (sc.description or "").lower()
            or "compress" in (sc.description or "").lower()
        ]
        timeline_conflicts = [
            c
            for c in request.conflicts
            if "timeline" in (c.name or "").lower()
            or "deadline" in (c.name or "").lower()
            or "short" in (c.name or "").lower()
        ]

        if timeline_changes:
            lines.append("")
            lines.append("Timeline shift noted in your follow-up:")
            for tc in timeline_changes[:3]:
                if tc.evidence:
                    evidence_candidates.append(tc.evidence)
                    lines.append(
                        f'- Regarding "{tc.evidence}": compressing the delivery window against '
                        f"{baseline_scope_summary} introduces schedule and QA risk."
                    )
                else:
                    lines.append(f"- {tc.description}")
        elif timeline_conflicts:
            lines.append("")
            lines.append("Key constraint conflict identified:")
            for cf in timeline_conflicts[:2]:
                if cf.evidence:
                    evidence_candidates.append(cf.evidence)
                    lines.append(f'- "{cf.evidence}": {cf.explanation or cf.name}')
                else:
                    lines.append(f"- {cf.name}: {cf.explanation or ''}".strip())
        elif not _is_tbc(request.original_timeline):
            evidence_candidates.append(request.original_timeline)
            lines.append("")
            lines.append(
                f'Your message references "{request.original_timeline}" while expecting {baseline_scope_summary}.'
            )
        else:
            lines.append("")
            lines.append(
                "No fixed delivery milestone schedule has been confirmed yet, and urgent delivery "
                "requires balancing feature breadth against testing time."
            )

        key_points.append("Addresses schedule vs. scope trade-offs directly using client timeline evidence")
        lines.extend(
            [
                "",
                "To keep delivery realistic without promising an unverified launch date, let's confirm which path fits best:",
                "1. Focus on a core Version 1 MVP first and schedule secondary features for Phase 2.",
                "2. Keep the full feature set and agree on a realistic target delivery date after technical scoping.",
            ]
        )
        key_points.append("Proposes MVP phasing vs. full-scope scheduling without inventing delivery dates")

    else:  # additional_work
        subject = f"Next Steps for Additional Work: {project_label}"
        lines.append(tone_cfg["work_intro"])
        lines.append("")
        lines.append(f"Current confirmed baseline: {baseline_scope_summary}.")

        extra_items = [
            f"{sc.description} ({sc.category})"
            for sc in request.scope_changes
        ]
        for sc in request.scope_changes:
            if sc.evidence:
                evidence_candidates.append(sc.evidence)

        if extra_items:
            lines.append("")
            lines.append("Additional work items identified:")
            for item in extra_items[:5]:
                lines.append(f"- {item}")
            key_points.append("Lists requested additional items outside the baseline")
        elif missing_items:
            lines.append("")
            lines.append("Related work areas currently outside confirmed scope:")
            for m in missing_items[:4]:
                lines.append(f"- {m}")
            key_points.append("Clarifies ownership of unconfirmed supporting work")

        if questions:
            lines.append("")
            lines.append("Before we prepare an updated proposal, could you clarify:")
            for idx, q in enumerate(questions[:3], start=1):
                lines.append(f"{idx}. {q}")

        lines.extend(
            [
                "",
                "Once we confirm which items belong in the current phase versus a follow-up phase, "
                "we will share a formal scope and timeline update for your approval before starting extra work.",
            ]
        )
        key_points.append("Requires written approval before executing extra work—no unconfirmed pricing invented")

    if custom_note:
        lines.extend(["", f"Additional context to review together: {custom_note}"])
        key_points.append("Includes your custom emphasis note")

    if _is_tbc(request.original_budget) and chosen_scenario != "unclear_requirements":
        key_points.append("Budget remains 'To be confirmed'—no pricing invented")

    lines.extend(["", tone_cfg["closing"]])

    verified_evidence = _collect_verified_evidence(request, evidence_finder, evidence_candidates)

    return NegotiationResponse(
        analysis_mode="rule_based_fallback",
        provider_info="Demo Rule-Based Negotiation Assistant",
        notice=notice,
        recommended_scenario=recommended,
        available_scenarios=ALL_SCENARIOS,
        draft=NegotiationDraft(
            id=f"neg-{chosen_scenario}-{request.tone}",
            scenario=chosen_scenario,
            scenario_label=SCENARIO_LABELS[chosen_scenario],
            tone=request.tone,
            subject=subject,
            message="\n".join(lines),
            key_points=key_points[:5],
            evidence_used=verified_evidence,
            questions_included=questions[:4] if chosen_scenario in {"unclear_requirements", "additional_work"} else [],
            advisory_note=DEFAULT_ADVISORY_NOTE,
        ),
    )


def sanitize_negotiation_response(
    *,
    raw_data: Dict[str, Any],
    request: NegotiationRequest,
    analysis_mode: str,
    provider_info: str,
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
    notice: Optional[str] = None,
) -> NegotiationResponse:
    """Validate LLM negotiation draft against evidence & no-invention guardrails."""
    recommended = determine_recommended_scenario(request)
    chosen_scenario: NegotiationScenarioType = (
        recommended if request.scenario == "auto" else request.scenario
    )

    subject = str(raw_data.get("subject") or "").strip()
    message = str(raw_data.get("message") or "").strip()

    if (
        not subject
        or not message
        or _has_ungrounded_numbers(subject, request)
        or _has_ungrounded_numbers(message, request)
    ):
        # Fall back cleanly if the LLM invented ungrounded dollar amounts or timelines
        return run_rule_based_negotiation(
            request,
            evidence_finder,
            notice=(
                "LLM output included ungrounded numbers or empty draft fields; "
                "reverted to strictly grounded Rule-Based Negotiation draft."
            ),
        )

    combined_source = "\n".join(
        p for p in [request.original_request, request.follow_up_message or ""] if p
    )
    verified_evidence: List[str] = []
    seen = set()
    for ev in raw_data.get("evidence_used") or []:
        if isinstance(ev, str):
            match = evidence_finder(combined_source, ev)
            if match and match.lower() not in seen:
                seen.add(match.lower())
                verified_evidence.append(match)

    key_points = [
        str(k).strip()
        for k in (raw_data.get("key_points") or [])
        if isinstance(k, str) and k.strip()
    ][:5]
    questions_included = [
        str(q).strip()
        for q in (raw_data.get("questions_included") or [])
        if isinstance(q, str) and q.strip()
    ][:5]

    return NegotiationResponse(
        analysis_mode="llm" if analysis_mode == "llm" else "rule_based_fallback",
        provider_info=provider_info,
        notice=notice,
        recommended_scenario=recommended,
        available_scenarios=ALL_SCENARIOS,
        draft=NegotiationDraft(
            id=f"neg-{chosen_scenario}-{request.tone}",
            scenario=chosen_scenario,
            scenario_label=SCENARIO_LABELS[chosen_scenario],
            tone=request.tone,
            subject=subject,
            message=message,
            key_points=key_points,
            evidence_used=verified_evidence,
            questions_included=questions_included,
            advisory_note=DEFAULT_ADVISORY_NOTE,
        ),
    )
