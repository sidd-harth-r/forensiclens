"""
Unit and Integration Tests for ForensicLens Milestone B4.3.4.3:
Hybrid Legal Retrieval Engine.

Tests:
1. Global vector store isolation (dedicated legal collection, no case contamination)
2. Idempotent indexing of curated statutory provisions
3. Vector manifest creation, persistence, and field verification
4. Strict manifest compatibility validation and mismatch rejection
5. Semantic dense vector retrieval mechanics
6. Closed-set legal ID validation
7. Reciprocal Rank Fusion (k=60), rank preservation, and deterministic tie-breaking
8. Cross-encoder reranking integration and score assignment
9. Unavailable model handling and transparent degraded-mode reporting
10. Exact citation separation from hybrid discovery
11. Offline enforcement (zero cloud fallback)
"""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import pytest

# Ensure imports resolve from backend directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_legal_kb_path
from app.legal.models import (
    LegalIndexManifest,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
)
from app.legal.schema import get_legal_kb_connection
from app.legal.retrieval import LegalRetrievalService
from app.legal.vector_store import (
    ActiveIndexCollectionMissingError,
    IncompatibleIndexModelError,
    LegalIndexError,
    LegalIndexNotBuiltError,
    ManifestAbsentError,
    ManifestMalformedError,
    LegalVectorStore,
    build_legal_document_text,
    compute_corpus_manifest_hash,
    is_chroma_not_found_error,
)
import chromadb.errors as ce
from app.retrieval.embeddings import (
    BaseEmbeddingModel,
    FakeEmbeddingModel,
    ModelNotReadyError,
)
from app.retrieval.reranker import BaseReranker, FakeReranker

CORPUS_PATH = Path("backend/app/legal/data/curated_corpus.json")


class UnreadyEmbeddingModel(BaseEmbeddingModel):
    """Test double representing an unconfigured or offline embedding model."""

    @property
    def model_name(self) -> str:
        return "unready-embedding-model"

    @property
    def dimension(self) -> int:
        return 384

    def is_ready(self) -> bool:
        return False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise ModelNotReadyError("Local embedding model weights are not present on disk.")

    def embed_query(self, text: str) -> list[float]:
        raise ModelNotReadyError("Local embedding model weights are not present on disk.")


class UnreadyReranker(BaseReranker):
    """Test double representing an unconfigured or offline cross-encoder reranker."""

    @property
    def model_name(self) -> str:
        return "unready-reranker-model"

    def is_ready(self) -> bool:
        return False

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        raise ModelNotReadyError("Local reranker model weights are not present on disk.")


@pytest.fixture(scope="module")
def legal_db_conn():
    """Provides a read-only connection to the global legal KB."""
    db_path = get_legal_kb_path()
    assert db_path.exists(), f"Global legal KB missing at {db_path}"
    conn = get_legal_kb_connection(db_path, read_only=True)
    yield conn
    conn.close()


@pytest.fixture(scope="function")
def temp_chroma_dir():
    """Provides a fresh isolated temporary directory for ChromaDB tests."""
    temp_dir = tempfile.mkdtemp(prefix="test_legal_chroma_")
    yield Path(temp_dir)
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(scope="function")
def fake_embedding_model():
    """Provides a deterministic 384-d fake embedding model."""
    return FakeEmbeddingModel(model_name="fake-bge-small-test", dimension=384)


@pytest.fixture(scope="function")
def fake_reranker():
    """Provides a deterministic fake cross-encoder reranker."""
    return FakeReranker(model_name="fake-reranker-test")


@pytest.fixture(scope="function")
def seeded_vector_store(temp_chroma_dir, fake_embedding_model):
    """Provides a vector store pre-indexed with the 8 curated legal provisions."""
    db_path = get_legal_kb_path()
    assert db_path.exists(), f"Legal KB missing at {db_path}"
    store = LegalVectorStore(
        chroma_dir=temp_chroma_dir,
        embedding_model=fake_embedding_model,
    )
    store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)
    return store


@pytest.fixture(scope="function")
def hybrid_service(temp_chroma_dir, fake_embedding_model, fake_reranker):
    """Provides an initialized LegalRetrievalService with seeded vector index and reranker."""
    db_path = get_legal_kb_path()
    store = LegalVectorStore(
        chroma_dir=temp_chroma_dir,
        embedding_model=fake_embedding_model,
    )
    store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

    service = LegalRetrievalService(
        db_path=db_path,
        chroma_dir=temp_chroma_dir,
        embedding_model=fake_embedding_model,
        reranker=fake_reranker,
    )
    return service


# ===========================================================================
# 1. Global Vector Store Isolation & Indexing Tests
# ===========================================================================


class TestLegalVectorStoreIndexing:
    """Verifies isolation, idempotent indexing, and manifest validation."""

    def test_global_collection_isolation(self, seeded_vector_store, temp_chroma_dir):
        """Global legal vector store resides in dedicated directory and does not contaminate cases."""
        assert seeded_vector_store.chroma_dir == temp_chroma_dir
        # Ensure collection is legal_provisions_v1
        coll = seeded_vector_store._get_collection(create_if_missing=False)
        assert coll.name == "legal_provisions_v1"
        assert coll.count() == 8

        # Ensure no case directories are touched
        case_dir = Path("data/cases/CASE-3E876C3B")
        if case_dir.exists():
            assert temp_chroma_dir != (case_dir / "chroma")

    def test_idempotent_indexing(self, seeded_vector_store):
        """Re-indexing a valid, matching corpus returns existing manifest without re-embedding."""
        db_path = get_legal_kb_path()
        manifest1 = seeded_vector_store.get_manifest()
        assert manifest1 is not None

        # Second indexing call without force
        manifest2 = seeded_vector_store.index_corpus(
            db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=False
        )
        assert manifest1.built_at == manifest2.built_at
        assert manifest1.indexed_document_count == 8

    def test_manifest_metadata_completeness(self, seeded_vector_store):
        """Vector index manifest contains all required metadata attributes."""
        manifest = seeded_vector_store.get_manifest()
        assert isinstance(manifest, LegalIndexManifest)
        assert manifest.index_version == "1.0"
        assert manifest.corpus_version == "2026.1.0"
        assert len(manifest.corpus_manifest_hash) == 64
        assert manifest.embedding_model_name == "fake-bge-small-test"
        assert manifest.embedding_dimension == 384
        assert manifest.normalization_configuration == "L2_COSINE"
        assert manifest.document_construction_version == "legal-doc-repr/v1"
        assert manifest.distance_metric == "cosine"
        assert manifest.indexed_document_count == 8
        assert manifest.built_at is not None

    def test_dimension_mismatch_rejection(self, temp_chroma_dir):
        """Store rejects embedding model whose vector dimension differs from the index."""
        # Index with 384-d
        model_384 = FakeEmbeddingModel(model_name="test-bge", dimension=384)
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=model_384)
        store.index_corpus(db_path_or_conn=get_legal_kb_path(), corpus_path=CORPUS_PATH)

        # Attempt search with 512-d model
        model_512 = FakeEmbeddingModel(model_name="test-bge", dimension=512)
        store_mismatch = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=model_512)

        with pytest.raises(IncompatibleIndexModelError) as exc_info:
            store_mismatch.search("test query")
        assert "Vector dimension mismatch" in str(exc_info.value)

    def test_model_name_mismatch_rejection(self, temp_chroma_dir):
        """Store rejects embedding model whose name differs from the index manifest."""
        model_a = FakeEmbeddingModel(model_name="model-alpha", dimension=384)
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=model_a)
        store.index_corpus(db_path_or_conn=get_legal_kb_path(), corpus_path=CORPUS_PATH)

        model_b = FakeEmbeddingModel(model_name="model-beta", dimension=384)
        store_mismatch = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=model_b)

        with pytest.raises(IncompatibleIndexModelError) as exc_info:
            store_mismatch.search("test query")
        assert "Embedding model mismatch" in str(exc_info.value)

    def test_corpus_hash_mismatch_rejection(self, seeded_vector_store):
        """Store detects when index was built from an outdated corpus manifest."""
        manifest = seeded_vector_store.get_manifest()
        assert manifest is not None

        # Expecting a different corpus hash triggers IncompatibleIndexModelError
        with pytest.raises(IncompatibleIndexModelError) as exc_info:
            seeded_vector_store.validate_manifest(
                manifest, expected_corpus_hash="0000000000000000000000000000000000000000000000000000000000000000"
            )
        assert "Corpus manifest hash mismatch" in str(exc_info.value)


