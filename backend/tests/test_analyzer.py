import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import analyzer
from app.analyzer import (
    analyze_project_request,
    analyze_scope_creep,
    generate_negotiation_message,
    _find_verbatim_evidence,
    _sanitize_and_validate_payload,
)
from app.documents import (
    DocumentExtractionError,
    extract_document_from_bytes,
)
from app.main import SlidingWindowRateLimiter
from app.negotiation import sanitize_negotiation_response
from app.projects_store import (
    create_connected_project,
    get_connected_project,
    list_connected_projects,
    submit_connected_answers,
)
from app.reconcile import reconcile_analysis_with_answers
from app.schemas import (
    AnalyzeRequest,
    NegotiationEvidenceInput,
    NegotiationRequest,
    NegotiationScopeChangeInput,
    ScopeCheckRequest,
)


TEST_CASES = [
    "Build a modern e-commerce website with payment functionality. Complete it ASAP.",
    "Create a student management system with login, attendance tracking and a dashboard.",
    "Develop a portfolio website for a photographer with an image gallery and contact form.",
]


def _verify_response_invariants(req_text: str, resp) -> None:
    assert resp.original_request == req_text
    assert len(resp.confirmed) >= 1, "Expected at least 1 confirmed requirement"
    assert len(resp.missing) >= 1, "Expected at least 1 missing requirement"
    assert len(resp.deliverables) >= 1, "Expected at least 1 confirmed deliverable"
    assert len(resp.clarification_questions) >= 1, "Expected clarification questions"

    # Verify every confirmed and unclear item has exact verbatim evidence in req_text
    for item in resp.confirmed + resp.unclear:
        assert item.evidence is not None, f"Missing evidence on {item.name}"
        assert _find_verbatim_evidence(req_text, item.evidence) is not None, (
            f"Evidence '{item.evidence}' not found in '{req_text}'"
        )

    # Verify missing items have no fabricated evidence
    for item in resp.missing:
        assert item.evidence is None, f"Missing item '{item.name}' must not have evidence"

    # Verify unavailable fields preserve "To be confirmed."
    assert resp.project_brief.timeline == "To be confirmed."
    assert resp.project_brief.constraints == ["To be confirmed."]
    assert resp.project_brief.technical_requirements == ["To be confirmed."]
    assert resp.project_brief.responsibilities == ["To be confirmed."]


def test_multi_clause_and_parsing_fixes() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Multi-clause product/platform requirements
    multi_req = "Build an iOS app, Android app, and admin portal with push notifications."
    resp_multi = asyncio.run(analyze_project_request(multi_req))
    deliv_titles = [d.title.lower() for d in resp_multi.deliverables]
    assert "ios app" in deliv_titles, f"Expected 'ios app' in {deliv_titles}"
    assert "android app" in deliv_titles, f"Expected 'android app' in {deliv_titles}"
    assert "admin portal" in deliv_titles, f"Expected 'admin portal' in {deliv_titles}"
    assert "push notifications" in deliv_titles, f"Expected 'push notifications' in {deliv_titles}"
    print("[PASS] Multi-clause product/platform extraction")

    # 2. Feature splitting around 'and' + non-temporal 'by' preservation
    feat_req = (
        "Create a CRM portal with search and filter by category, "
        "roles and permissions, and export by email."
    )
    resp_feat = asyncio.run(analyze_project_request(feat_req))
    confirmed_names = [c.name.lower() for c in resp_feat.confirmed]
    assert any("search and filter by category" in n for n in confirmed_names), confirmed_names
    assert any("roles and permissions" in n for n in confirmed_names), confirmed_names
    assert any("export by email" in n for n in confirmed_names), confirmed_names
    assert resp_feat.project_brief.timeline == "To be confirmed."
    print("[PASS] Cohesive 'and' and non-temporal 'by' preservation")

    # 3. Distinguish temporal 'by' deadline from technical 'by'
    mixed_by_req = "Build a booking app with sorting by price, complete by March 20, 2026."
    resp_mixed = asyncio.run(analyze_project_request(mixed_by_req))
    mixed_names = [c.name.lower() for c in resp_mixed.confirmed]
    assert any("sorting by price" in n for n in mixed_names), mixed_names
    assert "march 20, 2026" in resp_mixed.project_brief.timeline.lower()
    print("[PASS] Temporal 'by' vs technical 'by' distinction")

    # 4. Target audience false-positive prevention vs valid extraction
    non_aud_req = "I am looking for a modern dashboard for tracking sales by region."
    resp_non_aud = asyncio.run(analyze_project_request(non_aud_req))
    assert not any(
        c.name.startswith("Target Audience:") for c in resp_non_aud.confirmed
    ), f"Unexpected target audience in {resp_non_aud.confirmed}"

    valid_aud_req = "Build a booking portal for a dental clinic with appointment reminders."
    resp_valid_aud = asyncio.run(analyze_project_request(valid_aud_req))
    assert any(
        "Target Audience: Dental clinic" in c.name for c in resp_valid_aud.confirmed
    ), resp_valid_aud.confirmed
    print("[PASS] Target audience extraction accuracy")


def test_llm_retry_and_fallback() -> None:
    sample_llm_json = {
        "confirmed": [
            {
                "id": "conf-1",
                "name": "E-commerce website",
                "status": "Confirmed",
                "explanation": "Explicitly requested.",
                "evidence": "e-commerce website",
                "category": "Deliverable",
            }
        ],
        "unclear": [],
        "missing": [
            {
                "id": "miss-1",
                "name": "Timeline",
                "status": "Missing",
                "explanation": "No launch date given.",
                "evidence": None,
                "category": "Timeline",
            }
        ],
        "project_brief": {
            "project_overview": "Build an e-commerce website.",
            "project_objectives": ["Deliver e-commerce website."],
            "confirmed_features": ["To be confirmed."],
            "deliverables": ["E-commerce website"],
            "technical_requirements": ["To be confirmed."],
            "constraints": ["To be confirmed."],
            "timeline": "To be confirmed.",
            "responsibilities": ["To be confirmed."],
        },
        "deliverables": [
            {
                "id": "del-1",
                "title": "E-commerce website",
                "completed": False,
                "evidence": "e-commerce website",
            }
        ],
        "clarification_questions": [
            {
                "id": "q-1",
                "question": "What is your launch date?",
                "priority": "High",
                "related_to": "Timeline",
                "reason": "Defines schedule.",
            }
        ],
    }

    class FakeAsyncClient:
        attempts = 0
        responses = []

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, **kwargs):
            idx = FakeAsyncClient.attempts
            FakeAsyncClient.attempts += 1
            return FakeAsyncClient.responses[idx]

    async def no_sleep(_seconds):
        return None

    req_obj = httpx.Request("POST", "https://example.com")
    FakeAsyncClient.attempts = 0
    FakeAsyncClient.responses = [
        httpx.Response(429, headers={"Retry-After": "0.1"}, request=req_obj),
        httpx.Response(503, request=req_obj),
        httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(sample_llm_json)}]}}]},
            request=req_obj,
        ),
    ]

    old_force = os.environ.get("FORCE_FALLBACK")
    old_gemini = os.environ.get("GEMINI_API_KEY")
    os.environ["FORCE_FALLBACK"] = "false"
    os.environ["GEMINI_API_KEY"] = "test-dummy-key-value"

    try:
        with patch.object(analyzer.httpx, "AsyncClient", FakeAsyncClient), patch.object(
            analyzer.asyncio, "sleep", no_sleep
        ):
            resp = asyncio.run(analyze_project_request("Build an e-commerce website."))
            assert FakeAsyncClient.attempts == 3, f"Expected 3 attempts, got {FakeAsyncClient.attempts}"
            assert resp.analysis_mode == "llm"
            print("[PASS] LLM retry succeeded after temporary 429 and 503 responses")

            # Now test bounded exhaustion -> clean fallback
            FakeAsyncClient.attempts = 0
            FakeAsyncClient.responses = [
                httpx.Response(503, request=req_obj),
                httpx.Response(503, request=req_obj),
                httpx.Response(503, request=req_obj),
            ]
            resp_fb = asyncio.run(analyze_project_request("Build an e-commerce website."))
            assert FakeAsyncClient.attempts == 3
            assert resp_fb.analysis_mode == "rule_based_fallback"
            assert resp_fb.notice and "fell back" in resp_fb.notice.lower()
            print("[PASS] LLM retry bounded at 3 attempts and fell back cleanly")
    finally:
        if old_force is None:
            os.environ.pop("FORCE_FALLBACK", None)
        else:
            os.environ["FORCE_FALLBACK"] = old_force
        if old_gemini is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = old_gemini


