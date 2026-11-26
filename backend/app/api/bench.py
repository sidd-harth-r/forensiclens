"""
ForensicLens-Bench-lite API Router (FR-38).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_api_auth
from app.benchmark.runner import run_bench_lite

router = APIRouter(
    prefix="/api/bench",
    tags=["Benchmark"],
    dependencies=[Depends(require_api_auth)],
)


class BenchRunRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    use_real_bge: bool = Field(False, alias="useRealBge")
    k: int = Field(5, ge=1, le=20)
    seed: int = Field(42)


@router.get("/modes", summary="List ForensicLens-Bench-lite evaluation suites")
def list_bench_modes() -> dict[str, Any]:
    return {
        "benchmark": "ForensicLens-Bench-lite",
        "metrics": ["Recall@k", "MRR@k", "nDCG@k", "bootstrap_95_CI", "wilcoxon_paired_test", "false_accept_rate", "pii_leakage"],
        "modes": ["KEYWORD_ONLY", "SEMANTIC_ONLY", "HYBRID", "HYBRID_RERANKED"],
        "privacyLevels": ["L0", "L1", "L2", "L3"],
    }


@router.post("/run", summary="Run reproducible ForensicLens-Bench-lite evaluation suite")
def run_benchmark_endpoint(payload: BenchRunRequest | None = None) -> dict[str, Any]:
    req = payload or BenchRunRequest()
    return run_bench_lite(use_real_bge=req.use_real_bge, k=req.k, seed=req.seed)
