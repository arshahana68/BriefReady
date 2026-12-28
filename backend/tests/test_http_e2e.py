import os
import subprocess
import sys
import time
from pathlib import Path

import httpx


def _wait_for_server(client: httpx.Client, timeout_seconds: float = 25.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            resp = client.get("/api/health")
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError("Uvicorn server failed to start within timeout.")


def main() -> None:
    import tempfile

    backend_dir = Path(__file__).resolve().parent.parent
    tmp_projects_dir = tempfile.TemporaryDirectory()
    server_env = os.environ.copy()
    server_env["BRIEFREADY_PROJECTS_FILE"] = str(Path(tmp_projects_dir.name) / "e2e_projects.json")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8011"],
        cwd=str(backend_dir),
        env=server_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        client = httpx.Client(base_url="http://127.0.0.1:8011", timeout=10.0)
        _wait_for_server(client)

        health = client.get("/api/health")
        assert health.status_code == 200
        print("HEALTH:", health.status_code, health.json())

        root_page = client.get("/")
        assert root_page.status_code == 200
        assert "BriefReady" in root_page.text
        print("FRONTEND_SERVED:", root_page.status_code, len(root_page.text), "bytes")

        tests = [
            "Build a modern e-commerce website with payment functionality. Complete it ASAP.",
            "Create a student management system with login, attendance tracking and a dashboard.",
            "Develop a portfolio website for a photographer with an image gallery and contact form.",
        ]
        for idx, req_text in enumerate(tests, start=1):
            resp = client.post("/api/analyze", json={"project_request": req_text})
            assert resp.status_code == 200
            data = resp.json()
            assert data["project_brief"]["timeline"] == "To be confirmed."
            print(
                f"TEST_{idx}: status={resp.status_code} | "
                f"confirmed={[c['name'] for c in data['confirmed']]} | "
                f"unclear={[u['name'] for u in data['unclear']]} | "
                f"missing={len(data['missing'])} | "
                f"deliverables={[d['title'] for d in data['deliverables']]} | "
                f"questions={len(data['clarification_questions'])}"
            )

        empty_resp = client.post("/api/analyze", json={"project_request": "   "})
        assert empty_resp.status_code == 422
        print("EMPTY_SUBMISSION_STATUS:", empty_resp.status_code)

        # Verify Step 2 intelligence payload over HTTP
        intel_resp = client.post(
            "/api/analyze",
            json={"project_request": "Large marketplace with a three-day deadline and $200 budget."},
        )
        assert intel_resp.status_code == 200
        intel_data = intel_resp.json()
        assert intel_data["clarity_score"] is not None
        assert 0 <= intel_data["clarity_score"]["overall_score"] <= 100
        assert len(intel_data["conflicts"]) >= 2
        assert len(intel_data["missing_dependencies"]) >= 1
        assert all(dep["is_confirmed"] is False for dep in intel_data["missing_dependencies"])
        assert intel_data["feasibility_analysis"] is not None
        assert intel_data["feasibility_analysis"]["overall_risk"] == "High"
        assert intel_data["feasibility_analysis"]["timeline_risk"]["level"] == "High"
        assert intel_data["feasibility_analysis"]["budget_risk"]["level"] == "High"
        assert intel_data["acceptance_recommendation"] is not None
        assert intel_data["acceptance_recommendation"]["decision"] == "High Risk"
        assert len(intel_data["acceptance_recommendation"]["top_risks"]) == 3
        print(
            "STEP2_3_AND_PHASE8_HTTP_VERIFIED:",
            f"score={intel_data['clarity_score']['overall_score']}",
            f"conflicts={len(intel_data['conflicts'])}",
            f"deps={len(intel_data['missing_dependencies'])}",
            f"overall_risk={intel_data['feasibility_analysis']['overall_risk']}",
            f"decision={intel_data['acceptance_recommendation']['decision']}",
        )

        # Verify Step 4 POST /api/scope-check endpoint
        sc_resp = client.post(
            "/api/scope-check",
            json={
                "original_request": "Build a modern e-commerce website with payment functionality.",
                "confirmed_scope": ["E-commerce website", "Payment functionality"],
                "original_timeline": "To be confirmed.",
                "original_budget": "To be confirmed.",
                "follow_up_message": "Can we also build an Android app and AI chatbot?",
            },
        )
        assert sc_resp.status_code == 200
        sc_data = sc_resp.json()
        assert sc_data["scope_creep_detected"] is True
        assert sc_data["overall_creep_risk"] == "High"
        assert len(sc_data["changes"]) >= 2

        sc_none = client.post(
            "/api/scope-check",
            json={
                "original_request": "Build a modern e-commerce website with payment functionality.",
                "confirmed_scope": ["E-commerce website", "Payment functionality"],
                "follow_up_message": "Sounds good, please proceed as discussed.",
            },
        )
        assert sc_none.status_code == 200
        assert sc_none.json()["scope_creep_detected"] is False
        assert sc_none.json()["overall_creep_risk"] == "None"
        print(
            "STEP4_HTTP_SCOPE_CHECK_VERIFIED:",
            f"detected={len(sc_data['changes'])}",
            f"no_change_ok={not sc_none.json()['scope_creep_detected']}",
        )

        # Verify Phase 9 POST /api/negotiate endpoint
        neg_resp = client.post(
            "/api/negotiate",
            json={
                "original_request": "Build a modern e-commerce website with payment functionality.",
                "scenario": "added_scope",
                "tone": "firm",
                "confirmed_scope": ["E-commerce website", "Payment functionality"],
                "scope_changes": [
                    {
                        "description": "Android mobile app",
                        "category": "New Platform",
                        "severity": "High",
                        "evidence": "Android app",
                        "timeline_impact": "Extends delivery schedule significantly.",
                        "budget_impact": "Increases engineering scope.",
                    }
                ],
                "follow_up_message": "Can we also build an Android app?",
            },
        )
        assert neg_resp.status_code == 200
        neg_data = neg_resp.json()
        assert neg_data["draft"]["scenario"] == "added_scope"
        assert neg_data["draft"]["tone"] == "firm"
        assert "Android app" in neg_data["draft"]["evidence_used"]
        assert "$" not in neg_data["draft"]["message"]
        print(
            "PHASE9_HTTP_NEGOTIATE_VERIFIED:",
            f"scenario={neg_data['draft']['scenario']}",
            f"evidence={neg_data['draft']['evidence_used']}",
        )

        # Verify Phase 10 Connected Client <-> Creator Workflow endpoints
        proj_resp = client.post(
            "/api/projects",
            json={
                "client_name": "Nova Bakery",
                "project_request": "Build a modern e-commerce website with payment functionality. Complete it ASAP.",
            },
        )
        assert proj_resp.status_code == 200
        proj_data = proj_resp.json()
        p_code = proj_data["project_code"]
        assert p_code.startswith("BR-")
        assert proj_data["client_name"] == "Nova Bakery"
        first_qid = proj_data["analysis"]["clarification_questions"][0]["id"]

        # Client submits clarification answers
        ans_resp = client.post(
            f"/api/projects/{p_code}/answers",
            json={
                "responder": "Client",
                "answers": [{"question_id": first_qid, "answer": "Stripe only, target launch July 10"}],
            },
        )
        assert ans_resp.status_code == 200
        ans_data = ans_resp.json()
        assert ans_data["answers"][first_qid]["answer"] == "Stripe only, target launch July 10"
        assert ans_data["status"] == "Client Clarifications Received"

        # Creator lists & fetches connected project
        list_resp = client.get("/api/projects")
        assert list_resp.status_code == 200
        listed = list_resp.json()
        assert any(item["project_code"] == p_code and item["answered_count"] == 1 for item in listed)
        get_resp = client.get(f"/api/projects/{p_code}")
        assert get_resp.status_code == 200
        assert get_resp.json()["answers"][first_qid]["answered_by"] == "Client"
        # Verify Client answers dynamically update Project Brief, Dashboard Counts & Clarity Score
        ans_resp_2 = client.post(
            f"/api/projects/{p_code}/answers",
            json={
                "responder": "Client",
                "answers": [
                    {"question_id": q["id"], "answer": (
                        "Launch by July 20, 2026" if any(k in q["related_to"].lower() for k in ("timeline", "delivery date", "urgency", "asap"))
                        else "$4,000 fixed budget" if "Budget" in q["related_to"]
                        else "Next.js with Stripe on Vercel" if "Technical" in q["related_to"] or "Payment" in q["related_to"]
                        else "Client will provide all photos and brand copy" if "Responsibilities" in q["related_to"]
                        else f"Confirmed details for {q['related_to']}"
                    )}
                    for q in proj_data["analysis"]["clarification_questions"]
                ],
            },
        )
        assert ans_resp_2.status_code == 200
        synced_proj = ans_resp_2.json()
        assert synced_proj["status"] == "All Questions Answered"
        assert len(synced_proj["analysis"]["missing"]) == 0
        assert len(synced_proj["analysis"]["unclear"]) == 0
        assert len(synced_proj["analysis"]["confirmed"]) > len(proj_data["analysis"]["confirmed"])
        assert synced_proj["analysis"]["clarity_score"]["overall_score"] > proj_data["analysis"]["clarity_score"]["overall_score"]
        assert "July 20, 2026" in synced_proj["analysis"]["project_brief"]["timeline"]
        assert any("$4,000" in c for c in synced_proj["analysis"]["project_brief"]["constraints"])
        assert client.get("/api/projects/BR-NOPE99").status_code == 404
        print(
            f"PHASE10_HTTP_CONNECTED_WORKFLOW_VERIFIED: code={p_code}, "
            f"missing={len(proj_data['analysis']['missing'])}->{len(synced_proj['analysis']['missing'])}, "
            f"clarity={proj_data['analysis']['clarity_score']['overall_score']}->{synced_proj['analysis']['clarity_score']['overall_score']}"
        )

        # Verify Phase 11 Document Extraction, Combined Analysis & Client Portal Document Persistence
        txt_upload = client.post(
            "/api/documents/extract",
            files=[
                ("files", ("spec.txt", b"Build an e-commerce website with Stripe checkout and product catalog.", "text/plain")),
            ],
        )
        assert txt_upload.status_code == 200
        extracted_docs = txt_upload.json()["documents"]
        assert len(extracted_docs) == 1
        assert extracted_docs[0]["filename"] == "spec.txt"
        assert extracted_docs[0]["file_type"] == "txt"

        bad_ext = client.post(
            "/api/documents/extract",
            files=[("files", ("script.exe", b"MZ123", "application/octet-stream"))],
        )
        assert bad_ext.status_code == 400

        empty_doc = client.post(
            "/api/documents/extract",
            files=[("files", ("empty.txt", b"", "text/plain"))],
        )
        assert empty_doc.status_code == 422

        doc_analyze = client.post(
            "/api/analyze",
            json={
                "project_request": "Complete it ASAP.",
                "documents": extracted_docs,
            },
        )
        assert doc_analyze.status_code == 200
        doc_analyze_data = doc_analyze.json()
        assert doc_analyze_data["manual_request"] == "Complete it ASAP."
        assert len(doc_analyze_data["uploaded_documents"]) == 1
        assert any(c["source_type"] == "document" and c["source_document"] == "spec.txt" for c in doc_analyze_data["confirmed"])
        assert any(u["source_type"] == "manual" and u["evidence"] == "ASAP" for u in doc_analyze_data["unclear"])

        doc_proj = client.post(
            "/api/projects",
            json={
                "client_name": "Atlas Retail",
                "project_request": "Complete it ASAP.",
                "documents": extracted_docs,
            },
        )
        assert doc_proj.status_code == 200
        doc_code = doc_proj.json()["project_code"]
        fetched_doc_proj = client.get(f"/api/projects/{doc_code}")
        assert fetched_doc_proj.status_code == 200
        assert len(fetched_doc_proj.json()["uploaded_documents"]) == 1
        assert fetched_doc_proj.json()["manual_request"] == "Complete it ASAP."

        # Additional HTTP extraction edge-case & multi-doc Creator sync checks
        generic_txt = client.post(
            "/api/documents/extract",
            files=[("files", ("notes.txt", b"Build an admin portal with CSV export.", "binary/octet-stream"))],
        )
        assert generic_txt.status_code == 200
        assert "CSV export" in generic_txt.json()["documents"][0]["extracted_text"]

        corrupt_pdf = client.post(
            "/api/documents/extract",
            files=[("files", ("corrupt.pdf", b"%PDF-1.4\n%%invalid-body", "application/pdf"))],
        )
        assert corrupt_pdf.status_code == 422
        assert "detail" in corrupt_pdf.json()

        oversized_file = client.post(
            "/api/documents/extract",
            files=[("files", ("too_big.txt", b"a" * (5 * 1024 * 1024 + 64), "text/plain"))],
        )
        assert oversized_file.status_code == 413
        assert "detail" in oversized_file.json()

        long_docs = [
            {
                "id": f"doc-sync-{idx}",
                "filename": f"part_{idx}.txt",
                "file_type": "txt",
                "size_bytes": 16000,
                "char_count": 16000,
                "extracted_text": ("Build an e-commerce store with Stripe payments. " * 340)[:16000],
            }
            for idx in range(3)
        ]
        long_analyze = client.post(
            "/api/analyze",
            json={"project_request": "Complete it neatly.", "documents": long_docs},
        )
        assert long_analyze.status_code == 200
        long_sync = client.post(
            "/api/projects/sync",
            json={
                "project_request": long_analyze.json()["original_request"],
                "manual_request": long_analyze.json()["manual_request"],
                "uploaded_documents": long_docs,
                "client_name": "Long Spec Client",
                "analysis": long_analyze.json(),
            },
        )
        assert long_sync.status_code == 200
        assert long_sync.json()["project_code"].startswith("BR-")

        print(f"PHASE11_HTTP_DOCUMENTS_VERIFIED: doc=spec.txt, project_code={doc_code}")
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        tmp_projects_dir.cleanup()

    # Verify HTTP 429 rate-limit behavior with tight threshold in an isolated server
    env = os.environ.copy()
    env["RATE_LIMIT_ENABLED"] = "true"
    env["RATE_LIMIT_MAX_REQUESTS"] = "2"
    env["RATE_LIMIT_WINDOW_SECONDS"] = "60"
    rl_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8012"],
        cwd=str(backend_dir),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        rl_client = httpx.Client(base_url="http://127.0.0.1:8012", timeout=10.0)
        _wait_for_server(rl_client)
        r1 = rl_client.post("/api/analyze", json={"project_request": "Build a blog site."})
        r2 = rl_client.post("/api/analyze", json={"project_request": "Build a blog site."})
        r3 = rl_client.post("/api/analyze", json={"project_request": "Build a blog site."})
        assert r1.status_code == 200 and r2.status_code == 200
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers
        assert rl_client.get("/api/health").status_code == 200
        print("RATE_LIMIT_429_VERIFIED:", r3.status_code, r3.json())
    finally:
        rl_proc.terminate()
        rl_proc.wait(timeout=5)


if __name__ == "__main__":
    main()
