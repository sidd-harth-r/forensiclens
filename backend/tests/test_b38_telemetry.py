"""
Unit and functional tests for Sub-Phase B3.8-C:
Batch-level failure isolation, partial completion semantics, and execution telemetry.
"""

import pytest

from app.llm.provider import (
    BaseLLMProvider,
    ExtractionConfig,
    FakeLLMProvider,
    LLMOutputFormatError,
    LLMProviderError,
    LLMTimeoutError,
)
from app.verification.extractor import (
    ClaimExtractor,
    ERROR_MALFORMED_OUTPUT,
    ERROR_PROVIDER_TIMEOUT,
)
from app.verification.schemas import (
    ExtractionRunStatus,
    VerificationStatus,
)


class ScriptedMultiBatchProvider(FakeLLMProvider):
    """Provider yielding scripted responses or exceptions per micro-batch."""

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
        return outcome


def make_test_records(n: int):
    return [
        {
            "raw_record_id": f"REC_{i:03d}",
            "evidence_id": "EV_TEST",
            "text": f"Log record {i} for alice",
            "line_number": i + 1,
        }
        for i in range(n)
    ]


class TestB38CPartialCompletionAndTelemetry:
    """Tests for batch failure isolation, partial completion, and telemetry."""

    def test_batch_timeout_isolation(self):
        """
        3 batches of 2 records each (6 total).
        Batch 1 succeeds (1 claim).
        Batch 2 times out (LLMTimeoutError).
        Batch 3 succeeds (1 claim).
        Outcome: Status COMPLETED, omitted_evidence_count = 2, 2 claims returned.
        """
        records = make_test_records(6)
        batch1_json = (
            '{"claims": [{"claim_type": "AUTH_SUCCESS", "statement": "User 0 login", '
            '"action": "LOGIN_SUCCESS", "citations": [{"evidence_id": "EV_TEST", "raw_record_id": "REC_000"}]}]}'
        )
        batch2_error = LLMTimeoutError("Inference timed out after 30s")
        batch3_json = (
            '{"claims": [{"claim_type": "AUTH_SUCCESS", "statement": "User 4 login", '
            '"action": "LOGIN_SUCCESS", "citations": [{"evidence_id": "EV_TEST", "raw_record_id": "REC_004"}]}]}'
        )

        provider = ScriptedMultiBatchProvider([batch1_json, batch2_error, batch3_json])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(
            case_id="CASE_PARTIAL",
            query="Check logins",
            evidence_records=records,
        )

        resp = outcome.response
        run = outcome.run

        # Verification: Run succeeded with partial results
        assert run.status == ExtractionRunStatus.COMPLETED
        assert resp.omitted_evidence_count == 2
        assert len(resp.extracted_claims) == 2
        assert run.claims_extracted_count == 2

        # Telemetry in run.result
        res = run.result
        assert res["batches_total"] == 3
        assert res["batches_succeeded"] == 2
        assert res["batches_failed"] == 1
        assert "REC_002" in res["failed_record_ids"]
        assert "REC_003" in res["failed_record_ids"]

    def test_benign_records_not_omitted(self):
        """
        A batch that succeeds and extracts 0 claims (benign evidence) has
        omitted_evidence_count = 0 and status COMPLETED.
        """
        records = make_test_records(2)
        provider = ScriptedMultiBatchProvider(['{"claims": []}'])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(
            case_id="CASE_BENIGN",
            query="Check logins",
            evidence_records=records,
        )

        assert outcome.run.status == ExtractionRunStatus.COMPLETED
        assert outcome.response.omitted_evidence_count == 0
        assert len(outcome.response.extracted_claims) == 0

    def test_malformed_batch_isolation(self):
        """
        Batch 1 has malformed JSON output; Batch 2 succeeds.
        Outcome: Status COMPLETED, Batch 1 records marked omitted, Batch 2 claims extracted.
        """
        records = make_test_records(4)
        batch1_error = LLMOutputFormatError("Model output is not valid JSON")
        batch2_json = (
            '{"claims": [{"claim_type": "AUTH_SUCCESS", "statement": "User 2 login", '
            '"action": "LOGIN_SUCCESS", "citations": [{"evidence_id": "EV_TEST", "raw_record_id": "REC_002"}]}]}'
        )

        provider = ScriptedMultiBatchProvider([batch1_error, batch2_json])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(
            case_id="CASE_MALFORMED",
            query="Check logins",
            evidence_records=records,
        )

        assert outcome.run.status == ExtractionRunStatus.COMPLETED
        assert outcome.response.omitted_evidence_count == 2
        assert len(outcome.response.extracted_claims) == 1
        assert any("MALFORMED_OUTPUT" in w for w in outcome.response.warnings)

    def test_all_batches_fail_prioritizes_timeout(self):
        """
        When all batches fail, the run fails atomically with status FAILED.
        If errors are mixed (Timeout and Malformed), PROVIDER_TIMEOUT is prioritized.
        """
        records = make_test_records(4)
        batch1_malformed = LLMOutputFormatError("Broken JSON")
        batch2_timeout = LLMTimeoutError("Inference timed out")

        provider = ScriptedMultiBatchProvider([batch1_malformed, batch2_timeout])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        with pytest.raises(LLMTimeoutError):
            try:
                extractor.extract_with_provenance(
                    case_id="CASE_ALL_FAIL",
                    query="Query",
                    evidence_records=records,
                )
            except LLMTimeoutError as exc:
                run = getattr(exc, "extraction_run", None)
                assert run is not None
                assert run.status == ExtractionRunStatus.FAILED
                assert run.error_category == ERROR_PROVIDER_TIMEOUT
                assert run.claims_extracted_count == 0
                raise

    def test_batch_telemetry_captures_latency_and_ids(self):
        """
        Every batch produces structured telemetry with latency_ms, status, record_ids,
        and claims_extracted.
        """
        records = make_test_records(4)
        batch1_json = '{"claims": []}'
        batch2_json = (
            '{"claims": [{"claim_type": "AUTH_SUCCESS", "statement": "User 2 login", '
            '"action": "LOGIN_SUCCESS", "citations": [{"evidence_id": "EV_TEST", "raw_record_id": "REC_002"}]}]}'
        )

        provider = ScriptedMultiBatchProvider([batch1_json, batch2_json])
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(
            case_id="CASE_TELEMETRY",
            query="Check logins",
            evidence_records=records,
        )

        batches = outcome.run.result.get("batches", [])
        assert len(batches) == 2
        for b in batches:
            assert "batch_index" in b
            assert "record_count" in b
            assert "record_ids" in b
            assert "status" in b
            assert "latency_ms" in b
            assert b["latency_ms"] >= 0.0

        assert batches[0]["claims_extracted"] == 0
        assert batches[1]["claims_extracted"] == 1

    def test_evaluated_vs_unevaluated_records_distinction(self):
        """
        Records that were never evaluated (e.g. planner omission due to unplaceable token count)
        are tracked in unevaluated_record_ids, while evaluated failed records are in failed_record_ids.
        """
        records = make_test_records(3)
        # Normal provider
        provider = FakeLLMProvider()
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        # Force record 2 to be unplaceable by planner token count
        orig_count = extractor._count_evidence_tokens

        def selective_tokens(text):
            if "REC_002" in text:
                return 400  # Exceeds 350
            return 100

        extractor._count_evidence_tokens = selective_tokens

        outcome = extractor.extract_with_provenance(
            case_id="CASE_UNEVALUATED",
            query="Check logins",
            evidence_records=records,
        )

        res = outcome.run.result
        assert "REC_002" in res["unevaluated_record_ids"]
        assert "REC_000" in res["evaluated_record_ids"]
        assert "REC_001" in res["evaluated_record_ids"]
        assert outcome.response.omitted_evidence_count == 1
        assert outcome.run.status == ExtractionRunStatus.COMPLETED
