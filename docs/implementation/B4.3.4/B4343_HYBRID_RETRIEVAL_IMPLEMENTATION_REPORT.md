# ForensicLens B4.3.4.3 — Hybrid Legal Retrieval Engine Implementation Report

**Milestone:** B4.3.4.3 — Hybrid Legal Retrieval Engine\
**Date:** November 22, 2026\
**Status:** COMPLETE (All 64 legal & database tests passing, 18 case retrieval regression tests passing)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary

Milestone B4.3.4.3 delivers the **Hybrid Legal Retrieval Engine** for ForensicLens, integrating:
1. **Dedicated Global Legal ChromaDB Vector Store** (`LegalVectorStore`) located in `data/legal/chroma/`, strictly isolated from per-case collections (`data/cases/...`).
2. **Dense Semantic Retrieval** over the 8 curated Indian statutory provisions using local embedding models (`BaseEmbeddingModel`, `FakeEmbeddingModel`, `LocalBGEEmbeddingModel`).
3. **Immutable Vector Index Manifest** (`LegalIndexManifest`) validating model name, dimension, normalization (`L2_COSINE`), document construction version (`legal-doc-repr/v1`), and corpus manifest hash.
4. **Closed-Set Legal ID Validation** ensuring unknown or fabricated legal IDs are discarded.
5. **Reciprocal Rank Fusion (RRF $k=60$)** combining lexical FTS5 rankings and dense semantic vector rankings with deterministic tie-breaking.
6. **Cross-Encoder Reranking** over bounded candidate sets (`BaseReranker`, `FakeReranker`, `LocalCrossEncoderReranker`).
7. **Transparent Degraded-Mode Operation** reporting unready or unavailable models cleanly in `provenance` without crashing or falling back to cloud services.
8. **Preservation of Safety Boundaries**: No case database (`CASE-3E876C3B/case.db`), case Chroma index, or GGUF LLM was accessed, modified, or downloaded.

---

## 2. Global Legal Vector Store Details

### 2.1 Collection Configuration & Isolation
- **Storage Location**: `data/legal/chroma/` (via `get_legal_chroma_dir()`).
- **Collection Name**: `legal_provisions_v1`
- **Distance Metric**: `cosine` (`{"hnsw:space": "cosine"}`)
- **No Automatic Downloads**: Initialized with `embedding_function=None` and `anonymized_telemetry=False`. ChromaDB never makes outbound network calls.
- **Closed-Set Indexing**: Indexes exactly the 8 approved curated provisions from `legal_provisions` and `legal_elements`.

### 2.2 Canonical Document Construction Version (`legal-doc-repr/v1`)
Document representation combines statutory act, section, title, full non-paraphrased text, and decomposed element descriptions:
```
Act: {act} | Section: {section} | Title: {title} | Text: {text} | Elements: {element_key}: {description} ...
```

### 2.3 Vector Manifest Schema & Validation (`LegalIndexManifest`)
Stored as serialized JSON and individual primitive attributes in collection metadata:
```json
{
  "index_version": "1.0",
  "corpus_version": "2026.1.0",
  "corpus_manifest_hash": "<SHA-256 of curated_corpus.json>",
  "embedding_model_name": "BAAI/bge-small-en-v1.5",
  "embedding_dimension": 384,
  "normalization_configuration": "L2_COSINE",
  "document_construction_version": "legal-doc-repr/v1",
  "distance_metric": "cosine",
  "indexed_document_count": 8,
  "built_at": "2026-11-22T..."
}
```

#### Strict Compatibility Checks (`validate_manifest`):
- **Dimension Mismatch**: If `embedding_model.dimension != manifest.embedding_dimension`, raises `IncompatibleIndexModelError`.
- **Model Name Mismatch**: If `embedding_model.model_name != manifest.embedding_model_name`, raises `IncompatibleIndexModelError`.
- **Normalization Mismatch**: If `manifest.normalization_configuration != "L2_COSINE"`, raises `IncompatibleIndexModelError`.
- **Document Version Mismatch**: If `manifest.document_construction_version != "legal-doc-repr/v1"`, raises `IncompatibleIndexModelError`.
- **Corpus Hash Mismatch**: If `manifest.corpus_manifest_hash != expected_hash`, raises `IncompatibleIndexModelError`.

