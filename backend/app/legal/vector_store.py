"""
Global Legal Vector Store using ChromaDB.

Manages persistent dense embedding indices for canonical Indian statutory provisions
in dedicated global storage located at:
    data/legal/chroma/

Key Architectural Guarantees:
1. Strict Global Isolation: Separate from per-case evidence collections.
2. Closed-Set Indexing: Indexes only the eight approved curated statutory provisions.
3. Precomputed Embeddings Only: ChromaDB configured with embedding_function=None
   to eliminate automatic model downloads.
4. Comprehensive Vector Manifest: Enforces model name, model revision, artifact hash,
   dimension, normalization (L2_COSINE), document construction version (legal-doc-repr/v1),
   and corpus manifest hash.
5. Incompatible & Malformed Manifest Rejection: Differentiates missing, malformed, and
   incompatible manifests with specific typed exceptions.
6. Safe Staging Replacement: Validates new index in staging collection before replacing
   active collection, ensuring partial or failed rebuilds never corrupt or delete the active index.
7. Exact Cosine Similarity Semantics: Converts Chroma cosine distance (D = 1 - cos(theta))
   to true cosine similarity (S = 1 - D in [-1.0, 1.0]).
8. Controlled Offline Failure: Propagates ModelNotReadyError without cloud fallback.
"""

from __future__ import annotations

from datetime import datetime, timezone
import errno
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set
import uuid

import chromadb
from chromadb.config import Settings

