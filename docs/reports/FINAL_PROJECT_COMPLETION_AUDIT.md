# ForensicLens â€” Final Project Completion Audit (C1)

**Audit Date:** 2026-11-27
**Scope:** Complete read-only completion audit of ForensicLens (PRD v1.1 `FR-01`â€“`FR-41`, 18 subsystems, security/privacy controls, benchmarks, end-to-end readiness, and test coverage).
**Constraint Compliance:** Read-only audit; zero source code, case database, or Git state modifications; full backend pytest suite not executed to avoid loading local GGUF weights into memory.

---

## 1. Executive Summary

ForensicLens has a **functional, well-tested core investigation pipeline** spanning case isolation, SHA-256 evidence vaulting, multi-format log parsing, FTS5 + BGE hybrid retrieval, local GBNF-constrained Qwen2.5-1.5B claim extraction, deterministic SQLite claim verification, chronological timeline and session reconstruction, Indian statutory legal mapping (BSA 2023 / IEA 1872 / IT Act 2000 / BNS 2023), verifiable report generation, and a redesigned B5 frontend.

However, the audit identified **critical integration and documentation gaps** between the backend, frontend, and project reports:
- **27 of 41 PRD requirements (`65.9%`) are `VERIFIED`** end-to-end across backend, API, UI, and tests.
- **14 of 41 PRD requirements (`34.1%`) are `PARTIALLY_IMPLEMENTED`**, primarily because **implemented and tested backend modules lack frontend UI wiring**:
  - `AuditPage.tsx` still displays static `FIXTURE_AUDIT_RECORDS` (`availability: "preview"`) even though `backend/app/api/audit.py` is implemented and tested.
  - `SettingsPage.tsx` marks Privacy & Pseudonymization as `"Planned"` even though `backend/app/api/privacy.py` exists.
  - No frontend UI exists for **Entity Graph / Correlations** (`FR-14`, `FR-16`), **Temporal Patterns** (`FR-25`), **IP Enrichment** (`FR-26`), **MITRE ATT&CK Behaviour Mapping** (`FR-31`), **BSA Section 63 Certificate Draft** (`FR-37`), **Competing Hypotheses** (`FR-39`), **Graph Retrieval** (`FR-40`), **Multilingual Retrieval** (`FR-41`, whose `BAAI/bge-m3` weights are also absent locally), or **On-demand Evidence Re-verification** (`FR-03`).
- **Security & Production Boundaries:** Current storage uses **plaintext SQLite (`sqlite3`)** (SQLCipher is a target production requirement), the privacy vault uses a **custom SHA-256-CTR + HMAC-SHA256** scheme with `.privacy_key` in the case directory (AES-GCM is planned), `POST /api/cases/{case_id}/privacy/reidentify` lacks `get_current_examiner` enforcement, and `FORENSICLENS_API_TOKEN` defaults to open in development mode.

**Overall Assessment:** **READY FOR CONTROLLED ACADEMIC DEMONSTRATION** (after resolving 3 `P0` demo/wiring items), **NOT YET PRODUCTION-READY** without `P3` cryptographic and authentication hardening.

---

## 2. Complete Requirements Traceability Matrix (`FR-01` to `FR-41`)

Statuses used strictly per audit standard: `VERIFIED`, `IMPLEMENTED_NOT_FULLY_VERIFIED`, `PARTIALLY_IMPLEMENTED`, `NOT_IMPLEMENTED`, `BLOCKED`, `NOT_APPLICABLE`.

