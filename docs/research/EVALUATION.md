# ForensicLens — Empirical Evaluation Summary

This document consolidates the empirical quality evaluations of the **Claim Extraction & Verification Subsystem** and the **Legal Hybrid Retrieval Subsystem**.

---

## 1. Local LLM Claim Extraction & Verification Evaluation (B3.7 & C2.5)

- **Dataset:** 28 ground-truth forensic records across 5 scenarios (Authentication, Session Lifecycle, Network/Web, Timestamp Edge Cases, Adversarial/Injection) + 12 adversarial harnesses + live C2.5 OpenSSH acceptance runs.
- **Key Findings:**
  1. **Isolated / Small-Batch Auth Accuracy:** On 1–3 record batches of OpenSSH/Syslog events, `Qwen2.5-1.5B-Instruct Q4_K_M` achieved **100% precision and recall** on `AUTH_SUCCESS` / `AUTH_FAILURE` in B3.7.
  2. **Multi-Record Batch Omission:** Submitting 5–8 records in a single prompt triggered single-turn array termination bias (`92.6%` omission), motivating sequential micro-batching ($K=2$) in B3.8.
  3. **Zero Fabricated Citations Persisted:** 100% of persisted citations resolve to real `evidence_id` and `raw_record_id` values. Truncated or non-existent record IDs emitted by the 1.5B model (observed in C2.5 Run B on claims #2 and #3) are caught and rejected by `ClaimExtractor`.
  4. **Verification Status Decoupling:** Every extracted claim initializes to `UNVERIFIED`. In C2.5 Run A (`CASE-01C9A566`), Qwen emitted a mismatched `SESSION_START` claim with `confidence=1.0` citing a `sudo` record; `DeterministicVerificationEngine` (`RULE_SESSION_START_V1`) evaluated it against read-only SQLite evidence and kept it **`UNVERIFIED`**. In Run B (`CASE-F5F9FEB6`), a grounded `AUTH_FAILURE` claim was verified **`SUPPORTED`** (`RULE_AUTH_FAILURE_V1`, `matchedRowCount=1`).
  5. **Prompt-Injection Isolation:** XML escaping and CDATA delimiter sanitization (`]]>` -> `]] >`) prevented all 12 adversarial breakout attempts from altering verification status.

---

## 2. Legal Hybrid Retrieval Evaluation (B4.3.4.5-R)

- **Evaluation Mode:** `HERMETIC_TEST_DOUBLE_MECHANICS` (`FakeEmbeddingModel`, `FakeReranker`) on a 25-query benchmark grounded in 8 curated statutory provisions (BSA 2023, IT Act 2000, IEA 1872).
- **Comparable Discovery Ranking ($N=10$ eligible discovery queries; $N=10$ exact citations isolated; $N=5$ out-of-corpus negative queries):**

| Pipeline Stage | R@1 | R@3 | R@5 | P@1 | MRR | nDCG@5 |
|---|---:|---:|---:|---:|---:|---:|
| `LEXICAL_FTS5` | `0.600` | `0.950` | `1.000` | `0.700` | `0.833` | `0.861` |
| `RRF_FUSION` | `0.600` | `0.950` | `1.000` | `0.700` | `0.833` | `0.861` |
| `CROSS_ENCODER_RERANK` | `0.700` | `0.800` | `0.900` | `0.800` | `0.850` | `0.823` |
| `HYBRID_RETRIEVAL` | `0.700` | `0.900` | `1.000` | `0.800` | `0.883` | `0.886` |

- **Architectural Invariants Verified:**
  - **Exact Citation Isolation:** Parameterized SQL exact matches are separated from discovery candidates (`exclude_exact_from_discovery=True`).
  - **Closed-Set Containment:** 100% of returned provisions belong strictly to the 8 curated statutory IDs.
  - **Temporal Invariance:** Ranking metrics remain invariant under temporal/transitional statutory assessment.
