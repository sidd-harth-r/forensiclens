# ForensicLens — Backend Test & Evaluation Partition Strategy

## 1. Why Tests Are Partitioned
The backend includes heavy native C++/Torch runtimes (`llama-cpp-python` loading 1.1 GB GGUF `qwen2.5-1.5b-instruct-q4_k_m.gguf` and PyTorch loading `BAAI/bge-small-en-v1.5` & `BAAI/bge-reranker-base`). Running the entire test directory in a single unbounded pytest invocation risks excessive CPU memory pressure from repeated native model instantiation. Following the PRD test partition strategy keeps deterministic CI fast while validating real local AI models in dedicated runs.

## 2. Test Partitions & Observed Latest Execution Results

### Partition A — Milestone Test Suites (All 11 Suites Created/Updated)
Command:
```powershell
$env:PYTHONPATH="backend"; & "backend\.venv\Scripts\python.exe" -m pytest `
  backend/tests/test_foundations_integrity_auth.py `
  backend/tests/test_multi_format_parsers.py `
  backend/tests/test_retrieval_enhancements.py `
  backend/tests/test_investigation_intel.py `
  backend/tests/test_investigation_and_query_ir.py `
  backend/tests/test_privacy_gateway.py `
  backend/tests/test_behaviour_mapping.py `
  backend/tests/test_legal_elements_and_validator.py `
  backend/tests/test_audit_repro_and_certificate.py `
  backend/tests/test_stretch_features.py `
  backend/tests/test_benchmark_and_security.py --tb=short -q
```
- **Observed Outcome:** `37 passed in 12.77s` (0 failed, 0 skipped).

### Partition B — Pre-Existing Core Regression Partition
Command executed across 16 existing core modules (`test_database.py`, `test_evidence.py`, `test_parsers.py`, `test_parser_persistence.py`, `test_api.py`, `test_timeline.py`, `test_sessions.py`, `test_retrieval_lexical.py`, `test_retrieval_fusion.py`, `test_retrieval_api.py`, `test_claim_extractor.py`, `test_verification_engine.py`, `test_legal_corpus.py`, `test_case_legal_service.py`, `test_reports.py`, `test_fts_repair.py`):
- **Observed Outcome:** `247 passed, 1 skipped, 5 failed in 34.67s`.
  - All tests in the first 15 files passed (`242 passed`, `1 skipped` in `test_evidence.py` platform/symlink condition).
  - The 5 failures occur strictly in pre-existing `test_fts_repair.py` assertions hardcoded to `SCHEMA_VERSION == 6` (`applied_migrations == [2, 3, 4, 5, 6]`), predating migration `007_case_legal_mappings.sql` (`SCHEMA_VERSION == 7`, present before our session). Note also pre-existing `test_claims_schema.py::TestMigration003Fresh::test_schema_version_is_current` checks `SCHEMA_VERSION == 6`.

### Partition C — Real Local Embedding & Reranker Retrieval Regression
Earlier run covering `test_retrieval_lexical.py`, `test_retrieval_fusion.py`, `test_retrieval_api.py`, `test_retrieval_reranker.py`, `test_retrieval_semantic.py`, `test_api.py`:
- **Observed Outcome:** `68 passed in 120.00s`.

### Partition D — Real Local GGUF & Real BGE E2E Verification (`scratch/run_real_e2e_check.py`)
Executed directly against real local weights in an isolated ephemeral temp case:
- LLM: `data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf` (`sha256: 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`, `llama-cpp-python 0.3.19`, `json_schema_constrained=True`).
- Embeddings / Reranker: `BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`.
- **Observed Outcome:** Completed in `50.91s`; parsed `5` events, persisted `1` session, extracted `7` entities, detected `2` temporal patterns, mapped `9` ATT&CK behaviours, generated `3` competing hypotheses, extracted `3` grounded claims via Qwen (`SUPPORTED: 2`, `UNVERIFIED: 1`), mapped `8` legal provisions, generated `DRAFT` BSA s.63 certificate, generated `RPT_E400A25C3E83`, and verified valid `3`-record audit chain.

### Partition E — ForensicLens-Bench-lite CLI (`--real-bge`)
Command: `python -m app.benchmark.cli --real-bge --out scratch/bench_results_real_bge.json`
- Retrieval (`k=5`, `n=6` synthetic queries):
  - `KEYWORD_ONLY`: Recall@5=`0.8333`, MRR@5=`0.8333`, nDCG@5=`0.8333`, p50=`2.99ms`, p95=`3.65ms`.
  - `SEMANTIC_ONLY` (`BGE-small`): Recall@5=`1.0`, MRR@5=`1.0`, nDCG@5=`1.0`, p50=`24.07ms`, p95=`27.62ms`.
  - `HYBRID`: Recall@5=`1.0`, MRR@5=`1.0`, nDCG@5=`1.0`, p50=`23.98ms`, p95=`25.93ms`.
  - `HYBRID_RERANKED` (`BGE-reranker-base`): Recall@5=`1.0`, MRR@5=`1.0`, nDCG@5=`1.0`, p50=`1007.47ms`, p95=`3594.62ms`.
  - Paired Wilcoxon (`hybrid_vs_keyword_ndcg`): `pValue=1.0` (reflecting small sample size `n=6`; non-significant without larger corpus).
- Verification ablation: Verifier OFF false-accept rate = `1.0` (`2/2`); Verifier ON false-accept rate = `0.0` (`0/2`, true claim `SUPPORTED`).
- Privacy leakage ablation (`5` needles): `L0=5/5` -> `L1=2/5` -> `L2=1/5` -> `L3=0/5`.
