"""
Unit and functional tests for Sub-Phase B3.8-B:
Occurrence-grounded, citation-preserving claim deduplication.
"""

import pytest
from pydantic import ValidationError

from app.llm.provider import FakeLLMProvider
from app.verification.extractor import (
    ClaimExtractor,
    reconstruct_claim_with_citations,
)
from app.verification.schemas import (
    Claim,
    ClaimType,
    EvidenceReference,
    EvidenceRole,
    VerificationStatus,
)


@pytest.fixture
def base_claim():
    return Claim(
        claimId="CLM_ORIGINAL",
        caseId="CASE_DEDUP",
        claimType=ClaimType.AUTH_SUCCESS,
        statement="User alice logged in successfully from 192.168.1.10",
        subject="alice",
        action="LOGIN_SUCCESS",
        sourceIp="192.168.1.10",
        currentStatus=VerificationStatus.UNVERIFIED,
        createdAt="2026-11-20T12:00:00Z",
        evidenceReferences=[
            EvidenceReference(
                evidenceId="EV_1",
                rawRecordId="RAW_1",
                role=EvidenceRole.PRIMARY_CITING,
                recordNo=1,
                lineNumber=1,
            )
        ],
    )


class TestB38BDeduplication:
    """Tests for occurrence-grounded deduplication and citation merging."""

    def test_dedup_same_record_same_batch(self):
        """Duplicate model JSON objects citing the same record are collapsed to 1 claim."""
        dup_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice logged in successfully",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "192.168.1.10",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_1", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice logged in successfully",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "192.168.1.10",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_1", "role": "PRIMARY_CITING"}],
                },
            ]
        }
        records = [{"raw_record_id": "RAW_1", "evidence_id": "EV_1", "text": "Accepted password for alice"}]
        provider = FakeLLMProvider(responses=[dup_payload])
        extractor = ClaimExtractor(provider=provider)

        resp = extractor.extract_claims(case_id="CASE_DEDUP", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 1
        assert any("merged citations" in w or "Duplicate claim" in w for w in resp.warnings)

    def test_dedup_disjoint_records_same_timestamp_preserved(self):
        """
        Two distinct raw records (Line 10 and Line 11) sharing the exact same timestamp
        and attributes must be preserved as two distinct claims (never collapsed).
        """
        claims_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Root login failed",
                    "subject": "root",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "203.0.113.10",
                    "timestamp_claimed": "2026-03-29T14:32:00Z",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_10", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Root login failed",
                    "subject": "root",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "203.0.113.10",
                    "timestamp_claimed": "2026-03-29T14:32:00Z",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_11", "role": "PRIMARY_CITING"}],
                },
            ]
        }
        records = [
            {"raw_record_id": "RAW_10", "evidence_id": "EV_1", "text": "Failed password for root", "line_number": 10},
            {"raw_record_id": "RAW_11", "evidence_id": "EV_1", "text": "Failed password for root", "line_number": 11},
        ]
        provider = FakeLLMProvider(responses=[claims_payload])
        extractor = ClaimExtractor(provider=provider)

        resp = extractor.extract_claims(case_id="CASE_DEDUP", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 2
        raw_ids = {c.evidence_references[0].raw_record_id for c in resp.extracted_claims}
        assert raw_ids == {"RAW_10", "RAW_11"}

    def test_dedup_disjoint_records_null_timestamp_preserved(self):
        """
        Distinct forensic occurrences without timestamps (null timestamp) across different
        raw records must be preserved and never collapsed.
        """
        claims_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Failed login for admin",
                    "subject": "admin",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.1",
                    "timestamp_claimed": None,
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_1", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Failed login for admin",
                    "subject": "admin",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.1",
                    "timestamp_claimed": None,
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_2", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Failed login for admin",
                    "subject": "admin",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.1",
                    "timestamp_claimed": None,
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_3", "role": "PRIMARY_CITING"}],
                },
            ]
        }
        records = [
            {"raw_record_id": "RAW_1", "evidence_id": "EV_1", "text": "Failed password for admin 1"},
            {"raw_record_id": "RAW_2", "evidence_id": "EV_1", "text": "Failed password for admin 2"},
            {"raw_record_id": "RAW_3", "evidence_id": "EV_1", "text": "Failed password for admin 3"},
        ]
        provider = FakeLLMProvider(responses=[claims_payload])
        extractor = ClaimExtractor(provider=provider)

        resp = extractor.extract_claims(case_id="CASE_DEDUP", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 3
        cited = [c.evidence_references[0].raw_record_id for c in resp.extracted_claims]
        assert cited == ["RAW_1", "RAW_2", "RAW_3"]

    def test_dedup_immutable_reconstruction_validation(self, base_claim):
        """
        reconstruct_claim_with_citations creates a new validated Claim and leaves the
        target Claim instance unmodified.
        """
        new_ref = EvidenceReference(
            evidenceId="EV_1",
            rawRecordId="RAW_2",
            role=EvidenceRole.SUPPORTING,
            recordNo=2,
            lineNumber=2,
        )

        reconstructed = reconstruct_claim_with_citations(base_claim, [new_ref])

        # Target is not mutated
        assert len(base_claim.evidence_references) == 1
        assert base_claim.evidence_references[0].raw_record_id == "RAW_1"

        # Reconstructed object has both citations
        assert len(reconstructed.evidence_references) == 2
        ref_ids = [r.raw_record_id for r in reconstructed.evidence_references]
        assert ref_ids == ["RAW_1", "RAW_2"]
        # Merged reference has the target's claim_id
        assert reconstructed.evidence_references[1].claim_id == base_claim.claim_id

    def test_dedup_invalid_merged_reference_rejected(self, base_claim):
        """Injecting a corrupt reference into merged citations raises ValidationError."""
        # Missing all targets (no raw_record_id, event_id, snippet)
        invalid_ref = {
            "evidence_id": "EV_1",
            "role": "PRIMARY_CITING",
        }

        with pytest.raises(ValidationError):
            reconstruct_claim_with_citations(base_claim, [invalid_ref])

        # Target is still unmodified
        assert len(base_claim.evidence_references) == 1

    def test_dedup_merges_new_citations_end_to_end(self):
        """
        When duplicate claims are generated for the same occurrence with an additional citation,
        the citation is merged without losing the original citation.
        """
        claims_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "192.168.1.10",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_1", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "192.168.1.10",
                    "citations": [
                        {"evidence_id": "EV_1", "raw_record_id": "RAW_1", "role": "PRIMARY_CITING"},
                        {"evidence_id": "EV_1", "raw_record_id": "RAW_2", "role": "SUPPORTING"},
                    ],
                },
            ]
        }
        records = [
            {"raw_record_id": "RAW_1", "evidence_id": "EV_1", "text": "Accepted password for alice"},
            {"raw_record_id": "RAW_2", "evidence_id": "EV_1", "text": "Session opened for alice"},
        ]
        provider = FakeLLMProvider(responses=[claims_payload])
        extractor = ClaimExtractor(provider=provider)

        resp = extractor.extract_claims(case_id="CASE_DEDUP", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 1
        claim = resp.extracted_claims[0]
        # Citations from both duplicates merged
        assert len(claim.evidence_references) == 2
        raw_ids = [r.raw_record_id for r in claim.evidence_references]
        assert "RAW_1" in raw_ids
        assert "RAW_2" in raw_ids

    def test_distinct_events_same_record_preserved(self):
        """Multiple distinct events in the same raw record (e.g. AUTH and SESSION) are preserved."""
        claims_payload = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice authenticated successfully",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "192.168.1.10",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_COMPOUND", "role": "PRIMARY_CITING"}],
                },
                {
                    "claim_type": "SESSION_START",
                    "statement": "Session opened for alice",
                    "subject": "alice",
                    "action": "SESSION_OPEN",
                    "citations": [{"evidence_id": "EV_1", "raw_record_id": "RAW_COMPOUND", "role": "PRIMARY_CITING"}],
                },
            ]
        }
        records = [{"raw_record_id": "RAW_COMPOUND", "evidence_id": "EV_1", "text": "Accepted password and session opened"}]
        provider = FakeLLMProvider(responses=[claims_payload])
        extractor = ClaimExtractor(provider=provider)

        resp = extractor.extract_claims(case_id="CASE_DEDUP", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 2
        types = {c.claim_type for c in resp.extracted_claims}
        assert types == {ClaimType.AUTH_SUCCESS, ClaimType.SESSION_START}