# ===========================================================================
# 2. Semantic Retrieval Mechanics Tests
# ===========================================================================


class TestSemanticRetrievalMechanics:
    """Verifies dense semantic vector search."""

    def test_semantic_search_returns_bounded_ranked_candidates(self, seeded_vector_store):
        """Semantic search produces bounded candidates with distance and similarity score."""
        results = seeded_vector_store.search("electronic records evidence certificate", limit=5)
        assert 1 <= len(results) <= 5

        # Inspect candidate ranking and scoring
        for idx, r in enumerate(results, start=1):
            assert r["rank"] == idx
            assert "legal_id" in r
            assert r["legal_id"].startswith("LEG-")
            assert -1.0 <= r["score"] <= 1.0
            assert "distance" in r
            assert "metadata" in r
            assert r["metadata"]["act"] is not None

    def test_uninitialized_index_raises_clean_error(self, temp_chroma_dir, fake_embedding_model):
        """Searching an empty directory without an index raises LegalIndexNotBuiltError."""
        empty_dir = temp_chroma_dir / "empty_store"
        store = LegalVectorStore(chroma_dir=empty_dir, embedding_model=fake_embedding_model)
        with pytest.raises(LegalIndexNotBuiltError):
            store.search("test query")


# ===========================================================================
# 3. Reciprocal Rank Fusion & Ranking Tests
# ===========================================================================


class TestReciprocalRankFusion:
    """Verifies RRF (k=60), rank preservation, deduplication, and deterministic tie-breaking."""

    def test_rrf_scoring_and_candidate_merging(self, hybrid_service):
        """Candidates present in both lexical and semantic channels achieve higher RRF score."""
        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        resp = hybrid_service.retrieve(req)

        assert len(resp.discovery_candidates) >= 1
        for cand in resp.discovery_candidates:
            assert cand.retrieval_method in ("HYBRID_RRF", "LEXICAL_FTS5", "SEMANTIC_DENSE")
            # If in both channels, rrf_score is populated
            if cand.lexical_rank and cand.semantic_rank:
                expected_rrf = (1.0 / (60 + cand.lexical_rank)) + (1.0 / (60 + cand.semantic_rank))
                assert cand.rrf_score is not None
                assert abs(cand.rrf_score - expected_rrf) < 1e-5

    def test_rrf_deterministic_tie_breaking(self, hybrid_service):
        """Tied RRF scores resolve deterministically by lexical rank, then semantic rank, then ID."""
        req = LegalRetrievalRequest(raw_query="computer system records evidence")
        resp1 = hybrid_service.retrieve(req)
        resp2 = hybrid_service.retrieve(req)

        ids1 = [c.legal_id for c in resp1.discovery_candidates]
        ids2 = [c.legal_id for c in resp2.discovery_candidates]
        assert ids1 == ids2, "RRF sorting is not deterministic across identical requests"

    def test_closed_set_legal_id_validation(self, hybrid_service, legal_db_conn):
        """Candidates with unknown or fabricated legal IDs are strictly discarded."""
        resp = hybrid_service.retrieve(LegalRetrievalRequest(raw_query="evidence records"))
        valid_ids = {r[0] for r in legal_db_conn.execute("SELECT legal_id FROM legal_provisions").fetchall()}

        for cand in resp.discovery_candidates:
            assert cand.legal_id in valid_ids, f"Fabricated or invalid legal ID detected: {cand.legal_id}"


# ===========================================================================
# 4. Cross-Encoder Reranking Tests
# ===========================================================================


class TestCrossEncoderReranking:
    """Verifies cross-encoder scoring, rank reordering, and score preservation."""

    def test_reranking_assigns_distinct_reranker_scores(self, hybrid_service):
        """Reranker assigns reranker_score and re-orders top candidate provisions."""
        req = LegalRetrievalRequest(raw_query="certificate admissibility of electronic records")
        resp = hybrid_service.retrieve(req)

        assert resp.provenance.get("reranking_executed") is True
        assert len(resp.discovery_candidates) >= 1

        top_cand = resp.discovery_candidates[0]
        assert top_cand.reranker_score is not None
        assert isinstance(top_cand.reranker_score, float)
        # Source ranks are preserved
        assert top_cand.fused_rank == 1


# ===========================================================================
# 5. Degraded-Mode & Unavailable Model Handling
# ===========================================================================


class TestDegradedModeBehavior:
    """Verifies controlled offline degradation when embedding or reranker models are not ready."""

    def test_unready_embedding_model_degrades_gracefully(self, temp_chroma_dir, fake_reranker):
        """When embedding model is not ready, retrieval succeeds via lexical FTS5 and reports degraded mode."""
        unready_model = UnreadyEmbeddingModel()
        service = LegalRetrievalService(
            chroma_dir=temp_chroma_dir,
            embedding_model=unready_model,
            reranker=fake_reranker,
        )

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        resp = service.retrieve(req)

        assert isinstance(resp, LegalRetrievalResponse)
        # Exact citations and lexical candidates still returned
        assert len(resp.discovery_candidates) >= 1
        # Provenance clearly marks degraded state
        assert resp.provenance["semantic_retrieval_executed"] is False
        assert len(resp.provenance["degraded_reasons"]) >= 1
        assert "DEGRADED" in resp.provenance["search_engine"]

    def test_unready_reranker_preserves_rrf_order_without_failing(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """When reranker is not ready, candidates maintain RRF order and reranker_score is None."""
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

        unready_reranker = UnreadyReranker()
        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
            reranker=unready_reranker,
        )

        req = LegalRetrievalRequest(raw_query="electronic records certificate")
        resp = service.retrieve(req)

        assert resp.provenance["semantic_retrieval_executed"] is True
        assert resp.provenance["reranking_executed"] is False
        assert any("reranker" in reason.lower() for reason in resp.provenance["degraded_reasons"])
        # Candidates maintain valid RRF ranks and reranker_score is None
        for cand in resp.discovery_candidates:
            assert cand.reranker_score is None


# ===========================================================================
# 6. Exact Citation Separation from Hybrid Discovery
# ===========================================================================


class TestExactCitationSeparationInHybrid:
    """Verifies that exact citation matches remain strictly outside RRF and reranking."""

    def test_exact_matches_remain_outside_rrf_and_reranking(self, hybrid_service):
        """Exact citation match carries zero similarity/RRF/reranker scores and is segregated."""
        req = LegalRetrievalRequest(raw_query="Section 66C IT Act")
        resp = hybrid_service.retrieve(req)

        # 1. Exact citation match populated
        assert len(resp.exact_citation_matches) == 1
        exact_match = resp.exact_citation_matches[0]
        assert exact_match.legal_id == "LEG-ITACT-SEC-66C"
        assert exact_match.retrieval_method == "EXACT_CITATION"

        # 2. Strict score independence: exact match has NO similarity or fusion score attributes
        assert not hasattr(exact_match, "rrf_score")
        assert not hasattr(exact_match, "reranker_score")
        assert not hasattr(exact_match, "lexical_score")

        # 3. Discovery candidates container does not duplicate the exact match
        disc_ids = [c.legal_id for c in resp.discovery_candidates]
        assert "LEG-ITACT-SEC-66C" not in disc_ids


# ===========================================================================
# 7. B4.3.4.3-R Test Doubles
# ===========================================================================


class ShortScoreReranker(BaseReranker):
    """Test double that returns fewer scores than candidate documents."""

    @property
    def model_name(self) -> str:
        return "short-score-reranker"

    def is_ready(self) -> bool:
        return True

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        # Return fewer scores than documents (if > 1)
        count = max(0, len(documents) - 2)
        return [0.8] * count


class ExtraScoreReranker(BaseReranker):
    """Test double that returns more scores than candidate documents."""

    @property
    def model_name(self) -> str:
        return "extra-score-reranker"

    def is_ready(self) -> bool:
        return True

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        return [0.8] * (len(documents) + 3)


