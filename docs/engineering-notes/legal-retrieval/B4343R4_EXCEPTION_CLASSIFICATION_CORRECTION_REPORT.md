# ForensicLens B4.3.4.3-R4 — Chroma Exception Classification Correction Report

**Milestone:** B4.3.4.3-R4 Exception Classification Correction\
**Date:** November 22, 2026\
**Status:** COMPLETE (53/53 hybrid tests passing, 67/67 regression tests passing, 120 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary & Defect Remediation

This targeted correction resolves three exception classification defects in `backend/app/legal/vector_store.py` identified during source code review:

### Problem 1: Misclassification of Storage/Client Failures in `get_active_collection_name()`
- **Defect:** When `client.get_collection()` failed followed by `client.list_collections()` failing, the previous code caught `Exception` during `list_collections()`, set `existing_names = None`, and executed `if existing_names is None or coll_name not in existing_names: raise ActiveIndexCollectionMissingError(...)`. This converted genuine Chroma storage, SQLite lock, or client failures into a missing-collection error.
- **Correction:**
  1. Inspected installed ChromaDB version: `chromadb 1.5.9`. Established that missing collection lookup raises `chromadb.errors.NotFoundError` (`code() == 404`).
  2. Implemented `is_chroma_not_found_error()` helper.
  3. If `get_collection()` raises a non-not-found error (e.g., `sqlite3.OperationalError`, `chromadb.errors.InternalError`), it is propagated immediately without calling `list_collections()`.
  4. If `get_collection()` raises `NotFoundError`, `client.list_collections()` is evaluated without exception suppression; if `list_collections()` fails with a storage error, that storage error propagates directly rather than becoming `ActiveIndexCollectionMissingError`.

### Problem 2: Indiscriminate Exception Conversion in `_get_collection()`
- **Defect:** In `_get_collection()`, any exception raised by `client.get_collection(active_name)` while a pointer file existed was converted unconditionally into `ActiveIndexCollectionMissingError`, suppressing storage and client failures.
- **Correction:**Non-not-found Chroma errors (such as `InternalError`, `sqlite3.OperationalError`, or disk I/O errors) are preserved and propagated directly. `ActiveIndexCollectionMissingError` is only raised if `is_chroma_not_found_error(e)` is True.

### Problem 3: Indiscriminate Suppression to `None` in Legacy Fallback
- **Defect:** In the pointer-absent legacy fallback branch, `client.get_collection(self.DEFAULT_COLLECTION_NAME)` caught `Exception` and unconditionally returned `None`. A storage/client failure was therefore silently swallowed and reported as an absent collection.
- **Correction:**`None` is returned **only upon confirmed absence** (`is_chroma_not_found_error(e)` is True). Storage and client failures propagate immediately.

---

## 2. ChromaDB Version & Exception Analysis

Environment inspection confirmed:
- **Installed Version:** `chromadb 1.5.9`
- **Collection Not Found Exception:** `chromadb.errors.NotFoundError` (MRO: `NotFoundError` $\to$ `ChromaError` $\to$ `Exception` $\to$ `BaseException`)
- **Properties:** `code() == 404`, `name() == "NotFoundError"`, message: `Collection [<name>] does not exist`
- **Internal / Storage Errors:** `chromadb.errors.InternalError`, `sqlite3.OperationalError`, `sqlite3.DatabaseError`

### Helper Implementation: `is_chroma_not_found_error`
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L88-L102):
```python
def is_chroma_not_found_error(err: BaseException) -> bool:
    """
    Positively establish whether an exception indicates that a Chroma collection was not found.

    In ChromaDB 1.5.9+, collection lookup failure raises chromadb.errors.NotFoundError.
    Also recognizes ChromaError or ValueError whose message explicitly states
    that the collection does not exist.
    """
    if isinstance(err, getattr(chromadb.errors, "NotFoundError", ())):
        return True
    if isinstance(err, (chromadb.errors.ChromaError, ValueError)):
        msg = str(err).lower()
        if "does not exist" in msg or "not found" in msg:
            return True
    return False
```

---

## 3. Corrected Methods

### 3.1 `LegalVectorStore.get_active_collection_name()`
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L209-L260):
```python
pointer_path = self.get_active_pointer_path()
if not pointer_path.exists():
    # Legacy fallback: ONLY when the pointer file genuinely does not exist.
    client = self._get_client()
    try:
        client.get_collection(self.DEFAULT_COLLECTION_NAME, embedding_function=None)
        return self.DEFAULT_COLLECTION_NAME
    except Exception as e:
        if is_chroma_not_found_error(e):
            # Confirmed absence of legacy collection
            return None
        # Non-not-found Chroma storage/client errors must propagate
        raise

# Pointer file exists: strict validation, NEVER fall back to legacy collection
...
coll_name = coll_name.strip()
client = self._get_client()

# Check if the referenced collection exists in ChromaDB
try:
    client.get_collection(coll_name, embedding_function=None)
    return coll_name
except Exception as e:
    # Propagate unrelated Chroma storage/client errors without reclassification
    if not is_chroma_not_found_error(e):
        raise

    # Positively establish absence via list_collections()
    # If list_collections() fails, Chroma has a storage/client failure -> propagate
    existing_names = [c.name for c in client.list_collections()]
    if coll_name not in existing_names:
        raise ActiveIndexCollectionMissingError(
            f"Active index pointer references collection '{coll_name}', but it does not exist in ChromaDB at {self._chroma_dir}."
        ) from e
    # If coll_name is in existing_names, get_collection failed unexpectedly
    raise
```

