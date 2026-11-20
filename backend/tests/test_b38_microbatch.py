"""
Unit and integration tests for Sub-Phase B3.8-A: Micro-Batch Extraction Orchestration.

Tests:
1. Standard Micro-Batch Partitioning (even, odd, oversized record isolation, K=2 policy).
2. Five Formal Positional Partition Invariant Tests & Adversarial Tests.
3. Token Budget Boundary & Sizing Tests (350 evidence tokens, 1,300 complete prompt tokens).
4. Sizing Truncation Invariants & Object Immutability.
5. Unplaceable Record Detection & Input Capacity Overflow Rejection.
6. Atomic Failure Semantics & SQLite Persistence Verification (0 claims on failure).
7. Sequential Batch Execution & Multi-Batch Claim Accumulation.
"""

from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

import pytest

from app.cases.database import initialize_case_db
from app.llm.provider import (
    ExtractionConfig,
    FakeLLMProvider,
    LLMProviderError,
    LLMResponseTooLargeError,
)
from app.verification.extractor import (
    BatchPlan,
    CandidateEvidence,
    ClaimExtractor,
    EvidenceContextBuilder,
    MicroBatchPlanner,
    SYSTEM_EXTRACTION_INSTRUCTION,
)
from app.verification.persistence import save_extraction_run
from app.verification.schemas import (
    Claim,
    ClaimType,
    EvidenceReference,
    EvidenceRole,
    ExtractionRun,
    ExtractionRunStatus,
    VerificationStatus,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def make_candidates() -> Callable[[int, str], List[Dict[str, Any]]]:
    """Helper fixture to create N synthetic candidate records."""
    def _create(count: int, prefix: str = "REC") -> List[Dict[str, Any]]:
        records = []
        for i in range(count):
            records.append({
                "raw_record_id": f"{prefix}_{i:03d}",
                "evidence_id": "EV_AUTH_LOG",
                "event_id": f"EVT_{i:03d}",
                "case_id": "CASE_B38",
                "text": f"Jan 15 10:20:{i:02d} server sshd[{1000+i}]: Accepted password for user_{i} from 10.0.0.{i} port 22 ssh2",
                "record_no": i + 1,
                "line_number": i + 1,
                "byte_start": i * 100,
                "byte_end": (i + 1) * 100 - 1,
            })
        return records
    return _create


# ---------------------------------------------------------------------------
# 1. Standard Micro-Batch Partitioning Tests
# ---------------------------------------------------------------------------

class TestStandardPartitioning:
    """Verify standard deterministic partitioning behavior."""

    def test_partitioning_even_records(self, make_candidates):
        """6 records partition into exactly 3 batches of 2 records each (K=2 policy)."""
        records = make_candidates(6)
        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 50,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 3
        assert len(plan.omitted_records) == 0
        assert [len(b) for b in plan.batches] == [2, 2, 2]
        # Verify candidate IDs
        assert [c.raw_record_id for c in plan.batches[0]] == ["REC_000", "REC_001"]
        assert [c.raw_record_id for c in plan.batches[1]] == ["REC_002", "REC_003"]
        assert [c.raw_record_id for c in plan.batches[2]] == ["REC_004", "REC_005"]

    def test_partitioning_odd_records(self, make_candidates):
        """5 records partition into [2, 2, 1] batches."""
        records = make_candidates(5)
        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 50,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 3
        assert len(plan.omitted_records) == 0
        assert [len(b) for b in plan.batches] == [2, 2, 1]
        assert [c.raw_record_id for c in plan.batches[2]] == ["REC_004"]

    def test_single_record_batch(self, make_candidates):
        """1 record partitions into 1 batch containing 1 record."""
        records = make_candidates(1)
        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 50,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 1
        assert len(plan.batches[0]) == 1
        assert plan.batches[0][0].raw_record_id == "REC_000"

    def test_empty_records_partition(self):
        """0 records partition into 0 batches without error."""
        plan = MicroBatchPlanner.plan_batches(
            records=[],
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 0,
            count_complete_prompt_tokens_fn=lambda sys, user: 900,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 0
        assert len(plan.omitted_records) == 0

    def test_oversized_record_isolated(self, make_candidates):
        """
        Record with >= 250 evidence tokens is isolated into its own 1-record batch.
        Given records [R0 (normal), R1 (oversized), R2 (normal)]:
        R0 cannot pair with R1; R1 gets its own batch; R2 forms next batch.
        Result: 3 batches of 1 record each.
        """
        records = make_candidates(3)

        def mock_ev_tokens(text: str) -> int:
            if "REC_001" in text:
                return 260  # >= OVERSIZED_RECORD_TOKENS (250)
            return 50

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=mock_ev_tokens,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 3
        assert [len(b) for b in plan.batches] == [1, 1, 1]
        assert plan.batches[0][0].raw_record_id == "REC_000"
        assert plan.batches[1][0].raw_record_id == "REC_001"
        assert plan.batches[2][0].raw_record_id == "REC_002"


# ---------------------------------------------------------------------------
# 2. Positional Partition Invariant & Adversarial Tests
# ---------------------------------------------------------------------------

class TestPositionalInvariantsAndAdversarial:
    """Verify the 5 formal mathematical invariants and adversarial robustness."""

    def test_adversarial_duplicate_input_raw_record_ids(self):
        """
        Duplicate raw_record_ids in input must be indexed by original position (p, item).
        Both records must be preserved without identity collision.
        """
        records = [
            {"raw_record_id": "REC_SAME", "evidence_id": "EV_1", "text": "Login 1"},
            {"raw_record_id": "REC_SAME", "evidence_id": "EV_1", "text": "Login 2"},
            {"raw_record_id": "REC_DIFF", "evidence_id": "EV_1", "text": "Login 3"},
        ]

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 50,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 2
        assert len(plan.batches[0]) == 2
        assert len(plan.batches[1]) == 1
        # Both duplicate IDs preserved in planned batches
        assert plan.batches[0][0].raw_record_id == "REC_SAME"
        assert plan.batches[0][1].raw_record_id == "REC_SAME"
        assert plan.batches[1][0].raw_record_id == "REC_DIFF"

    def test_adversarial_interleaved_budget_omissions(self, make_candidates):
        """
        Interleaved budget omissions: R1 exceeds budget while R0 and R2 are valid.
        Planned must be [R0, R2], omitted must be [R1].
        Count, uniqueness, coverage, disjointness, and monotonic order must all hold.
        """
        records = make_candidates(3)

        def mock_ev_tokens(text: str) -> int:
            if "REC_001" in text:
                return 400  # Exceeds MAX_EVIDENCE_TOKENS (350)
            return 50

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=mock_ev_tokens,
            count_complete_prompt_tokens_fn=lambda sys, user: 950,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 1
        assert len(plan.batches[0]) == 2
        assert [c.raw_record_id for c in plan.batches[0]] == ["REC_000", "REC_002"]
        assert len(plan.omitted_records) == 1
        assert plan.omitted_records[0][0] == 1  # Original position 1
        assert plan.omitted_records[0][1].raw_record_id == "REC_001"

    def test_adversarial_invariant1_total_count_mismatch_rejected(self):
        """Simulate total count mismatch; asserts explicit RuntimeError."""
        cand = CandidateEvidence(raw_record_id="R1", evidence_id="E1", text="T1")
        batches = [[(0, cand)]]
        omitted = []  # Total input is 2, but planned + omitted = 1

        with pytest.raises(RuntimeError, match="Partition count violation"):
            MicroBatchPlanner._assert_positional_partition_invariants(
                total_input_count=2,
                batches=batches,
                omitted=omitted,
            )

    def test_adversarial_invariant2_duplicate_positions_rejected(self):
        """Simulate duplicate positions in planned batches; asserts explicit RuntimeError."""
        cand = CandidateEvidence(raw_record_id="R1", evidence_id="E1", text="T1")
        batches = [[(0, cand), (0, cand)]]  # Duplicate position 0
        omitted = []

        with pytest.raises(RuntimeError, match="Duplicate positions detected in planned batches"):
            MicroBatchPlanner._assert_positional_partition_invariants(
                total_input_count=2,
                batches=batches,
                omitted=omitted,
            )

    def test_adversarial_invariant3_missing_positions_rejected(self):
        """Simulate dropped position (missing index); asserts explicit RuntimeError."""
        cand = CandidateEvidence(raw_record_id="R1", evidence_id="E1", text="T1")
        batches = [[(0, cand), (2, cand)]]  # Missing position 1
        omitted = []

        with pytest.raises(RuntimeError, match="Position coverage violation"):
            MicroBatchPlanner._assert_positional_partition_invariants(
                total_input_count=2,
                batches=batches,
                omitted=omitted,
            )

    def test_adversarial_invariant4_disjointness_violation_rejected(self):
        """Simulate position appearing in both planned and omitted; asserts explicit RuntimeError."""
        cand = CandidateEvidence(raw_record_id="R1", evidence_id="E1", text="T1")
        batches = [[(0, cand)]]
        omitted = [(0, cand)]  # Position 0 in both!

        with pytest.raises(RuntimeError, match="Disjointness violation"):
            MicroBatchPlanner._assert_positional_partition_invariants(
                total_input_count=2,
                batches=batches,
                omitted=omitted,
            )

    def test_adversarial_invariant5_unstable_ordering_rejected(self):
        """Simulate altered position ordering in planned batches; asserts explicit RuntimeError."""
        cand1 = CandidateEvidence(raw_record_id="R1", evidence_id="E1", text="T1")
        cand2 = CandidateEvidence(raw_record_id="R2", evidence_id="E1", text="T2")
        batches = [[(1, cand2), (0, cand1)]]  # Reversed order: 1 before 0
        omitted = []

        with pytest.raises(RuntimeError, match="Planned candidate relative ordering was altered"):
            MicroBatchPlanner._assert_positional_partition_invariants(
                total_input_count=2,
                batches=batches,
                omitted=omitted,
            )


# ---------------------------------------------------------------------------
# 3. Token Budget Boundaries & Truncation Invariant Tests
# ---------------------------------------------------------------------------

class TestTokenBudgetBoundaries:
    """Verify evidence token and complete prompt token bounds."""

    def test_evidence_token_budget_boundary(self, make_candidates):
        """Adding second record exceeding 350 evidence tokens forces a batch cut."""
        records = make_candidates(2)

        def mock_ev_tokens(text: str) -> int:
            # 1 record is 200 tokens (fits <= 350, < 250); 2 records is 360 tokens (> 350)
            if "REC_000" in text and "REC_001" in text:
                return 360
            return 200

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=mock_ev_tokens,
            count_complete_prompt_tokens_fn=lambda sys, user: 1000,
            target_records_per_batch=2,
        )

        # Cut triggered because 360 > 350: 2 batches of 1 record each
        assert len(plan.batches) == 2
        assert [len(b) for b in plan.batches] == [1, 1]

    def test_complete_prompt_ceiling_boundary(self, make_candidates):
        """Adding second record causing complete prompt to exceed 1,300 tokens forces a batch cut."""
        records = make_candidates(2)

        def mock_prompt_tokens(sys: str, user: str) -> int:
            if "REC_000" in user and "REC_001" in user:
                return 1320  # Exceeds HARD_PROMPT_CEILING (1300)
            return 1100

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 100,
            count_complete_prompt_tokens_fn=mock_prompt_tokens,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 2
        assert [len(b) for b in plan.batches] == [1, 1]

    def test_oversized_record_truncation_bound(self):
        """Truncation with marker strictly respects MAX_RECORD_CHARS (600 chars)."""
        long_text = "X" * 1500
        records = [{"raw_record_id": "REC_LONG", "evidence_id": "EV_1", "text": long_text}]

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 200,
            count_complete_prompt_tokens_fn=lambda sys, user: 1000,
            target_records_per_batch=2,
        )

        assert "REC_LONG" in plan.truncated_record_ids
        truncated_cand = plan.batches[0][0]
        assert len(truncated_cand.text) <= MicroBatchPlanner.MAX_RECORD_CHARS
        assert "[TRUNCATED: 1500 chars]" in truncated_cand.text

    def test_truncation_preserves_original_candidate_objects(self):
        """Original candidate objects must NOT be mutated in-place during truncation."""
        long_text = "A" * 1000
        orig_candidate = CandidateEvidence(
            raw_record_id="REC_IMMUTABLE",
            evidence_id="EV_1",
            text=long_text,
        )
        records = [orig_candidate]

        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 150,
            count_complete_prompt_tokens_fn=lambda sys, user: 1000,
            target_records_per_batch=2,
        )

        # Original object text is unchanged
        assert len(orig_candidate.text) == 1000
        assert orig_candidate.text == long_text
        # Truncated object in plan is bounded
        assert len(plan.batches[0][0].text) <= 600


