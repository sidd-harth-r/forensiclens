# ForensicLens â€” B4.3.4.5-R: Legal Hybrid Retrieval Evaluation Review Report

**Milestone:** B4.3.4.5-R (Legal Hybrid Retrieval Evaluation: Independent Review Corrections)
**Corpus Version:** 2026.1.0 (8 curated statutory provisions)
**Dataset Version:** 1.0.0 (25 queries across 9 categories)
**Evaluation Mode:** `HERMETIC_TEST_DOUBLE_MECHANICS`
**Test Suite Status:** 177 / 177 passing (100% across all 5 legal test suites)
**Report Date:** 2026-11-22

---

## Section A: Executive Summary & Test-Double Disclosure

Milestone **B4.3.4.5-R** executes a targeted, high-precision correctness pass on the ForensicLens Indian Statutory Retrieval Evaluation Harness. Following independent review, the evaluation architecture was refined to enforce strict separation between exact citation lookup and ranked discovery, correct ground-truth benchmark annotations, guarantee mathematical bounds against candidate duplicate inflation, enforce Pydantic data contracts with strict forbidding of extra fields, and provide complete transparency regarding test-double mechanics and degraded modes.

### 1. Strict Architectural Boundaries Preserved
- **Zero Adjudication Invariant**: Retrieval provides candidate statutory provisions with similarity and rank scores. It **strictly never** determines guilt, criminal liability, substantive applicability, or final evidentiary admissibility.
- **Closed-Set Statutory Corpus (8 Provisions)**: All evaluation queries and candidate provisions are strictly bounded to the eight curated provisions:
  1. `LEG-BSA-SEC-61` (Bharatiya Sakshya Adhiniyam, 2023, s. 61: Admissibility of electronic records)
  2. `LEG-BSA-SEC-62` (Bharatiya Sakshya Adhiniyam, 2023, s. 62: Proof of electronic records)
  3. `LEG-BSA-SEC-63` (Bharatiya Sakshya Adhiniyam, 2023, s. 63: Admissibility of electronic records and certificate conditions)
  4. `LEG-IEA-SEC-65B` (Indian Evidence Act, 1872, s. 65B: Admissibility of electronic records - Historical)
  5. `LEG-ITACT-SEC-43` (Information Technology Act, 2000, s. 43: Penalty and compensation for damage to computer systems)
  6. `LEG-ITACT-SEC-66` (Information Technology Act, 2000, s. 66: Computer related offences)
  7. `LEG-ITACT-SEC-66A` (Information Technology Act, 2000, s. 66A: Punishment for sending offensive messages - Struck Down)
  8. `LEG-ITACT-SEC-66C` (Information Technology Act, 2000, s. 66C: Punishment for identity theft)
- **Procedural Transition Boundary**: Procedural provisions (e.g., CrPC s. 161 / BNSS s. 175) are unit-tested for transitional logic under BNSS s. 531(2)(a) in `test_legal_temporal.py`, but are **not** part of the searchable corpus.
- **Zero Cloud Fallback**: All evaluation components run strictly offline with local test doubles or offline model weights.

### 2. Hermetic Test-Double Execution Notice
The evaluation harness executes in `HERMETIC_TEST_DOUBLE_MECHANICS` mode. Local test doubles (`FakeEmbeddingModel` and `FakeReranker`) are utilized to deterministically validate:
- Parameterized SQL citation parsing and resolution.
- SQLite FTS5 BM25 lexical discovery queries.
- Reciprocal Rank Fusion ($k=60$) candidate combination algebra.
- First-occurrence candidate deduplication.
- Pydantic schema validation, consistency rules, and error handling.
- Graceful degraded fallback when components are unbuilt or encounter faults.

