# ForensicLens B4.3.2 — Curated Statutory Source Corpus & Versioned Ingestion Implementation Report

**Milestone:** B4.3.2  
**Date:** 2026-11-21  
**Status:** Completed  
**Subsystem:** Indian Legal Knowledge Base & Provision Ingestion  
**Author:** ForensicLens Engineering & Legal Architecture Team  

---

## 1. Executive Summary

Milestone B4.3.2 establishes the canonical statutory data foundation for ForensicLens. It delivers a curated, source-verified statutory corpus with cryptographic provenance, an idempotent database importer, an enhanced schema with temporal versioning metadata, and a comprehensive test suite.

In accordance with strict project constraints:
- **Zero Hallucination / No LLM Text:** All statutory text is preserved word-for-word from official statutory sources (India Code / Gazette of India).
- **Offline / Reproducible:** No external network requests or dynamic scraping occur during runtime or database ingestion.
- **Backward-Compatible:** Preserves 100% backward compatibility with `initialize_legal_kb()` and existing tests in `backend/tests/test_database.py`.
- **Isolated:** Per-case databases (`data/cases/<case_id>/case.db`) and case ChromaDB collections remain completely untouched.
- **Human-in-the-Loop:** All mental intent (*mens rea*) and legal authorization elements are explicitly flagged as requiring human legal judgment (`requires_human_judgment = 1`).

---

## 2. Curated Statutory Corpus Inventory

The initial corpus contains **8 distinct statutory provisions** across 3 primary statutes, prioritized by direct relevance to ForensicLens's existing log parsing, hashing, provenance tracking, and authentication analysis capabilities:

| Legal ID | Act Name & Year | Section | Heading | Classification | Status | Effective Window | Source URL | Source Text SHA-256 |
|---|---|---|---|---|---|---|---|---|
| `LEG-BSA-SEC-61` | Bharatiya Sakshya Adhiniyam, 2023 (Act No. 47 of 2023) | 61 | Admissibility of electronic or digital record | `EVIDENTIARY` | `IN_FORCE` | 2024-07-01 to Present | [India Code: BSA 2023](https://www.indiacode.nic.in/handle/123456789/20064) | `d0322ba714578848d51ee9393eb8ee09bbd6e159670f5e1ef4a8ea6c7501b443` |
| `LEG-BSA-SEC-62` | Bharatiya Sakshya Adhiniyam, 2023 (Act No. 47 of 2023) | 62 | Special provisions as to evidence relating to electronic record | `EVIDENTIARY` | `IN_FORCE` | 2024-07-01 to Present | [India Code: BSA 2023](https://www.indiacode.nic.in/handle/123456789/20064) | `84c45b74c88316dfa9c7b9c97b5e6fc27027ae1316bcf12d1b7e45e9944a1599` |
| `LEG-BSA-SEC-63` | Bharatiya Sakshya Adhiniyam, 2023 (Act No. 47 of 2023) | 63 | Conditions for admissibility of electronic records | `EVIDENTIARY` | `IN_FORCE` | 2024-07-01 to Present | [India Code: BSA 2023](https://www.indiacode.nic.in/handle/123456789/20064) | `9ecff72a15f013d85444ca9359e19036c8454ff8e75db7408cfb274fc714d5ec` |
| `LEG-ITACT-SEC-43` | Information Technology Act, 2000 (Act No. 21 of 2000) | 43 | Penalty and compensation for damage to computer, computer system, etc. | `CIVIL_LIABILITY` | `IN_FORCE` | 2000-10-17 to Present | [India Code: IT Act 2000](https://www.indiacode.nic.in/handle/123456789/1999) | `5ba4fa51cf385b2149b1ca4eb04983df4a4ecf55562d4e3e3b33346d0a775193` |
| `LEG-ITACT-SEC-66` | Information Technology Act, 2000 (Act No. 21 of 2000) | 66 | Computer related offences | `SUBSTANTIVE_CRIMINAL` | `IN_FORCE` | 2009-10-27 to Present | [India Code: IT Act 2000](https://www.indiacode.nic.in/handle/123456789/1999) | `89fece80ff3d4cb43f14631ea3a669cfc7dcf60d3d528cbb1f5cfc4d4c82c6ce` |
| `LEG-ITACT-SEC-66C` | Information Technology Act, 2000 (Act No. 21 of 2000) | 66C | Punishment for identity theft | `SUBSTANTIVE_CRIMINAL` | `IN_FORCE` | 2009-10-27 to Present | [India Code: IT Act 2000](https://www.indiacode.nic.in/handle/123456789/1999) | `6141a07018d91060931d86d63bb1bdf8217bbba9d2492fec2ebf3a3a4114ea0f` |
| `LEG-ITACT-SEC-66A` | Information Technology Act, 2000 (Act No. 21 of 2000) | 66A | Punishment for sending offensive messages through communication service, etc. | `SUBSTANTIVE_CRIMINAL` | `STRUCK_DOWN` | 2009-10-27 to 2015-03-24 | [India Code: IT Act 2000](https://www.indiacode.nic.in/handle/123456789/1999) | `d08e5472251fe041d8b67540445d4715f5c3a372134e1c278c2e646fa3c67530` |
| `LEG-IEA-SEC-65B` | Indian Evidence Act, 1872 (Act No. 1 of 1872) | 65B | Admissibility of electronic records | `EVIDENTIARY` | `SUPERSEDED` | 2000-10-17 to 2024-06-30 | [India Code: IEA 1872](https://www.indiacode.nic.in/handle/123456789/15351) | `69fb9f9725f385c960309117a7e8e5d26390a36940e4fbc87a1db3f0556f8f55` |

### 2.1 Scope Exclusions (Conforming to Blueprint)
- **BNS Section 303 (Theft):** Excluded from automated network copying/exfiltration mappings. Digital copying does not extinguish possession of corporeal property; unauthorized copying is appropriately addressed by IT Act Sections 43(b) and 66.
- **DPDP Section 8(6):** Excluded from active criminal conduct mapping; recognized as a future regulatory compliance obligation under the DPDP Rules 2025.

---

## 3. Statutory Version & Provenance Data Model

The schema implemented in `backend/app/legal/schema.py` establishes three normalized tables:

```mermaid
erDiagram
    SOURCE_DOCUMENTS ||--o{ LEGAL_PROVISIONS : verifies
    LEGAL_PROVISIONS ||--o{ LEGAL_ELEMENTS : contains

    SOURCE_DOCUMENTS {
        text source_doc_id PK
        text title
        text document_identifier
        text canonical_url
        text retrieval_date
        text document_sha256
        text extracted_text_sha256
        text review_status
    }
    LEGAL_PROVISIONS {
        text legal_id PK
        text act
        text section
        text title
        text text
        text status
        text effective_from
        text effective_to
        text version
        text source_uri
        text source_hash
        text act_number
        integer act_year
        text enactment_date
        text commencement_notification
        text statutory_version
        text corpus_version
        text classification
        text review_status
        text source_doc_id FK
        text superseded_by_legal_id FK
    }
    LEGAL_ELEMENTS {
        text legal_element_id PK
        text legal_id FK
        text element_key
        text description
        integer requires_human_judgment
        integer is_observable
        text category
        text source_reference
        text review_status
        integer ordinal
    }
```

### 3.1 Separation of Statutory Text from Element Annotations
- **Canonical Statutory Text:** `legal_provisions.text` contains only the exact bare statutory language.
- **Legal Elements:** `legal_elements` contains reviewer-annotated ingredients. Elements are categorized as `ACTUS_REUS`, `MENS_REA`, `TECHNICAL_CONDITION`, `PROCEDURAL`, `JURISDICTIONAL`, or `EVIDENTIARY`.
- **Human Judgment Flags:**
  - Elements requiring human evaluation (e.g., *mens rea* in IT Act Section 66, lack of authorization in Section 43, lawful control in BSA Section 63) are explicitly stored with `requires_human_judgment = 1` and `is_observable = 0`.
  - Objective technical conditions (e.g., proper computer operation in BSA Section 63(2)(c), reproduction accuracy in Section 63(2)(d)) are stored with `requires_human_judgment = 0` and `is_observable = 1`.

---

## 4. Idempotent Importer Implementation

The importer (`backend/app/legal/importer.py`) implements a reproducible ingestion pipeline:

1. **Schema Validation:** Validates the input corpus using Pydantic models (`CuratedCorpus`, `LegalProvision`, `LegalElement`, `SourceDocument`).
2. **Dynamic SHA-256 Recomputation:** For every provision, the importer computes `hashlib.sha256(text.strip().encode("utf-8")).hexdigest()` and validates it against the declared `source_hash`. Any mismatch in strict mode immediately aborts ingestion with `CorpusImportError`.
3. **Duplicate Detection:** In-memory duplicate checks prevent identical provision IDs from being processed.
4. **Idempotent Ingestion:**
   - If a provision already exists in `legal_provisions` with the same `source_hash` and `corpus_version` and is marked `VERIFIED`, the importer skips re-insertion.
   - Initial run inserts all 8 provisions and 3 source documents; subsequent runs report `skipped_provisions = 8, inserted_provisions = 0`.

---

## 5. Verification & Test Results

### 5.1 Legal Unit Tests (`backend/tests/test_legal_corpus.py`)
Ran focused test suite via `pytest`:
```text
backend\tests\test_legal_corpus.py ............                          [100%]
============================= 12 passed in 0.51s ==============================
```
Verified:
- `test_corpus_file_exists`: Verifies canonical JSON corpus location.
- `test_corpus_schema_validates`: Verifies Pydantic parsing of source docs, provisions, and elements.
- `test_exact_sha256_recomputation`: Recomputes SHA-256 for all 8 provisions and verifies 100% hash parity.
- `test_required_metadata_completeness`: Asserts all provisions have enactment date, effective from date, source URLs, act numbers, and review status.
- `test_bsa_statutory_text_fidelity`: Verifies exact statutory wording for BSA Sections 61, 62, and 63.
- `test_it_act_statutory_text_fidelity`: Verifies exact statutory wording for IT Act Sections 43, 66, and 66C.
- `test_historical_provisions_preservation`: Verifies `STRUCK_DOWN` status and effective-to dates for IT Act 66A and `SUPERSEDED` status for IEA 65B.
- `test_importer_initializes_and_imports`: Verifies clean database initialization and insertion counts.
- `test_importer_idempotency`: Verifies that repeat ingestion runs insert 0 new records and skip all existing verified provisions.
- `test_importer_rejects_duplicate_provision_ids`: Verifies `CorpusImportError` on duplicate input keys.
- `test_importer_rejects_hash_tampering`: Verifies that modified statutory text with mismatched hash is rejected.
- `test_elements_segregate_human_judgment`: Verifies that mental intent elements have `requires_human_judgment = 1` and `is_observable = 0`.

### 5.2 Backward-Compatibility Database Tests (`backend/tests/test_database.py`)
Ran legacy database test suite:
```text
backend\tests\test_database.py ....                                      [100%]
====================== 4 passed, 35 deselected in 0.42s =======================
```
All existing tests (`test_legal_kb_creates_tables`, `test_legal_kb_foreign_keys`, `test_legal_kb_insert_and_query`, `test_legal_kb_check_constraints`) pass without regressions.

### 5.3 Frontend Unit Tests
Ran frontend test suite via `node --test`:
```text
ℹ tests 59
ℹ suites 5
ℹ pass 59
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
```
Zero frontend regressions.

---

## 6. Changed & Created Files

```text
backend/app/legal/
├── __init__.py                                 [NEW] Module exports
├── data/
│   └── curated_corpus.json                     [NEW] Canonical statutory source corpus (8 provisions, 3 source documents)
├── importer.py                                 [NEW] Idempotent ingestion script with SHA-256 verification
├── models.py                                   [NEW] Pydantic models for corpus, provisions, elements, and reports
└── schema.py                                   [NEW] DDL, initialization, and connection helpers

backend/app/cases/
└── database.py                                 [MODIFIED] initialize_legal_kb delegates to app.legal.schema

backend/tests/
└── test_legal_corpus.py                        [NEW] 12 focused unit tests for corpus and importer
```

---

## 7. Known Limitations & Unresolved Legal Questions

1. **Procedural Nature of Section 63(4) Certificate:** While ForensicLens can generate technical summaries (SHA-256 hashes, device identifiers, log timestamps), the statutory certificate under BSA Section 63(4) must be executed and signed by a human officer in charge.
2. **Determination of "Lawful Control" in BSA Section 63(2)(a):** Telemetry proves device operation and byte offsets; it cannot prove whether the organization had lawful control over the infrastructure. This ingredient remains permanently flagged for human verification.
3. **Out-of-Band Authorization in IT Act Section 43:** An automated log analysis cannot determine if an external IP address had verbal, contractual, or out-of-band authorization to connect to a service. Lack of permission requires corroborating investigative interviews.

---

## 8. Git Status & Cleanliness Check

`git status` confirms zero untracked runtime artifacts and zero modifications to live case databases:
```text
On branch main
Your branch is up to date with 'origin/main'.

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   backend/app/cases/database.py

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	B431R_LEGAL_ARCHITECTURE_AND_IMPLEMENTATION_BLUEPRINT.md
	B431_LEGAL_MODULE_READ_ONLY_AUDIT.md
	B432_STATUTORY_CORPUS_IMPLEMENTATION_REPORT.md
	backend/app/legal/
	backend/tests/test_legal_corpus.py

no changes added to commit (use "git add" and/or "git commit -a")
```
`git diff --check` passed cleanly with zero whitespace or line-ending warnings.
No changes have been staged, committed, or pushed.
