"""
Pydantic Models and Data Contracts for Legal Hybrid Retrieval Evaluation (B4.3.4.5-R).

Guarantees:
- Pure data contracts with zero runtime inference side effects.
- Strict closed-set validation for statutory provisions and evaluation categories.
- Separation of exact citation metrics from discovery ranking metrics.
- Rejection of unexpected fields (extra="forbid").
- Strict consistency validation across query annotations and expected outcomes.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Closed set of eight approved searchable statutory provisions in ForensicLens
APPROVED_LEGAL_IDS: Set[str] = {
    "LEG-BSA-SEC-61",
    "LEG-BSA-SEC-62",
    "LEG-BSA-SEC-63",
    "LEG-IEA-SEC-65B",
    "LEG-ITACT-SEC-43",
    "LEG-ITACT-SEC-66",
    "LEG-ITACT-SEC-66A",
    "LEG-ITACT-SEC-66C",
}


class QueryCategory(str, Enum):
    """The 9 canonical query categories specified for legal retrieval evaluation."""
    EXACT_CITATION = "EXACT_CITATION"
    ALIAS_VARIATION = "ALIAS_VARIATION"
    SUBSECTION_CITATION = "SUBSECTION_CITATION"
    LEXICAL_KEYWORD = "LEXICAL_KEYWORD"
    SEMANTIC_PARAPHRASE = "SEMANTIC_PARAPHRASE"
    AMBIGUOUS_UNDERSPECIFIED = "AMBIGUOUS_UNDERSPECIFIED"
    HISTORICAL_SUPERSEDED = "HISTORICAL_SUPERSEDED"
    STRUCK_DOWN = "STRUCK_DOWN"
    NO_MATCH_OUT_OF_CORPUS = "NO_MATCH_OUT_OF_CORPUS"


class EvaluationQuery(BaseModel):
    """Deterministic, grounded legal retrieval benchmark query with strict contract."""
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(description="Unique stable query ID (e.g. EVAL-Q01).")
    query_text: str = Field(description="Raw user query string.")
    category: QueryCategory = Field(description="Query category from the 9 specified classes.")
    expected_exact_match: Optional[str] = Field(
        default=None,
        description="Expected legal_id if query represents an exact citation, else None.",
    )
    expected_relevant_legal_ids: List[str] = Field(
        default_factory=list,
        description="List of ground-truth relevant legal IDs for discovery ranking evaluation.",
    )
    expected_ambiguous: bool = Field(
        default=False,
        description="True if query is underspecified/ambiguous and resolver must not guess.",
    )
    expected_no_match: bool = Field(
        default=False,
        description="True if query should yield zero relevant matches from the closed corpus.",
    )
    rationale: str = Field(
        description="Manual grounding rationale explaining relevance labels based on provision text.",
    )

    @field_validator("query_id")
    @classmethod
    def validate_query_id(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("query_id cannot be empty or whitespace.")
        return s

    @field_validator("query_text")
    @classmethod
    def validate_query_text(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("query_text cannot be empty or whitespace.")
        return s

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("rationale cannot be empty or whitespace.")
        return s

    @field_validator("expected_exact_match")
    @classmethod
    def validate_exact_match(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            if v not in APPROVED_LEGAL_IDS:
                raise ValueError(
                    f"expected_exact_match '{v}' does not belong to the approved 8-provision closed set."
                )
        return v

    @field_validator("expected_relevant_legal_ids")
    @classmethod
    def validate_relevant_ids(cls, v: List[str]) -> List[str]:
        if len(v) != len(set(v)):
            raise ValueError(f"expected_relevant_legal_ids contains duplicate entries: {v}")
        for lid in v:
            if lid not in APPROVED_LEGAL_IDS:
                raise ValueError(
                    f"expected_relevant_legal_id '{lid}' does not belong to the approved 8-provision closed set."
                )
        return v

    @model_validator(mode="after")
    def validate_consistency(self) -> EvaluationQuery:
        """Validate logical consistency between exact match, ambiguity, and negative query flags."""
        if self.expected_no_match:
            if self.expected_relevant_legal_ids:
                raise ValueError(
                    f"Negative query {self.query_id} has expected_no_match=True but non-empty relevant IDs: {self.expected_relevant_legal_ids}"
                )
            if self.expected_exact_match is not None:
                raise ValueError(
                    f"Negative query {self.query_id} has expected_no_match=True but expected_exact_match={self.expected_exact_match}"
                )

        if self.expected_ambiguous:
            if self.expected_exact_match is not None:
                raise ValueError(
                    f"Ambiguous query {self.query_id} has expected_ambiguous=True but non-null expected_exact_match: {self.expected_exact_match}"
                )

        if self.expected_exact_match is not None:
            if self.expected_ambiguous:
                raise ValueError(
                    f"Query {self.query_id} has expected_exact_match but expected_ambiguous is True."
                )
            if self.expected_no_match:
                raise ValueError(
                    f"Query {self.query_id} has expected_exact_match but expected_no_match is True."
                )

        return self


class EvaluationDataset(BaseModel):
    """Version-controlled evaluation dataset container with strict schema."""
    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(default="1.0.0", description="Semver dataset version.")
    corpus_version: str = Field(default="2026.1.0", description="Target curated statutory corpus version.")
    description: str = Field(description="Dataset scope, purpose, and construction notes.")
    queries: List[EvaluationQuery] = Field(
        default_factory=list,
        description="List of benchmark queries covering all 9 required categories.",
    )

    @field_validator("queries")
    @classmethod
    def validate_unique_queries(cls, v: List[EvaluationQuery]) -> List[EvaluationQuery]:
        if not v:
            raise ValueError("EvaluationDataset must contain at least one query.")
        seen: set[str] = set()
        for q in v:
            if q.query_id in seen:
                raise ValueError(f"Duplicate query_id in dataset: {q.query_id}")
            seen.add(q.query_id)
        return v


class StageName(str, Enum):
    """Individual retrieval pipeline evaluation stages."""
    EXACT_CITATION = "EXACT_CITATION"
    LEXICAL_FTS5 = "LEXICAL_FTS5"
    SEMANTIC_DENSE = "SEMANTIC_DENSE"
    RRF_FUSION = "RRF_FUSION"
    CROSS_ENCODER_RERANK = "CROSS_ENCODER_RERANK"
    HYBRID_RETRIEVAL = "HYBRID_RETRIEVAL"


class StageQueryResult(BaseModel):
    """Evaluation output for a single query at a specific retrieval stage."""
    model_config = ConfigDict(extra="forbid")

    stage: StageName = Field(description="Pipeline stage name.")
    retrieved_legal_ids: List[str] = Field(
        default_factory=list,
        description="Ordered list of legal IDs returned by this stage.",
    )
    ranking_positions: Dict[str, int] = Field(
        default_factory=dict,
        description="1-indexed rank position of each retrieved legal ID.",
    )
    scores: Dict[str, Optional[float]] = Field(
        default_factory=dict,
        description="Algorithm source score per provision (bm25, distance, rrf, or reranker).",
    )
    fused_ranks: Dict[str, Optional[int]] = Field(
        default_factory=dict,
        description="Recorded fused_rank position if available at this stage.",
    )
    reranker_ranks: Dict[str, Optional[int]] = Field(
        default_factory=dict,
        description="Recorded reranker_rank position if available at this stage.",
    )
    # Ranking metrics are optional (populated for discovery stages; None for EXACT_CITATION)
    recall_at_k: Optional[Dict[int, float]] = Field(
        default=None,
        description="Recall@K values for configured K thresholds (None for EXACT_CITATION).",
    )
    precision_at_k: Optional[Dict[int, float]] = Field(
        default=None,
        description="Precision@K values for configured K thresholds (None for EXACT_CITATION).",
    )
    reciprocal_rank: Optional[float] = Field(
        default=None,
        description="Reciprocal rank (1/rank of first relevant candidate), or None for EXACT_CITATION.",
    )
    ndcg_at_k: Optional[Dict[int, float]] = Field(
        default=None,
        description="Normalized Discounted Cumulative Gain at K thresholds (None for EXACT_CITATION).",
    )
    exact_match_found: Optional[str] = Field(
        default=None,
        description="Matched legal ID from exact citation resolver if applicable.",
    )
    is_exact_match: bool = Field(
        default=False,
        description="Whether the exact citation resolver marked this query as an exact match.",
    )
    is_ambiguous: bool = Field(
        default=False,
        description="Whether the citation resolver flagged this query as ambiguous.",
    )
    resolution_correct: Optional[bool] = Field(
        default=None,
        description="Whether exact citation resolution (or non-match) was correct for this query.",
    )
    is_false_exact_match: Optional[bool] = Field(
        default=None,
        description="Whether an exact match was falsely returned for a non-exact query.",
    )
    latency_ms: float = Field(
        default=0.0,
        description="Stage execution latency in milliseconds.",
    )


class QueryEvaluationResult(BaseModel):
    """Comprehensive evaluation record across all stages for a single query."""
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(description="Stable query ID.")
    query_text: str = Field(description="Query text string.")
    category: QueryCategory = Field(description="Query category.")
    expected_exact_match: Optional[str] = Field(default=None, description="Expected exact match legal_id.")
    expected_relevant_legal_ids: List[str] = Field(
        default_factory=list,
        description="Ground truth relevant legal IDs.",
    )
    stages: Dict[str, StageQueryResult] = Field(
        default_factory=dict,
        description="Mapping from StageName value to StageQueryResult.",
    )
    degraded_reasons: List[str] = Field(
        default_factory=list,
        description="List of degraded operational reasons if any stage degraded.",
    )


class StageAggregatedMetrics(BaseModel):
    """Summary metrics aggregated across queries for a given stage."""
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(description="Stage name.")
    query_count: int = Field(description="Total queries executed in this stage.")
    ranking_queries_evaluated: Optional[int] = Field(
        default=None,
        description="Number of queries contributing to discovery ranking metrics (None for EXACT_CITATION).",
    )
    eligible_queries_count: Optional[int] = Field(
        default=None,
        description="Count of queries eligible for discovery ranking (non-exact with non-empty targets).",
    )
    excluded_exact_queries_count: Optional[int] = Field(
        default=None,
        description="Count of exact-citation queries excluded from discovery ranking.",
    )
    excluded_empty_relevant_queries_count: Optional[int] = Field(
        default=None,
        description="Count of empty-relevance/out-of-corpus queries excluded from discovery ranking.",
    )
    # Discovery ranking metrics (None for EXACT_CITATION stage)
    mean_recall_at_1: Optional[float] = Field(default=None)
    mean_recall_at_3: Optional[float] = Field(default=None)
    mean_recall_at_5: Optional[float] = Field(default=None)
    mean_precision_at_1: Optional[float] = Field(default=None)
    mean_precision_at_3: Optional[float] = Field(default=None)
    mean_precision_at_5: Optional[float] = Field(default=None)
    mean_reciprocal_rank: Optional[float] = Field(default=None)
    mean_ndcg_at_3: Optional[float] = Field(default=None)
    mean_ndcg_at_5: Optional[float] = Field(default=None)

    # Exact citation specific metrics (populated for EXACT_CITATION stage)
    exact_citation_accuracy: Optional[float] = Field(
        default=None,
        description="Fraction of queries where exact citation resolution was accurate.",
    )
    correct_legal_id_resolution_rate: Optional[float] = Field(
        default=None,
        description="Fraction of exact-citation queries where legal_id was correctly resolved.",
    )
    false_exact_match_rate: Optional[float] = Field(
        default=None,
        description="Rate of false exact matches on non-exact queries (false positives).",
    )
    false_exact_matches_count: Optional[int] = Field(
        default=None,
        description="Count of false exact matches returned on non-exact queries.",
    )
    non_exact_queries_count: Optional[int] = Field(
        default=None,
        description="Denominator: total non-exact queries evaluated for false exact matches.",
    )
    ambiguity_accuracy: Optional[float] = Field(
        default=None,
        description="Fraction of queries where ambiguity was correctly identified without guessing.",
    )
    ambiguous_queries_evaluated: Optional[int] = Field(
        default=None,
        description="Count of queries evaluated for ambiguity handling.",
    )

    # Discovery no-match specificity metrics (for discovery/hybrid stages)
    discovery_no_match_specificity: Optional[float] = Field(
        default=None,
        description="Fraction of negative out-of-corpus queries yielding zero discovery candidates.",
    )
    no_match_queries_count: Optional[int] = Field(
        default=None,
        description="Denominator: count of out-of-corpus queries evaluated for discovery rejection.",
    )
    true_negatives_count: Optional[int] = Field(
        default=None,
        description="Numerator: count of negative queries correctly returning zero candidates.",
    )
    no_match_precision: Optional[float] = Field(
        default=None,
        description="Backward-compatible alias for discovery_no_match_specificity.",
    )

    # Latency metrics
    median_latency_ms: float = Field(default=0.0)
    p95_latency_ms: float = Field(
        default=0.0,
        description="95th percentile of per-query median latencies.",
    )
    latency_measurement_method: str = Field(
        default="median_of_3_iterations_per_query",
        description="Description of the latency benchmark methodology.",
    )


class EvaluationRunReport(BaseModel):
    """Complete machine-readable evaluation report."""
    model_config = ConfigDict(extra="forbid")

    report_id: str = Field(description="Unique evaluation run identifier.")
    timestamp: str = Field(description="ISO 8601 UTC timestamp of evaluation run.")
    evaluation_mode: str = Field(
        default="HERMETIC_TEST_DOUBLE_MECHANICS",
        description="Operational evaluation mode (e.g. HERMETIC_TEST_DOUBLE_MECHANICS).",
    )
    dataset_version: str = Field(description="Evaluation dataset version.")
    corpus_version: str = Field(description="Curated statutory corpus version.")
    total_queries: int = Field(description="Total queries executed.")
    categories_evaluated: List[str] = Field(description="Query categories represented.")
    retrieval_configuration: Dict[str, Any] = Field(
        description="Configuration of the retrieval service evaluated.",
    )
    stage_metrics: Dict[str, StageAggregatedMetrics] = Field(
        description="Summary metrics keyed by stage name (comparable discovery ranking evaluated on eligible non-exact queries).",
    )
    diagnostic_stage_metrics: Optional[Dict[str, StageAggregatedMetrics]] = Field(
        default=None,
        description="Full-stage diagnostic metrics evaluated across all 25 queries (non-comparable diagnostic baseline).",
    )
    per_query_results: List[QueryEvaluationResult] = Field(
        description="Detailed per-query, per-stage evaluation outcomes.",
    )
    degraded_mode_summary: Dict[str, Any] = Field(
        default_factory=dict,
        description="Summary of degraded modes encountered during evaluation.",
    )
    known_limitations: List[str] = Field(
        default_factory=list,
        description="Explicit limitations and scope boundaries of this evaluation.",
    )

    @field_validator("timestamp")
    @classmethod
    def validate_iso_timestamp(cls, v: str) -> str:
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid ISO 8601 timestamp '{v}': {exc}") from exc
        return v
