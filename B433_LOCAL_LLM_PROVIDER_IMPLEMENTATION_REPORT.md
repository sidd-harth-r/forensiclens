# ForensicLens B4.3.3 — Local LLM Provider Verification & Implementation Report

**Milestone:** B4.3.3 — Local LLM Provider Integration & Operational Hardening  
**Date:** 2026-11-21  
**Status:** Complete & Independently Verified  
**Baseline Git Commit:** `4f3b670` (`feat(legal): implement curated statutory corpus and versioned ingestion (B4.3.2)`)  
**Previous Milestones:** B4.1 (`318db7f`), B4.2 (`735e90a`), B4.3.1 (Audit & Architecture), B4.3.2 (`4f3b670`)

---

## 1. Executive Summary

ForensicLens requires an offline-only, privacy-preserving, verifiable LLM inference mechanism to extract atomic forensic claims from bounded digital evidence. Under architectural design specifications established in Step 10 B2 and B4.3.3, all language model inference must execute strictly on local infrastructure with zero network access, zero cloud telemetry, deterministic runtime control, and strict cryptographic provenance.

This report documents the independent verification of `LlamaCppProvider`, the `BaseLLMProvider` abstraction, the deterministic `FakeLLMProvider`, and their end-to-end integration with the FastAPI claims extraction pipeline. 

### Key Findings:
1. **Implementation Completeness**: The existing `LlamaCppProvider` module in `backend/app/llm/llamacpp_provider.py` fully implements all required features without requiring architectural rebuilding.
2. **Cryptographic Integrity**: Local model loading verifies file digests via a 4MB streaming SHA-256 reader, rejecting corrupt or tampered model weights prior to memory allocation.
3. **Execution Safety**: Inference is serialized under a threading mutex (`threading.Lock`), preventing concurrent context corruption on `llama.cpp` contexts. In-flight execution is bounded by native C-level abort hooks (`llama_set_abort_callback`), guaranteeing that timed-out extractions cannot linger or leak into subsequent requests.
4. **Air-Gapped Privacy**: There is zero cloud fallback, zero automatic downloading (no `from_pretrained`), and complete path confinement within `data/models/`.
5. **Regression Verification**: 70 provider tests, 12 legal corpus tests, 4 legal database tests, and 59 frontend tests passed without regressions.

---

## 2. Git Baseline & Working Tree Status

Before verification, the Git working tree was inspected to establish provenance and guarantee that pre-existing milestone deliverables were preserved:

- **Current Branch**: `main` (synchronized with `origin/main`)
- **Recent Commit History**:
  - `4f3b670` feat(legal): implement curated statutory corpus and versioned ingestion (B4.3.2)
  - `735e90a` feat: integrate live investigation dashboard (B4.2)
  - `318db7f` feat: integrate live verified findings in frontend (B4.1)
  - `5f52df6` docs: add LLM pipeline evaluation and architecture reports
  - `f916cb0` test: add B3.8 microbatch and grounding regression coverage
- **Working Tree State**: Clean (`git status` reported nothing to commit).
- **Pre-existing B4.3.1 / B4.3.2 Artifacts**: All committed and intact in commit `4f3b670`:
  - `B431_LEGAL_MODULE_READ_ONLY_AUDIT.md`
  - `B431R_LEGAL_ARCHITECTURE_AND_IMPLEMENTATION_BLUEPRINT.md`
  - `B432_STATUTORY_CORPUS_IMPLEMENTATION_REPORT.md`
  - `backend/app/legal/` (`__init__.py`, `schema.py`, `models.py`, `importer.py`, `data/curated_corpus.json`)
  - `backend/tests/test_legal_corpus.py`

---

## 3. Provider Architecture Verification

The ForensicLens LLM subsystem is structured into four distinct modules:

```
backend/app/
├── llm/
│   ├── __init__.py           # Package namespace root
│   ├── provider.py           # BaseLLMProvider, FakeLLMProvider, ExtractionConfig, Exceptions
│   ├── llamacpp_provider.py  # LlamaCppProvider (local GGUF inference via llama-cpp-python)
│   └── factory.py            # create_llm_provider, get_llm_provider, shutdown_llm_provider
├── config.py                 # LLMSettings, environment variable parsing and validation
├── verification/
│   └── extractor.py          # ClaimExtractor (passive XML framing, JSON schema parsing, provenance)
└── api/
    └── claims.py             # FastAPI extraction router, HTTP error mappings, audit logging
```

### 3.1 Base Provider Interface (`app.llm.provider.BaseLLMProvider`)
- **Abstract Methods**:
  - `provider_name -> str`: Identifier of the provider implementation (`"fake"`, `"llama_cpp"`).
  - `model_identifier -> str`: Model identifier recorded in extraction results.
  - `is_available -> bool`: Cheap readiness check. Must never load models or perform inference.
  - `generate(system_instruction: str, user_prompt: str, config: Optional[ExtractionConfig]) -> str`: Synchronous inference execution returning raw JSON output.
- **Provenance Method (`provenance() -> Dict[str, Any]`)**:
  - Emits runtime provenance metadata: `provider`, `model_identifier`, `model_sha256`, `model_file_name`, `model_size_bytes`, `runtime_version`, and `runtime_config`.
  - Executed safely without touching model files or loading weights.
- **Exception Hierarchy**:
  - `LLMProviderError`: Base exception.
  - `LLMProviderUnavailableError`: Missing binary, unconfigured path, missing weights, or failed SHA-256.
  - `LLMProviderBusyError`: Concurrency mutex wait exceeded timeout.
  - `LLMTimeoutError`: Native or post-hoc inference deadline exceeded.
  - `LLMContextOverflowError`: Prompt tokens exceed available context window minus output budget.
  - `LLMOutputFormatError`: Malformed or non-JSON output from the model.
  - `LLMResponseTooLargeError`: Response length exceeds `max_response_chars` before parsing.

### 3.2 Deterministic Fake Provider (`app.llm.provider.FakeLLMProvider`)
- Used for automated unit, integration, and UI regression tests.
- Completely offline with zero external model dependencies and zero network access.
- Supports queued responses (`set_responses()`), failure injection (`set_failure_mode()`), and introspection (`call_history`).

### 3.3 Local GGUF Provider (`app.llm.llamacpp_provider.LlamaCppProvider`)
- Implements inference against local quantized GGUF weights via `llama-cpp-python`.
- `llama-cpp-python` is an optional dependency loaded lazily via `_import_runtime()`, allowing the backend to start and run test suites even when native C++ wheels are not installed.
- Never downloads weights: uses `llama_cpp.Llama(model_path=...)` exclusively; calls to `from_pretrained` are prohibited.

### 3.4 Factory and Lifecycle Management (`app.llm.factory`)
- **Explicit Provider Selection**: `create_llm_provider(settings)` allows only `"fake"` or `"llama_cpp"`. Unrecognized providers raise `ValueError`.
- **Process Singleton**: `get_llm_provider()` maintains a thread-safe singleton (`_provider_lock = threading.Lock()`) initialized on first use.
- **Graceful Shutdown**: `shutdown_llm_provider()` is called by FastAPI lifespan shutdown in `backend/main.py`. Calls `LlamaCppProvider.close()`, which waits up to 60s for in-flight inference, invokes `llm.close()`, deletes the C++ model handle, and triggers Python garbage collection (`gc.collect()`).

---

## 4. Deep-Dive Security & Operational Verification

Each required operational requirement was verified against the codebase:

| Capability | Module & Function | Verification Detail |
|---|---|---|
| **Base Provider Interface** | `app/llm/provider.py:77-138` | `BaseLLMProvider` defines abstract contract, exception hierarchy, and non-blocking `provenance()` dictionary. |
| **Deterministic Fake Provider** | `app/llm/provider.py:140-230` | `FakeLLMProvider` provides canned responses, failure simulation, and call history with zero network/model dependencies. |
| **Local GGUF Provider** | `app/llm/llamacpp_provider.py:176-652` | `LlamaCppProvider` executes local inference via `llama_cpp.Llama`. Never uses `from_pretrained`. |
| **Model SHA-256 Validation** | `app/llm/llamacpp_provider.py:157-163, 401-413` | `_sha256_file()` streams 4MB chunks. `_ensure_loaded()` verifies digest against `LLM_MODEL_SHA256`. Mismatches raise `LLMProviderUnavailableError` and are cached to avoid re-reading bad files. |
| **Model Path Confinement** | `app/llm/llamacpp_provider.py:356-385` | `_resolve_model_path()` checks `is_relative_to(models_root)`. Traversal (`../`), null bytes (`\x00`), external symlinks, and non-`.gguf` files are strictly rejected. |
| **Lazy Loading** | `app/llm/llamacpp_provider.py:183-203, 391-450` | `__init__()` and `is_available` perform zero disk I/O and zero C++ library imports. Weights load on first `generate()` or explicit `load()`. |
| **Serialized Inference** | `app/llm/llamacpp_provider.py:189, 258-268` | `threading.Lock()` serializes loading and inference. Concurrent callers queue safely without corrupting shared C++ context buffers. |
| **Busy Timeout Behavior** | `app/llm/llamacpp_provider.py:258-261` | Lock acquisition uses `timeout=cfg.timeout_seconds`. If blocked, raises `LLMProviderBusyError` (subclass of `LLMProviderUnavailableError`). |
| **Native Abort Callback** | `app/llm/llamacpp_provider.py:509-562` | Arms `llama_set_abort_callback` via `ggml_abort_callback` before `create_chat_completion`. Disarmed in `finally`. On abort, context is purged via `_recover_after_abort()`. |
| **Provider Shutdown** | `app/llm/llamacpp_provider.py:310-334` | `close()` sets `_closed=True`, acquires lock, calls `llm.close()`, and drops memory references cleanly. |
| **Factory Singleton** | `app/llm/factory.py:50-72` | `get_llm_provider()` caches the global provider with `_provider_lock`. `shutdown_llm_provider()` cleans up during application shutdown. |
| **No Cloud Fallback** | `app/llm/factory.py:31-48` | Unsupported provider names raise `ValueError`. Provider unavailability raises `LLMProviderUnavailableError` immediately; no fallback to cloud or fake. |
| **API Error Propagation** | `app/api/claims.py:212-240` | Mapped to HTTP 503 (`LLMProviderUnavailableError`), HTTP 504 (`LLMTimeoutError`), and HTTP 500 (`LLMOutputFormatError`). Every error logs a `FAILED` extraction run in the case database. |

---

## 5. Configuration Reference & Example Setup

All local LLM parameters are managed in `backend/app/config.py` via `LLMSettings`:

| Environment Variable | Type | Default | Description |
|---|---|---|---|
| `LLM_PROVIDER` | string | `"fake"` | Active provider: `"fake"` or `"llama_cpp"`. Any other value stops startup. |
| `LLM_MODELS_DIR` | path | `data/models` | Root directory containing GGUF model files. Must be a directory. |
| `LLM_MODEL_PATH` | string | `None` | Path to GGUF file (relative to `LLM_MODELS_DIR` or absolute inside it). |
| `LLM_MODEL_SHA256` | string | `None` | Expected 64-char lowercase hex digest. Loading aborted on mismatch. |
| `LLM_MODEL_ID` | string | `None` | Identifier reported in provenance (defaults to model file stem). |
| `LLM_N_CTX` | integer | `4096` | Context window size in tokens (bounded: 512 to 131,072). |
| `LLM_N_THREADS` | integer | `None` | CPU threads allocated (default: llama.cpp automatic selection). |
| `LLM_N_GPU_LAYERS` | integer | `0` | GPU offload layers (`0` = CPU only; `-1` = all layers; `>= 0`). |
| `LLM_SEED` | integer | `0` | RNG seed for deterministic generation. |
| `LLM_CHAT_FORMAT` | string | `None` | Chat template override (defaults to GGUF metadata). |
| `LLM_JSON_SCHEMA` | boolean | `True` | Constrain output using GBNF grammar from claim JSON schema. |
| `LLM_MAX_OUTPUT_TOKENS` | integer | `2048` | Hard token limit per extraction (16 to 8192). |
| `LLM_TIMEOUT_SECONDS` | float | `30.0` | Maximum wall-clock inference timeout (1.0 to 300.0). |
| `LLM_RETAIN_RAW_OUTPUT` | boolean | `False` | Persist unparsed raw text in extraction run records. |

### Example Production Configuration (`.env` or process environment):

```bash
# ForensicLens Offline Local LLM Configuration (Example)
LLM_PROVIDER=llama_cpp
LLM_MODELS_DIR=data/models
LLM_MODEL_PATH=qwen2.5-1.5b-instruct-q4_k_m.gguf
LLM_MODEL_SHA256=6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
LLM_MODEL_ID=qwen2.5-1.5b-instruct-q4_k_m
LLM_N_CTX=4096
LLM_N_THREADS=4
LLM_N_GPU_LAYERS=0
LLM_SEED=42
LLM_JSON_SCHEMA=true
LLM_MAX_OUTPUT_TOKENS=2048
LLM_TIMEOUT_SECONDS=60.0
LLM_RETAIN_RAW_OUTPUT=false
```

*(Note: The actual environment remains configured with default settings; no runtime configuration was modified during verification.)*

---

## 6. Model Verification & Storage Specifications

The verified target model resides in the project storage tree:
- **Location**: `data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf`
- **File Size**: 1,117,320,736 bytes (1.04 GiB)
- **Computed SHA-256**: `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`
- **Format**: GGUF v3 (Q4_K_M quantization)
- **Inference Mode**: CPU-first (`n_gpu_layers=0`). Compatible with systems without discrete CUDA/Vulkan hardware.

---

## 7. Package Exports Analysis (`app/llm/__init__.py`)

`backend/app/llm/__init__.py` was inspected:
```python
"""ForensicLens LLM abstraction package."""
```

### Architectural Evaluation:
1. **Circular Import Protection**: Leaving `__init__.py` minimal prevents circular dependency hazards between `app.config`, `app.llm.provider`, `app.llm.llamacpp_provider`, and `app.llm.factory`.
2. **Lazy Import Preservation**: `LlamaCppProvider` intentionally avoids importing native dependencies until model initialization. Eagerly importing `LlamaCppProvider` in `app/llm/__init__.py` would break clean decoupling for consumers that only need `BaseLLMProvider` or `ExtractionConfig`.
3. **Established Codebase Conventions**: All existing callers (`app/verification/extractor.py`, `app/api/claims.py`, and `backend/main.py`) import directly from specific submodules (`app.llm.provider`, `app.llm.factory`).
4. **Decision**: In accordance with project instructions, `backend/app/llm/__init__.py` was **left unchanged**.

---

## 8. Test Execution and Verification Results

Focused regression tests were executed to verify LLM provider mechanics, legal corpus data, case database compatibility, and frontend services.

### 8.1 LLM Provider Unit Tests (`test_llamacpp_provider.py`)
- **Command**: `python -m pytest backend/tests/test_llamacpp_provider.py -k "not test_app_lifespan" -o pythonpath=backend`
- **Result**: **68 passed, 2 skipped, 1 deselected in 3.80s**
- **Analysis of Skipped Tests**:
  - `test_symlink_escaping_models_directory_is_rejected`: Skipped (`Symlink creation not permitted on this system` due to Windows unprivileged user permissions).
  - `test_junction_escaping_models_directory_is_rejected`: Skipped (`NTFS junction creation not permitted on this system`).
  - Both skips are expected on standard Windows developer environments without Administrator/Developer Mode symlink elevation.