These test doubles do **NOT** measure the production semantic retrieval accuracy or cross-encoder reranking quality of real BGE model weights (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`).

---

## Section B: Exact Citation Metrics Separation

### 1. Defect in Prior Implementation
In B4.3.4.5, `evaluate_exact_citation_stage()` computed ranking metrics (Recall@K, Precision@K, MRR, nDCG@K) using the single provision returned by the exact citation resolver. This was architecturally invalid: exact citation resolution is deterministic key-value resolution via parameterized SQL, not ranked information discovery. Calculating ranking metrics for exact resolution conflated deterministic resolution with multi-candidate search.

### 2. Corrected Metrics Architecture
In B4.3.4.5-R, exact citation evaluation is completely decoupled from discovery ranking:
1. **Ranking Metrics Set to None**: For the `EXACT_CITATION` stage, `mean_recall_at_1`, `mean_recall_at_3`, `mean_recall_at_5`, `mean_precision_at_1`, `mean_precision_at_3`, `mean_precision_at_5`, `mean_reciprocal_rank`, `mean_ndcg_at_3`, and `mean_ndcg_at_5` are strictly `None` in `StageAggregatedMetrics`, and the corresponding fields in `StageQueryResult` are `None`.
2. **Dedicated Exact Citation Metrics Introduced**:
   - **Exact Citation Resolution Accuracy**: Proportion of total queries where exact citation handling was accurate (i.e. exact citation queries correctly resolved to their target provision, and non-exact queries correctly yielded no exact match). Measured at **100.0% (25/25)**.
   - **Correct Legal ID Resolution Rate**: Proportion of queries *expecting* an exact match that correctly resolved to the expected `legal_id`. Measured at **100.0% (10/10)**.
   - **False Exact-Match Rate**: Rate of false exact matches on non-exact queries (false positive rate). Measured at **0.0% (0/15)**.
   - **Ambiguity Classification Accuracy**: Proportion of queries where ambiguity was correctly identified without guessing. Measured at **92.0% (23/25)**.
3. **Report Presentation**: In the markdown performance table, all ranking metric columns for `EXACT_CITATION` display an em dash (`â€”`).

---

## Section C: Benchmark Dataset Ground-Truth Corrections

The benchmark dataset (`backend/data/legal/evaluation/retrieval_eval_dataset.json`) was audited and corrected to rectify legal conflations and out-of-corpus references:

### 1. EVAL-Q15 ("Section 66") Target Correction
- **Previous Value**: `expected_relevant_legal_ids`: `["LEG-ITACT-SEC-66", "LEG-ITACT-SEC-66A", "LEG-ITACT-SEC-66C"]`.
- **Defect**: Sections 66, 66A, and 66C are distinct statutory provisions enacted under the Information Technology Act. Section 66 penalizes computer-related offences requiring dishonest or fraudulent intent under Section 43; Section 66A penalised sending offensive messages and was struck down in *Shreya Singhal*; Section 66C penalizes identity theft. Treating all three as fungible targets for a query citing "Section 66" is legally incorrect.
- **Correction**: `expected_relevant_legal_ids` is set to `["LEG-ITACT-SEC-66"]` only. `expected_ambiguous` remains `True` and `expected_exact_match` remains `null`.

### 2. EVAL-Q17 ("Section 65") Target Correction
- **Previous Value**: `expected_relevant_legal_ids`: `["LEG-IEA-SEC-65B"]`.
- **Defect**: Section 65 of the Indian Evidence Act, 1872 governs the general conditions under which secondary evidence relating to documents may be given. Section 65B is a distinct, special code governing the admissibility of electronic records. Section 65 is not present in the curated 8-provision closed set. Annotating Section 65B as relevant to "Section 65" conflated distinct statutory sections and violated closed-set ground truth.
- **Correction**: `expected_relevant_legal_ids` is set to `[]` (empty list). `expected_ambiguous` remains `True` and `expected_exact_match` remains `null`.

### 3. Dataset Verification
All 25 queries in `retrieval_eval_dataset.json` satisfy:
- Every `expected_exact_match` and `expected_relevant_legal_ids` belongs to the 8 approved provisions.
- Zero duplicate entries in `expected_relevant_legal_ids`.
- Negative queries (`NO_MATCH_OUT_OF_CORPUS`) have `expected_no_match=True`, `expected_relevant_legal_ids=[]`, and `expected_exact_match=null`.
- Ambiguous queries have `expected_ambiguous=True` and `expected_exact_match=null`.

---

## Section D: Pure Retrieval Metrics & Candidate Deduplication Guarantees

### 1. Deduplication Policy
A new utility `deduplicate_preserving_order(items)` was implemented. It discards duplicate candidate identifiers while strictly preserving the first-occurrence index of every identifier.

### 2. Mathematical Bounds & Inflation Prevention
Prior to B4.3.4.5-R, if a retrieval stage produced duplicate candidate IDs, simple summation of hits could cause:
- Recall@K exceeding 1.0 (e.g., retrieving `["A", "A"]` for target `["A"]` could count as 2 hits).
- Inflated DCG@K by summing logarithmic discounts for the same document multiple times.

In B4.3.4.5-R, all IR metrics apply `deduplicate_preserving_order` upfront:
- **Recall@K**:
  $$\text{Recall}@K = \frac{|\text{dedup}(\text{retrieved}[:K]) \cap \text{relevant}|}{|\text{relevant}|}$$
  Duplicates in `retrieved` are collapsed before intersection, guaranteeing $\text{Recall}@K \le 1.0$.
- **Precision@K**:
  $$\text{Precision}@K = \frac{|\text{dedup}(\text{retrieved}[:K]) \cap \text{relevant}|}{K}$$
  Standard Cranfield/TREC convention: $K$ is always the denominator, preventing artificial precision inflation when $| \text{retrieved} | < K$.
- **Reciprocal Rank (RR)**:
  $$\text{RR} = \frac{1}{\text{rank of first relevant candidate in dedup}(\text{retrieved})}$$
- **Discounted Cumulative Gain (DCG@K) & nDCG@K**:
  Relevance gain is binary (1.0 or 0.0) and evaluated against `dedup(retrieved)[:K]`. Each relevant document contributes to DCG at most once, at its highest retrieved position.

---

## Section E: Discovery Out-of-Corpus Specificity & Denominator Semantics

### 1. Conceptual Distinction
The evaluation harness strictly distinguishes between two independent negative error modes:
- **Exact Citation False Positives**: Non-exact queries mistakenly recognized as an exact citation match. Measured by `false_exact_match_rate`.
- **Discovery Out-of-Corpus Specificity**: The ability of the discovery retrieval pipeline (lexical FTS5, dense semantic, RRF, reranking) to return zero candidates when presented with an out-of-corpus query (e.g. IPC murder, NDPS narcotics, cheque bounce).

### 2. Denominator Reporting
The function `compute_discovery_no_match_specificity(records)` returns:
- `(specificity_rate, true_negatives, total_negative_queries)`
- When 0 negative queries are evaluated, it returns `(None, 0, 0)`, and `compute_no_match_precision` returns `None` (N/A). The engine never falsely reports 1.0 when no negative queries were evaluated.
- In the benchmark run (4 out-of-corpus queries EVAL-Q22 to EVAL-Q25), the result is explicitly reported as:
  `25.0% (1/4 out-of-corpus queries)`.

---

## Section F: Evaluation Contract Hardening (Pydantic v2)

All evaluation schemas in `backend/app/legal/evaluation/models.py` were hardened with Pydantic v2 contracts:

```python
model_config = ConfigDict(extra="forbid")
```

1. **`EvaluationQuery`**:
   - `extra="forbid"`: Rejects unknown injected fields.
   - Non-empty string validation on `query_id`, `query_text`, and `rationale`.
   - `expected_exact_match`: Rejects any ID not in `APPROVED_LEGAL_IDS`.
   - `expected_relevant_legal_ids`: Rejects duplicate IDs and any ID not in `APPROVED_LEGAL_IDS`.
   - Model validator enforces cross-field consistency:
     - Negative queries (`expected_no_match=True`) cannot specify relevant IDs or exact match.
     - Ambiguous queries (`expected_ambiguous=True`) cannot specify exact match.
     - Exact queries (`expected_exact_match` provided) cannot be marked ambiguous or negative.
2. **`EvaluationDataset`**:
   - `extra="forbid"`: Rejects unknown fields.
   - Model validator verifies unique `query_id` across the entire dataset.
3. **`StageQueryResult` & `StageAggregatedMetrics`**:
   - `extra="forbid"`: Rejects untyped metric injections.
   - Separate exact citation fields from discovery ranking fields.
4. **`EvaluationRunReport`**:
   - `extra="forbid"`: Schema immutability.
   - Field validator enforces valid ISO-8601 formatting on `timestamp`.
   - Explicit `evaluation_mode = "HERMETIC_TEST_DOUBLE_MECHANICS"`.

---

## Section G: Degraded Mode & Resilience Verification

The evaluation runner and test suite explicitly verified degraded operation across three failure modes:

1. **Semantic Vector Store Unbuilt / Index Absent**:
   - In hermetic test-double runs, the global ChromaDB vector store index is unbuilt.
   - The engine logs the degraded condition (`No active legal vector index exists...`) and safely falls back to lexical discovery (`LEXICAL_FTS5 (DEGRADED)`).
   - Candidate sets remain complete and no unhandled crashes occur.
2. **Local Model Weights Unready**:
   - Offline `ModelNotReadyError` is caught safely by the retrieval pipeline, routing queries through the lexical engine.
3. **Cross-Encoder Reranker Failure Non-Truncation**:
   - Tested with `FailingReranker` test double injecting a simulated inference crash.
   - The engine logs `Reranking degraded`, preserves 100% of candidates from RRF fusion without truncation, resets `reranker_score` and `reranker_rank` to `None`, and preserves `fused_rank`.

---

## Section H: Empirical Benchmark Results & Stage Performance

**Run ID:** `LEGAL-EVAL-3197FE84`
**Timestamp:** `2026-11-22T13:45:54.269959+00:00`
**Evaluation Mode:** `HERMETIC_TEST_DOUBLE_MECHANICS`
**Corpus Version:** `2026.1.0` (8 statutory provisions)
**Search Engine Configuration:** `HYBRID` (`FakeEmbeddingModel`, `FakeReranker`)

### 1. Stage Performance Summary

| Pipeline Stage | Queries | R@1 | R@3 | R@5 | P@1 | P@3 | P@5 | MRR | nDCG@3 | nDCG@5 | Latency (med / p95)* |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `EXACT_CITATION` | 25 | â€” | â€” | â€” | â€” | â€” | â€” | â€” | â€” | â€” | 0.14ms / 0.24ms |
| `LEXICAL_FTS5` | 25 | 0.480 | 0.700 | 0.800 | 0.520 | 0.280 | 0.208 | 0.623 | 0.620 | 0.661 | 1.01ms / 1.27ms |
| `SEMANTIC_DENSE` | 25 | 0.200 | 0.200 | 0.200 | 0.200 | 0.200 | 0.200 | 0.200 | 0.200 | 0.200 | 0.22ms / 0.37ms |
| `RRF_FUSION` | 25 | 0.480 | 0.700 | 0.800 | 0.520 | 0.280 | 0.208 | 0.623 | 0.620 | 0.661 | 0.02ms / 0.03ms |
| `CROSS_ENCODER_RERANK` | 25 | 0.520 | 0.600 | 0.640 | 0.560 | 0.240 | 0.176 | 0.611 | 0.569 | 0.589 | 0.17ms / 0.20ms |
| `HYBRID_RETRIEVAL` | 25 | 0.320 | 0.400 | 0.440 | 0.360 | 0.173 | 0.136 | 0.393 | 0.374 | 0.394 | 2.79ms / 3.20ms |

\* *Latency measurement methodology: Reported as median / p95 of per-query median latency values over 3 measurement iterations per query.*
*Precision@K denominator convention: P@K uses K as the denominator for all queries (standard Cranfield/TREC convention), even when fewer than K results are returned.*

### 2. Exact Citation, Ambiguity & Specificity Metrics

- **Exact Citation Resolution Accuracy:** `100.0% (25/25 queries)`
- **Correct Legal ID Resolution Rate:** `100.0%`
- **False Exact-Match Rate:** `0.0% (0/15 non-exact queries)`
- **Ambiguity Identification Accuracy:** `92.0% (23/25 queries)`
- **Discovery Out-of-Corpus No-Match Specificity:** `25.0% (1/4 out-of-corpus queries)`

### 3. Per-Query Outcome Matrix

| Query ID | Category | Query Text | Expected Exact | Retrieved Exact | Relevant Targets | Top-3 Retrieved (Hybrid) |
|:---|:---|:---|:---:|:---:|:---|:---|
| `EVAL-Q01` | `EXACT_CITATION` | "Section 66C IT Act" | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q02` | `EXACT_CITATION` | "BSA Section 63" | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61`, `LEG-ITACT-SEC-66` |
| `EVAL-Q03` | `EXACT_CITATION` | "LEG-ITACT-SEC-43" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | â€” |
| `EVAL-Q04` | `ALIAS_VARIATION` | "s. 43 of Information Technology Act, 2000" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-66A`, `LEG-ITACT-SEC-66C` |
| `EVAL-Q05` | `ALIAS_VARIATION` | "Sakshya Adhiniyam Section 61" | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-62`, `LEG-BSA-SEC-63`, `LEG-ITACT-SEC-66` |
| `EVAL-Q06` | `ALIAS_VARIATION` | "Indian Evidence Act Section 65B" | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q07` | `SUBSECTION_CITATION` | "Section 63(4) BSA" | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61` |
| `EVAL-Q08` | `SUBSECTION_CITATION` | "Section 43(a) IT Act" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q09` | `LEXICAL_KEYWORD` | "unauthorized access download copy data extract database" | â€” | â€” | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` |
| `EVAL-Q10` | `LEXICAL_KEYWORD` | "electronic signature password unique identification feature fraudulent use" | â€” | â€” | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q11` | `LEXICAL_KEYWORD` | "computer contaminant virus damage disrupt denial of access" | â€” | â€” | `LEG-ITACT-SEC-43`, `LEG-ITACT-SEC-66` | `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q12` | `SEMANTIC_PARAPHRASE` | "certificate requirements for admissibility of digital device evidence in court" | â€” | â€” | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-61` |
| `EVAL-Q13` | `SEMANTIC_PARAPHRASE` | "dishonest digital tampering hacking into computer terminal or source code" | â€” | â€” | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q14` | `SEMANTIC_PARAPHRASE` | "proof of electronic records by primary evidence video recordings" | â€” | â€” | `LEG-BSA-SEC-62` | `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q15` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 66" | â€” | â€” | `LEG-ITACT-SEC-66` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61` |
| `EVAL-Q16` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 43" | â€” | â€” | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-62` |
| `EVAL-Q17` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 65" | â€” | â€” | â€” | `LEG-IEA-SEC-65B`, `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62` |
| `EVAL-Q18` | `HISTORICAL_SUPERSEDED` | "Section 65B Indian Evidence Act" | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q19` | `HISTORICAL_SUPERSEDED` | "admissibility of electronic records under repealed Evidence Act 1872" | â€” | â€” | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-61` |
| `EVAL-Q20` | `STRUCK_DOWN` | "Section 66A IT Act" | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q21` | `STRUCK_DOWN` | "punishment for sending offensive or menacing messages online" | â€” | â€” | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A`, `LEG-ITACT-SEC-66C`, `LEG-ITACT-SEC-43` |
| `EVAL-Q22` | `NO_MATCH_OUT_OF_CORPUS` | "narcotic drugs psychotropic substances commercial quantity seizure NDPS" | â€” | â€” | â€” | â€” |
| `EVAL-Q23` | `NO_MATCH_OUT_OF_CORPUS` | "Section 302 Indian Penal Code murder punishment" | â€” | â€” | â€” | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-ITACT-SEC-43` |
| `EVAL-Q24` | `NO_MATCH_OUT_OF_CORPUS` | "dishonour of cheque for insufficiency of funds Negotiable Instruments Act Section 138" | â€” | â€” | â€” | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q25` | `NO_MATCH_OUT_OF_CORPUS` | "patent trademark copyright infringement civil damages intellectual property" | â€” | â€” | â€” | `LEG-ITACT-SEC-43` |

---

## Section I: Complete Test Suite & Regression Verification

### 1. Regression Coverage Across 16 Audit Areas
In `backend/tests/test_legal_evaluation.py`, 38 focused unit and integration tests verify:
1. Exact citation stage separates deterministic resolution from ranked discovery (`ranking_metrics is None`).
2. Exact citation accuracy, correct legal ID resolution rate, false exact match rate, ambiguity accuracy.
3. Ground-truth target for EVAL-Q15 ("Section 66") restricted to `["LEG-ITACT-SEC-66"]` only.
4. Ground-truth target for EVAL-Q17 ("Section 65") restricted to `[]` (empty list).
5. Candidate deduplication across Recall@K, Precision@K, RR, DCG@K, nDCG@K.
6. Rejection of duplicate relevant IDs by Pydantic `EvaluationQuery`.
7. Rejection of duplicate `query_id` by Pydantic `EvaluationDataset`.
8. Rejection of unapproved legal IDs outside `APPROVED_LEGAL_IDS`.
9. Pydantic cross-field consistency validation (negative, ambiguous, and exact queries).
10. `extra="forbid"` schema protection across all 5 evaluation data models.
11. Negative query discovery specificity returns `None` when 0 negative queries are evaluated.
12. Exact denominator reporting for discovery no-match specificity (`1/4 out-of-corpus queries`).
13. ISO-8601 timestamp validation on `EvaluationRunReport`.
14. Hermetic test-double mode label `HERMETIC_TEST_DOUBLE_MECHANICS` in generated reports.
15. Exact citation rows in Markdown tables rendering `â€”` for ranking metric columns.
16. Closed-set candidate containment invariant and temporal score invariance.

### 2. Comprehensive Test Execution Results
All 177 tests in the legal test suite execute and pass with zero failures:

```
backend/tests/test_legal_corpus.py .................. (19 passed)
backend/tests/test_legal_retrieval.py ................ (17 passed)
backend/tests/test_legal_hybrid.py .................. (69 passed)
backend/tests/test_legal_temporal.py ................ (34 passed)
backend/tests/test_legal_evaluation.py .............. (38 passed)
============================= 177 passed in 9.96s =============================
```

---

## Section J: Storage Integrity & Immutability Verification

1. **Active Forensic Case Database (`data/cases/CASE-3E876C3B/case.db`)**:
   - Status: Pristine and unmodified.
   - Byte size: Exactly **413,696 bytes**.
   - SQLite tables and records: 0 modifications.
2. **Curated Statutory Corpus (`backend/app/legal/data/curated_corpus.json`)**:
   - Status: Pristine and unmodified.
   - Provisions: Exactly 8 approved provisions.
   - SHA-256 provenance hashes: 100% verified.
3. **Active ChromaDB Vector Index Pointer (`data/legal/chroma/active_index.json`)**:
   - Status: Untouched.
   - Zero collections or vectors modified.

---

## Conclusion & Readiness

Milestone **B4.3.4.5-R** successfully resolves all independent review findings. The legal retrieval evaluation framework is fully reproducible, deterministic, auditable, and structurally aligned with Indian legal statutory principles and information retrieval science.
