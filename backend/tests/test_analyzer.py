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
    CreatorSyncProjectRequest,
    NegotiationEvidenceInput,
    NegotiationRequest,
    NegotiationScopeChangeInput,
    ScopeCheckRequest,
    UploadedDocumentPayload,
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


def test_document_extraction_reliability_regressions() -> None:
    import io
    from docx import Document as DocxDocument
    from fastapi.testclient import TestClient
    from lxml import etree
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import DependencyError as PdfDependencyError
    from app import documents as docs_mod
    from app import main as main_mod

    # 1. AES-encrypted PDF (owner-only empty user password) extracts text cleanly with pypdf[crypto]
    base_pdf = _build_minimal_pdf_bytes("Build an analytics SaaS portal with Stripe checkout.")
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(base_pdf)))
    writer.encrypt("", "owner-lock-2026", algorithm="AES-128")
    aes_owner_buf = io.BytesIO()
    writer.write(aes_owner_buf)
    aes_doc = extract_document_from_bytes(
        filename="aes_owner_only.pdf",
        content_type="application/pdf",
        data=aes_owner_buf.getvalue(),
        doc_id="doc-aes-1",
    )
    assert "analytics SaaS portal" in aes_doc.extracted_text

    # 2. User-password-protected AES PDF raises clear 422 error
    writer_locked = PdfWriter()
    writer_locked.append(PdfReader(io.BytesIO(base_pdf)))
    writer_locked.encrypt("client-secret", "owner-lock-2026", algorithm="AES-128")
    aes_locked_buf = io.BytesIO()
    writer_locked.write(aes_locked_buf)
    try:
        extract_document_from_bytes(
            filename="aes_locked.pdf",
            content_type="application/pdf",
            data=aes_locked_buf.getvalue(),
            doc_id="doc-aes-locked",
        )
        raise AssertionError("Expected password-protected PDF to fail")
    except DocumentExtractionError as exc:
        assert exc.status_code == 422
        assert "password-protected" in exc.detail.lower()

    # 3. Missing cryptography DependencyError gives explicit actionable 422 message
    with patch.object(
        docs_mod.PdfReader,
        "decrypt",
        side_effect=PdfDependencyError("cryptography>=3.1 is required for AES algorithm"),
    ):
        try:
            extract_document_from_bytes(
                filename="aes_nocrypto.pdf",
                content_type="application/pdf",
                data=aes_owner_buf.getvalue(),
                doc_id="doc-aes-nocrypto",
            )
            raise AssertionError("Expected missing cryptography error")
        except DocumentExtractionError as exc:
            assert exc.status_code == 422
            assert "cryptography" in exc.detail.lower()

    # 4. Partial-page PDF extraction resilience: one unreadable page does not drop readable pages
    pdf_p1 = _build_minimal_pdf_bytes("Page one corrupted stream placeholder")
    pdf_p2 = _build_minimal_pdf_bytes("Build role-based permissions and Slack notifications.")
    multi_writer = PdfWriter()
    multi_writer.append(PdfReader(io.BytesIO(pdf_p1)))
    multi_writer.append(PdfReader(io.BytesIO(pdf_p2)))
    multi_buf = io.BytesIO()
    multi_writer.write(multi_buf)

    real_reader = PdfReader(io.BytesIO(multi_buf.getvalue()))
    page0 = real_reader.pages[0]
    page1 = real_reader.pages[1]

    class _FakePageFail:
        def extract_text(self):
            raise RuntimeError("Corrupt font encoding on page 1")

    fake_reader = type(
        "_FakeReader",
        (),
        {"is_encrypted": False, "pages": [_FakePageFail(), page1]},
    )()
    with patch.object(docs_mod, "PdfReader", return_value=fake_reader):
        partial_doc = extract_document_from_bytes(
            filename="partial.pdf",
            content_type="application/pdf",
            data=multi_buf.getvalue(),
            doc_id="doc-partial",
        )
        assert partial_doc.page_count == 2
        assert "Slack notifications" in partial_doc.extracted_text

    # Verify all-pages-failed raises readable 422
    all_fail_reader = type(
        "_FakeAllFailReader",
        (),
        {"is_encrypted": False, "pages": [_FakePageFail()]},
    )()
    with patch.object(docs_mod, "PdfReader", return_value=all_fail_reader):
        try:
            extract_document_from_bytes(
                filename="all_fail.pdf",
                content_type="application/pdf",
                data=multi_buf.getvalue(),
                doc_id="doc-allfail",
            )
            raise AssertionError("Expected all-fail PDF to raise 422")
        except DocumentExtractionError as exc:
            assert exc.status_code == 422
            assert "unreadable page content" in exc.detail.lower()

    # 5. DOCX extraction includes headers, footers, and XML textboxes (skipping AlternateContent Fallback)
    docx_obj = DocxDocument()
    section = docx_obj.sections[0]
    section.header.is_linked_to_previous = False
    section.header.paragraphs[0].text = "CONFIDENTIAL SOW HEADER"
    section.footer.is_linked_to_previous = False
    section.footer.paragraphs[0].text = "ACME DELIVERY FOOTER"
    docx_obj.add_paragraph("Core deliverable: Customer onboarding dashboard.")
    mc_xml = (
        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:AlternateContent>'
        '<mc:Choice Requires="wps">'
        '<w:r><w:txbxContent><w:p><w:r><w:t>Textbox Scope: Multi-tenant SSO</w:t></w:r></w:p></w:txbxContent></w:r>'
        '</mc:Choice>'
        '<mc:Fallback>'
        '<w:r><w:txbxContent><w:p><w:r><w:t>Textbox Scope: Multi-tenant SSO</w:t></w:r></w:p></w:txbxContent></w:r>'
        '</mc:Fallback>'
        '</mc:AlternateContent>'
        '</w:p>'
    )
    docx_obj.element.body.append(etree.fromstring(mc_xml))
    docx_rich_buf = io.BytesIO()
    docx_obj.save(docx_rich_buf)
    rich_docx = extract_document_from_bytes(
        filename="rich_template.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        data=docx_rich_buf.getvalue(),
        doc_id="doc-rich-docx",
    )
    assert "CONFIDENTIAL SOW HEADER" in rich_docx.extracted_text
    assert "ACME DELIVERY FOOTER" in rich_docx.extracted_text
    assert "Customer onboarding dashboard" in rich_docx.extracted_text
    assert rich_docx.extracted_text.count("Textbox Scope: Multi-tenant SSO") == 1

    # 6. Safe generic TXT MIME types succeed while binary content validation still rejects nulls
    txt_generic = extract_document_from_bytes(
        filename="notes.txt",
        content_type="binary/octet-stream",
        data=b"Build a customer booking calendar with SMS alerts.",
        doc_id="doc-txt-generic",
    )
    assert "customer booking calendar" in txt_generic.extracted_text
    try:
        extract_document_from_bytes(
            filename="bad_binary.txt",
            content_type="binary/octet-stream",
            data=b"PK\x03\x04\x00\x00binary_payload",
            doc_id="doc-bad-bin",
        )
        raise AssertionError("Expected binary payload masquerading as .txt to be rejected")
    except DocumentExtractionError as exc:
        assert exc.status_code == 400

    # 7. CreatorSyncProjectRequest accepts multi-document combined requests > 40,000 chars
    large_docs = [
        UploadedDocumentPayload(
            id=f"doc-large-{idx}",
            filename=f"part_{idx}.txt",
            file_type="txt",
            size_bytes=16000,
            char_count=16000,
            extracted_text=("Build web portal with login and Stripe checkout. " * 320)[:16000],
        )
        for idx in range(3)
    ]
    large_resp = asyncio.run(analyze_project_request("Complete it neatly.", documents=large_docs))
    assert len(large_resp.original_request) > 40000
    sync_payload = CreatorSyncProjectRequest(
        project_request=large_resp.original_request,
        manual_request=large_resp.manual_request,
        uploaded_documents=large_docs,
        analysis=large_resp,
    )
    assert len(sync_payload.project_request) > 40000

    # 8. Endpoint returns structured JSON (not plain-text 500) on unexpected exceptions & oversized uploads
    client = TestClient(main_mod.app, raise_server_exceptions=False)
    main_mod.app.state.rate_limiter.reset()
    with patch.object(main_mod, "extract_document_from_bytes", side_effect=RuntimeError("boom")):
        err_resp = client.post(
            "/api/documents/extract",
            files=[("files", ("spec.txt", b"Build an inventory tracker.", "text/plain"))],
        )
        assert err_resp.status_code == 500
        err_json = err_resp.json()
        assert "detail" in err_json
        assert "RuntimeError" in err_json["detail"]

    oversized_resp = client.post(
        "/api/documents/extract",
        files=[("files", ("huge.txt", b"x" * (5 * 1024 * 1024 + 512), "text/plain"))],
    )
    assert oversized_resp.status_code == 413
    assert "5 MB" in oversized_resp.json()["detail"]

    print("[PASS] Phase 1 document extraction reliability regressions verified")


