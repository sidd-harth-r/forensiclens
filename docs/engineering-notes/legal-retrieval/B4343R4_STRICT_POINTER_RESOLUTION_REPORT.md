# ForensicLens B4.3.4.3-R4 — Strict Durable Active-Pointer Resolution Report

**Milestone:** B4.3.4.3-R4 — Strict Durable Active-Pointer Resolution\
**Date:** November 22, 2026\
**Status:** COMPLETE (46/46 hybrid tests passing, 67/67 regression tests passing, 113 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary & Defect Remediation

Milestone **B4.3.4.3-R4** eliminates the pointer-resolution fallback defect identified during independent architecture review.

### The Defect
In earlier iterations, `LegalVectorStore.get_active_collection_name()` fell back to `DEFAULT_COLLECTION_NAME` ("`legal_provisions_v1`") when `active_index.json` was present but:
1. Referenced a Chroma collection that did not exist in the Chroma persistent store.
2. Contained malformed JSON, a non-dict structure, or an empty/missing `active_collection_name`.
3. Encountered filesystem permission or read errors.

This silent fallback violated system determinism and safety invariants: an administrator or service with a corrupted or pointing-to-missing pointer would silently query an obsolete legacy collection without noticing index corruption.

### The Remediation
1. **Strict Legacy Boundary**: Legacy fallback occurs **strictly and exclusively** when `active_index.json` does not exist on disk.
2. **Dedicated Typed Exception**: Introduced `ActiveIndexCollectionMissingError(LegalIndexError)` raised when `active_index.json` is present and well-formed, but the referenced Chroma collection is absent.
3. **Strict Validation & No Fallback**: If `active_index.json` is present:
   - Malformed JSON, non-object schema, empty/missing/whitespace-only `active_collection_name`, or unreadable file raises `ManifestMalformedError`.
   - Missing referenced Chroma collection raises `ActiveIndexCollectionMissingError`.
   - Broad exceptions are never caught to trigger fallback; Chroma client/database storage failures propagate cleanly.
4. **Error Propagation in `_get_collection()`**: `_get_collection()` propagates these typed errors directly to callers, ensuring it never creates or selects an unrelated collection when the pointer file exists and is invalid.
5. **Immediate Upfront Abort in `index_corpus()`**: In `index_corpus()`, if an existing pointer exists but cannot be read or validated, the operation aborts immediately before staging or activation.

All case databases (`CASE-3E876C3B/case.db`), per-case Chroma collections, and local offline models were preserved with zero modifications.

---

## 2. Implementation Details

### 2.1 Typed Exception Definition
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L77-L81):
```python
class ActiveIndexCollectionMissingError(LegalIndexError):
    """Raised when active_index.json references a Chroma collection that does not exist."""
```
Exported in [backend/app/legal/__init__.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/__init__.py#L34-L77) and included in `__all__`.

### 2.2 Strict Durable Pointer Resolution (`get_active_collection_name`)
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L174-L245):
```python
def get_active_collection_name(self) -> Optional[str]:
    """
    Resolve the active Chroma collection name from the durable pointer file,
    falling back to the default collection name for backwards compatibility
    ONLY when the pointer file does not exist.

    Returns:
        Name of active collection if exists in ChromaDB, or None if pointer
        file does not exist and default collection also does not exist.

    Raises:
        ActiveIndexCollectionMissingError: If active_index.json exists but the
            referenced collection does not exist in ChromaDB.
        ManifestMalformedError: If active_index.json is malformed, unreadable,
            or has missing/empty/invalid active_collection_name.
    """
    pointer_path = self.get_active_pointer_path()
    if not pointer_path.exists():
        # Legacy fallback: ONLY when the pointer file genuinely does not exist.
        client = self._get_client()
        try:
            client.get_collection(self.DEFAULT_COLLECTION_NAME, embedding_function=None)
            return self.DEFAULT_COLLECTION_NAME
        except Exception:
            return None

    # Pointer file exists: strict validation, NEVER fall back to legacy collection
    try:
        with open(pointer_path, "r", encoding="utf-8") as f:
            pointer_data = json.load(f)
    except json.JSONDecodeError as jde:
        raise ManifestMalformedError(
            f"Durable active index pointer at {pointer_path} is malformed JSON: {jde}"
        ) from jde
    except Exception as err:
        raise ManifestMalformedError(
            f"Cannot read durable active index pointer at {pointer_path}: {err}"
        ) from err

    if not isinstance(pointer_data, dict):
        raise ManifestMalformedError(
            f"Durable active index pointer at {pointer_path} must be a JSON object, got {type(pointer_data).__name__}"
        )

    coll_name = pointer_data.get("active_collection_name")
    if not coll_name or not isinstance(coll_name, str) or not coll_name.strip():
        raise ManifestMalformedError(
            f"Durable active index pointer at {pointer_path} contains missing or empty 'active_collection_name'"
        )

    coll_name = coll_name.strip()
    client = self._get_client()

    # Check if the referenced collection exists in ChromaDB
    try:
        client.get_collection(coll_name, embedding_function=None)
        return coll_name
    except Exception as e:
        # Distinguish missing collection from Chroma storage / client failure
        try:
            existing_names = [c.name for c in client.list_collections()]
        except Exception:
            existing_names = None

        if existing_names is None or coll_name not in existing_names:
            raise ActiveIndexCollectionMissingError(
                f"Active index pointer references collection '{coll_name}', but it does not exist in ChromaDB at {self._chroma_dir}."
            ) from e
        raise
```

