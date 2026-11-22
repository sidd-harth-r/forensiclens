"""
Evaluation Runner for Legal Hybrid Retrieval (B4.3.4.5-R).

Orchestrates multi-stage evaluation across:
1. Exact citation resolver (deterministic resolution accuracy, ambiguity accuracy, false exact-match rate)
2. FTS5 lexical discovery (Recall@K, Precision@K, MRR, nDCG@K)
3. Semantic dense vector retrieval (Recall@K, Precision@K, MRR, nDCG@K)
4. Reciprocal Rank Fusion (RRF k=60) (Recall@K, Precision@K, MRR, nDCG@K)
5. Cross-encoder reranking (Recall@K, Precision@K, MRR, nDCG@K)
6. End-to-end hybrid retrieval (Recall@K, Precision@K, MRR, nDCG@K, no-match specificity)

Guarantees:
- Strict separation between exact citation resolution and discovery ranking metrics.
- Deduplication of candidate IDs preserving first-occurrence order to prevent metric inflation.
- Explicit evaluation mode labeling (HERMETIC_TEST_DOUBLE_MECHANICS) distinguishing test-double mechanics from production model quality.
- Transparent reporting of sample counts and denominators for negative query specificity.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import logging
from pathlib import Path
import statistics
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

from app.config import get_legal_kb_path, get_legal_chroma_dir
from app.legal.evaluation.dataset import load_evaluation_dataset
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
    QueryEvaluationResult,
    StageAggregatedMetrics,
    StageName,
    StageQueryResult,
)
from app.legal.evaluation.report import generate_markdown_report, save_evaluation_results
from app.legal.models import LegalRetrievalRequest
from app.legal.retrieval import LegalRetrievalService, parse_citation
from app.retrieval.embeddings import FakeEmbeddingModel
from app.retrieval.reranker import FakeReranker

logger = logging.getLogger(__name__)


class EvaluationRunner:
    """
    Deterministic evaluation runner for the ForensicLens hybrid legal retrieval engine.
    """

    def __init__(
        self,
        service: Optional[LegalRetrievalService] = None,
        dataset_path: Optional[Path | str] = None,
        output_dir: Optional[Path | str] = None,
        k_values: Sequence[int] = (1, 3, 5),
        measurement_iterations: int = 3,
    ) -> None:
        """
        Initialize the evaluation runner.

        Args:
            service: LegalRetrievalService instance (defaults to offline test service).
            dataset_path: Path to evaluation dataset JSON file.
            output_dir: Target directory for report outputs.
            k_values: Cutoff ranks for Recall, Precision, and nDCG (default: 1, 3, 5).
            measurement_iterations: Number of timed runs per query for latency statistics.
        """
        if service is not None:
            self.service = service
        else:
            # Hermetic test service using local test doubles by default
            self.service = LegalRetrievalService(
                embedding_model=FakeEmbeddingModel(),
                reranker=FakeReranker(),
            )

        self.dataset = load_evaluation_dataset(dataset_path)
        self.output_dir = Path(output_dir) if output_dir else Path("data/legal/evaluation_output")
        self.k_values = list(k_values)
        self.measurement_iterations = max(1, measurement_iterations)

    def evaluate_exact_citation_stage(
        self, query: EvaluationQuery
    ) -> Tuple[StageQueryResult, float]:
        """
        Execute and benchmark Stage 1: Exact Citation Resolver.

        Architecture invariant:
        Exact citation resolution is deterministic lookup, NOT ranked discovery.
        Ranking metrics (Recall@K, Precision@K, MRR, nDCG@K) are NOT applicable and are left as None.
        """
        conn = self.service.get_connection()
        try:
            latencies: list[float] = []
            matched_exact_id: Optional[str] = None
            is_exact = False
            is_ambiguous = False

            for _ in range(self.measurement_iterations):
                t0 = time.perf_counter()
                meta, canonical_act, matched_sec = parse_citation(query.query_text, conn=conn)
                if meta.is_exact_match and canonical_act and matched_sec:
                    matches = self.service.lookup_exact_citation(
                        canonical_act=canonical_act,
                        section=matched_sec,
                        matched_alias=meta.matched_act_alias or canonical_act,
                        conn=conn,
                    )
                    if matches:
                        matched_exact_id = matches[0].legal_id
                        is_exact = True
                    else:
                        is_exact = False
                else:
                    is_exact = False
                is_ambiguous = meta.is_ambiguous
                latencies.append((time.perf_counter() - t0) * 1000.0)

            med_latency = statistics.median(latencies)
            retrieved_ids = [matched_exact_id] if matched_exact_id else []

            # Exact citation metrics: strictly NO discovery ranking metrics (Recall, Precision, MRR, nDCG)
            if query.expected_exact_match is not None:
                resolution_correct = (is_exact and matched_exact_id == query.expected_exact_match)
                is_false_exact = False
            else:
                resolution_correct = (not is_exact)
                is_false_exact = is_exact

            res = StageQueryResult(
                stage=StageName.EXACT_CITATION,
                retrieved_legal_ids=retrieved_ids,
                ranking_positions={lid: 1 for lid in retrieved_ids},
                scores={lid: None for lid in retrieved_ids},
                recall_at_k=None,
                precision_at_k=None,
                reciprocal_rank=None,
                ndcg_at_k=None,
                exact_match_found=matched_exact_id,
                is_exact_match=is_exact,
                is_ambiguous=is_ambiguous,
                resolution_correct=resolution_correct,
                is_false_exact_match=is_false_exact,
                latency_ms=med_latency,
            )
            return res, med_latency
        finally:
            conn.close()

    def evaluate_lexical_stage(
        self, query: EvaluationQuery
    ) -> Tuple[StageQueryResult, float]:
        """Execute and benchmark Stage 2: SQLite FTS5 Lexical Retrieval."""
        conn = self.service.get_connection()
        try:
            latencies: list[float] = []
            candidates = []

            for _ in range(self.measurement_iterations):
                t0 = time.perf_counter()
                candidates = self.service.search_lexical_fts(
                    query=query.query_text,
                    limit=10,
                    conn=conn,
                )
                latencies.append((time.perf_counter() - t0) * 1000.0)

            med_latency = statistics.median(latencies)
            raw_ids = [c.legal_id for c in candidates]
            retrieved_ids = deduplicate_preserving_order(raw_ids)
            positions = {lid: idx for idx, lid in enumerate(retrieved_ids, start=1)}
            scores = {c.legal_id: c.lexical_score for c in candidates}

            recalls = {
                k: compute_recall_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }
            precisions = {
                k: compute_precision_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }
            rr = compute_reciprocal_rank(retrieved_ids, query.expected_relevant_legal_ids)
            ndcgs = {
                k: compute_ndcg_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }

            res = StageQueryResult(
                stage=StageName.LEXICAL_FTS5,
                retrieved_legal_ids=retrieved_ids,
                ranking_positions=positions,
                scores=scores,
                recall_at_k=recalls,
                precision_at_k=precisions,
                reciprocal_rank=rr,
                ndcg_at_k=ndcgs,
                latency_ms=med_latency,
            )
            return res, med_latency
        finally:
            conn.close()

    def evaluate_semantic_stage(
        self, query: EvaluationQuery
    ) -> Tuple[StageQueryResult, float, Optional[str]]:
        """Execute and benchmark Stage 3: Dense ChromaDB Semantic Retrieval."""
        conn = self.service.get_connection()
        try:
            latencies: list[float] = []
            candidates = []
            degraded_reason: Optional[str] = None

            for _ in range(self.measurement_iterations):
                t0 = time.perf_counter()
                try:
                    candidates = self.service.search_semantic(
                        query=query.query_text,
                        limit=10,
                        conn=conn,
                    )
                except Exception as exc:
                    degraded_reason = str(exc)
                    candidates = []
                latencies.append((time.perf_counter() - t0) * 1000.0)

            med_latency = statistics.median(latencies)
            raw_ids = [c.legal_id for c in candidates]
            retrieved_ids = deduplicate_preserving_order(raw_ids)
            positions = {lid: idx for idx, lid in enumerate(retrieved_ids, start=1)}
            scores = {c.legal_id: c.semantic_score for c in candidates}

            recalls = {
                k: compute_recall_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }
            precisions = {
                k: compute_precision_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }
            rr = compute_reciprocal_rank(retrieved_ids, query.expected_relevant_legal_ids)
            ndcgs = {
                k: compute_ndcg_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
                for k in self.k_values
            }

            res = StageQueryResult(
                stage=StageName.SEMANTIC_DENSE,
                retrieved_legal_ids=retrieved_ids,
                ranking_positions=positions,
                scores=scores,
                recall_at_k=recalls,
                precision_at_k=precisions,
                reciprocal_rank=rr,
                ndcg_at_k=ndcgs,
                latency_ms=med_latency,
            )
            return res, med_latency, degraded_reason
        finally:
            conn.close()

    def evaluate_fusion_stage(
        self,
        query: EvaluationQuery,
        lexical_cands: list,
        semantic_cands: list,
    ) -> Tuple[StageQueryResult, float]:
        """Execute and benchmark Stage 4: Reciprocal Rank Fusion (RRF k=60)."""
        latencies: list[float] = []
        fused = []

        for _ in range(self.measurement_iterations):
            t0 = time.perf_counter()
            fused = self.service.fuse_candidates(
                lexical_candidates=lexical_cands,
                semantic_candidates=semantic_cands,
                k=60,
                limit=10,
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)

        med_latency = statistics.median(latencies)
        raw_ids = [c.legal_id for c in fused]
        retrieved_ids = deduplicate_preserving_order(raw_ids)
        positions = {lid: idx for idx, lid in enumerate(retrieved_ids, start=1)}
        scores = {c.legal_id: c.rrf_score for c in fused}
        fused_ranks = {c.legal_id: c.fused_rank for c in fused}

        recalls = {
            k: compute_recall_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        precisions = {
            k: compute_precision_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        rr = compute_reciprocal_rank(retrieved_ids, query.expected_relevant_legal_ids)
        ndcgs = {
            k: compute_ndcg_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }

        res = StageQueryResult(
            stage=StageName.RRF_FUSION,
            retrieved_legal_ids=retrieved_ids,
            ranking_positions=positions,
            scores=scores,
            fused_ranks=fused_ranks,
            recall_at_k=recalls,
            precision_at_k=precisions,
            reciprocal_rank=rr,
            ndcg_at_k=ndcgs,
            latency_ms=med_latency,
        )
        return res, med_latency

    def evaluate_rerank_stage(
        self,
        query: EvaluationQuery,
        fused_cands: list,
    ) -> Tuple[StageQueryResult, float]:
        """Execute and benchmark Stage 5: Cross-Encoder Reranking."""
        latencies: list[float] = []
        reranked = []

        for _ in range(self.measurement_iterations):
            t0 = time.perf_counter()
            reranked = self.service.rerank_candidates(
                query=query.query_text,
                candidates=fused_cands,
                limit=10,
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)

        med_latency = statistics.median(latencies)
        raw_ids = [c.legal_id for c in reranked]
        retrieved_ids = deduplicate_preserving_order(raw_ids)
        positions = {lid: idx for idx, lid in enumerate(retrieved_ids, start=1)}
        scores = {c.legal_id: c.reranker_score for c in reranked}
        fused_ranks = {c.legal_id: c.fused_rank for c in reranked}
        reranker_ranks = {c.legal_id: c.reranker_rank for c in reranked}

        recalls = {
            k: compute_recall_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        precisions = {
            k: compute_precision_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        rr = compute_reciprocal_rank(retrieved_ids, query.expected_relevant_legal_ids)
        ndcgs = {
            k: compute_ndcg_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }

        res = StageQueryResult(
            stage=StageName.CROSS_ENCODER_RERANK,
            retrieved_legal_ids=retrieved_ids,
            ranking_positions=positions,
            scores=scores,
            fused_ranks=fused_ranks,
            reranker_ranks=reranker_ranks,
            recall_at_k=recalls,
            precision_at_k=precisions,
            reciprocal_rank=rr,
            ndcg_at_k=ndcgs,
            latency_ms=med_latency,
        )
        return res, med_latency

    def evaluate_hybrid_pipeline(
        self, query: EvaluationQuery
    ) -> Tuple[StageQueryResult, float, list[str]]:
        """Execute and benchmark Stage 6: Full Hybrid Retrieval Service API."""
        latencies: list[float] = []
        resp = None

        req = LegalRetrievalRequest(
            raw_query=query.query_text,
            limit=10,
        )

        for _ in range(self.measurement_iterations):
            t0 = time.perf_counter()
            resp = self.service.retrieve(req)
            latencies.append((time.perf_counter() - t0) * 1000.0)

        med_latency = statistics.median(latencies)
        raw_ids = [c.legal_id for c in resp.discovery_candidates]
        retrieved_ids = deduplicate_preserving_order(raw_ids)
        positions = {lid: idx for idx, lid in enumerate(retrieved_ids, start=1)}
        scores = {c.legal_id: c.reranker_score or c.rrf_score or c.lexical_score for c in resp.discovery_candidates}
        fused_ranks = {c.legal_id: c.fused_rank for c in resp.discovery_candidates}
        reranker_ranks = {c.legal_id: c.reranker_rank for c in resp.discovery_candidates}

        recalls = {
            k: compute_recall_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        precisions = {
            k: compute_precision_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }
        rr = compute_reciprocal_rank(retrieved_ids, query.expected_relevant_legal_ids)
        ndcgs = {
            k: compute_ndcg_at_k(retrieved_ids, query.expected_relevant_legal_ids, k)
            for k in self.k_values
        }

        matched_exact_id = resp.exact_citation_matches[0].legal_id if resp.exact_citation_matches else None
        is_exact = resp.citation_match.is_exact_match if resp.citation_match else False
        is_ambiguous = resp.citation_match.is_ambiguous if resp.citation_match else False

        degraded = resp.provenance.get("degraded_reasons", [])

        res = StageQueryResult(
            stage=StageName.HYBRID_RETRIEVAL,
            retrieved_legal_ids=retrieved_ids,
            ranking_positions=positions,
            scores=scores,
            fused_ranks=fused_ranks,
            reranker_ranks=reranker_ranks,
            recall_at_k=recalls,
            precision_at_k=precisions,
            reciprocal_rank=rr,
            ndcg_at_k=ndcgs,
            exact_match_found=matched_exact_id,
            is_exact_match=is_exact,
            is_ambiguous=is_ambiguous,
            latency_ms=med_latency,
        )
        return res, med_latency, degraded

    def run_evaluation(self) -> EvaluationRunReport:
        """
        Execute the full evaluation suite across all 25 queries and all 6 stages.

        Returns:
            EvaluationRunReport machine-readable summary.
        """
        logger.info("Starting Legal Hybrid Retrieval Evaluation (dataset: %s)", self.dataset.dataset_version)

        per_query_results: list[QueryEvaluationResult] = []
        stage_results_map: dict[str, list[StageQueryResult]] = {
            st.value: [] for st in StageName
        }

        # Query evaluation records for exact citation / ambiguity accuracy
        exact_citation_records: list[Tuple[bool, Optional[str], Optional[str]]] = []
        ambiguity_records: list[Tuple[bool, bool]] = []
        no_match_records: list[Tuple[int, bool]] = []

        all_degraded_reasons: list[str] = []

        for q in self.dataset.queries:
            query_stages: dict[str, StageQueryResult] = {}
            query_degraded: list[str] = []

            # Stage 1: Exact Citation Resolver (deterministic resolution)
            st_exact, _ = self.evaluate_exact_citation_stage(q)
            query_stages[StageName.EXACT_CITATION.value] = st_exact
            stage_results_map[StageName.EXACT_CITATION.value].append(st_exact)

            exact_citation_records.append(
                (st_exact.is_exact_match, st_exact.exact_match_found, q.expected_exact_match)
            )
            ambiguity_records.append((st_exact.is_ambiguous, q.expected_ambiguous))

            # Stage 2: Lexical FTS5
            st_lex, _ = self.evaluate_lexical_stage(q)
            query_stages[StageName.LEXICAL_FTS5.value] = st_lex
            stage_results_map[StageName.LEXICAL_FTS5.value].append(st_lex)

            # Stage 3: Semantic Dense
            st_sem, _, sem_degraded = self.evaluate_semantic_stage(q)
            query_stages[StageName.SEMANTIC_DENSE.value] = st_sem
            stage_results_map[StageName.SEMANTIC_DENSE.value].append(st_sem)
            if sem_degraded:
                query_degraded.append(f"Semantic stage degraded: {sem_degraded}")

            # Prepare candidate objects for fusion & rerank stages
            conn = self.service.get_connection()
            try:
                lex_cands = self.service.search_lexical_fts(q.query_text, limit=10, conn=conn)
                try:
                    sem_cands = self.service.search_semantic(q.query_text, limit=10, conn=conn)
                except Exception as sem_exc:
                    sem_cands = []
                    query_degraded.append(f"Semantic candidates unavailable for fusion: {sem_exc}")
            finally:
                conn.close()

            # Stage 4: RRF Fusion
            st_rrf, _ = self.evaluate_fusion_stage(q, lex_cands, sem_cands)
            query_stages[StageName.RRF_FUSION.value] = st_rrf
            stage_results_map[StageName.RRF_FUSION.value].append(st_rrf)

            # Stage 5: Cross-Encoder Reranking
            st_rerank, _ = self.evaluate_rerank_stage(q, lex_cands or sem_cands)
            query_stages[StageName.CROSS_ENCODER_RERANK.value] = st_rerank
            stage_results_map[StageName.CROSS_ENCODER_RERANK.value].append(st_rerank)

            # Stage 6: Full Hybrid Retrieval Service API
            st_hybrid, _, hyb_degraded = self.evaluate_hybrid_pipeline(q)
            query_stages[StageName.HYBRID_RETRIEVAL.value] = st_hybrid
            stage_results_map[StageName.HYBRID_RETRIEVAL.value].append(st_hybrid)
            if hyb_degraded:
                query_degraded.extend(hyb_degraded)

            # Track negative out-of-corpus discovery results
            no_match_records.append((len(st_hybrid.retrieved_legal_ids), q.expected_no_match))

            per_query_results.append(
                QueryEvaluationResult(
                    query_id=q.query_id,
                    query_text=q.query_text,
                    category=q.category,
                    expected_exact_match=q.expected_exact_match,
                    expected_relevant_legal_ids=q.expected_relevant_legal_ids,
                    stages=query_stages,
                    degraded_reasons=query_degraded,
                )
            )
            all_degraded_reasons.extend(query_degraded)

        # Aggregate stage metrics
        stage_metrics_summary: dict[str, StageAggregatedMetrics] = {}
        diagnostic_metrics_summary: dict[str, StageAggregatedMetrics] = {}

        total_benchmark_queries = len(self.dataset.queries)
        exact_citation_queries_count = sum(
            1 for q in self.dataset.queries if q.expected_exact_match is not None
        )
        empty_relevant_queries_count = sum(
            1 for q in self.dataset.queries
            if q.expected_exact_match is None and len(q.expected_relevant_legal_ids) == 0
        )
        eligible_discovery_indices = [
            idx for idx, q in enumerate(self.dataset.queries)
            if q.expected_exact_match is None and len(q.expected_relevant_legal_ids) > 0
        ]
        eligible_discovery_queries_count = len(eligible_discovery_indices)

        # Exact Citation Metrics
        exact_acc = compute_exact_citation_accuracy(exact_citation_records)
        res_rate, res_count, res_total = compute_correct_legal_id_resolution_rate(exact_citation_records)
        false_rate, false_count, non_exact_total = compute_false_exact_match_rate(exact_citation_records)
        amb_acc = compute_ambiguity_accuracy(ambiguity_records)

        exact_results = stage_results_map.get(StageName.EXACT_CITATION.value, [])
        exact_latencies = [r.latency_ms for r in exact_results]
        exact_med_lat = statistics.median(exact_latencies) if exact_latencies else 0.0
        exact_p95_lat = sorted(exact_latencies)[int(0.95 * len(exact_latencies))] if exact_latencies else 0.0

        exact_aggregated = StageAggregatedMetrics(
            stage=StageName.EXACT_CITATION.value,
            query_count=len(exact_results),
            ranking_queries_evaluated=None,
            eligible_queries_count=res_total,
            excluded_exact_queries_count=None,
            excluded_empty_relevant_queries_count=None,
            mean_recall_at_1=None,
            mean_recall_at_3=None,
            mean_recall_at_5=None,
            mean_precision_at_1=None,
            mean_precision_at_3=None,
            mean_precision_at_5=None,
            mean_reciprocal_rank=None,
            mean_ndcg_at_3=None,
            mean_ndcg_at_5=None,
            exact_citation_accuracy=exact_acc,
            correct_legal_id_resolution_rate=res_rate,
            false_exact_match_rate=false_rate,
            false_exact_matches_count=false_count,
            non_exact_queries_count=non_exact_total,
            ambiguity_accuracy=amb_acc,
            ambiguous_queries_evaluated=len(ambiguity_records),
            discovery_no_match_specificity=None,
            no_match_queries_count=None,
            true_negatives_count=None,
            no_match_precision=None,
            median_latency_ms=exact_med_lat,
            p95_latency_ms=exact_p95_lat,
            latency_measurement_method="median_of_3_iterations_per_query",
        )
        stage_metrics_summary[StageName.EXACT_CITATION.value] = exact_aggregated
        diagnostic_metrics_summary[StageName.EXACT_CITATION.value] = exact_aggregated

        # Discovery stages aggregation
        for st_name, res_list in stage_results_map.items():
            if st_name == StageName.EXACT_CITATION.value or not res_list:
                continue

            latencies = [r.latency_ms for r in res_list]
            med_lat = statistics.median(latencies) if latencies else 0.0
            p95_lat = sorted(latencies)[int(0.95 * len(latencies))] if latencies else 0.0

            disc_no_match = None
            true_negs = None
            total_negs = None
            if st_name == StageName.HYBRID_RETRIEVAL.value:
                disc_no_match, true_negs, total_negs = compute_discovery_no_match_specificity(no_match_records)

            # 1. Primary Comparable Metrics: evaluated strictly on the eligible discovery query set (N=10)
            # Excludes exact-citation queries (which are isolated in Stage 1) and empty-relevance queries
            eligible_res = [res_list[idx] for idx in eligible_discovery_indices]
            c_count = len(eligible_res)
            if c_count > 0:
                c_r1 = sum(r.recall_at_k.get(1, 0.0) for r in eligible_res if r.recall_at_k) / c_count
                c_r3 = sum(r.recall_at_k.get(3, 0.0) for r in eligible_res if r.recall_at_k) / c_count
                c_r5 = sum(r.recall_at_k.get(5, 0.0) for r in eligible_res if r.recall_at_k) / c_count
                c_p1 = sum(r.precision_at_k.get(1, 0.0) for r in eligible_res if r.precision_at_k) / c_count
                c_p3 = sum(r.precision_at_k.get(3, 0.0) for r in eligible_res if r.precision_at_k) / c_count
                c_p5 = sum(r.precision_at_k.get(5, 0.0) for r in eligible_res if r.precision_at_k) / c_count
                c_mrr = sum(r.reciprocal_rank for r in eligible_res if r.reciprocal_rank is not None) / c_count
                c_ndcg3 = sum(r.ndcg_at_k.get(3, 0.0) for r in eligible_res if r.ndcg_at_k) / c_count
                c_ndcg5 = sum(r.ndcg_at_k.get(5, 0.0) for r in eligible_res if r.ndcg_at_k) / c_count
            else:
                c_r1 = c_r3 = c_r5 = c_p1 = c_p3 = c_p5 = c_mrr = c_ndcg3 = c_ndcg5 = 0.0

            stage_metrics_summary[st_name] = StageAggregatedMetrics(
                stage=st_name,
                query_count=len(res_list),
                ranking_queries_evaluated=c_count,
                eligible_queries_count=eligible_discovery_queries_count,
                excluded_exact_queries_count=exact_citation_queries_count,
                excluded_empty_relevant_queries_count=empty_relevant_queries_count,
                mean_recall_at_1=c_r1,
                mean_recall_at_3=c_r3,
                mean_recall_at_5=c_r5,
                mean_precision_at_1=c_p1,
                mean_precision_at_3=c_p3,
                mean_precision_at_5=c_p5,
                mean_reciprocal_rank=c_mrr,
                mean_ndcg_at_3=c_ndcg3,
                mean_ndcg_at_5=c_ndcg5,
                exact_citation_accuracy=None,
                correct_legal_id_resolution_rate=None,
                false_exact_match_rate=None,
                false_exact_matches_count=None,
                non_exact_queries_count=None,
                ambiguity_accuracy=None,
                ambiguous_queries_evaluated=None,
                discovery_no_match_specificity=disc_no_match,
                no_match_queries_count=total_negs,
                true_negatives_count=true_negs,
                no_match_precision=disc_no_match,
                median_latency_ms=med_lat,
                p95_latency_ms=p95_lat,
                latency_measurement_method="median_of_3_iterations_per_query",
            )

            # 2. Diagnostic All-Queries Baseline (all 25 benchmark queries, non-comparable)
            d_count = len(res_list)
            d_r1 = sum(r.recall_at_k.get(1, 0.0) for r in res_list if r.recall_at_k) / d_count
            d_r3 = sum(r.recall_at_k.get(3, 0.0) for r in res_list if r.recall_at_k) / d_count
            d_r5 = sum(r.recall_at_k.get(5, 0.0) for r in res_list if r.recall_at_k) / d_count
            d_p1 = sum(r.precision_at_k.get(1, 0.0) for r in res_list if r.precision_at_k) / d_count
            d_p3 = sum(r.precision_at_k.get(3, 0.0) for r in res_list if r.precision_at_k) / d_count
            d_p5 = sum(r.precision_at_k.get(5, 0.0) for r in res_list if r.precision_at_k) / d_count
            d_mrr = sum(r.reciprocal_rank for r in res_list if r.reciprocal_rank is not None) / d_count
            d_ndcg3 = sum(r.ndcg_at_k.get(3, 0.0) for r in res_list if r.ndcg_at_k) / d_count
            d_ndcg5 = sum(r.ndcg_at_k.get(5, 0.0) for r in res_list if r.ndcg_at_k) / d_count

            diagnostic_metrics_summary[st_name] = StageAggregatedMetrics(
                stage=st_name,
                query_count=d_count,
                ranking_queries_evaluated=d_count,
                eligible_queries_count=d_count,
                excluded_exact_queries_count=0,
                excluded_empty_relevant_queries_count=0,
                mean_recall_at_1=d_r1,
                mean_recall_at_3=d_r3,
                mean_recall_at_5=d_r5,
                mean_precision_at_1=d_p1,
                mean_precision_at_3=d_p3,
                mean_precision_at_5=d_p5,
                mean_reciprocal_rank=d_mrr,
                mean_ndcg_at_3=d_ndcg3,
                mean_ndcg_at_5=d_ndcg5,
                exact_citation_accuracy=None,
                correct_legal_id_resolution_rate=None,
                false_exact_match_rate=None,
                false_exact_matches_count=None,
                non_exact_queries_count=None,
                ambiguity_accuracy=None,
                ambiguous_queries_evaluated=None,
                discovery_no_match_specificity=disc_no_match,
                no_match_queries_count=total_negs,
                true_negatives_count=true_negs,
                no_match_precision=disc_no_match,
                median_latency_ms=med_lat,
                p95_latency_ms=p95_lat,
                latency_measurement_method="median_of_3_iterations_per_query",
            )

        categories_evaluated = sorted(list({q.category.value for q in self.dataset.queries}))

        config = {
            "db_path": str(self.service.db_path),
            "chroma_dir": str(self.service.chroma_dir),
            "embedding_model": self.service._embedding_model.model_name if self.service._embedding_model else None,
            "reranker_model": self.service._reranker.model_name if self.service._reranker else None,
            "measurement_iterations": self.measurement_iterations,
        }

        report = EvaluationRunReport(
            report_id=f"LEGAL-EVAL-{uuid.uuid4().hex[:8].upper()}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            evaluation_mode="HERMETIC_TEST_DOUBLE_MECHANICS",
            dataset_version=self.dataset.dataset_version,
            corpus_version=self.dataset.corpus_version,
            total_queries=len(self.dataset.queries),
            categories_evaluated=categories_evaluated,
            retrieval_configuration=config,
            stage_metrics=stage_metrics_summary,
            diagnostic_stage_metrics=diagnostic_metrics_summary,
            per_query_results=per_query_results,
            degraded_mode_summary={
                "total_degradations": len(all_degraded_reasons),
                "reasons": sorted(list(set(all_degraded_reasons))),
            },
            known_limitations=[
                "Curated legal KB is restricted to 8 statutory provisions (BSA ss. 61-63, IEA s. 65B, IT Act ss. 43, 66, 66A, 66C).",
                "Procedural provisions (CrPC s. 161 / BNSS s. 175) are unit-tested for transitional logic but are not in the searchable corpus.",
                "Hermetic execution uses deterministic test doubles (FakeEmbeddingModel, FakeReranker) for pipeline mechanics validation, NOT real BGE model quality.",
                "Benchmark run measures latency on local CPU without hardware acceleration.",
            ],
        )

        return report

    def run_and_save(self) -> Tuple[EvaluationRunReport, Path, Path]:
        """Execute evaluation and persist both JSON and Markdown reports."""
        report = self.run_evaluation()
        json_path, md_path = save_evaluation_results(report, self.output_dir)
        logger.info("Saved evaluation JSON to %s and Markdown to %s", json_path, md_path)
        return report, json_path, md_path


def main() -> None:
    """CLI entrypoint for running legal retrieval evaluation."""
    parser = argparse.ArgumentParser(description="ForensicLens Legal Hybrid Retrieval Evaluation Runner")
    parser.add_argument("--dataset", type=str, default=None, help="Path to evaluation dataset JSON")
    parser.add_argument("--output", type=str, default="data/legal/evaluation_output", help="Directory for report output")
    parser.add_argument("--iterations", type=int, default=3, help="Measurement iterations for latency timing")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    runner = EvaluationRunner(
        dataset_path=args.dataset,
        output_dir=args.output,
        measurement_iterations=args.iterations,
    )
    report, json_p, md_p = runner.run_and_save()
    print(f"\nEvaluation Complete! (Report ID: {report.report_id})")
    print(f"- Total Queries Evaluated: {report.total_queries}")
    print(f"- JSON Report: {json_p}")
    print(f"- Markdown Report: {md_p}")


if __name__ == "__main__":
    main()
