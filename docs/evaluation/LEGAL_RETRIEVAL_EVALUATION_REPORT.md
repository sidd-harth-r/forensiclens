# ForensicLens — Legal Hybrid Retrieval Evaluation Report

**Report ID:** `LEGAL-EVAL-207F5807`\
**Timestamp:** `2026-11-22T14:24:25.719437+00:00`\
**Evaluation Mode:** `HERMETIC_TEST_DOUBLE_MECHANICS`\
**Dataset Version:** `1.0.0` (25 queries)\
**Curated Corpus Version:** `2026.1.0` (8 statutory provisions)\
**Search Engine Configuration:** `HYBRID`\
**Embedding Model:** `fake-bge-small-test`\
**Reranker Model:** `fake-bge-reranker-test`\

---

## 1. Executive Summary & Test-Double Disclosure

This report provides empirical validation and regression metrics for the ForensicLens Indian Statutory Hybrid Retrieval Engine (Milestone B4.3.4.5-R). The engine was evaluated across six pipeline stages using a deterministic, 25-query benchmark manually grounded in eight curated statutory provisions across the Bharatiya Sakshya Adhiniyam, 2023 (BSA), Information Technology Act, 2000 (IT Act), and Indian Evidence Act, 1872 (IEA).

> [!IMPORTANT]
> **HERMETIC TEST-DOUBLE EXECUTION NOTICE:** This evaluation was executed using local, deterministic test doubles (`FakeEmbeddingModel` and `FakeReranker`). These measurements validate the deterministic plumbing of the retrieval engine (parameterized SQL citation matching, FTS5 lexical queries, Reciprocal Rank Fusion k=60 mathematical properties, candidate normalization, error handling, contract schemas, and degraded fallback). They do **NOT** measure the production semantic retrieval accuracy or cross-encoder reranker quality of real BGE model weights (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`).

### Strict Architectural Invariants Verified:
1. **Separation of Retrieval from Adjudication**: Retrieval provides candidate provisions with technical similarity scores; it **never** determines criminal guilt, legal liability, or evidentiary admissibility.
2. **Exact Citation Isolation**: Parameterized SQL matches are kept strictly separate from discovery candidates and receive zero artificial discovery scores. Exact citation resolution does not report ranking metrics (Recall, Precision, MRR, nDCG).
3. **Closed-Set Containment**: 100% of retrieved candidates belong strictly to the eight approved legal IDs.
4. **Zero Cloud Fallback**: All stages run strictly offline with local test doubles or offline model weights.
5. **Temporal Invariance**: Candidate ranking, BM25 scores, vector similarity scores, and RRF ranks remain mathematically invariant under temporal and version assessment.
6. **Duplicate Candidate Protection**: Candidate deduplication preserves first-occurrence rank order and prevents metric inflation in Recall and nDCG.

---

## 2. Stage-by-Stage Retrieval Performance

### 2A. Comparable Discovery Ranking Performance (Eligible Discovery Query Set, N=10)

Discovery-ranking metrics (Recall@K, Precision@K, MRR, nDCG@K) evaluated on the fair, comparable subset of queries ($N=10$) with no expected exact citation match and non-empty relevant targets in the curated corpus. Exact citation queries ($N=10$) are isolated and evaluated strictly via deterministic resolution metrics in Stage 1 pursuant to the approved architectural invariant `exclude_exact_from_discovery = True`. Queries with empty relevant sets ($N=5$) are evaluated via out-of-corpus specificity in Section 3.

| Pipeline Stage | Eligible | Excluded | R@1 | R@3 | R@5 | P@1 | P@3 | P@5 | MRR | nDCG@3 | nDCG@5 | Latency (med / p95)* |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `EXACT_CITATION` | 25 | 0 | — | — | — | — | — | — | — | — | — | 0.12ms / 0.24ms |
| `LEXICAL_FTS5` | 10 | 15 | 0.600 | 0.950 | 1.000 | 0.700 | 0.367 | 0.240 | 0.833 | 0.838 | 0.861 | 0.93ms / 1.65ms |
| `SEMANTIC_DENSE` | 10 | 15 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.27ms / 0.36ms |
| `RRF_FUSION` | 10 | 15 | 0.600 | 0.950 | 1.000 | 0.700 | 0.367 | 0.240 | 0.833 | 0.838 | 0.861 | 0.02ms / 0.03ms |
| `CROSS_ENCODER_RERANK` | 10 | 15 | 0.700 | 0.800 | 0.900 | 0.800 | 0.300 | 0.220 | 0.850 | 0.773 | 0.823 | 0.17ms / 0.21ms |
| `HYBRID_RETRIEVAL` | 10 | 15 | 0.700 | 0.900 | 1.000 | 0.800 | 0.333 | 0.240 | 0.883 | 0.836 | 0.886 | 2.97ms / 3.29ms |

\* *Latency measurement methodology: Reported as median / p95 of per-query median latency values over 3 measurement iterations per query.*\
*Precision@K denominator convention: P@K uses K as the denominator for all queries (standard Cranfield/TREC convention), even when fewer than K results are returned.*

### 2B. Full-Benchmark Diagnostic Baseline (All 25 Queries, Non-Comparable Baseline)

> [!NOTE]
> **NON-COMPARABLE HISTORICAL DIAGNOSTIC:** The table below computes discovery ranking metrics across all 25 queries, including the 10 queries with exact citations. Because the hybrid engine strictly routes exact citations to `exact_citation_matches` and excludes them from discovery candidates (`exclude_exact_from_discovery = True`), hybrid discovery produces lower recall on exact targets than standalone lexical retrieval (which duplicates exact matches in its result list). This diagnostic table is preserved for historical auditing; see Section 2A for the fair, comparable discovery benchmark.

| Pipeline Stage | Queries | R@1 | R@3 | R@5 | P@1 | P@3 | P@5 | MRR | nDCG@3 | nDCG@5 | Latency (med / p95)* |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `EXACT_CITATION` | 25 | — | — | — | — | — | — | — | — | — | 0.12ms / 0.24ms |
| `LEXICAL_FTS5` | 25 | 0.440 | 0.660 | 0.760 | 0.480 | 0.240 | 0.168 | 0.583 | 0.580 | 0.621 | 0.93ms / 1.65ms |
| `SEMANTIC_DENSE` | 25 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.27ms / 0.36ms |
| `RRF_FUSION` | 25 | 0.440 | 0.660 | 0.760 | 0.480 | 0.240 | 0.168 | 0.583 | 0.580 | 0.621 | 0.02ms / 0.03ms |
| `CROSS_ENCODER_RERANK` | 25 | 0.480 | 0.560 | 0.600 | 0.520 | 0.200 | 0.136 | 0.571 | 0.529 | 0.549 | 0.17ms / 0.21ms |
| `HYBRID_RETRIEVAL` | 25 | 0.280 | 0.360 | 0.400 | 0.320 | 0.133 | 0.096 | 0.353 | 0.334 | 0.354 | 2.97ms / 3.29ms |

---

## 3. Exact Citation, Ambiguity & Specificity Accuracy

- **Exact Citation Resolution Accuracy:** `100.0% (25/25 queries)` (Deterministic SQL resolution correct for exact queries; non-exact queries correctly yield no exact match).
- **Correct Legal ID Resolution Rate:** `100.0%` (Accuracy specifically on queries expecting an exact citation match).
- **False Exact-Match Rate:** `0.0% (0/15 non-exact queries)` (Rate at which non-exact queries mistakenly triggered an exact citation match).
- **Ambiguity Identification Accuracy:** `92.0% (23/25 queries)` (Underspecified queries flagged with `is_ambiguous=True` without guessing).
- **Discovery Out-of-Corpus No-Match Specificity:** `25.0% (1/4 out-of-corpus queries)` (Fraction of negative queries producing exactly zero candidate provisions from the closed corpus).

---

## 4. Per-Query Outcome Matrix

| Query ID | Category | Query Text | Expected Exact | Retrieved Exact | Relevant Targets | Top-3 Retrieved (Hybrid) |
|:---|:---|:---|:---:|:---:|:---|:---|
| `EVAL-Q01` | `EXACT_CITATION` | "Section 66C IT Act" | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q02` | `EXACT_CITATION` | "BSA Section 63" | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61`, `LEG-ITACT-SEC-66` |
| `EVAL-Q03` | `EXACT_CITATION` | "LEG-ITACT-SEC-43" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | — |
| `EVAL-Q04` | `ALIAS_VARIATION` | "s. 43 of Information Technology Act, 2000" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-66A`, `LEG-ITACT-SEC-66C` |
| `EVAL-Q05` | `ALIAS_VARIATION` | "Sakshya Adhiniyam Section 61" | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-61` | `LEG-BSA-SEC-62`, `LEG-BSA-SEC-63`, `LEG-ITACT-SEC-66` |
| `EVAL-Q06` | `ALIAS_VARIATION` | "Indian Evidence Act Section 65B" | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q07` | `SUBSECTION_CITATION` | "Section 63(4) BSA" | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61` |
| `EVAL-Q08` | `SUBSECTION_CITATION` | "Section 43(a) IT Act" | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q09` | `LEXICAL_KEYWORD` | "unauthorized access download copy data extract database" | — | — | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43` |
| `EVAL-Q10` | `LEXICAL_KEYWORD` | "electronic signature password unique identification feature fraudulent use" | — | — | `LEG-ITACT-SEC-66C` | `LEG-ITACT-SEC-66C`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q11` | `LEXICAL_KEYWORD` | "computer contaminant virus damage disrupt denial of access" | — | — | `LEG-ITACT-SEC-43`, `LEG-ITACT-SEC-66` | `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q12` | `SEMANTIC_PARAPHRASE` | "certificate requirements for admissibility of digital device evidence in court" | — | — | `LEG-BSA-SEC-63` | `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-61` |
| `EVAL-Q13` | `SEMANTIC_PARAPHRASE` | "dishonest digital tampering hacking into computer terminal or source code" | — | — | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-63`, `LEG-IEA-SEC-65B` |
| `EVAL-Q14` | `SEMANTIC_PARAPHRASE` | "proof of electronic records by primary evidence video recordings" | — | — | `LEG-BSA-SEC-62` | `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q15` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 66" | — | — | `LEG-ITACT-SEC-66` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62`, `LEG-BSA-SEC-61` |
| `EVAL-Q16` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 43" | — | — | `LEG-ITACT-SEC-43` | `LEG-ITACT-SEC-66`, `LEG-ITACT-SEC-43`, `LEG-BSA-SEC-62` |
| `EVAL-Q17` | `AMBIGUOUS_UNDERSPECIFIED` | "Section 65" | — | — | — | `LEG-IEA-SEC-65B`, `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-62` |
| `EVAL-Q18` | `HISTORICAL_SUPERSEDED` | "Section 65B Indian Evidence Act" | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B` | `LEG-ITACT-SEC-66`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-62` |
| `EVAL-Q19` | `HISTORICAL_SUPERSEDED` | "admissibility of electronic records under repealed Evidence Act 1872" | — | — | `LEG-IEA-SEC-65B` | `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63`, `LEG-BSA-SEC-61` |
| `EVAL-Q20` | `STRUCK_DOWN` | "Section 66A IT Act" | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q21` | `STRUCK_DOWN` | "punishment for sending offensive or menacing messages online" | — | — | `LEG-ITACT-SEC-66A` | `LEG-ITACT-SEC-66A`, `LEG-ITACT-SEC-66C`, `LEG-ITACT-SEC-43` |
| `EVAL-Q22` | `NO_MATCH_OUT_OF_CORPUS` | "narcotic drugs psychotropic substances commercial quantity seizure NDPS" | — | — | — | — |
| `EVAL-Q23` | `NO_MATCH_OUT_OF_CORPUS` | "Section 302 Indian Penal Code murder punishment" | — | — | — | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-ITACT-SEC-43` |
| `EVAL-Q24` | `NO_MATCH_OUT_OF_CORPUS` | "dishonour of cheque for insufficiency of funds Negotiable Instruments Act Section 138" | — | — | — | `LEG-ITACT-SEC-66`, `LEG-IEA-SEC-65B`, `LEG-BSA-SEC-63` |
| `EVAL-Q25` | `NO_MATCH_OUT_OF_CORPUS` | "patent trademark copyright infringement civil damages intellectual property" | — | — | — | `LEG-ITACT-SEC-43` |

---

## 5. Degraded Mode & Resilience Analysis

The evaluation verified safe degradation across expected operational and fault scenarios:
1. **Semantic Vector Store Unbuilt / Index Absent in Hermetic Run**: In this test-double execution, the global ChromaDB semantic index was absent. The service logged degradation reasons and gracefully preserved complete candidate discovery via `LEXICAL_FTS5 (DEGRADED)` without crashing.
2. **Local Model Weights Unready**: Offline `ModelNotReadyError` is caught safely; candidates are preserved via lexical search (verified in test suite fault injection).
3. **Cross-Encoder Reranker Unavailable**: System preserves 100% of the candidate set from RRF fusion; reranker scores remain `None` (verified in test suite).
4. **Reranker Operational Error**: Catch-and-preserve block retains complete RRF candidate list without truncating results (verified in test suite).

```json
{
  "total_degradations": 75,
  "reasons": [
    "Semantic candidates unavailable for fusion: No active legal vector index exists in D:\\5th sem\\forensiclens\\data\\legal\\chroma",
    "Semantic retrieval degraded: No active legal vector index exists in D:\\5th sem\\forensiclens\\data\\legal\\chroma",
    "Semantic stage degraded: No active legal vector index exists in D:\\5th sem\\forensiclens\\data\\legal\\chroma"
  ]
}
```

---

## 6. Known Limitations

1. **Curated Corpus Scope**: Curated knowledge base contains 8 focused provisions (BSA ss. 61-63, IEA s. 65B, IT Act ss. 43, 66, 66A, 66C). Procedural provisions (CrPC s. 161 / BNSS s. 175) are unit-tested for transitional logic but are not in the searchable corpus.
2. **Hardware Environment**: Benchmark latencies reflect local CPU execution without hardware acceleration (GPU/TPU).
3. **Dataset Scale & Test Doubles**: The 25-query benchmark is designed for deterministic regression validation of engine plumbing. Production semantic quality should be evaluated with real BGE model weights.

---

## 7. Reproduction Instructions

To reproduce this evaluation hermetically:

```bash
# Run full evaluation pipeline generating JSON and Markdown reports
python -m app.legal.evaluation.runner

# Run evaluation test suite with verbose output
python -m pytest backend/tests/test_legal_evaluation.py -v
```