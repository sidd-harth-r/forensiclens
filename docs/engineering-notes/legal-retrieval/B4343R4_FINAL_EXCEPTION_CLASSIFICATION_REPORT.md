# ForensicLens B4.3.4.3-R4 — Final Strict Chroma Not-Found Classification Report

**Milestone:** B4.3.4.3-R4 Final Exception Classification Correction\
**Date:** November 22, 2026\
**Status:** COMPLETE (53/53 hybrid tests passing, 67/67 regression tests passing, 120 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Root Cause Analysis

Prior to this final correction, the helper `is_chroma_not_found_error()` in `backend/app/legal/vector_store.py` performed generic message-based matching:

```python
# PREVIOUS IMPLEMENTATION (REPLACED)
def is_chroma_not_found_error(err: BaseException) -> bool:
    if isinstance(err, getattr(chromadb.errors, "NotFoundError", ())):
        return True
    if isinstance(err, (chromadb.errors.ChromaError, ValueError)):
        msg = str(err).lower()
        if "does not exist" in msg or "not found" in msg:
            return True
    return False
```

### Defects with Generic Matching
1. **Unrelated `ValueError` Exceptions**: Application-level or validation `ValueError` exceptions containing substring phrases like `"collection does not exist"` or `"resource not found"` were falsely matched as missing Chroma collections.
2. **Generic `chromadb.errors.ChromaError` Exceptions**: Arbitrary Chroma errors (e.g., internal errors or general errors mentioning `"not found"`) were falsely classified as not-found errors rather than storage/client failures.
3. **Environment Reality**: The project uses **ChromaDB 1.5.9**, where collection lookup absence strictly and authoritatively raises `chromadb.errors.NotFoundError` (`code() == 404`, `name() == "NotFoundError"`).

---

## 2. Exact Implementation Change

In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L86-L95), `is_chroma_not_found_error()` was strictly scoped to the authoritative `chromadb.errors.NotFoundError` type:

```python
def is_chroma_not_found_error(err: BaseException) -> bool:
    """
    Positively establish whether an exception indicates that a Chroma collection was not found.

    In ChromaDB 1.5.9+, collection lookup failure strictly raises chromadb.errors.NotFoundError.
    Generic substring matching against arbitrary ValueError or ChromaError exceptions is
    rejected to prevent false-positive missing collection classification.
    """
    return isinstance(err, getattr(chromadb.errors, "NotFoundError", ()))
```

### Preserved Subsystem Behaviors
- **`get_active_collection_name()`**:
  - Pointer-absent legacy fallback returns `None` strictly upon confirmed `NotFoundError`; storage/client failures propagate.
  - Pointer-present resolution verifies collection existence via `get_collection()`. Non-not-found errors propagate immediately. Positive absence raises `ActiveIndexCollectionMissingError` only when confirmed via `list_collections()`.
- **`_get_collection()`**:
  - Unrelated Chroma storage/client errors propagate without conversion to `ActiveIndexCollectionMissingError`.
- **Atomic Activation & Rollback**:
  - Post-activation checks and failure rollbacks function unchanged.
- **Restart Recovery**:
  - Re-instantiated `LegalVectorStore` instances detect valid or missing collections strictly.

---

## 3. Tests Added and Retained

