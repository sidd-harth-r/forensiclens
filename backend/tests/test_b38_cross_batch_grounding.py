"""
Regression and validation tests for B3.8-C Cross-Batch Citation Grounding Safeguards.
Verifies:
1. Batch 1 cannot cite a record belonging to Batch 2.
2. A successful batch cannot cite a record belonging to a failed batch.
3. A valid citation to a record in the originating batch remains accepted.
4. Event-ID fallback cannot bypass the batch boundary.
5. Duplicate claims across batches preserve legitimate citations without accepting fabricated cross-batch citations.
6. Multi-record citations within the same batch remain accepted.
"""

import json
import pytest

from app.llm.provider import (
    FakeLLMProvider,
    LLMTimeoutError,
)
from app.verification.extractor import ClaimExtractor
from app.verification.schemas import (
    ClaimType,
    EvidenceRole,
    ExtractionRunStatus,
    VerificationStatus,
)


class ScriptedMultiBatchProvider(FakeLLMProvider):
    """Provider returning scripted responses or exceptions per micro-batch."""

    def __init__(self, outcomes):
        super().__init__()
        self.outcomes = list(outcomes)
        self.call_idx = 0
        self.calls = []

    def generate(self, system_instruction, user_prompt, config=None):
        self.calls.append({"system": system_instruction, "user": user_prompt})
        if self.call_idx >= len(self.outcomes):
            outcome = '{"claims": []}'
        else:
            outcome = self.outcomes[self.call_idx]
            self.call_idx += 1

        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, dict):
            return json.dumps(outcome)
        return outcome


def make_grounding_records():
    return [
        {
            "raw_record_id": "RAW_B1_01",
            "event_id": "EVT_B1_01",
            "evidence_id": "EV_MAIN",
            "text": "Accepted password for alice from 10.0.0.1",
            "line_number": 1,
            "record_no": 1,
        },
        {
            "raw_record_id": "RAW_B1_02",
            "event_id": "EVT_B1_02",
            "evidence_id": "EV_MAIN",
            "text": "Session opened for alice",
            "line_number": 2,
            "record_no": 2,
        },
        {
            "raw_record_id": "RAW_B2_03",
            "event_id": "EVT_B2_03",
            "evidence_id": "EV_MAIN",
            "text": "Failed password for bob from 10.0.0.2",
            "line_number": 3,
            "record_no": 3,
        },
        {
            "raw_record_id": "RAW_B2_04",
            "event_id": "EVT_B2_04",
            "evidence_id": "EV_MAIN",
            "text": "Disconnected from bob",
            "line_number": 4,
            "record_no": 4,
        },
    ]


