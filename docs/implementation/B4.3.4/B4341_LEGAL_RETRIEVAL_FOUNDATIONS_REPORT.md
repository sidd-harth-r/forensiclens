# ForensicLens B4.3.4.1 — Legal Retrieval Foundations Implementation Report

**Milestone**: B4.3.4.1 — Legal Retrieval Foundations
**Date**: November 22, 2026
**Status**: COMPLETE
**Architecture Reference**: [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary

Milestone B4.3.4.1 ("Legal Retrieval Foundations") establishes the database infrastructure, standalone FTS5 search index, transactional synchronization mechanics, and strict integrity verification required for hybrid statutory retrieval in ForensicLens.

All scope requirements from the approved architecture have been implemented, verified against the physical legal database at `data/legal/legal_kb.db`, and validated across 19 unit and integration tests. Per-case forensic data (`CASE-3E876C3B`) was strictly isolated and remained unmodified.

---

## 2. Key Architectural Components Implemented

### 2.1 Configuration Path Helpers (`backend/app/config.py`)
- Implemented `get_legal_dir() -> Path` resolving to `data/legal`.
- Implemented `get_legal_kb_path() -> Path` resolving to `data/legal/legal_kb.db`.
- Implemented `get_legal_chroma_dir() -> Path` resolving to `data/legal/chroma`.
- All paths respect the central `DATA_DIR` configuration.

### 2.2 FTS5 Virtual Table Schema & Rebuild Routine (`backend/app/legal/schema.py`)
- Created standalone FTS5 virtual table `legal_provisions_fts` in `LEGAL_KB_DDL`:
  ```sql
  CREATE VIRTUAL TABLE IF NOT EXISTS legal_provisions_fts USING fts5(
      legal_id UNINDEXED,
      act,
      section,
      title,
      text,
      elements_text,
      tokenize = 'unicode61'
  );
  ```
- Implemented `rebuild_fts_index(conn: sqlite3.Connection) -> int`:
  - Drops existing `legal_provisions_fts`.
  - Recreates the table using DDL.
  - Aggregates element descriptions per provision via `GROUP_CONCAT(COALESCE(description, ''), ' ')`.
  - Repopulates FTS5 index from `legal_provisions` and `legal_elements`.
  - Returns the total count of indexed provisions.

### 2.3 Retrieval Models & Enums (`backend/app/legal/models.py`)
- **Procedural and Evidentiary Context Enums**:
  - `ProceedingType`: `INVESTIGATION`, `TRIAL`, `INQUIRY`.
  - `EvidentiaryContext`: `PRIMARY_DEVICE`, `EXTRACTED_IMAGE`, `SERVER_LOG`.
- **Statutory Retrieval Assessment Enum**:
  - `TemporalAssessmentStatus`:
    - `CURRENT_IN_FORCE`
    - `HISTORICAL_SUPERSEDED`
    - `HISTORICAL_STRUCK_DOWN`
    - `NOT_COMMENCED_ON_DATE`
    - `UNRESOLVED_TRANSITIONAL`
    - `HUMAN_REVIEW_REQUIRED`
- **Retrieval Request & Candidate Models**:
  - `LegalElementResult`: Individual element match data.
  - `ExactCitationMatchResult` & `CitationMatchMetadata`: Deterministic citation lookup contracts without artificial similarity scores.
  - `LegalCandidateResult`: Hybrid retrieval candidate model supporting semantic and lexical scoring with temporal assessment status.
  - `LegalRetrievalRequest` & `LegalRetrievalResponse`: Full request and response contracts supporting closed-set legal ID validation, procedural context, and provenance tracking.
  - `LegalIndexManifest`: Manifest format for index versioning and integrity tracking.
- **Import Metrics Updates**:
  - `ImportReport` updated with `fts_synced_provisions: int` and `historical_provisions_retained: int`.

### 2.4 Transactional Importer Synchronization & Integrity Verification (`backend/app/legal/importer.py`)
- **Historical Provision Preservation**:
  - Provisions already present in `legal_provisions` that are not in the new manifest are **never** physically deleted.
  - Their historical statutory versions, source documents, hashes, and provenance are strictly preserved.
  - Tracked explicitly via `historical_provisions_retained`.
- **FTS5 Synchronization**:
  - Inserts new provisions into `legal_provisions_fts`.
  - Synchronizes changed text, title, section, or elements on existing provisions:
    - Pre-formats `elements_text` from provision elements.
    - Updates `legal_provisions_fts` row matching `legal_id`.
  - Prunes orphaned FTS entries if any exist (`legal_id NOT IN (SELECT legal_id FROM legal_provisions)`).
- **Integrity Checks**:
  1. **Two Independent CTE Set Differences**:
     ```sql
     WITH relational_ids AS (SELECT legal_id FROM legal_provisions),
     fts_ids AS (SELECT legal_id FROM legal_provisions_fts)
     SELECT
         (SELECT COUNT(*) FROM (SELECT legal_id FROM relational_ids EXCEPT SELECT legal_id FROM fts_ids)) AS relational_only_count,
         (SELECT COUNT(*) FROM (SELECT legal_id FROM fts_ids EXCEPT SELECT legal_id FROM relational_ids)) AS fts_only_count;
     ```
     Raises `CorpusImportError` if either `relational_only_count > 0` or `fts_only_count > 0`.
  2. **Count Parity**: Asserts `prov_count == fts_count`.
  3. **Distinct ID Parity**: Asserts `prov_count == distinct_fts`.
- **Atomic Rollback**:
  - All relational and FTS mutations execute within `with conn:` context.
  - Any integrity check failure or database error triggers automatic rollback, leaving the database unchanged.

---

## 3. Database Initialization & Seeding Metrics

The physical legal knowledge base at `data/legal/legal_kb.db` was initialized and populated using `curated_corpus.json`:

| Metric | Value | Details |
|---|---|---|
| **Database File** | `data/legal/legal_kb.db` | Initialized with foreign keys and WAL mode |
| **Source Documents** | 3 | BSA 2023 (`SRC-BSA-2023`), IT Act 2000 (`SRC-ITACT-2000`), IEA 1872 (`SRC-IEA-1872`) |
| **Total Provisions** | 8 | All 8 curated provisions ingested |
| **Active Provisions (`IN_FORCE`)** | 6 | `LEG-BSA-SEC-61`, `LEG-BSA-SEC-62`, `LEG-BSA-SEC-63`, `LEG-ITACT-SEC-43`, `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-66C` |
| **Historical Provisions (`SUPERSEDED`)** | 1 | `LEG-IEA-SEC-65B` (Indian Evidence Act, 1872) |
| **Historical Provisions (`STRUCK_DOWN`)** | 1 | `LEG-ITACT-SEC-66A` (Information Technology Act, 2000) |
| **Total Legal Elements** | 16 | Extracted and linked to provisions |
| **FTS5 Indexed Rows** | 8 | Matched to all 8 provisions |
| **Distinct FTS Legal IDs** | 8 | Zero duplicates |
| **Relational-only ID Count** | 0 | Exact set parity |
| **FTS-only ID Count** | 0 | Exact set parity |
| **Idempotent Re-import** | Verified | 0 inserted, 8 skipped, 8 FTS synced, 0 errors |

### Provision Inventory in `legal_kb.db`:
1. `LEG-BSA-SEC-61` — Bharatiya Sakshya Adhiniyam, 2023, s. 61 (*Admissibility of electronic records*) [IN_FORCE]
2. `LEG-BSA-SEC-62` — Bharatiya Sakshya Adhiniyam, 2023, s. 62 (*Special provisions as to evidence relating to electronic record*) [IN_FORCE]
3. `LEG-BSA-SEC-63` — Bharatiya Sakshya Adhiniyam, 2023, s. 63 (*Admissibility of electronic records in proceedings (Certificate)*) [IN_FORCE]
4. `LEG-IEA-SEC-65B` — Indian Evidence Act, 1872, s. 65B (*Admissibility of electronic records [Historic/Superseded]*) [SUPERSEDED]
5. `LEG-ITACT-SEC-43` — Information Technology Act, 2000, s. 43 (*Penalty and compensation for damage to computer, computer system, etc.*) [IN_FORCE]
6. `LEG-ITACT-SEC-66` — Information Technology Act, 2000, s. 66 (*Computer related offences*) [IN_FORCE]
7. `LEG-ITACT-SEC-66A` — Information Technology Act, 2000, s. 66A (*Punishment for sending offensive messages through communication service, etc.*) [STRUCK_DOWN]
8. `LEG-ITACT-SEC-66C` — Information Technology Act, 2000, s. 66C (*Punishment for identity theft*) [IN_FORCE]

---

## 4. Test Execution & Verification

### 4.1 Legal Corpus & Foundations Test Suite (`backend/tests/test_legal_corpus.py`)
Executed: `python -m pytest backend/tests/test_legal_corpus.py -v -o pythonpath=backend`

```
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_manifest_file_exists PASSED [  5%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_manifest_parses_as_valid_json PASSED [ 10%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_manifest_schema_conformance PASSED [ 15%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_statutory_sources_validity PASSED [ 21%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_provisions_count_and_provenance PASSED [ 26%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_provisions_elements_structure PASSED [ 31%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_historical_and_superseded_provisions PASSED [ 36%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_excluded_provisions_policy PASSED [ 42%]
backend/tests/test_legal_corpus.py::TestLegalCorpusManifest::test_legal_id_deterministic_format PASSED [ 47%]
backend/tests/test_LegalImporter::test_init_database PASSED [ 52%]
backend/tests/test_LegalImporter::test_import_corpus_end_to_end PASSED [ 57%]
backend/tests/test_LegalImporter::test_import_idempotency PASSED [ 63%]
backend/tests/test_LegalImporter::test_fts5_virtual_table_initialized_and_searchable PASSED [ 68%]
backend/tests/test_LegalImporter::test_fts5_changed_text_synchronization PASSED [ 73%]
backend/tests/test_LegalImporter::test_historical_preservation_when_provision_absent_from_new_manifest PASSED [ 78%]
backend/tests/test_LegalImporter::test_fts5_parity_and_two_independent_set_differences PASSED [ 84%]
backend/tests/test_LegalImporter::test_rebuild_fts_index PASSED [ 89%]
backend/tests/test_LegalImporter::test_transaction_rollback_on_synchronization_failure PASSED [ 94%]
backend/tests/test_LegalImporter::test_config_paths_resolution PASSED [100%]

============================== 19 passed in 1.61s ==============================
```

### 4.2 Database Regression Tests (`backend/tests/test_database.py`)
Executed: `python -m pytest backend/tests/test_database.py -k "TestLegalKB" -v -o pythonpath=backend`

```
backend/tests/test_database.py::TestLegalKB::test_schema_ddl_valid PASSED [ 25%]
backend/tests/test_database.py::TestLegalKB::test_foreign_keys_enforced PASSED [ 50%]
backend/tests/test_database.py::TestLegalKB::test_source_provenance_roundtrip PASSED [ 75%]
backend/tests/test_database.py::TestLegalKB::test_element_provision_fk_cascade PASSED [100%]

======================== 4 passed, 35 deselected in 0.65s =======================
```

### 4.3 LLM Provider Regression Tests (`backend/tests/test_llamacpp_provider.py`)
Executed: `python -m pytest backend/tests/test_llamacpp_provider.py -k "not test_app_lifespan" -o pythonpath=backend`

```
=================== 68 passed, 2 skipped, 1 deselected in 7.24s ===================
```

### 4.4 Frontend Regression Tests (`npm test --prefix frontend`)
Executed: `npm test --prefix frontend`

```
Test Suites: 5 passed, 5 total
Tests:       59 passed, 59 total
Snapshots:   0 total
Time:        0.321 s
Ran all test suites.
```

### 4.5 Case Database Isolation Verification
Verified that `data/cases/CASE-3E876C3B/case.db` was not modified during any test or initialization. All legal KB operations are strictly isolated to `data/legal/legal_kb.db`.

---

## 5. Git Status & Working Tree

```
On branch main
Your branch is up to date with 'origin/main'.

Changes not staged for commit:
  modified:   backend/app/config.py
  modified:   backend/app/legal/__init__.py
  modified:   backend/app/legal/importer.py
  modified:   backend/app/legal/models.py
  modified:   backend/app/legal/schema.py
  modified:   backend/tests/test_legal_corpus.py

Untracked files:
  B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md
  B4341_LEGAL_RETRIEVAL_FOUNDATIONS_REPORT.md
```

No changes have been staged, committed, or pushed.

---

## 6. Unresolved Issues

None. All foundation requirements for Milestone B4.3.4.1 are complete, tested, and operational.

---

## 7. Next Steps

With Milestone B4.3.4.1 complete, the codebase is ready to proceed to **Milestone B4.3.4.2 — Lexical & Exact Citation Retrieval Service** upon user authorization.
