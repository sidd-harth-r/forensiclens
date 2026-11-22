# ForensicLens B4.3.4.3-R2 — Atomic Legal Vector Index Activation Report

**Milestone:** B4.3.4.3-R2 — Atomic Legal Vector Index Activation\
**Date:** November 22, 2026\
**Status:** COMPLETE (35/35 hybrid tests passing, 67/67 regression tests passing, 102 total verified tests)\
**Architecture Reference:** [B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md](../../architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md)

---

## 1. Executive Summary

Milestone **B4.3.4.3-R2** addressed a critical vector-index replacement vulnerability identified during independent source review:
> **Demonstrated Flaw:** In `backend/app/legal/vector_store.py`, `self.COLLECTION_NAME` was previously deleted *before* creating and populating its replacement. If replacement creation, embedding, or insertion failed halfway, the previous working index was permanently destroyed, leaving the system in an unrecoverable state with zero active collections.

To resolve this, Milestone B4.3.4.3-R2 implements a **Durable Active-Index Pointer & Blue-Green Activation Architecture**:
1. Staging collections are built and populated under unique names (`staging_<token>_legal_provisions_v1`).
2. Document count, manifest, model compatibility, embedding dimension, and corpus manifest hash are validated strictly on the staging collection.
3. The previous active collection remains untouched, fully discoverable, and searchable throughout build and validation.
4. Activation occurs via an atomic filesystem swap (`os.replace`) of a durable pointer file (`active_index.json`), guaranteed across both POSIX and Windows filesystems.
5. If activation or staging fails, the previous index remains bound, discoverable, and usable.
6. The previous active collection is deleted only *after* the new active index has been successfully activated and verified.
7. Active-index selection is persistent and survives application restarts without relying on in-memory references.
8. Five targeted failure-injection tests prove fault tolerance against staging insertion errors, staging validation errors, atomic pointer swap failures, application restarts, and multiple consecutive failure cycles.

All case databases (`CASE-3E876C3B/case.db`), case Chroma indexes, and local GGUF models were preserved without modification.

---

## 2. Changed Files

1. **`backend/app/legal/vector_store.py`**:
   - Added `DEFAULT_COLLECTION_NAME = "legal_provisions_v1"`.
   - Added `ACTIVE_INDEX_FILE = "active_index.json"`.
   - Added `get_active_pointer_path(self) -> Path`.
   - Added `get_active_collection_name(self) -> Optional[str]` resolving the active index from disk with backwards compatibility fallback.
   - Added `active_collection_name` property.
   - Refactored `_get_collection()` to bind dynamically to the collection pointed to by `active_index.json` and invalidate cached references on index replacement.
   - Updated `get_manifest(self, collection=None)` to accept an optional explicit collection (used for staging validation before activation).
   - Re-architected `index_corpus()` with full blue-green staging, atomic pointer swap, post-activation verification, and safe retirement of old indices.

2. **`backend/app/legal/__init__.py`**:
   - Exported `LegalIndexError`, `ManifestAbsentError`, `ManifestMalformedError`, `IncompatibleIndexModelError`, `LegalIndexNotBuiltError`, `LegalVectorStore`.

3. **`backend/tests/test_legal_hybrid.py`**:
   - Expanded `TestSafeVectorIndexReplacement` with comprehensive failure-injection tests covering:
     - Staging insertion failure.
     - Staging validation failure.
     - New active-index activation failure.
     - Application restart after successful activation.
     - Previous index usability after multiple consecutive failures.

---

## 3. Atomic Index Activation Design

### 3.1 Lifecycle & State Machine

```
[ Active Index: V1 ]
       │
       ├────────────────────────────────────────┐
       │ (V1 remains active & searchable)       │ (Build staging in parallel)
       │                                        ▼
       │                          Create Staging Collection
       │                          `staging_<token>_legal_provisions_v1`
       │                                        │
       │                                        ▼
       │                          Populate Documents & Embeddings
       │                                        │
       │                                        ▼
       │                          Validate Count, Manifest & Models
       │                                        │
       │                        ┌───────────────┴───────────────┐
       │                        │ Fails                         │ Succeeds
       │                        ▼                               ▼
       │               Delete Staging Coll             Rename to Target Active
       │               (V1 still active)              `legal_provisions_v1_<gen>`
       │                                                        │
       │                                                        ▼
       │                                              Atomic Pointer Swap
       │                                              `os.replace(.tmp, active_index.json)`
       │                                                        │
       │                                        ┌───────────────┴───────────────┐
       │                                        │ Fails                         │ Succeeds
       │                                        ▼                               ▼
       │                               Clean up new Coll              Verify via Pointer
       │                               (V1 still active)                        │
       │                                                                        ▼
       │                                                              Retire Old Collection
       │                                                              `delete_collection(V1)`
       ▼                                                                        ▼
[ V1 Remains Usable ]                                            [ New Index Active & Usable ]
```