def test_rate_limiter_unit() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, enabled=True)
    assert limiter.check("1.2.3.4", now=100.0)[0] is True
    assert limiter.check("1.2.3.4", now=101.0)[0] is True
    allowed, retry_after = limiter.check("1.2.3.4", now=102.0)
    assert allowed is False and retry_after >= 1
    assert limiter.check("5.6.7.8", now=102.0)[0] is True
    assert limiter.check("1.2.3.4", now=161.0)[0] is True
    print("[PASS] SlidingWindowRateLimiter allows normal traffic and blocks bursts")


def test_step2_smart_intelligence_scenarios() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # Scenario 1: Clear e-commerce website request
    clear_req = (
        "Build an e-commerce website for ceramic artists using React and Stripe "
        "with product catalog, shopping cart, and order confirmation emails, "
        "budget $6,000, launch by May 15, 2026."
    )
    resp_clear = asyncio.run(analyze_project_request(clear_req))
    assert resp_clear.clarity_score is not None
    assert resp_clear.clarity_score.overall_score >= 80, resp_clear.clarity_score
    assert resp_clear.clarity_score.grade == "Ready"
    assert len(resp_clear.clarity_score.factors) == 7
    assert resp_clear.conflicts == [], f"Unexpected conflicts on clear request: {resp_clear.conflicts}"
    # Determinism check: identical input yields identical score
    resp_clear_2 = asyncio.run(analyze_project_request(clear_req))
    assert resp_clear.clarity_score.overall_score == resp_clear_2.clarity_score.overall_score
    print(f"[PASS] Step 2 Scenario 1 (Clear e-commerce): score={resp_clear.clarity_score.overall_score}")

    # Scenario 2: Vague website development request
    vague_req = "Build a modern, attractive website ASAP."
    resp_vague = asyncio.run(analyze_project_request(vague_req))
    assert resp_vague.clarity_score is not None
    assert resp_vague.clarity_score.overall_score < 45, resp_vague.clarity_score
    assert len(resp_vague.clarity_score.recommendations) >= 3
    assert resp_vague.conflicts == [], f"Unexpected false conflict on vague request: {resp_vague.conflicts}"
    print(f"[PASS] Step 2 Scenario 2 (Vague website): score={resp_vague.clarity_score.overall_score}")

    # Scenario 3: Large marketplace with a three-day deadline and $200 budget
    conflict_scope_req = "Large marketplace with a three-day deadline and $200 budget."
    resp_scope_conflict = asyncio.run(analyze_project_request(conflict_scope_req))
    conflict_titles = [c.title.lower() for c in resp_scope_conflict.conflicts]
    assert len(resp_scope_conflict.conflicts) >= 2, resp_scope_conflict.conflicts
    assert any("timeline" in t for t in conflict_titles), conflict_titles
    assert any("budget" in t for t in conflict_titles), conflict_titles
    for c in resp_scope_conflict.conflicts:
        assert c.severity == "High"
        assert len(c.supporting_evidence) >= 2
        for ev in c.supporting_evidence:
            assert _find_verbatim_evidence(conflict_scope_req, ev) is not None
    print(f"[PASS] Step 2 Scenario 3 (Marketplace 3-day/$200 conflicts): count={len(resp_scope_conflict.conflicts)}")

    # Scenario 4: Authentication with private dashboards but no login
    auth_conflict_req = "Authentication with private dashboards but no login."
    resp_auth = asyncio.run(analyze_project_request(auth_conflict_req))
    assert len(resp_auth.conflicts) >= 1, "Expected authentication/private dashboard conflict"
    assert resp_auth.conflicts[0].severity == "High"
    assert any("no login" in ev.lower() for ev in resp_auth.conflicts[0].supporting_evidence)
    print(f"[PASS] Step 2 Scenario 4 (Auth/dashboard/no-login conflict): {resp_auth.conflicts[0].title}")

    # Scenario 5: Search and filter functionality with category filtering
    search_req = "Search and filter functionality with category filtering."
    resp_search = asyncio.run(analyze_project_request(search_req))
    assert resp_search.conflicts == [], f"Unexpected false conflict: {resp_search.conflicts}"
    assert any(
        "search and filter" in c.name.lower() for c in resp_search.confirmed
    ), resp_search.confirmed
    assert len(resp_search.missing_dependencies) >= 1
    for dep in resp_search.missing_dependencies:
        assert dep.is_confirmed is False
        assert dep.evidence is not None and _find_verbatim_evidence(search_req, dep.evidence) is not None
    print(f"[PASS] Step 2 Scenario 5 (Search & category filtering): deps={len(resp_search.missing_dependencies)}")

    # Verify missing dependencies never appear inside confirmed or deliverables
    login_req = "Create a student management system with login, attendance tracking and a dashboard."
    resp_login = asyncio.run(analyze_project_request(login_req))
    dep_titles = {d.potential_dependency.lower() for d in resp_login.missing_dependencies}
    conf_titles = {c.name.lower() for c in resp_login.confirmed}
    assert dep_titles.isdisjoint(conf_titles)
    assert any("password recovery" in dt for dt in dep_titles)
    assert any("role-based" in dt for dt in dep_titles)
    print("[PASS] Step 2 Missing Dependencies remain advisory (is_confirmed=False)")


