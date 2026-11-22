# ForensicLens B4.3.4.2 — Lexical & Exact Citation Retrieval Implementation Report

**Milestone:** B4.3.4.2 — Lexical & Exact Citation Retrieval Service\
**Date:** November 22, 2026\
**Status:** COMPLETE (All 45 targeted and regression tests passing)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary

Milestone B4.3.4.2 delivers the dedicated **Legal Retrieval Service** (`LegalRetrievalService`) for ForensicLens, implementing deterministic exact-citation resolution and SQLite FTS5 full-text lexical discovery over curated Indian statutory law.

The implementation preserves the foundational database infrastructure and schema established in Milestone B4.3.4.1, maintains complete database isolation from per-case forensic stores (`data/cases/CASE-3E876C3B/case.db`), and introduces zero external package dependencies or cloud calls.

### Core Architectural Guarantees Verified:
1. **Deterministic Parameterized SQL**: Exact citation queries bind statutory acts and section identifiers using positional `?` parameters; no raw user input is ever concatenated or interpolated into SQL.
2. **Structural Separation**: Deterministic exact matches are stored in `exact_citation_matches: List[ExactCitationMatchResult]`, completely separated from ranked `discovery_candidates: List[LegalCandidateResult]`.
3. **Score Independence**: Exact citation matches carry zero artificial, synthetic, or boosted similarity scores (no synthetic 1.0 or fake maximums).
4. **Explicit Ambiguity Handling**: Section-only queries without an identifiable Act are flagged with `is_ambiguous = True` and populate `ambiguity_candidates`; the engine never silently guesses an Act.
5. **Robust FTS5 Disjunctive Discovery**: Multi-word queries are tokenized, sanitized, and evaluated with SQLite FTS5 BM25 scoring, ensuring natural queries match relevant statutory provisions.
6. **Historical Version Preservation**: Superseded provisions (e.g. Indian Evidence Act, 1872 s. 65B) and judicially struck-down provisions (e.g. IT Act, 2000 s. 66A) remain fully indexed, searchable, and retrievable with historical metadata banners.

---

## 2. Architecture & Service Design

The service is implemented in `backend/app/legal/retrieval.py` and exported through `backend/app/legal/__init__.py`.

```
                                    User Query
                                        │
                                        ▼
                         ┌─────────────────────────────┐
                         │   Query Text Normalization  │
                         │   (Preserve raw_query)      │
                         └──────────────┬──────────────┘
                                        │
                                        ▼
                         ┌─────────────────────────────┐
                         │    parse_citation(query)    │
                         └──────────────┬──────────────┘
                                        │
                 ┌──────────────────────┴──────────────────────┐
                 │                                             │
      [Act Alias + Section]                         [No Exact Citation]
                 │                                             │
                 ▼                                             ▼
  ┌─────────────────────────────┐               ┌─────────────────────────────┐
  │   Deterministic SQL Lookup  │               │   Sanitize FTS5 Query       │
  │   WHERE act = ? AND sec = ? │               │   (Safe tokens + operators) │
  └──────────────┬──────────────┘               └──────────────┬──────────────┘
                 │                                             │
                 ▼                                             ▼
  ┌─────────────────────────────┐               ┌─────────────────────────────┐
  │  ExactCitationMatchResult   │               │   FTS5 BM25 Candidate Search│
  │  (Zero similarity scores)   │               │   (bm25 ASC, legal_id ASC)  │
  └──────────────┬──────────────┘               └──────────────┬──────────────┘
                 │                                             │
                 └──────────────────────┬──────────────────────┘
                                        │
                                        ▼
                         ┌─────────────────────────────┐
                         │  Deduplication & ULQ Attach │
                         │  (Decomposed legal elements)│
                         └──────────────┬──────────────┘
                                        │
                                        ▼
                         ┌─────────────────────────────┐
                         │   LegalRetrievalResponse    │
                         │   - exact_citation_matches  │
                         │   - discovery_candidates    │
                         │   - unresolved_legal_qs     │
                         │   - provenance metadata     │
                         └─────────────────────────────┘
```