### 3.2 Durable Active-Index Pointer (`active_index.json`)

Stored in `data/legal/chroma/active_index.json`:
```json
{
  "active_collection_name": "legal_provisions_v1_1763800000_a1b2c3d4",
  "index_version": "1.0",
  "corpus_version": "2026.1.0",
  "corpus_manifest_hash": "<SHA-256>",
  "embedding_model_name": "BAAI/bge-small-en-v1.5",
  "embedding_dimension": 384,
  "indexed_document_count": 8,
  "activated_at": "2026-11-22T06:07:20.965250+00:00"
}
```

### 3.3 Atomic Activation Mechanics
- **Pointer Staging**: Pointer data is written to a hidden temporary file `self._chroma_dir / f".active_index.tmp.{uuid4().hex}"`.
- **Atomic Swap**: `os.replace(tmp_pointer_path, pointer_path)` swaps the pointer in a single filesystem transaction.
- **Cache Eviction**: `self._collection = None` forces subsequent retrieval operations to bind to the new target collection.
- **Post-Activation Verification**: Manifest is queried via `self.get_manifest()`. If document count or manifest structure does not match expectations, activation is marked failed.
- **Old Collection Retirement**: `client.delete_collection(previous_active_name)` is executed only after all validation and verification steps succeed.

---

## 4. Failure-Injection Test Results

All failure-injection scenarios in `TestSafeVectorIndexReplacement` passed:

| Test Case | Failure Injected | Verified Behavior | Status |
| :--- | :--- | :--- | :--- |
| `test_failed_index_replacement_preserves_old_collection` | Embedding exception during staging | Active collection untouched; previous manifest and 8 provisions preserved. | **PASSED** |
| `test_staging_collection_cleaned_up_on_failure` | Runtime error during staging build | Temporary staging collection deleted; zero orphan collections left behind. | **PASSED** |
| `test_staging_insertion_failure_preserves_active_index` | Exception in `staging_coll.add()` | Active pointer preserved; previous collection remains searchable with 8 provisions. | **PASSED** |
| `test_staging_validation_failure_preserves_active_index` | Dimension/hash validation rejected | Previous index remains bound and usable; failed staging collection purged. | **PASSED** |
| `test_activation_failure_preserves_active_index` | `OSError` during atomic pointer swap | Pointer swap rolled back; previous active index remains bound and searchable. | **PASSED** |
| `test_application_restart_after_successful_activation` | Full process / instance termination | New instance reads durable pointer; active collection restored with 8 provisions. | **PASSED** |
| `test_previous_index_remains_usable_after_consecutive_failed_replacements` | 3 consecutive failures (embed, validate, I/O) | Previous index returns identical search results across all failures; 4th build succeeds. | **PASSED** |

---

## 5. Subsystem Regression Suite

Full regression test pass confirmed 102 passing tests with 0 failures:

| Test Suite | File | Tests Passed | Status |
| :--- | :--- | :---: | :--- |
| **Hybrid Legal Engine** | `backend/tests/test_legal_hybrid.py` | 35 | **PASSED** |
| **Citation & Lexical Service** | `backend/tests/test_legal_retrieval.py` | 26 | **PASSED** |
| **Curated Corpus & Schema** | `backend/tests/test_legal_corpus.py` | 19 | **PASSED** |
| **Case Lexical Retrieval** | `backend/tests/test_retrieval_lexical.py` | 11 | **PASSED** |
| **RRF Fusion Mathematics** | `backend/tests/test_retrieval_fusion.py` | 7 | **PASSED** |
| **Legal KB Relational Store** | `backend/tests/test_database.py -k TestLegalKB` | 4 | **PASSED** |
| **Total** | | **102** | **ALL PASSED** |

---

## 6. System Invariants & Safety Verification

1. **Per-Case Database (`CASE-3E876C3B/case.db`)**:
   - `LastWriteTime`: `14-11-2026 04:06:27` (unchanged)
   - `Length`: `413,696` bytes (unchanged)
2. **Per-Case Chroma Store (`CASE-3E876C3B/chroma/`)**:
   - `LastWriteTime`: `12-11-2026 22:38:26` (unchanged)
3. **Offline Hermetic Execution**:
   - Zero external requests issued; local test doubles used for vector operations.
4. **Git Tree Cleanliness**:
   - No files staged, committed, or pushed.
