# ForensicLens — Backend Requirement Traceability Matrix (PRD v1.1 | FR-01 to FR-41)

**Authoritative Specification:** `docs/PRD.md` (Version 1.1)  
**Final Milestone Head Branch:** `main` (Commits `90f1a31` through `e193783` + Phase 9 Bench/Security/Docs)  
**Protected Reference DB (`CASE-3E876C3B`):** SHA-256 `F348E20CA27E0DEDE0778C9295ECBEC681084506F10B5560B7F58B250A17C06B` (Verified Unchanged)  
**Protected Demo DB (`CASE-DEMO`):** SHA-256 `CAB57B4CDC619AFF3F9C2BFCC74F1C2AFD2135BF6F73204E9FF65F06ADBFDA5C` (Verified Unchanged)

---

## Functional Requirements Matrix (FR-01 to FR-41)

| Requirement ID | Tier | Implementation Modules | Key Endpoints | Primary Tests | Final Status |
|---|---|---|---|---|---|
| **FR-01** | Base | `app/cases/*`, `app/api/cases.py`, `app/api/deps.py`, `app/config.py` | `POST/GET /api/cases`, `require_api_auth` across routers | `test_database.py`, `test_api.py`, `test_foundations_integrity_auth.py`, `test_benchmark_and_security.py` | **Implemented & Tested** |
| **FR-02** | Base | `app/evidence/service.py`, `app/evidence/storage.py`, `app/api/evidence.py` | `POST/GET /api/cases/{id}/evidence` | `test_evidence.py`, `test_foundations_integrity_auth.py` | **Implemented & Tested** |
| **FR-03** | Base | `app/evidence/hashing.py`, `verify_evidence_integrity_detailed` | `POST /api/cases/{id}/evidence/{ev}/verify` | `test_foundations_integrity_auth.py`, `test_benchmark_and_security.py` | **Implemented & Tested** |
| **FR-04** | Base | `app/parsers/{registry,service,openssh,syslog,json_parser,csv_parser,apache}.py` | `POST /api/cases/{id}/evidence/{ev}/process` | `test_parsers.py`, `test_multi_format_parsers.py` | **Implemented & Tested** |
| **FR-05** | Base | `app/parsers/base.py`, `openssh.py` (`sudo`), `persistence.py` | `coverageRatio` in `ProcessEvidenceResponse` | `test_parser_persistence.py`, `test_multi_format_parsers.py` | **Implemented & Tested** |
| **FR-06** | Base | `normalize_timestamp_detailed` (`EXACT`, `ASSUMED_TZ`, `INFERRED_YEAR`) | Timestamp fields on `/events` & `/timeline` | `test_multi_format_parsers.py` | **Implemented & Tested** |
| **FR-07** | Base | `app/parsers/persistence.py`, `app/api/events.py` | `GET /api/cases/{id}/events/{event_id}` | `test_parser_persistence.py`, `test_api.py` | **Implemented & Tested** |
| **FR-08** | Base | `app/api/events.py`, `app/retrieval/{schemas,lexical}.py` | `GET /events` & `POST /retrieval/search` (`srcIpScope`, `host`, `source`) | `test_retrieval_enhancements.py`, `test_api.py` | **Implemented & Tested** |
| **FR-09** | Base | `app/retrieval/lexical.py`, `002`/`006` FTS5 tables | `POST /retrieval/search` (`KEYWORD_ONLY`) | `test_retrieval_lexical.py`, `test_fts_repair.py` | **Implemented & Tested** |
| **FR-10** | Base | `app/retrieval/{embeddings,vector_store}.py` | `POST /retrieval/index`, `SEMANTIC_ONLY` | `test_retrieval_semantic.py`, Bench `--real-bge` | **Implemented & Tested** |
| **FR-11** | Base | `app/retrieval/{fusion,service}.py` (`RRF` + `WEIGHTED`) | `POST /retrieval/search` (`fusionStrategy`, `diagnostics`) | `test_retrieval_fusion.py`, `test_retrieval_enhancements.py` | **Implemented & Tested** |
| **FR-12** | Base | `app/retrieval/{reranker,service}.py` | `HYBRID_RERANKED` + `rerankerScoreNote` | `test_retrieval_reranker.py`, `test_retrieval_enhancements.py` | **Implemented & Tested** |
| **FR-13** | Base | `app/jobs/manager.py`, `app/investigation/pipeline.py`, `app/api/investigation.py` | `POST /investigate`, `GET /investigations/{inv}/status` | `test_investigation_and_query_ir.py`, Real E2E | **Implemented & Tested** |
| **FR-14** | Base | `app/correlation/entities.py` (`correlate_cross_source_events`) | `GET /api/cases/{id}/correlate` | `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-15** | Base | `app/api/timeline.py` (`timestampUncertain`, `integrityWarnings`, `summary`) | `GET /api/cases/{id}/timeline` | `test_timeline.py`, `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-16** | Base | `app/correlation/entities.py` (`entities`, `event_entities`) | `POST /entities/extract`, `GET /entities` | `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-17** | Base | `app/llm/llamacpp_provider.py`, `backend/main.py` (`/api/health`) | `GET /health`, `GET /api/health` | `test_foundations_integrity_auth.py`, Real Qwen E2E | **Implemented & Tested** |
| **FR-18** | Base | `app/verification/extractor.py`, `app/investigation/pipeline.py` | `POST /claims/extract`, `POST /investigate` | `test_claim_extractor.py`, `test_investigation_and_query_ir.py` | **Implemented & Tested** |
| **FR-19** | Base | `app/legal/{service,retrieval,data/curated_corpus.json,data/extended_statutes_2026.json}` | `POST /legal/search`, `POST /legal/resolve`, `GET /legal/provisions` | `test_legal_corpus.py`, `test_legal_elements_and_validator.py` | **Implemented & Tested** |
| **FR-20** | Base | `app/legal/{case_service,elements_engine}.py`, `app/api/legal.py` | `POST /cases/{id}/legal/map`, `/provisions`, `/suggest` | `test_case_legal_service.py`, `test_legal_elements_and_validator.py` | **Implemented & Tested** |
| **FR-21** | Base | `app/verification/extractor.py`, `app/investigation/pipeline.py` | Passive XML/CDATA delimiters + injection warning | `test_investigation_and_query_ir.py`, `test_benchmark_and_security.py` | **Implemented & Tested** |
| **FR-22** | Base | `app/reports/{schemas,service}.py`, `app/api/reports.py` | `POST /reports/generate`, `GET /reports/{id}/download` | `test_reports.py`, `test_audit_repro_and_certificate.py` | **Implemented & Tested** |
| **FR-23** | Base | `app/audit/service.py`, `app/api/audit.py` | `GET /audit`, `POST /audit/verify` | `test_audit_repro_and_certificate.py` | **Implemented & Tested** |
| **FR-24** | Core | `app/correlation/sessions.py`, `app/api/sessions.py` | `GET /sessions`, `POST /sessions/reconstruct` | `test_sessions.py`, `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-25** | Core | `app/correlation/patterns.py`, `app/api/intelligence.py` | `GET /patterns/presets`, `POST /patterns/detect` | `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-26** | Core | `app/correlation/enrichment.py`, `app/api/intelligence.py` | `GET /enrichment/ips`, `/enrichment/ip/{ip}` | `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-27** | Core | `app/retrieval/query_ir.py`, `app/api/investigation.py` | `POST /query-ir/compile`, `POST /query-ir/execute` | `test_investigation_and_query_ir.py`, `test_benchmark_and_security.py` | **Implemented & Tested** |
| **FR-28** | Core | `app/verification/compiler.py` (`claim_slots`), `schemas.py` | `POST /claims/{id}/compile-slots` | `test_investigation_and_query_ir.py` | **Implemented & Tested** |
| **FR-29** | Core | `app/verification/{compiler,engine,predicates}.py` | `POST /predicates/evaluate`, `POST /claims/{id}/verify` | `test_verification_engine.py`, `test_investigation_and_query_ir.py` | **Implemented & Tested** |
| **FR-30** | Core | `app/privacy/{detector,vault,gateway}.py`, `app/api/privacy.py` | `GET/PUT /privacy/config`, `/pseudonymize`, `/reidentify` | `test_privacy_gateway.py` | **Implemented & Tested** |
| **FR-31** | Core | `app/behaviour/mapper.py`, `app/api/behaviour.py` | `POST /behaviours/map`, `GET /behaviours` | `test_behaviour_mapping.py` | **Implemented & Tested** |
| **FR-32** | Core | `app/legal/{schema,retrieval,validator}.py`, `extended_statutes_2026.json` | `POST /legal/temporal-assessment`, `GET /legal/crosswalk` | `test_legal_temporal.py`, `test_legal_elements_and_validator.py` | **Implemented & Tested** |
| **FR-33** | Core | `app/legal/elements_engine.py`, `app/api/legal.py` | `POST /legal/map`, `GET /legal/elements-coverage` | `test_legal_elements_and_validator.py` | **Implemented & Tested** |
| **FR-34** | Core | `app/legal/validator.py` (`validate_legal_ids`), `app/api/legal.py` | `POST /legal/validate-ids`, `/cases/{id}/legal/map` | `test_legal_elements_and_validator.py` | **Implemented & Tested** |
| **FR-35** | Core | `app/correlation/integrity.py`, `app/api/intelligence.py` | `POST /integrity/analyze`, `GET /integrity` | `test_investigation_intel.py` | **Implemented & Tested** |
| **FR-36** | Core | `app/audit/reproducibility.py`, `app/api/audit.py` | `GET /reproducibility` | `test_audit_repro_and_certificate.py` | **Implemented & Tested** |
| **FR-37** | Core | `app/reports/certificate.py`, `app/api/reports.py` | `GET/POST /reports/certificate-draft` | `test_audit_repro_and_certificate.py` | **Implemented & Tested** |
| **FR-38** | Core | `app/benchmark/{metrics,datasets,runner,cli}.py`, `app/api/bench.py` | `GET /api/bench/modes`, `POST /api/bench/run`, `python -m app.benchmark.cli` | `test_benchmark_and_security.py`, CLI `--real-bge` | **Implemented & Tested** |
| **FR-39** | Stretch | `app/investigation/hypotheses.py`, `app/api/investigation.py` | `POST /api/cases/{id}/hypotheses` | `test_stretch_features.py` | **Implemented & Tested** |
| **FR-40** | Stretch | `app/retrieval/graph.py`, `app/api/retrieval.py` | `POST /api/cases/{id}/retrieval/graph` | `test_stretch_features.py` | **Implemented & Tested** |
| **FR-41** | Stretch | `app/retrieval/multilingual.py`, `app/api/retrieval.py` | `GET /multilingual/status`, `POST /multilingual` | `test_stretch_features.py` | **Implemented w/ External Weight Limitation** (Devanagari/Hinglish lexicon normalizer + offline `BGE-M3` detector work; `BAAI/bge-m3` dense weights absent from local HF cache and downloads prohibited) |