---

## 3. Exact Citation Retrieval Behavior

### 3.1 Canonical Act Alias Registry (`ACT_ALIAS_REGISTRY`)
Maps user-entered synonyms, abbreviations, and common historical citations to canonical statute names in `legal_provisions`:
- **Information Technology Act, 2000**:
  `"it act"`, `"itact"`, `"ita"`, `"ita 2000"`, `"it act 2000"`, `"it act, 2000"`, `"information technology act"`, `"information technology act 2000"`, `"information technology act, 2000"`
- **Bharatiya Sakshya Adhiniyam, 2023**:
  `"bsa"`, `"bsa 2023"`, `"bsa, 2023"`, `"sakshya"`, `"sakshya adhiniyam"`, `"sakshya adhiniyam 2023"`, `"bharatiya sakshya"`, `"bharatiya sakshya adhiniyam"`, `"bharatiya sakshya adhiniyam, 2023"`
- **Indian Evidence Act, 1872**:
  `"iea"`, `"iea 1872"`, `"iea, 1872"`, `"evidence act"`, `"evidence act 1872"`, `"indian evidence act"`, `"indian evidence act, 1872"`

Aliases are evaluated in descending length order to ensure compound phrases (e.g. `"information technology act, 2000"`) take precedence over short abbreviations (e.g. `"ita"`).

### 3.2 Bidirectional Citation Syntax Parsing
Supported patterns:
1. **Section-before-Act**:
   - `"Section 66C IT Act"` $\rightarrow$ Act: `Information Technology Act, 2000`, Section: `66C`
   - `"s. 43 of Information Technology Act"` $\rightarrow$ Act: `Information Technology Act, 2000`, Section: `43`
   - `"sec 63 BSA"` $\rightarrow$ Act: `Bharatiya Sakshya Adhiniyam, 2023`, Section: `63`
   - `"s.65B IEA"` $\rightarrow$ Act: `Indian Evidence Act, 1872`, Section: `65B`
   - `"Section 66A, Information Technology Act, 2000"` $\rightarrow$ Act: `Information Technology Act, 2000`, Section: `66A`
2. **Act-before-Section**:
   - `"IT Act Section 66C"` $\rightarrow$ Act: `Information Technology Act, 2000`, Section: `66C`
   - `"Information Technology Act s. 43"` $\rightarrow$ Act: `Information Technology Act, 2000`, Section: `43`
   - `"BSA Section 63"` $\rightarrow$ Act: `Bharatiya Sakshya Adhiniyam, 2023`, Section: `63`
   - `"IEA s. 65B"` $\rightarrow$ Act: `Indian Evidence Act, 1872`, Section: `65B`
   - `"Bharatiya Sakshya Adhiniyam, 2023 sec 61"` $\rightarrow$ Act: `Bharatiya Sakshya Adhiniyam, 2023`, Section: `61`
3. **Optional Subsections**:
   - `"Section 65B(4) IEA"` $\rightarrow$ Base section `65B`, subsection `4` $\rightarrow$ Resolves `LEG-IEA-SEC-65B`.
4. **Direct Canonical Legal ID**:
   - `"LEG-ITACT-SEC-66C"` $\rightarrow$ Direct match on primary key `legal_id`.

### 3.3 Ambiguity Detection
- If a section is cited without an Act (e.g. `"What does Section 66 say?"`):
  - `citation_match.is_exact_match = False`
  - `citation_match.is_ambiguous = True`
  - `citation_match.ambiguity_candidates` lists matching candidates across all Acts in the knowledge base (e.g. `"Information Technology Act, 2000 Section 66 (LEG-ITACT-SEC-66)"`).
  - `exact_citation_matches` is empty. The engine **never** silently guesses an Act.
- If a section does not exist in an identified Act (e.g. `"Section 999 IT Act"`):
  - `citation_match.is_exact_match = False`
  - `exact_citation_matches` is empty.