def test_step3_feasibility_analysis() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Small website with realistic timeline and budget
    small_req = (
        "Build a portfolio website for a photographer with an image gallery and contact form "
        "using React, budget $2,500, launch within 4 weeks."
    )
    resp_small = asyncio.run(analyze_project_request(small_req))
    f_small = resp_small.feasibility_analysis
    assert f_small is not None
    assert f_small.overall_risk == "Low", f_small
    assert f_small.timeline_risk.level == "Low"
    assert f_small.budget_risk.level == "Low"
    assert f_small.complexity_indicators.scope_tier == "Small"
    assert "not a guaranteed delivery commitment" in f_small.advisory_note.lower()
    print(f"[PASS] Step 3 Scenario 1 (Small realistic website): overall_risk={f_small.overall_risk}")

    # 2. Large marketplace with short deadline
    market_req = "Build a multi-vendor marketplace with payments and vendor dashboards within 3 days."
    resp_market = asyncio.run(analyze_project_request(market_req))
    f_market = resp_market.feasibility_analysis
    assert f_market is not None
    assert f_market.overall_risk == "High"
    assert f_market.timeline_risk.level == "High"
    assert f_market.complexity_indicators.scope_tier == "Large"
    assert len(f_market.risks) >= 2
    print(f"[PASS] Step 3 Scenario 2 (Large marketplace short deadline): overall_risk={f_market.overall_risk}, risks={len(f_market.risks)}")

    # 3. Complex AI application with missing technical details
    ai_req = "Build a complex AI application with chatbots, document search, and analytics."
    resp_ai = asyncio.run(analyze_project_request(ai_req))
    f_ai = resp_ai.feasibility_analysis
    assert f_ai is not None
    assert f_ai.overall_risk == "High"
    assert f_ai.technical_complexity_risk.level == "High"
    assert f_ai.complexity_indicators.scope_tier == "Large"
    assert any("ai" in r.title.lower() for r in f_ai.risks), f_ai.risks
    print(f"[PASS] Step 3 Scenario 3 (Complex AI missing tech): tech_risk={f_ai.technical_complexity_risk.level}")

    # 4. Project with no specified budget
    no_budget_req = "Create a booking website with contact form using React, launch within 4 weeks."
    resp_no_budget = asyncio.run(analyze_project_request(no_budget_req))
    f_nb = resp_no_budget.feasibility_analysis
    assert f_nb is not None
    assert f_nb.budget_risk.level in ("Medium", "High")
    assert any("budget" in r.title.lower() for r in f_nb.risks), f_nb.risks
    assert resp_no_budget.project_brief.constraints == ["To be confirmed."]
    print(f"[PASS] Step 3 Scenario 4 (No budget): budget_risk={f_nb.budget_risk.level}")

    # 5. Project with no specified timeline
    no_tl_req = "Create a booking website with contact form using React, budget $3,000."
    resp_no_tl = asyncio.run(analyze_project_request(no_tl_req))
    f_ntl = resp_no_tl.feasibility_analysis
    assert f_ntl is not None
    assert f_ntl.timeline_risk.level in ("Medium", "High")
    assert any("timeline" in r.title.lower() for r in f_ntl.risks), f_ntl.risks
    assert resp_no_tl.project_brief.timeline == "To be confirmed."
    print(f"[PASS] Step 3 Scenario 5 (No timeline): timeline_risk={f_ntl.timeline_risk.level}")


def test_step4_scope_creep_detection() -> None:
    os.environ["FORCE_FALLBACK"] = "true"
    import re as _re

    def _assert_no_invented_days_or_costs(resp) -> None:
        for ch in resp.changes:
            assert _find_verbatim_evidence(resp.follow_up_message, ch.evidence) is not None, (
                f"Evidence '{ch.evidence}' missing in follow-up"
            )
            assert not _re.search(r"\b\d+\s*(?:days?|weeks?|hours?)\b", ch.timeline_impact, _re.I), (
                f"Invented exact duration in timeline_impact: {ch.timeline_impact}"
            )
            assert not _re.search(r"[$₹€£]\s*\d", ch.budget_impact), (
                f"Invented exact cost in budget_impact: {ch.budget_impact}"
            )

    # 1. Original e-commerce website followed by an Android app request
    r1 = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Build a modern e-commerce website with payment functionality.",
                confirmed_scope=["E-commerce website", "Payment functionality"],
                follow_up_message="Can we also build an Android app for our customers?",
            )
        )
    )
    assert r1.scope_creep_detected is True
    assert r1.overall_creep_risk == "High"
    assert any(c.category == "New Platform" and "android" in c.description.lower() for c in r1.changes)
    assert all(c.included_in_original_scope is False for c in r1.changes)
    _assert_no_invented_days_or_costs(r1)
    print(f"[PASS] Step 4 Test 1 (Android app): risk={r1.overall_creep_risk}, changes={len(r1.changes)}")

    # 2. Original website followed by an AI chatbot request
    r2 = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Develop a portfolio website for a photographer with an image gallery and contact form.",
                confirmed_scope=["Portfolio website for a photographer", "Image gallery", "Contact form"],
                follow_up_message="Please also integrate an AI chatbot to answer client pricing questions.",
            )
        )
    )
    assert r2.scope_creep_detected is True
    assert any("chatbot" in c.description.lower() for c in r2.changes)
    _assert_no_invented_days_or_costs(r2)
    print(f"[PASS] Step 4 Test 2 (AI chatbot): changes={[c.description for c in r2.changes]}")

    # 3. Original project followed by a timeline reduction
    r3 = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Create a student management system with login, attendance tracking and a dashboard within 6 weeks.",
                confirmed_scope=["Student management system", "Login", "Attendance tracking", "Dashboard"],
                original_timeline="within 6 weeks",
                follow_up_message="Management needs us to reduce the timeline and finish within 5 days.",
            )
        )
    )
    assert r3.scope_creep_detected is True
    assert any(c.category == "Timeline Change" for c in r3.changes)
    assert r3.overall_creep_risk == "High"
    _assert_no_invented_days_or_costs(r3)
    print(f"[PASS] Step 4 Test 3 (Timeline reduction): changes={[c.description for c in r3.changes]}")

    # 4. Original project followed by additional payment integration
    r4 = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Create a student management system with login, attendance tracking and a dashboard.",
                confirmed_scope=["Student management system", "Login", "Attendance tracking", "Dashboard"],
                follow_up_message="We also need Stripe payment gateway integration for tuition fees.",
            )
        )
    )
    assert r4.scope_creep_detected is True
    assert any("payment" in c.description.lower() or "stripe" in c.description.lower() for c in r4.changes)
    _assert_no_invented_days_or_costs(r4)
    print(f"[PASS] Step 4 Test 4 (Additional payment integration): changes={[c.description for c in r4.changes]}")

    # 5. Follow-up message with no scope changes
    r5 = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Build a modern e-commerce website with payment functionality.",
                confirmed_scope=["E-commerce website", "Payment functionality"],
                follow_up_message="Thanks for the proposal! Looks good, please proceed as planned.",
            )
        )
    )
    assert r5.scope_creep_detected is False
    assert r5.overall_creep_risk == "None"
    assert r5.changes == []
    assert "no scope expansion was identified" in r5.summary.lower()
    print("[PASS] Step 4 Test 5 (No scope changes): explicitly reported none")

    # 6. Repeated message without duplicate change detection
    # 6a: Repeating original confirmed items yields zero new scope changes
    r6a = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Build a modern e-commerce website with payment functionality.",
                confirmed_scope=["E-commerce website", "Payment functionality"],
                follow_up_message="Just confirming we need the e-commerce website with payment functionality.",
            )
        )
    )
    assert r6a.scope_creep_detected is False and r6a.changes == [], r6a.changes

    # 6b: Repeating the same NEW requirement twice in follow-up produces only 1 entry
    r6b = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Build a portfolio website with contact form.",
                confirmed_scope=["Portfolio website", "Contact form"],
                follow_up_message="Please also add an Android app. Again, we definitely need the Android app.",
            )
        )
    )
    android_changes = [c for c in r6b.changes if "android" in c.description.lower()]
    assert len(android_changes) == 1, f"Expected 1 deduplicated Android change, got {android_changes}"
    print("[PASS] Step 4 Test 6 (Repeated message deduplication): verified")


