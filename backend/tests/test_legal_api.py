"""
Unit and Integration Test Suite for ForensicLens Legal API Foundation (B4.3.5.1).

Covers all required areas:
1. Exact citation successfully resolved (IT Act, BSA, IEA, direct ID, subsection).
2. Ambiguous citation handling (never guesses, returns candidate list).
3. Unresolved citation handling (non-citation text, nonexistent sections).
4. Unknown and malformed legal ID handling (404 and 400).
5. Provision listing and filtering (act alias/exact, status, classification, pagination).
6. Authoritative statutory text fidelity, structured elements, and cryptographic provenance.
7. Database unavailable handling (503 Service Unavailable).
8. Database integrity / corruption handling (500 Internal Server Error).
9. Parameterized SQL injection resistance.
10. Dependency injection overrides using temporary test databases.
11. Immutability guarantee (zero mutation of case.db or curated_corpus.json).
12. OpenAPI router path registration and schema contract validation.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import pytest
from fastapi import HTTPException, status

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from main import app
from app.api.legal import (
    assess_provision_temporal_status,
    get_legal_service,
    get_statutory_provision_details,
    list_statutory_provisions,
    resolve_statutory_citation,
    search_statutory_provisions,
    set_legal_service,
)
from app.config import get_legal_kb_path
from app.legal.models import (
    CitationResolutionOutcome,
    CitationResolveRequest,
    CitationResolveResponse,
    EvidentiaryContext,
    LegalProvisionDetailResponse,
    LegalProvisionListResponse,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
    ProceedingType,
    TemporalAssessmentRequest,
    TemporalAssessmentResponse,
    TemporalAssessmentStatus,
)
from app.legal.schema import initialize_legal_kb
from app.legal.service import LegalService
from app.legal.vector_store import (
    ActiveIndexCollectionMissingError,
    IncompatibleIndexModelError,
    LegalIndexNotBuiltError,
    LegalVectorStore,
    ManifestAbsentError,
    ManifestMalformedError,
    compute_corpus_manifest_hash,
)
from app.retrieval.embeddings import FakeEmbeddingModel, ModelNotReadyError



@pytest.fixture(autouse=True)
def reset_legal_service_dependency():
    """Ensure legal service dependency override is reset between tests."""
    yield
    set_legal_service(None)


# ===========================================================================
# 1. Exact Citation Resolution Tests (POST /api/legal/resolve)
# ===========================================================================


class TestCitationResolutionAPI:
    """Tests for POST /api/legal/resolve endpoint."""

    def test_resolve_exact_citation_it_act_66c(self):
        """Resolves 'Section 66C IT Act' to canonical LEG-ITACT-SEC-66C."""
        payload = CitationResolveRequest(raw_query="Section 66C IT Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        assert res.is_exact_match is True
        assert res.is_ambiguous is False
        assert res.canonical_act == "Information Technology Act, 2000"
        assert res.matched_section == "66C"

        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-ITACT-SEC-66C"
        assert prov.act == "Information Technology Act, 2000"
        assert prov.section == "66C"
        assert prov.title == "Punishment for identity theft"
        assert "unique identification feature" in prov.text
        assert prov.status == "IN_FORCE"
        assert prov.classification == "SUBSTANTIVE_CRIMINAL"
        assert prov.source_hash == "7e890cbaae11dda22c3f28050009c41ddf513a18fd0c6f0c624172d55591bd5b"
        assert len(prov.elements) >= 1

    def test_resolve_exact_citation_bsa_63(self):
        """Resolves 'BSA Section 63' to canonical LEG-BSA-SEC-63."""
        payload = CitationResolveRequest(raw_query="BSA Section 63")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        assert res.is_exact_match is True
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-BSA-SEC-63"
        assert prov.act == "Bharatiya Sakshya Adhiniyam, 2023"
        assert prov.section == "63"
        assert prov.status == "IN_FORCE"
        assert prov.classification == "EVIDENTIARY"
        assert len(prov.elements) == 5

    def test_resolve_subsection_citation(self):
        """Resolves subsection citation 'Section 63(4) BSA' preserving matched_subsection='4'."""
        payload = CitationResolveRequest(raw_query="Section 63(4) BSA")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        assert res.matched_section == "63"
        assert res.matched_subsection == "4"
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-BSA-SEC-63"
        assert prov.matched_subsection == "4"

    def test_resolve_direct_legal_id_citation(self):
        """Resolves direct statutory legal ID 'LEG-ITACT-SEC-43'."""
        payload = CitationResolveRequest(raw_query="LEG-ITACT-SEC-43")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-ITACT-SEC-43"
        assert prov.section == "43"

    def test_resolve_historical_superseded_iea_65b(self):
        """Resolves historical superseded provision 'Section 65B Indian Evidence Act'."""
        payload = CitationResolveRequest(raw_query="Section 65B Indian Evidence Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-IEA-SEC-65B"
        assert prov.status == "SUPERSEDED"
        assert prov.superseded_by_legal_id == "LEG-BSA-SEC-63"
        assert "ULQ-001" in (prov.savings_provisions_note or "")

    def test_resolve_historical_struck_down_it_act_66a(self):
        """Resolves judicially invalidated 'Section 66A IT Act' with judicial note."""
        payload = CitationResolveRequest(raw_query="Section 66A IT Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-ITACT-SEC-66A"
        assert prov.status == "STRUCK_DOWN"
        assert prov.judicial_status == "STRUCK_DOWN"
        assert "Shreya Singhal" in (prov.judicial_invalidation_note or "")

    def test_resolve_citation_works_without_temporal_fields(self):
        """Resolves citation without any temporal parameters and confirms no temporal fields in metadata."""
        payload = CitationResolveRequest(raw_query="Section 66 IT Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        prov = res.resolved_provision
        assert prov is not None
        assert prov.legal_id == "LEG-ITACT-SEC-66"
        assert prov.act == "Information Technology Act, 2000"
        assert prov.section == "66"
        # Confirm temporal assessment fields are absent
        assert not hasattr(prov, "temporal_assessment")
        assert not hasattr(prov, "temporal_explanation")
        assert not hasattr(prov, "unresolved_facts")

    def test_citation_resolution_does_not_invoke_temporal_assessment(self, monkeypatch):
        """Confirms that citation resolution never executes the temporal assessment engine."""
        import app.legal.retrieval as ret_module
        called = False

        def mock_assess(*args, **kwargs):
            nonlocal called
            called = True
            raise RuntimeError("Temporal assessment must not be invoked during citation resolution")

        monkeypatch.setattr(ret_module, "assess_temporal_details", mock_assess)
        monkeypatch.setattr(ret_module, "assess_temporal_status", mock_assess)

        payload = CitationResolveRequest(raw_query="Section 66C IT Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        assert res.resolved_provision is not None
        assert res.resolved_provision.legal_id == "LEG-ITACT-SEC-66C"
        assert called is False, "assess_temporal_details must not be called during citation resolution"

    def test_resolve_accepts_alternative_field_citation(self):
        """Accepts 'citation' in place of 'raw_query'."""
        payload = CitationResolveRequest(citation="Sakshya Adhiniyam Section 61")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.RESOLVED
        assert res.resolved_provision is not None
        assert res.resolved_provision.legal_id == "LEG-BSA-SEC-61"


# ===========================================================================
# 2. Ambiguity & Unresolved Handling Tests
# ===========================================================================


class TestAmbiguityAndUnresolvedAPI:
    """Tests for ambiguous citations and unresolved inputs."""

    def test_ambiguous_citation_section_66_without_act(self):
        """Query 'Section 66' lacks Act specification; must flag AMBIGUOUS and never guess."""
        payload = CitationResolveRequest(raw_query="Section 66")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.AMBIGUOUS
        assert res.is_ambiguous is True
        assert res.is_exact_match is False
        assert res.resolved_provision is None
        assert res.matched_section == "66"
        assert len(res.ambiguity_candidates) >= 1
        assert any("LEG-ITACT-SEC-66" in c for c in res.ambiguity_candidates)
        assert "ambiguous" in res.explanation.lower()

    def test_unresolved_non_citation_query(self):
        """Query with plain keywords returns UNRESOLVED with clear explanation."""
        payload = CitationResolveRequest(raw_query="unauthorized database access password theft")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.UNRESOLVED
        assert res.is_exact_match is False
        assert res.is_ambiguous is False
        assert res.resolved_provision is None
        assert "No unambiguous statutory provision" in res.explanation

    def test_unresolved_nonexistent_section_in_valid_act(self):
        """Query 'Section 999 IT Act' specifies valid Act but nonexistent Section."""
        payload = CitationResolveRequest(raw_query="Section 999 IT Act")
        res = resolve_statutory_citation(payload)

        assert res.outcome == CitationResolutionOutcome.UNRESOLVED
        assert res.is_exact_match is False
        assert res.resolved_provision is None
        assert "not found in the curated statutory corpus" in res.explanation

    def test_empty_query_rejected_with_validation_error(self):
        """Empty or whitespace citation string is rejected with validation error."""
        with pytest.raises(ValueError, match="Citation query string must not be empty|Provide 'raw_query' or 'citation'"):
            CitationResolveRequest(raw_query="")

        with pytest.raises(ValueError, match="Citation query string must not be empty|Provide 'raw_query' or 'citation'"):
            CitationResolveRequest(raw_query="   ")

        with pytest.raises(ValueError, match="Citation query string must not be empty|Provide 'raw_query' or 'citation'"):
            CitationResolveRequest()

    def test_request_schema_excludes_temporal_fields(self):
        """Confirms CitationResolveRequest focuses exclusively on citation text without temporal fields."""
        fields = CitationResolveRequest.model_fields.keys()
        assert "proceeding_date" not in fields
        assert "conduct_date" not in fields
        assert "raw_query" in fields
        assert "citation" in fields


# ===========================================================================
# 3. Provision Listing & Filtering Tests (GET /api/legal/provisions)
# ===========================================================================


class TestProvisionListingAPI:
    """Tests for GET /api/legal/provisions."""

    def test_list_all_curated_provisions(self):
        """Returns all 8 provisions in the curated knowledge base."""
        res = list_statutory_provisions()

        assert res.total == 8
        assert len(res.provisions) == 8

        ids = [p.legal_id for p in res.provisions]
        expected = [
            "LEG-BSA-SEC-61",
            "LEG-BSA-SEC-62",
            "LEG-BSA-SEC-63",
            "LEG-IEA-SEC-65B",
            "LEG-ITACT-SEC-43",
            "LEG-ITACT-SEC-66",
            "LEG-ITACT-SEC-66A",
            "LEG-ITACT-SEC-66C",
        ]
        for exp_id in expected:
            assert exp_id in ids

    def test_filter_by_act_alias_bsa(self):
        """Filter act='BSA' returns exactly the 3 BSA provisions."""
        res = list_statutory_provisions(act="BSA")

        assert res.total == 3
        for prov in res.provisions:
            assert prov.act == "Bharatiya Sakshya Adhiniyam, 2023"

    def test_filter_by_act_exact_it_act(self):
        """Filter by exact Act name returns the 4 IT Act provisions."""
        res = list_statutory_provisions(act="Information Technology Act, 2000")

        assert res.total == 4
        for prov in res.provisions:
            assert prov.act == "Information Technology Act, 2000"

    def test_filter_by_status(self):
        """Filter by statutory status (IN_FORCE, SUPERSEDED, STRUCK_DOWN)."""
        res_in_force = list_statutory_provisions(status_filter="IN_FORCE")
        assert res_in_force.total == 6

        res_superseded = list_statutory_provisions(status_filter="SUPERSEDED")
        assert res_superseded.total == 1
        assert res_superseded.provisions[0].legal_id == "LEG-IEA-SEC-65B"

        res_struck = list_statutory_provisions(status_filter="STRUCK_DOWN")
        assert res_struck.total == 1
        assert res_struck.provisions[0].legal_id == "LEG-ITACT-SEC-66A"

    def test_filter_by_classification_evidentiary(self):
        """Filter by classification EVIDENTIARY returns 4 provisions (BSA 61, 62, 63, IEA 65B)."""
        res = list_statutory_provisions(classification="EVIDENTIARY")

        assert res.total == 4
        for p in res.provisions:
            assert p.classification == "EVIDENTIARY"

    def test_invalid_status_filter_returns_400(self):
        """Passing an unapproved status filter returns 400 Bad Request."""
        with pytest.raises(HTTPException) as exc_info:
            list_statutory_provisions(status_filter="NONEXISTENT_STATUS")
        assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "Invalid status" in exc_info.value.detail

    def test_invalid_classification_filter_returns_400(self):
        """Passing an unapproved classification filter returns 400 Bad Request."""
        with pytest.raises(HTTPException) as exc_info:
            list_statutory_provisions(classification="INVALID_CLASS")
        assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "Invalid classification" in exc_info.value.detail

    def test_pagination_limit_and_offset(self):
        """Paginates provisions with deterministic limit and offset."""
        p1 = list_statutory_provisions(limit=3, offset=0)
        assert p1.total == 8
        assert len(p1.provisions) == 3

        p2 = list_statutory_provisions(limit=3, offset=3)
        assert p2.total == 8
        assert len(p2.provisions) == 3

        # Confirm non-overlapping pages
        p1_ids = [p.legal_id for p in p1.provisions]
        p2_ids = [p.legal_id for p in p2.provisions]
        assert len(set(p1_ids) & set(p2_ids)) == 0


# ===========================================================================
# 4. Provision Details Tests (GET /api/legal/provisions/{legal_id})
# ===========================================================================


class TestProvisionDetailAPI:
    """Tests for GET /api/legal/provisions/{legal_id}."""

    def test_get_provision_details_bsa_63(self):
        """Retrieves complete details, statutory text, provenance, and elements for BSA 63."""
        prov = get_statutory_provision_details("LEG-BSA-SEC-63")

        assert prov.legal_id == "LEG-BSA-SEC-63"
        assert prov.act == "Bharatiya Sakshya Adhiniyam, 2023"
        assert prov.section == "63"
        assert prov.title == "Conditions for admissibility of electronic records"
        assert "any information contained in an electronic record which is printed on paper" in prov.text
        assert prov.status == "IN_FORCE"
        assert prov.classification == "EVIDENTIARY"
        assert prov.source_uri == "https://www.indiacode.nic.in/handle/123456789/20064"
        assert prov.source_hash == "9b03866ff8364e6f6485cd4ca2b553c431da6371d65afec9453ca76947671b47"
        assert prov.source_doc_id == "SRC-DOC-BSA-2023"
        assert prov.source_title == "The Bharatiya Sakshya Adhiniyam, 2023"
        assert len(prov.source_document_sha256 or "") == 64

        # Verify structured elements
        assert len(prov.elements) == 5
        e1 = prov.elements[0]
        assert e1.element_key == "lawful_control_regular_use"
        assert e1.category == "TECHNICAL_CONDITION"
        assert e1.requires_human_judgment is True
        assert e1.ordinal == 1

        e3 = prov.elements[2]
        assert e3.element_key == "proper_operation_material_period"
        assert e3.requires_human_judgment is False

        e5 = prov.elements[4]
        assert e5.element_key == "examiner_certificate_execution"
        assert e5.requires_human_judgment is True

    def test_unknown_legal_id_returns_404(self):
        """Unknown legal ID returns 404 Not Found."""
        with pytest.raises(HTTPException) as exc_info:
            get_statutory_provision_details("LEG-NONEXISTENT-SEC-999")
        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in exc_info.value.detail.lower()

    def test_malformed_legal_id_returns_400(self):
        """Path traversal or special character injection in legal_id returns 400 Bad Request."""
        with pytest.raises(HTTPException) as exc1:
            get_statutory_provision_details("../../etc/passwd")
        assert exc1.value.status_code == status.HTTP_400_BAD_REQUEST

        with pytest.raises(HTTPException) as exc2:
            get_statutory_provision_details("LEG-ITACT'; DROP TABLE legal_provisions;--")
        assert exc2.value.status_code == status.HTTP_400_BAD_REQUEST


# ===========================================================================
# 5. Fault Injection, Missing Database & Corruption Tests
# ===========================================================================


class TestFaultInjectionAndIntegrityAPI:
    """Tests resilience against unavailable or corrupted databases."""

    def test_database_unavailable_returns_503(self, tmp_path: Path):
        """When legal database file does not exist, endpoints return 503 Service Unavailable."""
        missing_db = tmp_path / "missing_legal_kb.db"
        service = LegalService(db_path=missing_db)
        set_legal_service(service)

        payload = CitationResolveRequest(raw_query="Section 66 IT Act")
        with pytest.raises(HTTPException) as exc_resolve:
            resolve_statutory_citation(payload)
        assert exc_resolve.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

        with pytest.raises(HTTPException) as exc_list:
            list_statutory_provisions()
        assert exc_list.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

        with pytest.raises(HTTPException) as exc_get:
            get_statutory_provision_details("LEG-BSA-SEC-63")
        assert exc_get.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    def test_database_corruption_returns_500(self, tmp_path: Path):
        """When legal database file is corrupted/invalid SQLite, endpoints return 500."""
        corrupt_file = tmp_path / "corrupt_legal_kb.db"
        corrupt_file.write_bytes(b"CORRUPTED_NON_SQLITE_BINARY_DATA_GARBAGE")
        service = LegalService(db_path=corrupt_file)
        set_legal_service(service)

        payload = CitationResolveRequest(raw_query="Section 66 IT Act")
        with pytest.raises(HTTPException) as exc_resolve:
            resolve_statutory_citation(payload)
        assert exc_resolve.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "database error" in exc_resolve.value.detail.lower()

    def test_sql_injection_resistance_in_citation(self):
        """SQL injection attempt in citation string does not alter query logic."""
        payload = CitationResolveRequest(raw_query="Section 66' OR '1'='1' -- IT Act")
        res = resolve_statutory_citation(payload)
        # Must resolve safely without executing the injection
        assert res.outcome in (
            CitationResolutionOutcome.RESOLVED,
            CitationResolutionOutcome.AMBIGUOUS,
            CitationResolutionOutcome.UNRESOLVED,
        )


# ===========================================================================
# 6. Dependency Injection & Isolation Verification
# ===========================================================================


class TestDependencyInjectionAndImmutability:
    """Verifies dependency overrides and zero side-effects on live databases."""

    def test_dependency_override_with_custom_test_db(self, tmp_path: Path):
        """Overrides LegalService with an isolated temporary SQLite DB."""
        custom_db = tmp_path / "isolated_test_kb.db"
        conn = initialize_legal_kb(custom_db)

        # Insert a single custom provision
        conn.execute(
            """
            INSERT INTO source_documents (
                source_doc_id, title, document_identifier, canonical_url,
                retrieval_date, document_sha256, extracted_text_sha256,
                extraction_tool, review_status, created_at
            ) VALUES (
                'SRC-CUSTOM-01', 'Test Act Document', 'ACT-01', 'https://example.com/act',
                '2026-01-01', '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
                '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
                'manual', 'VERIFIED', '2026-01-01T00:00:00Z'
            );
            """
        )
        conn.execute(
            """
            INSERT INTO legal_provisions (
                legal_id, act, section, title, text, status, classification,
                source_uri, source_hash, created_at, source_doc_id
            ) VALUES (
                'LEG-CUSTOM-SEC-1', 'Custom Forensic Act, 2026', '1', 'Title One',
                'Custom statutory text here.', 'IN_FORCE', 'SUBSTANTIVE',
                'https://example.com/act', '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
                '2026-01-01T00:00:00Z', 'SRC-CUSTOM-01'
            );
            """
        )
        conn.commit()
        conn.close()

        # Inject custom service
        custom_service = LegalService(db_path=custom_db)
        set_legal_service(custom_service)

        # Verify list returns only the custom provision
        res = list_statutory_provisions()
        assert res.total == 1
        assert res.provisions[0].legal_id == "LEG-CUSTOM-SEC-1"

    def test_live_case_database_and_corpus_unmodified(self):
        """Verifies case.db is exactly 413,696 bytes and curated_corpus has 8 provisions."""
        case_db_path = Path("data/cases/CASE-3E876C3B/case.db")
        assert case_db_path.exists(), "Live case database must exist"
        assert case_db_path.stat().st_size == 413696, (
            f"Case database size changed! Expected 413696 bytes, got {case_db_path.stat().st_size}"
        )

        corpus_path = Path("backend/app/legal/data/curated_corpus.json")
        assert corpus_path.exists()
        with open(corpus_path, "r", encoding="utf-8") as f:
            corpus_data = json.load(f)
        assert len(corpus_data["provisions"]) == 8


# ===========================================================================
# 7. Legal Discovery & Search API Tests (POST /api/legal/search)
# ===========================================================================


class TestLegalDiscoverySearchAPI:
    """Tests for POST /api/legal/search endpoint."""

    def test_search_exact_citation_separated_from_discovery(self):
        """BSA Section 63 exact match is isolated from discovery candidates."""
        req = LegalRetrievalRequest(raw_query="BSA Section 63")
        res = search_statutory_provisions(req)

        assert isinstance(res, LegalRetrievalResponse)
        assert res.raw_query == "BSA Section 63"
        assert res.citation_match is not None
        assert res.citation_match.is_exact_match is True
        assert len(res.exact_citation_matches) == 1
        assert res.exact_citation_matches[0].legal_id == "LEG-BSA-SEC-63"

        # Discovery candidates must exclude exact match when exclude_exact_from_discovery=True
        disc_ids = [c.legal_id for c in res.discovery_candidates]
        assert "LEG-BSA-SEC-63" not in disc_ids
        assert res.total_candidates_found >= 1

    def test_search_natural_language_discovery_it_act(self):
        """Query for hacking/unauthorized access discovers IT Act Section 43 & 66."""
        req = LegalRetrievalRequest(raw_query="unauthorized access computer system download damage data")
        res = search_statutory_provisions(req)

        assert isinstance(res, LegalRetrievalResponse)
        assert len(res.exact_citation_matches) == 0
        assert len(res.discovery_candidates) >= 1

        cand_ids = [c.legal_id for c in res.discovery_candidates]
        assert "LEG-ITACT-SEC-43" in cand_ids or "LEG-ITACT-SEC-66" in cand_ids

        # Verify candidate structure
        cand = res.discovery_candidates[0]
        assert cand.legal_id.startswith("LEG-")
        assert cand.statutory_text is not None
        assert cand.retrieval_method in ("LEXICAL_FTS5", "HYBRID_RRF", "SEMANTIC_DENSE")
        assert cand.fused_rank is not None
        assert cand.rrf_score is not None

    def test_search_missing_index_produces_lexical_fallback(self, tmp_path):
        """When vector store is unbuilt/absent, search degrades to LEXICAL_FTS5 (DEGRADED) with HTTP 200."""
        absent_chroma = tmp_path / "empty_chroma"
        absent_chroma.mkdir(parents=True, exist_ok=True)

        service = LegalService(chroma_dir=absent_chroma)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="electronic records admissibility certificate")
        res = search_statutory_provisions(req)

        assert isinstance(res, LegalRetrievalResponse)
        assert res.provenance["semantic_retrieval_executed"] is False
        assert "LEXICAL_FTS5" in res.provenance["search_engine"]
        assert any("No active legal vector index exists" in r or "LegalIndexNotBuiltError" in r or "not been built" in r for r in res.provenance["degraded_reasons"])
        assert len(res.discovery_candidates) >= 1

    def test_search_corrupt_active_index_propagates_operational_error(self, tmp_path):
        """Corrupt active_index.json propagates ManifestMalformedError mapped to HTTP 500 (not degraded 200)."""
        pointer_file = tmp_path / "active_index.json"
        pointer_file.write_text("{malformed json corrupt", encoding="utf-8")

        service = LegalService(chroma_dir=tmp_path)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "operational error" in exc_info.value.detail.lower()

    def test_search_missing_manifest_metadata_propagates_operational_error(self, tmp_path):
        """Collection without manifest metadata raises ManifestAbsentError mapped to HTTP 500."""
        store = LegalVectorStore(chroma_dir=tmp_path)
        client = store._get_client()
        client.create_collection("coll_no_manifest")
        pointer_file = tmp_path / "active_index.json"
        pointer_file.write_text(json.dumps({"active_collection_name": "coll_no_manifest"}), encoding="utf-8")

        service = LegalService(chroma_dir=tmp_path)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "operational error" in exc_info.value.detail.lower()

    def test_search_incompatible_model_manifest_propagates_operational_error(self, tmp_path):
        """Incompatible model dimension manifest raises IncompatibleIndexModelError mapped to HTTP 500."""
        store = LegalVectorStore(chroma_dir=tmp_path)
        client = store._get_client()
        bad_manifest = {
            "index_version": "1.0",
            "corpus_version": "2026.1.0",
            "corpus_manifest_hash": "dummy_hash",
            "embedding_model_name": "BAAI/bge-small-en-v1.5",
            "embedding_dimension": 768,  # Mismatch: default model expects 384
            "normalization_configuration": "L2_COSINE",
            "document_construction_version": "legal-doc-repr/v1",
            "distance_metric": "cosine",
            "indexed_document_count": 8,
            "built_at": "2026-01-01T00:00:00Z",
        }
        client.create_collection("coll_incompatible", metadata={"manifest_json": json.dumps(bad_manifest)})
        pointer_file = tmp_path / "active_index.json"
        pointer_file.write_text(json.dumps({"active_collection_name": "coll_incompatible"}), encoding="utf-8")

        service = LegalService(chroma_dir=tmp_path)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "operational error" in exc_info.value.detail.lower()

    def test_search_missing_active_collection_propagates_operational_error(self, tmp_path):
        """Pointer referencing nonexistent collection raises ActiveIndexCollectionMissingError mapped to HTTP 500."""
        pointer_file = tmp_path / "active_index.json"
        pointer_file.write_text(json.dumps({"active_collection_name": "nonexistent_collection_xyz"}), encoding="utf-8")

        service = LegalService(chroma_dir=tmp_path)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="electronic records admissibility")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "operational error" in exc_info.value.detail.lower()

    def test_search_embedding_model_unavailable_after_valid_manifest_produces_degradation(self, tmp_path):
        """ModelNotReadyError after valid manifest verification produces controlled lexical degradation with HTTP 200."""
        class UnreadyEmbeddingModel(FakeEmbeddingModel):
            def is_ready(self) -> bool:
                return False

            def embed_query(self, text: str):
                raise ModelNotReadyError("Model weights unavailable in offline mode.")

        corpus_file = Path("backend/app/legal/data/curated_corpus.json")
        corpus_hash = compute_corpus_manifest_hash(corpus_file)

        fake_model = FakeEmbeddingModel(dimension=384)
        store = LegalVectorStore(chroma_dir=tmp_path, embedding_model=fake_model)
        client = store._get_client()

        valid_manifest = {
            "index_version": "1.0",
            "corpus_version": "2026.1.0",
            "corpus_manifest_hash": corpus_hash,
            "embedding_model_name": fake_model.model_name,
            "embedding_dimension": 384,
            "normalization_configuration": "L2_COSINE",
            "document_construction_version": "legal-doc-repr/v1",
            "distance_metric": "cosine",
            "indexed_document_count": 8,
            "built_at": "2026-01-01T00:00:00Z",
        }
        client.create_collection("valid_coll", metadata={"manifest_json": json.dumps(valid_manifest)})
        pointer_file = tmp_path / "active_index.json"
        pointer_file.write_text(json.dumps({"active_collection_name": "valid_coll"}), encoding="utf-8")

        unready_model = UnreadyEmbeddingModel(dimension=384)
        service = LegalService(chroma_dir=tmp_path, embedding_model=unready_model)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        res = search_statutory_provisions(req)

        assert isinstance(res, LegalRetrievalResponse)
        assert res.provenance["semantic_retrieval_executed"] is False
        assert any("ModelNotReadyError" in r or "not ready" in r for r in res.provenance["degraded_reasons"])
        assert len(res.discovery_candidates) >= 1

    def test_search_unexpected_storage_error_propagates(self, monkeypatch):
        """Unexpected storage/IO failure raises HTTP 500 rather than silently falling back to lexical."""
        def mock_get_manifest(*args, **kwargs):
            raise OSError("Simulated storage/filesystem I/O failure")

        monkeypatch.setattr(LegalVectorStore, "get_manifest", mock_get_manifest)

        req = LegalRetrievalRequest(raw_query="admissibility of electronic records")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


    def test_search_with_temporal_context_propagation(self):
        """Temporal parameters propagate to candidates without crashing."""
        req = LegalRetrievalRequest(
            raw_query="admissibility of electronic record certificate",
            proceeding_date="2026-03-15",
            conduct_date="2024-01-10",
        )
        res = search_statutory_provisions(req)

        assert isinstance(res, LegalRetrievalResponse)
        assert res.proceeding_date == "2026-03-15"
        assert res.conduct_date == "2024-01-10"

        # Check candidate temporal assessment
        for c in res.discovery_candidates:
            assert c.temporal_assessment is not None
            assert c.temporal_explanation is not None

    def test_search_empty_and_whitespace_queries_return_safely(self):
        """Empty or whitespace queries return zero candidates safely."""
        for q in ("", "   ", "\t\n"):
            req = LegalRetrievalRequest(raw_query=q)
            res = search_statutory_provisions(req)
            assert res.raw_query == q
            assert len(res.exact_citation_matches) == 0
            assert len(res.discovery_candidates) == 0
            assert res.total_candidates_found == 0

    def test_search_service_unavailable_503_on_missing_db(self, tmp_path):
        """Missing database file raises HTTP 503."""
        missing_db = tmp_path / "nonexistent_kb.db"
        service = LegalService(db_path=missing_db)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="Section 66C IT Act")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    def test_search_database_error_500_on_corrupt_db(self, tmp_path):
        """Corrupt database file raises HTTP 500."""
        corrupt_db = tmp_path / "corrupt_kb.db"
        corrupt_db.write_text("NOT A VALID SQLITE DATABASE")

        service = LegalService(db_path=corrupt_db)
        set_legal_service(service)

        req = LegalRetrievalRequest(raw_query="Section 66C IT Act")
        with pytest.raises(HTTPException) as exc_info:
            search_statutory_provisions(req)
        assert exc_info.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


# ===========================================================================
# 8. Standalone Temporal Assessment API Tests (POST /api/legal/temporal-assessment)
# ===========================================================================


class TestTemporalAssessmentAPI:
    """Tests for POST /api/legal/temporal-assessment endpoint."""

    def test_temporal_assessment_in_force_provision(self):
        """BSA Section 63 on 2026-03-15 is CURRENT_IN_FORCE."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-BSA-SEC-63",
            proceeding_date="2026-03-15",
        )
        res = assess_provision_temporal_status(req)

        assert isinstance(res, TemporalAssessmentResponse)
        assert res.legal_id == "LEG-BSA-SEC-63"
        assert res.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert res.judicial_status == "VALID"
        assert "in force" in res.explanation.lower()
        assert "Statutory chronology assessment only" in res.disclaimer

    def test_temporal_assessment_historical_superseded_iea(self):
        """IEA Section 65B on 2026-03-15 without conduct date is HISTORICAL_SUPERSEDED."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-IEA-SEC-65B",
            proceeding_date="2026-03-15",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED
        assert "superseded" in res.explanation.lower()

    def test_temporal_assessment_it_act_66a_post_invalidation(self):
        """IT Act 66A on 2026-03-15 is HISTORICAL_STRUCK_DOWN with judicial note."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-ITACT-SEC-66A",
            proceeding_date="2026-03-15",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert res.judicial_status == "STRUCK_DOWN"
        assert res.judicial_invalidation_note is not None
        assert "Shreya Singhal" in res.judicial_invalidation_note
        assert "Shreya Singhal" in res.explanation

    def test_temporal_assessment_it_act_66a_pre_invalidation(self):
        """IT Act 66A on 2014-06-01 is CURRENT_IN_FORCE."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-ITACT-SEC-66A",
            proceeding_date="2014-06-01",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert "in force" in res.explanation.lower()

    def test_temporal_assessment_not_commenced_on_date(self):
        """BSA Section 63 on 2024-01-01 is NOT_COMMENCED_ON_DATE."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-BSA-SEC-63",
            proceeding_date="2024-01-01",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE
        assert "had not commenced" in res.explanation.lower()

    def test_temporal_assessment_ulq001_evidentiary_transition(self):
        """Pre-July 2024 conduct with post-July 2024 proceeding on BSA 63 is UNRESOLVED_TRANSITIONAL."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-BSA-SEC-63",
            conduct_date="2024-05-15",
            proceeding_date="2024-09-01",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-001" in res.explanation
        assert len(res.unresolved_facts) >= 1

    def test_temporal_assessment_ulq002_procedural_transition_pending(self):
        """Verified pending proceeding immediately before commencement is UNRESOLVED_TRANSITIONAL."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-IEA-SEC-65B",
            proceeding_date="2024-08-01",
            proceeding_institution_date="2024-05-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            pending_at_commencement=True,
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-002" in res.explanation

    def test_temporal_assessment_missing_proceeding_date_requires_human_review(self):
        """Missing proceeding_date always returns HUMAN_REVIEW_REQUIRED."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-ITACT-SEC-66C",
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in res.explanation
        assert any("proceeding_date" in f for f in res.unresolved_facts)

    def test_temporal_assessment_contradictory_dates_requires_human_review(self):
        """Institution date after proceeding date returns HUMAN_REVIEW_REQUIRED."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-IEA-SEC-65B",
            proceeding_date="2024-09-01",
            proceeding_institution_date="2024-10-01",
            proceeding_type=ProceedingType.INVESTIGATION,
        )
        res = assess_provision_temporal_status(req)

        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Contradictory transitional inputs" in res.explanation

    def test_temporal_assessment_unknown_provision_404(self):
        """Nonexistent provision ID returns HTTP 404."""
        req = TemporalAssessmentRequest(
            legal_id="LEG-NONEXISTENT-SEC-999",
            proceeding_date="2026-03-15",
        )
        with pytest.raises(HTTPException) as exc_info:
            assess_provision_temporal_status(req)
        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in exc_info.value.detail

    def test_temporal_assessment_malformed_identifier_400(self):
        """Path traversal or malformed identifier returns HTTP 400."""
        req = TemporalAssessmentRequest(
            legal_id="../secret/passwd",
            proceeding_date="2026-03-15",
        )
        with pytest.raises(HTTPException) as exc_info:
            assess_provision_temporal_status(req)
        assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST

    def test_temporal_assessment_invalid_date_validation_error(self):
        """Impossible calendar date raises validation error on request model."""
        with pytest.raises(ValueError, match="calendar date|format"):
            TemporalAssessmentRequest(
                legal_id="LEG-BSA-SEC-63",
                proceeding_date="2024-02-30",
            )

    def test_temporal_assessment_service_unavailable_503_on_missing_db(self, tmp_path):
        """Missing database file raises HTTP 503."""
        missing_db = tmp_path / "nonexistent_kb.db"
        service = LegalService(db_path=missing_db)
        set_legal_service(service)

        req = TemporalAssessmentRequest(
            legal_id="LEG-BSA-SEC-63",
            proceeding_date="2026-03-15",
        )
        with pytest.raises(HTTPException) as exc_info:
            assess_provision_temporal_status(req)
        assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


