import json
import os
import re
import secrets
import string
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .reconcile import reconcile_analysis_with_answers
from .schemas import (
    AnalyzeResponse,
    ConnectedAnswerRecord,
    ConnectedProjectDetail,
    ConnectedProjectSummary,
    UploadedDocumentPayload,
)

DEFAULT_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "connected_projects.json"
MAX_STORED_PROJECTS = 150
_LOCK = threading.Lock()


def _store_path() -> Path:
    custom = os.getenv("BRIEFREADY_PROJECTS_FILE", "").strip()
    return Path(custom) if custom else DEFAULT_STORE_PATH


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _generate_project_code(existing_codes: set[str]) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(25):
        suffix = "".join(secrets.choice(alphabet) for _ in range(6))
        code = f"BR-{suffix}"
        if code not in existing_codes:
            return code
    return f"BR-{secrets.token_hex(4).upper()}"


def _read_store() -> Dict[str, Any]:
    path = _store_path()
    if not path.exists():
        return {"projects": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("projects"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"projects": {}}


def _write_store(data: Dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Trim oldest projects cleanly if store grows large
    projects = data.get("projects", {})
    if len(projects) > MAX_STORED_PROJECTS:
        ordered = sorted(
            projects.items(),
            key=lambda kv: kv[1].get("updated_at", ""),
            reverse=True,
        )[:MAX_STORED_PROJECTS]
        data = {"projects": dict(ordered)}

    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def _derive_project_title(client_name: Optional[str], original_request: str, analysis: AnalyzeResponse) -> str:
    base = ""
    for item in analysis.confirmed:
        if (item.category or "").lower() != "metadata":
            continue
        m = re.match(
            r"^Project Metadata:\s*(?:Project\s+(?:Name|Title)|Title|Document\s+Title|System\s+Name|Application\s+Name|Product\s+Name|Solution\s+Name)\s*\((.+)\)$",
            item.name.strip(),
            flags=re.IGNORECASE,
        )
        if m and m.group(1).strip():
            base = m.group(1).strip()
            break
        if item.evidence:
            ev_single = re.sub(r"\s+", " ", item.evidence.strip())
            if re.match(
                r"^(?:Project\s+(?:Name|Title)|Title|Document\s+Title|System\s+Name|Application\s+Name|Product\s+Name|Solution\s+Name)\s*[:\-]\s*(.+)$",
                ev_single,
                flags=re.IGNORECASE,
            ):
                base = item.name.strip()
                break
    if not base and analysis.deliverables:
        base = analysis.deliverables[0].title.strip()
    if not base:
        non_meta = [
            c for c in analysis.confirmed if (c.category or "").lower() != "metadata" and not c.name.strip().startswith("Project Metadata:")
        ]
        if non_meta:
            base = non_meta[0].name.strip()
    if not base:
        snippet = original_request.strip().splitlines()[0]
        base = f"{snippet[:48].rstrip()}..." if len(snippet) > 50 else snippet
    if client_name and client_name.strip():
        return f"{client_name.strip()} — {base}"
    return base or "Client Project Submission"


def _compute_workflow_status(
    analysis: AnalyzeResponse,
    answers: Dict[str, ConnectedAnswerRecord],
) -> str:
    total_q = len(analysis.clarification_questions)
    answered_q = sum(
        1
        for q in analysis.clarification_questions
        if q.id in answers and answers[q.id].answer.strip()
    )
    if total_q > 0 and answered_q >= total_q:
        return "All Questions Answered"
    if answered_q > 0:
        return "Client Clarifications Received"
    return "Awaiting Client Clarification"


def _to_summary(detail: ConnectedProjectDetail) -> ConnectedProjectSummary:
    total_q = len(detail.analysis.clarification_questions)
    answered_q = sum(
        1
        for q in detail.analysis.clarification_questions
        if q.id in detail.answers and detail.answers[q.id].answer.strip()
    )
    decision = (
        detail.analysis.acceptance_recommendation.decision
        if detail.analysis.acceptance_recommendation
        else None
    )
    clarity_score = (
        detail.analysis.clarity_score.overall_score
        if detail.analysis.clarity_score
        else None
    )
    return ConnectedProjectSummary(
        project_code=detail.project_code,
        project_title=detail.project_title,
        client_name=detail.client_name,
        original_request=detail.original_request,
        submitted_by=detail.submitted_by,
        status=detail.status,
        answered_count=answered_q,
        total_questions=total_q,
        document_count=len(detail.uploaded_documents or []),
        decision=decision,
        clarity_score=clarity_score,
        created_at=detail.created_at,
        updated_at=detail.updated_at,
    )


def create_connected_project(
    *,
    original_request: str,
    analysis: AnalyzeResponse,
    baseline_analysis: Optional[AnalyzeResponse] = None,
    manual_request: Optional[str] = None,
    uploaded_documents: Optional[List[UploadedDocumentPayload]] = None,
    client_name: Optional[str] = None,
    project_title: Optional[str] = None,
    submitted_by: str = "Client",
    initial_answers: Optional[Dict[str, Dict[str, Any]]] = None,
    existing_code: Optional[str] = None,
) -> ConnectedProjectDetail:
    now = _now_iso()
    with _LOCK:
        store = _read_store()
        projects = store["projects"]

        if existing_code and existing_code.strip().upper() in projects:
            code = existing_code.strip().upper()
            prev = ConnectedProjectDetail.model_validate(projects[code])
            answers = dict(prev.answers)
            stored_baseline = prev.baseline_analysis or baseline_analysis or prev.analysis
        else:
            code = (
                existing_code.strip().upper()
                if existing_code and existing_code.strip()
                else _generate_project_code(set(projects.keys()))
            )
            answers = {}
            stored_baseline = baseline_analysis or analysis.model_copy(deep=True)

        if initial_answers:
            q_lookup = {q.id: q for q in stored_baseline.clarification_questions}
            for qid, raw_ans in initial_answers.items():
                ans_text = str(raw_ans.get("answer") or "").strip()
                if not ans_text or qid not in q_lookup:
                    continue
                q_obj = q_lookup[qid]
                answers[qid] = ConnectedAnswerRecord(
                    question_id=qid,
                    question=q_obj.question,
                    related_to=q_obj.related_to,
                    answer=ans_text,
                    answered_by="Creator" if str(raw_ans.get("answered_by") or "Creator") == "Creator" else "Client",
                    answered_at=str(raw_ans.get("answered_at") or now),
                    status="Answered",
                )

        reconciled_analysis = (
            reconcile_analysis_with_answers(stored_baseline, answers)
            if answers
            else analysis
        )

        resolved_title = (
            project_title.strip()
            if project_title and project_title.strip()
            else _derive_project_title(client_name, original_request, reconciled_analysis)
        )
        docs_to_store = list(
            uploaded_documents
            if uploaded_documents is not None
            else (reconciled_analysis.uploaded_documents or [])
        )
        manual_to_store = (
            manual_request
            if manual_request is not None
            else reconciled_analysis.manual_request
        )
        detail = ConnectedProjectDetail(
            project_code=code,
            project_title=resolved_title,
            client_name=client_name.strip() if client_name and client_name.strip() else None,
            original_request=original_request.strip(),
            manual_request=manual_to_store,
            uploaded_documents=docs_to_store,
            submitted_by="Creator" if submitted_by == "Creator" else "Client",
            status=_compute_workflow_status(reconciled_analysis, answers),
            analysis=reconciled_analysis,
            baseline_analysis=stored_baseline,
            answers=answers,
            created_at=now,
            updated_at=now,
        )
        projects[code] = detail.model_dump()
        _write_store(store)
        return detail


def list_connected_projects(limit: int = 30) -> List[ConnectedProjectSummary]:
    with _LOCK:
        store = _read_store()
        summaries: List[ConnectedProjectSummary] = []
        for raw in store["projects"].values():
            try:
                detail = ConnectedProjectDetail.model_validate(raw)
                summaries.append(_to_summary(detail))
            except Exception:
                continue
        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries[:limit]


def get_connected_project(project_code: str) -> Optional[ConnectedProjectDetail]:
    normalized = project_code.strip().upper()
    with _LOCK:
        store = _read_store()
        raw = store["projects"].get(normalized)
        if not raw:
            return None
        detail = ConnectedProjectDetail.model_validate(raw)
        if detail.baseline_analysis is None:
            detail.baseline_analysis = detail.analysis.model_copy(deep=True)
        # Ensure older or newly answered records always return synchronized metrics/brief
        if detail.answers:
            has_clar_items = any(
                c.source_type == "clarification" for c in detail.analysis.confirmed
            )
            if not has_clar_items:
                detail.analysis = reconcile_analysis_with_answers(
                    detail.baseline_analysis, detail.answers
                )
                detail.status = _compute_workflow_status(detail.analysis, detail.answers)
                store["projects"][normalized] = detail.model_dump()
                _write_store(store)
        return detail


def submit_connected_answers(
    project_code: str,
    *,
    submissions: List[Dict[str, str]],
    responder: str = "Client",
) -> Optional[ConnectedProjectDetail]:
    normalized = project_code.strip().upper()
    now = _now_iso()
    clean_responder = "Creator" if responder == "Creator" else "Client"
    with _LOCK:
        store = _read_store()
        raw = store["projects"].get(normalized)
        if not raw:
            return None
        detail = ConnectedProjectDetail.model_validate(raw)
        if detail.baseline_analysis is None:
            detail.baseline_analysis = detail.analysis.model_copy(deep=True)
        q_lookup = {q.id: q for q in detail.baseline_analysis.clarification_questions}
        updated = False
        for item in submissions:
            qid = str(item.get("question_id") or "").strip()
            ans_text = str(item.get("answer") or "").strip()
            if qid not in q_lookup:
                continue
            if not ans_text:
                if qid in detail.answers:
                    del detail.answers[qid]
                    updated = True
                continue
            q_obj = q_lookup[qid]
            detail.answers[qid] = ConnectedAnswerRecord(
                question_id=qid,
                question=q_obj.question,
                related_to=q_obj.related_to,
                answer=ans_text,
                answered_by=clean_responder,
                answered_at=now,
                status="Answered",
            )
            updated = True

        if updated:
            detail.analysis = reconcile_analysis_with_answers(
                detail.baseline_analysis, detail.answers
            )
            detail.status = _compute_workflow_status(detail.analysis, detail.answers)
            detail.updated_at = now
            store["projects"][normalized] = detail.model_dump()
            _write_store(store)
        return detail
