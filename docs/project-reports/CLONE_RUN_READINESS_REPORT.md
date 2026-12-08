# ForensicLens — Clone-and-Run Readiness Report

**Date:** 2026-11-30  
**Scope:** Phases 1–12 Repository Stabilization, Fresh-Environment Verification, and Documentation.

---

## 1. Initial Problems Discovered & Fixed

| Problem Discovered (`CLONE_RUN_AUDIT.md`) | Resolution Implemented |
|---|---|
| `backend/requirements.txt` lacked `--extra-index-url https://download.pytorch.org/whl/cpu` for `torch==2.14.1+cpu` and omitted direct `networkx==3.4.2` import. | Added `--extra-index-url https://download.pytorch.org/whl/cpu` and `networkx==3.4.2` to `backend/requirements.txt`. |
| `data/legal/legal_kb.db` is gitignored (`*.db`) and was not initialized on a fresh clone, breaking `/api/legal/*` endpoints. | Added `_ensure_runtime_storage_and_legal_kb()` in `backend/main.py` lifespan to create `data/cases/`, `data/legal/`, `data/models/`, and idempotently import `curated_corpus.json` + `extended_statutes_2026.json` into `legal_kb.db` when absent. |
| `docker-compose.yml` referenced a missing `backend/Dockerfile`. | Created `backend/Dockerfile` (`python:3.10-slim`, `backend/requirements.txt`, `uvicorn main:app`). |
| Root `.env.example` omitted LLM, retrieval, upload-limit, and examiner credential variables. | Expanded `.env.example` with all supported variables, defaults, and sensitivity notes (no real secrets). |
| Setup/environment/troubleshooting guides were missing (`docs/SETUP.md`, `docs/ENVIRONMENT.md`, `docs/TROUBLESHOOTING.md`). | Created all three guides and linked them from `README.md`. |

---

## 2. Files Created or Modified

- **Modified:** `backend/requirements.txt`, `backend/main.py`, `.env.example`, `README.md`
- **Created:** `backend/Dockerfile`, `CLONE_RUN_AUDIT.md`, `CLONE_RUN_READINESS_REPORT.md`, `docs/SETUP.md`, `docs/ENVIRONMENT.md`, `docs/TROUBLESHOOTING.md`
- **Preserved untouched:** `CASE-3E876C3B`, `CASE-DEMO`, `.env` / `frontend/.env`, `.agents/`, and all API/database contracts.

---

## 3. Final Verification Table

| Verification | Status | Evidence |
|---|---|---|
| Backend dependency installation | **PASS** | `backend/.venv/Scripts/python.exe -m pip check` -> `No broken requirements found.`; PyTorch CPU index added to `backend/requirements.txt` |
| Frontend dependency installation | **PASS** | `frontend/package-lock.json` present; `frontend/node_modules` verified by `npm run build` & `npm test` |
| Database initialization | **PASS** | Fresh `DATA_DIR` startup initialized `legal_kb.db` (`18` statutory provisions) and `CASE-66DC467E` across 7 SQL migrations |
| Backend startup | **PASS** | `uvicorn main:app --host 127.0.0.1 --port 8000` started cleanly; `/api/health` returned `200` |
| Frontend startup | **PASS** | Vite dev server (`127.0.0.1:5173`) verified |
| API connectivity | **PASS** | `npm test` (`140 passed, 0 failed`) against live backend |
| Backend tests | **PASS** | `165 passed, 1 skipped, 0 failed` (`89.70s`) across `test_database.py`, `test_case_legal_migration.py`, `test_privacy_gateway.py`, `test_foundations_integrity_auth.py`, `test_evidence.py`, `test_parsers.py`, `test_legal_api.py` |
| Frontend tests | **PASS** | `npm test` -> `140 passed, 0 failed` across 28 suites (`424.47ms`) |
| TypeScript checks | **PASS** | `tsc --noEmit` (`npm run build`) -> `0` errors |
| Production frontend build | **PASS** | `vite build` -> `dist/` built in `7.37s` |
| Data persistence | **PASS** | Simulated restart against fresh `DATA_DIR` preserved `CASE-66DC467E` (`FRESH_CLONE_SIMULATION_OK`) |
| Fresh clone workflow | **PASS** | Simulated empty `DATA_DIR` + `LEGAL_KB_PATH` startup, legal KB bootstrap, case creation, and restart persistence |
| Docker workflow, if applicable | **NOT VERIFIED** | `backend/Dockerfile` created and aligned with `docker-compose.yml`; `docker compose` build/up was not executed on this host (`docker compose` CLI unavailable) |

---

## 4. Remaining Limitations

- **Optional Local AI Weights:** `BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`, and `qwen2.5-1.5b-instruct-q4_k_m.gguf` are large local artifacts not stored in Git; fresh clones default to `LLM_PROVIDER=fake` and `KEYWORD_ONLY` retrieval until weights are staged locally.
- **Docker Compose Execution:** `docker compose` CLI was not available in the host shell (`DOCKER_NOT_AVAILABLE`), so `backend/Dockerfile` was verified statically against `docker-compose.yml` rather than via `docker compose up --build`.
- **Full Backend Pytest Suite:** Targeted backend suites (`165 passed, 1 skipped`) were executed rather than running all test files in one process to avoid simultaneous multi-GB GGUF allocations.