# ---------------------------------------------------------------------------
# 4. Unplaceable Records & Input Capacity Overflow Tests
# ---------------------------------------------------------------------------

class TestUnplaceableRecordsAndCapacity:
    """Verify explicit rejection of unplaceable records and capacity overflows."""

    def test_record_exceeding_budget_after_truncation_is_omitted(self):
        """A single record that exceeds 350 evidence tokens after truncation is marked omitted."""
        records = [{"raw_record_id": "REC_OVERFLOW", "evidence_id": "EV_1", "text": "Short text"}]

        # Always returns > 350 tokens
        plan = MicroBatchPlanner.plan_batches(
            records=records,
            case_id="CASE_B38",
            system_instruction=SYSTEM_EXTRACTION_INSTRUCTION,
            query="Check logins",
            max_records_limit=50,
            count_evidence_tokens_fn=lambda text: 380,
            count_complete_prompt_tokens_fn=lambda sys, user: 1000,
            target_records_per_batch=2,
        )

        assert len(plan.batches) == 0
        assert len(plan.omitted_records) == 1
        assert plan.omitted_records[0][1].raw_record_id == "REC_OVERFLOW"

    def test_unplaceable_record_raises_llm_provider_error_before_inference(self):
        """
        When plan.omitted_records is non-empty, ClaimExtractor raises LLMProviderError
        before invoking provider.generate().
        """
        records = [{"raw_record_id": "REC_UNPLACEABLE", "evidence_id": "EV_1", "text": "Too dense"}]
        provider = FakeLLMProvider()
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        # Monkeypatch token counting to simulate oversized single record
        extractor._count_evidence_tokens = lambda text: 400

        with pytest.raises(LLMProviderError, match="could not be placed into a valid micro-batch"):
            extractor.extract_claims(
                case_id="CASE_FAIL",
                query="Query",
                evidence_records=records,
            )

        # Provider inference was NEVER invoked
        assert len(provider.call_history) == 0

    def test_candidate_count_overflow_raises_llm_provider_error(self, make_candidates):
        """
        When input records exceed cfg.max_records, ClaimExtractor explicitly rejects
        the request with LLMProviderError rather than silently truncating.
        """
        records = make_candidates(10)
        cfg = ExtractionConfig(max_records=5)
        provider = FakeLLMProvider()
        extractor = ClaimExtractor(provider=provider)

        with pytest.raises(LLMProviderError, match="exceeds configured maximum capacity limit"):
            extractor.extract_claims(
                case_id="CASE_OVERFLOW",
                query="Query",
                evidence_records=records,
                config=cfg,
            )

        # Inference was NEVER invoked
        assert len(provider.call_history) == 0


