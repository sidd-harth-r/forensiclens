# ForensicLens B4.3.4 — Hybrid Legal Retrieval Architecture Blueprint (Final Specification)

**Milestone:** B4.3.4 — Phase 1: Hybrid Legal Retrieval Inspection & Architecture Design\
**Date:** 2026-11-22\
**Status:** Architecture Blueprint (Final Four Architecture Corrections Applied)\
**Baseline Git Commit:** `5aaad6c` (`docs: document local LLM provider verification`)
**Previous Milestones:** B4.1 (`318db7f`), B4.2 (`735e90a`), B4.3.1 (Audit), B4.3.2 (`4f3b670`), B4.3.3 (`5aaad6c`)

---

## 1. Executive Summary & Authoritative Corpus Scope

This architecture specification defines the design and implementation blueprint for the **ForensicLens Global Legal Retrieval Service** (`LegalRetrievalService`). The service provides hybrid statutory retrieval combining exact citation resolution, SQLite FTS5 full-text lexical search, dense semantic vector retrieval via ChromaDB, Reciprocal Rank Fusion (RRF), and cross-encoder reranking over curated Indian statutory law.

### 1.1 Core Architectural Principles
1. **Separation of Retrieval from Legal Adjudication**: Retrieval surfaces grounded statutory candidates with provenance and technical similarity metrics. It **never** determines criminal liability, legal guilt, statutory applicability, or final evidentiary admissibility.
2. **Global Legal Data Isolation**: Global statutory data resides in dedicated global storage (`data/legal/legal_kb.db` and `data/legal/chroma/`), strictly separated from case evidence and per-case vector stores.
3. **Local-Only Inference & Controlled Failure**: All model execution runs locally. The system enforces local-only inference (`local_files_only=True`), disables automatic model downloads, and prohibits cloud fallback.
4. **Hermetic Testability**: Core pipeline mechanics, ranking determinism, citation resolution, and temporal chronology assessment are verified using deterministic test doubles (`FakeEmbeddingModel`, `FakeReranker`), cleanly separated from empirical semantic relevance evaluations.

### 1.2 Authoritative Corpus Scope & Boundary Constraints
The curated legal knowledge base currently contains **exactly eight provisions** across three statutes:
1. **Information Technology Act, 2000 (IT Act)**:
   - Section 43 (`LEG-ITACT-SEC-43`): Penalty and compensation for damage to computer, computer system, etc. (`IN_FORCE`, 2000-10-17)
   - Section 66 (`LEG-ITACT-SEC-66`): Computer related offences (`IN_FORCE`, 2009-10-27)
   - Section 66A (`LEG-ITACT-SEC-66A`): Punishment for sending offensive messages through communication service (`STRUCK_DOWN`, 2009-10-27 to 2015-03-24)
   - Section 66C (`LEG-ITACT-SEC-66C`): Punishment for identity theft (`IN_FORCE`, 2009-10-27)
2. **Bharatiya Sakshya Adhiniyam, 2023 (BSA)**:
   - Section 61 (`LEG-BSA-SEC-61`): Admissibility of electronic records (`IN_FORCE`, 2024-07-01)
   - Section 62 (`LEG-BSA-SEC-62`): Primary evidence of electronic records (`IN_FORCE`, 2024-07-01)
   - Section 63 (`LEG-BSA-SEC-63`): Admissibility and certificate conditions for electronic records (`IN_FORCE`, 2024-07-01)
3. **Indian Evidence Act, 1872 (IEA)**:
   - Section 65B (`LEG-IEA-SEC-65B`): Admissibility of electronic records (`SUPERSEDED`, 2000-10-17 to 2024-06-30)

> [!IMPORTANT]
> **Corpus Boundary Constraint**: The Bharatiya Nyaya Sanhita, 2023 (BNS), Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS), Indian Penal Code, 1860 (IPC), Code of Criminal Procedure, 1973 (CrPC), and Digital Personal Data Protection Act, 2023 (DPDP Act) are referenced in this document strictly as **contextual and transitional authorities** (e.g., in discussion of procedural savings clauses and historical transitions). They are **not currently searchable provisions** in this eight-provision corpus. The retrieval service will not implement or promise legal rules for Acts absent from this curated corpus.

### 1.3 Infrastructure Inventory & Readiness Classification

