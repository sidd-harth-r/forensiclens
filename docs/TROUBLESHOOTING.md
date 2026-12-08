# ForensicLens — Troubleshooting Guide

---

### 1. `No matching distribution found for torch==2.14.1+cpu`
- **Cause:** CPU-only PyTorch wheels (`+cpu`) are hosted on the PyTorch CPU index, not default PyPI.
- **Fix:** Ensure `backend/requirements.txt` has `--extra-index-url https://download.pytorch.org/whl/cpu` at the top, or run:
  ```powershell
  .venv\Scripts\python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
  ```

### 2. `Set-Location : Cannot find path ...\frontend\backend`
- **Cause:** Running `Set-Location backend` while your terminal is already inside `frontend/`.
- **Fix:** Return to the repository root first (`cd ..`), then `cd backend`.

### 3. `The backend did not respond in time. It may still be loading local models`
- **Cause:** The first `HYBRID` retrieval or **Discover Suggestions** request after starting Uvicorn cold-loads `BAAI/bge-small-en-v1.5` and `BAAI/bge-reranker-base` (~15–25s on CPU), exceeding the frontend's 15s default timeout.
- **Fix:** Wait a few seconds for the backend terminal to finish loading, then retry the action.

### 4. `HTTP 503 ModelNotReadyError` on Semantic / Hybrid Retrieval
- **Cause:** `HF_HUB_OFFLINE=1` prevents runtime downloads, and `BAAI/bge-small-en-v1.5` or `BAAI/bge-reranker-base` is not yet in `~/.cache/huggingface/hub`.
- **Fix:** Use `KEYWORD_ONLY` mode (SQLite FTS5, requires no external weights), or pre-stage the BGE models in your local HuggingFace cache.

### 5. `HTTP 503` or `HTTP 403` on Privacy Re-identification
- **Cause:** `POST /api/cases/{case_id}/privacy/reidentify` fails closed unless both `FORENSICLENS_EXAMINER_TOKENS` and `FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS` are set in the backend environment, and `X-Examiner-Token` matches an allowlisted examiner.
- **Fix:** Set both environment variables before starting Uvicorn and pass the matching examiner token in the Privacy Gateway UI.

### 6. `test_legal_api.py` fails with `FileNotFoundError` when run from `backend/`
- **Cause:** Two tests in `test_legal_api.py` resolve `data/cases/CASE-3E876C3B/case.db` and `backend/app/legal/data/curated_corpus.json` relative to the repository root.
- **Fix:** Run pytest from the repository root with `PYTHONPATH=backend`:
  ```powershell
  $env:PYTHONPATH="backend"; backend\.venv\Scripts\python.exe -m pytest backend/tests/test_legal_api.py -q
  ```
