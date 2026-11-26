"""
Evaluation & Statistical Metrics for ForensicLens-Bench-lite (FR-38).

Implements:
- Recall@k, MRR, nDCG@k
- Bootstrap 95% confidence intervals (deterministic RNG)
- Paired Wilcoxon signed-rank test (via scipy.stats.wilcoxon with safe tie/degenerate fallback)
- Verification false-accept rate & PII leakage summary helpers
"""

from __future__ import annotations

import math
import random
from typing import Iterable, Sequence

from scipy.stats import wilcoxon


def recall_at_k(retrieved_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids:
        return 0.0
    hits = sum(1 for rid in retrieved_ids[:k] if rid in relevant_ids)
    return hits / float(len(relevant_ids))


def mrr_at_k(retrieved_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    for rank, rid in enumerate(retrieved_ids[:k], start=1):
        if rid in relevant_ids:
            return 1.0 / float(rank)
    return 0.0


def ndcg_at_k(retrieved_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids:
        return 0.0
    dcg = 0.0
    for rank, rid in enumerate(retrieved_ids[:k], start=1):
        if rid in relevant_ids:
            dcg += 1.0 / math.log2(rank + 1.0)
    ideal_hits = min(len(relevant_ids), k)
    idcg = sum(1.0 / math.log2(rank + 1.0) for rank in range(1, ideal_hits + 1))
    return (dcg / idcg) if idcg > 0.0 else 0.0


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = (len(ordered) - 1) * max(0.0, min(1.0, p / 100.0))
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return round(ordered[lo], 4)
    frac = idx - lo
    return round(ordered[lo] * (1.0 - frac) + ordered[hi] * frac, 4)


def bootstrap_ci_95(
    values: Sequence[float],
    *,
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """Compute deterministic mean and 95% bootstrap confidence interval."""
    if not values:
        return {"mean": 0.0, "ciLow": 0.0, "ciHigh": 0.0, "n": 0}
    n = len(values)
    mean_val = sum(values) / float(n)
    if n == 1:
        r = round(mean_val, 4)
        return {"mean": r, "ciLow": r, "ciHigh": r, "n": 1}

    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(n_resamples):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / float(n))
    means.sort()
    lo_idx = int(0.025 * (n_resamples - 1))
    hi_idx = int(0.975 * (n_resamples - 1))
    return {
        "mean": round(mean_val, 4),
        "ciLow": round(means[lo_idx], 4),
        "ciHigh": round(means[hi_idx], 4),
        "n": n,
    }


def paired_wilcoxon(a: Sequence[float], b: Sequence[float]) -> dict[str, float | str | bool]:
    """
    Run paired Wilcoxon signed-rank test on two metric vectors of equal length.
    Handles identical/zero-difference vectors gracefully without raising.
    """
    if len(a) != len(b) or not a:
        return {"applicable": False, "reason": "Empty or mismatched sample lengths."}
    diffs = [float(x) - float(y) for x, y in zip(a, b)]
    if all(abs(d) < 1e-12 for d in diffs):
        return {
            "applicable": True,
            "statistic": 0.0,
            "pValue": 1.0,
            "identicalSamples": True,
        }
    stat, pval = wilcoxon(a, b, zero_method="wilcox")
    return {
        "applicable": True,
        "statistic": round(float(stat), 4),
        "pValue": round(float(pval), 6),
        "identicalSamples": False,
    }