| ID | Original Requirement | Backend Location | Frontend Location | API Endpoint | Automated Tests | Evidence / Status | Limitations |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FR-01** | Case Management | `backend/app/cases/{database,service}.py` | `CasesPage.tsx`, `CaseDetailPage.tsx`, `cases.ts` | `GET/POST /api/cases`, `GET /api/cases/{case_id}` | `test_database.py`, `test_api.py`, `test_foundations_integrity_auth.py` | **VERIFIED** | Auth is opt-in in dev mode (`FORENSICLENS_API_TOKEN` unset). |
| **FR-02** | Evidence Upload & preservation | `backend/app/evidence/{service,storage}.py` | `EvidencePage.tsx`, `evidence.ts` | `GET/POST /api/cases/{case_id}/evidence` | `test_evidence.py`, `test_foundations_integrity_auth.py` | **VERIFIED** | â€” |
| **FR-03** | Integrity (SHA-256 & re-verify) | `backend/app/evidence/hashing.py` | `EvidencePage.tsx` | `POST /api/cases/{case_id}/evidence/{evidence_id}/verify` | `test_foundations_integrity_auth.py`, `test_benchmark_and_security.py` | **PARTIALLY_IMPLEMENTED** | Backend re-verify works; `EvidencePage.tsx:455` notes UI cannot trigger re-verification. |
| **FR-04** | Format Detection & routing | `backend/app/parsers/{registry,service}.py` | `EvidencePage.tsx` | `POST /api/cases/{case_id}/evidence/{evidence_id}/process` | `test_parsers.py`, `test_multi_format_parsers.py` | **VERIFIED** | â€” |
| **FR-05** | Parsing & coverage | `backend/app/parsers/{base,persistence}.py` | `EvidencePage.tsx`, `EventsPage.tsx` | `POST /api/cases/{case_id}/evidence/{evidence_id}/process` | `test_parser_persistence.py`, `test_multi_format_parsers.py` | **VERIFIED** | â€” |
| **FR-06** | Normalization (UTC & ts flags) | `backend/app/parsers/{base,openssh,syslog}.py` | `EventsPage.tsx`, `DataDisplay.tsx` | `GET /api/cases/{case_id}/events` | `test_multi_format_parsers.py` | **VERIFIED** | BSD syslog lacks year/TZ (`INFERRED_YEAR`/`ASSUMED_TZ`). |
| **FR-07** | Provenance (byte/line tracing) | `backend/app/parsers/persistence.py`, `api/events.py` | `EventsPage.tsx`, `EventInspectorModal.tsx` | `GET /api/cases/{case_id}/events/{event_id}` | `test_parser_persistence.py`, `test_api.py` | **VERIFIED** | â€” |
| **FR-08** | Structured Search & filters | `backend/app/api/events.py`, `retrieval/lexical.py` | `EventsPage.tsx`, `RetrievalPage.tsx` | `GET /api/cases/{case_id}/events` | `test_retrieval_enhancements.py`, `test_api.py` | **VERIFIED** | â€” |
| **FR-09** | Keyword Search (FTS5 BM25) | `backend/app/retrieval/lexical.py` | `RetrievalPage.tsx`, `retrieval.ts` | `POST /api/cases/{case_id}/retrieval/search` | `test_retrieval_lexical.py`, `test_fts_repair.py`, `retrieval.test.mjs` | **VERIFIED** | â€” |
| **FR-10** | Semantic Search (BGE-small) | `backend/app/retrieval/{embeddings,vector_store}.py` | `RetrievalPage.tsx` | `POST /api/cases/{case_id}/retrieval/index`, `/search` | `test_retrieval_semantic.py` | **VERIFIED** | Requires local `BAAI/bge-small-en-v1.5` weights. |
| **FR-11** | Hybrid Retrieval (RRF / weighted) | `backend/app/retrieval/{fusion,service}.py` | `RetrievalPage.tsx` | `POST /api/cases/{case_id}/retrieval/search` | `test_retrieval_fusion.py`, `test_retrieval_enhancements.py` | **VERIFIED** | â€” |
| **FR-12** | Cross-Encoder Reranking | `backend/app/retrieval/{reranker,service}.py` | `RetrievalPage.tsx` | `POST /api/cases/{case_id}/retrieval/search` | `test_retrieval_reranker.py`, `test_retrieval_enhancements.py` | **VERIFIED** | CPU warm latency ~578â€“1007 ms (`bge-reranker-base`). |
| **FR-13** | Natural-Language Investigation | `backend/app/investigation/pipeline.py`, `jobs/manager.py` | `InvestigationPage.tsx`, `InvestigationWorkflowPage.tsx`, `investigations.ts` | `POST /api/cases/{case_id}/investigate` | `test_investigation_and_query_ir.py`, `investigation.test.mjs` | **PARTIALLY_IMPLEMENTED** | `services/investigations.ts` is fixture-only; `InvestigationPage.tsx` calls `/claims/extract` instead of `/investigate`. |
| **FR-14** | Cross-Source Correlation | `backend/app/correlation/entities.py`, `api/intelligence.py` | *(none)* | `GET /api/cases/{case_id}/correlate` | `test_investigation_intel.py` | **PARTIALLY_IMPLEMENTED** | Backend verified; no frontend service or UI for `/correlate`. |
| **FR-15** | Chronological Timeline | `backend/app/api/timeline.py` | `TimelinePage.tsx`, `timeline.ts` | `GET /api/cases/{case_id}/timeline` | `test_timeline.py`, `reportsAndTimeline.test.mjs` | **VERIFIED** | â€” |
| **FR-16** | Entity View & Relationships | `backend/app/correlation/entities.py`, `api/intelligence.py` | *(none)* | `POST /entities/extract`, `GET /entities` | `test_investigation_intel.py` | **PARTIALLY_IMPLEMENTED** | Backend entity extraction verified; Entity Graph UI missing. |
| **FR-17** | Local LLM (constrained JSON) | `backend/app/llm/{llamacpp_provider,factory}.py` | `InvestigationPage.tsx`, `InvestigationWorkflowPage.tsx` | `GET /health`, `GET /api/health` | `test_llamacpp_provider.py`, `test_b36_structured_output.py` | **VERIFIED** | Defaults to `FakeLLMProvider` unless `LLM_PROVIDER=llama_cpp` is configured. |
| **FR-18** | Grounded RAG Claim Extraction | `backend/app/verification/extractor.py`, `api/claims.py` | `ClaimVerificationPage.tsx`, `claims.ts` | `POST /api/cases/{case_id}/claims/extract` | `test_claim_extractor.py`, `test_b38_cross_batch_grounding.py`, `claims.test.mjs` | **VERIFIED** | Single-record recall 66.7%; B3.8 micro-batch claim recall unmeasured. |
| **FR-19** | Indian Legal Retrieval | `backend/app/legal/{service,retrieval,vector_store}.py` | `LegalPage.tsx`, `legal.ts` | `POST /api/legal/search`, `/resolve` | `test_legal_corpus.py`, `test_legal_retrieval.py`, `test_legal_hybrid.py` | **VERIFIED** | â€” |
| **FR-20** | Legal Provision Mapping | `backend/app/legal/{case_service,elements_engine}.py` | `LegalPage.tsx`, `legal.ts` | `POST /api/cases/{case_id}/legal/map`, `/suggest` | `test_case_legal_service.py`, `test_case_legal_api.py`, `legalPageIntegration.test.mjs` | **VERIFIED** | â€” |
| **FR-21** | Prompt Injection Protection | `backend/app/verification/extractor.py`, `investigation/pipeline.py` | `ClaimVerificationPage.tsx` | `POST /claims/extract`, `/investigate` | `test_extractor_hardening.py`, `test_benchmark_and_security.py` | **VERIFIED** | â€” |
| **FR-22** | Investigation Reporting | `backend/app/reports/{schemas,service}.py` | `ReportsPage.tsx`, `reports.ts` | `POST /reports/generate`, `GET /download` | `test_reports.py`, `test_audit_repro_and_certificate.py`, `reportsAndTimeline.test.mjs` | **VERIFIED** | â€” |
| **FR-23** | Hash-Chained Audit Ledger | `backend/app/audit/service.py`, `api/audit.py` | `AuditPage.tsx`, `audit.ts` | `GET /audit`, `POST /audit/verify` | `test_audit_repro_and_certificate.py` | **PARTIALLY_IMPLEMENTED** | Backend verified; `AuditPage.tsx` is a fixture-only Preview stub. |
| **FR-24** | Session Reconstruction | `backend/app/correlation/sessions.py`, `api/sessions.py` | `SessionsPage.tsx`, `sessions.ts` | `GET /sessions`, `POST /sessions/reconstruct` | `test_sessions.py`, `test_investigation_intel.py` | **VERIFIED** | â€” |
| **FR-25** | Temporal Pattern Detection | `backend/app/correlation/patterns.py`, `api/intelligence.py` | *(none)* | `GET /patterns/presets`, `POST /patterns/detect` | `test_investigation_intel.py` | **PARTIALLY_IMPLEMENTED** | Backend verified; no frontend UI. |
| **FR-26** | IP Enrichment | `backend/app/correlation/enrichment.py`, `api/intelligence.py` | *(none)* | `GET /enrichment/ips`, `/enrichment/ip/{ip}` | `test_investigation_intel.py` | **PARTIALLY_IMPLEMENTED** | Scope verified; offline GeoIP DB not bundled; no frontend UI. |
| **FR-27** | Constrained Query IR | `backend/app/retrieval/query_ir.py`, `api/investigation.py` | *(used via `/investigate`)* | `POST /query-ir/compile`, `/execute` | `test_investigation_and_query_ir.py`, `test_benchmark_and_security.py` | **VERIFIED** | Backend-only direct endpoints. |
| **FR-28** | Claim Decomposition | `backend/app/verification/{compiler,extractor}.py` | `ClaimVerificationPage.tsx` | `POST /claims/{claim_id}/compile-slots` | `test_investigation_and_query_ir.py`, `test_claim_extractor.py` | **VERIFIED** | â€” |
| **FR-29** | Deterministic Claim Verification | `backend/app/verification/{compiler,engine,predicates}.py` | `ClaimVerificationPage.tsx`, `FindingsPage.tsx` | `POST /claims/{claim_id}/verify`, `/predicates/evaluate` | `test_verification_engine.py`, `claims.test.mjs`, `findings.test.mjs` | **VERIFIED** | â€” |
| **FR-30** | Pseudonymization Gateway & Vault | `backend/app/privacy/{detector,vault,gateway}.py` | `SettingsPage.tsx` (Planned notice) | `GET/PUT /privacy/config`, `POST /pseudonymize`, `/reidentify` | `test_privacy_gateway.py` | **PARTIALLY_IMPLEMENTED** | No UI wiring; `pipeline.py` does not reidentify claims; custom SHA256-CTR+HMAC vault instead of AES-GCM; `/reidentify` lacks `get_current_examiner`. |
| **FR-31** | MITRE ATT&CK Mapping | `backend/app/behaviour/mapper.py`, `api/behaviour.py` | *(none)* | `POST/GET /api/cases/{case_id}/behaviours` | `test_behaviour_mapping.py` | **PARTIALLY_IMPLEMENTED** | Backend verified (6-technique subset); no frontend UI. |
| **FR-32** | Legal KB Temporal Status | `backend/app/legal/{schema,retrieval,validator}.py` | `LegalPage.tsx` | `POST /api/legal/temporal-assessment`, `GET /crosswalk` | `test_legal_temporal.py`, `legalComponents.test.mjs` | **VERIFIED** | â€” |
| **FR-33** | Legal Elements Coverage | `backend/app/legal/elements_engine.py`, `api/legal.py` | `LegalPage.tsx` | `POST /legal/map`, `GET /legal/elements-coverage` | `test_legal_elements_and_validator.py`, `legalComponents.test.mjs` | **VERIFIED** | â€” |
| **FR-34** | Legal ID Closed-Set Validation | `backend/app/legal/validator.py`, `api/legal.py` | `LegalPage.tsx` | `POST /api/legal/validate-ids` | `test_legal_elements_and_validator.py` | **VERIFIED** | â€” |
| **FR-35** | Integrity Anomaly Checks | `backend/app/correlation/integrity.py`, `api/{intelligence,timeline}.py` | `TimelinePage.tsx` (warnings only) | `POST /integrity/analyze`, `GET /integrity` | `test_investigation_intel.py` | **PARTIALLY_IMPLEMENTED** | Surfaced on Timeline; no Case-level UI trigger or dedicated integrity panel. |
| **FR-36** | Reproducibility Manifest | `backend/app/audit/reproducibility.py`, `reports/service.py` | `ReportsPage.tsx` (embedded in reports) | `GET /api/cases/{case_id}/reproducibility` | `test_audit_repro_and_certificate.py` | **VERIFIED** | â€” |
| **FR-37** | BSA Section 63 Certificate Draft | `backend/app/reports/certificate.py`, `api/reports.py` | *(none)* | `GET/POST /reports/certificate-draft` | `test_audit_repro_and_certificate.py` | **PARTIALLY_IMPLEMENTED** | Backend draft watermarked generator verified; not wired in `ReportsPage.tsx`. |
| **FR-38** | Benchmark Harness (`Bench-lite`) | `backend/app/benchmark/{metrics,datasets,runner,cli}.py` | *(none)* | `GET /api/bench/modes`, `POST /api/bench/run` | `test_benchmark_and_security.py` | **VERIFIED** | Uses `n=6` synthetic queries. |
| **FR-39** | Competing Hypotheses (Stretch) | `backend/app/investigation/hypotheses.py`, `api/investigation.py` | *(none)* | `POST /api/cases/{case_id}/hypotheses` | `test_stretch_features.py` | **PARTIALLY_IMPLEMENTED** | Backend verified; no frontend UI. |
| **FR-40** | Graph-Augmented Retrieval (Stretch) | `backend/app/retrieval/graph.py`, `api/retrieval.py` | *(none)* | `POST /api/cases/{case_id}/retrieval/graph` | `test_stretch_features.py` | **PARTIALLY_IMPLEMENTED** | Backend NetworkX graph search verified; no frontend UI. |
| **FR-41** | Multilingual Queries (Stretch) | `backend/app/retrieval/multilingual.py`, `api/retrieval.py` | *(none)* | `GET/POST /retrieval/multilingual` | `test_stretch_features.py` | **PARTIALLY_IMPLEMENTED** | Glossary normalization works; `BAAI/bge-m3` weights absent (`BLOCKED`); no frontend UI. |