### 3.1 Strict Classification Unit Tests (Added Negative & Positive Tests)
In [backend/tests/test_legal_hybrid.py](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py#L1394-L1412), `test_helper_is_chroma_not_found_error_classification` strictly verifies:
- `chromadb.errors.NotFoundError("Collection [test] does not exist")` $\to$ **`True`** (Authoritative signal)
- `ValueError("collection does not exist")` $\to$ **`False`** (Unrelated ValueError rejected)
- `ValueError("resource not found")` $\to$ **`False`** (Unrelated ValueError rejected)
- `chromadb.errors.ChromaError("collection does not exist")` $\to$ **`False`** (Generic ChromaError rejected)
- `chromadb.errors.ChromaError("Collection not found")` $\to$ **`False`** (Generic ChromaError rejected)
- `chromadb.errors.InternalError("Database disk image is malformed")` $\to$ **`False`** (Storage error rejected)
- `sqlite3.OperationalError("database is locked")` $\to$ **`False`** (Storage error rejected)
- `RuntimeError("Storage disk I/O failure")` $\to$ **`False`** (Storage error rejected)
- `PermissionError("Access denied")` $\to$ **`False`** (OS error rejected)

### 3.2 Retained Regression Test Suites
All existing error-path and lifecycle tests were retained and rerun:
1. `test_pointer_exists_storage_failure_on_get_collection_propagates`: Storage failure propagates without reclassification.
2. `test_pointer_exists_get_and_list_failure_propagates_storage_error`: Dual failure on `get_collection()` and `list_collections()` propagates storage error.
3. `test_get_collection_preserves_non_not_found_chroma_errors`: Non-not-found `InternalError` preserved in `_get_collection()`.
4. `test_pointer_absent_legacy_fallback_propagates_storage_failures`: Storage failure during legacy probe propagates.
5. `test_pointer_absent_confirmed_absence_returns_none`: Confirmed absence returns `None`.
6. `test_pointer_exists_confirmed_missing_collection_raises_active_index_collection_missing_error`: Confirmed missing collection raises typed error.
7. `TestStrictDurablePointerResolution` (8 tests): Absent/present pointer, malformed JSON, unreadable file, missing collection name, restarted instance.
8. `TestSafeVectorIndexReplacement` (10 tests): Staging, atomic swap, post-swap rollback, consecutive failure resilience, restart recovery.
9. Full legal corpus, retrieval service, FTS5 lexical, and RRF fusion suites.

---

## 4. Exact Verification Test Results

### Command 1: Targeted Legal Hybrid & Retrieval Suites
```powershell
python -m pytest backend/tests/test_legal_hybrid.py backend/tests/test_legal_retrieval.py backend/tests/test_legal_corpus.py backend/tests/test_retrieval_lexical.py backend/tests/test_retrieval_fusion.py -v -o pythonpath=backend
```
- **Execution Time:** 19.26 seconds
- **Result:** **116 passed / 116 total** (0 failures, 0 errors)
  - `backend/tests/test_legal_hybrid.py`: **53 passed**
  - `backend/tests/test_legal_retrieval.py`: **26 passed**
  - `backend/tests/test_legal_corpus.py`: **19 passed**
  - `backend/tests/test_retrieval_lexical.py`: **11 passed**
  - `backend/tests/test_retrieval_fusion.py`: **7 passed**

### Command 2: Database Schema & KB Constraints
```powershell
python -m pytest backend/tests/test_database.py -k "TestLegalKB" -v -o pythonpath=backend
```
- **Execution Time:** 1.43 seconds
- **Result:** **4 passed / 4 selected** (35 deselected, 0 failures, 0 errors)

**Cumulative Total:** **120 passed / 120 tests (100% pass rate)**

---

## 5. Files Changed

1. [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py):
   - Scoped `is_chroma_not_found_error()` strictly to `chromadb.errors.NotFoundError`.
   - Removed generic string matching on `ValueError` and `ChromaError`.
2. [backend/tests/test_legal_hybrid.py](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py):
   - Updated `test_helper_is_chroma_not_found_error_classification` with negative test assertions for `ValueError` and generic `ChromaError`.
3. [B4343R4_FINAL_EXCEPTION_CLASSIFICATION_REPORT.md](file:///d:/5th%20sem/forensiclens/B4343R4_FINAL_EXCEPTION_CLASSIFICATION_REPORT.md):
   - Deliverable report documenting root cause, changes, test counts, and invariant verifications.

---

## 6. Safety & Scope Confirmations

- **Corpus & Ranking:** Statutory corpus content, text representations, BM25 FTS5 indices, embeddings, and RRF/reranker logic are completely unmodified.
- **Case Databases & Chroma:**
  - `data/cases/CASE-3E876C3B/case.db`: **413,696 bytes**, unmodified (`LastWriteTime: 14-11-2026 04:06:27`).
  - `data/cases/CASE-3E876C3B/chroma/`: unmodified (`LastWriteTime: 12-11-2026 22:38:26`).
- **Git State:** Zero files staged, committed, or pushed. No git stash, reset, or working tree normalization was performed.
- **Offline Integrity:** Zero model downloads, zero package installations, zero cloud inference dependencies.

---

## 7. Completion Criterion & Next Steps

This concludes the pointer-hardening corrections for Milestone **B4.3.4.3**. The hybrid legal retrieval foundation is robust, deterministically tested, and ready for final review.

**Next Milestone:** **B4.3.4.4 — Temporal and Version Gating**, followed by legal backend API and frontend integration.