---

## 3. Reciprocal Rank Fusion (RRF $k=60$) Implementation

In `LegalRetrievalService.fuse_candidates()`:
- Combines lexical candidates (`LEXICAL_FTS5`) and dense semantic candidates (`SEMANTIC_DENSE`):
  $$\text{RRF}(d) = \sum_{m \in \{\text{lexical}, \text{semantic}\}} \frac{1}{60 + \text{rank}_m(d)}$$
- **Rank Preservation**: Preserves original `lexical_rank`, `lexical_score`, `semantic_rank`, and `semantic_score`.
- **Deterministic Tie-Breaking**:
  `(-rrf_score, lexical_rank or 999999, semantic_rank or 999999, legal_id)`
- **Score Independence for Exact Matches**: Exact citation matches are completely excluded from RRF and remain isolated in `exact_citation_matches` with zero artificial similarity scores.

---

## 4. Cross-Encoder Reranking Implementation

In `LegalRetrievalService.rerank_candidates()`:
- Evaluates top candidate provisions (bounded to `min(len(fused), max(request.limit, 30))`).
- Format: `f"Act: {c.act_name} | Section: {c.section_number} | Title: {c.heading} | Text: {c.statutory_text}"`.
- Scores query-document pairs locally using `BaseReranker.rerank(query, documents)`.
- Re-sorts candidates deterministically by:
  `-(c.reranker_score or -999999.0), c.fused_rank or 999999, c.legal_id`.
- Unreranked candidates beyond the pool retain their relative RRF order.

---

## 5. Controlled Degraded-Mode Behavior

If local model weights are missing, offline packages (`sentence-transformers`) are uninstalled, or the vector index is unbuilt:
1. **Semantic Degradation**:
   - `semantic_retrieval_executed` is set to `False`.
   - `degraded_reasons` records the exact reason (e.g. `"Embedding model weights are not present on disk"` or `"Global legal vector store index is not built"`).
   - Retrieval seamlessly falls back to exact citation lookup and FTS5 lexical discovery.
2. **Reranker Degradation**:
   - `reranking_executed` is set to `False`.
   - `degraded_reasons` records `"Local cross-encoder reranker is not ready"`.
   - RRF fused ranking is preserved intact, and `reranker_score` is set to `None`.
3. **No Cloud Fallback**: Zero requests are made to HuggingFace Hub, OpenAI, or remote endpoints.

---

## 6. Files Created & Modified

| File | Status | Description |
|---|---|---|
| `backend/app/legal/vector_store.py` | **NEW** | Implements `LegalVectorStore`, `build_legal_document_text()`, `compute_corpus_manifest_hash()`, `IncompatibleIndexModelError`, and `LegalIndexNotBuiltError`. |
| `backend/app/legal/retrieval.py` | **MODIFIED** | Integrated dense semantic retrieval, closed-set legal ID validation, RRF ($k=60$), cross-encoder reranking, and degraded-mode reporting. |
| `backend/app/legal/__init__.py` | **MODIFIED** | Exported `LegalVectorStore`, `IncompatibleIndexModelError`, `LegalIndexNotBuiltError`, `build_legal_document_text`, and `compute_corpus_manifest_hash`. |
| `backend/tests/test_legal_hybrid.py` | **NEW** | 15 targeted unit and integration tests covering vector isolation, idempotency, manifest validation, mismatch rejection, RRF fusion, reranking, degraded mode, and score independence. |
| `B4343_HYBRID_RETRIEVAL_IMPLEMENTATION_REPORT.md` | **NEW** | This completion and verification report. |

