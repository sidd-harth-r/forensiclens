"""
Unit and Integration Tests for ForensicLens Milestone B4.3.4.2:
Lexical & Exact Citation Retrieval Service.

Tests:
1. Exact citation success (Section-before-Act, Act-before-Section, subsections, legal IDs)
2. Act alias coverage across IT Act, BSA, and IEA
3. Missing and ambiguous citations (explicit handling, no silent guessing)
4. Historical provision lookup (SUPERSEDED IEA 65B, STRUCK_DOWN IT Act 66A)
5. SQL injection resistance (parameterized queries, database invariant)
6. Exact-match score independence (zero artificial scores)
7. FTS5 lexical discovery (BM25 scoring, decomposed elements)
8. Duplicate candidate prevention (unique legal IDs)
9. Empty and malformed query safety (safe sanitization, OperationalError handling)
10. Deterministic ordering and bounded result limits
11. Structural separation of exact matches and discovery candidates
12. Procedural context and temporal chronology assessment
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import pytest

# Ensure imports resolve from backend directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_legal_kb_path
from app.legal.models import (
    EvidentiaryContext,
    ExactCitationMatchResult,
    LegalCandidateResult,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
    ProceedingType,
    TemporalAssessmentStatus,
)
from app.legal.retrieval import (
    ACT_ALIAS_REGISTRY,
    LegalRetrievalService,
    assess_temporal_status,
    parse_citation,
    sanitize_legal_fts_query,
)
from app.legal.schema import get_legal_kb_connection


@pytest.fixture(scope="module")
def legal_db_conn():
    """Provides a read-only connection to the global legal KB."""
    db_path = get_legal_kb_path()
    assert db_path.exists(), f"Global legal KB missing at {db_path}"
    conn = get_legal_kb_connection(db_path, read_only=True)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def retrieval_service():
    """Provides an initialized LegalRetrievalService instance."""
    return LegalRetrievalService()


# ===========================================================================
# 1. Exact Citation Retrieval Tests
# ===========================================================================


class TestExactCitationRetrieval:
    """Verifies deterministic parameterized SQL lookup for exact statutory citations."""

    def test_section_before_act_syntax(self, retrieval_service):
        """Resolves citations where Section precedes the Act name."""
        test_cases = [
            ("Section 66C IT Act", "Information Technology Act, 2000", "66C", "LEG-ITACT-SEC-66C"),
            ("s. 43 of Information Technology Act", "Information Technology Act, 2000", "43", "LEG-ITACT-SEC-43"),
            ("sec 63 BSA", "Bharatiya Sakshya Adhiniyam, 2023", "63", "LEG-BSA-SEC-63"),
            ("s.65B IEA", "Indian Evidence Act, 1872", "65B", "LEG-IEA-SEC-65B"),
            ("Section 66A, Information Technology Act, 2000", "Information Technology Act, 2000", "66A", "LEG-ITACT-SEC-66A"),
        ]

        for query, expected_act, expected_sec, expected_id in test_cases:
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)

            assert resp.citation_match is not None, f"Failed for query: {query}"
            assert resp.citation_match.is_exact_match is True, f"Not exact match for: {query}"
            assert resp.citation_match.canonical_act == expected_act
            assert resp.citation_match.matched_section == expected_sec
            assert len(resp.exact_citation_matches) == 1
            match = resp.exact_citation_matches[0]
            assert match.legal_id == expected_id
            assert match.act_name == expected_act
            assert match.section_number == expected_sec
            assert match.retrieval_method == "EXACT_CITATION"

    def test_act_before_section_syntax(self, retrieval_service):
        """Resolves citations where Act precedes the Section number."""
        test_cases = [
            ("IT Act Section 66C", "Information Technology Act, 2000", "66C", "LEG-ITACT-SEC-66C"),
            ("Information Technology Act s. 43", "Information Technology Act, 2000", "43", "LEG-ITACT-SEC-43"),
            ("BSA Section 63", "Bharatiya Sakshya Adhiniyam, 2023", "63", "LEG-BSA-SEC-63"),
            ("IEA s. 65B", "Indian Evidence Act, 1872", "65B", "LEG-IEA-SEC-65B"),
            ("Bharatiya Sakshya Adhiniyam, 2023 sec 61", "Bharatiya Sakshya Adhiniyam, 2023", "61", "LEG-BSA-SEC-61"),
        ]

        for query, expected_act, expected_sec, expected_id in test_cases:
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)

            assert resp.citation_match.is_exact_match is True
            assert resp.citation_match.canonical_act == expected_act
            assert resp.citation_match.matched_section == expected_sec
            assert len(resp.exact_citation_matches) == 1
            assert resp.exact_citation_matches[0].legal_id == expected_id

    def test_optional_subsection_syntax(self, retrieval_service):
        """Handles citations with optional subsections without failing parent section match."""
        req = LegalRetrievalRequest(raw_query="Section 65B(4) IEA")
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert resp.citation_match.canonical_act == "Indian Evidence Act, 1872"
        assert resp.citation_match.matched_section == "65B"
        assert len(resp.exact_citation_matches) == 1
        assert resp.exact_citation_matches[0].legal_id == "LEG-IEA-SEC-65B"

    def test_direct_legal_id_citation(self, retrieval_service):
        """Resolves direct legal ID queries deterministically."""
        req = LegalRetrievalRequest(raw_query="LEG-ITACT-SEC-66C")
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1
        assert resp.exact_citation_matches[0].legal_id == "LEG-ITACT-SEC-66C"


# ===========================================================================
# 2. Canonical Act Alias Coverage Tests
# ===========================================================================


class TestActAliasCoverage:
    """Verifies that all registered Act aliases resolve deterministically."""

    def test_it_act_aliases(self, retrieval_service):
        """Verifies aliases for Information Technology Act, 2000."""
        aliases = [
            "it act", "itact", "ita", "ita 2000", "it act 2000",
            "information technology act", "information technology act, 2000"
        ]
        for alias in aliases:
            query = f"Section 43 {alias}"
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)
            assert resp.citation_match.is_exact_match is True, f"Failed for alias: {alias}"
            assert resp.citation_match.canonical_act == "Information Technology Act, 2000"
            assert len(resp.exact_citation_matches) == 1
            assert resp.exact_citation_matches[0].legal_id == "LEG-ITACT-SEC-43"

    def test_bsa_aliases(self, retrieval_service):
        """Verifies aliases for Bharatiya Sakshya Adhiniyam, 2023."""
        aliases = [
            "bsa", "bsa 2023", "sakshya", "sakshya adhiniyam",
            "bharatiya sakshya", "bharatiya sakshya adhiniyam"
        ]
        for alias in aliases:
            query = f"{alias} Section 62"
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)
            assert resp.citation_match.is_exact_match is True, f"Failed for alias: {alias}"
            assert resp.citation_match.canonical_act == "Bharatiya Sakshya Adhiniyam, 2023"
            assert len(resp.exact_citation_matches) == 1
            assert resp.exact_citation_matches[0].legal_id == "LEG-BSA-SEC-62"

    def test_iea_aliases(self, retrieval_service):
        """Verifies aliases for Indian Evidence Act, 1872."""
        aliases = [
            "iea", "iea 1872", "evidence act", "indian evidence act", "indian evidence act, 1872"
        ]
        for alias in aliases:
            query = f"Section 65B of {alias}"
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)
            assert resp.citation_match.is_exact_match is True, f"Failed for alias: {alias}"
            assert resp.citation_match.canonical_act == "Indian Evidence Act, 1872"
            assert len(resp.exact_citation_matches) == 1
            assert resp.exact_citation_matches[0].legal_id == "LEG-IEA-SEC-65B"


# ===========================================================================
# 3. Missing and Ambiguous Citation Tests
# ===========================================================================


class TestAmbiguousAndMissingCitations:
    """Verifies safe handling of missing and ambiguous citations without guessing."""

    def test_missing_citation(self, retrieval_service):
        """Non-citation queries return no exact match and no ambiguity flag."""
        req = LegalRetrievalRequest(raw_query="certificate requirements for admissibility of electronic records")
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is False
        assert resp.citation_match.is_ambiguous is False
        assert len(resp.exact_citation_matches) == 0
        # But discovery candidates are found via FTS5
        assert len(resp.discovery_candidates) > 0

    def test_ambiguous_section_without_act(self, retrieval_service):
        """Query specifying a section without an Act is flagged ambiguous (no silent guessing)."""
        req = LegalRetrievalRequest(raw_query="What does Section 66 say?")
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is False
        assert resp.citation_match.is_ambiguous is True
        assert resp.citation_match.matched_section == "66"
        assert len(resp.citation_match.ambiguity_candidates) >= 1
        assert any("LEG-ITACT-SEC-66" in c for c in resp.citation_match.ambiguity_candidates)
        # Exact citation matches container is empty
        assert len(resp.exact_citation_matches) == 0

    def test_nonexistent_section_in_valid_act(self, retrieval_service):
        """Section number that does not exist in the specified Act produces no exact match."""
        req = LegalRetrievalRequest(raw_query="Section 999 IT Act")
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is False
        assert resp.citation_match.is_ambiguous is False
        assert resp.citation_match.matched_section == "999"
        assert len(resp.exact_citation_matches) == 0


# ===========================================================================
# 4. Historical Provision Lookup Tests
# ===========================================================================


class TestHistoricalProvisionLookup:
    """Verifies that superseded and struck-down historical law remains retrievable."""

    def test_superseded_provision_exact_lookup(self, retrieval_service):
        """Section 65B IEA is resolved with SUPERSEDED status and historical metadata."""
        req = LegalRetrievalRequest(raw_query="Section 65B IEA")
        resp = retrieval_service.retrieve(req)

        assert len(resp.exact_citation_matches) == 1
        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-IEA-SEC-65B"
        assert match.status == "SUPERSEDED"
        assert match.effective_from == "2000-10-17"
        assert match.effective_to == "2024-06-30"

    def test_struck_down_provision_exact_lookup(self, retrieval_service):
        """Section 66A IT Act is resolved with STRUCK_DOWN status and invalidation dates."""
        req = LegalRetrievalRequest(raw_query="Section 66A IT Act")
        resp = retrieval_service.retrieve(req)

        assert len(resp.exact_citation_matches) == 1
        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66A"
        assert match.status == "STRUCK_DOWN"
        assert match.effective_to == "2015-03-24"


# ===========================================================================
# 5. SQL Injection Resistance Tests
# ===========================================================================


class TestSQLInjectionResistance:
    """Verifies that parameterized SQL prevents SQL injection attacks."""

    def test_sql_injection_in_citation_query(self, retrieval_service, legal_db_conn):
        """SQL injection payloads in citation queries do not alter or damage tables."""
        payloads = [
            "Section 66C IT Act'; DROP TABLE legal_provisions; --",
            "IT Act Section 66' OR '1'='1",
            "'; DROP TABLE legal_provisions_fts; --",
            "Section 43 IT Act; DELETE FROM source_documents;",
            "' UNION SELECT 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 --",
        ]

        for payload in payloads:
            req = LegalRetrievalRequest(raw_query=payload)
            # Must not raise an exception
            resp = retrieval_service.retrieve(req)
            assert isinstance(resp, LegalRetrievalResponse)

        # Verify database tables remain intact
        prov_count = legal_db_conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
        assert prov_count == 8, f"Table altered! Found {prov_count} provisions instead of 8"
        fts_count = legal_db_conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0]
        assert fts_count == 8, f"FTS table altered! Found {fts_count} rows instead of 8"


# ===========================================================================
# 6. Exact-Match Score Independence Tests
# ===========================================================================


class TestExactMatchScoreIndependence:
    """Verifies that exact citation matches carry zero artificial or similarity scores."""

    def test_exact_matches_have_no_scores(self, retrieval_service):
        """ExactCitationMatchResult contains no lexical, semantic, RRF, or reranker scores."""
        req = LegalRetrievalRequest(raw_query="Section 66C IT Act")
        resp = retrieval_service.retrieve(req)

        assert len(resp.exact_citation_matches) == 1
        match = resp.exact_citation_matches[0]

        # The ExactCitationMatchResult schema strictly has no score fields
        assert not hasattr(match, "lexical_score")
        assert not hasattr(match, "lexical_rank")
        assert not hasattr(match, "semantic_score")
        assert not hasattr(match, "rrf_score")
        assert not hasattr(match, "reranker_score")
        assert match.retrieval_method == "EXACT_CITATION"


# ===========================================================================
# 7. FTS5 Lexical Discovery Tests
# ===========================================================================


class TestFTS5LexicalDiscovery:
    """Verifies SQLite FTS5 lexical candidate discovery, BM25 scoring, and elements."""

    def test_lexical_discovery_electronic_records(self, retrieval_service):
        """FTS5 discovers provisions relating to electronic record admissibility."""
        req = LegalRetrievalRequest(raw_query="certificate admissibility of electronic records")
        resp = retrieval_service.retrieve(req)

        assert len(resp.discovery_candidates) >= 2
        cand_ids = [c.legal_id for c in resp.discovery_candidates]
        assert "LEG-BSA-SEC-63" in cand_ids
        assert "LEG-BSA-SEC-61" in cand_ids

        # Check candidate structure
        for cand in resp.discovery_candidates:
            assert cand.retrieval_method == "LEXICAL_FTS5"
            assert cand.lexical_rank is not None and cand.lexical_rank >= 1
            assert isinstance(cand.lexical_score, float)
            assert cand.statutory_text is not None and len(cand.statutory_text) > 0
            assert cand.source_hash is not None and len(cand.source_hash) == 64

        # Provisions with decomposed elements (e.g. LEG-BSA-SEC-63) have elements populated
        bsa_63_cand = next(c for c in resp.discovery_candidates if c.legal_id == "LEG-BSA-SEC-63")
        assert len(bsa_63_cand.elements) >= 1
        for elem in bsa_63_cand.elements:
            assert elem.element_key is not None
            assert elem.description is not None

    def test_lexical_discovery_computer_damage(self, retrieval_service):
        """FTS5 discovers provisions relating to computer damage and unauthorized access."""
        req = LegalRetrievalRequest(raw_query="unauthorized access damage computer system database")
        resp = retrieval_service.retrieve(req)

        cand_ids = [c.legal_id for c in resp.discovery_candidates]
        assert "LEG-ITACT-SEC-43" in cand_ids or "LEG-ITACT-SEC-66" in cand_ids


# ===========================================================================
# 8. Duplicate Candidate Prevention Tests
# ===========================================================================


class TestNoDuplicateCandidates:
    """Verifies that discovery candidates contain zero duplicate legal IDs."""

    def test_no_duplicate_legal_ids_in_candidates(self, retrieval_service):
        """Repeated tokens matching multiple columns/elements do not produce duplicates."""
        req = LegalRetrievalRequest(
            raw_query="electronic record electronic records computer computer system record"
        )
        resp = retrieval_service.retrieve(req)

        cand_ids = [c.legal_id for c in resp.discovery_candidates]
        assert len(cand_ids) == len(set(cand_ids)), f"Duplicate candidates found: {cand_ids}"


# ===========================================================================
# 9. Empty and Malformed Query Safety Tests
# ===========================================================================


class TestEmptyAndMalformedQueries:
    """Verifies that empty and malformed queries fail safely without throwing exceptions."""

    def test_empty_and_whitespace_queries(self, retrieval_service):
        """Empty and whitespace strings return zero candidates safely."""
        for query in ("", "   ", "\t\n"):
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)
            assert resp.raw_query == query
            assert len(resp.exact_citation_matches) == 0
            assert len(resp.discovery_candidates) == 0
            assert resp.total_candidates_found == 0

    def test_malformed_syntax_queries(self, retrieval_service):
        """FTS5 syntax edge cases and operators are sanitized without crashing."""
        malformed_queries = [
            'NOT OR AND *',
            '"unclosed quote phrase',
            ':::;;;{}[]()',
            'AND AND AND',
            '***',
            'NEAR(term1, term2)',
            'colons:without:space',
        ]
        for query in malformed_queries:
            req = LegalRetrievalRequest(raw_query=query)
            resp = retrieval_service.retrieve(req)
            assert isinstance(resp, LegalRetrievalResponse)
            # Response preserved raw query verbatim
            assert resp.raw_query == query


# ===========================================================================
# 10. Deterministic Ordering and Bounded Result Limits Tests
# ===========================================================================


class TestDeterministicOrderingAndLimits:
    """Verifies stable ranking and bounded limits."""

    def test_deterministic_ordering(self, retrieval_service):
        """Repeated queries yield identical rankings, scores, and IDs."""
        req = LegalRetrievalRequest(raw_query="electronic evidence certificate custody")
        resp1 = retrieval_service.retrieve(req)
        resp2 = retrieval_service.retrieve(req)

        ids1 = [c.legal_id for c in resp1.discovery_candidates]
        ids2 = [c.legal_id for c in resp2.discovery_candidates]
        assert ids1 == ids2

        scores1 = [c.lexical_score for c in resp1.discovery_candidates]
        scores2 = [c.lexical_score for c in resp2.discovery_candidates]
        assert scores1 == scores2

    def test_bounded_result_limits(self, retrieval_service):
        """Result count strictly respects request limit."""
        for limit_val in (1, 2, 5):
            req = LegalRetrievalRequest(raw_query="record", limit=limit_val)
            resp = retrieval_service.retrieve(req)
            assert len(resp.discovery_candidates) <= limit_val


# ===========================================================================
# 11. Separation of Exact Matches and Discovery Candidates Tests
# ===========================================================================


class TestSeparationOfExactMatchesAndDiscovery:
    """Verifies strict separation between exact citation matches and discovery candidates."""

    def test_exact_matches_separate_from_discovery(self, retrieval_service):
        """Exact matches populate exact_citation_matches and are excluded from discovery candidates by default."""
        req = LegalRetrievalRequest(raw_query="Section 66C IT Act")
        resp = retrieval_service.retrieve(req)

        # 1. Exact match container
        assert len(resp.exact_citation_matches) == 1
        assert resp.exact_citation_matches[0].legal_id == "LEG-ITACT-SEC-66C"
        assert resp.exact_citation_matches[0].retrieval_method == "EXACT_CITATION"

        # 2. Discovery candidates container does not duplicate the exact match
        disc_ids = [c.legal_id for c in resp.discovery_candidates]
        assert "LEG-ITACT-SEC-66C" not in disc_ids

        # 3. Discovery candidates contain only LEXICAL_FTS5 results
        for c in resp.discovery_candidates:
            assert c.retrieval_method == "LEXICAL_FTS5"

    def test_raw_query_preserved_verbatim(self, retrieval_service):
        """The verbatim user query is preserved without alteration."""
        raw = "  Section  63   BSA   "
        req = LegalRetrievalRequest(raw_query=raw)
        resp = retrieval_service.retrieve(req)
        assert resp.raw_query == raw


# ===========================================================================
# 12. Procedural Context and Temporal Chronology Tests
# ===========================================================================


class TestProceduralContextAndTemporalStatus:
    """Verifies procedural context forwarding and chronological metadata assessment."""

    def test_context_forwarding_and_unresolved_questions(self, retrieval_service):
        """Request proceeding type and context are forwarded; ULQ flags are attached."""
        req = LegalRetrievalRequest(
            raw_query="certificate requirements for electronic record",
            proceeding_type=ProceedingType.TRIAL,
            evidentiary_context=EvidentiaryContext.PRIMARY_DEVICE,
            conduct_date="2024-05-01",
        )
        resp = retrieval_service.retrieve(req)

        assert resp.proceeding_type == ProceedingType.TRIAL
        assert resp.evidentiary_context == EvidentiaryContext.PRIMARY_DEVICE
        assert resp.conduct_date == "2024-05-01"

        # ULQ-001 is attached when BSA or IEA provisions are retrieved
        assert len(resp.unresolved_legal_questions) >= 1
        assert any("ULQ-001" in q for q in resp.unresolved_legal_questions)

    def test_temporal_status_pre_commencement(self, retrieval_service):
        """Proceeding date prior to 2024-07-01 marks BSA provisions as NOT_COMMENCED_ON_DATE."""
        status = assess_temporal_status(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            conduct_date="2024-03-15",
            proceeding_date="2024-03-15",
        )
        assert status == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE

    def test_temporal_status_struck_down_and_superseded(self):
        """Struck-down and superseded provisions reflect historical statuses when proceeding date provided."""
        assert assess_temporal_status("STRUCK_DOWN", effective_to="2015-03-24", proceeding_date="2024-08-15") == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert assess_temporal_status("SUPERSEDED", effective_to="2024-06-30", proceeding_date="2024-08-15") == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED
        assert assess_temporal_status("IN_FORCE", conduct_date=None, proceeding_date=None) == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert assess_temporal_status("STRUCK_DOWN", proceeding_date=None) == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert assess_temporal_status("SUPERSEDED", proceeding_date=None) == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