| Component | Repository Location | Status | Technical Description & Readiness |
|---|---|---|---|
| **Legal Relational Schema** | `backend/app/legal/schema.py` | `EXISTING` | `source_documents`, `legal_provisions`, `legal_elements` with foreign keys and B-tree indexes. |
| **Legal FTS5 Virtual Table** | `backend/app/legal/schema.py` | `MISSING` | Standalone SQLite FTS5 table (`legal_provisions_fts`) must be added to schema. |
| **Legal Pydantic Models** | `backend/app/legal/models.py` | `EXISTING` | `SourceDocument`, `LegalProvision`, `LegalElement`, `CuratedCorpus`, `ImportReport`. |
| **Legal Retrieval Contracts** | `backend/app/legal/models.py` | `MISSING` | Request, candidate result, exact citation match, and temporal assessment models. |
| **Legal Corpus Importer** | `backend/app/legal/importer.py` | `PARTIAL` | Imports relational tables; requires FTS5 index synchronization, historical preservation, and parity checks. |
| **Curated Statutory Corpus** | `backend/app/legal/data/curated_corpus.json` | `EXISTING` | 8 provisions across BSA, IT Act, and IEA with verified text hashes and decomposed elements. |
| **Physical Legal Database** | `data/legal/legal_kb.db` | `MISSING` | Global database file not yet seeded on disk; exists in fixtures and temporary test databases. |
| **FTS5 Query Sanitizer** | `backend/app/retrieval/lexical.py` | `EXISTING` | `sanitize_fts5_query()` parses quotes, IP addresses, prefixes, and punctuation safely. |
| **Lexical Search Service** | `backend/app/retrieval/lexical.py` | `PARTIAL` | `LexicalSearchService` queries case tables (`raw_records`, `events`); legal FTS search service needed. |
| **Dense Embedding Protocol** | `backend/app/retrieval/embeddings.py` | `EXISTING` | `BaseEmbeddingModel`, `LocalBGEEmbeddingModel`, `FakeEmbeddingModel` (384-d normalized vectors). |
| **Cross-Encoder Protocol** | `backend/app/retrieval/reranker.py` | `EXISTING` | `BaseReranker`, `LocalCrossEncoderReranker`, `FakeReranker`. |
| **ChromaDB Library** | Python runtime environment | `EXISTING` | `chromadb` is installed and verified. |
| **`sentence-transformers`** | Python runtime environment | `MISSING` | Package is not installed in the active virtual environment; test doubles are used for mechanics. |
| **Local BGE Model Weights** | `data/models/` or HF cache | `MISSING` | `BAAI/bge-small-en-v1.5` and `bge-reranker-base` weights are not pre-cached on disk. |
| **Case Vector Store** | `backend/app/retrieval/vector_store.py` | `EXISTING` | `CaseVectorStore` manages case collections (`data/cases/<case_id>/chroma/`). |
| **Global Legal Vector Store** | `backend/app/legal/` | `MISSING` | ChromaDB collection for legal provisions (`data/legal/chroma/`) must be implemented. |
| **Reciprocal Rank Fusion** | `backend/app/retrieval/fusion.py` | `EXISTING` | Mathematical RRF algorithm ($k=60$) with deterministic tie-breaking. |
| **Legal Retrieval Service** | `backend/app/legal/retrieval.py` | `MISSING` | `LegalRetrievalService` must be implemented in Phase 2. |

---

## 2. Statutory Chronology & Retrieval-Status Assessment Design

### 2.1 Constitutional Scope & Statutory Savings Context
1. **Constitutional Scope of Article 20(1)**:
   - Article 20(1) of the Constitution of India provides that no person shall be convicted of an offense except for violation of the law in force at the time of the commission of the act charged as an offense, nor subjected to a greater penalty than that which could be inflicted under the law in force at that time.
   - Article 20(1) strictly bars **retrospective substantive criminal law** (criminalizing acts ex post facto or increasing penalties).
   - Under established Supreme Court jurisprudence (*Rao Shiv Bahadur Singh v. State of V.P.*, AIR 1953 SC 394; *Gurbachan Singh v. State of Bombay*, AIR 1952 SC 369), Article 20(1) does **not** create a general constitutional prohibition against retrospective changes in **procedural law** or the **rules of evidence**.
2. **Statutory Savings Clauses & High Court Variations**:
   - The transitional application of the new criminal and evidentiary statutes is governed by statutory savings clauses:
     - Section 170 of BSA, 2023 (repeal and savings of Indian Evidence Act, 1872).
     - Section 531 of BNSS, 2023 (savings regarding pending investigations and trials).
   - Whether electronic records created prior to July 1, 2024 require a Section 65B (IEA) certificate or Section 63 (BSA) certificate when introduced in legal proceedings instituted after July 1, 2024 is currently an evolving question with differing High Court interpretations.
   - The application **must not** apply an automated, hardcoded rule (e.g. "pre-July 2024 conduct always equals IEA; post-July 2024 always equals BSA").