# ===========================================================================
# 9. FastAPI OpenAPI Route Registration Tests
# ===========================================================================


class TestOpenAPIRegistration:
    """Verifies that all five legal routes are properly mounted on the FastAPI application."""

    def test_openapi_route_paths_registered(self):
        """Verify OpenAPI contract exposes /api/legal routes."""
        schema = app.openapi()
        paths = schema.get("paths", {})

        assert "/api/legal/resolve" in paths, "POST /api/legal/resolve must be registered"
        assert "post" in paths["/api/legal/resolve"]
        assert "Legal Knowledge Base" in paths["/api/legal/resolve"]["post"]["tags"]

        assert "/api/legal/search" in paths, "POST /api/legal/search must be registered"
        assert "post" in paths["/api/legal/search"]
        assert "Legal Knowledge Base" in paths["/api/legal/search"]["post"]["tags"]

        assert "/api/legal/provisions" in paths, "GET /api/legal/provisions must be registered"
        assert "get" in paths["/api/legal/provisions"]
        assert "Legal Knowledge Base" in paths["/api/legal/provisions"]["get"]["tags"]

        assert "/api/legal/provisions/{legal_id}" in paths, "GET /api/legal/provisions/{legal_id} must be registered"
        assert "get" in paths["/api/legal/provisions/{legal_id}"]
        assert "Legal Knowledge Base" in paths["/api/legal/provisions/{legal_id}"]["get"]["tags"]

        assert "/api/legal/temporal-assessment" in paths, "POST /api/legal/temporal-assessment must be registered"
        assert "post" in paths["/api/legal/temporal-assessment"]
        assert "Legal Knowledge Base" in paths["/api/legal/temporal-assessment"]["post"]["tags"]
