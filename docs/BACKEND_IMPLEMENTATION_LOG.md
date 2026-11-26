# ForensicLens — Backend Implementation Log

## Baseline Snapshot (Phase 0)
- **Branch / Initial HEAD:** `main` @ `ce6ab7f` (`feat(retrieval): make keyword mode the default baseline`)
- **Pre-existing Uncommitted Work Preserved:** `backend/app/api/workflow.py`, `backend/app/workflow/*`, `backend/tests/test_workflow_orchestrator.py`, frontend files, and prior validation docs (diffs archived in `scratch/`).
- **Protected Databases Verified Unchanged Throughout:**
  - `data/cases/CASE-3E876C3B/case.db`: `F348E20CA27E0DEDE0778C9295ECBEC681084506F10B5560B7F58B250A17C06B`
  - `data/cases/CASE-DEMO/case.db`: `CAB57B4CDC619AFF3F9C2BFCC74F1C2AFD2135BF6F73204E9FF65F06ADBFDA5C`
- **Migration Preservation:** Migrations `001` through `007` remain strictly byte-identical to protect `test_fts_repair.py` checksum verification and historical databases.

## Milestone Commits

1. **Commit 1 (`90f1a31`) — Foundations & Auth (`FR-01`, `FR-02`, `FR-03`)**:
   - Added upload limit & token configuration (`app/config.py`), fail-closed `require_api_auth` guard (`app/api/deps.py`), on-demand `/evidence/{id}/verify` + `HASH_MISMATCH`/`MISSING_ARTIFACT` persistence into `integrity_findings`, and `coverageRatio` reporting.
2. **Commit 2 (`5214d83`) — Parsers & Normalization (`FR-04` – `FR-07`)**:
   - Added `GenericSyslogParser`, `JSONLogParser`, `CSVLogParser`, `ApacheLogParser`, OpenSSH `sudo` command parsing, content-sniffed format detector with explicit `UNSUPPORTED` reporting, and detailed timestamp normalization (`EXACT`, `ASSUMED_TZ`, `INFERRED_YEAR` with month-rollover).
3. **Commit 3 (`c4bca7e`) — Hybrid & Structured Search (`FR-08` – `FR-12`)**:
   - Added `src_ip_scope`, `host`, `source` filtering across Events & Retrieval (`KEYWORD_ONLY`, `SEMANTIC_ONLY`, `HYBRID`, `HYBRID_RERANKED`), configurable `weighted_fusion`, timing diagnostics, and non-calibrated reranker score disclosures.
4. **Commit 4 (`aed1228`) — Investigation Intelligence (`FR-14` – `FR-16`, `FR-24` – `FR-26`, `FR-35`)**:
   - Added offline IP/GeoIP/ASN enrichment, entity extraction & cross-source alias clustering, persisted session reconstruction (`USER_IP`, `USER`, `IP`, `HOST_USER`), multi-step temporal pattern engine, clock-skew/gap/reversal/truncation integrity detector, and timeline uncertainty summaries.
5. **Commit 5 (`a24823f`) — Grounded Local Investigation (`FR-13`, `FR-17`, `FR-18`, `FR-21`)**:
   - Added SQLite `investigations` & `jobs` `JobManager`, unified `run_local_investigation` pipeline with prompt-injection flagging & untrusted-data isolation, and `/investigate` + `/investigations/{id}/status` APIs.
6. **Commit 6 (`f23f1e4`) — Claim Verification & Query IR (`FR-27` – `FR-29`)**:
   - Added constrained `QueryIR` schema/NL compiler & parameterized executor rejecting raw SQL, plus `VerificationCompiler` resolving `claim_slots` and executing read-only typed SQL predicates (`EXISTS`, `COUNT`, `ATTRIBUTE_EQ`, `TIME_ORDER`, `SEQUENCE`).
7. **Commit 7 (`24a22a4`) — Privacy Gateway & Vault (`FR-30`)**:
   - Implemented L0–L3 PII detection & reversible case-consistent tokenization, encrypted local vault (SHA-256-CTR + HMAC-SHA256), L0 explicit confirmation gate, authorized re-identification, and LLM prompt gateway wiring.
8. **Commit 8 (`b22e502`) — ATT&CK Behaviour Mapping (`FR-19`, `FR-20`)**:
   - Implemented deterministic local MITRE ATT&CK technique mapper (`T1110`, `T1078`, `T1548.003`, `T1059`, `T1005`, `T1087`) persisting `behaviour_mappings` with `/behaviours` endpoints.
9. **Commit 9 (`73e0e11`) — Legal Mapping & Elements Coverage (`FR-19`, `FR-20`, `FR-31` – `FR-34`)**:
   - Added `extended_statutes_2026.json` (10 additional IT Act / BNS / BNSS / DPDP / CERT-In provisions), Indian statutory crosswalk (`IEA<->BSA`, `IPC<->BNS`, `CrPC<->BNSS`), closed-set `validate_legal_ids`, and automated `Elements Coverage Matrix` separating `REQUIRES_HUMAN_JUDGMENT` from observable telemetry.
10. **Commit 10 (`41458e5`) — Hash-Chained Audit & Reproducibility (`FR-23`, `FR-36`)**:
    - Implemented canonical SHA-256 hash-chained `audit_records` + tamper detector (`AuditService.verify_chain`), `/audit` + `/reproducibility` APIs, and deterministic repeat-run manifest comparison.
11. **Commit 11 (`c8ebad7`) — Reports & Draft BSA s.63 Certificate (`FR-22`, `FR-37`)**:
    - Implemented watermarked `DRAFT` BSA Section 63(4) certificate generator (`/reports/certificate-draft`) and enriched investigation reports with entity/behaviour/integrity summaries and reproducibility metadata.
12. **Commit 12 (`e193783`) — Stretch Features (`FR-39`, `FR-40`, `FR-41`)**:
    - Implemented competing hypotheses with mandatory counter-evidence (`/hypotheses`), case-isolated NetworkX multi-hop graph traversal + RRF fusion (`/retrieval/graph`), and Hindi Devanagari / Hinglish query normalization + offline `BGE-M3` cache checker (`/retrieval/multilingual`).
13. **Phase 9 (`ForensicLens-Bench-lite`, Security Suite & Docs)**:
    - Implemented `app/benchmark/` (`FR-38`), comprehensive HTTP & service security tests, executed real-model (`Qwen2.5-1.5B-Instruct Q4_K_M`, `BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`) validation, and finalized documentation.
