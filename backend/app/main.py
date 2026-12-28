import os
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Deque, Dict, List

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .analyzer import analyze_project_request, analyze_scope_creep, generate_negotiation_message
from .documents import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_PER_UPLOAD,
    MAX_TOTAL_UPLOAD_BYTES,
    DocumentExtractionError,
    build_combined_request_text,
    extract_document_from_bytes,
    sanitize_filename,
)
from .projects_store import (
    create_connected_project,
    get_connected_project,
    list_connected_projects,
    submit_connected_answers,
)
from .reconcile import reconcile_analysis_with_answers
from .schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ClientSubmissionRequest,
    ConnectedProjectDetail,
    ConnectedProjectSummary,
    CreatorSyncProjectRequest,
    DocumentExtractResponse,
    NegotiationRequest,
    NegotiationResponse,
    ReconcileAnalysisRequest,
    ScopeCheckRequest,
    ScopeCheckResponse,
    SubmitAnswersRequest,
)

# Load backend/.env if present
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window rate limiter per client IP."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60, enabled: bool = True):
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self.enabled = enabled
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, client_key: str, now: float | None = None) -> tuple[bool, int]:
        if not self.enabled:
            return True, 0
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        bucket = self._hits[client_key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
            return False, retry_after
        bucket.append(ts)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


def _get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    if forwarded_for:
        first_hop = forwarded_for.split(",")[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


app = FastAPI(
    title="BriefReady API",
    description="AI-Powered Project Requirement Clarification System API",
    version="1.0.0",
)

app.state.rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "30")),
    window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
    enabled=os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true",
)

# Configure CORS from environment variable
raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
)
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins if allowed_origins else ["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check():
    """Health check and active AI provider status (without exposing secrets)."""
    force_fallback = os.getenv("FORCE_FALLBACK", "false").lower() == "true"
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())

    if not force_fallback and has_gemini:
        mode = "llm"
        provider = f"Google Gemini ({os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')})"
    elif not force_fallback and has_openai:
        mode = "llm"
        provider = f"OpenAI Compatible ({os.getenv('OPENAI_MODEL', 'gpt-4o-mini')})"
    else:
        mode = "rule_based_fallback"
        provider = "Demo Rule-Based Analyzer"

    return {
        "status": "ok",
        "service": "BriefReady API",
        "analysis_mode": mode,
        "provider_info": provider,
    }


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze_endpoint(payload: AnalyzeRequest, request: Request):
    """Analyze a client project request into confirmed, unclear, missing, brief, deliverables, and questions."""
    allowed, retry_after = app.state.rate_limiter.check(_get_client_ip(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "detail": (
                    f"Rate limit exceeded. Please wait {retry_after} seconds before "
                    "submitting another analysis."
                )
            },
        )
    try:
        return await analyze_project_request(payload.project_request, documents=payload.documents)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to complete requirement analysis: {type(exc).__name__}",
        ) from exc


@app.post("/api/analyze/reconcile", response_model=AnalyzeResponse)
async def reconcile_analysis_endpoint(payload: ReconcileAnalysisRequest):
    """Re-synthesize requirement statuses, brief, deliverables, and clarity metrics from client answers."""
    answer_payload = [a.model_dump() for a in payload.answers]
    return reconcile_analysis_with_answers(payload.baseline_analysis, answer_payload)


UPLOAD_READ_CHUNK_BYTES = 256 * 1024


async def _read_upload_bounded(
    upload: UploadFile,
    *,
    filename: str,
    total_so_far: int,
) -> bytes:
    """Read an uploaded file in bounded chunks to prevent buffering oversized payloads in RAM."""
    chunks = bytearray()
    mb_limit = MAX_FILE_SIZE_BYTES // (1024 * 1024)
    mb_total = MAX_TOTAL_UPLOAD_BYTES // (1024 * 1024)

    while True:
        chunk = await upload.read(UPLOAD_READ_CHUNK_BYTES)
        if not chunk:
            break
        next_len = len(chunks) + len(chunk)
        if next_len > MAX_FILE_SIZE_BYTES:
            raise DocumentExtractionError(
                f"File '{filename}' exceeds the {mb_limit} MB per-file size limit.",
                status_code=413,
            )
        if total_so_far + next_len > MAX_TOTAL_UPLOAD_BYTES:
            raise DocumentExtractionError(
                f"Total upload size exceeds {mb_total} MB across attached files.",
                status_code=413,
            )
        chunks.extend(chunk)

    return bytes(chunks)