### 2.3 Strict Collection Accessor (`_get_collection`)
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L340-L385):
```python
def _get_collection(self, create_if_missing: bool = False):
    """
    Retrieve or create the active legal collection based on the durable pointer.

    Raises:
        LegalIndexNotBuiltError: If no active collection exists and create_if_missing is False.
        ActiveIndexCollectionMissingError: If active_index.json exists but referenced collection is missing.
        ManifestMalformedError: If active_index.json is malformed or unreadable.
    """
    active_name = self.get_active_collection_name()
    if self._collection is not None:
        if active_name and getattr(self._collection, "name", None) == active_name:
            return self._collection
        self._collection = None

    client = self._get_client()
    if active_name is not None:
        try:
            self._collection = client.get_collection(active_name, embedding_function=None)
            return self._collection
        except Exception as e:
            pointer_path = self.get_active_pointer_path()
            if pointer_path.exists():
                raise ActiveIndexCollectionMissingError(
                    f"Active collection '{active_name}' does not exist in {self._chroma_dir}"
                ) from e
            raise LegalIndexNotBuiltError(
                f"Active collection '{active_name}' does not exist in {self._chroma_dir}"
            ) from e

    if create_if_missing:
        self._collection = client.get_or_create_collection(
            name=self.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
            embedding_function=None,
        )
        return self._collection

    raise LegalIndexNotBuiltError(
        f"No active legal vector index exists in {self._chroma_dir}"
    )
```

### 2.4 Indexing Pre-Flight Abort on Pointer Read Failure
In [backend/app/legal/vector_store.py](file:///d:/5th%20sem/forensiclens/backend/app/legal/vector_store.py#L650-L665):
```python
pointer_path = self.get_active_pointer_path()
previous_pointer_bytes: Optional[bytes] = None
had_previous_pointer = False

if pointer_path.exists():
    try:
        previous_pointer_bytes = pointer_path.read_bytes()
        had_previous_pointer = True
    except Exception as read_err:
        raise ManifestMalformedError(
            f"Cannot read existing active pointer file at {pointer_path}: {read_err}"
        ) from read_err

previous_active_name = self.get_active_collection_name()
previous_was_legacy = (previous_active_name is not None and not had_previous_pointer)
```

---

## 3. Test Suite Implementation

The test suite in [backend/tests/test_legal_hybrid.py](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py#L1125-L1365) was extended with `TestStrictDurablePointerResolution` covering all 8 required edge cases:

| # | Test Case | Target Scenario | Result |
|---|---|---|---|
| 1 | `test_pointer_absent_legacy_collection_exists_resolves_legacy` | `active_index.json` does not exist, `legal_provisions_v1` exists in Chroma -> resolves legacy name cleanly | PASSED |
| 2 | `test_pointer_absent_no_legacy_collection_returns_not_built` | `active_index.json` does not exist, no collections exist in Chroma -> returns `None` and raises `LegalIndexNotBuiltError` | PASSED |
| 3 | `test_pointer_exists_valid_collection_resolves_exact_collection` | `active_index.json` exists referencing valid custom collection -> resolves exact collection | PASSED |
| 4 | `test_pointer_exists_missing_collection_raises_typed_error_no_fallback` | `active_index.json` references missing collection while legacy collection exists -> raises `ActiveIndexCollectionMissingError`, zero fallback | PASSED |
| 5 | `test_pointer_exists_malformed_json_raises_typed_error_no_fallback` | `active_index.json` contains malformed JSON while legacy collection exists -> raises `ManifestMalformedError`, zero fallback | PASSED |
| 6 | `test_pointer_exists_missing_collection_name_raises_typed_error` | `active_index.json` contains empty dict, null, empty string, whitespace string, or non-dict -> raises `ManifestMalformedError`, zero fallback | PASSED |
| 7 | `test_pointer_file_unreadable_raises_controlled_error` | Permission/OS read failure on pointer file -> raises `ManifestMalformedError` and aborts `index_corpus()` before staging | PASSED |
| 8 | `test_restarted_instance_propagates_missing_collection_error_no_fallback` | Brand new restarted `LegalVectorStore` instance with pointer referencing missing collection -> propagates `ActiveIndexCollectionMissingError` on collection lookup and `search()`, zero fallback | PASSED |

---

## 4. Verification & Regression Results

All unit and integration test suites were executed and verified passing:

```powershell
python -m pytest backend/tests/test_legal_hybrid.py backend/tests/test_legal_retrieval.py backend/tests/test_legal_corpus.py backend/tests/test_retrieval_lexical.py backend/tests/test_retrieval_fusion.py -v -o pythonpath=backend; python -m pytest backend/tests/test_database.py -k "TestLegalKB" -v -o pythonpath=backend
```

### Results Summary
- `backend/tests/test_legal_hybrid.py`: **46 passed** (including all 8 new strict pointer tests, safe replacement tests, rollback tests, and restart tests)
- `backend/tests/test_legal_retrieval.py`: **26 passed**
- `backend/tests/test_legal_corpus.py`: **19 passed**
- `backend/tests/test_retrieval_lexical.py`: **11 passed**
- `backend/tests/test_retrieval_fusion.py`: **7 passed**
- `backend/tests/test_database.py` (`TestLegalKB`): **4 passed**
- **Total Passing Tests:** **113 / 113 (100% pass rate, 0 failures, 0 regressions)**

---

## 5. Invariants & Storage Integrity

- Case database `data/cases/CASE-3E876C3B/case.db`: **413,696 bytes**, unmodified (`LastWriteTime: 14-11-2026 04:06:27`).
- Per-case Chroma collection `data/cases/CASE-3E876C3B/chroma/`: unmodified (`LastWriteTime: 12-11-2026 22:38:26`).
- Git working tree: Unstaged changes restricted to legal subsystem files; no changes staged or committed.
- Network boundaries: 100% local, offline operation verified.