# ---------------------------------------------------------------------------
# 5. Atomic Failure & Persistence Isolation Tests
# ---------------------------------------------------------------------------

class TestAtomicFailureAndPersistence:
    """Verify atomic failure semantics and SQLite persistence invariants."""

    def test_atomic_failure_outcome_run_status(self):
        """When an unplaceable record triggers an error, exc carries FAILED ExtractionRun with 0 claims."""
        records = [{"raw_record_id": "REC_BAD", "evidence_id": "EV_1", "text": "Bad"}]
        provider = FakeLLMProvider()
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)
        extractor._count_evidence_tokens = lambda text: 500  # Exceeds budget

        try:
            extractor.extract_with_provenance(
                case_id="CASE_FAIL_RUN",
                query="Query",
                evidence_records=records,
            )
            pytest.fail("Expected LLMProviderError was not raised")
        except LLMProviderError as exc:
            run = getattr(exc, "extraction_run", None)
            assert run is not None
            assert run.status == ExtractionRunStatus.FAILED
            assert run.error_category in ("RESPONSE_TOO_LARGE", "PROVIDER_ERROR")
            assert run.claims_extracted_count == 0

    def test_atomic_failure_sqlite_persistence(self):
        """On atomic failure, save_extraction_run commits 1 FAILED run row and 0 claim rows."""
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir)
            case_id = "CASE_TEMP"
            case_dir = data_dir / "cases" / case_id
            case_dir.mkdir(parents=True)
            db_path = case_dir / "case.db"
            conn = initialize_case_db(db_path, case_id=case_id, case_name="Temp Case")
            conn.close()

            extractor = ClaimExtractor(provider=FakeLLMProvider())
            run = extractor.build_run(
                run_id="XRUN_TEST_FAIL",
                case_id=case_id,
                query="Failed query",
                investigation_id=None,
                cfg=ExtractionConfig(),
                started_at="2026-11-20T12:00:00Z",
                status=ExtractionRunStatus.FAILED,
                error_category="RESPONSE_TOO_LARGE",
                error_message="Candidate exceeded 350-token evidence budget",
                evidence_candidate_count=2,
            )

            # Save the failed run with zero claims
            save_extraction_run(case_id=case_id, run=run, claims=[], data_dir=data_dir)

            # Query database directly to assert 0 claims committed
            verify_conn = sqlite3.connect(str(db_path))
            cur = verify_conn.cursor()
            cur.execute("SELECT status, error_category, claims_extracted_count FROM extraction_runs WHERE extraction_run_id = 'XRUN_TEST_FAIL'")
            row = cur.fetchone()
            assert row is not None
            assert row[0] == "FAILED"
            assert row[1] == "RESPONSE_TOO_LARGE"
            assert row[2] == 0

            cur.execute("SELECT COUNT(*) FROM claims WHERE extraction_run_id = 'XRUN_TEST_FAIL'")
            assert cur.fetchone()[0] == 0

            cur.execute("SELECT COUNT(*) FROM claim_evidence")
            assert cur.fetchone()[0] == 0

            verify_conn.close()