---

## 3. Subsystem Implementation Status (All 18 Subsystems)

| # | Subsystem | Backend Status | Frontend Integration | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Case Management & Ingestion | Complete (`cases/`, `evidence/`) | Live API (`CasesPage`, `CaseDetailPage`, `EvidencePage`) | `backend/app/ingestion/` contains only `.gitkeep`. |
| 2 | File Integrity & Provenance | Complete (`hashing.py`, `storage.py`, `integrity.py`) | Partial (`EvidencePage`, `TimelinePage`) | `POST /evidence/{id}/verify` and `/integrity/analyze` not wired in UI. |
| 3 | Multi-Format Parsing | Complete (5 parsers: OpenSSH, Syslog, JSON, CSV, Apache) | Live API (`EvidencePage`, `InvestigationWorkflowPage`) | BSD syslog year inferred at ingestion. |
| 4 | Structured & Hybrid Retrieval | Complete (FTS5, ChromaDB/BGE-small, RRF, BGE-reranker) | Live API (`RetrievalPage`, `EventsPage`) | `/query-ir/*` and `/retrieval/multilingual` have no UI. |
| 5 | Local LLM Inference | Complete (`LlamaCppProvider` + `FakeLLMProvider`) | Health/Workflow (`SettingsPage`, `InvestigationWorkflowPage`) | Uses `fake` provider unless `LLM_PROVIDER=llama_cpp` is set. |
| 6 | Investigation Orchestration | Complete (`InvestigationOrchestrator`, `JobManager`) | Live API (`InvestigationWorkflowPage`) | `services/investigations.ts` is still fixture-only. |
| 7 | Claim Extraction & Verification | Complete (`ClaimExtractor`, `DeterministicVerificationEngine`) | Live API (`ClaimVerificationPage`, `FindingsPage`, `InvestigationPage`) | Fail-closed predicate eligibility recently hardened. |
| 8 | Timeline Reconstruction | Complete (`api/timeline.py`) | Live API (`TimelinePage`) | `forensics/sessions.py` is only a re-export shim. |
| 9 | Sessions, Entities & Correlations | Complete (`correlation/`) | Partial (`SessionsPage` live; Entities/Patterns/IPs missing UI) | `NO_LOCAL_GEOIP_DB` when GeoIP DB absent. |
| 10 | Hypotheses & Graph Retrieval | Complete (`hypotheses.py`, `graph.py`) | Missing UI | Stretch features (`FR-39`, `FR-40`). |
| 11 | MITRE ATT&CK Mapping | Complete (`behaviour/mapper.py`, 6 techniques) | Missing UI | Backend-only (`FR-31`). |
| 12 | Indian Legal KB & Temporal | Complete (`legal/`) | Live API (`LegalPage`) | Closed-set KB validation + temporal BSA/IEA resolution. |
| 13 | Privacy Gateway & Pseudonymization | Complete (`privacy/detector.py`, `gateway.py`) | Planned/Unwired (`SettingsPage`) | Not configurable from UI (`FR-30`). |
| 14 | Vault & Controlled Re-Identification | Complete (`privacy/vault.py`) | Missing UI | Custom SHA256-CTR+HMAC; `/reidentify` lacks `get_current_examiner`. |
| 15 | Audit Chain & Reproducibility | Complete (`audit/service.py`, `reproducibility.py`) | **Preview/Fixture Only** (`AuditPage`) | Major doc/UI mismatch (`AuditPage` ignores `/api/cases/{id}/audit`). |
| 16 | BSA Sec 63 Certificate Draft | Complete (`reports/certificate.py`, DRAFT watermark) | Missing UI | Not exposed in `ReportsPage`. |
| 17 | Report Generation | Complete (`reports/service.py`: HTML, MD, JSON) | Live API (`ReportsPage`) | Jinja2 autoescape + SHA-256 manifest. |
| 18 | Frontend & API Integration | Complete (17 routers in `backend/main.py`) | 15 live/preview routes (`B5` accepted) | Clean Obsidian/Graphite UI; `0` console errors in B5 acceptance. |