def test_universal_requirement_analysis_accuracy() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Structured multi-section PRD: separates metadata from deliverables, extracts NFRs & user roles,
    #    ignores Out-of-Scope items in deliverables, and suppresses ambiguity when performance/scale is quantified.
    structured_doc = """
Project Title: DispatchOps Web Portal
Prepared by: Operations Team
Team Members: Priya Verma, Daniel Brooks, Kenji Sato
Institution: Northstar Logistics
Employee ID: EMP-4092
Date: December 14, 2026

Overview:
Build a web portal for fleet dispatch management.
User Roles: Dispatcher, Driver, Fleet Manager
Functional Requirements:
- Live vehicle route tracking
- Automated delivery proof upload
The system shall notify customers via SMS when a shipment arrives.
Non-Functional Requirements:
Must provide fast response time under 200ms and remain scalable up to 5,000 concurrent users with 99.9% uptime and AES-256 encryption.
Technical Stack: React, FastAPI, PostgreSQL, Docker
Out of Scope: Native iOS mobile app and Stripe payment gateway.
Budget: $12,000
Launch by October 15, 2026.
"""
    resp_prd = asyncio.run(analyze_project_request(structured_doc))
    deliv_lower = [d.title.lower() for d in resp_prd.deliverables]
    conf_feat_lower = [c.name.lower() for c in resp_prd.confirmed if c.category == "Feature"]
    assert not any("priya" in d or "emp-4092" in d or "northstar" in d or "december" in d for d in deliv_lower), deliv_lower
    assert not any("ios" in d or "stripe" in d for d in deliv_lower), f"Out-of-scope leaked into deliverables: {deliv_lower}"
    assert any("web portal" in d for d in deliv_lower), deliv_lower
    assert any("route tracking" in f for f in conf_feat_lower), conf_feat_lower
    assert any(c.category == "Metadata" for c in resp_prd.confirmed), resp_prd.confirmed
    assert any(c.category == "User Role" and "Dispatcher" in c.name for c in resp_prd.confirmed), resp_prd.confirmed
    assert any(c.category == "Non-Functional" for c in resp_prd.confirmed), resp_prd.confirmed
    assert not any(c.name.startswith("Target Audience: Fleet dispatch") for c in resp_prd.confirmed), resp_prd.confirmed
    assert resp_prd.unclear == [], f"Quantified fast/scalable specs should not trigger unclear: {resp_prd.unclear}"
    assert not any(m.category == "Budget" for m in resp_prd.missing), resp_prd.missing
    assert "$12,000" in " ".join(resp_prd.project_brief.constraints)
    assert "October 15, 2026" in resp_prd.project_brief.timeline

    # 2. Headless backend REST API: avoids irrelevant UI brand/page-count missing prompts
    api_doc = (
        "Build a backend REST API microservice in Golang and PostgreSQL for warehouse barcode sync, "
        "supporting JWT authentication, RBAC permissions, and Docker deployment on AWS. "
        "Budget $9,000, launch by November 1, 2026."
    )
    resp_api = asyncio.run(analyze_project_request(api_doc))
    api_missing_names = {m.name for m in resp_api.missing}
    assert "Brand Assets & Design References" not in api_missing_names, api_missing_names
    assert "Page Count & Sitemap Structure" not in api_missing_names, api_missing_names
    assert any("Technology: Go" in c.name for c in resp_api.confirmed), resp_api.confirmed

    # 3. Cross-document contradictions & open-ended scope commitment (every finding strictly evidenced)
    conflict_doc = (
        "Build a healthcare booking portal hosted on-premise only with zero analytics, "
        "using AWS cloud hosting and Google Analytics. "
        "Include Stripe checkout and unlimited revisions. "
        "Out of scope: payment integration."
    )
    resp_conf = asyncio.run(analyze_project_request(conflict_doc))
    conf_titles = {c.title for c in resp_conf.conflicts}
    assert "On-Premise Constraint vs. Cloud Infrastructure" in conf_titles, conf_titles
    assert "No-Tracking Policy vs. Analytics Integration" in conf_titles, conf_titles
    assert any("Excluded vs. Requested Capability" in t for t in conf_titles), conf_titles
    assert any(u.name == "Open-ended scope commitment" for u in resp_conf.unclear), resp_conf.unclear
    for item in resp_conf.confirmed + resp_conf.unclear:
        assert _find_verbatim_evidence(conflict_doc, item.evidence) is not None
    for c in resp_conf.conflicts:
        assert len(c.supporting_evidence) >= 2
        for ev in c.supporting_evidence:
            assert _find_verbatim_evidence(conflict_doc, ev) is not None

    # 4. Insufficient metadata-only input: never invents deliverables or forces positive acceptance
    meta_only = (
        "Project Title: Internal Initiative\n"
        "Author: Taylor Reed\n"
        "Team Members: Sam, Jordan\n"
        "Roll No: 2026-CS-101\n"
        "Institution: Metro Tech College\n"
        "Date: 2026-05-01"
    )
    resp_meta = asyncio.run(analyze_project_request(meta_only))
    assert resp_meta.deliverables == [], f"Expected 0 deliverables from metadata-only doc, got {resp_meta.deliverables}"
    assert any(m.name == "Substantive Project Requirements & Scope" for m in resp_meta.missing)
    assert "Brand Assets & Design References" not in {m.name for m in resp_meta.missing}
    assert resp_meta.acceptance_recommendation is not None
    assert resp_meta.acceptance_recommendation.decision == "High Risk"

    # 5. Scope creep handles negations/exclusions and conversational/meta replies without false positives
    non_creep = asyncio.run(
        analyze_scope_creep(
            ScopeCheckRequest(
                original_request="Build an e-commerce website with Stripe checkout.",
                confirmed_scope=["E-commerce website", "Stripe checkout"],
                follow_up_message=(
                    "Thanks! Just confirming an Android app is not needed, "
                    "please add Sarah to the email thread, and keep the design clean."
                ),
            )
        )
    )
    assert non_creep.scope_creep_detected is False, non_creep.changes
    assert non_creep.changes == []

    print("[PASS] Universal cross-domain requirement analysis accuracy verified")