### 2.2 Chronological Metadata Representation
The retrieval service decouples temporal and chronological dimensions into explicit metadata attributes, allowing the investigator to review all relevant statutory iterations:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     CHRONOLOGICAL METADATA ATTRIBUTES                       │
├──────────────────────────┬──────────────────────────────────────────────────┤
│ Attribute                │ Description                                      │
├──────────────────────────┼──────────────────────────────────────────────────┤
│ conduct_date             │ Date when forensic conduct occurred (from case)  │
│ proceeding_date          │ Date when formal legal proceeding commenced      │
│ proceeding_type          │ INVESTIGATION, TRIAL, INQUIRY                    │
│ evidentiary_context      │ PRIMARY_DEVICE, EXTRACTED_IMAGE, SERVER_LOG      │
│ effective_from           │ Official gazette commencement date of provision  │
│ effective_to             │ Date of formal repeal, replacement, or sunset    │
│ judicial_status          │ VALID, STRUCK_DOWN, UNDER_REVIEW, MODIFIED       │
│ judicial_invalidation_dt │ Date of binding judicial decision (if applicable)│
│ classification           │ SUBSTANTIVE_CRIMINAL, EVIDENTIARY, PROCEDURAL... │
│ savings_provisions       │ Referenced transitional sections (e.g. BSA s.170)│
│ temporal_assessment      │ CURRENT_IN_FORCE, HISTORICAL_SUPERSEDED,         │
│                          │ HISTORICAL_STRUCK_DOWN, NOT_COMMENCED_ON_DATE,   │
│                          │ UNRESOLVED_TRANSITIONAL, HUMAN_REVIEW_REQUIRED   │
└──────────────────────────┴──────────────────────────────────────────────────┘
```

### 2.3 Explicit Temporal Assessment States
Every retrieved candidate provision carries a `temporal_assessment` status:
- **`CURRENT_IN_FORCE`**: Provision is currently in force relative to the specified chronological dates.
- **`HISTORICAL_SUPERSEDED`**: Provision was superseded prior to proceeding/conduct date; returned with directional pointer (`superseded_by_legal_id = "LEG-BSA-SEC-63"`).
- **`HISTORICAL_STRUCK_DOWN`**: Provision was judicially invalidated prior to conduct date (e.g. IT Act s. 66A struck down on 2015-03-24 in *Shreya Singhal v. UOI*). Returned with explicit judicial invalidation banner.
- **`NOT_COMMENCED_ON_DATE`**: Provision had not yet commenced on specified date.
- **`UNRESOLVED_TRANSITIONAL`**: Provision subject to pending savings/transitional ambiguity (e.g. ULQ-001, ULQ-002).
- **`HUMAN_REVIEW_REQUIRED`**: Incomplete contextual dates or open legal question requires human investigator/counsel determination.

> [!IMPORTANT]
> **Strict Non-Adjudicative Disclaimer**: None of these `TemporalAssessmentStatus` values determines which law legally governs a conduct or proceeding. Legal applicability is a judicial and professional conclusion determined by courts and legal counsel. The retrieval service assesses statutory chronology and surfaces factual version metadata only.

### 2.4 Missing Context Rule & Human-Review Safeguards
If `conduct_date` or `proceeding_date` is omitted from `LegalRetrievalRequest`, the engine does **not** assume current applicability. It marks the candidate's temporal assessment as `HUMAN_REVIEW_REQUIRED` and surfaces all dates for investigator review.

### 2.5 Registry of Unresolved Legal Questions (ULQ)
To ensure transparency and prevent hardcoded conclusions, the system maintains an explicit registry of open transitional questions:
- **ULQ-001**: *Applicability of Section 65B (IEA) vs. Section 63 (BSA)* — Admissibility of pre-2024-07-01 electronic records in proceedings instituted post-2024-07-01 under Section 170 BSA.
- **ULQ-002**: *Scope of BNSS Section 531(2)(a) Savings on Evidentiary Procedures* — Interplay between pending investigations under repealed procedural codes and newly commenced evidentiary mandates.
- **ULQ-003**: *Concurrent Substantive IT Act Liabilities* — Evidentiary criteria distinguishing civil liability under Section 43 from criminal prosecution under Section 66 for unauthorized database extraction.

---

## 3. Exact Citation Resolution & Deterministic Database Lookup

### 3.1 Bidirectional Citation Support
Legal practitioners cite statutory provisions in multiple formats. The exact citation resolver supports both syntactic orders:
1. **Section-Before-Act**:
   - `"Section 66C IT Act"`
   - `"s. 43 of Information Technology Act"`
   - `"sec 63 BSA"`
   - `"s.65B IEA"`
   - `"Section 66A, Information Technology Act, 2000"`
2. **Act-Before-Section**:
   - `"IT Act Section 66C"`
   - `"Information Technology Act s. 43"`
   - `"BSA Section 63"`
   - `"IEA s. 65B"`
   - `"Bharatiya Sakshya Adhiniyam, 2023 sec 61"`

### 3.2 Canonical Act Alias Registry
Citation resolution decouples Act identification from Section identification using a canonical registry:

```python
ACT_ALIAS_REGISTRY: dict[str, str] = {
    # Information Technology Act, 2000
    "it act": "Information Technology Act, 2000",
    "itact": "Information Technology Act, 2000",
    "ita": "Information Technology Act, 2000",
    "ita 2000": "Information Technology Act, 2000",
    "it act 2000": "Information Technology Act, 2000",
    "information technology act": "Information Technology Act, 2000",
    "information technology act, 2000": "Information Technology Act, 2000",

    # Bharatiya Sakshya Adhiniyam, 2023
    "bsa": "Bharatiya Sakshya Adhiniyam, 2023",
    "bsa 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya adhiniyam": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya adhiniyam": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya adhiniyam, 2023": "Bharatiya Sakshya Adhiniyam, 2023",

    # Indian Evidence Act, 1872
    "iea": "Indian Evidence Act, 1872",
    "iea 1872": "Indian Evidence Act, 1872",
    "evidence act": "Indian Evidence Act, 1872",
    "indian evidence act": "Indian Evidence Act, 1872",
    "indian evidence act, 1872": "Indian Evidence Act, 1872",
}
```

### 3.3 Deterministic SQL Execution
When an exact citation (canonical Act + section) is extracted, it executes a deterministic, parameterized SQL query against `legal_provisions`:

```sql
SELECT
    legal_id, act, section, title, text, status, classification,
    effective_from, effective_to, statutory_version, corpus_version,
    source_uri, source_hash, source_doc_id, superseded_by_legal_id
