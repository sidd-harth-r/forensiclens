# ForensicLens — Empirical Benchmarks

This document consolidates measured performance benchmarks across the local LLM extraction pipeline, hybrid retrieval engine, and end-to-end investigation workflows.

---

## 1. Local LLM Inference & Hardware Baseline (`Qwen2.5-1.5B-Instruct Q4_K_M`)

- **Model Artifact:** `data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf`
  - **File Size:** `1,117,320,736` bytes (`1.04 GiB`)
  - **SHA-256:** `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`
- **Execution Mode:** CPU-only (`n_gpu_layers=0`, `llama-cpp-python 0.3.19`, `temperature=0.0`)
- **Host Baseline:** Windows 10/11, AMD64 (16 logical CPUs, Intel Core i7-13620H, 16 GB RAM)
- **Measured Metrics:**
  - **Cold Load + SHA-256 Verification:** `1.88s – 2.05s`
  - **Token Generation Throughput:** `10.8 – 13.8 tokens/s` (CPU)
  - **Live C2 E2E Investigation Latency (2026-11-29):**
    - `KEYWORD_ONLY` (1 retrieved candidate): `18.46s`
    - `HYBRID` (6 retrieved candidates): `43.03s`
    - Full 16-step temporary-case E2E pipeline: `36.7s`

---

## 2. Legal Hybrid Retrieval Stage Latencies (B4.3.4.5-R)

Measured on the 25-query legal benchmark (`LEGAL-EVAL-207F5807`, 8 curated statutory provisions) using hermetic test doubles (`FakeEmbeddingModel`, `FakeReranker`):

| Pipeline Stage | Median Latency | p95 Latency | Notes |
|---|---:|---:|---|
| `EXACT_CITATION` | `0.12 ms` | `0.24 ms` | Parameterized SQL citation lookup |
| `LEXICAL_FTS5` | `0.93 ms` | `1.65 ms` | SQLite FTS5 BM25 |
| `SEMANTIC_DENSE` | `0.27 ms` | `0.36 ms` | Hermetic double (not real BGE inference time) |
| `RRF_FUSION` | `0.02 ms` | `0.03 ms` | Reciprocal Rank Fusion ($k=60$) |
| `CROSS_ENCODER_RERANK` | `0.17 ms` | `0.21 ms` | Hermetic double (not real BGE reranker time) |
| `HYBRID_RETRIEVAL` | `2.97 ms` | `3.29 ms` | End-to-end combined pipeline (hermetic doubles) |

> **Disclosure:** Real BGE model weights (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`) are installed in the local HuggingFace cache (`~/.cache/huggingface/hub`); `BAAI/bge-m3` is not installed.

---

## 3. Automated Test & Build Benchmarks (C2.5, 2026-11-29)

- **Frontend Production Build (`tsc --noEmit && vite build`):** `4.44s` (`0` errors)
- **Frontend Unit & Integration Tests (`npm test`):** `140 passed, 0 failed` across 28 suites in `498.69 ms` (with live backend)
- **Targeted Backend Pytest Suites:**
  - `test_privacy_gateway.py`: `4 passed` in `1.97s`
  - `test_foundations_integrity_auth.py`: `4 passed` in `3.25s`
  - 9 targeted subsystem suites combined: `55 passed, 1 skipped, 0 failed`