@app.post("/api/documents/extract", response_model=DocumentExtractResponse)
async def extract_documents_endpoint(
    request: Request,
    files: List[UploadFile] = File(...),
):
    """Securely validate and extract text from uploaded PDF, DOCX, and TXT files."""
    allowed, retry_after = app.state.rate_limiter.check(_get_client_ip(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "detail": (
                    f"Rate limit exceeded. Please wait {retry_after} seconds before "
                    "uploading additional documents."
                )
            },
        )

    if not files:
        raise HTTPException(status_code=400, detail="Please attach at least one PDF, DOCX, or TXT file.")
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files selected ({len(files)}). Maximum {MAX_FILES_PER_UPLOAD} files per upload.",
        )

    extracted_docs = []
    total_bytes = 0
    for upload in files:
        clean_name = sanitize_filename(upload.filename)
        try:
            raw_bytes = await _read_upload_bounded(
                upload,
                filename=clean_name,
                total_so_far=total_bytes,
            )
            total_bytes += len(raw_bytes)
            doc_payload = extract_document_from_bytes(
                filename=upload.filename,
                content_type=upload.content_type,
                data=raw_bytes,
                doc_id=f"doc-{uuid.uuid4().hex[:10]}",
            )
            extracted_docs.append(doc_payload)
        except DocumentExtractionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Extracted content from '{clean_name}' failed validation.",
            ) from exc
        except MemoryError as exc:
            raise HTTPException(
                status_code=413,
                detail=f"File '{clean_name}' requires too much memory to process.",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Unable to process uploaded document '{clean_name}': {type(exc).__name__}",
            ) from exc
        finally:
            await upload.close()

    return DocumentExtractResponse(documents=extracted_docs)


@app.post("/api/scope-check", response_model=ScopeCheckResponse)
async def scope_check_endpoint(payload: ScopeCheckRequest, request: Request):
    """Compare a follow-up client message against baseline requirements to detect scope creep."""
    allowed, retry_after = app.state.rate_limiter.check(_get_client_ip(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "detail": (
                    f"Rate limit exceeded. Please wait {retry_after} seconds before "
                    "submitting another scope check."
                )
            },
        )
    try:
        return await analyze_scope_creep(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to complete scope check: {type(exc).__name__}",
        ) from exc


@app.post("/api/negotiate", response_model=NegotiationResponse)
async def negotiate_endpoint(payload: NegotiationRequest, request: Request):
    """Generate a grounded, editable client negotiation message using analysis and scope-check evidence."""
    allowed, retry_after = app.state.rate_limiter.check(_get_client_ip(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "detail": (
                    f"Rate limit exceeded. Please wait {retry_after} seconds before "
                    "generating another negotiation draft."
                )
            },
        )
    try:
        return await generate_negotiation_message(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate negotiation draft: {type(exc).__name__}",
        ) from exc


@app.post("/api/projects", response_model=ConnectedProjectDetail)
async def create_client_project_endpoint(
    payload: ClientSubmissionRequest, request: Request
):
    """Client submits a project request, BriefReady analyzes it, and returns a shareable connected project."""
    allowed, retry_after = app.state.rate_limiter.check(_get_client_ip(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "detail": (
                    f"Rate limit exceeded. Please wait {retry_after} seconds before "
                    "submitting another project."
                )
            },
        )
    try:
        analysis = await analyze_project_request(
            payload.project_request,
            documents=payload.documents,
        )
        return create_connected_project(
            original_request=analysis.original_request,
            analysis=analysis,
            manual_request=payload.project_request if payload.documents else None,
            uploaded_documents=payload.documents,
            client_name=payload.client_name,
            project_title=payload.project_title,
            submitted_by="Client",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to submit client project: {type(exc).__name__}",
        ) from exc


@app.post("/api/projects/sync", response_model=ConnectedProjectDetail)
async def sync_creator_project_endpoint(payload: CreatorSyncProjectRequest):
    """Creator publishes/syncs an existing workspace analysis so a client can answer Q&A via code/link."""
    initial_map = {
        str(item.get("question_id") or ""): item
        for item in payload.initial_answers
        if item.get("question_id") and item.get("answer")
    }
    combined_req = (
        payload.project_request.strip()
        or payload.analysis.original_request
        or build_combined_request_text(payload.manual_request or "", payload.uploaded_documents)
    )
    return create_connected_project(
        original_request=combined_req,
        analysis=payload.analysis,
        baseline_analysis=payload.baseline_analysis,
        manual_request=payload.manual_request,
        uploaded_documents=payload.uploaded_documents,
        client_name=payload.client_name,
        project_title=payload.project_title,
        submitted_by="Creator",
        initial_answers=initial_map,
        existing_code=payload.existing_project_code,
    )


@app.get("/api/projects", response_model=list[ConnectedProjectSummary])
async def list_connected_projects_endpoint():
    """List connected Client & Creator projects for the workspace inbox."""
    return list_connected_projects()


@app.get("/api/projects/{project_code}", response_model=ConnectedProjectDetail)
async def get_connected_project_endpoint(project_code: str):
    """Fetch a connected Client/Creator project and its clarification Q&A answers."""
    project = get_connected_project(project_code)
    if not project:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_code}' was not found.",
        )
    return project


@app.post("/api/projects/{project_code}/answers", response_model=ConnectedProjectDetail)
async def submit_project_answers_endpoint(
    project_code: str, payload: SubmitAnswersRequest
):
    """Record client or creator clarification answers on a connected project."""
    project = submit_connected_answers(
        project_code,
        submissions=[{"question_id": a.question_id, "answer": a.answer} for a in payload.answers],
        responder=payload.responder,
    )
    if not project:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_code}' was not found.",
        )
    return project


# Optional single-server deployment: serve built frontend/dist if present
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        target = FRONTEND_DIST / full_path
        if full_path and target.exists() and target.is_file():
            return FileResponse(target)
        return FileResponse(
            FRONTEND_DIST / "index.html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