### 3.2 `LegalVectorStore._get_collection()`
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L345-L365):
```python
client = self._get_client()
if active_name is not None:
    try:
        self._collection = client.get_collection(active_name, embedding_function=None)
        return self._collection
    except Exception as e:
        if is_chroma_not_found_error(e):
            pointer_path = self.get_active_pointer_path()
            if pointer_path.exists():
                raise ActiveIndexCollectionMissingError(
                    f"Active collection '{active_name}' does not exist in {self._chroma_dir}"
                ) from e
            raise LegalIndexNotBuiltError(
                f"Active collection '{active_name}' does not exist in {self._chroma_dir}"
            ) from e
        # Preserve non-not-found Chroma storage/client errors without reclassification
        raise
```

---

## 4. Test Suite Implementation

Added `TestChromaExceptionClassification` in [backend/tests/test_legal_hybrid.py](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py#L1370-L1545) with 7 targeted regression tests:

| # | Test Case | Target Scenario | Result |
|---|---|---|---|
| 1 | `test_helper_is_chroma_not_found_error_classification` | Confirms `is_chroma_not_found_error` identifies `NotFoundError` / `ValueError` with "does not exist", and rejects `InternalError`, `sqlite3.OperationalError`, `RuntimeError`, `PermissionError` | PASSED |
| 2 | `test_pointer_exists_storage_failure_on_get_collection_propagates` | Storage failure (`sqlite3.OperationalError`) during `get_collection()` propagates without reclassification to `ActiveIndexCollectionMissingError` | PASSED |
| 3 | `test_pointer_exists_get_and_list_failure_propagates_storage_error` | `get_collection()` raising `NotFoundError` followed by `list_collections()` raising `sqlite3.OperationalError` propagates the storage error, never converting to `ActiveIndexCollectionMissingError` | PASSED |
| 4 | `test_get_collection_preserves_non_not_found_chroma_errors` | In `_get_collection()`, `ce.InternalError` on valid pointed collection propagates without conversion to `ActiveIndexCollectionMissingError` | PASSED |
| 5 | `test_pointer_absent_legacy_fallback_propagates_storage_failures` | Pointer absent + `sqlite3.OperationalError` during legacy probe propagates error instead of returning `None` | PASSED |
| 6 | `test_pointer_absent_confirmed_absence_returns_none` | Pointer absent + confirmed absence (`NotFoundError`) returns `None` and raises `LegalIndexNotBuiltError` on `_get_collection()` | PASSED |
| 7 | `test_pointer_exists_confirmed_missing_collection_raises_active_index_collection_missing_error` | Pointer present referencing non-existent collection with successful `list_collections()` verification raises `ActiveIndexCollectionMissingError` | PASSED |

---

## 5. Verification Results

Full regression run across all legal retrieval test suites:

```powershell
python -m pytest backend/tests/test_legal_hybrid.py backend/tests/test_legal_retrieval.py backend/tests/test_legal_corpus.py backend/tests/test_retrieval_lexical.py backend/tests/test_retrieval_fusion.py -v -o pythonpath=backend; python -m pytest backend/tests/test_database.py -k "TestLegalKB" -v -o pythonpath=backend
```

### Exact Results
- `backend/tests/test_legal_hybrid.py`: **53 passed** (including all 8 strict pointer tests + 7 exception classification tests)
- `backend/tests/test_legal_retrieval.py`: **26 passed**
- `backend/tests/test_legal_corpus.py`: **19 passed**
- `backend/tests/test_retrieval_lexical.py`: **11 passed**
- `backend/tests/test_retrieval_fusion.py`: **7 passed**
- `backend/tests/test_database.py` (`TestLegalKB`): **4 passed**
- **Total:** **120 / 120 passed (100% pass rate, 0 failures, 0 regressions)**

---

## 6. Files Changed

1. [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py):
   - Added `is_chroma_not_found_error()` helper.
   - Corrected `get_active_collection_name()` to propagate non-not-found errors and unsuppressed `list_collections()` failures.
   - Corrected `_get_collection()` to preserve non-not-found Chroma storage/client errors.
   - Corrected legacy fallback to return `None` only upon confirmed absence.
2. [backend/app/legal/__init__.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/__init__.py):
   - Exported `is_chroma_not_found_error` in package interface and `__all__`.
3. [backend/tests/test_legal_hybrid.py](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py):
   - Added `TestChromaExceptionClassification` suite with 7 targeted regression tests.
4. [B4343R4_EXCEPTION_CLASSIFICATION_CORRECTION_REPORT.md](file:///d:/5th%20sem/forensiclens/B4343R4_EXCEPTION_CLASSIFICATION_CORRECTION_REPORT.md):
   - Deliverable report documenting defect analysis, Chroma version inspection, implementation, test cases, and verification results.

---

## 7. Storage & Safety Invariants

- Case database `data/cases/CASE-3E876C3B/case.db`: **413,696 bytes**, unmodified (`LastWriteTime: 14-11-2026 04:06:27`).
- Case Chroma store `data/cases/CASE-3E876C3B/chroma/`: unmodified (`LastWriteTime: 12-11-2026 22:38:26`).
- Offline enforcement: zero cloud dependencies, model downloads, or external network calls.
- Git working tree: zero staged or committed files.