def test_phase8_acceptance_recommendation() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Ready to Accept: Clear, aligned scope, budget, and timeline
    ready_req = (
        "Build an e-commerce website for ceramic artists using React and Stripe "
        "with product catalog, shopping cart, and order confirmation emails, "
        "budget $6,000, launch by May 15, 2026."
    )
    resp_ready = asyncio.run(analyze_project_request(ready_req))
    acc_ready = resp_ready.acceptance_recommendation
    assert acc_ready is not None
    assert acc_ready.decision == "Ready to Accept", acc_ready
    assert acc_ready.conflict_count == 0
    assert len(acc_ready.top_risks) <= 3
    assert len(acc_ready.actionable_solutions) >= 1
    print(f"[PASS] Phase 8 Ready to Accept: decision={acc_ready.decision}, top_risks={len(acc_ready.top_risks)}")

    # 2. Clarify First: Concrete request missing timeline/budget without severe contradictions
    clarify_req = "Create a student management system with login, attendance tracking and a dashboard."
    resp_clarify = asyncio.run(analyze_project_request(clarify_req))
    acc_clarify = resp_clarify.acceptance_recommendation
    assert acc_clarify is not None
    assert acc_clarify.decision == "Clarify First", acc_clarify
    assert 1 <= len(acc_clarify.top_risks) <= 3
    assert len(acc_clarify.actionable_solutions) >= 1
    assert resp_clarify.project_brief.timeline == "To be confirmed."
    print(f"[PASS] Phase 8 Clarify First: decision={acc_clarify.decision}, top_risks={len(acc_clarify.top_risks)}")

    # 3. High Risk: Marketplace with 3-day deadline and $200 budget
    high_req = "Large marketplace with a three-day deadline and $200 budget."
    resp_high = asyncio.run(analyze_project_request(high_req))
    acc_high = resp_high.acceptance_recommendation
    assert acc_high is not None
    assert acc_high.decision == "High Risk", acc_high
    assert acc_high.conflict_count >= 2
    assert len(acc_high.top_risks) == 3, f"Expected top 3 risks, got {len(acc_high.top_risks)}"
    assert all(r.actionable_solution for r in acc_high.top_risks)
    # Verify evidence on top risks actually exists in original request
    for r in acc_high.top_risks:
        for ev in r.supporting_evidence:
            assert _find_verbatim_evidence(high_req, ev) is not None
    print(f"[PASS] Phase 8 High Risk: decision={acc_high.decision}, top_risks={[r.title for r in acc_high.top_risks]}")


def test_phase9_negotiation_assistant() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Unclear requirements scenario (preserves evidence & never invents price/date)
    req_unclear = "Build a modern e-commerce website with payment functionality. Complete it ASAP."
    analysis_1 = asyncio.run(analyze_project_request(req_unclear))
    neg_unclear = asyncio.run(
        generate_negotiation_message(
            NegotiationRequest(
                original_request=req_unclear,
                scenario="unclear_requirements",
                tone="collaborative",
                confirmed_scope=[c.name for c in analysis_1.confirmed],
                unclear_items=[
                    NegotiationEvidenceInput(name=u.name, evidence=u.evidence, explanation=u.explanation)
                    for u in analysis_1.unclear
                ],
                missing_items=[m.name for m in analysis_1.missing],
                clarification_questions=[q.question for q in analysis_1.clarification_questions],
                original_timeline=analysis_1.project_brief.timeline,
                original_budget="To be confirmed.",
            )
        )
    )
    assert neg_unclear.draft.scenario == "unclear_requirements"
    assert "modern" in neg_unclear.draft.evidence_used
    assert "ASAP" in neg_unclear.draft.evidence_used
    assert "$" not in neg_unclear.draft.message
    assert "To be confirmed" in neg_unclear.draft.message or "confirm" in neg_unclear.draft.message.lower()
    print(f"[PASS] Phase 9 unclear_requirements draft verified (evidence={neg_unclear.draft.evidence_used})")

    # 2. Added scope scenario using Scope Creep evidence
    follow_up_add = "Can we also build an Android app and AI chatbot?"
    scope_report = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request=req_unclear,
                confirmed_scope=["E-commerce website", "Payment functionality"],
                follow_up_message=follow_up_add,
            )
        )
    )
    neg_added = asyncio.run(
        generate_negotiation_message(
            NegotiationRequest(
                original_request=req_unclear,
                scenario="added_scope",
                tone="firm",
                confirmed_scope=["E-commerce website", "Payment functionality"],
                scope_changes=[
                    NegotiationScopeChangeInput(
                        description=c.description,
                        category=c.category,
                        severity=c.severity,
                        evidence=c.evidence,
                        timeline_impact=c.timeline_impact,
                        budget_impact=c.budget_impact,
                    )
                    for c in scope_report.changes
                ],
                follow_up_message=follow_up_add,
            )
        )
    )
    assert neg_added.draft.scenario == "added_scope"
    assert neg_added.draft.tone == "firm"
    assert any("Android" in ev for ev in neg_added.draft.evidence_used)
    assert "$" not in neg_added.draft.message
    print(f"[PASS] Phase 9 added_scope draft verified (evidence={neg_added.draft.evidence_used})")

    # 3. Reduced deadline scenario + auto recommendation check
    follow_up_deadline = "We need to reduce the timeline and complete everything within 5 days."
    scope_deadline = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request=req_unclear,
                confirmed_scope=["E-commerce website", "Payment functionality"],
                follow_up_message=follow_up_deadline,
            )
        )
    )
    neg_deadline = asyncio.run(
        generate_negotiation_message(
            NegotiationRequest(
                original_request=req_unclear,
                scenario="auto",
                tone="executive",
                confirmed_scope=["E-commerce website", "Payment functionality"],
                scope_changes=[
                    NegotiationScopeChangeInput(
                        description=c.description,
                        category=c.category,
                        severity=c.severity,
                        evidence=c.evidence,
                        timeline_impact=c.timeline_impact,
                        budget_impact=c.budget_impact,
                    )
                    for c in scope_deadline.changes
                ],
                follow_up_message=follow_up_deadline,
            )
        )
    )
    assert neg_deadline.recommended_scenario == "reduced_deadline"
    assert neg_deadline.draft.scenario == "reduced_deadline"
    assert neg_deadline.draft.tone == "executive"
    assert "within 5 days" in neg_deadline.draft.message
    print("[PASS] Phase 9 reduced_deadline & auto recommendation verified")

    # 4. Additional work scenario
    neg_work = asyncio.run(
        generate_negotiation_message(
            NegotiationRequest(
                original_request="Develop a portfolio website for a photographer with an image gallery and contact form.",
                scenario="additional_work",
                tone="collaborative",
                confirmed_scope=["Portfolio website for a photographer", "Image gallery", "Contact form"],
                missing_items=["SEO Optimization", "Ongoing Maintenance"],
                clarification_questions=["Do you need ongoing monthly updates after launch?"],
            )
        )
    )
    assert neg_work.draft.scenario == "additional_work"
    assert "$" not in neg_work.draft.message
    print("[PASS] Phase 9 additional_work draft verified")

    # 5. Anti-fabrication sanitizer catches invented currency/timelines from raw LLM output
    sanitized = sanitize_negotiation_response(
        raw_data={
            "subject": "Scope Change Quote: $4,500",
            "message": "We will finish this in 14 days for $4,500.",
            "key_points": ["Price quote"],
            "evidence_used": ["ASAP"],
            "questions_included": [],
        },
        request=NegotiationRequest(
            original_request=req_unclear,
            scenario="added_scope",
            confirmed_scope=["E-commerce website"],
        ),
        analysis_mode="llm",
        provider_info="Test Mock LLM",
        evidence_finder=_find_verbatim_evidence,
    )
    assert sanitized.analysis_mode == "rule_based_fallback"
    assert "$4,500" not in sanitized.draft.message
    assert "14 days" not in sanitized.draft.message
    print("[PASS] Phase 9 anti-fabrication sanitizer blocked ungrounded pricing and dates")


