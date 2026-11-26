# ForensicLens — Backend System Architecture

**Version:** `0.2.0` (`SOFTWARE_VERSION = "0.2.0"`)  
**Schema Version:** SQLite `case.db` `SCHEMA_VERSION = 7` + Legal KB `legal_kb.db`

---

## 1. Design Principles

1. **Offline-First Determinism**: All ingestion, parsing, dense embedding (`BAAI/bge-small-en-v1.5`), cross-encoder reranking (`BAAI/bge-reranker-base`), local LLM extraction (`qwen2.5-1.5b-instruct-q4_k_m.gguf` via `llama-cpp-python`), IP classification, ATT&CK mapping, and legal retrieval execute locally with zero mandatory cloud APIs or telemetry egress.
2. **Evidence-First Grounding & Verifier Authority**: Extracted LLM outputs are untrusted proposals initialized to `UNVERIFIED`. Only deterministic read-only verification rules and typed SQL predicates (`EXISTS`, `COUNT`, `ATTRIBUTE_EQ`, `TIME_ORDER`, `SEQUENCE`) over persisted case facts determine final `SUPPORTED` / `CONTRADICTED` / `INSUFFICIENT_EVIDENCE` outcomes.
3. **Strict Case Isolation**: Every case lives in its own directory (`data/cases/<case_id>/`) containing `case.db`, immutable `evidence/` blobs, `chroma/` vector collections, `reports/`, and encrypted `.privacy_vault.json`.
4. **Immutable Auditability & Preservation**: Pre-existing protected databases (`CASE-3E876C3B`, `CASE-DEMO`) remain isolated; within active cases, append-only triggers protect `claim_verifications` and `case_legal_audit_history`, and `audit_records` enforces a canonical SHA-256 hash chain.

---

## 2. Layered Backend Architecture

| Layer | Package(s) | Primary Responsibilities |
|---|---|---|
| **API Gateway & Auth** | `backend/main.py`, `app/api/deps.py`, `app/api/*.py` | FastAPI routers, `require_api_auth` constant-time Bearer/Header guard (fail-closed in production), `validate_identifier` traversal defense. |
| **Case & Evidence Store** | `app/cases/`, `app/evidence/` | Per-case SQLite WAL DB (`001`–`007` migrations), streaming SHA-256 upload vault, max-size guard, on-demand re-verification with `integrity_findings`. |
| **Multi-Format Ingestion** | `app/parsers/` | Content-sniffed format detection & registry for `OPENSSH` (incl. `sudo`), `SYSLOG`, `JSON`/`JSONL`, `CSV`, and `APACHE`, explicit `UNSUPPORTED` reporting, FTS5 indexing (`events_fts`, `raw_records_fts`), UTC/timezone/rollover normalization. |
| **Investigation Intelligence** | `app/correlation/`, `app/behaviour/` | Sessionization (`USER_IP`, `USER`, `IP`, `HOST_USER`) + `sessions`/`session_events` persistence, entity extraction + cross-source alias clustering, multi-step temporal sequence engine (`patterns.py`), offline IP/Geo/ASN (`enrichment.py`), clock skew / log gap / reversal / truncation detection (`integrity.py`), MITRE ATT&CK subset mapper (`behaviour/mapper.py`). |
| **Hybrid & Graph Retrieval** | `app/retrieval/` | Parameterized FTS5 lexical search (`lexical.py`), local BGE ChromaDB semantic retrieval (`embeddings.py`, `vector_store.py`), RRF (`k=60`) and configurable weighted fusion (`fusion.py`), cross-encoder reranking (`reranker.py`), NetworkX multi-hop graph retrieval (`graph.py`), Hindi Devanagari & Hinglish query normalization (`multilingual.py`), constrained `QueryIR` compiler/executor (`query_ir.py`). |
| **Privacy Gateway** | `app/privacy/` | L0–L3 PII & secret detection (`detector.py`), case-consistent HMAC tokenization & authenticated SHA-256-CTR + HMAC-SHA256 disk vault (`vault.py`), L0 confirmation guard, authorized re-identification (`gateway.py`). |
| **Local AI & Verification** | `app/llm/`, `app/verification/`, `app/jobs/`, `app/investigation/` | Local GGUF Qwen inference with GBNF schema (`llamacpp_provider.py`), prompt-injection XML delimiters + closed citation check (`extractor.py`), typed SQL predicate & `claim_slots` compiler (`compiler.py`), domain rules (`predicates.py`, `engine.py`), SQLite `investigations`/`jobs` state manager (`jobs/manager.py`), competing hypotheses engine (`hypotheses.py`). |
| **Indian Legal Subsystem** | `app/legal/` | Global read-only `legal_kb.db` (`curated_corpus.json` + `extended_statutes_2026.json`), statutory chronology & transitional savings, closed-set `legal_id` validator (`validator.py`), automated Elements Coverage Matrix (`elements_engine.py`), BSA/IEA & BNS/IPC & BNSS/CrPC crosswalk. |
| **Audit, Reports & Benchmark** | `app/audit/`, `app/reports/`, `app/benchmark/` | Hash-chained `audit_records` + tamper verifier (`audit/service.py`), deterministic reproducibility manifests (`reproducibility.py`), HTML/MD/JSON reports (`reports/service.py`), Draft BSA s.63(4) certificate generator (`certificate.py`), ForensicLens-Bench-lite CLI & API (`benchmark/`). |