def test_heading_audience_and_deliverable_classification_refinements() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Headings, table headers, vague design phrases, and unresolved questions never become deliverables,
    #    and release stages ('first release', 'Phase 1', 'MVP', 'Beta release', 'Version 2') never become Target Audience.
    doc_structured = """
Project Overview
Build a website for online artisan pottery sales for the first release with a modern design, clean layout, and fast loading.

Project Details
Feature | Description
Storefront | Showcase items

Expectations
- Simple checkout process

Design Expectations
- Minimal aesthetic look
- Mobile-friendly responsiveness

Technical Specifications
- Cloud deployment preferred
- PostgreSQL database

Unresolved Questions
- What should be the exact delivery timeline?
- Which payment provider should we integrate?

Phase 2
- Build an iOS app for loyalty members
"""
    r1 = asyncio.run(analyze_project_request(doc_structured))
    deliv_titles = [d.title.lower() for d in r1.deliverables]
    conf_names = [c.name.lower() for c in r1.confirmed]

    banned_heading_or_vague = {
        "project overview",
        "project details",
        "expectations",
        "design expectations",
        "technical specifications",
        "unresolved questions",
        "scope",
        "feature | description",
        "design",
        "layout",
        "aesthetic look",
        "minimal aesthetic look",
        "loading",
        "fast loading",
        "cloud deployment preferred",
        "first release",
        "ios app for loyalty members",
    }
    for dt in deliv_titles:
        assert dt not in banned_heading_or_vague, f"False deliverable '{dt}' in {deliv_titles}"
        assert "?" not in dt, f"Question leaked into deliverables: {dt}"
    for cn in conf_names:
        assert "first release" not in cn, f"Release stage leaked into confirmed: {cn}"
        assert "target audience:" not in cn or "first release" not in cn
    assert "website for online artisan pottery sales" in deliv_titles, deliv_titles
    assert any("checkout process" in cn for cn in conf_names), conf_names
    assert any(u.evidence == "modern" for u in r1.unclear)
    assert any(u.evidence == "fast" for u in r1.unclear)

    # 2. Release-stage phrases ('MVP', 'Phase 1', 'Beta release', 'Version 2', 'development team') must not match as deliverables or audiences
    doc_stages = """
1. Project Overview
Design a SaaS ticketing portal for MVP with Phase 1 launch in Beta release and Version 2 rollout for the development team.

Scope
- Ticket creation workflow
- Automated email alerts

Unresolved Questions
- Will Version 2 add an Android app?
"""
    r2 = asyncio.run(analyze_project_request(doc_stages))
    r2_deliv = [d.title.lower() for d in r2.deliverables]
    r2_conf = [c.name.lower() for c in r2.confirmed]
    assert "in beta release" not in r2_deliv, r2_deliv
    assert not any("phase 1" in d or "version 2" in d or "android" in d for d in r2_deliv), r2_deliv
    assert not any(c.startswith("target audience:") for c in r2_conf), r2_conf
    assert "saas ticketing portal" in r2_deliv, r2_deliv
    assert any("ticket creation workflow" in cn for cn in r2_conf), r2_conf

    # 3. LLM sanitization barrier drops headings, table headers, bare vague nouns, questions, and release-stage audiences
    noisy_llm_raw = {
        "confirmed": [
            {"id": "c1", "name": "Design Expectations", "status": "Confirmed", "explanation": "Heading.", "evidence": "Design Expectations"},
            {"id": "c2", "name": "Target Audience: First release", "status": "Confirmed", "explanation": "Bad aud.", "evidence": "First release"},
            {"id": "c3", "name": "Ticket portal", "status": "Confirmed", "explanation": "Real.", "evidence": "SaaS ticketing portal"},
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {"project_overview": "Build a SaaS ticketing portal."},
        "deliverables": [
            {"id": "d1", "title": "Project Overview", "evidence": "Project Overview"},
            {"id": "d2", "title": "Feature | Description", "evidence": "Feature | Description"},
            {"id": "d3", "title": "Which payment provider?", "evidence": "Which payment provider?"},
            {"id": "d4", "title": "SaaS ticketing portal", "evidence": "SaaS ticketing portal"},
        ],
        "clarification_questions": [],
    }
    sample_src = (
        "Project Overview\nFeature | Description\nSaaS ticketing portal for First release.\n"
        "Design Expectations\nWhich payment provider?"
    )
    sanitized = _sanitize_and_validate_payload(noisy_llm_raw, sample_src, "llm", "gemini-2.5-flash")
    assert [c.name for c in sanitized.confirmed] == ["Ticket portal"], sanitized.confirmed
    assert [d.title for d in sanitized.deliverables] == ["SaaS ticketing portal"], sanitized.deliverables

    print("[PASS] Document heading, release-stage audience, and deliverable refinements verified")


def test_remaining_universal_accuracy_regressions() -> None:
    from app.intelligence import compute_clarity_score
    from app.schemas import DeliverableItem, ProjectBrief, RequirementItem

    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Multi-section E-commerce specification: validates deliverables, functional merging,
    #    concise overview, flexible budget, unrelated numbers, relevant missing checks, and mobile vs desktop conflict.
    ecom_doc = """
Project Overview
Trendy Threads wants an online e-commerce website to sell clothing items.
Customers must be able to create an account and log in, browse clothing categories, add items to cart, and complete payment.
We also need shipping tracking, free shipping over $75, and an admin panel.

Required Features
- Create an account and log in
- Browse clothing categories
- Shopping cart and checkout
- Shipping status updates

Expectations
We want it to look modern, fast, and user-friendly. Website completed as soon as possible!
Users mainly browse on mobile, so mobile-first experience matters, though staff will use desktop only for the admin panel.
Budget is flexible, around 500 products initially, and please include a rough cost estimate later.
"""
    r_ecom = asyncio.run(analyze_project_request(ecom_doc))
    delivs_low = [d.title.lower() for d in r_ecom.deliverables]
    conf_names_low = [c.name.lower() for c in r_ecom.confirmed]
    missing_names = {m.name for m in r_ecom.missing}

    # Brand names, feature fragments, headings, generic completion phrases, cost estimates never become deliverables
    assert len(r_ecom.deliverables) == 1, f"Expected single primary deliverable, got {r_ecom.deliverables}"
    assert "e-commerce website" in delivs_low[0]
    for banned in ("trendy threads", "account", "log in", "required features", "website completed", "cost estimate"):
        assert banned not in delivs_low, f"'{banned}' leaked into deliverables: {delivs_low}"
        assert banned not in conf_names_low, f"'{banned}' leaked into confirmed: {conf_names_low}"

    # Complete meaningful requirement preserved and overlapping bullet merged without duplicates
    assert any(
        "customers must be able to create an account and log in" in c
        for c in conf_names_low
    ), conf_names_low
    assert conf_names_low.count("create an account and log in") == 0

    # Flexible budget & unrelated currency/product quantities never converted into fixed budget
    assert any(u.category == "Budget" and "flexible" in (u.evidence or "").lower() for u in r_ecom.unclear), r_ecom.unclear
    assert not any("budget" in c.name.lower() for c in r_ecom.confirmed), r_ecom.confirmed
    assert not any("budget" in c.lower() or "$75" in c or "500" in c for c in r_ecom.project_brief.constraints)
    assert "Budget Range & Engagement Model" in missing_names
    assert r_ecom.clarity_score is not None
    bud_factor = next(f for f in r_ecom.clarity_score.factors if f.dimension == "Budget Clarity")
    assert bud_factor.status == "Unclear" and bud_factor.score == 3, bud_factor

    # Mobile vs Desktop conflict with two verbatim supporting phrases
    assert any(
        "mobile" in c.title.lower() and "desktop" in c.title.lower()
        for c in r_ecom.conflicts
    ), r_ecom.conflicts
    mob_conf = next(c for c in r_ecom.conflicts if "mobile" in c.title.lower())
    assert len(mob_conf.supporting_evidence) == 2
    assert any("mobile-first" in ev.lower() for ev in mob_conf.supporting_evidence)
    assert any("desktop only" in ev.lower() for ev in mob_conf.supporting_evidence)

    # Relevant missing requirements included; unrelated contact form / dashboard analytics / attendance / media absent
    assert "Payment Gateway & Supported Methods" in missing_names
    assert "Shipping Rules & Delivery Regions" in missing_names
    assert "Product Catalog, Inventory & Variant Details" in missing_names
    assert "Form Fields & Submission Routing" not in missing_names
    assert "Dashboard Metrics & Data Visualizations" not in missing_names
    assert "Workflow Rules, Reporting & Data Exports" not in missing_names
    assert "Media Volume, Categories & Content Ownership" not in missing_names

    # Overview is concise and free of stitched long prose sentences or headings
    assert "Trendy Threads" not in r_ecom.project_brief.project_overview
    assert "Required Features" not in r_ecom.project_brief.project_overview
    assert "customers must be able to" not in r_ecom.project_brief.project_overview.lower()

    # No duplicate timeline unclear flags from "as soon as possible"
    tl_unclear = [u for u in r_ecom.unclear if (u.category or "").lower() == "timeline"]
    assert len(tl_unclear) == 1, tl_unclear

    # 2. Unrelated B2B Cloud / Telemedicine / Logistics briefs: word-boundary checks prevent false modules & fake budgets
    logistics_doc = (
        "Northwind Logistics requires a cloud SaaS platform for fleet routing.\n"
        "The portal must handle immediate updates for dispatchers, display warehouse capacity metrics, "
        "charge a $15 delivery fee per parcel, and keep storage restored safely. "
        "Budget is negotiable."
    )
    r_log = asyncio.run(analyze_project_request(logistics_doc))
    log_missing = {m.name for m in r_log.missing}
    # "platform" != contact form; "immediate" != media; "display" != payment; "storage" != e-commerce; "$15 delivery fee" != project budget
    assert "Form Fields & Submission Routing" not in log_missing, log_missing
    assert "Media Volume, Categories & Content Ownership" not in log_missing, log_missing
    assert "Payment Gateway & Supported Methods" not in log_missing, log_missing
    assert "Product Catalog, Inventory & Variant Details" not in log_missing, log_missing
    assert not any("budget" in c.name.lower() for c in r_log.confirmed), r_log.confirmed

    # Telemedicine app with explicit cost estimate document request vs non-document estimate
    med_doc = (
        "CareLink Health needs a telemedicine web app where patients can book consultations with doctors.\n"
        "Deliverables: patient booking web app and cost estimate document.\n"
        "Must support immediate video status and keep patient records HIPAA compliant."
    )
    r_med = asyncio.run(analyze_project_request(med_doc))
    med_deliv = [d.title.lower() for d in r_med.deliverables]
    assert any("cost estimate document" in d for d in med_deliv), med_deliv
    assert "Form Fields & Submission Routing" not in {m.name for m in r_med.missing}

    # 3. Clarity Score Deliverable Clarity evaluates deliverable quality, not inflated duplicate/generic counts
    generic_dups_score = compute_clarity_score(
        original_request="Build a website.",
        confirmed=[RequirementItem(id="c1", name="Website", status="Confirmed", explanation="Generic.", evidence="website", category="Deliverable")],
        unclear=[],
        missing=[],
        project_brief=ProjectBrief(),
        deliverables=[
            DeliverableItem(id="d1", title="Website", evidence="website"),
            DeliverableItem(id="d2", title="Website", evidence="website"),
            DeliverableItem(id="d3", title="Account", evidence="website"),
            DeliverableItem(id="d4", title="Website completed", evidence="website"),
        ],
    )
    del_factor_dup = next(f for f in generic_dups_score.factors if f.dimension == "Deliverable Clarity")
    assert del_factor_dup.score <= 5, f"Duplicate/generic deliverables inflated score: {del_factor_dup}"

    # 4. Reconcile rejects non-committal / digit-containing unrelated budget answer and LLM hallucinated fixed budget
    tbd_budget_reconciled = reconcile_analysis_with_answers(
        r_ecom,
        [{"question_id": q.id, "answer": "Flexible across 500 products"} for q in r_ecom.clarification_questions if q.related_to == "Budget Range & Engagement Model"],
    )
    assert not any("budget" in c.lower() for c in tbd_budget_reconciled.project_brief.constraints)

    hallucinated_llm = {
        "confirmed": [
            {"id": "c1", "name": "Brand: Trendy Threads", "status": "Confirmed", "explanation": "Brand.", "evidence": "Trendy Threads", "category": "Deliverable"},
            {"id": "c2", "name": "Budget Constraint ($5,000)", "status": "Confirmed", "explanation": "Invented.", "evidence": "Budget is flexible"},
            {"id": "c3", "name": "Online Store", "status": "Confirmed", "explanation": "Store.", "evidence": "online e-commerce website"},
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {
            "project_overview": "Build an online e-commerce website.",
            "constraints": ["Fixed budget of $5,000"],
        },
        "deliverables": [
            {"id": "d1", "title": "Trendy Threads", "evidence": "Trendy Threads"},
            {"id": "d2", "title": "Website completed", "evidence": "Website completed"},
            {"id": "d3", "title": "Cost estimate", "evidence": "cost estimate"},
            {"id": "d4", "title": "Online e-commerce website", "evidence": "online e-commerce website"},
        ],
        "conflicts": [
            {"id": "cf1", "title": "Single-evidence fake conflict", "severity": "High", "supporting_evidence": ["mobile-first"], "explanation": "Only one side."}
        ],
        "clarification_questions": [],
    }
    sanitized_ecom = _sanitize_and_validate_payload(hallucinated_llm, ecom_doc, "llm", "gemini-2.5-flash")
    assert sanitized_ecom.project_brief.constraints == ["To be confirmed."], sanitized_ecom.project_brief.constraints
    assert [d.title for d in sanitized_ecom.deliverables] == ["Online e-commerce website"], sanitized_ecom.deliverables
    assert not any("budget" in c.name.lower() for c in sanitized_ecom.confirmed), sanitized_ecom.confirmed
    assert all(len(c.supporting_evidence) >= 2 for c in sanitized_ecom.conflicts)

    print("[PASS] Remaining universal accuracy regressions (deliverables, budgets, missing scope, conflicts, clarity) verified")


def test_final_critical_accuracy_corrections() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Academic / multi-section specification:
    #    - team members, student names, reg numbers, college, department, guide never become Features/deliverables
    #    - adjectives ('faster', 'secure', 'convenient', 'organized', 'user-friendly') preserved as objectives, not Features
    #    - complete tech stack (HTML, CSS, JavaScript, PHP, MySQL, XAMPP) preserved
    #    - single web platform (mentioning 'website', 'web application', 'web portal') reports platform_count == 1
    #    - RBAC / cloud storage remain advisory dependencies (is_confirmed=False), never promoted to Confirmed
    academic_doc = """
Project Title: Smart Campus Portal
Department of Computer Science
ABC Engineering College
Guided by: Dr. R. Subramanian

Team Members:
- Aravind Kumar (Reg. No: 21CS001)
- Priya Nair (21CS002)

Project Overview:
Build a campus web application and website for managing student records and course notices.
The system must be faster, secure, convenient, organized, and user-friendly.

Required Features:
- Student registration and login
- Attendance tracking dashboard
- Digital notice upload

Expectations:
- Faster access
- Secure and organized workflow

Technologies Used:
HTML, CSS, JavaScript, PHP, MySQL, and XAMPP.

Out of Scope:
- Native Android app and iOS mobile app
"""
    r_acad = asyncio.run(analyze_project_request(academic_doc))

    feature_names_low = [
        c.name.lower() for c in r_acad.confirmed if c.category == "Feature"
    ]
    func_reqs_low = [f.lower() for f in r_acad.project_brief.functional_requirements]
    delivs_low = [d.title.lower() for d in r_acad.deliverables]

    # Metadata exclusion (never functional features or deliverables)
    for meta_frag in (
        "aravind",
        "priya",
        "21cs001",
        "21cs002",
        "subramanian",
        "computer science",
        "abc engineering college",
    ):
        assert not any(meta_frag in f for f in feature_names_low), f"Metadata '{meta_frag}' leaked into Features: {feature_names_low}"
        assert not any(meta_frag in f for f in func_reqs_low), f"Metadata '{meta_frag}' leaked into brief features: {func_reqs_low}"
        assert not any(meta_frag in d for d in delivs_low), f"Metadata '{meta_frag}' leaked into deliverables: {delivs_low}"

    # Quality adjectives preserved as objectives/quality expectations, NEVER as separate functional features
    for adj in ("faster", "secure", "convenient", "organized", "user-friendly"):
        assert adj not in feature_names_low, f"Adjective '{adj}' classified as standalone Feature: {feature_names_low}"
        assert not any(f.endswith(f"must be {adj}") or f == adj for f in feature_names_low), feature_names_low
        assert adj not in func_reqs_low, func_reqs_low
    assert any(
        "quality expectation" in obj.lower()
        for obj in r_acad.project_brief.project_objectives
    ), r_acad.project_brief.project_objectives

    # Complete technical stack preserved cleanly in technical_requirements and Technical confirmed items
    expected_stack = {"HTML", "CSS", "JavaScript", "PHP", "MySQL", "XAMPP"}
    assert expected_stack.issubset(set(r_acad.project_brief.technical_requirements)), (
        f"Incomplete stack: {r_acad.project_brief.technical_requirements}"
    )
    tech_confirmed = {
        c.name.replace("Technology: ", "")
        for c in r_acad.confirmed
        if c.category == "Technical"
    }
    assert expected_stack.issubset(tech_confirmed), tech_confirmed
    # Tech names must not leak into Feature list
    for t in ("html", "css", "javascript", "php", "mysql", "xampp"):
        assert t not in feature_names_low, feature_names_low

    # Concise, grammatically complete Project Overview (no dangling fragments)
    overview = r_acad.project_brief.project_overview
    assert overview != "To be confirmed."
    assert "including create" not in overview.lower()
    assert "including manage" not in overview.lower()
    assert not overview.lower().startswith("for ")
    assert overview.endswith(".")

    # Platform count must NOT claim 2 platforms for a single web project (Out-of-Scope Android/iOS excluded)
    assert r_acad.feasibility_analysis is not None
    assert r_acad.feasibility_analysis.complexity_indicators.platform_count == 1, (
        f"Expected platform_count=1 for single web app, got {r_acad.feasibility_analysis.complexity_indicators.platform_count}"
    )

    # Distinct multi-platform project (iOS + Android) reports platform_count == 2
    multi_plat = asyncio.run(
        analyze_project_request("Build an iOS app and Android app for clinic appointment booking.")
    )
    assert multi_plat.feasibility_analysis is not None
    assert multi_plat.feasibility_analysis.complexity_indicators.platform_count == 2

    # Confirmed requirements vs advisory dependencies: RBAC & cloud storage stay unconfirmed advisory items
    assert any(
        "rbac" in d.potential_dependency.lower() and d.is_confirmed is False
        for d in r_acad.missing_dependencies
    ), r_acad.missing_dependencies
    assert any(
        "storage" in d.potential_dependency.lower() and d.is_confirmed is False
        for d in r_acad.missing_dependencies
    ), r_acad.missing_dependencies
    assert not any("rbac" in c.name.lower() or "cloud storage" in c.name.lower() for c in r_acad.confirmed)

    # Context-accurate evidence: MySQL/XAMPP evidence exists under active doc, not Out of Scope
    for c in r_acad.confirmed:
        assert c.evidence and _find_verbatim_evidence(academic_doc, c.evidence) is not None
        if c.category != "Metadata":
            assert "aravind" not in c.evidence.lower() and "subramanian" not in c.evidence.lower()

    # 2. LLM Sanitizer blocks metadata, quality adjectives, and assumed dependencies (RBAC/cloud storage)
    noisy_llm = {
        "confirmed": [
            {"id": "c1", "name": "Aravind Kumar (Reg. No: 21CS001)", "status": "Confirmed", "explanation": "Student.", "evidence": "Aravind Kumar (Reg. No: 21CS001)", "category": "Feature"},
            {"id": "c2", "name": "Department of Computer Science", "status": "Confirmed", "explanation": "Dept.", "evidence": "Department of Computer Science", "category": "Feature"},
            {"id": "c3", "name": "Faster", "status": "Confirmed", "explanation": "Fast.", "evidence": "faster", "category": "Feature"},
            {"id": "c4", "name": "Role-based access control (RBAC)", "status": "Confirmed", "explanation": "Assumed from dashboard.", "evidence": "Attendance tracking dashboard", "category": "Feature"},
            {"id": "c5", "name": "Cloud storage (S3)", "status": "Confirmed", "explanation": "Assumed from upload.", "evidence": "Digital notice upload", "category": "Technical"},
            {"id": "c6", "name": "Android App", "status": "Confirmed", "explanation": "Out of scope line.", "evidence": "Native Android app", "category": "Deliverable"},
            {"id": "c7", "name": "Campus web application", "status": "Confirmed", "explanation": "Core app.", "evidence": "campus web application", "category": "Deliverable"},
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {
            "project_overview": "Build a campus web application for student records and course notices.",
            "functional_requirements": ["Faster", "Secure", "Aravind Kumar (Reg. No: 21CS001)", "Role-based access control (RBAC)", "Student registration and login"],
            "confirmed_features": ["Faster", "Student registration and login"],
            "technical_requirements": ["HTML", "CSS", "JavaScript", "PHP", "MySQL", "XAMPP"],
            "deliverables": ["Campus web application"],
        },
        "deliverables": [
            {"id": "d1", "title": "Native Android app", "evidence": "Native Android app"},
            {"id": "d2", "title": "Campus web application", "evidence": "campus web application"},
        ],
        "clarification_questions": [],
    }
    sanitized = _sanitize_and_validate_payload(noisy_llm, academic_doc, "llm", "gemini-2.5-flash")
    san_conf_names = [c.name for c in sanitized.confirmed]
    assert san_conf_names == ["Campus web application"], san_conf_names
    assert [d.title for d in sanitized.deliverables] == ["Campus web application"], sanitized.deliverables
    assert sanitized.project_brief.functional_requirements == ["Student registration and login"]
    assert sanitized.project_brief.confirmed_features == ["Student registration and login"]
    assert any("quality expectation" in o.lower() for o in sanitized.project_brief.project_objectives)

    print("[PASS] Final critical accuracy corrections (metadata, quality adjectives, full tech stack, platform count, advisory separation, context evidence) verified")


def test_universal_extraction_fragmentation_and_instructions_guards() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # Cross-domain HR / recruitment specification containing:
    # - document instructions & illustrative sample description (must be excluded)
    # - shared-verb & parenthetical & prepositional clauses (must preserve complete meaning, never 1-word fragments)
    # - quality expectations (high security, ease of use, reliable) (must NOT become Features)
    # - hypothetical / optional suggestions ('Ideally', 'Optionally', 'for example, MongoDB') (must NOT become Confirmed)
    hr_doc = """
Document Instructions:
- Please fill in every required scope section before submission.
- Describe your target workflows clearly below.

Sample Request:
- Build a restaurant table reservation website with QR menus and Stripe tips.

Project Overview:
Build a recruitment web portal for HR managers with document uploads (PDF, DOCX, TXT) and candidate search by name, email, or phone.
Admins can view, edit, and delete job postings.
Optionally, recruiters might want AI resume scoring in a later phase.
For example, MongoDB or Redis could be considered if needed later.

Expectations:
- High security
- Ease of use
- Daily, weekly, and monthly summary reports

Technical Specifications:
- Python
- PostgreSQL
"""
    r_hr = asyncio.run(analyze_project_request(hr_doc))
    hr_conf_low = [c.name.lower() for c in r_hr.confirmed]
    hr_feat_low = [c.name.lower() for c in r_hr.confirmed if c.category == "Feature"]
    hr_deliv_low = [d.title.lower() for d in r_hr.deliverables]

    # 1. Document instructions & sample descriptions never extracted as requirements or deliverables
    for excluded in ("restaurant", "qr menus", "stripe", "fill in every", "describe your target"):
        assert not any(excluded in c for c in hr_conf_low), f"Instruction/sample '{excluded}' leaked: {hr_conf_low}"
        assert not any(excluded in d for d in hr_deliv_low), f"Instruction/sample '{excluded}' in deliverables: {hr_deliv_low}"

    # 2. Parenthetical lists, shared verbs, coordinated modifiers, and prepositional lists stay complete (zero 1-word fragments)
    for bad_frag in ("pdf", "docx", "txt", "view", "edit", "email", "or phone", "daily", "weekly", "monthly summary reports"):
        assert bad_frag not in hr_feat_low, f"Meaningless fragment '{bad_frag}' in features: {hr_feat_low}"
    assert any("document uploads (pdf, docx, txt)" in f for f in hr_feat_low), hr_feat_low
    assert any("admins can view, edit, and delete job postings" in f for f in hr_feat_low), hr_feat_low
    assert any("candidate search by name, email, or phone" in f for f in hr_feat_low), hr_feat_low

    # 3. Quality attribute nouns/expectations not classified as functional features
    assert not any(q in hr_feat_low for q in ("high security", "ease of use")), hr_feat_low
    assert any("quality expectation" in obj.lower() for obj in r_hr.project_brief.project_objectives)

    # 4. Hypothetical suggestions / unconfirmed tech examples never confirmed
    assert not any("ai resume" in c or "mongodb" in c or "redis" in c for c in hr_conf_low), hr_conf_low
    assert "Python" in r_hr.project_brief.technical_requirements
    assert "PostgreSQL" in r_hr.project_brief.technical_requirements
    assert "MongoDB" not in r_hr.project_brief.technical_requirements

    # 5. Every confirmed item has verified verbatim evidence in active scope
    for item in r_hr.confirmed:
        assert item.evidence and _find_verbatim_evidence(hr_doc, item.evidence) is not None

    # 6. LLM sanitizer rejects ungrounded deliverables (no evidence), fragments, instructions, and suggestions
    bad_llm = {
        "confirmed": [
            {"id": "c1", "name": "View", "status": "Confirmed", "explanation": "Fragment.", "evidence": "view", "category": "Feature"},
            {"id": "c2", "name": "Restaurant table reservation website", "status": "Confirmed", "explanation": "From sample.", "evidence": "restaurant table reservation website", "category": "Deliverable"},
            {"id": "c3", "name": "AI resume scoring", "status": "Confirmed", "explanation": "Optional suggestion.", "evidence": "Optionally, recruiters might want AI resume scoring in a later phase", "category": "Feature"},
            {"id": "c4", "name": "Ease of use", "status": "Confirmed", "explanation": "Quality.", "evidence": "Ease of use", "category": "Feature"},
            {"id": "c5", "name": "Recruitment web portal", "status": "Confirmed", "explanation": "Confirmed.", "evidence": "recruitment web portal", "category": "Deliverable"},
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {"project_overview": "Build a recruitment web portal for HR managers."},
        "deliverables": [
            {"id": "d1", "title": "Invented Mobile App", "evidence": None},
            {"id": "d2", "title": "Recruitment web portal", "evidence": "recruitment web portal"},
        ],
        "clarification_questions": [],
    }
    san_hr = _sanitize_and_validate_payload(bad_llm, hr_doc, "llm", "gemini-2.5-flash")
    assert [c.name for c in san_hr.confirmed] == ["Recruitment web portal"], san_hr.confirmed
    assert [d.title for d in san_hr.deliverables] == ["Recruitment web portal"], san_hr.deliverables

    print("[PASS] Universal extraction, fragmentation, instruction/sample, and suggestion guards verified")


def test_universal_scope_boundaries_and_intelligence_calibration() -> None:
    os.environ["FORCE_FALLBACK"] = "true"

    # 1. Explicit exclusions & multi-line Out of Scope / Future Scope / Optional Scope separation:
    #    - Never flag excluded items ('no login', 'no payment', multi-line Out of Scope mobile apps) as Missing current requirements
    #    - Never count out-of-scope or Phase 2 platforms into current-version platform_count
    #    - Never emit advisory dependencies for excluded auth/payment features
    library_doc = """
Project Overview
Build a web application and website for a public library book catalog search.
Visitors can search books by title, author, or ISBN.
No login or user accounts are required for public browsing.
No payment functionality is needed.

Optional Features
- Dark mode theme toggle

Future Enhancements
- Build an Android app and iOS mobile app
- Add Stripe late-fee payments

Out of Scope
- Admin dashboard and analytics reporting
- Mobile app

Timeline: Launch within 4 weeks
Budget: $3,500
"""
    r_lib = asyncio.run(analyze_project_request(library_doc))
    lib_missing = {m.name for m in r_lib.missing}
    lib_delivs = [d.title.lower() for d in r_lib.deliverables]
    lib_deps = [d.potential_dependency.lower() for d in r_lib.missing_dependencies]

    # Excluded / future / optional items stay out of current deliverables & missing current requirements
    assert not any("android" in d or "ios" in d or "dark mode" in d or "stripe" in d for d in lib_delivs), lib_delivs
    assert "Authentication Rules & User Roles" not in lib_missing, lib_missing
    assert "Payment Gateway & Supported Methods" not in lib_missing, lib_missing
    assert "Dashboard Metrics & Data Visualizations" not in lib_missing, lib_missing

    # Advisory dependencies also exclude explicit negations/out-of-scope features & stay unconfirmed
    assert not any("password recovery" in dep or "session management" in dep or "rbac" in dep or "payment" in dep for dep in lib_deps), lib_deps
    assert all(d.is_confirmed is False for d in r_lib.missing_dependencies)

    # Distinct platform count reflects ONLY current web platform (not out-of-scope mobile or future iOS/Android)
    assert r_lib.feasibility_analysis is not None
    assert r_lib.feasibility_analysis.complexity_indicators.platform_count == 1, r_lib.feasibility_analysis.complexity_indicators
    assert r_lib.feasibility_analysis.complexity_indicators.scope_tier == "Small", r_lib.feasibility_analysis.complexity_indicators
    assert r_lib.feasibility_analysis.overall_risk != "High", r_lib.feasibility_analysis

    # Overview deduplicates 'web application' / 'website' synonyms cleanly & produces complete sentences
    ov = r_lib.project_brief.project_overview
    assert "and website" not in ov.lower() or "web application" not in ov.lower(), ov
    assert "timeline" not in ov.lower() or "remain to be confirmed" not in ov.lower()

    # 2. Pure backend automation / CLI tool suppresses irrelevant UI sitemap/branding missing prompts & counts 1 platform
    cli_doc = (
        "Build a Python automation script and REST API backend service for syncing warehouse CSV exports to PostgreSQL. "
        "Launch within 3 weeks, budget $2,500."
    )
    r_cli = asyncio.run(analyze_project_request(cli_doc))
    cli_missing = {m.name for m in r_cli.missing}
    assert "Page Count & Sitemap Structure" not in cli_missing, cli_missing
    assert "Brand Assets & Design References" not in cli_missing, cli_missing
    assert "Content & Asset Responsibilities" not in cli_missing, cli_missing
    assert r_cli.feasibility_analysis is not None
    assert r_cli.feasibility_analysis.complexity_indicators.platform_count == 1
    assert r_cli.feasibility_analysis.overall_risk in ("Low", "Medium"), r_cli.feasibility_analysis

    # 3. Normal multi-feature web portal with realistic timeline/budget must NOT suffer exaggerated High risk from advisory deps
    realistic_portal = (
        "Build a clinic appointment portal using React and PostgreSQL where patients can login, upload referral forms, "
        "book appointments, view a patient dashboard, and receive booking notifications. "
        "Launch within 6 weeks with a $7,000 budget."
    )
    r_port = asyncio.run(analyze_project_request(realistic_portal))
    assert r_port.feasibility_analysis is not None
    assert r_port.feasibility_analysis.complexity_indicators.platform_count == 1
    assert r_port.feasibility_analysis.complexity_indicators.scope_tier in ("Small", "Moderate"), r_port.feasibility_analysis.complexity_indicators
    assert r_port.feasibility_analysis.overall_risk != "High", r_port.feasibility_analysis
    assert r_port.acceptance_recommendation is not None
    assert r_port.acceptance_recommendation.decision != "High Risk", r_port.acceptance_recommendation

    # 4. LLM sanitizer drops hallucinated Missing items for explicitly excluded features
    llm_excluded_missing = {
        "confirmed": [
            {"id": "c1", "name": "Public library catalog website", "status": "Confirmed", "explanation": "Stated.", "evidence": "website for a public library book catalog search", "category": "Deliverable"},
        ],
        "unclear": [],
        "missing": [
            {"id": "m1", "name": "Authentication Rules & User Roles", "status": "Missing", "explanation": "No login rules.", "category": "Security"},
            {"id": "m2", "name": "Payment Gateway & Supported Methods", "status": "Missing", "explanation": "No gateway.", "category": "Integrations"},
            {"id": "m3", "name": "Target Audience & User Personas", "status": "Missing", "explanation": "Clarify reader segments.", "category": "Scope"},
        ],
        "project_brief": {"project_overview": "Build a public library book catalog website."},
        "deliverables": [{"id": "d1", "title": "Library book catalog website", "evidence": "website for a public library book catalog search"}],
        "clarification_questions": [],
    }
    san_excl = _sanitize_and_validate_payload(llm_excluded_missing, library_doc, "llm", "gemini-2.5-flash")
    assert [m.name for m in san_excl.missing] == ["Target Audience & User Personas"], san_excl.missing

    print("[PASS] Universal scope boundaries, platform count, overview, missing relevance, and calibrated risk verified")


def test_project_identity_problem_tech_options_and_budget_guard_regressions() -> None:
    os.environ["FORCE_FALLBACK"] = "true"
    from app.projects_store import _derive_project_title

    # 1. Noisy College Library Management System specification (all 4 universal priority checks)
    library_spec = """Project Name: College Library Management System
Prepared by: Student Team

Problem Statement:
Currently, book lending uses manual registers and manual checking across shelves. Tracking borrowed books and calculating overdue fines of Rs. 5 per day is slow, error-prone, and manual. Software hosting spend is Rs. 500/month.

Proposed Solution:
We want to build a digital software solution. It requires a central database to store book, student, and issue-return records.
Librarians must be able to add, update, search, and remove book records, issue and return books, and track overdue fines.

Proposed Technology Options (Not Yet Approved):
Frontend: HTML, CSS, and plain JavaScript, or React or Angular
Backend: Python (Django), Node.js, or PHP
Database: MySQL or PostgreSQL

Estimated Budget / Reference:
We assume the budget could be under Rs. 25,000, not yet finalized.
""".strip()
    r_lib = asyncio.run(analyze_project_request(library_spec))
    _verify_response_invariants(library_spec, r_lib)

    # Priority 1: Clean project name & complete grammatical overview
    assert _derive_project_title(None, library_spec, r_lib) == "College Library Management System"
    overview_low = r_lib.project_brief.project_overview.lower()
    assert "college library management system" in overview_low, r_lib.project_brief.project_overview
    assert "to build" not in overview_low and "timeline, and responsibilities" not in overview_low

    # Priority 2: Problem descriptions & isolated word fragments excluded; multi-clause & actor requirements preserved
    confirmed_names_low = [c.name.lower() for c in r_lib.confirmed]
    confirmed_feat_low = [c.name.lower() for c in r_lib.confirmed if c.category == "Feature"]
    assert not any(bad in confirmed_names_low for bad in ("student", "book", "slow", "error-prone", "manual")), confirmed_names_low
    assert not any("manual checking" in n or "error-prone" in n for n in confirmed_names_low), confirmed_names_low
    assert any("librarians must be able to add, update, search, and remove book records" in f for f in confirmed_feat_low), confirmed_feat_low
    assert any("central database to store book, student, and issue-return records" in f for f in confirmed_feat_low), confirmed_feat_low

    # Priority 3: Proposed/unapproved options flagged as Unclear (never Confirmed); primary deliverable is real product, not manual checking or DB fragment
    confirmed_tech = [c.name for c in r_lib.confirmed if c.category == "Technical"]
    assert confirmed_tech == [], f"Proposed tech options must not be marked Confirmed: {confirmed_tech}"
    unclear_tech = [u for u in r_lib.unclear if (u.category or "").lower() == "technical"]
    assert len(unclear_tech) == 3, unclear_tech
    assert r_lib.project_brief.technical_requirements == ["To be confirmed."], r_lib.project_brief.technical_requirements
    deliv_titles = [d.title for d in r_lib.deliverables]
    assert deliv_titles == ["College Library Management System"], deliv_titles
    assert not any("manual" in d.lower() or "database" in d.lower() for d in deliv_titles)

    # Priority 4: Overdue fines / monthly spend / tentative estimate NOT treated as confirmed budget; score never 'Ready'
    assert r_lib.project_brief.constraints == ["To be confirmed."], r_lib.project_brief.constraints
    assert r_lib.clarity_score is not None
    assert r_lib.clarity_score.grade != "Ready", r_lib.clarity_score
    assert r_lib.clarity_score.overall_score < 80, r_lib.clarity_score
    assert r_lib.acceptance_recommendation is not None and r_lib.acceptance_recommendation.decision != "Ready to Accept"

    # 2. Unrelated domain A: Healthcare Telehealth Appointment Portal (noisy problem statement, unit rates, tech alternatives)
    telehealth_spec = """System Name: Telehealth Appointment Portal
Submitted by: Clinic Ops Team

Problem Statement:
Current phone scheduling causes missed callbacks, paper intake forms, and slow manual triage.
No-show reminder SMS cost is $12/month and patient copay is $25 per visit.

Proposed Solution:
We are looking to build a web application for clinics.
Clinicians must be able to review patient intake notes, conduct video consultations, and update visit summaries.

Proposed Technology Options (Not Yet Approved):
Frontend: React or Vue
""".strip()
    r_med = asyncio.run(analyze_project_request(telehealth_spec))
    _verify_response_invariants(telehealth_spec, r_med)
    assert _derive_project_title(None, telehealth_spec, r_med) == "Telehealth Appointment Portal"
    med_conf_low = [c.name.lower() for c in r_med.confirmed]
    assert not any("paper intake" in n or "missed callbacks" in n or "slow" in n for n in med_conf_low), med_conf_low
    assert any("clinicians must be able to review patient intake notes" in n for n in med_conf_low), med_conf_low
    assert [c.name for c in r_med.confirmed if c.category == "Technical"] == []
    assert any((u.category or "").lower() == "technical" for u in r_med.unclear)
    assert r_med.project_brief.constraints == ["To be confirmed."], r_med.project_brief.constraints
    assert r_med.clarity_score is not None and r_med.clarity_score.grade != "Ready"

    # 3. Unrelated domain B: Approved Logistics Fleet & Warehouse Tracker (explicit budget & approved tech still confirm cleanly)
    logistics_spec = """Project Name: Fleet Dispatch & Warehouse Tracker

Build a logistics web portal for regional dispatchers.
Dispatchers must be able to assign drivers, monitor delivery routes, and flag delayed shipments.
Approved Tech Stack: Python, FastAPI, PostgreSQL.
Note: Carrier fuel surcharge is $15 per delivery. Project budget is $8,500, launch by June 30, 2026.
""".strip()
    r_log = asyncio.run(analyze_project_request(logistics_spec))
    for item in r_log.confirmed + r_log.unclear:
        assert item.evidence and _find_verbatim_evidence(logistics_spec, item.evidence) is not None
    assert _derive_project_title(None, logistics_spec, r_log) == "Fleet Dispatch & Warehouse Tracker"
    assert "June 30, 2026" in r_log.project_brief.timeline, r_log.project_brief.timeline
    log_tech = {c.name.replace("Technology: ", "") for c in r_log.confirmed if c.category == "Technical"}
    assert {"Python", "FastAPI", "PostgreSQL"}.issubset(log_tech), log_tech
    assert any("8,500" in c for c in r_log.project_brief.constraints), r_log.project_brief.constraints
    assert not any("15" in c for c in r_log.project_brief.constraints), r_log.project_brief.constraints
    assert any("dispatchers must be able to assign drivers" in c.name.lower() for c in r_log.confirmed if c.category == "Feature")

    # 4. LLM Sanitizer drops problem clauses, proposed tech alternatives, and tentative budgets
    noisy_llm = {
        "confirmed": [
            {"id": "c1", "name": "College Library Management System", "status": "Confirmed", "explanation": "Project title.", "evidence": "Project Name: College Library Management System", "category": "Metadata"},
            {"id": "c2", "name": "Error-prone manual registers", "status": "Confirmed", "explanation": "Problem.", "evidence": "manual registers and manual checking across shelves", "category": "Feature"},
            {"id": "c3", "name": "Technology: React", "status": "Confirmed", "explanation": "Listed under options.", "evidence": "Frontend: HTML, CSS, and plain JavaScript, or React or Angular", "category": "Technical"},
            {"id": "c4", "name": "Budget Constraint (Rs. 5)", "status": "Confirmed", "explanation": "Fine mentioned.", "evidence": "calculating overdue fines of Rs. 5 per day", "category": "Constraint"},
            {"id": "c5", "name": "Librarians must be able to add, update, search, and remove book records", "status": "Confirmed", "explanation": "Requested capability.", "evidence": "Librarians must be able to add, update, search, and remove book records, issue and return books, and track overdue fines.", "category": "Feature"},
        ],
        "unclear": [],
        "missing": [],
        "project_brief": {
            "project_overview": "Build the College Library Management System.",
            "constraints": ["Stated budget: Rs. 25,000, not yet finalized"],
        },
        "deliverables": [
            {"id": "d1", "title": "Central database to store book, student, and issue-return records", "evidence": "central database to store book, student, and issue-return records"},
            {"id": "d2", "title": "College Library Management System", "evidence": "Project Name: College Library Management System"},
        ],
        "clarification_questions": [],
    }
    sanitized = _sanitize_and_validate_payload(noisy_llm, library_spec, "llm", "gemini-2.5-flash")
    san_conf = [c.name for c in sanitized.confirmed]
    assert "Error-prone manual registers" not in san_conf, san_conf
    assert "Technology: React" not in san_conf, san_conf
    assert "Budget Constraint (Rs. 5)" not in san_conf, san_conf
    assert [d.title for d in sanitized.deliverables] == ["College Library Management System"], sanitized.deliverables
    assert sanitized.project_brief.constraints == ["To be confirmed."], sanitized.project_brief.constraints

    print("[PASS] Universal project identity, problem exclusion, tech option separation, and budget/clarity guards verified")


def test_pdf_wrapping_fragment_budget_and_domain_missing_guards() -> None:
    os.environ["FORCE_FALLBACK"] = "true"
    from app.documents import extract_document_from_bytes
    from app.projects_store import _derive_project_title

    def _build_pdf_from_lines(lines: list[str]) -> bytes:
        stream_lines = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
        for idx, ln in enumerate(lines):
            esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_lines.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
        stream_lines.append("ET")
        stream_data = "\n".join(stream_lines).encode("latin-1")
        objs = [
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
            b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
            f"5 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1") + stream_data + b"\nendstream\nendobj\n",
        ]
        out = bytearray(b"%PDF-1.4\n")
        offsets = []
        for obj in objs:
            offsets.append(len(out))
            out.extend(obj)
        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode("latin-1"))
        for off in offsets:
            out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
        out.extend(f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
        return bytes(out)

    # 1. Real PDF upload with soft line wraps across clauses, fine rates, DB recommendations, & non-commerce catalog terms
    pdf_bytes = _build_pdf_from_lines([
        "Project Name:",
        "College Library Management System",
        "Prepared by: Student Team",
        "Problem Statement:",
        "Manual registers and checking shelves make overdue fine tracking of Rs. 9",
        "per day slow and error-prone. Current hosting costs are Rs. 500/month.",
        "Scope & Functional Requirements:",
        "The system needs a relational database to store book catalog, library inventory,",
        "and student borrowing records. The system should make these",
        "fines and catalog records searchable by title, author, or ISBN.",
        "Librarians must be able to add, update, search, and remove book records,",
        "issue and return books, and track overdue fines.",
        "Passwords must be hashed with bcrypt, never plain text.",
        "Database Recommendation:",
        "Build a relational database such as PostgreSQL or MySQL with normalized",
        "tables, foreign keys, and backups.",
        "Proposed Technology Options (Not Yet Approved):",
        "Frontend: React or Angular",
        "Backend: Python (Django) or Node.js",
        "Budget Assumptions:",
        "Reference numbers Rs. 9 per day and Rs. 25,000 are placeholder estimates",
        "used to estimate operational scope and are not yet finalized.",
    ])
    doc = extract_document_from_bytes(
        filename="college_library_srs.pdf",
        content_type="application/pdf",
        data=pdf_bytes,
        doc_id="pdf-reg-1",
    )
    resp_pdf = asyncio.run(analyze_project_request("", documents=[doc]))

    # Assert all 6 reported failures stay resolved
    assert _derive_project_title(None, doc.extracted_text, resp_pdf) == "College Library Management System"
    assert resp_pdf.project_brief.project_overview.lower().startswith("build a college library management system")
    assert "relational database" not in resp_pdf.project_brief.project_overview.lower().split(".")[0]

    conf_names_low = [c.name.lower() for c in resp_pdf.confirmed]
    assert len(resp_pdf.confirmed) <= 10, f"Unexpected fragmented confirmed list ({len(resp_pdf.confirmed)}): {conf_names_low}"
    for bad_frag in ("used to estimate", "never plain text", "the system should make these", "library inventory", "catalog records searchable by title"):
        assert bad_frag not in conf_names_low, f"Rejected fragment '{bad_frag}' leaked into {conf_names_low}"

    deliv_titles = [d.title for d in resp_pdf.deliverables]
    assert deliv_titles == ["College Library Management System"], deliv_titles
    assert resp_pdf.project_brief.constraints == ["To be confirmed."], resp_pdf.project_brief.constraints
    assert resp_pdf.project_brief.technical_requirements == ["To be confirmed."], resp_pdf.project_brief.technical_requirements
    assert resp_pdf.clarity_score is not None and resp_pdf.clarity_score.overall_score < 65
    assert resp_pdf.clarity_score.grade != "Ready"

    miss_text_low = " ".join(m.name.lower() for m in resp_pdf.missing)
    q_text_low = " ".join(f"{q.related_to} {q.question}".lower() for q in resp_pdf.clarification_questions)
    assert "shipping" not in miss_text_low and "product variant" not in miss_text_low, resp_pdf.missing
    assert "shipping" not in q_text_low and "product variant" not in q_text_low and "delivery region" not in q_text_low

    # 2. LLM Sanitizer blocks DB-recommendation overviews, micro-budgets, fragments, & out-of-domain shipping/variant questions
    corrupt_llm = {
        "confirmed": [
            {"id": "c1", "name": "College Library Management System", "status": "Confirmed", "explanation": "Title.", "evidence": "Project Name:\nCollege Library Management System", "category": "Metadata"},
            {"id": "c2", "name": "Used to estimate", "status": "Confirmed", "explanation": "Fragment.", "evidence": "used to estimate operational scope", "category": "Feature"},
            {"id": "c3", "name": "Never plain text", "status": "Confirmed", "explanation": "Fragment.", "evidence": "never plain text", "category": "Feature"},
            {"id": "c4", "name": "The system should make these", "status": "Confirmed", "explanation": "Fragment.", "evidence": "The system should make these", "category": "Feature"},
            {"id": "c5", "name": "Budget Constraint (Rs. 9)", "status": "Confirmed", "explanation": "Fine.", "evidence": "Rs. 9", "category": "Constraint"},
            {"id": "c6", "name": "Build a relational database", "status": "Confirmed", "explanation": "DB rec.", "evidence": "Build a relational database such as PostgreSQL or MySQL", "category": "Deliverable"},
            {"id": "c7", "name": "Passwords must be hashed with bcrypt, never plain text", "status": "Confirmed", "explanation": "Security req.", "evidence": "Passwords must be hashed with bcrypt, never plain text.", "category": "Feature"},
        ],
        "unclear": [
            {"id": "u1", "name": "Unapproved Frontend Technology Options", "status": "Unclear", "explanation": "Options.", "evidence": "Frontend: React or Angular", "category": "Technical", "severity": "High"},
        ],
        "missing": [
            {"id": "m1", "name": "Shipping Rules & Delivery Regions", "status": "Missing", "explanation": "Shipping.", "category": "Scope"},
            {"id": "m2", "name": "Product Catalog, Inventory & Variant Details", "status": "Missing", "explanation": "Variants.", "category": "Scope"},
            {"id": "m3", "name": "Exact Delivery Date & Milestones", "status": "Missing", "explanation": "Timeline.", "category": "Timeline"},
        ],
        "project_brief": {
            "project_overview": "Build a relational database such as PostgreSQL or MySQL with normalized tables.",
            "constraints": ["Stated budget: Rs. 9"],
            "deliverables": ["Build a relational database"],
            "technical_requirements": ["React", "PostgreSQL"],
        },
        "deliverables": [
            {"id": "d1", "title": "Build a relational database", "evidence": "Build a relational database such as PostgreSQL or MySQL"},
        ],
        "clarification_questions": [
            {"id": "q1", "question": "Which countries/regions do you ship to?", "priority": "High", "related_to": "Shipping Rules & Delivery Regions", "reason": "Shipping."},
            {"id": "q2", "question": "Which product variants (sizes/colours) are needed?", "priority": "High", "related_to": "Product Catalog, Inventory & Variant Details", "reason": "Catalog."},
            {"id": "q3", "question": "What is the target delivery date?", "priority": "High", "related_to": "Exact Delivery Date & Milestones", "reason": "Timeline."},
        ],
    }
    san_pdf = _sanitize_and_validate_payload(corrupt_llm, doc.extracted_text, "llm", "gemini-2.5-flash", uploaded_documents=[doc])
    san_conf_names = [c.name for c in san_pdf.confirmed]
    assert "Used to estimate" not in san_conf_names
    assert "Never plain text" not in san_conf_names
    assert "The system should make these" not in san_conf_names
    assert "Budget Constraint (Rs. 9)" not in san_conf_names
    assert "Build a relational database" not in san_conf_names
    assert "College Library Management System" in san_pdf.project_brief.project_overview
    assert "relational database" not in san_pdf.project_brief.project_overview.lower()
    assert [d.title for d in san_pdf.deliverables] == ["College Library Management System"]
    assert san_pdf.project_brief.constraints == ["To be confirmed."]
    assert san_pdf.project_brief.technical_requirements == ["To be confirmed."]
    assert [m.name for m in san_pdf.missing] == ["Exact Delivery Date & Milestones"]
    san_q_text = " ".join(q.question.lower() for q in san_pdf.clarification_questions)
    assert "ship" not in san_q_text and "product variants" not in san_q_text
    assert san_pdf.clarity_score is not None and san_pdf.clarity_score.grade != "Ready"

    print("[PASS] PDF soft-wrap extraction, fragment/DB guards, micro-budget rejection, and non-commerce missing filters verified")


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
    test_document_extraction_reliability_regressions()
    test_universal_requirement_analysis_accuracy()
    test_heading_audience_and_deliverable_classification_refinements()
    test_remaining_universal_accuracy_regressions()
    test_final_critical_accuracy_corrections()
    test_universal_extraction_fragmentation_and_instructions_guards()
    test_universal_scope_boundaries_and_intelligence_calibration()
    test_project_identity_problem_tech_options_and_budget_guard_regressions()
    test_pdf_wrapping_fragment_budget_and_domain_missing_guards()


if __name__ == "__main__":
    run_all_tests()
