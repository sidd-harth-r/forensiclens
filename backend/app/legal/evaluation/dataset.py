"""
Dataset Loader and Validator for Legal Hybrid Retrieval Evaluation (B4.3.4.5-R).

Guarantees:
- Validates all query structures against the EvaluationDataset Pydantic contract.
- Enforces closed-set validation: all expected legal IDs must belong to the 8 approved provisions.
- Ensures all 9 query categories are represented.
- Enforces uniqueness of query IDs.
- Validates strict consistency between exact-match, ambiguity, and negative flags.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Set

from app.legal.evaluation.models import (
    APPROVED_LEGAL_IDS,
    EvaluationDataset,
    QueryCategory,
)


def get_default_dataset_path() -> Path:
    """Return the default path to the version-controlled evaluation dataset."""
    current_file = Path(__file__).resolve()
    # backend/app/legal/evaluation -> backend -> parent is project root
    project_root = current_file.parent.parent.parent.parent
    candidate = project_root / "backend" / "data" / "legal" / "evaluation" / "retrieval_eval_dataset.json"
    if candidate.exists():
        return candidate
    # Fallback to direct path from current working directory
    fallback = Path("backend/data/legal/evaluation/retrieval_eval_dataset.json")
    return fallback.resolve()


def validate_evaluation_dataset(
    dataset: EvaluationDataset,
    valid_legal_ids: Optional[Set[str]] = None,
) -> None:
    """
    Validate that an EvaluationDataset adheres to all correctness invariants.

    Raises:
        ValueError: If query IDs are duplicate, categories are missing, or legal IDs
                    fall outside the approved closed set.
    """
    allowed_ids = valid_legal_ids or APPROVED_LEGAL_IDS
    seen_ids: set[str] = set()
    seen_categories: set[QueryCategory] = set()

    if not dataset.queries:
        raise ValueError("Evaluation dataset contains zero queries.")

    for q in dataset.queries:
        if not q.query_id or not q.query_id.strip():
            raise ValueError("Query contains empty or blank query_id.")
        if q.query_id in seen_ids:
            raise ValueError(f"Duplicate query_id found: {q.query_id}")
        seen_ids.add(q.query_id)

        if not q.query_text or not q.query_text.strip():
            raise ValueError(f"Query {q.query_id} contains empty query_text.")
        if not q.rationale or not q.rationale.strip():
            raise ValueError(f"Query {q.query_id} lacks grounding rationale.")

        seen_categories.add(q.category)

        # Validate expected exact match
        if q.expected_exact_match is not None:
            if q.expected_exact_match not in allowed_ids:
                raise ValueError(
                    f"Query {q.query_id} references unapproved expected_exact_match: {q.expected_exact_match}"
                )

        # Validate expected relevant legal IDs
        if len(q.expected_relevant_legal_ids) != len(set(q.expected_relevant_legal_ids)):
            raise ValueError(
                f"Query {q.query_id} contains duplicate expected_relevant_legal_ids: {q.expected_relevant_legal_ids}"
            )

        for lid in q.expected_relevant_legal_ids:
            if lid not in allowed_ids:
                raise ValueError(
                    f"Query {q.query_id} references unapproved expected_relevant_legal_id: {lid}"
                )

        # Validate negative queries
        if q.expected_no_match and q.expected_relevant_legal_ids:
            raise ValueError(
                f"Negative query {q.query_id} has expected_no_match=True but non-empty relevant IDs: {q.expected_relevant_legal_ids}"
            )
        if q.expected_no_match and q.expected_exact_match is not None:
            raise ValueError(
                f"Negative query {q.query_id} has expected_no_match=True but expected_exact_match={q.expected_exact_match}"
            )

        # Validate ambiguous queries
        if q.expected_ambiguous and q.expected_exact_match is not None:
            raise ValueError(
                f"Ambiguous query {q.query_id} has expected_ambiguous=True but non-null expected_exact_match: {q.expected_exact_match}"
            )

    # Check that all 9 categories are covered
    expected_categories = set(QueryCategory)
    missing_categories = expected_categories - seen_categories
    if missing_categories:
        missing_names = [c.value for c in missing_categories]
        raise ValueError(f"Evaluation dataset is missing required categories: {missing_names}")


def load_evaluation_dataset(
    dataset_path: Optional[Path | str] = None,
    validate: bool = True,
) -> EvaluationDataset:
    """
    Load and parse the version-controlled legal retrieval evaluation dataset.

    Args:
        dataset_path: Optional path to JSON file; defaults to get_default_dataset_path().
        validate: Whether to validate closed-set and schema invariants.

    Returns:
        EvaluationDataset Pydantic container.
    """
    path = Path(dataset_path) if dataset_path else get_default_dataset_path()
    if not path.exists():
        raise FileNotFoundError(f"Evaluation dataset file not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    dataset = EvaluationDataset(**data)
    if validate:
        validate_evaluation_dataset(dataset)

    return dataset
