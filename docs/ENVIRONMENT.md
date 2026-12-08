# ForensicLens — Environment Variables Reference

All backend variables are optional in local development (defaults are safe and offline-oriented). See `.env.example` and `frontend/.env.example`.

---

## 1. Runtime & Paths

| Variable | Mandatory | Default | Purpose |
|---|---|---|---|
| `ENVIRONMENT` / `FORENSICLENS_ENV` | No | `development` | Set to `production` to enforce fail-closed API & examiner auth rules |
| `DATA_DIR` | No | `./data` | Root directory for runtime cases, legal KB, and models |
| `CASES_DIR` | No | `<DATA_DIR>/cases` | Per-case SQLite & evidence storage root |
| `LEGAL_DIR` | No | `<DATA_DIR>/legal` | Legal knowledge base directory |
| `LEGAL_KB_PATH` | No | `<LEGAL_DIR>/legal_kb.db` | Override path to SQLite legal KB |
| `LEGAL_CHROMA_DIR` | No | `<LEGAL_DIR>/chroma` | Override path to legal ChromaDB store |
| `LLM_MODELS_DIR` | No | `<DATA_DIR>/models` | Directory containing local GGUF model files |
| `DATABASE_TIMEOUT` | No | `5000` | SQLite busy timeout (ms) |
| `MAX_UPLOAD_BYTES` | No | `52428800` | Maximum evidence upload size (50 MiB) |

---

## 2. Offline & Retrieval Controls

| Variable | Mandatory | Default | Purpose |
|---|---|---|---|
| `OFFLINE_MODE` | No | `true` | Enables software-level offline model guards |
| `HF_HUB_OFFLINE` | No | `1` | Prevents runtime HuggingFace hub downloads |
| `TRANSFORMERS_OFFLINE` | No | `1` | Prevents runtime Transformers downloads |
| `CHROMA_TELEMETRY` / `ANONYMIZED_TELEMETRY` | No | `false` / `False` | Disables ChromaDB telemetry |
| `EMBEDDING_MODEL` | No | `BAAI/bge-small-en-v1.5` | Dense embedding model identifier |
| `RERANKER_MODEL` | No | `BAAI/bge-reranker-base` | Cross-encoder reranker identifier |

---

## 3. Local LLM Settings

| Variable | Mandatory | Default | Purpose |
|---|---|---|---|
| `LLM_PROVIDER` | No | `fake` | `fake` (deterministic test double) or `llama_cpp` (local GGUF) |
| `LLM_MODEL_PATH` | If `llama_cpp` | `None` | GGUF filename inside `LLM_MODELS_DIR` (e.g. `qwen2.5-1.5b-instruct-q4_k_m.gguf`) |
| `LLM_MODEL_SHA256` | No | Expected Qwen hash | Optional SHA-256 override for model verification |
| `LLM_N_CTX` | No | `4096` | Context window size |
| `LLM_N_GPU_LAYERS` | No | `0` | GPU offload layers (`0` = CPU-only) |
| `LLM_TIMEOUT_SECONDS` | No | `30.0` | Inference wall-clock timeout |
| `LLM_RETAIN_RAW_OUTPUT` | No | `false` | Whether to persist raw LLM response strings |

---

## 4. Security & Examiner Credentials (Sensitive)

| Variable | Mandatory | Default | Purpose |
|---|---|---|---|
| `FORENSICLENS_API_TOKEN` | Production / if `REQUIRE_AUTH=true` | `None` | Shared API bearer / `X-ForensicLens-Token` secret |
| `REQUIRE_AUTH` | No | `false` | Forces `FORENSICLENS_API_TOKEN` enforcement in development |
| `FORENSICLENS_EXAMINER_TOKENS` | For `/privacy/reidentify` | `None` | Comma-separated `examiner_id:secret` pairs (`503` if unset) |
| `FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS` | For `/privacy/reidentify` | `None` | Comma-separated allowlist of examiner IDs (`403` if unset) |

---

## 5. Frontend (`frontend/.env`)

| Variable | Mandatory | Default | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | No | `http://127.0.0.1:8000` | Backend API base URL |
| `VITE_DATA_MODE` | No | `api` | `api` for live backend, `fixtures` for offline preview |
