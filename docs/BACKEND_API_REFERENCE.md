# ForensicLens — Backend API Reference

All case-scoped routes enforce path identifier validation (`validate_identifier`) and `require_api_auth` (`Authorization: Bearer <token>` or `X-ForensicLens-Token` header when `ENVIRONMENT=production`, `REQUIRE_AUTH=true`, or `FORENSICLENS_API_TOKEN` is configured).

## System & Benchmark
- `GET /health`, `GET /api/health` — Service health, software version, offline status, auth requirement, local LLM/embedding/reranker readiness.
- `GET /api/bench/modes` — Supported `ForensicLens-Bench-lite` evaluation modes and metrics.
- `POST /api/bench/run` — Execute reproducible `ForensicLens-Bench-lite` suite (`useRealBge`, `k`, `seed`).

## Cases & Evidence (FR-01 – FR-07)
- `POST /api/cases`, `GET /api/cases`, `GET /api/cases/{case_id}` — Case lifecycle and metadata.
- `POST /api/cases/{case_id}/evidence`, `GET /api/cases/{case_id}/evidence` — Evidence ingestion (SHA-256, max upload size enforcement) and listing.
- `POST /api/cases/{case_id}/evidence/{evidence_id}/process` — Detect format, extract raw records/events, return parser coverage (`coverageRatio`).
- `POST /api/cases/{case_id}/evidence/{evidence_id}/verify` — Recompute SHA-256 against vault file; records `HASH_MISMATCH` / `MISSING_ARTIFACT` into `integrity_findings` on mismatch.

## Events, Timeline, Sessions & Intelligence (FR-08, FR-14 – FR-16, FR-24 – FR-26, FR-35)
- `GET /api/cases/{case_id}/events` — Paginated, FTS5-searchable events with filters (`event_type`, `severity`, `user`, `src_ip`, `src_ip_scope`, `host`, `source`, `from`, `to`).
- `GET /api/cases/{case_id}/timeline` — Chronological timeline with `timestampConfidence`, `tzAssumed`, `timestampUncertain`, `integrityWarnings`, and `summary.limitations`.
- `GET /api/cases/{case_id}/sessions`, `GET /api/cases/{case_id}/sessions/{session_id}` — Session reconstruction (`USER_IP`, `USER`, `IP`, `HOST_USER`).
- `POST /api/cases/{case_id}/sessions/reconstruct` — Reconstruct & persist into `sessions` and `session_events`.
- `POST /api/cases/{case_id}/entities/extract`, `GET /api/cases/{case_id}/entities` — Entity extraction & persistence.
- `GET /api/cases/{case_id}/correlate` — Cross-source entity linkages & alias clusters.
- `GET /api/cases/{case_id}/patterns/presets`, `POST /api/cases/{case_id}/patterns/detect` — Multi-step temporal sequence detection.
- `POST /api/cases/{case_id}/integrity/analyze`, `GET /api/cases/{case_id}/integrity` — Time reversal, log gaps, clock skew, sequence gaps, truncation analysis.
- `GET /api/cases/{case_id}/enrichment/ips`, `GET /api/cases/{case_id}/enrichment/ip/{ip_address}` — Offline IP scope & local ASN/Geo lookup.

## Retrieval, Graph & Multilingual (FR-09 – FR-12, FR-40, FR-41)
- `GET /api/cases/{case_id}/retrieval/status` — Vector collection & local model readiness.
- `POST /api/cases/{case_id}/retrieval/index` — Incremental or full case Chroma indexing.
- `POST /api/cases/{case_id}/retrieval/search` — Hybrid retrieval (`KEYWORD_ONLY`, `SEMANTIC_ONLY`, `HYBRID`, `HYBRID_RERANKED`) supporting `RRF`/`WEIGHTED` fusion and extended filters.
- `POST /api/cases/{case_id}/retrieval/graph` — NetworkX multi-hop entity-event traversal + hybrid RRF fusion.
- `GET /api/cases/{case_id}/retrieval/multilingual/status`, `POST /api/cases/{case_id}/retrieval/multilingual` — Offline Hindi Devanagari / Hinglish normalization & `BGE-M3` cache status.

## Investigation, Query IR, Predicates, Privacy & Hypotheses (FR-13, FR-17 – FR-18, FR-27 – FR-30, FR-39)
- `POST /api/cases/{case_id}/query-ir/compile`, `POST /api/cases/{case_id}/query-ir/execute` — Constrained NL-to-QueryIR compilation & safe SQL execution.
- `POST /api/cases/{case_id}/investigate`, `GET /api/cases/{case_id}/investigations/{investigation_id}/status` — Grounded local pipeline (sync/background) tracked in SQLite `investigations`/`jobs`.
- `POST /api/cases/{case_id}/claims/extract`, `GET /api/cases/{case_id}/claims`, `POST /api/cases/{case_id}/claims/{claim_id}/verify`, `GET /api/cases/{case_id}/claims/{claim_id}/history` — Claims & append-only verification history.
- `POST /api/cases/{case_id}/claims/{claim_id}/compile-slots`, `POST /api/cases/{case_id}/predicates/evaluate` — Typed slot compilation (`claim_slots`) and read-only SQL predicates (`EXISTS`, `COUNT`, `ATTRIBUTE_EQ`, `TIME_ORDER`, `SEQUENCE`).
- `POST /api/cases/{case_id}/hypotheses` — Competing hypotheses with mandatory counter-evidence & uncertainty ranking.
- `GET /api/cases/{case_id}/privacy/config`, `PUT /api/cases/{case_id}/privacy/config`, `POST /api/cases/{case_id}/privacy/pseudonymize`, `POST /api/cases/{case_id}/privacy/reidentify` — L0–L3 privacy gateway & vault.

## Behaviours, Legal, Audit, Reproducibility & Reporting (FR-19 – FR-23, FR-31 – FR-37)
- `POST /api/cases/{case_id}/behaviours/map`, `GET /api/cases/{case_id}/behaviours` — MITRE ATT&CK subset mapper.
- `POST /api/legal/resolve`, `POST /api/legal/search`, `GET /api/legal/provisions`, `GET /api/legal/provisions/{legal_id}`, `POST /api/legal/temporal-assessment`, `GET /api/legal/crosswalk`, `POST /api/legal/validate-ids` — Global legal KB & statutory crosswalk.
- `GET /api/cases/{case_id}/legal/provisions`, `POST /api/cases/{case_id}/legal/suggest`, `POST /api/cases/{case_id}/legal/map`, `GET /api/cases/{case_id}/legal/elements-coverage`, CRUD element endpoints — Case legal mapping & automated elements coverage matrix.
- `GET /api/cases/{case_id}/audit`, `POST /api/cases/{case_id}/audit/verify`, `GET /api/cases/{case_id}/reproducibility` — Hash-chained audit trail & deterministic reproducibility manifests.
- `POST /api/cases/{case_id}/reports/generate`, `GET /api/cases/{case_id}/reports`, `GET /api/cases/{case_id}/reports/{report_id}/download`, `POST|GET /api/cases/{case_id}/reports/certificate-draft` — Forensic reports & Draft BSA Sec 63(4) certificate.
- `POST /api/workflow/start`, `GET /api/workflow/...` — Interactive multi-stage UI investigation workflow endpoints.
