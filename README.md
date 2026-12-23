# BriefReady — AI-Powered Project Requirement Clarification & Scope Management

> **"Don't start building on assumptions. Start with clarity."**

BriefReady helps freelancers, software developers, small engineering teams, and project managers transform ambiguous client requests into structured, evidence-backed clarity before writing a single line of code.

---

## Core Principle

**Never convert assumptions into confirmed facts.**

Every confirmed requirement and unclear expectation is backed by a verified verbatim substring from the original client message. Unavailable brief fields remain explicitly marked `"To be confirmed."`, and AI-suggested risks or dependencies are clearly labeled as **advisory** rather than confirmed scope.

---

## Key Features

1. **3-Way Requirement Analysis** — Separates **Confirmed** facts, **Unclear** expectations, and **Missing** scope with inline verbatim evidence highlighting.
2. **Deterministic Clarity Score (0–100)** — Evaluates 7 weighted dimensions (Product Definition, Feature Specificity, Target Audience, Platform Specification, Budget Clarity, Timeline Clarity, Deliverable Clarity) with actionable recommendations.
3. **Requirement Conflict Detection** — Flags contradictions (e.g., large scope vs. compressed deadlines, limited budget vs. complex platforms, private dashboards without login) with supporting verbatim evidence.
4. **Advisory Missing Dependencies** — Surfaces likely implied technical/operational needs (password recovery, payment webhooks, RBAC, cloud storage) without promoting them to confirmed scope.
5. **Project Feasibility & Risk Analysis** — Classifies Overall, Timeline, Budget, Technical Complexity, and Dependency risks (`Low` / `Medium` / `High`) with explainable drivers and next steps.
6. **Scope Creep Detection Engine (`POST /api/scope-check`)** — Compares follow-up client messages against the saved baseline to flag new platforms, integrations, features, and timeline/budget changes with qualitative impact.
7. **Interactive Client Q&A** — Prioritised (`High` / `Medium` / `Low`) clarification questions where users can record, edit, and delete confirmed client answers and track `Resolved by Client` status.
8. **Project Decision & Change History** — Chronological, filterable audit log per `analysisId` capturing initial analysis, client answers, brief edits, deliverable updates, scope checks, and manual decisions.
9. **Client-Ready PDF Export** — Lazy-loaded `jsPDF` generator producing multi-page branded A4 reports containing confirmed scope, gaps, conflicts, feasibility, Q&A answers, scope creep findings, and decision history.
10. **Versioned `localStorage` Persistence** — Persists analyses, edits, checklist progress, answers, scope checks, and decision logs across browser reloads with strict per-analysis isolation.

---

## Tech Stack

- **Frontend:** React 18, Vite 7, Tailwind CSS, Lucide Icons, jsPDF + jsPDF-AutoTable (lazy-loaded)
- **Backend:** Python, FastAPI, Pydantic v2, HTTPX, Uvicorn
- **AI Layer:** Structured LLM JSON extraction (`GEMINI_API_KEY` or `OPENAI_API_KEY`) with bounded retries (HTTP 429/503), strict Python verbatim-evidence verification, and a transparent deterministic Rule-Based Demo Analyzer fallback when no LLM API key is configured.

---

## Project Structure