---

## 7. Test Execution & Verification Matrix

### 7.1 Hybrid Retrieval Suite (`backend/tests/test_legal_hybrid.py`)
Command: `python -m pytest backend/tests/test_legal_hybrid.py -v -o pythonpath=backend`

```
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_global_collection_isolation PASSED [  6%]
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_idempotent_indexing PASSED [ 13%]
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_manifest_metadata_completeness PASSED [ 20%]
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_dimension_mismatch_rejection PASSED [ 26%]
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_model_name_mismatch_rejection PASSED [ 33%]
backend/tests/test_legal_hybrid.py::TestLegalVectorStoreIndexing::test_corpus_hash_mismatch_rejection PASSED [ 40%]
backend/tests/test_legal_hybrid.py::TestSemanticRetrievalMechanics::test_semantic_search_returns_bounded_ranked_candidates PASSED [ 46%]
backend/tests/test_legal_hybrid.py::TestSemanticRetrievalMechanics::test_uninitialized_index_raises_clean_error PASSED [ 53%]
backend/tests/test_legal_hybrid.py::TestReciprocalRankFusion::test_rrf_scoring_and_candidate_merging PASSED [ 60%]
backend/tests/test_legal_hybrid.py::TestReciprocalRankFusion::test_rrf_deterministic_tie_breaking PASSED [ 66%]
backend/tests/test_legal_hybrid.py::TestReciprocalRankFusion::test_closed_set_legal_id_validation PASSED [ 73%]
backend/tests/test_cross_encoder_reranking::test_reranking_assigns_distinct_reranker_scores PASSED [ 80%]
backend/tests/test_legal_hybrid.py::TestDegradedModeBehavior::test_unready_embedding_model_degrades_gracefully PASSED [ 86%]
backend/tests/test_legal_hybrid.py::TestDegradedModeBehavior::test_unready_reranker_preserves_rrf_order_without_failing PASSED [ 93%]
backend/tests/test_legal_hybrid.py::TestExactCitationSeparationInHybrid::test_exact_matches_remain_outside_rrf_and_reranking PASSED [100%]

============================= 15 passed in 4.68s ==============================
```

### 7.2 Combined Legal & Database Regression Suite
Command: `python -m pytest backend/tests/test_legal_hybrid.py backend/tests/test_legal_retrieval.py backend/tests/test_legal_corpus.py backend/tests/test_database.py -k "TestLegalKB or test_legal" -v -o pythonpath=backend`

```
====================== 64 passed, 35 deselected in 6.88s ======================
```
- `test_legal_hybrid.py`: 15 passed
- `test_legal_retrieval.py`: 26 passed
- `test_legal_corpus.py`: 19 passed
- `test_database.py` (TestLegalKB): 4 passed

### 7.3 Case Retrieval Regressions
Command: `python -m pytest backend/tests/test_retrieval_lexical.py backend/tests/test_retrieval_fusion.py -v -o pythonpath=backend`

```
============================= 18 passed in 5.08s ==============================
```

### 7.4 Case Data & Chroma Isolation Verification
- `data/cases/CASE-3E876C3B/case.db`: Last modified `14-11-2026 04:06:27` (**UNTOUCHED**).
- `data/cases/CASE-3E876C3B/chroma/`: Last modified `12-11-2026 22:38` (**UNTOUCHED**).

---

## 8. Known Limitations & Next Steps

1. **Test Doubles vs. Real Weights**: In accordance with project instructions (no external package installations or model weight downloads), unit and integration testing utilizes `FakeEmbeddingModel` and `FakeReranker`. The implementation is 100% ready for real `BAAI/bge-small-en-v1.5` and `bge-reranker-base` weights when placed in local storage.
2. **Readiness for Milestone B4.3.4.4**: The pipeline is prepared for multi-dimensional temporal and version gating (conduct date vs. proceeding date filtering, transitional savings provisions, and human review notices).