### 3.4 Historical Provisions in Exact Citation
- `"Section 65B IEA"` matches `LEG-IEA-SEC-65B` with `status = "SUPERSEDED"`, `effective_to = "2024-06-30"`, and `superseded_by_legal_id = "LEG-BSA-SEC-63"`.
- `"Section 66A IT Act"` matches `LEG-ITACT-SEC-66A` with `status = "STRUCK_DOWN"`, `effective_to = "2015-03-24"`, and Supreme Court invalidation citation (*Shreya Singhal v. Union of India*).

---

## 4. FTS5 Lexical Discovery Behavior

### 4.1 Query Sanitization (`sanitize_legal_fts_query`)
- Normalizes punctuation, unclosed quotes, and SQLite FTS5 operators (`AND`, `OR`, `NOT`, `NEAR`).
- Preserves user-provided quoted phrases (e.g. `"electronic records"`).
- Applies prefix wildcard stems (e.g. `"admissib"*`) to discover morphological variants.
- Employs disjunctive `OR` chaining with stopword suppression (`"of"`, `"for"`, `"the"`, `"in"`), ensuring natural language queries (e.g. `"certificate requirements for admissibility of electronic records"`) match relevant provisions even when specific terms (such as `"requirements"`) differ from the statutory heading (`"conditions"`).

### 4.2 Deterministic Ranking & Scoring
- Ranked via SQLite FTS5 auxiliary function `bm25(legal_provisions_fts) ASC`, with deterministic secondary tie-breaking on `p.legal_id ASC`.
- Limits are bounded between 1 and 50 (`min(max(1, limit), 50)`).
- Decomposed statutory elements (`legal_elements`) are fetched and attached to each `LegalCandidateResult`.

### 4.3 Deduplication & Candidate Separation
- Discovery candidates are strictly deduplicated by `legal_id` (`seen_ids: Set[str]`).
- By default (`exclude_exact_from_discovery = True`), any provision resolved as an exact citation match in Stage 2 is excluded from `discovery_candidates`, ensuring zero duplicate representation.
- When `exclude_exact_from_discovery = False`, discovery candidates carry their legitimate BM25 scores (`retrieval_method = "LEXICAL_FTS5"`), while exact matches in `exact_citation_matches` carry zero scores (`retrieval_method = "EXACT_CITATION"`).

---

## 5. API & Service Contracts

### 5.1 Request Contract (`LegalRetrievalRequest`)
```python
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
```

### 5.2 Response Contract (`LegalRetrievalResponse`)
```python
class LegalRetrievalResponse(BaseModel):
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    citation_match: Optional[CitationMatchMetadata] = None

    # Structural separation between exact matches and discovery candidates
    exact_citation_matches: List[ExactCitationMatchResult] = Field(default_factory=list)
    discovery_candidates: List[LegalCandidateResult] = Field(default_factory=list)

    total_candidates_found: int
    unresolved_legal_questions: List[str] = Field(default_factory=list)
    provenance: Dict[str, Any]
```

### 5.3 Chronological & Procedural Context Forwarding
- `ProceedingType` (`INVESTIGATION`, `TRIAL`, `INQUIRY`) and `EvidentiaryContext` (`PRIMARY_DEVICE`, `EXTRACTED_IMAGE`, `SERVER_LOG`) are preserved in the response.
- `assess_temporal_status` evaluates statutory commencement dates:
  - If `conduct_date < "2024-07-01"` for BSA provisions $\rightarrow$ `NOT_COMMENCED_ON_DATE`.
  - For struck-down sections $\rightarrow$ `HISTORICAL_STRUCK_DOWN`.
  - For superseded sections $\rightarrow$ `HISTORICAL_SUPERSEDED`.
  - When conduct/proceeding dates are missing $\rightarrow$ `HUMAN_REVIEW_REQUIRED`.
- Relevant Unresolved Legal Questions (`ULQ-001`, `ULQ-003`) are automatically attached when BSA/IEA electronic evidence or IT Act concurrent liabilities are surfaced.

