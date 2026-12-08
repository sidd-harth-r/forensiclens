# ForensicLens — Clone-and-Run Repository Audit

**Audit Date:** 2026-11-30  
**Scope:** Phase 1 read-only inspection of repository structure, dependencies, environment config, database/storage initialization, Docker, security, and tests.

---

## 1. Current Repository Structure & Architecture

- **Backend (`backend/`):** Python 3.10.11 + FastAPI (`main.py`), 16 API routers under `backend/app/api/`, SQLite + FTS5 per-case databases (`data/cases/<case_id>/case.db`) initialized via 7 ordered SQL migrations (`backend/migrations/001_initial.sql` through `007_case_legal_mappings.sql`), ChromaDB embedded vector store, `sentence-transformers` (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`), optional `llama-cpp-python` (`Qwen2.5-1.5B-Instruct Q4_K_M`), SHA-256-CTR + HMAC-SHA256 privacy vault, and hash-chained `audit_records`.
- **Frontend (`frontend/`):** React 18.3 + TypeScript 5.6 + Vite 6.0 + Tailwind CSS 3.4, centralized typed client (`src/services/apiClient.ts`), `frontend/package-lock.json` present.
- **Data (`data/`):** `data/cases/.gitkeep` and `data/models/.gitkeep` tracked; `*.db` and `data/cases/*`, `data/models/*` gitignored.

---

## 2. Dependency Inventory

- **System Prerequisites:** Python 3.10+, Node.js 18+ / npm, Git, optional Docker / Docker Compose.
- **Backend (`backend/requirements.txt`):** `fastapi==0.162.0`, `uvicorn==0.54.0`, `pydantic==2.14.2`, `python-multipart==0.0.32`, `chromadb==1.5.9`, `sentence-transformers==6.2.0`, `torch==2.14.1+cpu`, `transformers==5.20.2`, `numpy==2.2.6`, `pytest==9.2.0`, `httpx==0.28.1`.
- **Optional Local LLM (`backend/requirements-llm.txt`):** `llama-cpp-python==0.3.19`, `diskcache==5.6.3` (Windows CPU wheel hashes).
- **Frontend (`frontend/package.json` + `package-lock.json`):** React `18.3.1`, `react-router-dom` `6.28.0`, `lucide-react` `0.468.0`, `sonner` `1.7.1`, `tailwindcss` `3.4.16`, `typescript` `5.6.3`, `vite` `6.0.1`.

---

## 3. Audit Findings

### Confirmed Problems (Blockers for a Fresh Clone)
1. **`backend/requirements.txt` missing PyTorch CPU index URL & explicit `networkx`:**
   - `torch==2.14.1+cpu` cannot be resolved from default PyPI (`pypi.org`) without `--extra-index-url https://download.pytorch.org/whl/cpu`. A clean `pip install -r requirements.txt` would fail.
   - `networkx` (`3.4.2`) is imported directly by `backend/app/retrieval/graph.py` but omitted from `backend/requirements.txt`.
2. **`data/legal/legal_kb.db` missing on a fresh clone:**
   - `*.db` is gitignored, so `data/legal/legal_kb.db` does not exist after `git clone`.
   - `backend/main.py` lifespan does not auto-initialize `data/legal/legal_kb.db` or ensure `data/cases`, `data/legal`, `data/models` exist, causing `/api/legal/*` endpoints to fail with `FileNotFoundError` on a fresh clone.
3. **`backend/Dockerfile` missing:**
   - `docker-compose.yml` references `dockerfile: backend/Dockerfile`, which does not exist in the repository.
4. **Incomplete `.env.example`:**
   - Root `.env.example` omits `LLM_PROVIDER`, `LLM_MODELS_DIR`, `LLM_MODEL_PATH`, `LLM_MODEL_SHA256`, `LLM_TIMEOUT_SECONDS`, `LLM_RETAIN_RAW_OUTPUT`, `FORENSICLENS_EXAMINER_TOKENS`, `FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS`, `FORENSICLENS_API_TOKEN`, `REQUIRE_AUTH`, `ENVIRONMENT`, `MAX_UPLOAD_BYTES`, `EMBEDDING_MODEL`, `RERANKER_MODEL`, and `OFFLINE_MODE`.
5. **Missing setup sub-docs required by Phase 10:**
   - `docs/SETUP.md`, `docs/ENVIRONMENT.md`, and `docs/TROUBLESHOOTING.md` do not exist yet.

### Already Working Components
- **Per-Case SQLite Migrations (`backend/app/cases/database.py`):** 7 ordered SQL migrations (`001`–`007`) with FTS5 validation, foreign key enforcement, and schema version tracking.
- **Project-Relative Path Resolution (`backend/app/config.py`):** `PROJECT_ROOT` resolves dynamically from `__file__`, avoiding hardcoded developer paths.
- **Default Offline-Safe LLM Provider (`fake`):** `get_llm_settings()` defaults `LLM_PROVIDER` to `"fake"`, allowing startup and tests without GGUF weights.
- **Frontend Proxy & API Config (`frontend/vite.config.ts`, `frontend/.env.example`):** Proxies `/api` and `/health` to `127.0.0.1:8000` and supports `VITE_API_BASE_URL`.
- **Git Exclusions (`.gitignore`):** Properly excludes `.env`, `.venv/`, `node_modules/`, `data/cases/*`, `data/models/*`, `*.db`, `*.log`, and `frontend/dist/`.

### Potential Risks / Verification Needed
- **Clean-environment `pip install` & fresh-clone startup:** Must be verified in a fresh Python virtual environment and isolated temporary directory with empty `data/`.
- **Optional BGE / GGUF weights:** Must fail clearly with HTTP 503 (`ModelNotReadyError`) without crashing unrelated endpoints when weights are not yet staged.
- **Vite dev port consistency:** `vite.config.ts` defaults to `3000`, while docs use `5173` (both are allowed by `backend/main.py` CORS).

---

## 4. Exact Minimal Changes Required

1. Add `--extra-index-url https://download.pytorch.org/whl/cpu` and `networkx==3.4.2` to `backend/requirements.txt`.
2. Add idempotent storage directory creation (`data/cases`, `data/legal`, `data/models`) and `legal_kb.db` auto-initialization (from `curated_corpus.json` and `extended_statutes_2026.json` when missing) inside `backend/main.py` lifespan.
3. Expand root `.env.example` with all supported variables and clear comments (no real secrets).
4. Create `backend/Dockerfile` matching `docker-compose.yml` (`python:3.10-slim`, `requirements.txt`, `uvicorn main:app`).
5. Update `README.md` and create `docs/SETUP.md`, `docs/ENVIRONMENT.md`, `docs/TROUBLESHOOTING.md`.
6. Execute full clean-environment & fresh-clone acceptance tests, then write `CLONE_RUN_READINESS_REPORT.md`.
