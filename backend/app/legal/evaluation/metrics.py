"""
Deterministic IR Metrics Utilities for Legal Hybrid Retrieval Evaluation (B4.3.4.5-R).

Implements pure, deterministic metric calculations:
- Recall@K (with deduplication preserving order)
- Precision@K (with deduplication preserving order)
- Mean Reciprocal Rank (MRR)
- Normalized Discounted Cumulative Gain (nDCG@K)
- Exact Citation Resolution Accuracy
- Correct Legal ID Resolution Rate
- False Exact Match Rate
- Ambiguity Handling Accuracy
- Discovery Out-of-Corpus No-Match Specificity

Guarantees:
- Deduplication of retrieved IDs preserves first-occurrence ranking order and prevents metric inflation.
- Safe division by zero handling on empty retrieved and empty relevant sets.
- Strict isolation between exact citation match checks and discovery candidate ranking.
- No-match specificity returns None (N/A) with exact denominators when no eligible negative examples exist.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple


def deduplicate_preserving_order(sequence: Sequence[str]) -> list[str]:
    """Deduplicate a sequence of IDs while preserving the first-occurrence rank order."""
    seen: set[str] = set()
    deduped: list[str] = []
    for item in sequence:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def compute_recall_at_k(
    retrieved: Sequence[str],
    relevant: Sequence[str],
    k: int,
) -> float:
    """
    Compute Recall@K: proportion of ground-truth relevant items retrieved in top-K.

    Definition:
        Recall@K = |dedup(retrieved)[:k] ∩ relevant| / |relevant|

    Deduplication policy:
        Retrieved candidates are deduplicated preserving first-occurrence rank.
        Duplicate candidates cannot inflate recall beyond 1.0.

    Edge cases:
        - If k <= 0: returns 0.0.
        - If len(relevant) == 0: returns 0.0 (empty-relevance queries have no positive targets;
          they are evaluated separately under discovery no-match specificity).
        - If len(retrieved) == 0: returns 0.0.
    """
    if k <= 0:
        return 0.0

    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0

    clean_retrieved = deduplicate_preserving_order(retrieved)
    top_k_retrieved = clean_retrieved[:k]
    hits = sum(1 for item in top_k_retrieved if item in relevant_set)
    return float(hits) / float(len(relevant_set))


def compute_precision_at_k(
    retrieved: Sequence[str],
    relevant: Sequence[str],
    k: int,
) -> float:
    """
    Compute Precision@K: proportion of top-K retrieved items that are relevant.

    Definition:
        Precision@K = |dedup(retrieved)[:k] ∩ relevant| / k

    Deduplication policy:
        Retrieved candidates are deduplicated preserving first-occurrence rank.
        K is always the denominator (standard Cranfield/TREC convention), even
        when fewer than K candidates are returned.

    Edge cases:
        - If k <= 0: returns 0.0.
        - If len(retrieved) == 0: returns 0.0 (0 hits / k = 0.0).
        - If len(relevant) == 0: returns 0.0 (0 hits / k = 0.0).
    """
    if k <= 0:
        return 0.0

    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0

    clean_retrieved = deduplicate_preserving_order(retrieved)
    top_k_retrieved = clean_retrieved[:k]
    hits = sum(1 for item in top_k_retrieved if item in relevant_set)
    return float(hits) / float(k)


def compute_reciprocal_rank(
    retrieved: Sequence[str],
    relevant: Sequence[str],
) -> float:
    """
    Compute Reciprocal Rank: 1 / rank of the first relevant candidate.

    Definition:
        RR = 1.0 / rank (1-indexed) of first item in dedup(retrieved) matching relevant.
        RR = 0.0 if no relevant candidate is present in retrieved.

    Edge cases:
        - If len(relevant) == 0: returns 0.0 (no relevant items exist).
        - If len(retrieved) == 0: returns 0.0.
    """
    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0

    clean_retrieved = deduplicate_preserving_order(retrieved)
    for idx, item in enumerate(clean_retrieved, start=1):
        if item in relevant_set:
            return 1.0 / float(idx)

    return 0.0


def compute_dcg_at_k(
    retrieved: Sequence[str],
    relevant: Sequence[str],
    k: int,
) -> float:
    """
    Compute Discounted Cumulative Gain (DCG@K) using standard logarithmic discounting.

    Definition:
        DCG@K = sum_{i=1..min(k, len(dedup(retrieved)))} (rel_i / log2(i + 1))
        where rel_i = 1.0 if dedup(retrieved)[i-1] in relevant else 0.0.

    Deduplication policy:
        Duplicate retrieved items cannot appear multiple times or inflate DCG.
    """
    if k <= 0:
        return 0.0

    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0

    clean_retrieved = deduplicate_preserving_order(retrieved)
    dcg = 0.0
    limit = min(k, len(clean_retrieved))

    for idx in range(1, limit + 1):
        item = clean_retrieved[idx - 1]
        rel = 1.0 if item in relevant_set else 0.0
        if rel > 0.0:
            dcg += rel / math.log2(idx + 1)

    return dcg


def compute_ndcg_at_k(
    retrieved: Sequence[str],
    relevant: Sequence[str],
    k: int,
) -> float:
    """
    Compute Normalized Discounted Cumulative Gain (nDCG@K) against ideal binary ordering.

    Definition:
        nDCG@K = DCG@K / IDCG@K

    Edge cases:
        - If len(relevant) == 0: returns 0.0.
        - If IDCG@K == 0.0: returns 0.0.
    """
    if k <= 0:
        return 0.0

    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0

    dcg = compute_dcg_at_k(retrieved, relevant, k)

    # Compute Ideal DCG (IDCG): all relevant items ranked in top positions
    ideal_count = min(k, len(relevant_set))
    idcg = 0.0
    for idx in range(1, ideal_count + 1):
        idcg += 1.0 / math.log2(idx + 1)

    if idcg == 0.0:
        return 0.0

    return dcg / idcg


def compute_exact_citation_accuracy(
    records: Sequence[Tuple[bool, Optional[str], Optional[str]]],
) -> float:
    """
    Compute overall resolution accuracy for exact citation matching.

    Each record is:
        (is_exact_match, matched_legal_id, expected_legal_id)

    Accurate condition:
        - If expected_legal_id is provided:
          is_exact_match is True AND matched_legal_id == expected_legal_id
        - If expected_legal_id is None:
          is_exact_match is False
    """
    if not records:
        return 1.0

    correct = 0
    for is_exact, matched_id, expected_id in records:
        if expected_id is not None:
            if is_exact and matched_id == expected_id:
                correct += 1
        else:
            if not is_exact:
                correct += 1

    return float(correct) / float(len(records))


def compute_correct_legal_id_resolution_rate(
    records: Sequence[Tuple[bool, Optional[str], Optional[str]]],
) -> Tuple[Optional[float], int, int]:
    """
    Compute correct legal ID resolution rate specifically for queries expecting an exact match.

    Each record is:
        (is_exact_match, matched_legal_id, expected_legal_id)

    Returns:
        (resolution_rate, correct_count, total_expected_exact)
        If total_expected_exact == 0, returns (None, 0, 0) (not applicable).
    """
    exact_expected_records = [r for r in records if r[2] is not None]
    if not exact_expected_records:
        return None, 0, 0

    correct = sum(
        1 for is_exact, matched_id, expected_id in exact_expected_records
        if is_exact and matched_id == expected_id
    )
    total = len(exact_expected_records)
    return float(correct) / float(total), correct, total


def compute_false_exact_match_rate(
    records: Sequence[Tuple[bool, Optional[str], Optional[str]]],
) -> Tuple[Optional[float], int, int]:
    """
    Compute rate of false exact matches on non-exact queries (false positive rate).

    Each record is:
        (is_exact_match, matched_legal_id, expected_legal_id)

    Returns:
        (false_match_rate, false_match_count, total_non_exact)
        If total_non_exact == 0, returns (None, 0, 0) (not applicable).
    """
    non_exact_records = [r for r in records if r[2] is None]
    if not non_exact_records:
        return None, 0, 0

    false_matches = sum(1 for is_exact, _, _ in non_exact_records if is_exact)
    total = len(non_exact_records)
    return float(false_matches) / float(total), false_matches, total


def compute_ambiguity_accuracy(
    records: Sequence[Tuple[bool, bool]],
) -> float:
    """
    Compute ambiguity identification accuracy.

    Each record is:
        (is_ambiguous, expected_ambiguous)

    Returns fraction of queries where is_ambiguous == expected_ambiguous.
    """
    if not records:
        return 1.0

    correct = sum(1 for is_amb, exp_amb in records if is_amb == exp_amb)
    return float(correct) / float(len(records))


def compute_discovery_no_match_specificity(
    records: Sequence[Tuple[int, bool]],
) -> Tuple[Optional[float], int, int]:
    """
    Compute specificity on out-of-corpus / negative queries in discovery retrieval.

    Each record is:
        (retrieved_count, expected_no_match)

    Returns:
        (specificity_rate, true_negatives, total_negative_queries)
        If total_negative_queries == 0, returns (None, 0, 0) (not applicable, avoid reporting 1.0).
    """
    negative_records = [r for r in records if r[1] is True]
    if not negative_records:
        return None, 0, 0

    true_negatives = sum(1 for count, _ in negative_records if count == 0)
    total = len(negative_records)
    return float(true_negatives) / float(total), true_negatives, total


def compute_no_match_precision(
    records: Sequence[Tuple[int, bool]],
) -> Optional[float]:
    """
    Convenience wrapper for compute_discovery_no_match_specificity.

    Returns Optional[float] specificity rate (None if no negative records).
    """
    spec, _, _ = compute_discovery_no_match_specificity(records)
    return spec