---

## 6. Files Created & Modified

| File | Status | Description |
|---|---|---|
| `backend/app/legal/retrieval.py` | **NEW** | Implements `LegalRetrievalService`, `ACT_ALIAS_REGISTRY`, `parse_citation()`, `sanitize_legal_fts_query()`, and `assess_temporal_status()`. |
| `backend/tests/test_legal_retrieval.py` | **NEW** | 26 unit and integration tests covering exact citations, aliases, ambiguities, SQL injection, FTS5 discovery, deduplication, ordering, and separation. |
| `backend/app/legal/__init__.py` | **MODIFIED** | Exported `LegalRetrievalService`, `ACT_ALIAS_REGISTRY`, `parse_citation`, `sanitize_legal_fts_query`, and `assess_temporal_status`. |
| `B4342_LEXICAL_EXACT_RETRIEVAL_REPORT.md` | **NEW** | This completion and verification report. |

---

## 7. Test Execution & Verification Matrix

### 7.1 Legal Retrieval & Corpus Test Suite
Command: `python -m pytest backend/tests/test_legal_retrieval.py backend/tests/test_legal_corpus.py -v -o pythonpath=backend`

```
backend/tests/test_legal_retrieval.py::TestExactCitationRetrieval::test_section_before_act_syntax PASSED [  2%]
backend/tests/test_legal_retrieval.py::TestExactCitationRetrieval::test_act_before_section_syntax PASSED [  4%]
backend/tests/test_legal_retrieval.py::TestExactCitationRetrieval::test_optional_subsection_syntax PASSED [  6%]
backend/tests/test_legal_retrieval.py::TestExactCitationRetrieval::test_direct_legal_id_citation PASSED [  8%]
backend/tests/test_legal_retrieval.py::TestActAliasCoverage::test_it_act_aliases PASSED [ 11%]
backend/tests/test_legal_retrieval.py::TestActAliasCoverage::test_bsa_aliases PASSED [ 13%]
backend/tests/test_legal_retrieval.py::TestActAliasCoverage::test_iea_aliases PASSED [ 15%]
backend/tests/test_legal_retrieval.py::TestAmbiguousAndMissingCitations::test_missing_citation PASSED [ 17%]
backend/tests/test_legal_retrieval.py::TestAmbiguousAndMissingCitations::test_ambiguous_section_without_act PASSED [ 20%]
backend/tests/test_legal_retrieval.py::TestAmbiguousAndMissingCitations::test_nonexistent_section_in_valid_act PASSED [ 22%]
backend/tests/test_legal_retrieval.py::TestHistoricalProvisionLookup::test_superseded_provision_exact_lookup PASSED [ 24%]
backend/tests/test_legal_retrieval.py::TestHistoricalProvisionLookup::test_struck_down_provision_exact_lookup PASSED [ 26%]
backend/tests/test_legal_retrieval.py::TestSQLInjectionResistance::test_sql_injection_in_citation_query PASSED [ 28%]
backend/tests/test_legal_retrieval.py::TestExactMatchScoreIndependence::test_exact_matches_have_no_scores PASSED [ 31%]
backend/tests/test_legal_retrieval.py::TestFTS5LexicalDiscovery::test_lexical_discovery_electronic_records PASSED [ 33%]
backend/tests/test_legal_retrieval.py::TestFTS5LexicalDiscovery::test_lexical_discovery_computer_damage PASSED [ 35%]
backend/tests/test_legal_retrieval.py::TestNoDuplicateCandidates::test_no_duplicate_legal_ids_in_candidates PASSED [ 37%]
backend/tests/test_legal_retrieval.py::TestEmptyAndMalformedQueries::test_empty_and_whitespace_queries PASSED [ 40%]
backend/tests/test_legal_retrieval.py::TestEmptyAndMalformedQueries::test_malformed_syntax_queries PASSED [ 42%]
backend/tests/test_legal_retrieval.py::TestDeterministicOrderingAndLimits::test_deterministic_ordering PASSED [ 44%]
backend/tests/test_legal_retrieval.py::TestDeterministicOrderingAndLimits::test_bounded_result_limits PASSED [ 46%]
backend/tests/test_legal_retrieval.py::TestSeparationOfExactMatchesAndDiscovery::test_exact_matches_separate_from_discovery PASSED [ 48%]
backend/tests/test_legal_retrieval.py::TestSeparationOfExactMatchesAndDiscovery::test_raw_query_preserved_verbatim PASSED [ 51%]
backend/tests/test_legal_retrieval.py::TestProceduralContextAndTemporalStatus::test_context_forwarding_and_unresolved_questions PASSED [ 53%]
backend/tests/test_legal_retrieval.py::TestProceduralContextAndTemporalStatus::test_temporal_status_pre_commencement PASSED [ 55%]
backend/tests/test_legal_retrieval.py::TestProceduralContextAndTemporalStatus::test_temporal_status_struck_down_and_superseded PASSED [ 57%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_corpus_file_exists PASSED [ 60%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_corpus_schema_validates PASSED [ 62%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_exact_sha256_recomputation PASSED [ 64%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_required_metadata_completeness PASSED [ 66%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_bsa_statutory_text_fidelity PASSED [ 68%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_it_act_statutory_text_fidelity PASSED [ 71%]
backend/tests/test_legal_corpus.py::TestLegalCorpusSchema::test_historical_provisions_preservation PASSED [ 73%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_importer_initializes_and_imports PASSED [ 75%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_importer_idempotency PASSED [ 77%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_importer_rejects_duplicate_provision_ids PASSED [ 80%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_importer_rejects_hash_tampering PASSED [ 82%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_elements_segregate_human_judgment PASSED [ 84%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_fts5_virtual_table_initialized_and_searchable PASSED [ 86%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_fts5_changed_text_synchronization PASSED [ 88%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_historical_preservation_when_provision_absent_from_new_manifest PASSED [ 91%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_fts5_parity_and_two_independent_set_differences PASSED [ 93%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_rebuild_fts_index PASSED [ 95%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_transaction_rollback_on_synchronization_failure PASSED [ 97%]
backend/tests/test_legal_corpus.py::TestLegalCorpusImporter::test_config_paths_resolution PASSED [100%]

============================= 45 passed in 1.48s ==============================
```