---

## 4. End-to-End Readiness Assessment

Across the 14 E2E stages tested via `scratch/run_real_e2e_check.py`, `InvestigationOrchestrator` (`CASE-4A82E06F`), and `CASE-DEMO`:
- **Verified with fresh/real evidence and real models:** Case creation, SHA-256 vaulting, OpenSSH parsing, raw provenance preservation, FTS5 + BGE-small indexing, hybrid + reranked retrieval, Qwen2.5-1.5B GGUF claim extraction, deterministic SQLite verification, timeline & session reconstruction, Indian legal mapping, and verifiable report generation (HTML/MD/JSON).
- **Verified in backend only (missing UI trigger/display):** Entity extraction, cross-source correlation, temporal pattern detection, IP enrichment, MITRE ATT&CK mapping, competing hypotheses, graph retrieval, privacy gateway/re-identification, BSA Section 63 draft certificate, and live audit chain verification.
- **Fixture-only in UI:** `AuditPage.tsx` (`FIXTURE_AUDIT_RECORDS`) and `services/investigations.ts` (`FIXTURE_INVESTIGATIONS`).
- **Blocked external asset:** `BAAI/bge-m3` dense multilingual model weights (`FR-41`) are not staged locally.

---

## 5. Security and Privacy Findings

### Implemented MVP Controls (Verified)
- **Read-Only Evidence & SHA-256 Provenance:** Uploaded files are streamed/hashed and stored separately (`data/cases/<case_id>/evidence/objects/<evidence_id>`); `open_case_db_readonly()` enforces `mode=ro` + `PRAGMA query_only = ON` for verification and Query IR.
- **SQL Injection & Prompt Injection Defenses:** Parameterized `?` queries, `sanitize_fts5_query()`, Pydantic allowlists in `QueryIR`/`VerificationCompiler`, `<evidence_record><![CDATA[...]]></evidence_record>` delimiters with breakout neutralization, and GBNF JSON schema enforcement.
- **Fail-Closed Claim Verification:** Claims initialize `UNVERIFIED`, require `parse_status == "PARSED"`, and reject missing/invalid event types.
- **Legal Safeguards:** Closed-set KB validation (`validate_legal_ids`), non-judgmental disclaimer (`Human-in-the-loop Principle`), and `DRAFT` watermark on BSA Section 63 certificates.