class NonFiniteScoreReranker(BaseReranker):
    """Test double that returns non-finite float scores (NaN or Inf)."""

    def __init__(self, non_finite_val: float):
        self._val = non_finite_val

    @property
    def model_name(self) -> str:
        return "non-finite-reranker"

    def is_ready(self) -> bool:
        return True

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        scores = [0.5] * len(documents)
        if scores:
            scores[0] = self._val
        return scores


# ===========================================================================
# 8. B4.3.4.3-R Reranker Output Integrity Tests
# ===========================================================================


class TestRerankerOutputIntegrity:
    """Verifies strict validation of reranker output, safe zip handling, and rank preservation."""

    def test_short_score_list_degrades_gracefully(self, temp_chroma_dir, fake_embedding_model):
        """When reranker returns fewer scores than pool, candidates are preserved in RRF order without dropping."""
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
            reranker=ShortScoreReranker(),
        )

        req = LegalRetrievalRequest(raw_query="electronic records certificate evidence")
        resp = service.retrieve(req)

        assert resp.provenance["reranking_executed"] is False
        assert any("rerank" in r.lower() for r in resp.provenance["degraded_reasons"])
        # All original candidates preserved, no silent drop from zip()
        assert len(resp.discovery_candidates) >= 1
        for idx, cand in enumerate(resp.discovery_candidates, start=1):
            assert cand.reranker_score is None
            assert cand.reranker_rank is None
            assert cand.fused_rank == idx

    def test_extra_score_list_degrades_gracefully(self, temp_chroma_dir, fake_embedding_model):
        """When reranker returns extra scores, retrieval degrades gracefully preserving RRF candidates."""
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
            reranker=ExtraScoreReranker(),
        )

        req = LegalRetrievalRequest(raw_query="electronic records certificate evidence")
        resp = service.retrieve(req)

        assert resp.provenance["reranking_executed"] is False
        assert any("rerank" in r.lower() for r in resp.provenance["degraded_reasons"])
        assert len(resp.discovery_candidates) >= 1

    def test_nan_scores_degrades_gracefully(self, temp_chroma_dir, fake_embedding_model):
        """When reranker returns NaN scores, validation fails cleanly and degrades without raising."""
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
            reranker=NonFiniteScoreReranker(float("nan")),
        )

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        resp = service.retrieve(req)

        assert resp.provenance["reranking_executed"] is False
        assert any("finite" in r.lower() or "rerank" in r.lower() for r in resp.provenance["degraded_reasons"])
        assert len(resp.discovery_candidates) >= 1

    def test_inf_scores_degrades_gracefully(self, temp_chroma_dir, fake_embedding_model):
        """When reranker returns Inf scores, validation fails cleanly and degrades without raising."""
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)

        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
            reranker=NonFiniteScoreReranker(float("inf")),
        )

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        resp = service.retrieve(req)

        assert resp.provenance["reranking_executed"] is False
        assert any("finite" in r.lower() or "rerank" in r.lower() for r in resp.provenance["degraded_reasons"])
        assert len(resp.discovery_candidates) >= 1

    def test_reranker_rank_and_fused_rank_preservation(self, hybrid_service):
        """When reranker succeeds, reranker_rank is set and original fused_rank is preserved."""
        req = LegalRetrievalRequest(raw_query="electronic records certificate section 65B")
        resp = hybrid_service.retrieve(req)

        assert resp.provenance.get("reranking_executed") is True
        assert len(resp.discovery_candidates) >= 1

        top_cand = resp.discovery_candidates[0]
        # Top candidate has reranker_rank == 1
        assert top_cand.reranker_rank == 1
        assert top_cand.reranker_score is not None
        # Original fused_rank is preserved and is an integer >= 1
        assert top_cand.fused_rank is not None
        assert top_cand.fused_rank >= 1
        # Other ranks/scores preserved
        if top_cand.lexical_rank is not None:
            assert top_cand.lexical_score is not None
        if top_cand.semantic_rank is not None:
            assert top_cand.semantic_score is not None
        assert top_cand.rrf_score is not None


# ===========================================================================
# 9. B4.3.4.3-R Single-Channel RRF Consistency Tests
# ===========================================================================


class TestSingleChannelRRFConsistency:
    """Verifies that RRF formula and score population are consistent across single-channel queries."""

    def test_single_channel_lexical_only_scoring(self, temp_chroma_dir):
        """When semantic search produces zero candidates, lexical candidates receive proper rrf_score."""
        unready_model = UnreadyEmbeddingModel()
        service = LegalRetrievalService(
            chroma_dir=temp_chroma_dir,
            embedding_model=unready_model,
            reranker=UnreadyReranker(),
        )

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        resp = service.retrieve(req)

        assert len(resp.discovery_candidates) >= 1
        for idx, cand in enumerate(resp.discovery_candidates, start=1):
            # Lexical attributes populated
            assert cand.lexical_rank == idx
            assert cand.lexical_score is not None
            # Semantic attributes explicitly None (not fabricated)
            assert cand.semantic_rank is None
            assert cand.semantic_score is None
            # Consistent RRF formula: 1 / (60 + lexical_rank)
            expected_rrf = round(1.0 / (60 + cand.lexical_rank), 8)
            assert cand.rrf_score is not None
            assert abs(cand.rrf_score - expected_rrf) < 1e-6
            assert cand.fused_rank == idx

    def test_single_channel_semantic_only_scoring(self, seeded_vector_store, monkeypatch):
        """When lexical search produces zero candidates, semantic candidates receive proper rrf_score."""
        db_path = get_legal_kb_path()
        service = LegalRetrievalService(
            db_path=db_path,
            chroma_dir=seeded_vector_store.chroma_dir,
            embedding_model=seeded_vector_store.embedding_model,
            reranker=UnreadyReranker(),
        )

        # Monkeypatch lexical search to return empty candidates
        monkeypatch.setattr(service, "search_lexical_fts", lambda *args, **kwargs: [])

        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        resp = service.retrieve(req)

        assert len(resp.discovery_candidates) >= 1
        for idx, cand in enumerate(resp.discovery_candidates, start=1):
            # Semantic attributes populated
            assert cand.semantic_rank == idx
            assert cand.semantic_score is not None
            # Lexical attributes explicitly None (not fabricated)
            assert cand.lexical_rank is None
            assert cand.lexical_score is None
            # Consistent RRF formula: 1 / (60 + semantic_rank)
            expected_rrf = round(1.0 / (60 + cand.semantic_rank), 8)
            assert cand.rrf_score is not None
            assert abs(cand.rrf_score - expected_rrf) < 1e-6
            assert cand.fused_rank == idx


# ===========================================================================
# 10. B4.3.4.3-R / B4.3.4.3-R2 Safe Vector-Index Replacement & Atomic Activation Tests
# ===========================================================================