FROM legal_provisions
WHERE act = ? AND section = ?;
```

> [!CAUTION]
> **SQL Injection Prevention**: User input is **never** interpolated into SQL queries. The query uses strict positional parameters (`?`, `?`) binding the canonical Act name from `ACT_ALIAS_REGISTRY` and the extracted section string.

### 3.4 Representation & Score Separation
1. **Structural Separation from Discovery Candidates**:
   - In `LegalRetrievalResponse`, exact matches are represented in a dedicated `exact_citation_matches: List[ExactCitationMatchResult]` container, completely separated from `discovery_candidates`.
2. **Zero Artificial Scores**:
   - Exact citation matches are assigned `retrieval_method = "EXACT_CITATION"`.
   - They carry `lexical_rank = None`, `lexical_score = None`, `semantic_rank = None`, `semantic_score = None`, `rrf_score = None`, and `reranker_score = None`.
   - The engine **never** assigns artificial or boosted similarity scores (e.g. no fake `1.0` or synthetic maximums). Exact citation matching is an orthogonal deterministic discovery channel.
3. **Ambiguity Handling (No Silent Guessing)**:
   - If a citation specifies `"Section 66"` without an Act name, or uses an ambiguous reference, the engine emits `is_ambiguous = True` with `ambiguity_candidates` listing candidate provisions across known Acts, rather than silently guessing.
4. **Verbatim Query Preservation**:
   - The original raw query string is preserved verbatim in `LegalRetrievalRequest.raw_query` and echoed in `LegalRetrievalResponse.raw_query`. Citation extraction does not mutate or destructively truncate the query text.

---

## 4. Strict Retrieval Pipeline Ordering

The pipeline follows an explicit, sequential 8-stage architecture:

```
                            Investigator Query
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 1: Query Normalization        │
                 │  (Non-destructive tokenization)      │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 2: Exact Citation Extraction  │
                 │  & Deterministic SQL Lookup          │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 3: Lexical & Semantic         │
                 │  Candidate Retrieval                 │
                 │  (Parallel FTS5 & ChromaDB Vector)   │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 4: Closed-Set Legal ID        │
                 │  Integrity Validation                │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 5: Statutory Version &        │
                 │  Eligibility Filtering               │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 6: Reciprocal Rank Fusion     │
                 │  (RRF k=60 over eligible candidates) │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 7: Cross-Encoder Reranking    │
                 │  (Local query-document scoring)      │
                 └──────────────────┬───────────────────┘
                                    │
                                    ▼
                 ┌──────────────────────────────────────┐
                 │  Stage 8: Result & Provenance        │
                 │  Construction (With context warnings)│
                 └──────────────────────────────────────┘