### Critical Security Gaps & MVP-vs-Production Boundaries
1. **Plaintext SQLite (`sqlite3`):** Case databases are **not encrypted at rest**. SQLCipher is a target production requirement only.
2. **Custom Vault Cryptography:** `CasePrivacyVault` uses custom stdlib SHA-256-CTR (`_xor_keystream`) + HMAC-SHA256 with `.privacy_key` stored in the same case directory (`chmod 0o600`, ineffective for NTFS ACL isolation). AES-GCM (`cryptography`) is not installed.
3. **Unauthenticated Dev Mode & Re-identification Gap:** `require_api_auth` defaults to open when `FORENSICLENS_API_TOKEN` is unset in non-production environments; `POST /api/cases/{case_id}/privacy/reidentify` omits `get_current_examiner` and hardcodes `actor_id="examiner"` in the audit log.
4. **Application-Level Audit Chain:** Tampering is detectable via `AuditService.verify_chain()`, but SQLite has no triggers or OS-level WORM protections preventing direct DB modification.

---

## 6. Research & Benchmark Assessment

- **Keyword vs. Semantic/Hybrid Retrieval (`ForensicLens-Bench-lite`, `--real-bge`, `n=6`):** Keyword `Recall@5 = 0.8333` (`p50 = 2.99 ms`); Semantic & Hybrid `Recall@5 = 1.0` (`p50 = 24.07 ms` / `23.98 ms`); Reranked `Recall@5 = 1.0` (`p50 = 1007.47 ms`, `p95 = 3594.62 ms`). **Limitation:** Paired Wilcoxon `pValue = 1.0` (underpowered at `n=6`); `CASE-DEMO` evals use only 9 documents.
- **Legal Retrieval Eval (`N=10` discovery, `25` exact):** FTS5 achieved `nDCG@5 = 0.861` (`0.93 ms` med); Hybrid run (`nDCG@5 = 0.886`) used **hermetic `FakeEmbeddingModel`/`FakeReranker`** (`data/legal/chroma` absent) and measures plumbing only, not real semantic legal accuracy.
- **Claim Extraction (`Qwen2.5-1.5B-Instruct Q4_K_M`, 28-record eval):** Monolithic prompt `7.4%` recall (`2/27`); single-record mode `66.7%` recall (`18/27`), `100%` citation validity, `0%` ISO timestamp accuracy. B3.8 micro-batch ($K=2$) increased raw yield from `6` to `15` (`100%` valid citations), **but B3.8 claim-by-claim recall/precision was not adjudicated against ground truth**.
- **Verification Accuracy (`Bench-lite`, `n=3` synthetic claims):** Verifier ON achieved `0/2` false accepts and `0/1` false rejects; the `1.0` Verifier-OFF false-accept rate is an **assumed baseline**, not an empirical LLM run.
- **Privacy Leakage (`Bench-lite`, `n=5` PII needles):** `L0 = 5/5`, `L1 = 2/5`, `L2 = 1/5`, `L3 = 0/5` leaked.
- **End-to-End CPU Latency:** `46.12s` (9-line 10-stage workflow) to `63.6s` (5-line E2E script); Qwen GGUF (`1.04 GiB`, `10.8â€“13.8 tok/s`, `~1,980 MB` RSS).