class TestSafeVectorIndexReplacement:
    """Verifies staging collection usage, atomic activation, durable pointer, and failure rollback."""

    def test_failed_index_replacement_preserves_old_collection(
        self, seeded_vector_store, monkeypatch
    ):
        """When indexing fails during embedding or document addition, the active collection is untouched."""
        active_before = seeded_vector_store.get_active_collection_name()
        coll = seeded_vector_store._get_collection(create_if_missing=False)
        assert coll.count() == 8
        manifest_before = seeded_vector_store.get_manifest()
        assert manifest_before is not None

        # Inject failure into embed_documents
        def fail_embed(texts):
            raise RuntimeError("Simulated failure during staging embedding")

        monkeypatch.setattr(seeded_vector_store.embedding_model, "embed_documents", fail_embed)

        db_path = get_legal_kb_path()
        with pytest.raises(RuntimeError) as exc_info:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Simulated failure" in str(exc_info.value)

        # Active collection is completely intact!
        assert seeded_vector_store.get_active_collection_name() == active_before
        coll_after = seeded_vector_store._get_collection(create_if_missing=False)
        assert coll_after.count() == 8
        manifest_after = seeded_vector_store.get_manifest()
        assert manifest_after.built_at == manifest_before.built_at

    def test_staging_collection_cleaned_up_on_failure(
        self, seeded_vector_store, monkeypatch
    ):
        """Failed staging collection is purged and does not leave orphaned collections."""
        def fail_embed(texts):
            raise RuntimeError("Simulated failure during staging embedding")

        monkeypatch.setattr(seeded_vector_store.embedding_model, "embed_documents", fail_embed)

        db_path = get_legal_kb_path()
        with pytest.raises(RuntimeError):
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)

        # Check no staging collections remain
        all_colls = [c.name for c in seeded_vector_store._client.list_collections()]
        assert seeded_vector_store.get_active_collection_name() in all_colls
        assert not any(name.startswith("staging_") for name in all_colls)

    def test_staging_insertion_failure_preserves_active_index(
        self, seeded_vector_store, monkeypatch
    ):
        """When insertion into the staging collection fails, active index remains intact and staging is purged."""
        active_before = seeded_vector_store.get_active_collection_name()
        manifest_before = seeded_vector_store.get_manifest()
        assert active_before is not None

        orig_create = seeded_vector_store._client.create_collection

        def fail_add_create_collection(*args, **kwargs):
            coll = orig_create(*args, **kwargs)
            if coll.name.startswith("staging_"):
                def fail_add(*a, **kw):
                    raise RuntimeError("Simulated failure during staging add()")
                coll.add = fail_add
            return coll

        monkeypatch.setattr(seeded_vector_store._client, "create_collection", fail_add_create_collection)

        db_path = get_legal_kb_path()
        with pytest.raises(RuntimeError) as exc_info:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Simulated failure during staging add" in str(exc_info.value)

        # 1. Active index pointer still points to active_before
        assert seeded_vector_store.get_active_collection_name() == active_before
        # 2. Manifest unchanged
        assert seeded_vector_store.get_manifest().built_at == manifest_before.built_at
        # 3. Active collection still has 8 provisions and is searchable
        coll = seeded_vector_store._get_collection(create_if_missing=False)
        assert coll.count() == 8
        results = seeded_vector_store.search("electronic records", limit=3)
        assert len(results) >= 1
        # 4. No staging collections left behind
        all_colls = [c.name for c in seeded_vector_store._client.list_collections()]
        assert not any(name.startswith("staging_") for name in all_colls)

    def test_staging_validation_failure_preserves_active_index(
        self, seeded_vector_store, monkeypatch
    ):
        """When staging collection fails validation, active index is untouched and staging is purged."""
        active_before = seeded_vector_store.get_active_collection_name()
        manifest_before = seeded_vector_store.get_manifest()

        # Monkeypatch validate_manifest to simulate validation failure on staging
        orig_validate = seeded_vector_store.validate_manifest

        def fail_validate(manifest, *args, **kwargs):
            if seeded_vector_store.get_active_collection_name() == active_before:
                raise IncompatibleIndexModelError("Simulated staging validation failure: dimension mismatch")
            return orig_validate(manifest, *args, **kwargs)

        monkeypatch.setattr(seeded_vector_store, "validate_manifest", fail_validate)

        db_path = get_legal_kb_path()
        with pytest.raises(IncompatibleIndexModelError) as exc:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Simulated staging validation failure" in str(exc.value)

        # Undo monkeypatch so subsequent search uses normal validation
        monkeypatch.undo()

        # Active index remains discoverable, usable, and untainted
        assert seeded_vector_store.get_active_collection_name() == active_before
        assert seeded_vector_store.get_manifest().built_at == manifest_before.built_at
        results = seeded_vector_store.search("certificate admissibility", limit=3)
        assert len(results) >= 1
        all_colls = [c.name for c in seeded_vector_store._client.list_collections()]
        assert not any(name.startswith("staging_") for name in all_colls)

    def test_activation_failure_preserves_active_index(
        self, seeded_vector_store, monkeypatch
    ):
        """When pointer activation fails (e.g. I/O swap failure), the previous active index remains bound."""
        active_before = seeded_vector_store.get_active_collection_name()
        manifest_before = seeded_vector_store.get_manifest()

        orig_replace = os.replace

        def fail_replace(src, dst):
            if "active_index" in str(dst):
                raise OSError("Simulated filesystem error during atomic pointer swap")
            return orig_replace(src, dst)

        monkeypatch.setattr(os, "replace", fail_replace)

        db_path = get_legal_kb_path()
        with pytest.raises(RuntimeError) as exc:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Vector index activation failed" in str(exc.value)

        # Undo monkeypatch before subsequent search
        monkeypatch.undo()

        # Previous active index pointer still intact
        assert seeded_vector_store.get_active_collection_name() == active_before
        assert seeded_vector_store.get_manifest().built_at == manifest_before.built_at
        results = seeded_vector_store.search("computer system damage", limit=3)
        assert len(results) >= 1

    def test_application_restart_after_successful_activation(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Active index selection survives application restart through durable pointer file."""
        db_path = get_legal_kb_path()
        # Initial boot and indexing
        store1 = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        manifest1 = store1.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)
        active1 = store1.get_active_collection_name()
        assert active1 is not None

        # Re-index to force replacement and activation of new generation
        manifest2 = store1.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        active2 = store1.get_active_collection_name()
        assert active2 != active1
        assert manifest2.built_at != manifest1.built_at

        # Verify durable pointer file exists on disk
        pointer_path = store1.get_active_pointer_path()
        assert pointer_path.exists()
        with open(pointer_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["active_collection_name"] == active2
        assert data["indexed_document_count"] == 8

        # Simulate Application Restart: Destroy store1 and construct fresh store2 instance
        del store1
        store2 = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        assert store2._client is None
        assert store2._collection is None

        # Discovery after restart
        assert store2.get_active_collection_name() == active2
        manifest_after_restart = store2.get_manifest()
        assert manifest_after_restart.built_at == manifest2.built_at
        assert manifest_after_restart.indexed_document_count == 8

        # Search immediately functional on restarted store
        results = store2.search("electronic records certificate", limit=3)
        assert len(results) >= 1
        assert results[0]["legal_id"].startswith("LEG-")

    def test_previous_index_remains_usable_after_consecutive_failed_replacements(
        self, seeded_vector_store, monkeypatch
    ):
        """Previous active index remains fully functional after multiple varied failure injections."""
        baseline_results = seeded_vector_store.search("electronic records admissibility", limit=3)
        baseline_ids = [r["legal_id"] for r in baseline_results]
        active_initial = seeded_vector_store.get_active_collection_name()
        db_path = get_legal_kb_path()

        # Failure 1: Embedding failure during staging
        def fail_embed(texts):
            raise RuntimeError("Failure 1: Embedding crash")

        monkeypatch.setattr(seeded_vector_store.embedding_model, "embed_documents", fail_embed)
        with pytest.raises(RuntimeError):
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        res1 = seeded_vector_store.search("electronic records admissibility", limit=3)
        assert [r["legal_id"] for r in res1] == baseline_ids
        monkeypatch.undo()

        # Failure 2: Staging validation failure (manifest hash mismatch)
        def fail_validate(manifest, *a, **kw):
            raise IncompatibleIndexModelError("Failure 2: Manifest validation rejected")

        monkeypatch.setattr(seeded_vector_store, "validate_manifest", fail_validate)
        with pytest.raises(IncompatibleIndexModelError):
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        monkeypatch.undo()
        res2 = seeded_vector_store.search("electronic records admissibility", limit=3)
        assert [r["legal_id"] for r in res2] == baseline_ids

        # Failure 3: Activation pointer I/O failure
        def fail_pointer_replace(src, dst):
            if "active_index" in str(dst):
                raise OSError("Failure 3: Disk write error")
            return os.replace(src, dst)

        monkeypatch.setattr(os, "replace", fail_pointer_replace)
        with pytest.raises(RuntimeError):
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        monkeypatch.undo()
        res3 = seeded_vector_store.search("electronic records admissibility", limit=3)
        assert [r["legal_id"] for r in res3] == baseline_ids

        # Finally: Successful replacement works and transitions cleanly
        manifest_new = seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        active_new = seeded_vector_store.get_active_collection_name()
        assert active_new != active_initial
        res_new = seeded_vector_store.search("electronic records admissibility", limit=3)
        assert len(res_new) >= 1

    def test_post_swap_manifest_verification_failure_rolls_back_pointer(
        self, seeded_vector_store, monkeypatch
    ):
        """When manifest verification fails after pointer swap, pointer is rolled back and old index preserved."""
        active_before = seeded_vector_store.get_active_collection_name()
        manifest_before = seeded_vector_store.get_manifest()
        db_path = get_legal_kb_path()

        # Monkeypatch get_manifest so it fails only during post-activation check
        orig_get_manifest = seeded_vector_store.get_manifest

        def fail_on_post_swap_check(collection=None):
            if collection is None:
                current_active = seeded_vector_store.get_active_collection_name()
                if current_active != active_before:
                    raise RuntimeError("Simulated manifest corruption detected post-swap")
            return orig_get_manifest(collection=collection)

        monkeypatch.setattr(seeded_vector_store, "get_manifest", fail_on_post_swap_check)

        with pytest.raises(RuntimeError) as exc_info:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Successfully rolled back to previous index" in str(exc_info.value)

        monkeypatch.undo()

        # 1. Active pointer restored to active_before
        assert seeded_vector_store.get_active_collection_name() == active_before
        assert seeded_vector_store.get_manifest().built_at == manifest_before.built_at

        # 2. Previous index is fully searchable
        results = seeded_vector_store.search("electronic records certificate", limit=3)
        assert len(results) >= 1

        # 3. New instance after restart discovers and uses active_before
        store_restarted = LegalVectorStore(
            chroma_dir=seeded_vector_store.chroma_dir,
            embedding_model=seeded_vector_store.embedding_model,
        )
        assert store_restarted.get_active_collection_name() == active_before
        assert store_restarted.get_manifest().built_at == manifest_before.built_at

    def test_post_swap_collection_lookup_failure_rolls_back_pointer(
        self, seeded_vector_store, monkeypatch
    ):
        """When collection lookup fails after pointer swap, pointer is rolled back and old index preserved."""
        active_before = seeded_vector_store.get_active_collection_name()
        manifest_before = seeded_vector_store.get_manifest()
        db_path = get_legal_kb_path()

        # Monkeypatch _get_collection so it fails only on post-activation lookup of target collection
        orig_get_collection = seeded_vector_store._get_collection

        def fail_on_post_swap_lookup(create_if_missing=False):
            current_active = seeded_vector_store.get_active_collection_name()
            if current_active != active_before:
                raise RuntimeError("Simulated failure during post-activation collection resolution")
            return orig_get_collection(create_if_missing=create_if_missing)

        monkeypatch.setattr(seeded_vector_store, "_get_collection", fail_on_post_swap_lookup)

        with pytest.raises(RuntimeError) as exc_info:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Successfully rolled back to previous index" in str(exc_info.value)

        monkeypatch.undo()

        # Active pointer restored and searchable
        assert seeded_vector_store.get_active_collection_name() == active_before
        assert seeded_vector_store.get_manifest().built_at == manifest_before.built_at
        results = seeded_vector_store.search("computer system damage", limit=3)
        assert len(results) >= 1

    def test_rollback_failure_preserves_both_collections(
        self, seeded_vector_store, monkeypatch
    ):
        """If rollback itself fails, both previous and new collections are preserved (never delete referenced index)."""
        active_before = seeded_vector_store.get_active_collection_name()
        db_path = get_legal_kb_path()

        # 1. Cause post-activation verification to fail
        orig_get_manifest = seeded_vector_store.get_manifest

        def fail_manifest(collection=None):
            if collection is None and seeded_vector_store.get_active_collection_name() != active_before:
                raise RuntimeError("Post-activation verification failure")
            return orig_get_manifest(collection=collection)

        monkeypatch.setattr(seeded_vector_store, "get_manifest", fail_manifest)

        # 2. Cause rollback pointer write to fail
        orig_atomic_write = seeded_vector_store._atomic_write_pointer
        write_count = 0

        def fail_on_rollback_write(data):
            nonlocal write_count
            write_count += 1
            if write_count >= 2:  # First write is activation swap, second is rollback
                raise OSError("Simulated disk I/O error during pointer rollback")
            return orig_atomic_write(data)

        monkeypatch.setattr(seeded_vector_store, "_atomic_write_pointer", fail_on_rollback_write)

        with pytest.raises(RuntimeError) as exc_info:
            seeded_vector_store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "CRITICAL: Index activation failed" in str(exc_info.value)
        assert "Both collections" in str(exc_info.value)

        monkeypatch.undo()

        # Both collections must still exist in ChromaDB!
        all_colls = [c.name for c in seeded_vector_store._client.list_collections()]
        assert active_before in all_colls
        # There should be 2 collections (active_before and target_active_name)
        assert len(all_colls) >= 2


# ===========================================================================
# 11. B4.3.4.3-R Manifest Completeness & Strict Errors
# ===========================================================================


class TestManifestCompletenessAndErrors:
    """Verifies manifest validation for revisions/hashes, and typed exceptions for missing/corrupt manifests."""

    def test_manifest_revision_validation(self, seeded_vector_store):
        """Manifest validation detects model revision mismatch."""
        manifest = seeded_vector_store.get_manifest()
        assert manifest is not None

        # None matches None
        seeded_vector_store.validate_manifest(manifest, expected_model_revision=None)

        # Specific revision mismatch raises IncompatibleIndexModelError
        with pytest.raises(IncompatibleIndexModelError) as exc:
            seeded_vector_store.validate_manifest(manifest, expected_model_revision="v2.5.0")
        assert "revision mismatch" in str(exc.value)

    def test_manifest_artifact_hash_validation(self, seeded_vector_store):
        """Manifest validation detects artifact hash mismatch."""
        manifest = seeded_vector_store.get_manifest()
        assert manifest is not None

        # None matches None
        seeded_vector_store.validate_manifest(manifest, expected_artifact_hash=None)

        # Specific hash mismatch raises IncompatibleIndexModelError
        with pytest.raises(IncompatibleIndexModelError) as exc:
            seeded_vector_store.validate_manifest(manifest, expected_artifact_hash="deadbeef1234")
        assert "artifact hash mismatch" in str(exc.value)

    def test_manifest_absent_error_on_missing_metadata(self, temp_chroma_dir, fake_embedding_model):
        """A collection created without manifest metadata raises ManifestAbsentError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        # Create raw collection without manifest_json
        client.create_collection("legal_provisions_v1", metadata={"hnsw:space": "cosine"})

        with pytest.raises(ManifestAbsentError):
            store.get_manifest()

    def test_manifest_malformed_error_on_corrupt_json(self, temp_chroma_dir, fake_embedding_model):
        """A collection with corrupted JSON in manifest_json raises ManifestMalformedError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(
            "legal_provisions_v1",
            metadata={"manifest_json": "NOT_VALID_JSON{{"},
        )

        with pytest.raises(ManifestMalformedError):
            store.get_manifest()

    def test_service_degrades_gracefully_on_manifest_error(self, temp_chroma_dir, fake_embedding_model):
        """Service catches LegalIndexError (e.g. ManifestMalformedError) and gracefully degrades to lexical."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(
            "legal_provisions_v1",
            metadata={"manifest_json": "{corrupt-manifest}"},
        )

        service = LegalRetrievalService(
            chroma_dir=temp_chroma_dir,
            embedding_model=fake_embedding_model,
        )

        resp = service.retrieve(LegalRetrievalRequest(raw_query="admissibility of electronic records"))
        assert resp.provenance["semantic_retrieval_executed"] is False
        assert any("manifest" in r.lower() for r in resp.provenance["degraded_reasons"])
        assert len(resp.discovery_candidates) >= 1