# ---------------------------------------------------------------------------
# 6. Sequential Execution & Multi-Batch Claim Accumulation Tests
# ---------------------------------------------------------------------------

class TestSequentialExecutionAndAccumulation:
    """Verify end-to-end B3.8-A sequential micro-batch extraction."""

    def test_sequential_batch_execution_and_claim_accumulation(self, make_candidates):
        """
        4 records partitioned into 2 batches of 2.
        Both batches execute sequentially; claims from both batches are accumulated.
        All claims are UNVERIFIED and resolve to valid candidates.
        """
        records = make_candidates(4)
        provider = FakeLLMProvider()
        extractor = ClaimExtractor(provider=provider, target_records_per_batch=2)

        outcome = extractor.extract_with_provenance(
            case_id="CASE_B38",
            query="Who authenticated?",
            evidence_records=records,
        )

        resp = outcome.response
        run = outcome.run

        # Exactly 2 batches executed sequentially
        assert len(provider.call_history) == 2
        # Verify call prompts contain slice contexts
        assert "REC_000" in provider.call_history[0]["user_prompt"]
        assert "REC_001" in provider.call_history[0]["user_prompt"]
        assert "REC_002" in provider.call_history[1]["user_prompt"]
        assert "REC_003" in provider.call_history[1]["user_prompt"]

        # Response contains accumulated claims from both batches
        assert len(resp.extracted_claims) == 4
        assert resp.omitted_evidence_count == 0
        assert resp.evidence_retrieved_count == 4

        # Invariant: 100% of claims are UNVERIFIED
        for claim in resp.extracted_claims:
            assert claim.current_status == VerificationStatus.UNVERIFIED
            assert len(claim.evidence_references) >= 1
            # Provenance points to retrieved records
            raw_id = claim.evidence_references[0].raw_record_id
            assert raw_id in ("REC_000", "REC_001", "REC_002", "REC_003")

        # Run record verifies COMPLETED status and matching claim counts
        assert run.status == ExtractionRunStatus.COMPLETED
        assert run.claims_extracted_count == 4
        assert run.evidence_omitted_count == 0
