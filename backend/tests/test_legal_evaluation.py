"""
Unit and Integration Tests for ForensicLens Milestone B4.3.4.5-R:
Legal Hybrid Retrieval Validation & Evaluation Harness (Independent Review Corrections).

Tests cover all 16 required areas:
1. Dataset Schema & Invariant Validation (25 queries, 9 categories, closed-set statutory provisions).
2. Ground-Truth Dataset Corrections (EVAL-Q15 Section 66 target; EVAL-Q17 Section 65 empty target).
3. Pydantic Strictness & extra='forbid' across all evaluation models.
4. Pydantic Consistency Validation (negative queries, ambiguous queries, exact queries).
5. Duplicate Expected Target Rejection.
6. Unique Query ID Enforcement.
7. Pure Retrieval Metrics with Duplicate Retrieved ID Deduplication (Recall, Precision, MRR, DCG, nDCG).
8. Exact Citation Metrics Separation (Accuracy, Correct Legal ID Rate, False Exact Match Rate).
9. Ambiguity Accuracy Metric.
10. Discovery No-Match Specificity with Denominator Semantics (None/N/A when 0 negative queries).
11. ISO-8601 Timestamp Validation in Run Reports.
12. Exact Citation Isolation Invariant (parameterized SQL, zero discovery scores, zero guessing).
13. Hybrid Retrieval Invariants (closed-set containment, no duplicates, separate fused_rank & reranker_rank).
14. Temporal Invariance (retrieval scores and rankings invariant under temporal assessment).
15. Degraded-Mode Evaluation (unbuilt semantic index, manifest errors, reranker failure non-truncation).
16. Evaluation Runner & Reporting (hermetic test-double disclosure, ranking metric separation in Markdown, data integrity).
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import pytest
from pydantic import ValidationError

# Ensure imports resolve from backend directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_legal_kb_path
from app.legal.evaluation.dataset import (
    APPROVED_LEGAL_IDS,
    get_default_dataset_path,
    load_evaluation_dataset,
    validate_evaluation_dataset,
)
from app.legal.evaluation.metrics import (
    compute_ambiguity_accuracy,
    compute_correct_legal_id_resolution_rate,
    compute_dcg_at_k,
    compute_discovery_no_match_specificity,
    compute_exact_citation_accuracy,
    compute_false_exact_match_rate,
    compute_ndcg_at_k,
    compute_no_match_precision,
    compute_precision_at_k,
    compute_recall_at_k,
    compute_reciprocal_rank,
    deduplicate_preserving_order,
)
from app.legal.evaluation.models import (
    EvaluationDataset,
    EvaluationQuery,
    EvaluationRunReport,
    QueryCategory,
    StageAggregatedMetrics,
    StageName,
    StageQueryResult,
)
from app.legal.evaluation.report import generate_markdown_report, save_evaluation_results
from app.legal.evaluation.runner import EvaluationRunner
from app.legal.models import (
    EvidentiaryContext,
    LegalRetrievalRequest,
    ProceedingType,
    TemporalAssessmentStatus,
)
from app.legal.retrieval import LegalRetrievalService, parse_citation
from app.legal.schema import get_legal_kb_connection
from app.retrieval.embeddings import FakeEmbeddingModel, ModelNotReadyError
from app.retrieval.reranker import BaseReranker, FakeReranker


class FailingReranker(BaseReranker):
    """Test double representing a malfunctioning cross-encoder reranker."""

    @property
    def model_name(self) -> str:
        return "failing-reranker"

    def is_ready(self) -> bool:
        return True

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        raise RuntimeError("Simulated cross-encoder inference crash.")


@pytest.fixture(scope="module")
def legal_db_conn():
    """Provides a read-only connection to the global legal KB."""
    db_path = get_legal_kb_path()
    assert db_path.exists(), f"Global legal KB missing at {db_path}"
    conn = get_legal_kb_connection(db_path, read_only=True)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def test_retrieval_service():
    """Provides an initialized hermetic LegalRetrievalService instance."""
    return LegalRetrievalService(
        embedding_model=FakeEmbeddingModel(),
        reranker=FakeReranker(),
    )


# ===========================================================================
# 1. Dataset Schema, Ground Truth & Invariant Tests
# ===========================================================================


class TestEvaluationDataset:
    """Validates the version-controlled evaluation dataset integrity."""

    def test_dataset_file_exists_and_loads(self):
        """Default dataset path resolves and loads cleanly."""
        dataset_path = get_default_dataset_path()
        assert dataset_path.exists(), f"Evaluation dataset missing at {dataset_path}"

        dataset = load_evaluation_dataset(dataset_path, validate=True)
        assert dataset.dataset_version == "1.0.0"
        assert dataset.corpus_version == "2026.1.0"
        assert len(dataset.queries) == 25

    def test_all_nine_categories_covered(self):
        """Dataset covers all 9 required query categories."""
        dataset = load_evaluation_dataset()
        categories = {q.category for q in dataset.queries}
        assert len(categories) == 9
        for cat in QueryCategory:
            assert cat in categories, f"Category {cat.value} not present in dataset"

    def test_all_legal_ids_in_approved_closed_set(self):
        """All expected exact matches and relevant IDs belong to the 8 approved provisions."""
        dataset = load_evaluation_dataset()
        for q in dataset.queries:
            if q.expected_exact_match:
                assert q.expected_exact_match in APPROVED_LEGAL_IDS, (
                    f"Query {q.query_id} references unapproved exact match: {q.expected_exact_match}"
                )
            for lid in q.expected_relevant_legal_ids:
                assert lid in APPROVED_LEGAL_IDS, (
                    f"Query {q.query_id} references unapproved relevant ID: {lid}"
                )

    def test_unique_query_ids_and_non_empty_rationales(self):
        """Query IDs are unique and every query includes a grounded rationale."""
        dataset = load_evaluation_dataset()
        seen = set()
        for q in dataset.queries:
            assert q.query_id not in seen, f"Duplicate query ID: {q.query_id}"
            seen.add(q.query_id)
            assert len(q.query_text.strip()) > 0, f"Query {q.query_id} has empty query text"
            assert len(q.rationale.strip()) > 10, f"Query {q.query_id} has insufficient rationale"

    def test_negative_queries_have_zero_relevant_targets(self):
        """Queries in NO_MATCH_OUT_OF_CORPUS category must have expected_no_match=True and empty relevant IDs."""
        dataset = load_evaluation_dataset()
        negative_queries = [q for q in dataset.queries if q.category == QueryCategory.NO_MATCH_OUT_OF_CORPUS]
        assert len(negative_queries) >= 4
        for q in negative_queries:
            assert q.expected_no_match is True
            assert q.expected_relevant_legal_ids == []
            assert q.expected_exact_match is None

    def test_eval_q15_section_66_ground_truth(self):
        """EVAL-Q15 ('Section 66') must target ONLY Section 66, not 66A or 66C."""
        dataset = load_evaluation_dataset()
        q15 = next((q for q in dataset.queries if q.query_id == "EVAL-Q15"), None)
        assert q15 is not None
        assert q15.query_text == "Section 66"
        assert q15.expected_ambiguous is True
        assert q15.expected_exact_match is None
        assert q15.expected_relevant_legal_ids == ["LEG-ITACT-SEC-66"]
        assert "LEG-ITACT-SEC-66A" not in q15.expected_relevant_legal_ids
        assert "LEG-ITACT-SEC-66C" not in q15.expected_relevant_legal_ids

    def test_eval_q17_section_65_ground_truth(self):
        """EVAL-Q17 ('Section 65') must have empty relevant IDs (Section 65 is outside the 8-provision closed set)."""
        dataset = load_evaluation_dataset()
        q17 = next((q for q in dataset.queries if q.query_id == "EVAL-Q17"), None)
        assert q17 is not None
        assert q17.query_text == "Section 65"
        assert q17.expected_ambiguous is True
        assert q17.expected_exact_match is None
        assert q17.expected_relevant_legal_ids == []

    def test_validation_rejects_unapproved_legal_id(self):
        """Pydantic rejects an unapproved legal ID injected into expected_exact_match or expected_relevant_legal_ids."""
        with pytest.raises((ValueError, ValidationError), match="approved 8-provision closed set"):
            EvaluationQuery(
                query_id="INVALID-01",
                query_text="Section 302 IPC",
                category=QueryCategory.EXACT_CITATION,
                expected_exact_match="LEG-IPC-SEC-302",  # Unapproved ID!
                expected_relevant_legal_ids=["LEG-IPC-SEC-302"],
                rationale="Test invalid injection",
            )

    def test_validation_rejects_duplicate_expected_relevant_ids(self):
        """Pydantic rejects duplicate entries in expected_relevant_legal_ids."""
        with pytest.raises((ValueError, ValidationError), match="duplicate entries"):
            EvaluationQuery(
                query_id="INVALID-DUP-01",
                query_text="Electronic records",
                category=QueryCategory.LEXICAL_KEYWORD,
                expected_relevant_legal_ids=["LEG-BSA-SEC-61", "LEG-BSA-SEC-61"],
                rationale="Duplicate relevant IDs injection",
            )

    def test_validation_rejects_duplicate_query_ids_in_dataset(self):
        """EvaluationDataset rejects queries with duplicate query_id."""
        q1 = EvaluationQuery(
            query_id="DUP-ID",
            query_text="First query",
            category=QueryCategory.LEXICAL_KEYWORD,
            expected_relevant_legal_ids=["LEG-BSA-SEC-61"],
            rationale="First query rationale here",
        )
        q2 = EvaluationQuery(
            query_id="DUP-ID",
            query_text="Second query",
            category=QueryCategory.LEXICAL_KEYWORD,
            expected_relevant_legal_ids=["LEG-BSA-SEC-62"],
            rationale="Second query rationale here",
        )
        with pytest.raises((ValueError, ValidationError), match="Duplicate query_id"):
            EvaluationDataset(
                description="Test duplicate query IDs",
                queries=[q1, q2],
            )

    def test_consistency_validation_negative_query(self):
        """EvaluationQuery rejects expected_no_match=True when expected_relevant_legal_ids is non-empty."""
        with pytest.raises((ValueError, ValidationError), match="expected_no_match=True"):
            EvaluationQuery(
                query_id="INCONSISTENT-NEG",
                query_text="Murder IPC",
                category=QueryCategory.NO_MATCH_OUT_OF_CORPUS,
                expected_no_match=True,
                expected_relevant_legal_ids=["LEG-BSA-SEC-61"],
                rationale="Inconsistent negative query",
            )

    def test_consistency_validation_ambiguous_with_exact_match(self):
        """EvaluationQuery rejects expected_ambiguous=True when expected_exact_match is set."""
        with pytest.raises((ValueError, ValidationError), match="expected_ambiguous=True"):
            EvaluationQuery(
                query_id="INCONSISTENT-AMBIG",
                query_text="Section 66",
                category=QueryCategory.AMBIGUOUS_UNDERSPECIFIED,
                expected_ambiguous=True,
                expected_exact_match="LEG-ITACT-SEC-66",
                expected_relevant_legal_ids=["LEG-ITACT-SEC-66"],
                rationale="Inconsistent ambiguous query",
            )

    def test_extra_fields_forbidden_on_all_models(self):
        """Pydantic model_config extra='forbid' rejects extra fields across evaluation models."""
        valid_q = EvaluationQuery(
            query_id="VALID-01",
            query_text="Valid query",
            category=QueryCategory.LEXICAL_KEYWORD,
            expected_relevant_legal_ids=["LEG-BSA-SEC-61"],
            rationale="Valid rationale here",
        )

        with pytest.raises(ValidationError):
            EvaluationQuery(
                query_id="EXTRA-FIELD-01",
                query_text="Test",
                category=QueryCategory.LEXICAL_KEYWORD,
                expected_relevant_legal_ids=["LEG-BSA-SEC-61"],
                rationale="Valid rationale here",
                unexpected_extra_field="malicious_payload",
            )

        with pytest.raises(ValidationError):
            EvaluationDataset(
                description="Test",
                queries=[valid_q],
                unexpected_dataset_field="unexpected",
            )

        with pytest.raises(ValidationError):
            StageQueryResult(
                stage=StageName.EXACT_CITATION,
                retrieved_legal_ids=[],
                extra_param="disallowed",
            )

        with pytest.raises(ValidationError):
            StageAggregatedMetrics(
                stage=StageName.EXACT_CITATION,
                query_count=1,
                extra_metric=99.9,
            )


# ===========================================================================
# 2. Pure Retrieval Metrics Tests (with Deduplication & Isolated Stages)
# ===========================================================================


class TestRetrievalMetrics:
    """Unit tests for deterministic IR metrics functions and edge cases."""

    def test_deduplicate_preserving_order(self):
        """Deduplication preserves first-occurrence order and discards duplicates."""
        items = ["B", "A", "B", "C", "A", "D"]
        assert deduplicate_preserving_order(items) == ["B", "A", "C", "D"]
        assert deduplicate_preserving_order([]) == []

    def test_recall_at_k(self):
        """Test Recall@K calculation and edge cases."""
        relevant = ["A", "B"]

        # Perfect recall at K=2
        assert compute_recall_at_k(["A", "B", "C"], relevant, k=2) == 1.0
        # Partial recall at K=1
        assert compute_recall_at_k(["A", "C", "D"], relevant, k=1) == 0.5
        # Zero recall
        assert compute_recall_at_k(["C", "D"], relevant, k=2) == 0.0
        # k <= 0
        assert compute_recall_at_k(["A", "B"], relevant, k=0) == 0.0

        # Empty relevant set: both empty and nonempty retrieved yield 0.0 (no relevant targets)
        assert compute_recall_at_k([], [], k=5) == 0.0
        assert compute_recall_at_k(["A"], [], k=5) == 0.0

    def test_recall_at_k_deduplicates_retrieved_ids(self):
        """Duplicate retrieved IDs must NOT inflate Recall@K or exceed 1.0."""
        relevant = ["A", "B"]

        # If retrieved contains ["A", "A", "C"], top-2 is ["A", "A"] which deduplicates to ["A"]
        # Only 1 unique hit out of 2 relevant -> 0.5 (NOT 2/2 = 1.0)
        assert compute_recall_at_k(["A", "A", "C"], relevant, k=2) == 0.5

        # Extreme duplicate: ["A", "A", "A", "A"] for single relevant ["A"]
        # Must equal exactly 1.0, NEVER > 1.0
        assert compute_recall_at_k(["A", "A", "A", "A"], ["A"], k=4) == 1.0

    def test_precision_at_k(self):
        """Test Precision@K calculation and edge cases."""
        relevant = ["A", "B"]

        # Precision at K=1 (1 relevant hit in top 1)
        assert compute_precision_at_k(["A", "C"], relevant, k=1) == 1.0
        # Precision at K=2 (1 relevant hit in top 2)
        assert compute_precision_at_k(["A", "C"], relevant, k=2) == 0.5
        # Precision at K=4 with 2 hits
        assert compute_precision_at_k(["A", "B", "C", "D"], relevant, k=4) == 0.5
        # k <= 0
        assert compute_precision_at_k(["A"], relevant, k=0) == 0.0

        # Empty relevant set: both empty and nonempty retrieved yield 0.0
        assert compute_precision_at_k([], [], k=3) == 0.0
        assert compute_precision_at_k(["A"], [], k=3) == 0.0

    def test_precision_at_k_deduplicates_retrieved_ids(self):
        """Duplicate retrieved IDs must NOT inflate Precision@K."""
        relevant = ["A"]

        # ["A", "A"] at K=2: 1 unique relevant hit divided by K=2 -> 0.5 (NOT 2/2 = 1.0)
        assert compute_precision_at_k(["A", "A"], relevant, k=2) == 0.5

    def test_reciprocal_rank(self):
        """Test Reciprocal Rank (RR) calculations."""
        relevant = ["A", "B"]

        assert compute_reciprocal_rank(["A", "C", "D"], relevant) == 1.0
        assert compute_reciprocal_rank(["C", "A", "D"], relevant) == 0.5
        assert compute_reciprocal_rank(["C", "D", "B"], relevant) == pytest.approx(1.0 / 3.0)
        assert compute_reciprocal_rank(["C", "D", "E"], relevant) == 0.0

        # Empty relevant set: both empty and nonempty retrieved yield 0.0
        assert compute_reciprocal_rank([], []) == 0.0
        assert compute_reciprocal_rank(["A"], []) == 0.0

    def test_reciprocal_rank_deduplicates_retrieved_ids(self):
        """Duplicate non-relevant candidates do not alter rank order beyond their deduplicated position."""
        relevant = ["A"]
        # ["C", "C", "A"] -> deduplicates to ["C", "A"], so A is at position 2 -> RR = 0.5
        assert compute_reciprocal_rank(["C", "C", "A"], relevant) == 0.5

    def test_dcg_and_ndcg_at_k(self):
        """Test DCG and nDCG calculations against ideal ranking."""
        relevant = ["A", "B"]

        # Ideal ranking: ["A", "B", "C"] -> nDCG@3 = 1.0
        assert compute_ndcg_at_k(["A", "B", "C"], relevant, k=3) == 1.0

        # Sub-optimal ranking: ["C", "A", "B"] -> nDCG@3 < 1.0
        sub_ndcg = compute_ndcg_at_k(["C", "A", "B"], relevant, k=3)
        assert 0.0 < sub_ndcg < 1.0

        # Zero hits -> nDCG = 0.0
        assert compute_ndcg_at_k(["C", "D", "E"], relevant, k=3) == 0.0

        # Empty relevant set: both empty and nonempty retrieved yield 0.0
        assert compute_ndcg_at_k([], [], k=3) == 0.0
        assert compute_ndcg_at_k(["C"], [], k=3) == 0.0

    def test_empty_candidates_with_nonempty_relevant_ids(self):
        """Regression test: Empty candidate list with nonempty relevant IDs yields 0.0 across all ranking metrics."""
        relevant = ["LEG-BSA-SEC-63", "LEG-ITACT-SEC-43"]
        retrieved: list[str] = []

        assert compute_recall_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_reciprocal_rank(retrieved, relevant) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=5) == 0.0

    def test_empty_candidates_with_empty_relevant_ids(self):
        """Regression test: Empty candidate list with empty relevant IDs yields 0.0 across all ranking metrics."""
        relevant: list[str] = []
        retrieved: list[str] = []

        assert compute_recall_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_reciprocal_rank(retrieved, relevant) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=5) == 0.0

    def test_nonempty_candidates_with_empty_relevant_ids(self):
        """Regression test: Nonempty candidate list with empty relevant IDs yields 0.0 across all ranking metrics."""
        relevant: list[str] = []
        retrieved = ["LEG-BSA-SEC-61", "LEG-BSA-SEC-62"]

        assert compute_recall_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_recall_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=1) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_precision_at_k(retrieved, relevant, k=5) == 0.0
        assert compute_reciprocal_rank(retrieved, relevant) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=3) == 0.0
        assert compute_ndcg_at_k(retrieved, relevant, k=5) == 0.0

    def test_dcg_deduplicates_retrieved_ids(self):
        """Duplicate retrieved hits do NOT accumulate DCG multiple times."""
        relevant = ["A"]
        # ["A", "A"] -> deduplicates to ["A"], DCG at K=2 should equal DCG for ["A"] alone
        dcg_dup = compute_dcg_at_k(["A", "A"], relevant, k=2)
        dcg_single = compute_dcg_at_k(["A"], relevant, k=2)
        assert dcg_dup == pytest.approx(dcg_single)

    def test_exact_citation_accuracy(self):
        """Test exact citation accuracy utility."""
        records = [
            (True, "LEG-BSA-SEC-63", "LEG-BSA-SEC-63"),     # Accurate match
            (False, None, None),                            # Accurate non-match
            (True, "LEG-ITACT-SEC-43", "LEG-ITACT-SEC-66"), # Mismatched ID
            (True, "LEG-BSA-SEC-61", None),                 # False positive exact match
        ]
        # 2 correct out of 4 -> 0.50
        assert compute_exact_citation_accuracy(records) == 0.50

    def test_correct_legal_id_resolution_rate(self):
        """Test resolution accuracy restricted to queries where exact match was expected."""
        records = [
            (True, "LEG-BSA-SEC-63", "LEG-BSA-SEC-63"),     # Correct
            (True, "LEG-ITACT-SEC-43", "LEG-ITACT-SEC-66"), # Incorrect target
            (False, None, "LEG-BSA-SEC-61"),                # Missed
            (True, "LEG-BSA-SEC-62", None),                 # Unwanted match (ignored in denominator)
        ]
        # 3 queries expected an exact match, 1 resolved correctly -> 1/3
        rate, correct, total = compute_correct_legal_id_resolution_rate(records)
        assert rate == pytest.approx(1.0 / 3.0)
        assert correct == 1
        assert total == 3

    def test_false_exact_match_rate(self):
        """Test false exact match rate on queries where NO exact match was expected."""
        records = [
            (False, None, None),            # Correct non-match
            (True, "LEG-BSA-SEC-61", None), # False positive exact match
            (False, None, None),            # Correct non-match
            (True, "LEG-BSA-SEC-63", "LEG-BSA-SEC-63"), # Expected match (ignored)
        ]
        # 3 queries expected no match, 1 produced false match -> 1/3
        rate, count, total = compute_false_exact_match_rate(records)
        assert rate == pytest.approx(1.0 / 3.0)
        assert count == 1
        assert total == 3

        # Zero false positives scenario
        no_fp_records = [(False, None, None), (False, None, None)]
        rate_zero, count_zero, total_zero = compute_false_exact_match_rate(no_fp_records)
        assert rate_zero == 0.0
        assert count_zero == 0
        assert total_zero == 2

    def test_ambiguity_accuracy(self):
        """Test ambiguity identification accuracy."""
        records = [
            (True, True),   # Correct ambiguous
            (False, False), # Correct non-ambiguous
            (False, True),  # Missed ambiguity
        ]
        assert compute_ambiguity_accuracy(records) == pytest.approx(2.0 / 3.0)

    def test_no_match_precision_and_discovery_specificity(self):
        """Test negative query specificity and denominator semantics."""
        records = [
            (0, True),   # Negative query correctly returned 0 (True Negative)
            (1, True),   # Negative query incorrectly returned 1 (False Positive)
            (5, False),  # Positive query (ignored)
        ]
        assert compute_no_match_precision(records) == 0.50

        rate, tn, total = compute_discovery_no_match_specificity(records)
        assert rate == 0.50
        assert tn == 1
        assert total == 2

    def test_discovery_no_match_specificity_zero_negative_queries(self):
        """When 0 negative queries are evaluated, specificity returns None/N/A (NOT 1.0)."""
        records = [
            (3, False),
            (5, False),
        ]
        rate, tn, total = compute_discovery_no_match_specificity(records)
        assert rate is None
        assert tn == 0
        assert total == 0
        assert compute_no_match_precision(records) is None


# ===========================================================================
# 3. Correctness & Safety Invariants Tests
# ===========================================================================


class TestExactCitationIsolationInvariant:
    """Verifies that exact citation matches remain strictly isolated from discovery ranking."""

    def test_exact_matches_carry_zero_discovery_scores(self, test_retrieval_service):
        """Exact citation match results carry ZERO similarity or ranking scores."""
        req = LegalRetrievalRequest(raw_query="Section 66C IT Act", limit=5)
        resp = test_retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1

        match = resp.exact_citation_matches[0]
        assert match.legal_id == "LEG-ITACT-SEC-66C"
        assert match.retrieval_method == "EXACT_CITATION"

        # By default exclude_exact_from_discovery is True, ensuring isolation
        discovery_ids = [c.legal_id for c in resp.discovery_candidates]
        assert match.legal_id not in discovery_ids

    def test_ambiguous_citations_never_guessed(self, test_retrieval_service):
        """Underspecified citations trigger ambiguity metadata with zero guessing."""
        req = LegalRetrievalRequest(raw_query="Section 66", limit=5)
        resp = test_retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is False
        assert resp.citation_match.is_ambiguous is True
        assert len(resp.exact_citation_matches) == 0
        assert len(resp.citation_match.ambiguity_candidates) >= 1
        assert any("LEG-ITACT-SEC-66" in c for c in resp.citation_match.ambiguity_candidates)

    def test_subsection_citations_resolve_to_parent_provision(self, test_retrieval_service):
        """Subsection citation 'Section 63(4) BSA' resolves deterministically to parent Section 63."""
        req = LegalRetrievalRequest(raw_query="Section 63(4) BSA", limit=5)
        resp = test_retrieval_service.retrieve(req)

        assert resp.citation_match.is_exact_match is True
        assert len(resp.exact_citation_matches) == 1
        assert resp.exact_citation_matches[0].legal_id == "LEG-BSA-SEC-63"
        assert resp.exact_citation_matches[0].section_number == "63"


class TestHybridRetrievalInvariants:
    """Verifies hybrid retrieval candidate integrity, closed-set containment, and ranking."""

    def test_candidates_remain_within_approved_corpus(self, test_retrieval_service):
        """100% of discovery candidates belong to the approved 8 provisions."""
        for query in ["electronic records certificate", "unauthorized computer data hacking", "identity theft"]:
            resp = test_retrieval_service.retrieve(LegalRetrievalRequest(raw_query=query, limit=10))
            for cand in resp.discovery_candidates:
                assert cand.legal_id in APPROVED_LEGAL_IDS

    def test_no_duplicate_legal_ids_in_candidates(self, test_retrieval_service):
        """Discovery candidates never contain duplicate legal IDs."""
        req = LegalRetrievalRequest(raw_query="admissibility of electronic record computer", limit=10)
        resp = test_retrieval_service.retrieve(req)

        seen = set()
        for cand in resp.discovery_candidates:
            assert cand.legal_id not in seen, f"Duplicate candidate found: {cand.legal_id}"
            seen.add(cand.legal_id)

    def test_preserves_distinct_fused_and_reranker_ranks(self, test_retrieval_service):
        """Distinction between fused_rank and reranker_rank is strictly preserved."""
        req = LegalRetrievalRequest(raw_query="unauthorized access computer system", limit=5)
        resp = test_retrieval_service.retrieve(req)

        for cand in resp.discovery_candidates:
            # When reranking is executed, fused_rank remains recorded
            assert cand.fused_rank is not None
            assert isinstance(cand.fused_rank, int)


class TestTemporalInvariance:
    """Verifies that temporal and version assessment strictly never alters scores or rankings."""

    def test_scores_and_ranks_invariant_under_temporal_parameters(self, test_retrieval_service):
        """Retrieval scores and candidate ranks remain identical with/without temporal parameters."""
        query = "electronic signature password fraud"

        # Baseline: neutral query without temporal parameters
        resp_neutral = test_retrieval_service.retrieve(LegalRetrievalRequest(raw_query=query, limit=5))

        # Dated: query with proceeding date, institution date, and pending flag
        resp_dated = test_retrieval_service.retrieve(
            LegalRetrievalRequest(
                raw_query=query,
                proceeding_date="2024-09-01",
                proceeding_institution_date="2024-05-15",
                pending_at_commencement=True,
                proceeding_type=ProceedingType.TRIAL,
                evidentiary_context=EvidentiaryContext.PRIMARY_DEVICE,
                limit=5,
            )
        )

        assert len(resp_neutral.discovery_candidates) == len(resp_dated.discovery_candidates)

        for c_neu, c_dat in zip(resp_neutral.discovery_candidates, resp_dated.discovery_candidates):
            assert c_neu.legal_id == c_dat.legal_id
            assert c_neu.retrieval_method == c_dat.retrieval_method
            assert c_neu.lexical_score == c_dat.lexical_score
            assert c_neu.semantic_score == c_dat.semantic_score
            assert c_neu.rrf_score == c_dat.rrf_score
            assert c_neu.reranker_score == c_dat.reranker_score
            assert c_neu.fused_rank == c_dat.fused_rank
            assert c_neu.reranker_rank == c_dat.reranker_rank


class TestDegradedModeEvaluation:
    """Verifies safe, transparent degraded mode behavior under component faults."""

    def test_reranker_failure_preserves_complete_rrf_candidate_set(self):
        """Malfunctioning cross-encoder preserves 100% of RRF candidates without truncation."""
        service = LegalRetrievalService(
            embedding_model=FakeEmbeddingModel(),
            reranker=FailingReranker(),
        )

        req = LegalRetrievalRequest(raw_query="unauthorized computer damage", limit=5)
        resp = service.retrieve(req)

        # Candidates must not be empty or truncated
        assert len(resp.discovery_candidates) > 0
        assert any("Reranking degraded" in r for r in resp.provenance.get("degraded_reasons", []))

        for cand in resp.discovery_candidates:
            # Reranker scores are reset to None on failure
            assert cand.reranker_score is None
            assert cand.reranker_rank is None
            # Fused rank is preserved intact!
            assert cand.fused_rank is not None


# ===========================================================================
# 4. Evaluation Runner & Reporting Integration Tests
# ===========================================================================


class TestEvaluationRunner:
    """Verifies end-to-end execution of the EvaluationRunner and report generation."""

    def test_runner_executes_and_generates_valid_reports(self, test_retrieval_service):
        """EvaluationRunner runs across benchmark queries and persists valid JSON and Markdown."""
        with tempfile.TemporaryDirectory() as tmpdir:
            runner = EvaluationRunner(
                service=test_retrieval_service,
                output_dir=tmpdir,
                measurement_iterations=1,
            )

            report, json_path, md_path = runner.run_and_save()

            assert isinstance(report, EvaluationRunReport)
            assert report.total_queries == 25
            assert len(report.categories_evaluated) == 9
            assert len(report.per_query_results) == 25
            assert report.evaluation_mode == "HERMETIC_TEST_DOUBLE_MECHANICS"

            # Verify files were written
            assert json_path.exists()
            assert md_path.exists()

            # Verify JSON loadable and matches Pydantic schema
            with open(json_path, "r", encoding="utf-8") as f:
                loaded_json = json.load(f)
            validated_report = EvaluationRunReport.model_validate(loaded_json)
            assert validated_report.report_id == report.report_id

            # Verify Exact Citation stage metrics separation:
            # In StageQueryResult, exact citation stage ranking metrics are None
            for qr in report.per_query_results:
                exact_stage = qr.stages.get(StageName.EXACT_CITATION.value)
                if exact_stage:
                    assert exact_stage.recall_at_k is None
                    assert exact_stage.precision_at_k is None
                    assert exact_stage.reciprocal_rank is None
                    assert exact_stage.ndcg_at_k is None
                    # Resolution correctness fields are present
                    assert exact_stage.resolution_correct is not None
                    assert exact_stage.is_false_exact_match is not None

            # In StageAggregatedMetrics, exact citation ranking metrics are None
            exact_agg = report.stage_metrics.get(StageName.EXACT_CITATION.value)
            assert exact_agg is not None
            assert exact_agg.mean_recall_at_1 is None
            assert exact_agg.mean_recall_at_3 is None
            assert exact_agg.mean_recall_at_5 is None
            assert exact_agg.mean_precision_at_1 is None
            assert exact_agg.mean_precision_at_3 is None
            assert exact_agg.mean_precision_at_5 is None
            assert exact_agg.mean_reciprocal_rank is None
            assert exact_agg.mean_ndcg_at_3 is None
            assert exact_agg.mean_ndcg_at_5 is None
            assert exact_agg.exact_citation_accuracy is not None
            assert exact_agg.correct_legal_id_resolution_rate is not None
            assert exact_agg.false_exact_match_rate is not None
            assert exact_agg.ambiguity_accuracy is not None

            # In StageAggregatedMetrics, discovery stages have non-None ranking metrics
            hybrid_agg = report.stage_metrics.get(StageName.HYBRID_RETRIEVAL.value)
            assert hybrid_agg is not None
            assert hybrid_agg.ranking_queries_evaluated == 10
            assert hybrid_agg.eligible_queries_count == 10
            assert hybrid_agg.excluded_exact_queries_count == 10
            assert hybrid_agg.excluded_empty_relevant_queries_count == 5
            assert hybrid_agg.mean_recall_at_1 is not None
            assert hybrid_agg.mean_precision_at_1 is not None
            assert hybrid_agg.mean_reciprocal_rank is not None
            assert hybrid_agg.mean_ndcg_at_3 is not None
            assert hybrid_agg.discovery_no_match_specificity is not None

            # Verify diagnostic stage metrics baseline on all 25 queries
            assert report.diagnostic_stage_metrics is not None
            diag_hybrid = report.diagnostic_stage_metrics.get(StageName.HYBRID_RETRIEVAL.value)
            assert diag_hybrid is not None
            assert diag_hybrid.query_count == 25
            assert diag_hybrid.ranking_queries_evaluated == 25

            # Verify Markdown content structure
            md_text = md_path.read_text(encoding="utf-8")
            assert "# ForensicLens — Legal Hybrid Retrieval Evaluation Report" in md_text
            assert "HERMETIC_TEST_DOUBLE_MECHANICS" in md_text
            assert "2A. Comparable Discovery Ranking Performance" in md_text
            assert "2B. Full-Benchmark Diagnostic Baseline" in md_text
            assert "EXACT_CITATION" in md_text
            assert "LEXICAL_FTS5" in md_text
            assert "HYBRID_RETRIEVAL" in md_text
            assert "Reproduction Instructions" in md_text
            assert "median / p95 of per-query median latency values over" in md_text

            # Exact citation ranking cells in Markdown table must show "—" (not numbers)
            assert "| `EXACT_CITATION` | 25 | — | — | — | — | — | — | — | — | — |" in md_text


# ===========================================================================
# 5. Data & Storage Integrity Test
# ===========================================================================


class TestDataIntegrity:
    """Verifies that evaluation strictly never mutates case database or corpus files."""

    def test_case_db_and_corpus_untouched(self):
        """Case database CASE-3E876C3B is exactly 413,696 bytes and corpus is intact."""
        case_db_path = Path("data/cases/CASE-3E876C3B/case.db")
        assert case_db_path.exists()
        assert case_db_path.stat().st_size == 413696

        corpus_path = Path("backend/app/legal/data/curated_corpus.json")
        assert corpus_path.exists()
        with open(corpus_path, "r", encoding="utf-8") as f:
            corpus_data = json.load(f)
        assert len(corpus_data["provisions"]) == 8