### 7.2 Database Regression Tests
Command: `python -m pytest backend/tests/test_database.py -k "TestLegalKB" -v -o pythonpath=backend`

```
backend/tests/test_database.py::TestLegalKB::test_legal_kb_creates_tables PASSED [ 25%]
backend/tests/test_database.py::TestLegalKB::test_legal_kb_foreign_keys PASSED [ 50%]
backend/tests/test_database.py::TestLegalKB::test_legal_kb_insert_and_query PASSED [ 75%]
backend/tests/test_database.py::TestLegalKB::test_legal_kb_check_constraints PASSED [100%]

====================== 4 passed, 35 deselected in 0.63s =======================
```

### 7.3 Case Retrieval Regressions
Command: `python -m pytest backend/tests/test_retrieval_lexical.py backend/tests/test_retrieval_fusion.py -v -o pythonpath=backend`

```
============================= 18 passed in 4.29s ==============================
```

### 7.4 Case Database Isolation
Verified that `data/cases/CASE-3E876C3B/case.db` was completely unmodified (timestamp: `14-11-2026 04:06:27`).

---

## 8. Known Limitations & Next Steps

1. **Purely Lexical & Exact Matching**: Milestone B4.3.4.2 intentionally does not perform dense semantic retrieval or embedding similarity. Synonymous conceptual expressions that share no token stems with statutory text rely on Milestone B4.3.4.3 dense vector retrieval.
2. **Readiness for Milestone B4.3.4.3**: The service is prepared to incorporate the global legal ChromaDB vector store (`legal_provisions_v1`), Reciprocal Rank Fusion ($k=60$), and cross-encoder reranking over eligible candidate provisions.