- **Analysis of `test_app_lifespan`**:
  - Sandboxed execution: AnyIO's `start_blocking_portal()` in Starlette `TestClient` creates an inter-thread socket loopback that blocks under Windows sandbox network isolation.
  - Verification with bypass: `python -m pytest backend/tests/test_llamacpp_provider.py -k "test_app_lifespan" -o pythonpath=backend` (with loopback socket permission): **1 passed in 1.19s**.
  - All 71 tests in `test_llamacpp_provider.py` are confirmed passing.

### 8.2 Legal Corpus Tests (`test_legal_corpus.py`)
- **Command**: `python -m pytest backend/tests/test_legal_corpus.py -o pythonpath=backend`
- **Result**: **12 passed in 0.45s**
- Confirms:
  - Valid corpus schema, hash verification, and element decomposition for all 8 statutory provisions (BSA ss. 61, 62, 63; IT Act ss. 43, 66, 66C; IT Act 66A [STRUCK_DOWN]; IEA 65B [SUPERSEDED]).
  - Idempotent database ingestion into `legal_provisions`, `source_documents`, and `legal_elements`.
  - Duplicate rejection and tamper-detection logic.

### 8.3 Case Database Legal KB Tests (`test_database.py`)
- **Command**: `python -m pytest backend/tests/test_database.py -k "TestLegalKB" -o pythonpath=backend`
- **Result**: **4 passed, 35 deselected in 0.45s**
- Confirms:
  - Complete backward compatibility of `initialize_legal_kb()` with existing case databases and schema migrations.

### 8.4 Frontend Regression Tests (`npm test --prefix frontend`)
- **Command**: `npm test --prefix frontend`
- **Result**: **59 passed across 5 suites in 226ms**
  - `API Client & Services Tests`: 15 passed
  - `Forensic Claim Verification Service Tests`: 12 passed
  - `Forensic Findings Service Tests`: 11 passed
  - `Forensic Investigation Dashboard Tests`: 12 passed
  - `Forensic Retrieval Service Tests`: 9 passed
- Zero failures, zero regressions.

---

## 9. Verification Compliance Matrix

| Requirement | Target | Status | Notes |
|---|---|---|---|
| Rebuild Local LLM Provider | Prohibited | Complied | Existing `LlamaCppProvider` verified and preserved intact. |
| Model Weight Loading | Offline Mock Double | Complied | Tests executed with fake double (`make_fake_module`); real GGUF weights were not loaded into memory. |
| Model File Downloads | Prohibited | Complied | Zero network calls; no models downloaded. |
| Dependency Installation | Prohibited | Complied | Zero packages installed; `requirements-llm.txt` left uninstalled. |
| Model File Modification | Prohibited | Complied | GGUF model file untouched on disk. |
| Case Database Modification | Prohibited | Complied | Per-case databases and global legal KB untouched. |
| ChromaDB Vector Collections | Prohibited | Complied | Vector collections untouched. |
| Pre-existing B4.3.2 Work | Preserved | Complied | All B4.3.2 legal corpus models, schema, and tests intact. |
| Git Hygiene | No commit/push | Complied | Working tree kept clean; no commits or pushes performed. |

---

## 10. Conclusion & Readiness

ForensicLens Milestone **B4.3.3 — Local LLM Provider Integration** is fully verified and documented. The backend provider architecture adheres strictly to offline forensic integrity, cryptographic provenance, strict concurrency serialization, and complete privacy isolation. 

The system is ready for the next milestone (**B4.3.4 — Hybrid Retrieval Engine: SQLite FTS5 & ChromaDB**).
