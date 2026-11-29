# Milestone B3 Summary — Local LLM Pipeline & Deterministic Verification

**Scope:** B3.6 Structured Output Hardening, B3.7 Empirical Evaluation, B3.8 Micro-Batching & Telemetry

## Key Deliverables
- **Offline GGUF Inference (`backend/app/llm/`):** Integrated `llama-cpp-python` (`Qwen2.5-1.5B-Instruct Q4_K_M`, SHA-256 verified before load, `temperature=0.0`, `n_gpu_layers=0` CPU-first) alongside `deterministic` (default when unset) and `fake` test-double providers.
- **Prompt-Injection Isolation & Privacy (`backend/app/investigation/pipeline.py`):** Untrusted evidence records pass through L0–L3 `PrivacyGateway` masking and XML/CDATA isolation prior to LLM prompt assembly.
- **Micro-Batching & Provenance (`backend/app/verification/extractor.py`):** Sequential micro-batching ($K=2$), strict JSON/Pydantic validation, candidate citation resolution against `raw_record_id`/`event_id`, signature deduplication, and immutable `ExtractionRun` provenance logging (`raw_output_sha256` retained; raw output discarded by default).
- **Deterministic Verification (`backend/app/verification/engine.py`):** Read-only SQLite rule engine (`PRAGMA query_only = ON`) compiling typed `claim_slots` and evaluating claims independently as `SUPPORTED`, `CONTRADICTED`, `UNVERIFIED`, or `INSUFFICIENT_EVIDENCE`.