---

## 7. Testing Coverage Inventory

- **Backend (`backend/tests/`):** **51 test files**, **822 `def test_` functions** covering DB/migrations, evidence/parsers, lexical/semantic/fusion/reranker retrieval, llama.cpp/B3.6/B3.8 extraction, verification engine, legal corpus/temporal/elements, sessions/timeline/intelligence, privacy/behaviour/audit/reports, workflow orchestrator, and security/benchmark harness. *(Full pytest suite intentionally not executed during this audit to avoid loading GGUF weights).*
- **Frontend (`frontend/tests/`):** **10 `.test.mjs` files**, **137 tests across 27 suites** (`npm test` verified **137/137 passing** against live backend in B5 acceptance).
- **Browser Acceptance (Isolated Chrome CDP):** All 15 routes verified (`0` overflow, `0` console/page errors, `prefers-reduced-motion` verified); 9 desktop (`1440Ã—900`) and 4 mobile (`375Ã—812`) live screenshots inspected in B5 acceptance. No standalone Playwright/Cypress CI suite exists.

---

## 8. Critical Defects & Documentation Contradictions

1. **`AuditPage.tsx` Disconnected from Live Audit API:** `AuditPage.tsx` and `services/audit.ts` serve `FIXTURE_AUDIT_RECORDS` while `backend/app/api/audit.py` is live, contradicting `FULL_SYSTEM_DEMO_VALIDATION.md` and `FEATURE_ACCEPTANCE_MATRIX.md`.
2. **Documentation Contradictions Across Reports:**
   - BGE model availability conflict on `2026-11-23` (`FULL_SYSTEM_DEMO_VALIDATION.md` says missing/503 vs `DEMO_TEST_EVIDENCE.md` saying operational/200).
   - Qwen GGUF SHA-256 & byte-size mismatch (`86cae434...` / `1,116,913,664` bytes in `FINAL_DEMO_READINESS_REPORT.md` & `DEMO_TEST_EVIDENCE.md` vs `6a1a2eb6...` / `1,117,320,736` bytes in `LLM_PIPELINE_COMPLETION_REPORT.md` & `B37_EXTRACTION_QUALITY_EVALUATION.md`).
   - `CASE-DEMO` DB hash/count drift across reports (`49,152` vs `565,248` bytes; `5` vs `9` claims).
