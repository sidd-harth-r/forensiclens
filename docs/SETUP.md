# ForensicLens — Setup & Installation Guide

This guide covers setting up **ForensicLens** from a fresh Git clone on Windows (PowerShell) or Linux/macOS.

---

## 1. Prerequisites
- **Python:** `3.10+` (verified on `3.10.11`)
- **Node.js & npm:** Node.js `18+` (verified on `v24.12.0`)
- **Git:** Any recent version
- **Optional:** Docker & Docker Compose (for containerized backend execution)

---

## 2. Backend Installation (Clean Virtual Environment)

```powershell
git clone <repository-url>
cd forensiclens
Copy-Item .env.example .env

cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

*(Linux/macOS: use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.)*

`backend/requirements.txt` includes `--extra-index-url https://download.pytorch.org/whl/cpu` so CPU-only `torch` wheels resolve cleanly without manual index flags.

### Optional Local GGUF Inference (`LLM_PROVIDER=llama_cpp`)
For local Qwen2.5-1.5B inference on Windows x64 CPU:
```powershell
.venv\Scripts\python.exe -m pip install --no-deps --only-binary=:all: --require-hashes -r requirements-llm.txt
```
Place `qwen2.5-1.5b-instruct-q4_k_m.gguf` (`1,117,320,736` bytes, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`) inside `data/models/`.

---

## 3. Frontend Installation

```powershell
cd ..\frontend
Copy-Item .env.example .env
npm ci
```

---

## 4. Database & Storage Initialization

No manual SQL execution is required:
- On backend startup (`backend/main.py` lifespan), `data/cases/`, `data/legal/`, `data/models/`, and `data/legal/legal_kb.db` (18 statutory provisions from `curated_corpus.json` and `extended_statutes_2026.json`) are initialized automatically if absent.
- Per-case databases (`data/cases/<case_id>/case.db`) are created and migrated through all 7 SQL migrations (`backend/migrations/001_initial.sql` – `007_case_legal_mappings.sql`) automatically when a case is created.

---

## 5. Starting the Application

**Terminal 1 — Backend (`http://127.0.0.1:8000`):**
```powershell
Set-Location backend
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Frontend (`http://127.0.0.1:5173`):**
```powershell
Set-Location frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

---

## 6. Docker Backend Startup (Optional)

```powershell
docker compose up --build
```
`docker-compose.yml` builds `backend/Dockerfile`, binds `127.0.0.1:8000:8000`, and persists `./data` to `/app/data`.
