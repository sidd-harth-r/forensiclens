"""
Unit and Integration Tests for ForensicLens Milestone B4.3.4.4 & B4.3.4.4-R:
Temporal and Version Gating Engine Correctness Corrections.

Tests:
1. IT Act Section 66A with proceeding date before 2015-03-24 (CURRENT_IN_FORCE).
2. IT Act Section 66A with proceeding date after 2015-03-24 (HISTORICAL_STRUCK_DOWN).
3. Missing proceeding date for struck-down provisions (HUMAN_REVIEW_REQUIRED).
4. Missing proceeding date for superseded provisions (HUMAN_REVIEW_REQUIRED).
5. Pre-July 2024 conduct with post-July 2024 proceeding without institution date (HUMAN_REVIEW_REQUIRED).
6. Verified proceeding instituted before 1 July 2024 (UNRESOLVED_TRANSITIONAL under BNSS 531(2)(a)).
7. Proceeding instituted on or after 1 July 2024 (HISTORICAL_SUPERSEDED).
8. Invalid ISO dates and impossible calendar dates rejected with ValueError.
9. Existing BSA/IEA boundary behavior (2024-06-30 vs 2024-07-01, ULQ-001).
10. Existing hybrid retrieval scores and ranks unaltered by temporal assessment.
11. Exact-citation retrieval score independence from discovery ranking scores.
12. Backward compatibility when temporal fields are omitted.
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
    TemporalAssessment,
    TemporalAssessmentStatus,
    parse_iso_date,
)
from app.legal.retrieval import (
    LegalRetrievalService,
    assess_temporal_details,
    assess_temporal_status,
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
# 1. Deterministic Temporal Assessment Unit Tests
# ===========================================================================


class TestTemporalAssessmentUnit:
    """Direct unit tests for assess_temporal_details and assess_temporal_status."""

    def test_current_in_force_on_verified_date(self):
        """Current provision is marked CURRENT_IN_FORCE when proceeding date is on/after commencement."""
        # BSA 2023 commenced 2024-07-01
        result = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            proceeding_date="2024-08-15",
            legal_id="LEG-BSA-SEC-63",
        )
        assert result.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert "in force on proceeding date 2024-08-15" in result.explanation
        assert result.unresolved_facts == []

        # IT Act 2000 commenced 2000-10-17
        it_res = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2000-10-17",
            effective_to=None,
            proceeding_date="2024-08-15",
            legal_id="LEG-ITACT-SEC-43",
        )
        assert it_res.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert it_res.unresolved_facts == []

    def test_historical_superseded_provision(self):
        """Superseded provision evaluated on proceeding date after effective_to."""
        # IEA 1872 Section 65B superseded by BSA Section 63 on 2024-07-01
        result = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="2000-10-17",
            effective_to="2024-06-30",
            proceeding_date="2024-08-15",
            legal_id="LEG-IEA-SEC-65B",
            superseded_by_legal_id="LEG-BSA-SEC-63",
        )
        assert result.status == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED
        assert "superseded on 2024-06-30 by LEG-BSA-SEC-63" in result.explanation
        assert any("LEG-BSA-SEC-63" in f for f in result.unresolved_facts)

    def test_it_act_66a_proceeding_date_before_invalidation(self):
        """IT Act Section 66A evaluated on proceeding date before 2015-03-24 was CURRENT_IN_FORCE."""
        # Section 66A was commenced on 2009-10-27 and struck down on 2015-03-24
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date="2012-05-01",
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert "in force on proceeding date 2012-05-01" in result.explanation
        assert "subsequently judicially invalidated on 2015-03-24" in result.explanation
        assert result.unresolved_facts == []

    def test_it_act_66a_proceeding_date_after_invalidation(self):
        """IT Act Section 66A evaluated on proceeding date on/after 2015-03-24 is HISTORICAL_STRUCK_DOWN."""
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date="2024-08-15",
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert "Shreya Singhal v. Union of India" in result.explanation
        assert "two-judge bench" in result.explanation
        assert "2015-03-24" in result.explanation
        assert any("Judicially invalidated" in f for f in result.unresolved_facts)

    def test_it_act_66a_immediately_before_24_march_2015(self):
        """IT Act Section 66A on day immediately before invalidation (2015-03-23) was CURRENT_IN_FORCE."""
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date="2015-03-23",
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert "in force on proceeding date 2015-03-23" in result.explanation
        assert "subsequently judicially invalidated on 2015-03-24" in result.explanation
        assert result.unresolved_facts == []

    def test_it_act_66a_on_24_march_2015(self):
        """IT Act Section 66A on exact day of invalidation (2015-03-24) is HISTORICAL_STRUCK_DOWN."""
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date="2015-03-24",
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert "two-judge bench" in result.explanation
        assert "2015-03-24" in result.explanation
        assert any("Judicially invalidated" in f for f in result.unresolved_facts)

    def test_it_act_66a_immediately_after_24_march_2015(self):
        """IT Act Section 66A on day immediately after invalidation (2015-03-25) is HISTORICAL_STRUCK_DOWN."""
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date="2015-03-25",
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert "two-judge bench" in result.explanation
        assert "2015-03-24" in result.explanation
        assert any("Judicially invalidated" in f for f in result.unresolved_facts)

    def test_missing_proceeding_date_for_struck_down_provision(self):
        """Missing proceeding date for struck-down provision returns HUMAN_REVIEW_REQUIRED."""
        result = assess_temporal_details(
            status="STRUCK_DOWN",
            effective_from="2009-10-27",
            effective_to="2015-03-24",
            proceeding_date=None,
            legal_id="LEG-ITACT-SEC-66A",
        )
        assert result.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in result.explanation
        assert "judicially invalidated" in result.explanation
        assert any("Missing proceeding_date" in f for f in result.unresolved_facts)

    def test_missing_proceeding_date_for_superseded_provision(self):
        """Missing proceeding date for superseded provision returns HUMAN_REVIEW_REQUIRED."""
        result = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="2000-10-17",
            effective_to="2024-06-30",
            proceeding_date=None,
            legal_id="LEG-IEA-SEC-65B",
            superseded_by_legal_id="LEG-BSA-SEC-63",
        )
        assert result.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in result.explanation
        assert "superseded by LEG-BSA-SEC-63" in result.explanation
        assert any("Missing proceeding_date" in f for f in result.unresolved_facts)

    def test_not_commenced_on_proceeding_date(self):
        """Provision evaluated before its verified commencement date produces NOT_COMMENCED_ON_DATE."""
        # BSA Section 63 evaluated on proceeding date 2024-06-30 (day before 2024-07-01)
        result = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            proceeding_date="2024-06-30",
            legal_id="LEG-BSA-SEC-63",
        )
        assert result.status == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE
        assert "had not commenced on proceeding date 2024-06-30" in result.explanation
        assert result.unresolved_facts == []

        # IT Act Section 66C (commenced 2009-10-27) evaluated in 2005
        it_res = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2009-10-27",
            effective_to=None,
            proceeding_date="2005-01-01",
            legal_id="LEG-ITACT-SEC-66C",
        )
        assert it_res.status == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE

    def test_missing_proceeding_date_requires_human_review(self):
        """Missing proceeding date must produce HUMAN_REVIEW_REQUIRED; conduct_date is not substituted."""
        # In-force provision with no dates provided
        result = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            proceeding_date=None,
            conduct_date=None,
            legal_id="LEG-BSA-SEC-63",
        )
        assert result.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in result.explanation
        assert any("Missing proceeding_date" in f for f in result.unresolved_facts)

        # In-force provision with conduct_date provided but proceeding_date omitted
        res_with_cond = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            conduct_date="2024-08-01",
            proceeding_date=None,
            legal_id="LEG-BSA-SEC-63",
        )
        assert res_with_cond.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in res_with_cond.explanation

    def test_unresolved_transitional_evidentiary_ulq001(self):
        """Pre-July 2024 conduct with post-July 2024 proceeding triggers ULQ-001 UNRESOLVED_TRANSITIONAL."""
        # For IEA Section 65B
        iea_res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="2000-10-17",
            effective_to="2024-06-30",
            conduct_date="2024-05-15",
            proceeding_date="2024-08-01",
            legal_id="LEG-IEA-SEC-65B",
            superseded_by_legal_id="LEG-BSA-SEC-63",
        )
        assert iea_res.status == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-001" in iea_res.explanation
        assert "Section 170" in iea_res.explanation
        assert any("Transitional certificate admissibility" in f for f in iea_res.unresolved_facts)

        # For BSA Section 63
        bsa_res = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            effective_to=None,
            conduct_date="2024-05-15",
            proceeding_date="2024-08-01",
            legal_id="LEG-BSA-SEC-63",
        )
        assert bsa_res.status == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-001" in bsa_res.explanation

    def test_ulq002_pre_july_conduct_without_institution_date_requires_human_review(self):
        """Missing institution date for procedural provision across July 1, 2024 returns HUMAN_REVIEW_REQUIRED."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2024-04-10",
            proceeding_date="2024-09-01",
            proceeding_institution_date=None,
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
        )
        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding_institution_date" in res.explanation
        assert "BNSS Section 531(2)(a)" in res.explanation
        assert any("Missing proceeding_institution_date" in f for f in res.unresolved_facts)

    def test_ulq002_verified_pending_immediately_before_commencement(self):
        """Proceeding instituted before July 1, 2024 verified pending immediately before commencement returns UNRESOLVED_TRANSITIONAL."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2024-04-10",
            proceeding_institution_date="2024-05-15",
            pending_at_commencement=True,
            proceeding_date="2024-09-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
        )
        assert res.status == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-002" in res.explanation
        assert "BNSS Section 531(2)(a)" in res.explanation
        assert "instituted on 2024-05-15" in res.explanation
        assert "verified pending immediately before commencement" in res.explanation
        assert any("BNSS Section 531(2)(a)" in f for f in res.unresolved_facts)

    def test_ulq002_verified_concluded_before_commencement(self):
        """Proceeding instituted before July 1, 2024 verified concluded before commencement returns HISTORICAL_SUPERSEDED."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2023-12-10",
            proceeding_institution_date="2024-01-15",
            pending_at_commencement=False,
            proceeding_date="2024-09-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
            superseded_by_legal_id="LEG-BNSS-SEC-175",
        )
        assert res.status == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED
        assert "instituted on 2024-01-15" in res.explanation
        assert "verified not pending immediately before July 1, 2024" in res.explanation
        assert "pending-proceeding savings under BNSS Section 531(2)(a) does not apply" in res.explanation
        assert "superseded on 2024-06-30 by LEG-BNSS-SEC-175" in res.explanation

    def test_ulq002_unknown_pending_status_requires_human_review(self):
        """Proceeding instituted before July 1, 2024 with unknown pending status returns HUMAN_REVIEW_REQUIRED."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2024-04-10",
            proceeding_institution_date="2024-05-15",
            pending_at_commencement=None,
            proceeding_date="2024-09-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
        )
        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "instituted on 2024-05-15" in res.explanation
        assert "pending status immediately before commencement is unverified" in res.explanation
        assert "human review required" in res.explanation
        assert any("Unverified pending_at_commencement" in f for f in res.unresolved_facts)

    def test_ulq002_proceeding_instituted_on_or_after_july_2024(self):
        """Proceeding instituted on or after July 1, 2024 (without contradictory pending flag) returns HISTORICAL_SUPERSEDED."""
        for pending_flag in (None, False):
            res = assess_temporal_details(
                status="SUPERSEDED",
                effective_from="1974-04-01",
                effective_to="2024-06-30",
                conduct_date="2024-04-10",
                proceeding_institution_date="2024-07-15",
                pending_at_commencement=pending_flag,
                proceeding_date="2024-09-01",
                proceeding_type=ProceedingType.INVESTIGATION,
                legal_id="LEG-CRPC-SEC-161",
                superseded_by_legal_id="LEG-BNSS-SEC-175",
            )
            assert res.status == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED
            assert "instituted on 2024-07-15 (on/after July 1, 2024)" in res.explanation
            assert "pending-proceeding savings under BNSS Section 531(2)(a) does not apply" in res.explanation

    def test_ulq002_contradictory_institution_date_after_proceeding_date(self):
        """Institution date subsequent to reference proceeding date produces HUMAN_REVIEW_REQUIRED."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2024-04-10",
            proceeding_institution_date="2024-10-01",
            proceeding_date="2024-09-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
        )
        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Contradictory transitional inputs" in res.explanation
        assert "is subsequent to proceeding_date" in res.explanation
        assert any("Contradictory input dates" in f for f in res.unresolved_facts)

    def test_ulq002_contradictory_post_commencement_institution_with_pending_flag(self):
        """Post-commencement institution with pending_at_commencement=True is contradictory and produces HUMAN_REVIEW_REQUIRED."""
        res = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="1974-04-01",
            effective_to="2024-06-30",
            conduct_date="2024-04-10",
            proceeding_institution_date="2024-07-15",
            pending_at_commencement=True,
            proceeding_date="2024-09-01",
            proceeding_type=ProceedingType.INVESTIGATION,
            legal_id="LEG-CRPC-SEC-161",
            superseded_by_legal_id="LEG-BNSS-SEC-175",
        )
        assert res.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Contradictory transitional inputs" in res.explanation
        assert "cannot factually have been pending immediately before commencement" in res.explanation
        assert any("Contradictory transitional inputs" in f for f in res.unresolved_facts)

    def test_missing_commencement_metadata(self):
        """In-force provision without commencement metadata produces HUMAN_REVIEW_REQUIRED."""
        result = assess_temporal_details(
            status="IN_FORCE",
            effective_from=None,
            effective_to=None,
            proceeding_date="2024-08-15",
            legal_id="LEG-UNKNOWN-001",
        )
        assert result.status == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "lacks verified statutory commencement date" in result.explanation
        assert any("Missing effective_from date" in f for f in result.unresolved_facts)

    def test_exact_date_boundaries(self):
        """Boundary analysis: commencement day, day before, last day in force, day after repeal."""
        # Boundary 1: Day before BSA commencement (2024-06-30)
        bsa_day_before = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            proceeding_date="2024-06-30",
            legal_id="LEG-BSA-SEC-63",
        )
        assert bsa_day_before.status == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE

        # Boundary 2: BSA commencement day (2024-07-01) with conduct on commencement day
        bsa_commence_day = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            conduct_date="2024-07-01",
            proceeding_date="2024-07-01",
            legal_id="LEG-BSA-SEC-63",
        )
        assert bsa_commence_day.status == TemporalAssessmentStatus.CURRENT_IN_FORCE

        # Boundary 3: Last day of IEA 65B in force (2024-06-30)
        iea_last_day = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="2000-10-17",
            effective_to="2024-06-30",
            conduct_date="2024-06-30",
            proceeding_date="2024-06-30",
            legal_id="LEG-IEA-SEC-65B",
            superseded_by_legal_id="LEG-BSA-SEC-63",
        )
        assert iea_last_day.status == TemporalAssessmentStatus.CURRENT_IN_FORCE

        # Boundary 4: Day after IEA 65B repeal (2024-07-01) with post-commencement conduct
        iea_day_after = assess_temporal_details(
            status="SUPERSEDED",
            effective_from="2000-10-17",
            effective_to="2024-06-30",
            conduct_date="2024-07-01",
            proceeding_date="2024-07-01",
            legal_id="LEG-IEA-SEC-65B",
            superseded_by_legal_id="LEG-BSA-SEC-63",
        )
        assert iea_day_after.status == TemporalAssessmentStatus.HISTORICAL_SUPERSEDED

    def test_date_validation_rejects_invalid_and_impossible_dates(self):
        """Calendar date validation rejects impossible dates and malformed strings."""
        # Impossible calendar date: February 30
        with pytest.raises(ValueError, match="Invalid proceeding_date calendar date"):
            assess_temporal_details(
                status="IN_FORCE",
                effective_from="2024-07-01",
                proceeding_date="2024-02-30",
            )

        # Leap year violation: February 29 on non-leap year (2023)
        with pytest.raises(ValueError, match="Invalid conduct_date calendar date"):
            assess_temporal_details(
                status="IN_FORCE",
                effective_from="2024-07-01",
                proceeding_date="2024-08-01",
                conduct_date="2023-02-29",
            )

        # Month out of range (13)
        with pytest.raises(ValueError, match="Invalid proceeding_institution_date calendar date"):
            assess_temporal_details(
                status="IN_FORCE",
                effective_from="2024-07-01",
                proceeding_date="2024-08-01",
                proceeding_institution_date="2024-13-01",
            )

        # Malformed format (slashes)
        with pytest.raises(ValueError, match="Invalid proceeding_date format"):
            assess_temporal_details(
                status="IN_FORCE",
                effective_from="2024-07-01",
                proceeding_date="2024/07/01",
            )

        # Pydantic request model validation rejects impossible dates
        with pytest.raises(ValueError):
            LegalRetrievalRequest(raw_query="theft", proceeding_date="2024-02-30")

    def test_assess_temporal_status_backward_compatibility(self):
        """assess_temporal_status returns exact enum matching assess_temporal_details.status."""
        detail = assess_temporal_details(
            status="IN_FORCE",
            effective_from="2024-07-01",
            proceeding_date="2024-08-15",
            legal_id="LEG-BSA-SEC-63",
        )
        status = assess_temporal_status(
            status="IN_FORCE",
            effective_from="2024-07-01",
            proceeding_date="2024-08-15",
            legal_id="LEG-BSA-SEC-63",
        )
        assert status == detail.status == TemporalAssessmentStatus.CURRENT_IN_FORCE