3. **`workflowService.test.mjs` Fragility:** Hardcodes historical runtime IDs (`WF_BE94D299DA79`, `CASE-4A82E06F`, `RPT_030657F5D177`) that fail on a fresh database.
4. **Dev Mode Auth / Re-identification Gap:** `POST /privacy/reidentify` trusts `payload.authorized` without `get_current_examiner`.

---

## 9. Incomplete Features & Production-Only Requirements

- **Incomplete UI Coverage (Backend Present, UI Missing/Stubbed):** Audit Ledger live wiring (`FR-23`), Privacy Gateway & Re-identification UI (`FR-30`), BSA Sec 63 Certificate Draft UI (`FR-37`), Entity/Correlation/Pattern/IP UI (`FR-14`, `FR-16`, `FR-25`, `FR-26`), MITRE ATT&CK Behaviour UI (`FR-31`), Competing Hypotheses & Graph Retrieval UI (`FR-39`, `FR-40`), On-demand Evidence Re-verification button (`FR-03`), `services/investigations.ts` live wiring (`FR-13`), and `BAAI/bge-m3` model staging (`FR-41`).
- **Production-Only Requirements (Not Implemented in MVP):** SQLCipher database encryption at rest (`PRAGMA key` + CI FTS5 gate), AES-GCM vault encryption via `cryptography` + OS KMS/DPAPI key protection, mandatory API authentication + RBAC (`FORENSICLENS_API_TOKEN` enforced by default), OS-level WORM/append-only audit storage, and physical air-gapped network isolation.