from app.config import get_legal_chroma_dir, get_legal_kb_path
from app.legal.models import LegalIndexManifest
from app.retrieval.embeddings import (
    BaseEmbeddingModel,
    LocalBGEEmbeddingModel,
    ModelNotReadyError,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Typed Vector Store Exceptions
# ---------------------------------------------------------------------------


class LegalIndexError(Exception):
    """Base exception for legal vector store index errors."""


class LegalIndexNotBuiltError(LegalIndexError):
    """Raised when vector collection has not been initialized or built."""


class ManifestAbsentError(LegalIndexError):
    """Raised when collection exists but has no manifest metadata."""


class ManifestMalformedError(LegalIndexError):
    """Raised when collection metadata contains unparseable or corrupted manifest data."""


class IncompatibleIndexModelError(LegalIndexError):
    """Raised when existing vector index manifest does not match current model, dimensions, or corpus."""


class ActiveIndexCollectionMissingError(LegalIndexError):
    """Raised when active_index.json references a Chroma collection that does not exist."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def is_chroma_not_found_error(err: BaseException) -> bool:
    """
    Positively establish whether an exception indicates that a Chroma collection was not found.

    In ChromaDB 1.5.9+, collection lookup failure strictly raises chromadb.errors.NotFoundError.
    Generic substring matching against arbitrary ValueError or ChromaError exceptions is
    rejected to prevent false-positive missing collection classification.
    """
    return isinstance(err, getattr(chromadb.errors, "NotFoundError", ()))


def compute_corpus_manifest_hash(corpus_path: Path | str) -> str:
    """Compute normalized SHA-256 hash of the curated corpus manifest file."""
    path = Path(corpus_path)
    if not path.exists():
        raise FileNotFoundError(f"Corpus manifest not found at {path}")
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def build_legal_document_text(
    act: str,
    section: str,
    title: str,
    text: str,
    elements: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Construct canonical legal document text representation for vector indexing.
    Format version: 'legal-doc-repr/v1'
    """
    elem_text = ""
    if elements:
        elem_parts = [
            f"{e.get('element_key', '')}: {e.get('description', '')}"
            for e in elements
        ]
        elem_text = " ".join(elem_parts)

    return (
        f"Act: {act} | Section: {section} | Title: {title or ''} | "
        f"Text: {text} | Elements: {elem_text}"
    )


# ---------------------------------------------------------------------------
# LegalVectorStore Implementation
# ---------------------------------------------------------------------------


class LegalVectorStore:
    """
    Dedicated global legal ChromaDB vector store for statutory provisions.
    """

    DEFAULT_COLLECTION_NAME = "legal_provisions_v1"
    COLLECTION_NAME = "legal_provisions_v1"
    ACTIVE_INDEX_FILE = "active_index.json"
    DOC_CONSTRUCTION_VERSION = "legal-doc-repr/v1"
    NORMALIZATION_CONFIG = "L2_COSINE"
    INDEX_VERSION = "1.0"
    DISTANCE_METRIC = "cosine"

    def __init__(
        self,
        chroma_dir: Optional[str | Path] = None,
        embedding_model: Optional[BaseEmbeddingModel] = None,
    ) -> None:
        """
        Initialize the legal vector store.

        Args:
            chroma_dir: Directory for persistent ChromaDB legal index.
                        Defaults to get_legal_chroma_dir().
            embedding_model: Embedding model implementing BaseEmbeddingModel.
                             Defaults to LocalBGEEmbeddingModel(offline=True).
        """
        self._chroma_dir = Path(chroma_dir) if chroma_dir else get_legal_chroma_dir()
        self._embedding_model = embedding_model or LocalBGEEmbeddingModel(offline=True)
        self._client: Optional[chromadb.PersistentClient] = None
        self._collection = None

    @property
    def chroma_dir(self) -> Path:
        return self._chroma_dir

    @property
    def embedding_model(self) -> BaseEmbeddingModel:
        return self._embedding_model

    @property
    def active_collection_name(self) -> Optional[str]:
        """Return the resolved active Chroma collection name."""
        return self.get_active_collection_name()

    def get_active_pointer_path(self) -> Path:
        """Return the filesystem path to the durable active index pointer file."""
        return self._chroma_dir / self.ACTIVE_INDEX_FILE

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
            except Exception as e:
                if is_chroma_not_found_error(e):
                    # Confirmed absence of legacy collection
                    return None
                # Non-not-found Chroma storage/client errors must propagate
                raise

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

    def _sync_directory(self, path: Path) -> None:
        """
        Synchronize directory metadata to disk where supported (POSIX).

        On Windows (NTFS), directory handles cannot be opened with O_DIRECTORY/fsync
        via standard POSIX emulation; metadata journaling is handled automatically by NTFS.

        On platforms where directory fsync is unsupported by the OS or filesystem
        (e.g. raising EINVAL, ENOTSUP/EOPNOTSUPP, or ENOSYS), the error is safely ignored.
        Genuine I/O errors (e.g. EIO), permission errors (e.g. EACCES, EPERM), and
        other unexpected failures are strictly propagated.
        """
        if not (hasattr(os, "O_DIRECTORY") and hasattr(os, "fsync")):
            return

        unsupported_errnos = {
            errno.EINVAL,
            errno.ENOTSUP,
            getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
            errno.ENOSYS,
        }

        try:
            dir_fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY)
        except OSError as e:
            if e.errno in unsupported_errnos:
                return
            raise

        try:
            os.fsync(dir_fd)
        except OSError as e:
            if e.errno in unsupported_errnos:
                return
            raise
        finally:
            try:
                os.close(dir_fd)
            except OSError:
                pass

    def _atomic_write_pointer(self, data: dict[str, Any] | bytes) -> None:
        """
        Durably and atomically write pointer data to active_index.json.

        Guarantees:
        - Writes to temporary file in the same directory as active_index.json.
        - Flushes user-space buffers and executes fsync before replacement.
        - Performs atomic filesystem replacement via os.replace().
        - Synchronizes parent directory on platforms supporting directory fsync.
        """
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

    def _get_client(self) -> chromadb.PersistentClient:
        """Initialize or return the persistent Chroma client with telemetry disabled."""
        if self._client is None:
            self._chroma_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(self._chroma_dir),
                settings=Settings(
                    anonymized_telemetry=False,
                    is_persistent=True,
                ),
            )
        return self._client

    def _get_collection(self, create_if_missing: bool = False):
        """
        Retrieve or create the active legal collection based on the durable pointer.

        Args:
            create_if_missing: If True and no active collection exists, creates an empty
                               collection with DEFAULT_COLLECTION_NAME.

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

    def get_manifest(self, collection: Optional[Any] = None) -> LegalIndexManifest:
        """
        Retrieve and validate the LegalIndexManifest stored in collection metadata.

        Args:
            collection: Optional explicit collection to extract manifest from.
                        If None, extracts from the active collection.

        Raises:
            LegalIndexNotBuiltError: If collection does not exist.
            ManifestAbsentError: If collection exists but lacks manifest metadata.
            ManifestMalformedError: If manifest metadata is corrupt or invalid JSON.
        """
        coll = collection if collection is not None else self._get_collection(create_if_missing=False)
        coll_name = getattr(coll, "name", self.DEFAULT_COLLECTION_NAME)

        metadata = coll.metadata
        if not metadata:
            raise ManifestAbsentError(
                f"Collection '{coll_name}' exists but has no metadata."
            )

        raw_json = metadata.get("manifest_json")
        if raw_json:
            try:
                return LegalIndexManifest.model_validate_json(raw_json)
            except Exception as exc:
                raise ManifestMalformedError(
                    f"Collection '{coll_name}' manifest_json is malformed: {exc}"
                ) from exc

        # Check if individual metadata keys exist
        if "corpus_manifest_hash" in metadata and "embedding_dimension" in metadata:
            try:
                return LegalIndexManifest(
                    index_version=metadata.get("index_version", self.INDEX_VERSION),
                    corpus_version=metadata.get("corpus_version", "2026.1.0"),
                    corpus_manifest_hash=metadata["corpus_manifest_hash"],
                    embedding_model_name=metadata.get("embedding_model_name", "unknown"),
                    embedding_model_revision=metadata.get("embedding_model_revision"),
                    model_artifact_hash=metadata.get("model_artifact_hash"),
                    embedding_dimension=int(metadata["embedding_dimension"]),
                    normalization_configuration=metadata.get(
                        "normalization_configuration", self.NORMALIZATION_CONFIG
                    ),
                    document_construction_version=metadata.get(
                        "document_construction_version", self.DOC_CONSTRUCTION_VERSION
                    ),
                    distance_metric=metadata.get("distance_metric", self.DISTANCE_METRIC),
                    indexed_document_count=int(metadata.get("indexed_document_count", coll.count())),
                    built_at=metadata.get("built_at", datetime.now(timezone.utc).isoformat()),
                )
            except Exception as exc:
                raise ManifestMalformedError(
                    f"Collection '{coll_name}' top-level manifest metadata is malformed: {exc}"
                ) from exc

        raise ManifestAbsentError(
            f"Collection '{coll_name}' does not contain manifest metadata."
        )

    def validate_manifest(
        self,
        manifest: LegalIndexManifest,
        expected_corpus_hash: Optional[str] = None,
        expected_model_revision: Optional[str] = None,
        expected_artifact_hash: Optional[str] = None,
    ) -> None:
        """
        Validate vector index manifest against current embedding model, dimensions, and corpus.

        Raises:
            IncompatibleIndexModelError: If model dimension, model name, normalization,
                                         document construction version, revision, artifact hash,
                                         or corpus hash differs.
        """
        # 1. Dimension Check
        if self._embedding_model.dimension != manifest.embedding_dimension:
            raise IncompatibleIndexModelError(
                f"Vector dimension mismatch: model '{self._embedding_model.model_name}' has "
                f"dimension {self._embedding_model.dimension}, but index was built with "
                f"dimension {manifest.embedding_dimension}"
            )

        # 2. Model Name Check
        if self._embedding_model.model_name != manifest.embedding_model_name:
            raise IncompatibleIndexModelError(
                f"Embedding model mismatch: current model is '{self._embedding_model.model_name}', "
                f"but index was built with '{manifest.embedding_model_name}'"
            )

        # 3. Normalization Check
        if manifest.normalization_configuration != self.NORMALIZATION_CONFIG:
            raise IncompatibleIndexModelError(
                f"Normalization mismatch: expected '{self.NORMALIZATION_CONFIG}', "
                f"got '{manifest.normalization_configuration}'"
            )

        # 4. Document Construction Version Check
        if manifest.document_construction_version != self.DOC_CONSTRUCTION_VERSION:
            raise IncompatibleIndexModelError(
                f"Document representation version mismatch: expected '{self.DOC_CONSTRUCTION_VERSION}', "
                f"got '{manifest.document_construction_version}'"
            )

        # 5. Corpus Manifest Hash Check (if expected hash provided)
        if expected_corpus_hash and manifest.corpus_manifest_hash != expected_corpus_hash:
            raise IncompatibleIndexModelError(
                f"Corpus manifest hash mismatch: current corpus hash '{expected_corpus_hash}', "
                f"but index was built from '{manifest.corpus_manifest_hash}'. Rebuild required."
            )

        # 6. Model Revision Check (if expected revision provided)
        if expected_model_revision and manifest.embedding_model_revision != expected_model_revision:
            raise IncompatibleIndexModelError(
                f"Embedding model revision mismatch: expected '{expected_model_revision}', "
                f"got '{manifest.embedding_model_revision}'"
            )

        # 7. Model Artifact Hash Check (if expected artifact hash provided)
        if expected_artifact_hash and manifest.model_artifact_hash != expected_artifact_hash:
            raise IncompatibleIndexModelError(
                f"Model artifact hash mismatch: expected '{expected_artifact_hash}', "
                f"got '{manifest.model_artifact_hash}'"
            )

    def is_indexed(self, expected_corpus_hash: Optional[str] = None) -> bool:
        """
        Check if the vector index is built, fully populated (8 provisions), and valid.

        Returns False for expected index-unavailable or invalid conditions:
        - LegalIndexNotBuiltError: Index collection does not exist
        - ManifestAbsentError: Collection lacks manifest metadata
        - ManifestMalformedError: Manifest JSON or pointer is malformed
        - IncompatibleIndexModelError: Model dimension, version, or corpus hash differs
        - ActiveIndexCollectionMissingError: Pointer references a missing collection

        Propagates unexpected storage failures (sqlite3.OperationalError, chromadb errors),
        filesystem I/O errors (OSError), and permission errors (PermissionError).
        """
        try:
            manifest = self.get_manifest()
            if manifest.indexed_document_count != 8:
                return False
            self.validate_manifest(manifest, expected_corpus_hash=expected_corpus_hash)
            return True
        except (
            LegalIndexNotBuiltError,
            ManifestAbsentError,
            ManifestMalformedError,
            IncompatibleIndexModelError,
            ActiveIndexCollectionMissingError,
        ):
            return False

    def index_corpus(
        self,
        db_path_or_conn: Optional[sqlite3.Connection | str | Path] = None,
        corpus_path: Optional[str | Path] = None,
        force: bool = False,
    ) -> LegalIndexManifest:
        """
        Idempotently index curated statutory provisions into ChromaDB using a safe
        staging/replacement pattern.

        Guarantees:
        - If embedding or population fails, the previous valid collection is PRESERVED intact.
        - The active collection is never deleted before the new index is fully populated and verified.
        - The active manifest never points to a partially populated or corrupted index.

        Args:
            db_path_or_conn: Connection or path to global legal SQLite database.
            corpus_path: Path to curated_corpus.json manifest.
            force: Re-embed even if index is already built and valid.

        Returns:
            LegalIndexManifest of the built index.
        """
        if not self._embedding_model.is_ready():
            raise ModelNotReadyError(
                f"Embedding model '{self._embedding_model.model_name}' is not ready for indexing."
            )

        corpus_file = Path(corpus_path or "backend/app/legal/data/curated_corpus.json")
        corpus_hash = compute_corpus_manifest_hash(corpus_file)

        # Idempotency check: skip re-embedding if index already matches
        if not force and self.is_indexed(expected_corpus_hash=corpus_hash):
            try:
                manifest = self.get_manifest()
                logger.info("Legal vector store already indexed and valid (%d provisions).", manifest.indexed_document_count)
                return manifest
            except LegalIndexError:
                pass

        # Fetch provisions from database
        close_conn = False
        if isinstance(db_path_or_conn, sqlite3.Connection):
            conn = db_path_or_conn
        else:
            db_file = Path(db_path_or_conn or get_legal_kb_path())
            conn = sqlite3.connect(db_file)
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row
            prov_rows = conn.execute(
                """
                SELECT legal_id, act, section, title, text, status, classification,
                       statutory_version, corpus_version, source_doc_id, source_hash
                FROM legal_provisions
                ORDER BY legal_id ASC;
                """
            ).fetchall()

            if not prov_rows:
                raise ValueError("Cannot index legal corpus: legal_provisions table is empty.")

            doc_ids: list[str] = []
            doc_texts: list[str] = []
            metadatas: list[dict[str, Any]] = []

            for pr in prov_rows:
                legal_id = pr["legal_id"]
                elem_rows = conn.execute(
                    """
                    SELECT element_key, description, category
                    FROM legal_elements
                    WHERE legal_id = ?
                    ORDER BY ordinal ASC;
                    """,
                    (legal_id,),
                ).fetchall()
                elements = [dict(er) for er in elem_rows]

                text_repr = build_legal_document_text(
                    act=pr["act"],
                    section=pr["section"],
                    title=pr["title"] or "",
                    text=pr["text"],
                    elements=elements,
                )

                meta = {
                    "legal_id": legal_id,
                    "act": pr["act"],
                    "section": pr["section"],
                    "title": pr["title"] or "",
                    "status": pr["status"],
                    "classification": pr["classification"] or "SUBSTANTIVE",
                    "statutory_version": pr["statutory_version"] or "1.0",
                    "corpus_version": pr["corpus_version"] or "2026.1.0",
                    "source_doc_id": pr["source_doc_id"],
                    "source_hash": pr["source_hash"],
                }

                doc_ids.append(legal_id)
                doc_texts.append(text_repr)
                metadatas.append(meta)

            logger.info("Computing dense embeddings for %d legal provisions...", len(doc_texts))
            embeddings = self._embedding_model.embed_documents(doc_texts)

            # Check optional model revision and artifact hash
            model_revision = getattr(self._embedding_model, "revision", None) or getattr(
                self._embedding_model, "model_revision", None
            )
            model_artifact_hash = getattr(self._embedding_model, "artifact_hash", None) or getattr(
                self._embedding_model, "model_artifact_hash", None
            )

            built_at = datetime.now(timezone.utc).isoformat()
            manifest = LegalIndexManifest(
                index_version=self.INDEX_VERSION,
                corpus_version="2026.1.0",
                corpus_manifest_hash=corpus_hash,
                embedding_model_name=self._embedding_model.model_name,
                embedding_model_revision=model_revision,
                model_artifact_hash=model_artifact_hash,
                embedding_dimension=self._embedding_model.dimension,
                normalization_configuration=self.NORMALIZATION_CONFIG,
                document_construction_version=self.DOC_CONSTRUCTION_VERSION,
                distance_metric=self.DISTANCE_METRIC,
                indexed_document_count=len(doc_texts),
                built_at=built_at,
            )

            collection_meta = {
                "hnsw:space": "cosine",
                "index_version": self.INDEX_VERSION,
                "corpus_version": "2026.1.0",
                "corpus_manifest_hash": corpus_hash,
                "embedding_model_name": self._embedding_model.model_name,
                "embedding_model_revision": model_revision or "",
                "model_artifact_hash": model_artifact_hash or "",
                "embedding_dimension": self._embedding_model.dimension,
                "normalization_configuration": self.NORMALIZATION_CONFIG,
                "document_construction_version": self.DOC_CONSTRUCTION_VERSION,
                "distance_metric": self.DISTANCE_METRIC,
                "indexed_document_count": len(doc_texts),
                "built_at": built_at,
                "manifest_json": manifest.model_dump_json(),
            }

            client = self._get_client()

            # ---------------------------------------------------------------
            # 0. Capture previous pointer state before build & activation
            # ---------------------------------------------------------------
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

            # ---------------------------------------------------------------
            # 1. Build and populate a uniquely named staging collection
            # ---------------------------------------------------------------
            staging_token = uuid.uuid4().hex[:8]
            staging_name = f"staging_{staging_token}_legal_provisions_v1"

            all_existing_colls = [c.name for c in client.list_collections()]
            if previous_active_name is None and self.DEFAULT_COLLECTION_NAME not in all_existing_colls:
                target_active_name = self.DEFAULT_COLLECTION_NAME
            else:
                target_active_name = (
                    f"{self.DEFAULT_COLLECTION_NAME}_{int(time.time())}_{staging_token}"
                )

            staging_coll = client.create_collection(
                name=staging_name,
                metadata=collection_meta,
                embedding_function=None,
            )

            try:
                # Staging insertion
                staging_coll.add(
                    ids=doc_ids,
                    documents=doc_texts,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )

                # -----------------------------------------------------------
                # 2. Validate document count, manifest, model compatibility,
                #    embedding dimension, and corpus hash on staging collection
                # -----------------------------------------------------------
                if staging_coll.count() != len(doc_ids):
                    raise RuntimeError(
                        f"Staging collection population incomplete: expected {len(doc_ids)}, got {staging_coll.count()}"
                    )
                if staging_coll.count() != 8:
                    raise RuntimeError(
                        f"Staging collection provision count must be exactly 8, got {staging_coll.count()}"
                    )

                staging_manifest = self.get_manifest(collection=staging_coll)

                self.validate_manifest(
                    staging_manifest,
                    expected_corpus_hash=corpus_hash,
                    expected_model_revision=model_revision,
                    expected_artifact_hash=model_artifact_hash,
                )

            except Exception as staging_err:
                # 7. Clean up failed staging collection without deleting active index
                try:
                    client.delete_collection(staging_name)
                except Exception:
                    pass
                raise staging_err

            # ---------------------------------------------------------------
            # 3. Previous active collection is preserved throughout build & validation!
            # ---------------------------------------------------------------

            # ---------------------------------------------------------------
            # 4. Activate the new index only after all validation succeeds
            # ---------------------------------------------------------------
            swap_succeeded = False
            try:
                # Rename staging collection to permanent target active name if different
                if staging_name != target_active_name:
                    staging_coll.modify(name=target_active_name)
                    # Verify rename is visible to client
                    client.get_collection(target_active_name, embedding_function=None)

                pointer_data = {
                    "active_collection_name": target_active_name,
                    "index_version": manifest.index_version,
                    "corpus_version": manifest.corpus_version,
                    "corpus_manifest_hash": manifest.corpus_manifest_hash,
                    "embedding_model_name": manifest.embedding_model_name,
                    "embedding_dimension": manifest.embedding_dimension,
                    "indexed_document_count": manifest.indexed_document_count,
                    "activated_at": datetime.now(timezone.utc).isoformat(),
                }

                # Durably write and swap pointer (flush, fsync, os.replace, dir sync)
                self._atomic_write_pointer(pointer_data)
                swap_succeeded = True

                # Invalidate in-memory collection cache so it re-binds to new active index
                self._collection = None

                # Verify collection lookup via pointer
                active_coll = self._get_collection(create_if_missing=False)
                if active_coll.name != target_active_name:
                    raise RuntimeError(
                        f"Post-activation collection lookup failed: expected '{target_active_name}', got '{active_coll.name}'"
                    )

                # Verify manifest via pointer
                active_manifest = self.get_manifest()
                if active_manifest.indexed_document_count != len(doc_ids):
                    raise RuntimeError(
                        f"Activation verification failed: expected {len(doc_ids)} provisions, got {active_manifest.indexed_document_count}"
                    )

            except Exception as activation_err:
                logger.error("Vector index activation failed: %s", activation_err)

                if not swap_succeeded:
                    # Pre-swap failure: pointer was never modified.
                    # Clean up target or staging collection safely.
                    try:
                        client.delete_collection(target_active_name)
                    except Exception:
                        try:
                            client.delete_collection(staging_name)
                        except Exception:
                            pass
                    self._collection = None
                    raise RuntimeError(
                        f"Vector index activation failed: {activation_err}"
                    ) from activation_err

                # ===============================================================
                # POST-SWAP ROLLBACK
                # Pointer was swapped, but post-activation lookup/manifest failed.
                # Must restore previous pointer and verify old index before deleting.
                # ===============================================================
                try:
                    logger.warning(
                        "Rolling back active index pointer to previous state (had_pointer=%s, previous_active='%s')...",
                        had_previous_pointer,
                        previous_active_name,
                    )
                    if had_previous_pointer and previous_pointer_bytes is not None:
                        # Atomically restore previous pointer file
                        self._atomic_write_pointer(previous_pointer_bytes)
                    elif previous_was_legacy or not had_previous_pointer:
                        # Revert to legacy no-pointer state by removing active_index.json
                        ptr_path = self.get_active_pointer_path()
                        if ptr_path.exists():
                            ptr_path.unlink()
                            self._sync_directory(self._chroma_dir)

                    # Invalidate in-memory cache
                    self._collection = None

                    # Verify previous index is restored and usable
                    restored_name = self.get_active_collection_name()
                    if previous_active_name is not None:
                        if restored_name != previous_active_name:
                            raise RuntimeError(
                                f"Rollback verification failed: restored collection '{restored_name}' "
                                f"does not match previous active collection '{previous_active_name}'"
                            )
                        restored_coll = self._get_collection(create_if_missing=False)
                        if restored_coll.count() != 8:
                            raise RuntimeError(
                                f"Rollback verification failed: previous collection has {restored_coll.count()} items (expected 8)"
                            )
                        self.get_manifest()

                    logger.info(
                        "Successfully rolled back active pointer to previous collection '%s'",
                        previous_active_name,
                    )

                except Exception as rollback_err:
                    # Critical failure: Rollback itself failed!
                    # Requirement: Preserve BOTH collections and raise a critical error.
                    # Never delete a collection that the durable pointer might reference.
                    logger.critical(
                        "CRITICAL: Vector index rollback failed! Preserving both collections '%s' and '%s'. Error: %s",
                        previous_active_name,
                        target_active_name,
                        rollback_err,
                    )
                    self._collection = None
                    raise RuntimeError(
                        f"CRITICAL: Index activation failed ({activation_err}) AND rollback failed ({rollback_err}). "
                        f"Both collections '{previous_active_name}' and '{target_active_name}' have been preserved."
                    ) from rollback_err

                # Now that rollback succeeded and previous collection is verified working:
                # Delete the failed new collection
                try:
                    client.delete_collection(target_active_name)
                except Exception as cleanup_err:
                    logger.warning(
                        "Could not delete unverified target collection '%s': %s",
                        target_active_name,
                        cleanup_err,
                    )

                self._collection = None
                raise RuntimeError(
                    f"Vector index activation failed verification ({activation_err}). "
                    f"Successfully rolled back to previous index '{previous_active_name}'."
                ) from activation_err

            # ---------------------------------------------------------------
            # 6. Do not delete previous index until new active index has been
            #    successfully activated and verified!
            # ---------------------------------------------------------------
            if previous_active_name and previous_active_name != target_active_name:
                try:
                    client.delete_collection(previous_active_name)
                    logger.info(
                        "Successfully retired previous active collection '%s'",
                        previous_active_name,
                    )
                except Exception as del_err:
                    logger.warning(
                        "Could not delete retired collection '%s': %s",
                        previous_active_name,
                        del_err,
                    )

            logger.info("Successfully activated vector index '%s' with %d provisions.", target_active_name, len(doc_ids))
            return manifest
        finally:
            if close_conn:
                conn.close()

    def search(
        self,
        query: str,
        limit: int = 10,
        expected_corpus_hash: Optional[str] = None,
        expected_model_revision: Optional[str] = None,
        expected_artifact_hash: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Execute bounded semantic dense vector search with cosine similarity semantics.

        Cosine Similarity Conversion:
        - Chroma cosine distance: D = 1 - cos(theta) in [0.0, 2.0].
        - Cosine similarity: S = 1.0 - D in [-1.0, 1.0].
        - Ranking matches Chroma distance ordering (distance ASC <=> similarity DESC).

        Args:
            query: Natural language query string.
            limit: Maximum candidate provisions to return (1 to 50).
            expected_corpus_hash: Expected corpus SHA-256 hash for validation.
            expected_model_revision: Optional expected model revision.
            expected_artifact_hash: Optional expected model artifact hash.

        Returns:
            List of dictionaries containing legal_id, rank, score (cosine similarity),
            distance (Chroma cosine distance), metadata, and document_text.
        """
        if not self._embedding_model.is_ready():
            raise ModelNotReadyError(
                f"Embedding model '{self._embedding_model.model_name}' is not ready for search."
            )

        # get_manifest() will raise LegalIndexNotBuiltError, ManifestAbsentError, or ManifestMalformedError
        manifest = self.get_manifest()

        # validate_manifest() will raise IncompatibleIndexModelError
        self.validate_manifest(
            manifest,
            expected_corpus_hash=expected_corpus_hash,
            expected_model_revision=expected_model_revision,
            expected_artifact_hash=expected_artifact_hash,
        )

        coll = self._get_collection(create_if_missing=False)
        bounded_limit = min(max(1, limit), 50)

        query_vector = self._embedding_model.embed_query(query)
        res = coll.query(
            query_embeddings=[query_vector],
            n_results=bounded_limit,
            include=["metadatas", "documents", "distances"],
        )

        results: list[dict[str, Any]] = []
        if res and "ids" in res and res["ids"]:
            ids = res["ids"][0]
            distances = res.get("distances", [[]])[0]
            metadatas = res.get("metadatas", [[]])[0]
            documents = res.get("documents", [[]])[0]

            for rank_idx, doc_id in enumerate(ids, start=1):
                dist = float(distances[rank_idx - 1]) if rank_idx - 1 < len(distances) else 1.0
                # True cosine similarity: S = 1.0 - D, clamped to documented [-1.0, 1.0] range
                cosine_sim = max(-1.0, min(1.0, round(1.0 - dist, 6)))

                meta = metadatas[rank_idx - 1] if rank_idx - 1 < len(metadatas) else {}
                doc_text = documents[rank_idx - 1] if rank_idx - 1 < len(documents) else ""

                results.append(
                    {
                        "legal_id": doc_id,
                        "rank": rank_idx,
                        "score": cosine_sim,
                        "distance": round(dist, 6),
                        "metadata": meta,
                        "document_text": doc_text,
                    }
                )

        return results