# ===========================================================================
# 2. Pipeline Integration Tests
# ===========================================================================


class TestTemporalRetrievalPipeline:
    """Integration tests verifying temporal assessment within the legal retrieval pipeline."""

    def test_exact_lookup_historical_struck_down_provision(self, retrieval_service):
        """Exact citation for judicially invalidated provision evaluated post-invalidation."""
        req = LegalRetrievalRequest(
            raw_query="Section 66A IT Act",
            proceeding_date="2024-08-15",
        )
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match is not None
        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66A"
        assert match.temporal_assessment == TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
        assert match.judicial_status == "STRUCK_DOWN"
        assert match.judicial_invalidation_note is not None
        assert "Shreya Singhal v. Union of India" in match.judicial_invalidation_note
        assert "two-judge bench" in (match.temporal_explanation or "")
        assert match.retrieval_method == "EXACT_CITATION"

    def test_exact_lookup_struck_down_provision_pre_invalidation_date(self, retrieval_service):
        """Exact citation for Section 66A with proceeding date before 2015-03-24 was CURRENT_IN_FORCE."""
        req = LegalRetrievalRequest(
            raw_query="Section 66A IT Act",
            proceeding_date="2012-05-01",
        )
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66A"
        # On 2012-05-01, the provision was active in force
        assert match.temporal_assessment == TemporalAssessmentStatus.CURRENT_IN_FORCE
        assert "in force on proceeding date 2012-05-01" in (match.temporal_explanation or "")
        # Judicial invalidation note is retained as a separate descriptive field
        assert match.judicial_status == "STRUCK_DOWN"
        assert match.judicial_invalidation_note is not None

    def test_exact_lookup_struck_down_provision_missing_proceeding_date(self, retrieval_service):
        """Exact citation for Section 66A without proceeding date produces HUMAN_REVIEW_REQUIRED."""
        req = LegalRetrievalRequest(
            raw_query="Section 66A IT Act",
            proceeding_date=None,
        )
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66A"
        assert match.temporal_assessment == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
        assert "Missing proceeding date" in (match.temporal_explanation or "")
        # Separate descriptive fields remain intact
        assert match.judicial_status == "STRUCK_DOWN"
        assert match.judicial_invalidation_note is not None

    def test_exact_lookup_unresolved_transitional(self, retrieval_service):
        """Exact citation for IEA 65B under transitional dates yields UNRESOLVED_TRANSITIONAL."""
        req = LegalRetrievalRequest(
            raw_query="Section 65B Indian Evidence Act",
            conduct_date="2024-05-01",
            proceeding_date="2024-08-15",
            proceeding_type=ProceedingType.TRIAL,
            evidentiary_context=EvidentiaryContext.PRIMARY_DEVICE,
        )
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-IEA-SEC-65B"
        assert match.temporal_assessment == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
        assert "ULQ-001" in (match.temporal_explanation or "")
        assert match.savings_provisions_note is not None
        assert any("ULQ-001" in q for q in resp.unresolved_legal_questions)

    def test_exact_lookup_not_commenced_on_proceeding_date(self, retrieval_service):
        """Exact citation for BSA provision before 2024-07-01 marks NOT_COMMENCED_ON_DATE."""
        req = LegalRetrievalRequest(
            raw_query="Section 63 BSA",
            proceeding_date="2024-06-30",
        )
        resp = retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-BSA-SEC-63"
        assert match.temporal_assessment == TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE
        assert "had not commenced on proceeding date 2024-06-30" in (match.temporal_explanation or "")

    def test_lexical_discovery_temporal_explanation_populated(self, retrieval_service):
        """Lexical discovery candidates have temporal_explanation and unresolved_facts populated."""
        req = LegalRetrievalRequest(
            raw_query="admissibility of electronic records certificate",
            conduct_date="2024-05-01",
            proceeding_date="2024-08-15",
            limit=5,
        )
        resp = retrieval_service.retrieve(req)

        assert len(resp.discovery_candidates) > 0
        for cand in resp.discovery_candidates:
            assert cand.temporal_assessment is not None
            assert isinstance(cand.temporal_explanation, str)
            assert len(cand.temporal_explanation) > 0
            assert isinstance(cand.unresolved_facts, list)

            # Provisions traversing the July 2024 boundary must flag transitional status
            if cand.legal_id in ("LEG-IEA-SEC-65B", "LEG-BSA-SEC-63"):
                assert cand.temporal_assessment == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
                assert "ULQ-001" in cand.temporal_explanation

    def test_exact_citation_score_independence(self, retrieval_service):
        """Exact citation results remain structural matches independent of discovery ranking scores."""
        req = LegalRetrievalRequest(
            raw_query="Section 66C Information Technology Act",
            proceeding_date="2024-08-15",
            limit=10,
        )
        resp = retrieval_service.retrieve(req)

        assert len(resp.exact_citation_matches) == 1
        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66C"
        assert match.retrieval_method == "EXACT_CITATION"

        # By default exclude_exact_from_discovery is True, so match is excluded from discovery
        discovery_ids = [c.legal_id for c in resp.discovery_candidates]
        assert match.legal_id not in discovery_ids

    def test_ranking_scores_unaltered_by_temporal_assessment(self, retrieval_service):
        """Temporal assessment must strictly not alter candidate ranks, lexical, semantic, or RRF scores."""
        # Run query with no temporal dates
        req_neutral = LegalRetrievalRequest(
            raw_query="unauthorized access computer system data damage",
            limit=5,
        )
        resp_neutral = retrieval_service.retrieve(req_neutral)

        # Run same query with explicit proceeding date
        req_dated = LegalRetrievalRequest(
            raw_query="unauthorized access computer system data damage",
            proceeding_date="2024-08-15",
            limit=5,
        )
        resp_dated = retrieval_service.retrieve(req_dated)

        assert len(resp_neutral.discovery_candidates) == len(resp_dated.discovery_candidates)

        for c_neutral, c_dated in zip(resp_neutral.discovery_candidates, resp_dated.discovery_candidates):
            # Identification, ordering, and scores must be mathematically identical
            assert c_neutral.legal_id == c_dated.legal_id
            assert c_neutral.retrieval_method == c_dated.retrieval_method
            assert c_neutral.lexical_rank == c_dated.lexical_rank
            assert c_neutral.lexical_score == c_dated.lexical_score
            assert c_neutral.semantic_rank == c_dated.semantic_rank
            assert c_neutral.semantic_score == c_dated.semantic_score
            assert c_neutral.fused_rank == c_dated.fused_rank
            assert c_neutral.rrf_score == c_dated.rrf_score
            assert c_neutral.reranker_rank == c_dated.reranker_rank
            assert c_neutral.reranker_score == c_dated.reranker_score

            # Temporal assessment fields reflect presence vs absence of proceeding_date
            if c_neutral.statutory_status == "IN_FORCE":
                assert c_neutral.temporal_assessment == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
                assert c_dated.temporal_assessment == TemporalAssessmentStatus.CURRENT_IN_FORCE

    def test_backward_compatibility_omitted_temporal_fields(self, retrieval_service):
        """Retrieval request executes cleanly when temporal fields are completely omitted."""
        req = LegalRetrievalRequest(raw_query="identity theft password fraud")
        resp = retrieval_service.retrieve(req)

        assert resp.raw_query == "identity theft password fraud"
        assert resp.conduct_date is None
        assert resp.proceeding_date is None
        assert resp.proceeding_institution_date is None
        assert resp.pending_at_commencement is None
        assert resp.proceeding_type is None
        assert resp.evidentiary_context is None

        # When proceeding_date is omitted, temporal status for all provisions is HUMAN_REVIEW_REQUIRED
        for cand in resp.discovery_candidates:
            assert cand.temporal_assessment == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
            assert "Missing proceeding date" in (cand.temporal_explanation or "")

    def test_pipeline_pending_at_commencement_forwarding(self, retrieval_service):
        """LegalRetrievalRequest forwards pending_at_commencement cleanly through retrieval pipeline."""
        req = LegalRetrievalRequest(
            raw_query="Section 65B Indian Evidence Act",
            conduct_date="2024-05-01",
            proceeding_date="2024-08-15",
            proceeding_institution_date="2024-05-15",
            pending_at_commencement=True,
            proceeding_type=ProceedingType.TRIAL,
            evidentiary_context=EvidentiaryContext.PRIMARY_DEVICE,
        )
        resp = retrieval_service.retrieve(req)

        assert resp.pending_at_commencement is True
        assert resp.proceeding_institution_date == "2024-05-15"
        assert len(resp.exact_citation_matches) == 1
        assert resp.exact_citation_matches[0].legal_id == "LEG-IEA-SEC-65B"