---

## 10. Prioritized Remaining Work

| Priority | Item | Scope & Rationale |
| :--- | :--- | :--- |
| **P0** *(Before Final Demo)* | Wire `AuditPage.tsx` & `services/audit.ts` to live `GET /api/cases/{id}/audit` & `POST /audit/verify` | Eliminates static fixture data on a visible sidebar route and matches live backend capability (`FR-23`). |
| **P0** *(Before Final Demo)* | Reconcile contradicting Qwen SHA-256, BGE status, and `CASE-DEMO` figures in `DEMO_TEST_EVIDENCE.md` / `FINAL_DEMO_READINESS_REPORT.md` / `FULL_SYSTEM_DEMO_VALIDATION.md` | Prevents viva/evaluator challenges over conflicting checksums and model availability claims. |
| **P0** *(Before Final Demo)* | Verify live demo startup uses `LLM_PROVIDER=llama_cpp` (not `fake`) | Ensures live extraction uses the actual local Qwen GGUF model. |
| **P1** *(Before Academic Submission)* | Add `get_current_examiner` + proper authorization check to `POST /privacy/reidentify` and wire `SettingsPage.tsx` / `ReportsPage.tsx` (`certificate-draft`) / `EvidencePage.tsx` (`verify`) | Closes `FR-03`, `FR-30`, and `FR-37` UI/security gaps cleanly. |
| **P1** *(Before Academic Submission)* | Adjudicate B3.8 micro-batch ($K=2$) claim-by-claim recall/precision against the 27 ground-truth events and document `n=6` Bench-lite statistical limits | Strengthens thesis/evaluation rigor with complete measured extraction metrics. |
| **P2** *(Important Improvement)* | Add UI views/tabs for Entities & Correlations (`FR-14`, `FR-16`), MITRE ATT&CK (`FR-31`), Hypotheses (`FR-39`), and wire `services/investigations.ts` (`FR-13`) | Unlocks already-built backend intelligence capabilities for investigators. |
| **P2** *(Important Improvement)* | Replace hardcoded IDs in `workflowService.test.mjs` with dynamic/isolated fixtures and stage `BAAI/bge-m3` if multilingual demo is desired (`FR-41`) | Makes frontend integration tests portable across clean checkouts. |
| **P3** *(Future Production)* | Implement SQLCipher + FTS5 CI gate, `AESGCM` vault encryption + OS KMS/DPAPI key storage, mandatory auth/RBAC, and WORM audit storage | Required before handling real regulated forensic evidence in production. |

---

## 11. Final Recommendation

ForensicLens is **architecturally sound and demonstrably functional** for its core end-to-end forensic workflow (ingestion $\to$ parsing $\to$ hybrid retrieval $\to$ local LLM claim extraction $\to$ deterministic verification $\to$ timeline/sessions $\to$ Indian legal mapping $\to$ report generation). Complete the three **P0** items (wiring `AuditPage.tsx` to the live `/audit` API, reconciling the conflicting benchmark/checksum numbers across demo docs, and confirming `LLM_PROVIDER=llama_cpp` in the demo environment) prior to the final evaluation, and clearly present SQLCipher, AES-GCM vaulting, and OS-level air-gapping as **P3 production requirements** rather than current MVP features.