def test_phase10_connected_projects_store() -> None:
    import tempfile

    os.environ["FORCE_FALLBACK"] = "true"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_store = Path(tmpdir) / "test_projects.json"
        prev_env = os.environ.get("BRIEFREADY_PROJECTS_FILE")
        os.environ["BRIEFREADY_PROJECTS_FILE"] = str(tmp_store)
        try:
            req_text = "Build a modern e-commerce website with payment functionality. Complete it ASAP."
            analysis = asyncio.run(analyze_project_request(req_text))

            created = create_connected_project(
                original_request=req_text,
                analysis=analysis,
                client_name="Acme Studio",
                submitted_by="Client",
            )
            assert created.project_code.startswith("BR-")
            assert created.client_name == "Acme Studio"
            assert created.status == "Awaiting Client Clarification"
            assert created.original_request == req_text
            assert len(created.answers) == 0

            # Submit client answer for first question
            first_q = created.analysis.clarification_questions[0]
            updated = submit_connected_answers(
                created.project_code,
                submissions=[{"question_id": first_q.id, "answer": "Stripe and UPI"}],
                responder="Client",
            )
            assert updated is not None
            assert updated.status == "Client Clarifications Received"
            assert updated.answers[first_q.id].answer == "Stripe and UPI"
            assert updated.answers[first_q.id].answered_by == "Client"
            assert updated.original_request == req_text

            # List and fetch verify persistence
            summaries = list_connected_projects()
            assert len(summaries) == 1
            assert summaries[0].project_code == created.project_code
            assert summaries[0].answered_count == 1
            fetched = get_connected_project(created.project_code)
            assert fetched is not None
            assert fetched.answers[first_q.id].answer == "Stripe and UPI"
            print(
                f"[PASS] Phase 10 connected project store verified (code={created.project_code}, "
                f"answered=1/{len(created.analysis.clarification_questions)})"
            )
        finally:
            if prev_env is None:
                os.environ.pop("BRIEFREADY_PROJECTS_FILE", None)
            else:
                os.environ["BRIEFREADY_PROJECTS_FILE"] = prev_env


