"""
ForensicLens Legal Hybrid Retrieval Evaluation Package (B4.3.4.5).

Exports:
- EvaluationRunner: Multi-stage benchmark runner and latency profiler.
- Models: EvaluationDataset, EvaluationQuery, QueryCategory, StageName, EvaluationRunReport.
- Dataset: load_evaluation_dataset, validate_evaluation_dataset, APPROVED_LEGAL_IDS.
- Metrics: compute_recall_at_k, compute_precision_at_k, compute_reciprocal_rank,
           compute_ndcg_at_k, compute_exact_citation_accuracy, compute_ambiguity_accuracy,
           compute_no_match_precision.
- Report: generate_markdown_report, save_evaluation_results.
"""

from __future__ import annotations

from app.legal.evaluation.dataset import (
    APPROVED_LEGAL_IDS,
    get_default_dataset_path,
    load_evaluation_dataset,
    validate_evaluation_dataset,
)
from app.legal.evaluation.metrics import (
    compute_ambiguity_accuracy,
    compute_dcg_at_k,
    compute_exact_citation_accuracy,
    compute_ndcg_at_k,
    compute_no_match_precision,
    compute_precision_at_k,
    compute_recall_at_k,
    compute_reciprocal_rank,
)
from app.legal.evaluation.models import (
    EvaluationDataset,
    EvaluationQuery,
    EvaluationRunReport,
    QueryCategory,
    QueryEvaluationResult,
    StageAggregatedMetrics,
    StageName,
    StageQueryResult,
)
from app.legal.evaluation.report import (
    generate_markdown_report,
    save_evaluation_results,
)
from app.legal.evaluation.runner import EvaluationRunner

__all__ = [
    "APPROVED_LEGAL_IDS",
    "EvaluationDataset",
    "EvaluationQuery",
    "EvaluationRunReport",
    "EvaluationRunner",
    "QueryCategory",
    "QueryEvaluationResult",
    "StageAggregatedMetrics",
    "StageName",
    "StageQueryResult",
    "compute_ambiguity_accuracy",
    "compute_dcg_at_k",
    "compute_exact_citation_accuracy",
    "compute_ndcg_at_k",
    "compute_no_match_precision",
    "compute_precision_at_k",
    "compute_recall_at_k",
    "compute_reciprocal_rank",
    "generate_markdown_report",
    "get_default_dataset_path",
    "load_evaluation_dataset",
    "save_evaluation_results",
    "validate_evaluation_dataset",
]
