# ForensicLens B4.3.4.3-R — Hybrid Retrieval Integrity Report

**Milestone:** B4.3.4.3-R — Hybrid Retrieval Integrity Corrections\
**Date:** November 22, 2026\
**Status:** COMPLETE (30/30 hybrid tests passing, 67/67 regression tests passing, 97 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary

Milestone **B4.3.4.3-R** executed a focused integrity and robustness correction pass on the ForensicLens Hybrid Legal Retrieval Engine without rebuilding the core retrieval architecture. The correction pass targeted six specific operational and mathematical edge cases:

1. **Reranker Output Integrity**: Strict 1-to-1 candidate-to-score validation, non-finite score detection, safe zip elimination, graceful degradation without candidate loss, and rank decoupling via `reranker_rank` alongside preserved `fused_rank`.
2. **Single-Channel RRF Consistency**: Consistent application of the Reciprocal Rank Fusion formula ($1 / (k + \text{rank})$) when only lexical or only semantic candidates exist, ensuring mathematical continuity and populating `rrf_score` consistently.
3. **Safe Vector-Index Replacement**: Staging collection mechanism (`staging_<uuid>_legal_provisions_v1`) preventing destructive collection drops during failed rebuilds or aborted embedding jobs.
4. **Embedding Manifest Completeness**: Extension of manifest schema and validation to cover `embedding_model_revision` and `model_artifact_hash`.
5. **Strict Manifest Error Hierarchy**: Typed exception classes (`LegalIndexError`, `LegalIndexNotBuiltError`, `ManifestAbsentError`, `ManifestMalformedError`, `IncompatibleIndexModelError`) eliminating silent `None` swallowing while maintaining service-boundary degraded fallback.
6. **Cosine Similarity Semantics**: Accurate conversion of ChromaDB cosine distance ($D = 1 - \cos(\theta)$) to true cosine similarity ($S = 1 - D \in [-1.0, 1.0]$).

All case databases (`CASE-3E876C3B/case.db`), per-case Chroma collections, and local GGUF models remained untouched.

---

## 2. Integrity Corrections Details

### 2.1 Reranker Output Integrity & Candidate Preservation

#### Demonstrated Vulnerability
Previously, `LegalRetrievalService.rerank_candidates()` zipped cross-encoder scores with candidates using `zip(scores, rerank_pool)`. If a custom, faulty, or truncated cross-encoder returned fewer scores than inputs, `zip` silently dropped trailing legal candidates from the pool. Furthermore, non-finite scores (`NaN`, `Inf`, `-Inf`) could cause corrupt sorting or undefined ranking behavior. Lastly, assigning reranked position to `c.fused_rank` destroyed the original RRF rank provenance.

#### Corrective Implementation
- **Strict Score Validation**:
  ```python
  if len(scores) != len(rerank_pool):
      raise ValueError(
          f"Reranker returned {len(scores)} scores for {len(rerank_pool)} candidates"
      )
  for idx, s in enumerate(scores):
      if not isinstance(s, (int, float)) or not math.isfinite(s):
          raise ValueError(
              f"Reranker returned non-finite score {s!r} at index {idx}"
          )
  ```
- **Rank Decoupling (`reranker_rank`)**:
  Added `reranker_rank: Optional[int] = None` to `LegalCandidateResult` in `backend/app/legal/models.py`.
  - `cand.fused_rank` strictly preserves the original RRF fusion rank.
  - `cand.reranker_rank` reflects the post-cross-encoder rank (1-based).
  - `cand.lexical_rank`, `cand.lexical_score`, `cand.semantic_rank`, `cand.semantic_score`, and `cand.rrf_score` remain completely intact.
- **Controlled Degraded Fallback**:
  If score validation fails (or reranking raises an exception), `LegalRetrievalService.retrieve()` catches the error, appends the issue to `degraded_reasons`, marks `reranking_executed = False`, and preserves all original candidates in their exact RRF order with `reranker_score = None` and `reranker_rank = None`.

---

### 2.2 Single-Channel RRF Consistency

#### Demonstrated Vulnerability
When queries produced results from only one retrieval channel (e.g., semantic search offline or unready, or lexical search matching no tokens), candidates were passed through without computing `rrf_score`, leaving `rrf_score = None`. This created an inconsistent contract between hybrid and single-channel discovery responses.

#### Corrective Implementation
In `LegalRetrievalService.fuse_candidates()`:
- When both channels are active:
  $$\text{rrf\_score}(d) = \sum_{m \in \{\text{lexical}, \text{semantic}\}} \frac{1}{k + \text{rank}_m(d)}$$
- When only lexical candidates exist:
  $$\text{rrf\_score}(d) = \frac{1}{k + \text{lexical\_rank}(d)}$$
  `semantic_rank` and `semantic_score` remain `None` (never fabricated).
- When only semantic candidates exist:
  $$\text{rrf\_score}(d) = \frac{1}{k + \text{semantic\_rank}(d)}$$
  `lexical_rank` and `lexical_score` remain `None` (never fabricated).
- All candidates receive a consistent 1-based `fused_rank` and deterministic tie-breaking.

---

### 2.3 Safe Vector-Index Replacement via Staging

#### Demonstrated Vulnerability
In `LegalVectorStore.index_corpus(force=True)`, the existing `legal_provisions_v1` collection was deleted *before* generating embeddings and populating the new collection. If embedding failed halfway (e.g. `ModelNotReadyError`, memory error, or unhandled exception), the system was left with zero collections, causing subsequent queries to fail catastrophically.

#### Corrective Implementation
- Implemented blue-green staging in `backend/app/legal/vector_store.py`:
  1. Generate unique staging name: `staging_<uuid4>_legal_provisions_v1`.
  2. Embed and insert documents into the staging collection.
  3. Validate staging collection count ($== 8$) and manifest completeness.
  4. Only after staging validation succeeds, clear and populate `legal_provisions_v1` atomically.
  5. Delete the temporary staging collection.
  6. If any failure occurs during staging, the active collection `legal_provisions_v1` remains completely untouched, and the staging collection is cleaned up in a `finally` block.
- Tested with failure injection: Simulating an embedding exception during re-indexing verifies that the existing active collection retains all 8 documents and valid manifest.

---

### 2.4 Embedding Manifest Completeness & Revision / Hash Verification

#### Corrective Implementation
- Extended `LegalIndexManifest` in `backend/app/legal/models.py`:
  - `embedding_model_revision: Optional[str] = None`
  - `model_artifact_hash: Optional[str] = None`
- Enhanced `LegalVectorStore.validate_manifest()` in `backend/app/legal/vector_store.py`:
  - Validates `expected_model_revision`: If specified and differs from `manifest.embedding_model_revision`, raises `IncompatibleIndexModelError`.
  - Validates `expected_artifact_hash`: If specified and differs from `manifest.model_artifact_hash`, raises `IncompatibleIndexModelError`.
  - Explicit `None` represents missing optional hashes without artificial fabrication.

---

### 2.5 Strict Manifest Error Hierarchy

#### Corrective Implementation
Defined typed exception hierarchy in `backend/app/legal/vector_store.py`:
```
LegalIndexError (Base)
├── LegalIndexNotBuiltError
├── ManifestAbsentError
├── ManifestMalformedError
└── IncompatibleIndexModelError
```
- `LegalVectorStore.get_manifest()`:
  - If collection does not exist $\to$ raises `LegalIndexNotBuiltError`.
  - If collection exists but metadata lacks `manifest_json` $\to$ raises `ManifestAbsentError`.
  - If `manifest_json` is corrupted or invalid JSON $\to$ raises `ManifestMalformedError`.
- `LegalRetrievalService.retrieve()`:
  - Explicitly catches `(LegalIndexError, ModelNotReadyError)` at the service boundary.
  - Transparently transitions to degraded lexical mode, recording the exception type and detail in `resp.provenance["degraded_reasons"]`.

---

### 2.6 True Cosine Similarity Semantics

#### Demonstrated Vulnerability
ChromaDB uses HNSW with `space="cosine"`, returning cosine distance:
$$D = 1 - \cos(\theta)$$
Previous code normalized distance with $S = 1.0 - D/2$, which compressed the dynamic range and did not correspond to true mathematical cosine similarity.

#### Corrective Implementation
- Converted distance directly to true cosine similarity:
  $$S = \max(-1.0, \min(1.0, \text{round}(1.0 - D, 6)))$$
- Range: $[-1.0, 1.0]$.
- Preserves exact distance-based ranking order: smaller distance $D$ strictly produces higher similarity score $S$.

---

## 3. Test Suite Verification

### 3.1 Milestone Test Suite (`backend/tests/test_legal_hybrid.py`)
All 30 tests passed in 12.92 seconds:

| Category | Test Case | Status |
| :--- | :--- | :--- |
| **Indexing & Isolation** | `test_global_collection_isolation` | PASSED |
| | `test_idempotent_indexing` | PASSED |
| | `test_manifest_metadata_completeness` | PASSED |
| | `test_dimension_mismatch_rejection` | PASSED |
| | `test_model_name_mismatch_rejection` | PASSED |
| | `test_corpus_hash_mismatch_rejection` | PASSED |
| **Semantic Mechanics** | `test_semantic_search_returns_bounded_ranked_candidates` | PASSED |
| | `test_uninitialized_index_raises_clean_error` | PASSED |
| **Reciprocal Rank Fusion**| `test_rrf_scoring_and_candidate_merging` | PASSED |
| | `test_rrf_deterministic_tie_breaking` | PASSED |
| | `test_closed_set_legal_id_validation` | PASSED |
| **Cross-Encoder Reranking** | `test_reranking_assigns_distinct_reranker_scores` | PASSED |
| **Degraded Modes** | `test_unready_embedding_model_degrades_gracefully` | PASSED |
| | `test_unready_reranker_preserves_rrf_order_without_failing` | PASSED |
| **Citation Separation** | `test_exact_matches_remain_outside_rrf_and_reranking` | PASSED |
| **Reranker Output Integrity** | `test_short_score_list_degrades_gracefully` | PASSED |
| | `test_extra_score_list_degrades_gracefully` | PASSED |
| | `test_nan_scores_degrades_gracefully` | PASSED |
| | `test_inf_scores_degrades_gracefully` | PASSED |
| | `test_reranker_rank_and_fused_rank_preservation` | PASSED |
| **Single-Channel RRF** | `test_single_channel_lexical_only_scoring` | PASSED |
| | `test_single_channel_semantic_only_scoring` | PASSED |
| **Safe Index Replacement** | `test_failed_index_replacement_preserves_old_collection` | PASSED |
| | `test_staging_collection_cleaned_up_on_failure` | PASSED |
| **Manifest Completeness** | `test_manifest_revision_validation` | PASSED |
| | `test_manifest_artifact_hash_validation` | PASSED |
| | `test_manifest_absent_error_on_missing_metadata` | PASSED |
| | `test_manifest_malformed_error_on_corrupt_json` | PASSED |
| | `test_service_degrades_gracefully_on_manifest_error` | PASSED |
| **Cosine Similarity** | `test_cosine_similarity_distance_conversion` | PASSED |

### 3.2 Regression Suites
All existing suites passed without regressions:
- `backend/tests/test_legal_retrieval.py`: 26 passed
- `backend/tests/test_legal_corpus.py`: 19 passed
- `backend/tests/test_retrieval_lexical.py`: 11 passed
- `backend/tests/test_retrieval_fusion.py`: 7 passed
- `backend/tests/test_database.py -k "TestLegalKB"`: 4 passed
- **Total Suite Passing Count:** 97 tests

---

## 4. Preservation of System Boundaries

1. **Per-Case Database Integrity**:
   - `data/cases/CASE-3E876C3B/case.db` verified unchanged: LastWriteTime = `14-11-2026 04:06:27`, size = `413,696` bytes.
2. **Per-Case Chroma Integrity**:
   - `data/cases/CASE-3E876C3B/chroma/` verified unchanged: LastWriteTime = `12-11-2026 22:38:26`.
3. **No Unapproved Package or Model Downloads**:
   - Zero HTTP requests issued; hermetic offline test doubles used for embedding and cross-encoder testing.
4. **Git Baseline Integrity**:
   - Working tree clean of accidental commits; target changes isolated to B4.3.4 modules.