def _build_minimal_docx_bytes(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    import io
    from docx import Document as DocxDocument

    buf = io.BytesIO()
    doc = DocxDocument()
    for p in paragraphs:
        doc.add_paragraph(p)
    if table_rows:
        tbl = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                tbl.cell(r_idx, c_idx).text = val
    doc.save(buf)
    return buf.getvalue()


def _build_minimal_pdf_bytes(text_line: str) -> bytes:
    safe_txt = text_line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT\n/F1 12 Tf\n72 720 Td\n({safe_txt}) Tj\nET\n".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def test_phase11_document_extraction_and_analysis() -> None:
    import tempfile

    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Valid TXT extraction
    txt_bytes = b"Build a student management system with login and attendance tracking."
    txt_doc = extract_document_from_bytes(
        filename="client_notes.txt",
        content_type="text/plain",
        data=txt_bytes,
        doc_id="doc-txt-1",
    )
    assert txt_doc.file_type == "txt"
    assert "student management system" in txt_doc.extracted_text

    # 2. Valid DOCX extraction (paragraphs + table)
    docx_bytes = _build_minimal_docx_bytes(
        ["Build an e-commerce website with Stripe payment functionality."],
        table_rows=[["Budget", "$5,000"], ["Launch", "May 20, 2026"]],
    )
    docx_doc = extract_document_from_bytes(
        filename="scope.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        data=docx_bytes,
        doc_id="doc-docx-1",
    )
    assert docx_doc.file_type == "docx"
    assert "Stripe" in docx_doc.extracted_text
    assert "$5,000" in docx_doc.extracted_text

    # 3. Valid PDF extraction
    pdf_bytes = _build_minimal_pdf_bytes(
        "Develop a portfolio website for a photographer with an image gallery."
    )
    pdf_doc = extract_document_from_bytes(
        filename="brief.pdf",
        content_type="application/pdf",
        data=pdf_bytes,
        doc_id="doc-pdf-1",
    )
    assert pdf_doc.file_type == "pdf"
    assert pdf_doc.page_count == 1
    assert "image gallery" in pdf_doc.extracted_text.lower()

    # 4. Security & error validations
    for bad_name, bad_mime, bad_bytes, expected_code in [
        ("virus.exe", "application/octet-stream", b"MZ", 400),
        ("fake.pdf", "application/pdf", b"not a pdf header", 400),
        ("broken.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"not a zip", 400),
        ("binary.txt", "text/plain", b"hello\x00world", 400),
        ("empty.txt", "text/plain", b"", 422),
        ("huge.txt", "text/plain", b"a" * (5 * 1024 * 1024 + 10), 413),
    ]:
        try:
            extract_document_from_bytes(
                filename=bad_name,
                content_type=bad_mime,
                data=bad_bytes,
                doc_id="doc-bad",
            )
            raise AssertionError(f"Expected validation failure for {bad_name}")
        except DocumentExtractionError as exc:
            assert exc.status_code == expected_code, f"{bad_name}: expected {expected_code}, got {exc.status_code}"

    # 5. Combined analysis preserves manual vs document provenance
    manual_note = "Make it modern and complete it ASAP."
    combined_resp = asyncio.run(analyze_project_request(manual_note, documents=[docx_doc]))
    assert combined_resp.manual_request == manual_note
    assert len(combined_resp.uploaded_documents) == 1
    assert combined_resp.uploaded_documents[0].filename == "scope.docx"
    confirmed_names = {c.name.lower() for c in combined_resp.confirmed}
    assert "it modern" not in confirmed_names, f"Pronoun/vague phrase leaked into confirmed: {confirmed_names}"
    assert "2026" not in confirmed_names, f"Year leaked into confirmed: {confirmed_names}"
    assert any(
        c.source_type == "document" and c.source_document == "scope.docx"
        for c in combined_resp.confirmed
    )
    assert any(
        u.source_type == "manual" and u.evidence == "ASAP"
        for u in combined_resp.unclear
    )
    assert any(
        u.source_type == "manual" and u.evidence == "modern"
        for u in combined_resp.unclear
    )
    assert combined_resp.clarity_score is not None
    assert combined_resp.feasibility_analysis is not None
    assert combined_resp.acceptance_recommendation is not None

    # 6. Document-only analysis (no manual text typed)
    doc_only_resp = asyncio.run(analyze_project_request("", documents=[pdf_doc]))
    assert doc_only_resp.manual_request == ""
    assert len(doc_only_resp.confirmed) >= 2
    assert all(c.source_type == "document" for c in doc_only_resp.confirmed)

    # 7. Connected project store preserves uploaded documents on reopen
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_store = Path(tmpdir) / "phase11_projects.json"
        prev_env = os.environ.get("BRIEFREADY_PROJECTS_FILE")
        os.environ["BRIEFREADY_PROJECTS_FILE"] = str(tmp_store)
        try:
            created = create_connected_project(
                original_request=combined_resp.original_request,
                analysis=combined_resp,
                manual_request=manual_note,
                uploaded_documents=[docx_doc],
                client_name="Doc Studio",
                submitted_by="Client",
            )
            reopened = get_connected_project(created.project_code)
            assert reopened is not None
            assert reopened.manual_request == manual_note
            assert len(reopened.uploaded_documents) == 1
            assert reopened.uploaded_documents[0].filename == "scope.docx"
            assert "$5,000" in reopened.uploaded_documents[0].extracted_text
            summaries = list_connected_projects()
            assert summaries[0].document_count == 1
        finally:
            if prev_env is None:
                os.environ.pop("BRIEFREADY_PROJECTS_FILE", None)
            else:
                os.environ["BRIEFREADY_PROJECTS_FILE"] = prev_env

    print("[PASS] Phase 11 PDF/DOCX/TXT extraction, validation, provenance, and persistence verified")


def test_clarification_sync_and_brief_reconciliation() -> None:
    import tempfile

    os.environ["FORCE_FALLBACK"] = "true"
    req_text = "Build a portfolio website for a photographer with an image gallery and contact form."
    baseline = asyncio.run(analyze_project_request(req_text))
    base_confirmed = len(baseline.confirmed)
    base_missing = len(baseline.missing)
    base_score = baseline.clarity_score.overall_score
    assert baseline.project_brief.timeline == "To be confirmed."
    assert baseline.project_brief.constraints == ["To be confirmed."]
    assert baseline.project_brief.technical_requirements == ["To be confirmed."]
    assert baseline.project_brief.responsibilities == ["To be confirmed."]

    # Non-committal answer ("TBD" / "Not sure yet") must NOT convert into confirmed fact
    first_q = baseline.clarification_questions[0]
    tbd_reconciled = reconcile_analysis_with_answers(
        baseline,
        [{"question_id": first_q.id, "answer": "TBD"}],
    )
    assert len(tbd_reconciled.confirmed) == base_confirmed
    assert len(tbd_reconciled.missing) == base_missing
    assert tbd_reconciled.clarity_score.overall_score == base_score

    # Answer all 8 clarification questions with concrete client details
    answer_by_topic = {
        "Exact Delivery Date & Milestones": "Launch by August 20, 2026 (design review August 5)",
        "Budget Range & Engagement Model": "$3,500 fixed budget",
        "Page Count & Sitemap Structure": "5 pages: Home, Portfolio Gallery, About, Pricing, Contact",
        "Media Volume, Categories & Content Ownership": "40 curated high-res photos across 4 albums with client upload access",
        "Form Fields & Submission Routing": "Name, Email, Event Date, Message sent to studio@photo.example",
        "Technical Stack, Hosting & Domain Setup": "Next.js on Vercel with custom domain studio.example",
        "Brand Assets & Design References": "Minimal editorial palette (#10172A, #FFFFFF) using client logo",
        "Content & Asset Responsibilities": "Client will provide edited photos and copywriting; developer handles hosting setup",
    }

    submissions = [
        {
            "question_id": q.id,
            "answer": answer_by_topic.get(q.related_to, f"Confirmed detail for {q.related_to}"),
        }
        for q in baseline.clarification_questions
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_store = Path(tmpdir) / "sync_fix_projects.json"
        prev_env = os.environ.get("BRIEFREADY_PROJECTS_FILE")
        os.environ["BRIEFREADY_PROJECTS_FILE"] = str(tmp_store)
        try:
            created = create_connected_project(
                original_request=req_text,
                analysis=baseline,
                client_name="Lens Studio",
                submitted_by="Client",
            )
            updated = submit_connected_answers(
                created.project_code,
                submissions=submissions,
                responder="Client",
            )
            assert updated is not None
            assert updated.status == "All Questions Answered"

            # 1. Original request preserved untouched
            assert updated.original_request == req_text
            assert updated.baseline_analysis is not None
            assert len(updated.baseline_analysis.missing) == base_missing

            # 2. Dashboard counts and clarity score recalculated consistently
            synced = updated.analysis
            assert len(synced.missing) == 0, f"Expected 0 missing, got {[m.name for m in synced.missing]}"
            assert len(synced.confirmed) > base_confirmed
            assert any(c.source_type == "clarification" for c in synced.confirmed)
            assert synced.clarity_score.overall_score > base_score, (
                f"Expected score > {base_score}, got {synced.clarity_score.overall_score}"
            )
            assert synced.feasibility_analysis.budget_risk.level == "Low"
            assert synced.feasibility_analysis.timeline_risk.level == "Low"
            assert synced.acceptance_recommendation.decision == "Ready to Accept"

            # 3. Project Brief updated across timeline, budget/constraints, tech, design, responsibilities, deliverables
            brief = synced.project_brief
            assert "August 20, 2026" in brief.timeline
            assert any("$3,500" in c for c in brief.constraints)
            assert any("Next.js" in t for t in brief.technical_requirements)
            assert any("Minimal editorial" in f for f in brief.confirmed_features)
            assert any("Client will provide edited photos" in r for r in brief.responsibilities)
            assert any("Page Count & Sitemap Structure" in d for d in brief.deliverables)

            # 4. Reopening project preserves all reconciled updates
            reopened = get_connected_project(created.project_code)
            assert reopened is not None
            assert reopened.analysis.clarity_score.overall_score == synced.clarity_score.overall_score
            assert len(reopened.analysis.missing) == 0
            assert "August 20, 2026" in reopened.analysis.project_brief.timeline

            print(
                f"[PASS] Clarification sync verified: confirmed {base_confirmed}->{len(synced.confirmed)}, "
                f"missing {base_missing}->{len(synced.missing)}, "
                f"clarity {base_score}->{synced.clarity_score.overall_score}"
            )
        finally:
            if prev_env is None:
                os.environ.pop("BRIEFREADY_PROJECTS_FILE", None)
            else:
                os.environ["BRIEFREADY_PROJECTS_FILE"] = prev_env


def test_improved_project_brief_extraction() -> None:
    rich_prompt = (
        "Build a B2B SaaS onboarding portal with React and PostgreSQL. "
        "The objective is to reduce manual customer setup time. "
        "Clients can upload onboarding documents and track approval status. "
        "Deliverables: responsive web portal, admin dashboard, and deployment guide. "
        "Must comply with GDPR, stay under a $8,000 budget, and support up to 500 users. "
        "Launch by September 10, 2026. "
        "High priority: role-based access control. Phase 2: analytics exports."
    )
    resp = asyncio.run(analyze_project_request(rich_prompt))
    brief = resp.project_brief

    assert any("reduce manual customer setup time" in obj.lower() for obj in brief.project_objectives)
    assert len(brief.functional_requirements) >= 2
    assert brief.functional_requirements == brief.confirmed_features
    assert any("upload onboarding documents" in req.lower() or "role-based access control" in req.lower() for req in brief.functional_requirements)
    assert any("deployment guide" in d.lower() or "admin dashboard" in d.lower() for d in brief.deliverables)
    assert any("gdpr" in c.lower() for c in brief.constraints)
    assert any("8,000" in c for c in brief.constraints)
    assert any("500 users" in c.lower() for c in brief.constraints)
    assert any("High Priority / Phase 1" in p for p in brief.priorities)
    assert any("Secondary / Phase 2" in p for p in brief.priorities)
    assert "September 10, 2026" in brief.timeline

    # Verify vague/unprioritized prompt never invents priorities
    plain_prompt = "Create a student management system with login, attendance tracking and a dashboard."
    resp_plain = asyncio.run(analyze_project_request(plain_prompt))
    assert resp_plain.project_brief.priorities == ["To be confirmed."]
    assert resp_plain.project_brief.functional_requirements == resp_plain.project_brief.confirmed_features

    # Verify ASAP urgency triggers factual non-inventive priority note
    asap_prompt = "Build a modern e-commerce website with payment functionality. Complete it ASAP."
    resp_asap = asyncio.run(analyze_project_request(asap_prompt))
    assert any("ASAP" in p and "to be confirmed" in p.lower() for p in resp_asap.project_brief.priorities)

    # Verify LLM payload sanitization syncs functional_requirements, confirmed_features, and priorities
    mock_payload = {
        "confirmed": [
            {"id": "c1", "name": "Web Portal", "status": "Confirmed", "explanation": "Stated", "evidence": "web portal"}
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {
            "project_overview": "Build a web portal.",
            "project_objectives": ["Streamline customer onboarding"],
            "functional_requirements": ["User login", "Document upload"],
            "deliverables": ["Web portal"],
            "technical_requirements": ["React"],
            "constraints": ["GDPR compliance"],
            "priorities": ["High Priority: User login"],
            "timeline": "September 10, 2026",
            "responsibilities": ["To be confirmed."],
        },
        "deliverables": [{"id": "d1", "title": "Web portal", "completed": False}],
        "clarification_questions": [],
    }
    validated = _sanitize_and_validate_payload(
        mock_payload,
        "Build a web portal with React, GDPR compliance, User login and Document upload by September 10, 2026.",
        "llm",
        "gemini-2.5-flash",
    )
    assert validated.project_brief.functional_requirements == ["User login", "Document upload"]
    assert validated.project_brief.confirmed_features == ["User login", "Document upload"]
    assert validated.project_brief.priorities == ["High Priority: User login"]

    print("[PASS] Improved structured project brief extraction & LLM sanitization verified")


def test_four_pillar_detection_accuracy_and_metadata() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Missing project requirements (API specs, privacy/compliance, notification channels, target audience)
    missing_req = (
        "Build a healthcare clinic workflow with patient reminders, "
        "appointment webhooks, and third-party API sync."
    )
    resp_miss = asyncio.run(analyze_project_request(missing_req))
    miss_names = {m.name for m in resp_miss.missing}
    assert "Third-Party API & Integration Specifications" in miss_names, miss_names
    assert "Security, Privacy & Compliance Requirements" in miss_names, miss_names
    assert "Notification Channels & Trigger Rules" in miss_names, miss_names
    for item in resp_miss.missing:
        assert item.severity in ("High", "Medium", "Low"), item
        assert item.explanation and len(item.explanation) >= 10
        assert item.suggested_action and len(item.suggested_action) >= 10

    no_aud_req = "Build a metrics portal with reporting charts."
    resp_aud = asyncio.run(analyze_project_request(no_aud_req))
    assert any(m.name == "Target Audience & User Personas" for m in resp_aud.missing), resp_aud.missing

    # 2. Unclear or ambiguous client expectations (budget wording, volume, open timeline, AI buzzwords)
    unclear_req = (
        "Build an AI-powered booking portal with many pages and a user-friendly dashboard. "
        "Keep it affordable with a flexible timeline."
    )
    resp_unc = asyncio.run(analyze_project_request(unclear_req))
    unc_names = {u.name for u in resp_unc.unclear}
    assert "Unscoped smart/AI capability claim" in unc_names, unc_names
    assert "Unquantified scope volume" in unc_names, unc_names
    assert "Ambiguous budget expectation" in unc_names, unc_names
    assert "Open-ended timeline expectation" in unc_names, unc_names
    for u in resp_unc.unclear:
        assert u.severity in ("High", "Medium", "Low"), u
        assert u.explanation and len(u.explanation) >= 10
        assert u.suggested_action and len(u.suggested_action) >= 10
        assert _find_verbatim_evidence(unclear_req, u.evidence) is not None

    # 3. Conflicting requirements (platform exclusive, guest-only vs subscriptions, no-third-party vs Stripe, dual timelines)
    conflict_req = (
        "Build a web-only portal that also includes a native iOS app. "
        "Must allow anonymous only checkout with recurring billing subscriptions, "
        "and follow a no third-party APIs policy while integrating Stripe. "
        "Launch within 3 days, or flexible timeline."
    )
    resp_conf = asyncio.run(analyze_project_request(conflict_req))
    c_titles = {c.title for c in resp_conf.conflicts}
    assert "Web/Desktop-Only Constraint vs. Mobile App Deliverable" in c_titles, c_titles
    assert "Guest-Only Access vs. Account-Dependent Features" in c_titles, c_titles
    assert "No-Third-Party Policy vs. External Service Integrations" in c_titles, c_titles
    assert "Contradictory Timeline Instructions" in c_titles, c_titles
    for c in resp_conf.conflicts:
        assert c.severity in ("High", "Medium", "Low"), c
        assert c.explanation and len(c.explanation) >= 10
        assert c.suggested_action and len(c.suggested_action) >= 10
        assert len(c.supporting_evidence) >= 2

    # 4. Potential scope creep when new requests go beyond agreed scope
    sc_req = ScopeCheckRequest(
        original_request="Build a photography portfolio website with an image gallery and contact form.",
        confirmed_scope=["Photography portfolio website", "Image gallery", "Contact form"],
        original_timeline="4 weeks",
        original_budget="$2,500",
        follow_up_message=(
            "One more thing: please add appointment scheduling, a blog section, "
            "and customer reviews and ratings."
        ),
    )
    resp_sc = asyncio.run(analyze_scope_creep(sc_req))
    assert resp_sc.scope_creep_detected is True
    assert resp_sc.overall_creep_risk in ("Medium", "High")
    assert len(resp_sc.changes) >= 3, resp_sc.changes
    for ch in resp_sc.changes:
        assert ch.severity in ("High", "Medium", "Low")
        assert ch.explanation and len(ch.explanation) >= 10
        assert ch.recommended_action and ch.suggested_action == ch.recommended_action
        assert _find_verbatim_evidence(sc_req.follow_up_message, ch.evidence) is not None

    # Confirm LLM output without severity/suggested_action is enriched cleanly
    llm_raw = {
        "confirmed": [
            {"id": "c1", "name": "Website", "status": "Confirmed", "explanation": "Stated.", "evidence": "website"}
        ],
        "unclear": [
            {"id": "u1", "name": "Vague style", "status": "Unclear", "explanation": "Subjective.", "evidence": "modern", "category": "Design"}
        ],
        "missing": [
            {"id": "m1", "name": "Budget Range", "status": "Missing", "explanation": "Not given.", "evidence": None, "category": "Budget"}
        ],
        "project_brief": {"project_overview": "Build a modern website."},
        "deliverables": [{"id": "d1", "title": "Website", "completed": False, "evidence": "website"}],
        "clarification_questions": [
            {"id": "q1", "question": "What budget range is approved?", "priority": "High", "related_to": "Budget Range", "reason": "Scoping."}
        ],
    }
    sanitized = _sanitize_and_validate_payload(llm_raw, "Build a modern website.", "llm", "gemini-2.5-flash")
    assert sanitized.unclear[0].severity == "Medium"
    assert sanitized.unclear[0].suggested_action
    assert sanitized.missing[0].severity == "High"
    assert "What budget range is approved?" in (sanitized.missing[0].suggested_action or "")

    print("[PASS] Four-pillar detection accuracy & severity/suggested_action contracts verified")


def test_question_relevance_deduplication_and_reconcile_preservation() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Duplicate questions & unanswered duplicates for already-answered topics are prevented,
    #    while uncovered unclear/missing findings receive relevant generated questions.
    raw_llm_with_dups = {
        "confirmed": [
            {"id": "c1", "name": "Booking portal", "status": "Confirmed", "explanation": "Stated.", "evidence": "booking portal"}
        ],
        "unclear": [
            {
                "id": "u1",
                "name": "Vague style ('modern')",
                "status": "Unclear",
                "explanation": "Subjective visual term.",
                "evidence": "modern",
                "category": "Design",
                "severity": "Medium",
                "suggested_action": "Share 2-3 reference websites that reflect the style.",
            }
        ],
        "missing": [
            {
                "id": "m1",
                "name": "Budget Range",
                "status": "Missing",
                "explanation": "Not given.",
                "evidence": None,
                "category": "Budget",
                "severity": "High",
                "suggested_action": "Confirm target budget range?",
            },
            {
                "id": "m2",
                "name": "Timeline & Milestones",
                "status": "Missing",
                "explanation": "No target date.",
                "evidence": None,
                "category": "Timeline",
                "severity": "High",
            },
        ],
        "project_brief": {"project_overview": "Build a modern booking portal."},
        "deliverables": [{"id": "d1", "title": "Booking portal", "completed": False, "evidence": "booking portal"}],
        "clarification_questions": [
            {
                "id": "q-dup-1",
                "question": "What is your target budget range?",
                "priority": "High",
                "related_to": "Budget Range",
                "reason": "Scoping.",
                "answer": "$5,000 fixed budget",
                "status": "Answered",
            },
            {
                "id": "q-dup-2",
                "question": "What is your target budget range?!",
                "priority": "Medium",
                "related_to": "Budget Range",
                "reason": "Duplicate text.",
            },
            {
                "id": "q-dup-3",
                "question": "Can you share your budget ceiling?",
                "priority": "Medium",
                "related_to": "Budget Range",
                "reason": "Already answered topic.",
            },
        ],
    }

    cleaned = _sanitize_and_validate_payload(
        raw_llm_with_dups,
        "Build a modern booking portal.",
        "llm",
        "gemini-2.5-flash",
    )
    budget_qs = [q for q in cleaned.clarification_questions if q.related_to == "Budget Range"]
    assert len(budget_qs) == 1, f"Expected 1 deduplicated budget question, got {budget_qs}"
    assert budget_qs[0].id == "q-dup-1"
    topics = {q.related_to for q in cleaned.clarification_questions}
    assert "Vague style ('modern')" in topics
    assert "Timeline & Milestones" in topics

    # 2. Rule-based questions never contain duplicate wording or duplicate related_to topics
    sample_prompt = "Build a modern, sleek e-commerce website with payment functionality and login. Complete it ASAP."
    resp_rb = asyncio.run(analyze_project_request(sample_prompt))
    norm_qs = [q.question.lower().strip() for q in resp_rb.clarification_questions]
    assert len(norm_qs) == len(set(norm_qs)), "Duplicate question wording detected"
    norm_topics = [q.related_to.lower().strip() for q in resp_rb.clarification_questions]
    assert len(norm_topics) == len(set(norm_topics)), "Duplicate related_to topics detected"

    # 3. Reconcile preserves answered questions and suppresses duplicate pending copies
    first_q = resp_rb.clarification_questions[0]
    dup_baseline = resp_rb.model_copy(deep=True)
    dup_baseline.clarification_questions.append(
        first_q.model_copy(update={"id": "q-extra-dup"})
    )
    reconciled = reconcile_analysis_with_answers(
        dup_baseline,
        [{"question_id": first_q.id, "answer": "Launch by October 1, 2026"}],
    )
    kept_matching = [
        q for q in reconciled.clarification_questions if q.question == first_q.question
    ]
    assert len(kept_matching) == 1 and kept_matching[0].id == first_q.id

    print("[PASS] Question relevance, duplicate prevention, and answered-question filtering verified")


def run_all_tests() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    for idx, prompt in enumerate(TEST_CASES, start=1):
        resp = asyncio.run(analyze_project_request(prompt))
        _verify_response_invariants(prompt, resp)
        print(
            f"[PASS] Test {idx}: confirmed={len(resp.confirmed)}, "
            f"unclear={len(resp.unclear)}, missing={len(resp.missing)}, "
            f"deliverables={len(resp.deliverables)}, questions={len(resp.clarification_questions)}"
        )

    # Verify empty submission is rejected by Pydantic
    try:
        AnalyzeRequest(project_request="   ")
        raise AssertionError("Empty request should have failed validation")
    except ValueError:
        print("[PASS] Empty request validation rejected cleanly")

    # Verify custom request with explicit timeline, budget, and tech
    custom = (
        "Build a custom SaaS billing portal with React and PostgreSQL, "
        "budget $5,000, launch by March 15, 2026. Make it sleek."
    )
    resp_custom = asyncio.run(analyze_project_request(custom))
    assert any("React" in item.name for item in resp_custom.confirmed)
    assert any("PostgreSQL" in item.name for item in resp_custom.confirmed)
    assert any("sleek" in (item.evidence or "").lower() for item in resp_custom.unclear)
    assert resp_custom.project_brief.timeline != "To be confirmed."
    assert resp_custom.project_brief.constraints != ["To be confirmed."]
    print("[PASS] Custom request with tech, budget, timeline, and vague term parsed accurately")

    test_multi_clause_and_parsing_fixes()
    test_llm_retry_and_fallback()
    test_rate_limiter_unit()
    test_step2_smart_intelligence_scenarios()
    test_step3_feasibility_analysis()
    test_step4_scope_creep_detection()
    test_phase8_acceptance_recommendation()
    test_phase9_negotiation_assistant()
    test_phase10_connected_projects_store()
    test_phase11_document_extraction_and_analysis()
    test_clarification_sync_and_brief_reconciliation()
    test_improved_project_brief_extraction()
    test_four_pillar_detection_accuracy_and_metadata()
    test_question_relevance_deduplication_and_reconcile_preservation()


if __name__ == "__main__":
    run_all_tests()