```text
briefready/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── analyzer.py      # LLM integration + retry/fallback + evidence verifier
│   │   ├── intelligence.py  # Clarity score (0-100), conflict, dependency & feasibility engine
│   │   ├── scope_creep.py   # Follow-up message vs baseline scope creep analyzer
│   │   ├── main.py          # FastAPI app, CORS, rate limiting, /api/health, /api/analyze, /api/scope-check, SPA serving
│   │   ├── prompts.py       # Structured extraction & scope-check prompts
│   │   └── schemas.py       # Pydantic request & response models
│   ├── tests/
│   │   ├── test_analyzer.py # Unit & scenario tests (Steps 1–4)
│   │   └── test_http_e2e.py # Live HTTP, validation, and rate-limit tests
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/analyzeClient.js
│   │   ├── components/
│   │   │   ├── LandingPage.jsx
│   │   │   ├── Workspace.jsx
│   │   │   ├── Logo.jsx
│   │   │   ├── Toast.jsx
│   │   │   └── workspace/
│   │   │       ├── RequestInput.jsx
│   │   │       ├── EvidenceHighlighter.jsx
│   │   │       ├── IntelligenceSummary.jsx
│   │   │       ├── ResultsDashboard.jsx
│   │   │       ├── ProjectBriefPanel.jsx
│   │   │       ├── DeliverablesChecklist.jsx
│   │   │       ├── ClarificationQuestionsPanel.jsx
│   │   │       ├── ScopeCreepPanel.jsx
│   │   │       └── DecisionHistoryPanel.jsx
│   │   ├── data/samples.js
│   │   ├── utils/
│   │   │   ├── clipboard.js
│   │   │   ├── evidence.js
│   │   │   ├── pdfExport.js
│   │   │   └── storage.js
│   │   ├── App.jsx
│   │   ├── index.css
│   │   └── main.jsx
│   ├── tests/
│   │   ├── step1_verification.mjs
│   │   ├── step5_verification.mjs
│   │   └── step6_pdf_verification.mjs
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   ├── tailwind.config.js
│   └── vite.config.js
├── .dockerignore
├── .gitignore
├── Dockerfile
├── render.yaml
└── README.md
```

---

## Local Development Setup

### 1. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Optional: add GEMINI_API_KEY or OPENAI_API_KEY inside backend/.env
uvicorn app.main:app --reload --port 8000
```

- Health Check: `GET http://localhost:8000/api/health`
- API Docs: `http://localhost:8000/docs`

### 2. Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

### 3. Production Single-Server Run (Local)

```bash
cd frontend && npm run build
cd ../backend && uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` to test the exact production bundle served by FastAPI.

---

## API Endpoints

- `GET /api/health` — Returns service status, active `analysis_mode` (`llm` or `rule_based_fallback`), and `provider_info` without exposing API keys.
- `POST /api/analyze` — Accepts `{ "project_request": "..." }` and returns `confirmed`, `unclear`, `missing`, `project_brief`, `deliverables`, `clarification_questions`, `clarity_score`, `conflicts`, `missing_dependencies`, and `feasibility_analysis`.
- `POST /api/scope-check` — Accepts `{ "original_request", "confirmed_scope", "original_timeline", "original_budget", "follow_up_message" }` and returns detected scope additions, expansions, contradictions, and qualitative impacts.

---

## Running Tests

```bash
# Backend unit + scenario + HTTP E2E tests
python backend/tests/test_analyzer.py
python backend/tests/test_http_e2e.py

# Frontend unit & PDF verification tests
node frontend/tests/step1_verification.mjs
node frontend/tests/step5_verification.mjs
node frontend/tests/step6_pdf_verification.mjs

# Production frontend build
cd frontend && npm run build
```

---

## Public Deployment on Render (Docker — Recommended)

`Dockerfile` (Node 20 frontend build + Python 3.12 FastAPI runtime) and `render.yaml` are pre-configured so both the UI and API deploy on a single public URL:

1. Push this project to a GitHub repository (make sure `.env` is never committed; `.gitignore` excludes it).
2. Log in to [Render](https://render.com) -> **New +** -> **Blueprint** (or **Web Service**) -> connect your GitHub repository.
3. Confirm **Docker** runtime is selected (`Dockerfile` at repo root).
4. Under **Environment Variables**, optionally add:
   - `GEMINI_API_KEY` (recommended) or `OPENAI_API_KEY` — stored strictly server-side.
   - If omitted, BriefReady automatically and transparently runs in **Demo Rule-Based Analyzer** mode.
5. Deploy and wait for `/api/health` to turn green, then test the live public URL in an Incognito browser window.

### Demo & Presentation Tips (Screenshots Guidance)
For hackathon submission decks, capture screenshots of:
1. Landing page hero transformation card (`Turn Unclear Ideas Into Clear Project Briefs.`).
2. Results Dashboard showing the **Original Request Evidence Map**, **Clarity Score**, **Conflict Alerts**, and **Confirmed / Unclear / Missing** cards.
3. **Project Feasibility & Risk Analysis** panel.
4. **Scope Creep Detection Engine** comparison & **Decision History** timeline.
5. Downloaded **Client-Ready PDF** report open in a PDF viewer.
