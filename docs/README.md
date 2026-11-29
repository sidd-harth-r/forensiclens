# ForensicLens Documentation Index

This directory contains the authoritative specifications, empirical research, milestone summaries, and final acceptance reports for **ForensicLens**.

---

## 1. Core Specifications
- [Product Requirements Document (PRD)](PRD.md)
- [System Architecture](ARCHITECTURE.md)
- [Database Schema](DATABASE.md)
- [Design System](DESIGN_SYSTEM.md)
- [Backend Security & Privacy](BACKEND_SECURITY_AND_PRIVACY.md)

---

## 2. Empirical Research (`research/`)
- [Benchmarks](research/BENCHMARKS.md): Local `Qwen2.5-1.5B-Instruct Q4_K_M` CPU throughput/latency, legal retrieval stage latencies, and automated test timings.
- [Evaluation](research/EVALUATION.md): Claim extraction quality, citation grounding, deterministic verification separation, and legal hybrid retrieval metrics.

---

## 3. Implementation Milestone Summaries (`implementation/`)
- [Milestone B3 Summary](implementation/B3_LLM_PIPELINE_SUMMARY.md): Local LLM pipeline, micro-batching, and deterministic verification.
- [Milestone B4 Summary](implementation/B4_LEGAL_AND_REPORTING_SUMMARY.md): Indian statutory corpus, hybrid legal retrieval, temporal gating, timeline, and reporting.
- [Milestone B5 Summary](implementation/B5_FRONTEND_REDESIGN_SUMMARY.md): Frontend design system, shell, and browser acceptance.
- [Milestone C2 Summary](implementation/C2_COMPLETION_SUMMARY.md): Privacy credential authentication, live audit ledger, UI completions, and E2E verification.

---

## 4. Final Audit & Acceptance Reports (`reports/`)
- [Final Project Completion Audit](reports/FINAL_PROJECT_COMPLETION_AUDIT.md)
- [Final Claim Extraction Acceptance Report](reports/FINAL_CLAIM_EXTRACTION_ACCEPTANCE_REPORT.md)