# ===========================================================================
# 12. B4.3.4.3-R Cosine Similarity Semantics Tests
# ===========================================================================


class TestCosineSimilaritySemantics:
    """Verifies conversion from Chroma cosine distance (1 - cos) to true cosine similarity (1 - D)."""

    def test_cosine_similarity_distance_conversion(self, seeded_vector_store):
        """Similarity score equals 1.0 - distance clamped to [-1.0, 1.0]."""
        results = seeded_vector_store.search("electronic records evidence certificate", limit=5)
        assert len(results) >= 1

        for r in results:
            dist = r["distance"]
            score = r["score"]
            expected = max(-1.0, min(1.0, round(1.0 - dist, 6)))
            assert abs(score - expected) < 1e-6
            assert -1.0 <= score <= 1.0


# ===========================================================================
# 13. B4.3.4.3-R4 Strict Durable Active-Pointer Resolution Tests
# ===========================================================================


class TestStrictDurablePointerResolution:
    """
    Verifies strict durable active-pointer resolution according to Milestone B4.3.4.3-R4:
    1. Pointer absent + legacy collection exists -> resolves legacy collection name.
    2. Pointer absent + no legacy collection -> returns None / LegalIndexNotBuiltError.
    3. Pointer exists + valid collection -> resolves exact pointed collection.
    4. Pointer exists + missing collection -> raises ActiveIndexCollectionMissingError (no legacy fallback).
    5. Pointer exists + malformed JSON -> raises ManifestMalformedError (no legacy fallback).
    6. Pointer exists + missing/empty active_collection_name -> raises ManifestMalformedError (no legacy fallback).
    7. Pointer file unreadable (OS/permission error) -> raises controlled ManifestMalformedError (no fallback) and aborts index_corpus.
    8. Restarted instance with pointer referencing missing collection -> propagates error without legacy fallback.
    """

    def test_pointer_absent_legacy_collection_exists_resolves_legacy(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer absent and legacy collection exists resolves legacy collection."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        # Create unpointered legacy collection
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        pointer_path = store.get_active_pointer_path()
        assert not pointer_path.exists()

        # Resolves legacy collection
        assert store.get_active_collection_name() == LegalVectorStore.DEFAULT_COLLECTION_NAME
        assert store.active_collection_name == LegalVectorStore.DEFAULT_COLLECTION_NAME
        coll = store._get_collection(create_if_missing=False)
        assert coll.name == LegalVectorStore.DEFAULT_COLLECTION_NAME

    def test_pointer_absent_no_legacy_collection_returns_not_built(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer absent and no collections exist returns None and raises LegalIndexNotBuiltError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        pointer_path = store.get_active_pointer_path()
        assert not pointer_path.exists()

        assert store.get_active_collection_name() is None
        assert store.active_collection_name is None
        with pytest.raises(LegalIndexNotBuiltError):
            store._get_collection(create_if_missing=False)

    def test_pointer_exists_valid_collection_resolves_exact_collection(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer exists referencing valid collection resolves exactly that collection."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        # Create legacy collection AND custom target collection
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        target_name = "custom_legal_coll_pointed"
        client.create_collection(
            name=target_name,
            metadata={"hnsw:space": "cosine"},
        )

        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": target_name, "version": "1.0"}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        assert store.get_active_collection_name() == target_name
        assert store.active_collection_name == target_name
        coll = store._get_collection(create_if_missing=False)
        assert coll.name == target_name

    def test_pointer_exists_missing_collection_raises_typed_error_no_fallback(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer exists referencing missing collection raises ActiveIndexCollectionMissingError, never falling back."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        # Create legacy collection
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

        missing_target = "non_existent_collection_xyz"
        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": missing_target}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        with pytest.raises(ActiveIndexCollectionMissingError) as exc_info:
            store.get_active_collection_name()
        assert missing_target in str(exc_info.value)

        with pytest.raises(ActiveIndexCollectionMissingError) as exc_info2:
            store._get_collection(create_if_missing=False)
        assert missing_target in str(exc_info2.value)

        # Even with create_if_missing=True, it MUST NOT create or fallback to legacy collection
        with pytest.raises(ActiveIndexCollectionMissingError):
            store._get_collection(create_if_missing=True)

    def test_pointer_exists_malformed_json_raises_typed_error_no_fallback(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer exists with malformed JSON raises ManifestMalformedError, never falling back to legacy collection."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

        pointer_path = store.get_active_pointer_path()
        pointer_path.write_text("{ unclosed json: [1, 2,", encoding="utf-8")

        with pytest.raises(ManifestMalformedError) as exc_info:
            store.get_active_collection_name()
        assert "malformed JSON" in str(exc_info.value)

        with pytest.raises(ManifestMalformedError):
            store._get_collection(create_if_missing=False)

    def test_pointer_exists_missing_collection_name_raises_typed_error(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Pointer exists with missing/empty active_collection_name or non-dict raises ManifestMalformedError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        pointer_path = store.get_active_pointer_path()

        bad_payloads = [
            {},
            {"active_collection_name": ""},
            {"active_collection_name": "   "},
            {"active_collection_name": None},
            ["not", "a", "dict"],
            "raw string",
        ]

        for payload in bad_payloads:
            pointer_path.write_text(json.dumps(payload), encoding="utf-8")
            with pytest.raises(ManifestMalformedError):
                store.get_active_collection_name()
            with pytest.raises(ManifestMalformedError):
                store._get_collection(create_if_missing=False)

    def test_pointer_file_unreadable_raises_controlled_error(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Unreadable pointer file raises controlled ManifestMalformedError and aborts index_corpus before staging."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(
            name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

        pointer_path = store.get_active_pointer_path()
        pointer_path.write_text(
            json.dumps({"active_collection_name": LegalVectorStore.DEFAULT_COLLECTION_NAME}),
            encoding="utf-8",
        )

        orig_open = open

        def unreadable_open(file, *args, **kwargs):
            if str(file) == str(pointer_path):
                raise PermissionError("Simulated filesystem permission denied on active_index.json")
            return orig_open(file, *args, **kwargs)

        monkeypatch.setattr("builtins.open", unreadable_open)

        with pytest.raises(ManifestMalformedError) as exc_info:
            store.get_active_collection_name()
        assert "Cannot read durable active index pointer" in str(exc_info.value)

        monkeypatch.undo()

        # In index_corpus, if pointer_path.read_bytes fails, must raise ManifestMalformedError before staging
        orig_read_bytes = Path.read_bytes

        def unreadable_read_bytes(path_self):
            if str(path_self) == str(pointer_path):
                raise OSError("Simulated I/O read failure on active_index.json")
            return orig_read_bytes(path_self)

        monkeypatch.setattr(Path, "read_bytes", unreadable_read_bytes)

        db_path = get_legal_kb_path()
        with pytest.raises(ManifestMalformedError) as exc_info2:
            store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)
        assert "Cannot read existing active pointer file" in str(exc_info2.value)

        # No staging collections were created
        all_colls = [c.name for c in client.list_collections()]
        assert not any(name.startswith("staging_") for name in all_colls)

    def test_restarted_instance_propagates_missing_collection_error_no_fallback(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """A restarted instance with a pointer referencing a missing collection propagates error without fallback."""
        store1 = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        db_path = get_legal_kb_path()
        store1.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)

        active_coll_name = store1.get_active_collection_name()
        assert active_coll_name is not None

        # Create legacy collection to verify no silent fallback happens
        client1 = store1._get_client()
        if active_coll_name != LegalVectorStore.DEFAULT_COLLECTION_NAME:
            client1.get_or_create_collection(
                name=LegalVectorStore.DEFAULT_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )

        # Delete the pointed active collection from ChromaDB
        client1.delete_collection(active_coll_name)

        # Restart instance: instantiate a new LegalVectorStore on the same directory
        del store1
        store2 = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        with pytest.raises(ActiveIndexCollectionMissingError) as exc_info:
            store2.get_active_collection_name()
        assert active_coll_name in str(exc_info.value)

        with pytest.raises(ActiveIndexCollectionMissingError):
            store2._get_collection(create_if_missing=False)

        with pytest.raises(ActiveIndexCollectionMissingError):
            store2.search("electronic records", limit=3)


# ===========================================================================
# 14. B4.3.4.3-R4 Chroma Exception Classification Correction Tests
# ===========================================================================


class TestChromaExceptionClassification:
    """
    Verifies precise Chroma exception classification according to B4.3.4.3-R4 corrections:
    1. In get_active_collection_name():
       - Storage/client failure on client.get_collection() propagates without reclassification.
       - Failure on client.get_collection() followed by failure on client.list_collections()
         propagates the storage/client failure, NEVER becoming ActiveIndexCollectionMissingError.
       - Confirmed collection absence (NotFoundError + confirmed absent from list_collections)
         correctly raises ActiveIndexCollectionMissingError.
    2. In _get_collection():
       - Non-not-found Chroma storage/client errors propagate directly without being converted
         to ActiveIndexCollectionMissingError.
       - Confirmed not-found errors raise ActiveIndexCollectionMissingError when pointer exists.
    3. In pointer-absent legacy fallback:
       - Confirmed absence of legacy collection returns None.
       - Storage/client failures propagate without returning None.
    """

    def test_helper_is_chroma_not_found_error_classification(self):
        """is_chroma_not_found_error strictly classifies only chromadb.errors.NotFoundError as True."""
        # Authoritative collection-not-found signal
        assert is_chroma_not_found_error(ce.NotFoundError("Collection [test] does not exist")) is True

        # Negative cases: unrelated ValueError and generic ChromaError exceptions must return False
        assert is_chroma_not_found_error(ValueError("collection does not exist")) is False
        assert is_chroma_not_found_error(ValueError("resource not found")) is False
        assert is_chroma_not_found_error(ce.ChromaError("collection does not exist")) is False
        assert is_chroma_not_found_error(ce.ChromaError("Collection not found")) is False

        # Negative cases: Storage / Client / System failures must return False
        assert is_chroma_not_found_error(ce.InternalError("Database disk image is malformed")) is False
        assert is_chroma_not_found_error(sqlite3.OperationalError("database is locked")) is False
        assert is_chroma_not_found_error(RuntimeError("Storage disk I/O failure")) is False
        assert is_chroma_not_found_error(PermissionError("Access denied")) is False

    def test_pointer_exists_storage_failure_on_get_collection_propagates(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Storage/client failure on get_collection propagates without becoming ActiveIndexCollectionMissingError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()

        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": "target_active_coll"}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        # Simulate storage failure (e.g. SQLite database locked or disk corruption)
        def fail_get_collection(name, *args, **kwargs):
            raise sqlite3.OperationalError("database is locked (simulated storage failure)")

        monkeypatch.setattr(client, "get_collection", fail_get_collection)

        with pytest.raises(sqlite3.OperationalError) as exc_info:
            store.get_active_collection_name()
        assert "database is locked" in str(exc_info.value)

        with pytest.raises(sqlite3.OperationalError):
            store._get_collection(create_if_missing=False)

    def test_pointer_exists_get_and_list_failure_propagates_storage_error(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Failure of get_collection followed by failure of list_collections propagates storage error without reclassification."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()

        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": "target_coll"}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        # get_collection raises NotFoundError, but list_collections ALSO fails with storage error
        def fail_get_collection(name, *args, **kwargs):
            raise ce.NotFoundError("Collection [target_coll] does not exist")

        def fail_list_collections(*args, **kwargs):
            raise sqlite3.OperationalError("database disk image is malformed (simulated)")

        monkeypatch.setattr(client, "get_collection", fail_get_collection)
        monkeypatch.setattr(client, "list_collections", fail_list_collections)

        # Must propagate sqlite3.OperationalError from list_collections, NOT ActiveIndexCollectionMissingError!
        with pytest.raises(sqlite3.OperationalError) as exc_info:
            store.get_active_collection_name()
        assert "database disk image is malformed" in str(exc_info.value)

    def test_get_collection_preserves_non_not_found_chroma_errors(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """In _get_collection(), non-not-found Chroma errors are preserved and not converted to ActiveIndexCollectionMissingError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()

        target_coll = "valid_pointed_coll"
        client.create_collection(name=target_coll, metadata={"hnsw:space": "cosine"})

        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": target_coll}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        # First verify get_active_collection_name resolves target_coll
        assert store.get_active_collection_name() == target_coll

        # Now monkeypatch get_collection to simulate an InternalError during _get_collection
        orig_get_coll = client.get_collection

        def fail_get_collection(name, *args, **kwargs):
            if name == target_coll:
                raise ce.InternalError("Simulated internal storage/HNSW corruption")
            return orig_get_coll(name, *args, **kwargs)

        monkeypatch.setattr(client, "get_collection", fail_get_collection)
        store._collection = None

        with pytest.raises(ce.InternalError) as exc_info:
            store._get_collection(create_if_missing=False)
        assert "Simulated internal storage/HNSW corruption" in str(exc_info.value)

    def test_pointer_absent_legacy_fallback_propagates_storage_failures(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """When pointer is absent, storage/client failures propagate without returning None."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        pointer_path = store.get_active_pointer_path()
        assert not pointer_path.exists()

        def fail_get_collection(name, *args, **kwargs):
            raise sqlite3.OperationalError("database is locked (storage failure during legacy probe)")

        monkeypatch.setattr(client, "get_collection", fail_get_collection)

        # Must raise sqlite3.OperationalError, NOT return None
        with pytest.raises(sqlite3.OperationalError) as exc_info:
            store.get_active_collection_name()
        assert "database is locked" in str(exc_info.value)

        with pytest.raises(sqlite3.OperationalError):
            store._get_collection(create_if_missing=False)

    def test_pointer_absent_confirmed_absence_returns_none(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """When pointer is absent and legacy collection is confirmed absent, returns None."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        pointer_path = store.get_active_pointer_path()
        assert not pointer_path.exists()

        # Chroma has no collections; get_collection raises NotFoundError
        assert store.get_active_collection_name() is None
        with pytest.raises(LegalIndexNotBuiltError):
            store._get_collection(create_if_missing=False)

    def test_pointer_exists_confirmed_missing_collection_raises_active_index_collection_missing_error(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """When pointer exists and collection absence is confirmed, raises ActiveIndexCollectionMissingError."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()
        client.create_collection(name="some_other_collection", metadata={"hnsw:space": "cosine"})

        pointer_path = store.get_active_pointer_path()
        pointer_data = {"active_collection_name": "strictly_missing_collection"}
        pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")

        with pytest.raises(ActiveIndexCollectionMissingError) as exc_info:
            store.get_active_collection_name()
        assert "strictly_missing_collection" in str(exc_info.value)

        with pytest.raises(ActiveIndexCollectionMissingError):
            store._get_collection(create_if_missing=False)


# ===========================================================================
# 15. B4.3.4.3 Final Targeted Corrections Tests
# ===========================================================================


class TestVectorStoreFinalCorrections:
    """
    Verifies targeted corrections for B4.3.4.3:
    1. is_indexed() exception handling:
       - Returns False for expected index-unavailable or invalid conditions:
         LegalIndexNotBuiltError, ManifestAbsentError, ManifestMalformedError,
         IncompatibleIndexModelError, ActiveIndexCollectionMissingError.
       - Propagates ChromaDB storage failures, filesystem errors, and permission errors.
    2. _sync_directory() error handling:
       - Safely handles unsupported directory fsync operations (EINVAL, ENOTSUP, ENOSYS).
       - Propagates genuine I/O errors (EIO) and permission errors (EACCES/EPERM).
    3. Successful replacement retirement invariant:
       - Confirms old collection remains available throughout build, swap, and verification.
       - Confirms old collection is retired only after successful verification.
       - Confirms retired collection is absent after retirement.
       - Confirms fresh instance can resolve and search new index after restart.
    """

    def test_is_indexed_genuinely_absent_returns_false(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """A genuinely absent index returns False without raising."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        assert store.is_indexed() is False

    def test_is_indexed_incompatible_or_malformed_returns_false(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """Incompatible or malformed indices return False without propagating."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        client = store._get_client()

        # 1. Missing manifest metadata -> ManifestAbsentError -> False
        client.create_collection("legal_provisions_v1", metadata={"hnsw:space": "cosine"})
        store._collection = None
        assert store.is_indexed() is False

        # 2. Corrupt manifest JSON -> ManifestMalformedError -> False
        coll = client.get_collection("legal_provisions_v1")
        coll.modify(metadata={"manifest_json": "corrupted json{"})
        store._collection = None
        assert store.is_indexed() is False

        # 3. Incompatible model dimension -> IncompatibleIndexModelError -> False
        coll.modify(metadata={
            "corpus_manifest_hash": "dummy_hash",
            "embedding_dimension": 9999,
            "indexed_document_count": 8,
        })
        store._collection = None
        assert store.is_indexed() is False

        # 4. Active pointer referencing missing collection -> ActiveIndexCollectionMissingError -> False
        ptr_path = store.get_active_pointer_path()
        ptr_path.write_text(json.dumps({"active_collection_name": "non_existent_coll"}), encoding="utf-8")
        store._collection = None
        assert store.is_indexed() is False

    def test_is_indexed_chroma_storage_error_propagates(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """ChromaDB storage failures propagate from is_indexed() instead of returning False."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        def mock_get_manifest(*args, **kwargs):
            raise sqlite3.OperationalError("database disk image is malformed (simulated Chroma SQLite error)")

        monkeypatch.setattr(store, "get_manifest", mock_get_manifest)

        with pytest.raises(sqlite3.OperationalError) as exc_info:
            store.is_indexed()
        assert "database disk image is malformed" in str(exc_info.value)

        def mock_chroma_internal(*args, **kwargs):
            raise ce.InternalError("Chroma backend internal failure")

        monkeypatch.setattr(store, "get_manifest", mock_chroma_internal)
        with pytest.raises(ce.InternalError):
            store.is_indexed()

    def test_is_indexed_filesystem_and_permission_errors_propagate(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Filesystem I/O and permission errors propagate from is_indexed()."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        def mock_permission_error(*args, **kwargs):
            raise PermissionError("Access denied to Chroma storage")

        monkeypatch.setattr(store, "get_manifest", mock_permission_error)
        with pytest.raises(PermissionError) as exc_info:
            store.is_indexed()
        assert "Access denied" in str(exc_info.value)

        def mock_io_error(*args, **kwargs):
            raise OSError(errno.EIO, "Physical disk I/O error on Chroma storage device")

        monkeypatch.setattr(store, "get_manifest", mock_io_error)
        with pytest.raises(OSError) as exc_info2:
            store.is_indexed()
        assert exc_info2.value.errno == errno.EIO

    def test_sync_directory_unsupported_fsync_handled_safely(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Unsupported directory fsync operations (EINVAL, ENOTSUP, ENOSYS) are ignored safely."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        # Simulate platform with O_DIRECTORY and fsync
        monkeypatch.setattr(os, "O_DIRECTORY", 0x10000, raising=False)
        monkeypatch.setattr(os, "open", lambda path, flags: 42)
        monkeypatch.setattr(os, "close", lambda fd: None)

        unsupported_codes = [
            errno.EINVAL,
            errno.ENOTSUP,
            getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
            errno.ENOSYS,
        ]
        for err_code in unsupported_codes:
            def mock_fsync_unsupported(fd, c=err_code):
                raise OSError(c, f"Unsupported operation code {c}")

            monkeypatch.setattr(os, "fsync", mock_fsync_unsupported)
            # Must return safely without raising
            store._sync_directory(temp_chroma_dir)

        # Also verify when open() raises unsupported error
        def mock_open_unsupported(path, flags):
            raise OSError(errno.ENOTSUP, "O_DIRECTORY not supported by filesystem")

        monkeypatch.setattr(os, "open", mock_open_unsupported)
        store._sync_directory(temp_chroma_dir)

    def test_sync_directory_genuine_io_failure_propagates(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Genuine filesystem I/O errors (EIO) during directory fsync propagate."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        monkeypatch.setattr(os, "O_DIRECTORY", 0x10000, raising=False)
        monkeypatch.setattr(os, "open", lambda path, flags: 42)
        monkeypatch.setattr(os, "close", lambda fd: None)

        def mock_fsync_io_error(fd):
            raise OSError(errno.EIO, "Physical disk I/O error during directory sync")

        monkeypatch.setattr(os, "fsync", mock_fsync_io_error)

        with pytest.raises(OSError) as exc_info:
            store._sync_directory(temp_chroma_dir)
        assert exc_info.value.errno == errno.EIO

    def test_sync_directory_permission_failure_propagates(
        self, temp_chroma_dir, fake_embedding_model, monkeypatch
    ):
        """Permission errors (EACCES/EPERM) during directory open/fsync propagate."""
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        monkeypatch.setattr(os, "O_DIRECTORY", 0x10000, raising=False)

        def mock_open_permission_denied(path, flags):
            raise PermissionError(errno.EACCES, "Permission denied opening directory")

        monkeypatch.setattr(os, "open", mock_open_permission_denied)

        with pytest.raises(PermissionError) as exc_info:
            store._sync_directory(temp_chroma_dir)
        assert exc_info.value.errno == errno.EACCES

    def test_successful_replacement_retires_previous_collection_invariant(
        self, temp_chroma_dir, fake_embedding_model
    ):
        """
        Confirms atomic index replacement retirement invariants:
        1. Build initial valid index.
        2. Record its active collection name.
        3. Force a successful replacement.
        4. Confirm new active pointer references new collection.
        5. Confirm new collection contains exactly eight provisions.
        6. Confirm new manifest is valid and corresponds to expected corpus.
        7. Confirm previous collection is retired only after successful activation and verification.
        8. Confirm previous collection is absent after successful retirement.
        9. Confirm fresh LegalVectorStore instance can resolve and search new index after restart.
        """
        db_path = get_legal_kb_path()
        store = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)

        # 1. Build an initial valid index
        manifest1 = store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH)
        assert manifest1.indexed_document_count == 8

        # 2. Record its active collection name
        initial_active = store.get_active_collection_name()
        assert initial_active is not None

        client = store._get_client()
        initial_coll = client.get_collection(initial_active)
        assert initial_coll.count() == 8

        # 7. Instrument retirement to confirm previous collection is retired ONLY AFTER
        # successful activation and verification.
        orig_delete_collection = client.delete_collection
        retirement_checked = False

        def spy_delete_collection(name, *args, **kwargs):
            nonlocal retirement_checked
            if name == initial_active:
                # At the exact moment initial_active is retired:
                # a) The active pointer MUST already reference the new collection
                current_pointer_active = store.get_active_collection_name()
                assert current_pointer_active != initial_active
                assert current_pointer_active is not None

                # b) The new collection MUST already exist and contain exactly 8 provisions
                new_coll = client.get_collection(current_pointer_active)
                assert new_coll.count() == 8

                # c) The new manifest MUST already be valid
                manifest_now = store.get_manifest()
                assert manifest_now.indexed_document_count == 8
                store.validate_manifest(manifest_now)

                # d) The previous collection MUST still exist right before this delete call
                existing_before_delete = [c.name for c in client.list_collections()]
                assert initial_active in existing_before_delete

                retirement_checked = True

            return orig_delete_collection(name, *args, **kwargs)

        client.delete_collection = spy_delete_collection

        # 3. Force a successful replacement
        manifest2 = store.index_corpus(db_path_or_conn=db_path, corpus_path=CORPUS_PATH, force=True)

        # 4. Confirm the new active pointer references the new collection
        new_active = store.get_active_collection_name()
        assert new_active != initial_active
        assert new_active is not None

        # Confirm retirement timing was verified by the spy
        assert retirement_checked is True

        # 5. Confirm the new collection contains exactly eight provisions
        new_coll = client.get_collection(new_active)
        assert new_coll.count() == 8

        # 6. Confirm the new manifest is valid and corresponds to the expected corpus
        assert manifest2.indexed_document_count == 8
        store.validate_manifest(manifest2)
        corpus_hash = compute_corpus_manifest_hash(CORPUS_PATH)
        assert manifest2.corpus_manifest_hash == corpus_hash

        # 8. Confirm the previous collection is absent after successful retirement
        existing_names = [c.name for c in client.list_collections()]
        assert initial_active not in existing_names
        assert new_active in existing_names

        with pytest.raises(Exception) as exc_info:
            client.get_collection(initial_active)
        assert is_chroma_not_found_error(exc_info.value)

        # 9. Confirm a fresh LegalVectorStore instance can resolve and search the new index after restart
        del store
        store_restarted = LegalVectorStore(chroma_dir=temp_chroma_dir, embedding_model=fake_embedding_model)
        assert store_restarted.get_active_collection_name() == new_active

        manifest_restarted = store_restarted.get_manifest()
        assert manifest_restarted.corpus_manifest_hash == corpus_hash
        assert manifest_restarted.indexed_document_count == 8

        search_results = store_restarted.search("unauthorized computer damage", limit=3)
        assert len(search_results) >= 1
        assert search_results[0]["legal_id"].startswith("LEG-")