```

### Stage Details

1. **Stage 1 — Query Normalization**:
   - Preserves original raw text verbatim in `raw_query`.
   - Normalizes whitespace and extracts search terms without destructive token deletion.
2. **Stage 2 — Exact Citation Extraction & Lookup**:
   - Executes bidirectional scanning against `ACT_ALIAS_REGISTRY`.
   - Executes deterministic SQL lookup; populates `exact_citation_matches`.
3. **Stage 3 — Lexical and Semantic Candidate Retrieval**:
   - **Lexical**: Queries standalone `legal_provisions_fts` using `sanitize_fts5_query(raw_query)`.
   - **Semantic**: Generates dense embedding via `BaseEmbeddingModel.embed_query(raw_query)` and queries global ChromaDB collection `legal_provisions_v1`.
4. **Stage 4 — Closed-Set Legal ID Validation**:
   - Every candidate ID is validated against `SELECT legal_id FROM legal_provisions`. Unknown or fabricated IDs are discarded before ranking.
5. **Stage 5 — Statutory Version and Eligibility Filtering**:
   - Evaluates temporal applicability against `conduct_date` and `proceeding_date`.
   - Assigns `temporal_assessment` status. Ineligible or struck-down sections are tagged with explicit judicial invalidation notes.
6. **Stage 6 — Reciprocal Rank Fusion (RRF)**:
   - Merges eligible lexical and semantic candidates using:
     $$\text{RRF}(d) = \sum_{m \in \{\text{lexical}, \text{semantic}\}} \frac{1}{k + \text{rank}_m(d)} \quad (k = 60)$$
   - Deterministic tie-breaking: RRF score descending $\rightarrow$ lexical rank ascending $\rightarrow$ semantic rank ascending $\rightarrow$ `legal_id` ascending.
7. **Stage 7 — Cross-Encoder Reranking**:
   - Top $M$ fused candidates (default 30) are scored using `BaseReranker.rerank(raw_query, documents)`.
   - Document string format:
     `"Act: {act} | Section: {section} | Title: {title} | Text: {text} | Elements: {elements_summary}"`
8. **Stage 8 — Result and Provenance Construction**:
   - Assembles `LegalRetrievalResponse` with separate `exact_citation_matches` and `discovery_candidates`, complete cryptographic hashes, temporal assessment tags, and ULQ notices.

---

## 5. FTS5 Synchronization, Historical-Version Preservation & Parity Reconciliation

### 5.1 Standalone FTS5 Table Schema
We adopt **Standalone FTS5 with Transactional Importer Synchronization**.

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

#### Technical Justification:
1. **Curated, Read-Only Lifecycle**: The legal knowledge base is updated solely through version-controlled ingestion batches (`import_curated_corpus()`), never by arbitrary runtime user writes or ad-hoc application mutations.
2. **Elimination of Trigger Fragility**: External-content FTS5 tables (`content='legal_provisions'`) rely on SQLite triggers mapping rowids. When provisions use alphanumeric primary keys (`legal_id`), mapping rowids introduces synchronization hazards during vacuuming or schema migrations.
3. **Pre-Aggregated Element Indexing**: Decomposed statutory elements reside in child table `legal_elements`. A standalone FTS5 table allows the importer to pre-format a consolidated `elements_text` string combining all element descriptions and categories at import time without requiring complex multi-table SQL triggers.
4. **Strict Transactional Atomic Guarantees**: Corpus imports occur within a single SQLite transaction (`with conn:`). Provisions, elements, source documents, and FTS5 records are committed together. If validation fails, the entire transaction rolls back.
5. **Read-Only URI Compatibility**: Standalone FTS5 tables operate cleanly when opened under SQLite read-only URI mode (`file:... ?mode=ro`), avoiding lock contention on external content shadow tables.

### 5.2 Historical-Version Preservation vs. Active Corpus Membership
A fundamental rule in forensic law is that **historical statutory provisions must never be deleted** merely because they are absent from the latest active corpus manifest.

1. **Distinction Between Membership and Retention**:
   - **Active Corpus Membership**: Defines provisions that form the active target set of the current legal corpus release.
   - **Historical Record Retention**: All historically imported provisions, source documents, text hashes, and statutory versions remain permanently stored in `legal_provisions` and `source_documents`.
2. **Retirement / Deactivation Semantics**:
   - Provisions no longer active in a new release are marked with their appropriate historical status (`SUPERSEDED`, `REPEALED`, or `DEPRECATED`), but are **not deleted**.
   - Their FTS records remain indexed so that historical inquiries (e.g. querying a 2012 incident under the pre-amendment IT Act or IEA s. 65B) can still locate the exact statutory text that existed at that time.
   - Deletion from `legal_provisions` and `legal_provisions_fts` is strictly reserved for purging corrupt or erroneous records during an explicit database reset, never as a consequence of introducing a new corpus manifest.
3. **Source Traceability & Audit Trail**:
   - Every historical provision retains its immutable `source_doc_id`, `source_hash`, `retrieval_date`, and `canonical_url` in `source_documents`.

### 5.3 Transactional Synchronization Lifecycle
The importer in `backend/app/legal/importer.py` operates against an **authoritative corpus manifest**, executing inside an atomic SQLite transaction:

```python
with conn:
    # 1. Upsert provisions and elements from manifest
    for prov in corpus.provisions:
        _upsert_provision_and_elements(conn, prov)

        # Assemble composite element text for FTS
        elements_text = " ".join([f"{e.element_key}: {e.description}" for e in prov.elements])

        # Synchronize FTS5 row (handles new provisions, changed text, updated titles)
        conn.execute("DELETE FROM legal_provisions_fts WHERE legal_id = ?", (prov.legal_id,))
        conn.execute(
            """
            INSERT INTO legal_provisions_fts (legal_id, act, section, title, text, elements_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (prov.legal_id, prov.act, prov.section, prov.title, prov.text, elements_text),
        )

    # 2. Reconcile deactivations: Provisions in database marked DEPRECATED/SUPERSEDED
    # (Historical provisions survive; their FTS rows are updated with current metadata)

    # 3. Two Independent Set Differences (Relational vs FTS) via CTEs
    set_diff_query = """
    WITH relational_ids AS (
        SELECT legal_id FROM legal_provisions
    ),
    fts_ids AS (
        SELECT legal_id FROM legal_provisions_fts
    )
    SELECT
        (SELECT COUNT(*) FROM (SELECT legal_id FROM relational_ids EXCEPT SELECT legal_id FROM fts_ids)) AS relational_only_count,
        (SELECT COUNT(*) FROM (SELECT legal_id FROM fts_ids EXCEPT SELECT legal_id FROM relational_ids)) AS fts_only_count;
    """
    diff_row = conn.execute(set_diff_query).fetchone()
    relational_only_count = diff_row["relational_only_count"]
    fts_only_count = diff_row["fts_only_count"]

    if relational_only_count != 0 or fts_only_count != 0:
        raise CorpusImportError(
            f"FTS set divergence detected: {relational_only_count} relational-only IDs, "
            f"{fts_only_count} FTS-only IDs"
        )

    # 4. Count Parity & Distinct ID Verification
    prov_count = conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
    fts_count = conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0]
    distinct_fts = conn.execute("SELECT COUNT(DISTINCT legal_id) FROM legal_provisions_fts").fetchone()[0]

    if prov_count != fts_count or fts_count != distinct_fts:
        raise CorpusImportError(
            f"FTS parity failure: {prov_count} provisions vs {fts_count} FTS rows "
            f"({distinct_fts} distinct)"
        )
```

### 5.4 Required FTS5 Synchronization Tests
Phase 2 test suite will include explicit tests verifying:
- **`test_fts5_insert_synchronization`**: New provisions and elements immediately match FTS search terms.
- **`test_fts5_changed_text_synchronization`**: Modifying statutory text, title, or element descriptions updates the FTS index.
- **`test_historical_provisions_survive_manifest_update`**: Asserts that historical provisions (e.g. `LEG-IEA-SEC-65B`) remain fully intact in both `legal_provisions` and `legal_provisions_fts` even when an incremental or updated manifest release is processed.
- **`test_fts5_transaction_rollback_on_failed_import`**: Errors during import roll back all changes, leaving relational and FTS tables synchronized in their prior state.
- **`test_fts5_two_independent_set_differences`**: Asserts that both relational-only and FTS-only ID sets evaluate independently to zero using the CTE query.
- **`test_fts5_exact_count_and_distinct_parity`**: Asserts `COUNT(legal_provisions) == COUNT(legal_provisions_fts) == COUNT(DISTINCT legal_id)`.

---

## 6. Model and Vector Index Integrity

### 6.1 Comprehensive Vector Index Manifest
To prevent silent index corruption or embedding space mismatches, the global legal ChromaDB store records an immutable `index_manifest` in collection metadata:

```python
class LegalIndexManifest(BaseModel):
    index_version: str = "1.0"
    corpus_version: str = "2026.1.0"
    corpus_manifest_hash: str                        # SHA-256 of curated_corpus.json
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_model_revision: Optional[str] = None   # Git commit hash or revision tag
    model_artifact_hash: Optional[str] = None        # SHA-256 of model weights file where available
    embedding_dimension: int = 384
    normalization_configuration: str = "L2_COSINE"
    document_construction_version: str = "legal-doc-repr/v1"
    distance_metric: str = "cosine"
    indexed_document_count: int
    built_at: str                                    # ISO-8601
```

### 6.2 Strict Compatibility Validation & Controlled Failure
Before executing any vector search, `LegalVectorStore` executes validation:
1. **Dimension Match**: If `embedding_model.dimension != collection_metadata["embedding_dimension"]`, raises `IncompatibleIndexModelError`.
2. **Model Identity Match**: If `embedding_model.model_name != collection_metadata["embedding_model_name"]`, raises `IncompatibleIndexModelError`.
3. **Normalization Match**: If `collection_metadata["normalization_configuration"] != "L2_COSINE"`, raises `IncompatibleIndexModelError`.
4. **Document Representation Version Match**: If `collection_metadata["document_construction_version"] != "legal-doc-repr/v1"`, raises `IncompatibleIndexModelError`.
5. **Corpus Manifest Match**: If `corpus_manifest_hash != collection_metadata["corpus_manifest_hash"]`, marks vector store as `STALE_REBUILD_REQUIRED`.
6. **Controlled Offline Failure**: If the configured embedding model or cross-encoder cannot load local weights, it raises `ModelNotReadyError` (HTTP 503 Service Unavailable).
   - The engine strictly prohibits runtime calls to HuggingFace Hub or external APIs.
   - No fallback to unauthorized cloud APIs or alternative model architectures is permitted.

### 6.3 Operational Security & Offline Boundaries
- **Local-Only Inference**: Models execute exclusively on local compute.
- **No Automatic External Downloads**: `SentenceTransformer` and `CrossEncoder` are constrained with `local_files_only=True`; ChromaDB is configured with `embedding_function=None` and `anonymized_telemetry=False`.
- **No Cloud Fallback**: If local weights are missing or unconfigured, the system fails fast with `ModelNotReadyError` (HTTP 503) rather than falling back to remote APIs or unauthorized cloud endpoints.
- **Network Boundary Note**: Application-level configuration flags disable external API calls and telemetry, but do not substitute for OS-level or container-level network isolation (such as sandbox network boundaries or host firewalls).

---

## 7. Separation of Mechanics Testing from Empirical Evaluation

### 7.1 Hermetic Tests (Pipeline Mechanics & Integrity)
- **Purpose**: Validates pipeline plumbing, API contracts, deterministic tie-breaking, citation resolution syntax, closed-set validation, FTS5 synchronization, and statutory chronology filtering.
- **Tooling**: Uses deterministic test doubles:
  - `FakeEmbeddingModel`: Produces reproducible 384-dimensional unit vectors from cryptographic SHA-256 text projections.
  - `FakeReranker`: Produces deterministic relevance scores based on token overlap and substring bonuses.
- **Strict Limitation**: Hermetic tests **do not** measure natural language understanding, true semantic relevance, or real-world retrieval quality. Precision@K and Recall@K claims will not be made using fake models.

### 7.2 Model-Backed Evaluation (Empirical Semantic Relevance)
- **Purpose**: Measures actual retrieval quality (Precision@K, Recall@K, Mean Reciprocal Rank) on realistic forensic queries.
- **Prerequisite**: Executed only when approved model weights are placed in `data/models/` and dependencies are installed.
- **Target Models**:
  - Dense Embedding: `BAAI/bge-small-en-v1.5` (running locally via `SentenceTransformer` with `local_files_only=True`).
  - Cross-Encoder: `BAAI/bge-reranker-base` (running locally via `CrossEncoder` with `local_files_only=True`).
- **Benchmark Dataset**: Defined against the curated statutory corpus:

| Benchmark ID | Test Query | Target Section | Target Act | Key Statutory Concept |
|---|---|---|---|---|
| `BM-LEG-01` | "certificate requirements for admissibility of electronic records" | `LEG-BSA-SEC-63` | BSA, 2023 | Certificate validation, device custody |
| `BM-LEG-02` | "penalty for unauthorized copying and downloading of database" | `LEG-ITACT-SEC-43` | IT Act, 2000 | Extraction, copying, unauthorized access |
| `BM-LEG-03` | "dishonestly altering computer source code or hacking" | `LEG-ITACT-SEC-66` | IT Act, 2000 | Mens rea, computer related offences |
| `BM-LEG-04` | "fraudulent use of electronic signature or password of another" | `LEG-ITACT-SEC-66C` | IT Act, 2000 | Identity theft, authentication credentials |
| `BM-LEG-05` | "proof of electronic records by primary evidence" | `LEG-BSA-SEC-62` | BSA, 2023 | Original storage media, video recordings |
| `BM-LEG-06` | "admissibility of electronic record produced from computer output" | `LEG-BSA-SEC-61` | BSA, 2023 | Documentary status of electronic output |
| `BM-LEG-07` | "sending offensive or menacing messages through computer resource" | `LEG-ITACT-SEC-66A` | IT Act, 2000 | Struck-down judicial invalidation test |

---

## 8. Revised Implementation Milestones

Phase 2 implementation will proceed across five sequential, independently testable milestone gates:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    PHASE 2 IMPLEMENTATION MILESTONES                        │
├─────────────────────────────────────────────────────────────────────────────┤
│ Milestone B4.3.4.1 — Legal Retrieval Foundations                            │
│ • Schema DDL update: Add standalone legal_provisions_fts virtual table.     │
│ • Importer enhancement: Transactional FTS synchronization, historical       │
│   preservation, rollback on failure, and two-way set equality checks.       │
│ • Storage configuration: Add get_legal_kb_path() & get_legal_chroma_dir().  │
│ • Core Pydantic contracts: Request, candidate result, and response schemas. │
├─────────────────────────────────────────────────────────────────────────────┤
│ Milestone B4.3.4.2 — Exact Citation Retrieval                               │
│ • Canonical Act alias registry implementation.                              │
│ • Bidirectional citation parser (Section-before-Act & Act-before-Section).  │
│ • Deterministic SQL execution & separate exact_citation_matches container.  │
│ • Ambiguity detection & AmbiguousCitationResult handling (no guessing).     │
│ • Non-destructive query preservation; no artificial similarity scores.      │
├─────────────────────────────────────────────────────────────────────────────┤
│ Milestone B4.3.4.3 — Hybrid Retrieval Engine                                │
│ • Legal FTS5 lexical search service.                                        │
│ • Global Legal ChromaDB vector store (legal_provisions_v1).                 │
│ • Vector index manifest recording model revision, hashes, and norm config.  │
│ • Reciprocal Rank Fusion (RRF k=60) over eligible candidates.               │
│ • Cross-encoder reranking over candidate provisions.                         │
├─────────────────────────────────────────────────────────────────────────────┤
│ Milestone B4.3.4.4 — Temporal & Version Gating                              │
│ • Multi-dimensional temporal filtering (conduct date, proceeding date/type).│
│ • Explicit temporal assessment status (CURRENT, SUPERSEDED, STRUCK_DOWN,    │
│   UNRESOLVED_TRANSITIONAL, HUMAN_REVIEW_REQUIRED).                          │
│ • Historical & superseded provision retrieval with directional pointers.    │
│ • Struck-down section judicial invalidation metadata & suppression.         │
│ • Savings clause indicators & human-confirmation metadata attachment.       │
│ • Preservation of open legal questions (ULQ-001, ULQ-002, ULQ-003).         │
├─────────────────────────────────────────────────────────────────────────────┤
│ Milestone B4.3.4.5 — Validation & Evaluation Harness                        │
│ • Hermetic mechanics test suite using FakeEmbeddingModel and FakeReranker.  │
│ • Insert, update, changed text, rollback, and two-way set equality tests.   │
│ • Closed-set legal ID validation test suite.                                │
│ • Empirical evaluation dataset definition (BM-LEG-01 to BM-LEG-07).         │
│ • Operational documentation & delivery report.                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 9. Comprehensive Result Contracts (Pydantic Specification)

```python
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProceedingType(str, Enum):
    INVESTIGATION = "INVESTIGATION"
    TRIAL = "TRIAL"
    INQUIRY = "INQUIRY"


class EvidentiaryContext(str, Enum):
    PRIMARY_DEVICE = "PRIMARY_DEVICE"
    EXTRACTED_IMAGE = "EXTRACTED_IMAGE"
    SERVER_LOG = "SERVER_LOG"


class TemporalAssessmentStatus(str, Enum):
    CURRENT_IN_FORCE = "CURRENT_IN_FORCE"
    HISTORICAL_SUPERSEDED = "HISTORICAL_SUPERSEDED"
    HISTORICAL_STRUCK_DOWN = "HISTORICAL_STRUCK_DOWN"
    NOT_COMMENCED_ON_DATE = "NOT_COMMENCED_ON_DATE"
    UNRESOLVED_TRANSITIONAL = "UNRESOLVED_TRANSITIONAL"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


class LegalElementResult(BaseModel):
    element_key: str
    description: str
    category: str
    requires_human_judgment: bool
    is_observable: bool
    ordinal: int


class ExactCitationMatchResult(BaseModel):
    legal_id: str
    act_name: str
    section_number: str
    matched_alias: str
    title: str
    text: str
    status: str
    classification: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    source_uri: str
    source_hash: str
    retrieval_method: str = "EXACT_CITATION"


class CitationMatchMetadata(BaseModel):
    is_exact_match: bool = False
    matched_act_alias: Optional[str] = None
    canonical_act: Optional[str] = None
    matched_section: Optional[str] = None
    is_ambiguous: bool = False
    ambiguity_candidates: List[str] = Field(default_factory=list)


class LegalCandidateResult(BaseModel):
    legal_id: str
    legal_version_id: str
    act_name: str
    section_number: str
    heading: str
    statutory_text: str
    statutory_status: str  # IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED
    classification: str    # SUBSTANTIVE_CRIMINAL, EVIDENTIARY, PROCEDURAL, etc.
    applicable_version: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None

    # Chronological assessment status (Factual metadata only; strictly NOT judicial determination)
    temporal_assessment: TemporalAssessmentStatus
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None
    source_uri: str
    source_hash: str
    source_doc_id: str
    corpus_version: str
    superseded_by_legal_id: Optional[str] = None
    elements: List[LegalElementResult]

    # Discovery provenance & scores (Raw algorithm metrics; strictly NOT guilt or legal proof)
    retrieval_method: str  # HYBRID_RRF, LEXICAL_FTS5, SEMANTIC_DENSE
    lexical_rank: Optional[int] = None
    lexical_score: Optional[float] = None
    semantic_rank: Optional[int] = None
    semantic_score: Optional[float] = None
    fused_rank: Optional[int] = None
    rrf_score: Optional[float] = None
    reranker_score: Optional[float] = None


class LegalRetrievalRequest(BaseModel):
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    include_historical: bool = False
    include_superseded: bool = False
    include_struck_down: bool = False
    limit: int = Field(default=10, ge=1, le=50)


class LegalRetrievalResponse(BaseModel):
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    citation_match: Optional[CitationMatchMetadata] = None

    # Explicit separation between deterministic exact matches and discovery candidates
    exact_citation_matches: List[ExactCitationMatchResult] = Field(default_factory=list)
    discovery_candidates: List[LegalCandidateResult] = Field(default_factory=list)

    total_candidates_found: int
    unresolved_legal_questions: List[str] = Field(default_factory=list)
    provenance: Dict[str, Any]
```

---

## 10. Verification of Strict Constraints

- **Documentation-Only Modification**: Modified only `B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md`.
- **No Code Modified**: Zero lines of application code in `backend/` or `frontend/` modified.
- **No Tests Modified**: All test files remain identical.
- **No Databases Created or Bootstrapped**: `data/legal/legal_kb.db` not initialized; case databases untouched.
- **No Packages Installed**: `sentence-transformers` remains uninstalled; no wheels compiled.
- **No Models Downloaded**: Zero HuggingFace or external model downloads performed.
- **Preservation of Baseline**: Baseline commit `5aaad6c` preserved.

---

*Final architecture corrections complete. Ready for review. Awaiting explicit user authorization before beginning Milestone B4.3.4.1.*