class TestCrossBatchGroundingSafeguards:
    """Verifies that citation resolution is strictly isolated to originating batch boundaries."""

    def test_batch_1_cannot_cite_record_belonging_to_batch_2(self):
        """
        Batch 1 evaluates [RAW_B1_01, RAW_B1_02].
        Batch 2 evaluates [RAW_B2_03, RAW_B2_04].
        If Batch 1's model output attempts to cite RAW_B2_03 (which exists only in Batch 2),
        the citation is rejected and the claim is discarded.
        """
        records = make_grounding_records()

        # Batch 1 attempts cross-batch citation to RAW_B2_03
        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Bob login failed",
                    "subject": "bob",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.2",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B2_03", "role": "PRIMARY_CITING"}],
                }
            ]
        }
        # Batch 2 cites its own legitimate record RAW_B2_03
        b2_output = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Bob login failed",
                    "subject": "bob",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.2",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B2_03", "role": "PRIMARY_CITING"}],
                }
            ]
        }

        provider = ScriptedMultiBatchProvider([b1_output, b2_output])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        resp = extractor.extract_claims(case_id="CASE_GROUNDING", query="Check logins", evidence_records=records)

        # Only the claim from Batch 2 is accepted; Batch 1's claim was rejected
        assert len(resp.extracted_claims) == 1
        assert resp.extracted_claims[0].evidence_references[0].raw_record_id == "RAW_B2_03"
        # Warning confirms cross-batch citation rejection in Batch 1
        assert any("does not exist in originating batch candidate set" in w for w in resp.warnings)

    def test_successful_batch_cannot_cite_record_belonging_to_failed_batch(self):
        """
        Batch 1 succeeds, but tries to cite RAW_B2_03 (belonging to Batch 2).
        Batch 2 times out and fails.
        Batch 1's cross-batch citation must NOT be accepted, preventing leaked citations from failed batches.
        """
        records = make_grounding_records()

        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Bob login failed",
                    "subject": "bob",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.2",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B2_03", "role": "PRIMARY_CITING"}],
                }
            ]
        }
        b2_timeout = LLMTimeoutError("Inference timed out for batch 2")

        provider = ScriptedMultiBatchProvider([b1_output, b2_timeout])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(case_id="CASE_FAILED_BATCH", query="Check logins", evidence_records=records)

        resp = outcome.response
        run = outcome.run

        # Batch 2 failed, so its records are omitted
        assert resp.omitted_evidence_count == 2
        # Batch 1 succeeded in execution, but its claim was rejected for invalid cross-batch citation
        assert len(resp.extracted_claims) == 0
        assert run.status == ExtractionRunStatus.COMPLETED
        assert any("does not exist in originating batch candidate set" in w for w in resp.warnings)

    def test_valid_citation_in_originating_batch_remains_accepted(self):
        """Valid citations targeting records present within each originating batch are accepted."""
        records = make_grounding_records()

        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "10.0.0.1",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B1_01", "role": "PRIMARY_CITING"}],
                }
            ]
        }
        b2_output = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Bob login failure",
                    "subject": "bob",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.2",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B2_03", "role": "PRIMARY_CITING"}],
                }
            ]
        }

        provider = ScriptedMultiBatchProvider([b1_output, b2_output])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        resp = extractor.extract_claims(case_id="CASE_VALID", query="Check logins", evidence_records=records)

        assert len(resp.extracted_claims) == 2
        cited_ids = {c.evidence_references[0].raw_record_id for c in resp.extracted_claims}
        assert cited_ids == {"RAW_B1_01", "RAW_B2_03"}

    def test_event_id_fallback_cannot_bypass_batch_boundary(self):
        """
        If a claim in Batch 1 does not supply raw_record_id and attempts to cite by
        event_id='EVT_B2_03' (which belongs to Batch 2), the citation is rejected.
        """
        records = make_grounding_records()

        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_FAILURE",
                    "statement": "Bob login failure",
                    "subject": "bob",
                    "action": "LOGIN_FAILURE",
                    "source_ip": "10.0.0.2",
                    # No raw_record_id, attempting event_id fallback across batch
                    "citations": [{"evidence_id": "EV_MAIN", "event_id": "EVT_B2_03", "role": "PRIMARY_CITING"}],
                }
            ]
        }
        b2_output = {"claims": []}

        provider = ScriptedMultiBatchProvider([b1_output, b2_output])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        resp = extractor.extract_claims(case_id="CASE_EVENT_FALLBACK", query="Query", evidence_records=records)

        # Batch 1 claim rejected because event_id EVT_B2_03 is not in Batch 1
        assert len(resp.extracted_claims) == 0
        assert any("does not exist in originating batch candidate set" in w for w in resp.warnings)

    def test_duplicate_claims_across_batches_preserves_legitimate_citations_without_cross_batch_fabrication(self):
        """
        Batch 1 extracts a claim citing RAW_B1_01.
        Batch 2 extracts an identical assertion, legitimately citing RAW_B2_03, but also
        attempting to fabricate a cross-batch citation to RAW_B1_01.
        Outcome:
        - The cross-batch citation in Batch 2 is stripped/rejected.
        - The legitimate citation RAW_B2_03 from Batch 2 is retained.
        """
        records = make_grounding_records()

        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "10.0.0.1",
                    "citations": [{"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B1_01", "role": "PRIMARY_CITING"}],
                }
            ]
        }
        b2_output = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "10.0.0.1",
                    "citations": [
                        # Cross-batch citation to Batch 1: must be rejected
                        {"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B1_01", "role": "SUPPORTING"},
                        # Legitimate citation to Batch 2 record
                        {"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B2_03", "role": "PRIMARY_CITING"},
                    ],
                }
            ]
        }

        provider = ScriptedMultiBatchProvider([b1_output, b2_output])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        resp = extractor.extract_claims(case_id="CASE_DUP_CROSS", query="Query", evidence_records=records)

        # Distinct records (RAW_B1_01 vs RAW_B2_03) are preserved as distinct occurrences
        assert len(resp.extracted_claims) == 2
        # Verify RAW_B1_01 is NOT cited by Claim 2
        claim2 = resp.extracted_claims[1]
        cited_in_claim2 = [ref.raw_record_id for ref in claim2.evidence_references]
        assert "RAW_B1_01" not in cited_in_claim2
        assert cited_in_claim2 == ["RAW_B2_03"]
        # Warning confirms the cross-batch citation was rejected
        assert any("does not exist in originating batch candidate set" in w for w in resp.warnings)

    def test_multi_citation_within_same_batch_is_accepted(self):
        """
        A claim citing two records that BOTH belong to the same originating batch is accepted.
        """
        records = make_grounding_records()

        b1_output = {
            "claims": [
                {
                    "claim_type": "AUTH_SUCCESS",
                    "statement": "Alice login and session",
                    "subject": "alice",
                    "action": "LOGIN_SUCCESS",
                    "source_ip": "10.0.0.1",
                    "citations": [
                        {"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B1_01", "role": "PRIMARY_CITING"},
                        {"evidence_id": "EV_MAIN", "raw_record_id": "RAW_B1_02", "role": "SUPPORTING"},
                    ],
                }
            ]
        }
        b2_output = {"claims": []}

        provider = ScriptedMultiBatchProvider([b1_output, b2_output])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        resp = extractor.extract_claims(case_id="CASE_MULTI_SAME", query="Query", evidence_records=records)

        assert len(resp.extracted_claims) == 1
        claim = resp.extracted_claims[0]
        assert len(claim.evidence_references) == 2
        cited = {r.raw_record_id for r in claim.evidence_references}
        assert cited == {"RAW_B1_01", "RAW_B1_02"}
