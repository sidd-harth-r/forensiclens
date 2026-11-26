"""
CLI Entrypoint for ForensicLens-Bench-lite (FR-38).

Usage:
    python -m app.benchmark.cli
    python -m app.benchmark.cli --real-bge --out ../scratch/bench_results.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.benchmark.runner import run_bench_lite


def main() -> int:
    parser = argparse.ArgumentParser(description="Run ForensicLens-Bench-lite evaluation suite.")
    parser.add_argument("--real-bge", action="store_true", help="Use real local BGE embedding and reranker models.")
    parser.add_argument("--k", type=int, default=5, help="Top-K cutoff for retrieval metrics.")
    parser.add_argument("--seed", type=int, default=42, help="Bootstrap RNG seed.")
    parser.add_argument("--out", type=str, default=None, help="Optional output JSON file path.")
    args = parser.parse_args()

    report = run_bench_lite(use_real_bge=args.real_bge, k=args.k, seed=args.seed)
    rendered = json.dumps(report, indent=2)
    print(rendered)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
