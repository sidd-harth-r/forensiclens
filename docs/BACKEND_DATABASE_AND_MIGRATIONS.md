# ForensicLens — Database & Migration Architecture

## 1. Per-Case SQLite Isolation (`data/cases/<case_id>/case.db`)
Each investigation owns an isolated SQLite WAL-mode database (`PRAGMA foreign_keys = ON`, `SCHEMA_VERSION = 7`).

### Applied Migrations (`backend/migrations/`)
- `001_initial.sql`: Core schema (`cases`, `evidence_files`, `raw_records`, `events`, `events_fts`, `sessions`, `session_events`, `entities`, `event_entities`, `investigations`, `jobs`, `claims`, `claim_slots`, `claim_evidence`, `claim_verifications`, `behaviour_mappings`, `integrity_findings`, `privacy_configs`, `audit_records`, `reports`).
- `002_raw_records_fts.sql`: Full-text FTS5 virtual index (`raw_records_fts`) and triggers.
- `003_claim_verification.sql`: Verification columns & append-only triggers on `claim_verifications`.
- `004_claims_confidence.sql`: Extractor confidence column preservation.
- `005_extraction_runs.sql`: Immutable extraction run provenance (`extraction_runs`, `claims.extraction_run_id`).
- `006_rebuild_raw_records_fts.sql`: FTS5 rebuild & integrity check repair.
- `007_case_legal_mappings.sql`: Case legal provision mappings, frozen statutory snapshots, element evaluations, element evidence links, and immutable `case_legal_audit_history` triggers.

## 2. Preservation & Immutability Guarantees
- Migrations `001`–`007` are SHA-256 checksum verified in `backend/tests/test_fts_repair.py` and must never be edited.
- Append-only triggers block `UPDATE` / `DELETE` on `claim_verifications` and `case_legal_audit_history`.
- Canonical hash chains protect `audit_records` via `AuditService.verify_chain`.
- Encrypted `.privacy_vault.json` lives outside `case.db` inside `case_dir` so public SQL backups/queries never expose decrypted PII.

## 3. Protected Reference Databases
- `data/cases/CASE-3E876C3B/case.db` — Reference fixture DB (unmodified; SHA-256 `F348E20CA27E0DEDE0778C9295ECBEC681084506F10B5560B7F58B250A17C06B`).
- `data/cases/CASE-DEMO/case.db` — Demo DB (unmodified; SHA-256 `CAB57B4CDC619AFF3F9C2BFCC74F1C2AFD2135BF6F73204E9FF65F06ADBFDA5C`).
- All automated tests execute against ephemeral `tmp_path` or `tempfile.TemporaryDirectory` workspaces.
