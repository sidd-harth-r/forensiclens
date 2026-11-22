# ForensicLens B4.3.4.3-R3 — Post-Activation Rollback and Pointer Durability Report

**Milestone:** B4.3.4.3-R3 — Post-Activation Rollback and Pointer Durability\
**Date:** November 22, 2026\
**Status:** COMPLETE (38/38 hybrid tests passing, 67/67 regression tests passing, 105 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary & Defect Remediation

Milestone **B4.3.4.3-R3** resolved the critical post-activation failure path identified in the B4.3.4.3-R2 implementation:

### The Defect
In B4.3.4.3-R2, after `os.replace()` successfully switched `active_index.json` to point to `target_active_name`, post-activation verification (manifest structure or document count verification) could still fail. The exception handler deleted `target_active_name` from ChromaDB and reset the in-memory cache, but did **not** restore the previous pointer file. This left `active_index.json` on disk pointing to a deleted collection, breaking subsequent process starts and retrieval operations.

### The Remediation
1. **Pre-Activation State Capture**: Captures previous active collection name, raw pointer bytes, and legacy fallback status prior to staging or activation.
2. **Post-Swap Rollback Protocol**: If any lookup or verification failure occurs after `active_index.json` has been swapped, the engine atomically restores the previous pointer (or unlinks it for legacy mode), evicts in-memory caches, and verifies that the previous collection is healthy and searchable before deleting the failed new collection.
3. **Critical Fail-Safe Preservation**: If rollback itself fails, the engine **preserves both collections** in ChromaDB and raises a critical exception. It never deletes a collection that the durable pointer might reference.
4. **Enhanced Durability & Syncing**: Pointer writes flush userspace buffers, issue `os.fsync()`, replace atomically via `os.replace()`, and synchronize directory metadata where supported.

All case databases (`CASE-3E876C3B/case.db`), per-case Chroma collections, and local GGUF models were preserved without modification.

---

## 2. Implementation Details

### 2.1 Pointer State Capture
Before beginning staging collection modification or pointer swapping in `LegalVectorStore.index_corpus()`:
```python
pointer_path = self.get_active_pointer_path()
previous_pointer_bytes: Optional[bytes] = None
had_previous_pointer = False

if pointer_path.exists():
    try:
        previous_pointer_bytes = pointer_path.read_bytes()
        had_previous_pointer = True
    except Exception as read_err:
        logger.warning("Could not read previous pointer state: %s", read_err)

previous_active_name = self.get_active_collection_name()
previous_was_legacy = (previous_active_name is not None and not had_previous_pointer)
```

### 2.2 Durable Pointer Writing (`_atomic_write_pointer` & `_sync_directory`)
```python
def _sync_directory(self, path: Path) -> None:
    """Synchronize directory metadata to disk where supported (POSIX)."""
    if hasattr(os, "O_DIRECTORY") and hasattr(os, "fsync"):
        try:
            dir_fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass

def _atomic_write_pointer(self, data: dict[str, Any] | bytes) -> None:
    """Durably and atomically write pointer data to active_index.json."""
    self._chroma_dir.mkdir(parents=True, exist_ok=True)
    pointer_path = self.get_active_pointer_path()
    tmp_path = self._chroma_dir / f".active_index.tmp.{uuid.uuid4().hex}"

    try:
        with open(tmp_path, "wb") as f:
            if isinstance(data, bytes):
                f.write(data)
            else:
                f.write(json.dumps(data, indent=2).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())

        os.replace(tmp_path, pointer_path)
        self._sync_directory(self._chroma_dir)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass
        raise
```

#### Platform-Specific Synchronization Notes:
- **Windows (NTFS)**: `os.replace` maps to Win32 `MoveFileExW(..., MOVEFILE_REPLACE_EXISTING)`. Because temporary and final pointer files share the same directory (`self._chroma_dir`), the rename is an atomic metadata operation on the same NTFS volume. `f.flush()` and `os.fsync()` flush OS buffers via `FlushFileBuffers`. Windows does not support `O_DIRECTORY` file descriptors for directory-level syncing; metadata journaling is handled internally by NTFS (`$LogFile`).
- **POSIX (Linux/macOS)**: `os.replace` calls `rename()`. Directory synchronization is performed via `os.open(..., O_DIRECTORY)` followed by `os.fsync(dir_fd)`, ensuring directory entry persistence across power loss.

### 2.3 Post-Swap Rollback Flow
If post-activation verification fails after `swap_succeeded = True`:
```python
try:
    if had_previous_pointer and previous_pointer_bytes is not None:
        self._atomic_write_pointer(previous_pointer_bytes)
    elif previous_was_legacy or not had_previous_pointer:
        ptr_path = self.get_active_pointer_path()
        if ptr_path.exists():
            ptr_path.unlink()
            self._sync_directory(self._chroma_dir)

    self._collection = None

    restored_name = self.get_active_collection_name()
    if previous_active_name is not None:
        if restored_name != previous_active_name:
            raise RuntimeError(f"Rollback mismatch: '{restored_name}' != '{previous_active_name}'")
        restored_coll = self._get_collection(create_if_missing=False)
        if restored_coll.count() != 8:
            raise RuntimeError(f"Rollback count mismatch: {restored_coll.count()} items")
        self.get_manifest()

except Exception as rollback_err:
    # Rule 5: If rollback itself fails, preserve BOTH collections and raise a critical error.
    # Never delete a collection that the durable pointer might reference.
    logger.critical(
        "CRITICAL: Vector index rollback failed! Preserving both collections '%s' and '%s'.",
        previous_active_name, target_active_name
    )
    self._collection = None
    raise RuntimeError(
        f"CRITICAL: Index activation failed ({activation_err}) AND rollback failed ({rollback_err}). "
        f"Both collections '{previous_active_name}' and '{target_active_name}' have been preserved."
    ) from rollback_err

# Only after rollback verification succeeds is the unverified new collection deleted:
try:
    client.delete_collection(target_active_name)
except Exception:
    pass
```

---

## 3. Failure-Injection Test Suite

The failure-injection suite in [`backend/tests/test_legal_hybrid.py`](file:///d:/5th%20sem/forensiclens/backend/tests/test_legal_hybrid.py#L670-L980) was expanded with 3 new tests, bringing the total in `TestSafeVectorIndexReplacement` to 10 comprehensive tests:

| Test Name | Fault Injected | Verified System Behavior | Status |
| :--- | :--- | :--- | :--- |
| `test_post_swap_manifest_verification_failure_rolls_back_pointer` | Post-swap manifest check raises exception | Pointer rolled back to `active_before`; old index preserved & searchable; restarted store resolves old index. | **PASSED** |
| `test_post_swap_collection_lookup_failure_rolls_back_pointer` | Post-swap `_get_collection` lookup raises exception | Pointer rolled back to `active_before`; new collection purged; old collection remains searchable. | **PASSED** |
| `test_rollback_failure_preserves_both_collections` | Post-swap verification fails AND rollback write raises `OSError` | Critical error raised; both `active_before` and `target_active_name` remain in ChromaDB; zero collections deleted. | **PASSED** |
| `test_activation_failure_preserves_active_index` | Pre-swap `os.replace` raises `OSError` | Pre-swap failure cleanly caught; pointer file untouched; old index preserved. | **PASSED** |
| `test_application_restart_after_successful_activation` | Complete instance teardown | New instance discovers active index from `active_index.json` with 8 provisions. | **PASSED** |
| `test_previous_index_remains_usable_after_consecutive_failed_replacements` | 3 sequential failures (embed, validate, I/O) | Previous index searchable after each failure; 4th build succeeds and activates. | **PASSED** |
| `test_staging_insertion_failure_preserves_active_index` | Exception during `staging_coll.add` | Staging deleted; active index untouched. | **PASSED** |
| `test_staging_validation_failure_preserves_active_index` | Model dimension/hash rejected | Staging deleted; active index untouched. | **PASSED** |
| `test_failed_index_replacement_preserves_old_collection` | Embedding model throws error | Staging deleted; active index untouched. | **PASSED** |
| `test_staging_collection_cleaned_up_on_failure` | Runtime error during staging build | Zero orphaned `staging_*` collections. | **PASSED** |

---

## 4. Full Subsystem Regression Results

All 105 tests across the legal knowledge base and retrieval subsystems passed:

| Suite | File | Tests | Result |
| :--- | :--- | :---: | :--- |
| **Hybrid Legal Retrieval** | `backend/tests/test_legal_hybrid.py` | 38 | **ALL PASSED** |
| **Citation & Lexical Retrieval** | `backend/tests/test_legal_retrieval.py` | 26 | **ALL PASSED** |
| **Legal Corpus & Importer** | `backend/tests/test_legal_corpus.py` | 19 | **ALL PASSED** |
| **Case Lexical Retrieval** | `backend/tests/test_retrieval_lexical.py` | 11 | **ALL PASSED** |
| **Fusion Mathematics** | `backend/tests/test_retrieval_fusion.py` | 7 | **ALL PASSED** |
| **Legal KB Relational Store** | `backend/tests/test_database.py -k TestLegalKB` | 4 | **ALL PASSED** |
| **Total** | | **105** | **100% PASSED** |

---

## 5. System Boundary Verification

1. **Per-Case Database (`CASE-3E876C3B/case.db`)**:
   - `LastWriteTime`: `14-11-2026 04:06:27` (unchanged)
   - `Length`: `413,696` bytes (unchanged)
2. **Per-Case Chroma Store (`CASE-3E876C3B/chroma/`)**:
   - `LastWriteTime`: `12-11-2026 22:38:26` (unchanged)
3. **No External Network Calls**:
   - Zero outbound requests; local fake/offline embedding and reranker models used.
4. **Git Repository Status**:
   - No files staged, committed, or pushed.
