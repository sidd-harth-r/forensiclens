# ForensicLens — B4.3.4.4, B4.3.4.4-R & B4.3.4.4-R2 Temporal and Version Gating Implementation Report

**Milestone:** B4.3.4.4, B4.3.4.4-R & B4.3.4.4-R2 — Temporal and Version Gating Engine\
**Component:** `backend/app/legal/retrieval.py`, `backend/app/legal/models.py`, `backend/app/legal/__init__.py`\
**Test Suite:** `backend/tests/test_legal_temporal.py` (28 passed), `backend/tests/test_legal_retrieval.py` (26 passed), `backend/tests/test_legal_hybrid.py` (61 passed), `backend/tests/test_legal_corpus.py` (19 passed), `backend/tests/test_retrieval_lexical.py` (11 passed), `backend/tests/test_retrieval_fusion.py` (7 passed) — **152/152 tests passed**\
**Date:** November 2026\
**Status:** Complete & Formally Verified\

---

## 1. Executive Summary

Milestones **B4.3.4.4**, **B4.3.4.4-R**, and **B4.3.4.4-R2** extend the ForensicLens Hybrid Legal Retrieval Engine with deterministic temporal and statutory-version assessment and focused correctness hardening. The engine evaluates statutory provisions against investigator-supplied proceeding dates, conduct dates, proceeding institution dates, pending status, proceeding types, and evidentiary contexts to determine an explainable, factual statutory chronology.

### Core Deliverables & Correctness Hardening
1. **Deterministic Six-State Temporal Classification**: Implemented `assess_temporal_details(...)` returning `TemporalAssessment` with authoritative status, concise deterministic explanation, and unresolved factual ambiguities.
2. **Strict Non-Determination Boundary**: Explicit guarantee that the engine evaluates statutory chronology based solely on verified corpus metadata and **never determines legal applicability, guilt, criminal liability, or final evidence admissibility** (which strictly remain judicial decisions).
3. **Reference-Date Respecting Judicial Invalidation**: Evaluates struck-down provisions (e.g. IT Act s. 66A) against the supplied proceeding reference date rather than applying invalidation retrospectively to earlier proceeding dates. Separate descriptive fields (`judicial_status`, `judicial_invalidation_note`) remain preserved.
4. **Accurate Legal Bench Terminology**: Formally corrected documentation and diagnostic explanations to accurately identify *Shreya Singhal v. Union of India (2015) 5 SCC 1* as a **two-judge Supreme Court bench** decision (J. Chelameswar and R.F. Nariman, JJ.), removing inaccurate "constitutional bench" references.
5. **Rigorous ULQ-002 Procedural Transition Inputs (B4.3.4.4-R2)**:
   - Introduced an explicit, validated `proceeding_institution_date` distinguishing conduct date, proceeding institution date, and proceeding reference date.
   - Eliminated the improper proxy where pre-July 2024 conduct or pre-July 2024 institution alone was assumed to establish pending status at commencement (a proceeding instituted earlier may already have concluded).
   - Introduced `pending_at_commencement: Optional[bool]` to represent verified active (`True`), verified concluded (`False`), or unverified (`None`).
   - Enforces the exact BNSS Section 531(2)(a) decision matrix:
     - Verified pending immediately before July 1, 2024 (`pending_at_commencement is True`): `UNRESOLVED_TRANSITIONAL`.
     - Verified not pending immediately before July 1, 2024 (`pending_at_commencement is False`): `HISTORICAL_SUPERSEDED`.
     - Unknown pending status (`pending_at_commencement is None`): `HUMAN_REVIEW_REQUIRED`.
     - Missing institution date where required (`proceeding_institution_date is None`): `HUMAN_REVIEW_REQUIRED`.
     - Institution on or after July 1, 2024 (`proceeding_institution_date >= 2024-07-01`): `HISTORICAL_SUPERSEDED` regardless of pending flag.
6. **Consistent Missing Proceeding Date Handling**: When `proceeding_date` is omitted, the engine consistently returns `HUMAN_REVIEW_REQUIRED` across all provisions (in-force, superseded, and struck-down). Conduct date is strictly not substituted for proceeding date.
7. **Strict ISO Calendar-Date Validation**: Introduced `parse_iso_date(...)` enforcing `YYYY-MM-DD` syntax and rejecting impossible calendar dates (e.g. leap year violations like February 29 on non-leap years or February 30) instead of relying on lexicographic string comparisons.
8. **Explicit Evidentiary Context Documentation**: Documented that `evidentiary_context` (e.g. `PRIMARY_DEVICE`, `EXTRACTED_IMAGE`, `SERVER_LOG`) is recorded as investigatory metadata for evidence provenance and audit trails; it does not independently alter statutory chronology.
9. **Score and Rank Invariance**: Candidate ranking, BM25 scores, semantic dense scores, RRF scores, and cross-encoder reranking scores remain mathematically invariant under temporal assessment.

---

## 2. Strict Boundary & Non-Determination Guarantee

ForensicLens strictly enforces an ethical and architectural boundary between **factual statutory chronology** and **judicial determination**:

```
+-----------------------------------------------------------------------------------+
|                        FORENSICLENS DETERMINISTIC BOUNDARY                         |
+-----------------------------------------------------------------------------------+
|  [ALLOWED] Factual Statutory Chronology Assessment:                               |
|  - Was this section commenced on the specified proceeding date?                   |
|  - Was this section repealed or superseded prior to the proceeding date?         |
|  - Was this section judicially struck down prior to the proceeding date?         |
|  - Is there an unresolved transitional conflict between old and new statutes?    |
+-----------------------------------------------------------------------------------+
|  [PROHIBITED] Judicial & Admissibility Determination:                             |
|  - The engine NEVER determines criminal liability or guilt.                      |
|  - The engine NEVER determines final evidentiary admissibility.                   |
|  - The engine NEVER determines whether an accused person violated a provision.    |
|  - All outputs provide transparent provenance and require human legal review.     |
+-----------------------------------------------------------------------------------+
```

---

## 3. Data Model Enhancements

### 3.1 `TemporalAssessment` Structured Output

Added to `backend/app/legal/models.py`:

```python
class TemporalAssessment(BaseModel):
    """Deterministic statutory chronology assessment with human-readable explanation."""
    status: TemporalAssessmentStatus
    explanation: str
    unresolved_facts: List[str] = Field(default_factory=list)
```

### 3.2 Canonical `TemporalAssessmentStatus` Enum

The engine strictly maps statutory chronology into six mutually exclusive states:

| Status Enum | Condition | Factual Description |
|:---|:---|:---|
| `CURRENT_IN_FORCE` | `proceeding_date >= effective_from` and `(effective_to is None or proceeding_date <= effective_to)` | Provision is in active statutory force on the reference proceeding date. |
| `HISTORICAL_SUPERSEDED` | `proceeding_date > effective_to` or provision superseded in legislative corpus | Provision was repealed or superseded by a succeeding enactment prior to proceeding date. |
| `HISTORICAL_STRUCK_DOWN` | `status == "STRUCK_DOWN"` and `proceeding_date >= invalidation_date` | Provision was judicially invalidated by Supreme Court (*Shreya Singhal*) prior to proceeding date. |
| `NOT_COMMENCED_ON_DATE` | `proceeding_date < effective_from` | Provision was not yet in statutory force on the proceeding date. |
| `UNRESOLVED_TRANSITIONAL` | Electronic evidence or verified pending proceeding straddling July 1, 2024 transition | Electronic records (ULQ-001) or proceedings instituted before July 1, 2024 verified pending under BNSS 531(2)(a) (ULQ-002). |
| `HUMAN_REVIEW_REQUIRED` | Missing `proceeding_date`, missing commencement metadata, unverified institution date, or unverified pending status | Authoritative reference date omitted or transitional facts unverified; requires human legal review. |

### 3.3 Enhanced Result & Request Structures

- `LegalRetrievalRequest`: accepts `conduct_date`, `proceeding_date`, `proceeding_institution_date`, `pending_at_commencement`, `proceeding_type`, and `evidentiary_context`, validated via `parse_iso_date`.
- `LegalRetrievalResponse`: carries `proceeding_institution_date` and `pending_at_commencement` alongside exact citation matches and discovery candidates.
- `ExactCitationMatchResult` & `LegalCandidateResult`: carry `temporal_assessment`, `temporal_explanation`, `unresolved_facts`, `judicial_status`, `judicial_invalidation_note`, `savings_provisions_note`, `superseded_by_legal_id`, and `statutory_version`.

---

## 4. Algorithmic Implementation in `retrieval.py`

### 4.1 Evaluation Precedence in `assess_temporal_details(...)`

The deterministic decision tree executes in the following order:

1. **Strict Date Validation**: Validates all date parameters (`effective_from`, `effective_to`, `conduct_date`, `proceeding_date`, `proceeding_institution_date`) with `parse_iso_date(...)`, rejecting impossible calendar dates (such as `2024-02-30`) with `ValueError`.
2. **Authoritative Reference Date Check**: If `proceeding_date` is omitted, the engine consistently returns `HUMAN_REVIEW_REQUIRED`. Conduct date is strictly not substituted for proceeding date. Historical metadata is preserved in separate descriptive fields.
3. **Metadata Completeness Check**: If an `IN_FORCE` provision lacks `effective_from`, returns `HUMAN_REVIEW_REQUIRED`.
4. **Pre-Commencement Check**: If `proceeding_date < effective_from`, returns `NOT_COMMENCED_ON_DATE`.
5. **Reference-Date Evaluated Judicial Invalidation**: If `status == "STRUCK_DOWN"`:
   - If `proceeding_date >= effective_to`: returns `HISTORICAL_STRUCK_DOWN` citing *Shreya Singhal v. Union of India (2015) 5 SCC 1* (two-judge Supreme Court bench).
   - If `proceeding_date < effective_to`: returns `CURRENT_IN_FORCE` with explanation noting that the provision was in force on that reference date and subsequently invalidated on `effective_to`.
6. **Transitional Assessment (ULQ-001: Electronic Evidence)**: If electronic records provision (IEA s. 65B or BSA s. 63), `conduct_date < 2024-07-01`, and `proceeding_date >= 2024-07-01`, returns `UNRESOLVED_TRANSITIONAL` under BSA Section 170 savings.
7. **Transitional Assessment (ULQ-002: BNSS Section 531(2)(a))**:
   - If `proceeding_institution_date is None`: returns `HUMAN_REVIEW_REQUIRED` (missing required institution date).
   - If `proceeding_institution_date >= 2024-07-01`: returns `HISTORICAL_SUPERSEDED` (proceeding was instituted post-commencement; cannot have been pending immediately before commencement).
   - If `proceeding_institution_date < 2024-07-01`:
     - If `pending_at_commencement is True`: returns `UNRESOLVED_TRANSITIONAL` (proceeding verified pending immediately before July 1, 2024).
     - If `pending_at_commencement is False`: returns `HISTORICAL_SUPERSEDED` (proceeding concluded prior to commencement; pending-proceeding savings inapplicable).
     - If `pending_at_commencement is None`: returns `HUMAN_REVIEW_REQUIRED` (unverified pending status requires human review).
8. **Historical Superseded Check**: If `proceeding_date > effective_to`, returns `HISTORICAL_SUPERSEDED`.
9. **Active In-Force Check**: If `proceeding_date >= effective_from` and `proceeding_date <= effective_to`, returns `CURRENT_IN_FORCE`.
10. **Human Review Fallback**: Unaligned conditions return `HUMAN_REVIEW_REQUIRED`.

---

## 5. Verification & Test Coverage Matrix

The test suite `backend/tests/test_legal_temporal.py` validates all required scenarios:

| # | Test Scenario | Test Method | Status |
|:---|:---|:---|:---|
| 1 | Current provision on verified commencement date | `test_current_in_force_on_verified_date` | PASSED |
| 2 | Historical superseded provision with directional note | `test_historical_superseded_provision` | PASSED |
| 3 | IT Act Section 66A evaluated before 2015-03-24 (CURRENT_IN_FORCE) | `test_it_act_66a_proceeding_date_before_invalidation` | PASSED |
| 4 | IT Act Section 66A evaluated after 2015-03-24 (HISTORICAL_STRUCK_DOWN) | `test_it_act_66a_proceeding_date_after_invalidation` | PASSED |
| 5 | Missing proceeding date for struck-down provision (HUMAN_REVIEW_REQUIRED) | `test_missing_proceeding_date_for_struck_down_provision` | PASSED |
| 6 | Missing proceeding date for superseded provision (HUMAN_REVIEW_REQUIRED) | `test_missing_proceeding_date_for_superseded_provision` | PASSED |
| 7 | Provision not yet commenced on proceeding date | `test_not_commenced_on_proceeding_date` | PASSED |
| 8 | Missing proceeding date requires human review | `test_missing_proceeding_date_requires_human_review` | PASSED |
| 9 | Unresolved transitional evidentiary condition (ULQ-001) | `test_unresolved_transitional_evidentiary_ulq001` | PASSED |
| 10 | Missing institution date where required (HUMAN_REVIEW_REQUIRED) | `test_ulq002_pre_july_conduct_without_institution_date_requires_human_review` | PASSED |
| 11 | Proceeding instituted pre-commencement verified pending (UNRESOLVED_TRANSITIONAL) | `test_ulq002_verified_pending_immediately_before_commencement` | PASSED |
| 12 | Proceeding instituted pre-commencement verified concluded (HISTORICAL_SUPERSEDED) | `test_ulq002_verified_concluded_before_commencement` | PASSED |
| 13 | Proceeding instituted pre-commencement with unknown pending status (HUMAN_REVIEW_REQUIRED) | `test_ulq002_unknown_pending_status_requires_human_review` | PASSED |
| 14 | Proceeding instituted on/after 1 July 2024 regardless of pending flag (HISTORICAL_SUPERSEDED) | `test_ulq002_proceeding_instituted_on_or_after_july_2024` | PASSED |
| 15 | Missing commencement metadata (HUMAN_REVIEW_REQUIRED) | `test_missing_commencement_metadata` | PASSED |
| 16 | Exact date boundary precision (2024-06-30 vs 2024-07-01) | `test_exact_date_boundaries` | PASSED |
| 17 | Date validation rejects impossible dates (e.g. 2024-02-30) | `test_date_validation_rejects_invalid_and_impossible_dates` | PASSED |
| 18 | assess_temporal_status backward compatibility | `test_assess_temporal_status_backward_compatibility` | PASSED |
| 19 | Exact lookup of struck-down provision post-invalidation | `test_exact_lookup_historical_struck_down_provision` | PASSED |
| 20 | Exact lookup of struck-down provision pre-invalidation date | `test_exact_lookup_struck_down_provision_pre_invalidation_date` | PASSED |
| 21 | Exact lookup of struck-down provision missing proceeding date | `test_exact_lookup_struck_down_provision_missing_proceeding_date` | PASSED |
| 22 | Exact lookup of unresolved transitional provision | `test_exact_lookup_unresolved_transitional` | PASSED |
| 23 | Exact lookup not commenced on proceeding date | `test_exact_lookup_not_commenced_on_proceeding_date` | PASSED |
| 24 | Lexical discovery temporal explanation and facts populated | `test_lexical_discovery_temporal_explanation_populated` | PASSED |
| 25 | Exact citation score independence from discovery candidates | `test_exact_citation_score_independence` | PASSED |
| 26 | Candidate ranks and scores unaltered by temporal assessment | `test_ranking_scores_unaltered_by_temporal_assessment` | PASSED |
| 27 | Backward compatibility when temporal fields are omitted | `test_backward_compatibility_omitted_temporal_fields` | PASSED |
| 28 | Pipeline forwarding of pending_at_commencement verification | `test_pipeline_pending_at_commencement_forwarding` | PASSED |

### Full Test Suite Run Output

```text
backend/tests/test_legal_temporal.py ............................        [ 18%]
backend/tests/test_legal_retrieval.py ..........................         [ 35%]
backend/tests/test_legal_hybrid.py ..................................... [ 60%]
........................                                                 [ 75%]
backend/tests/test_legal_corpus.py ...................                   [ 88%]
backend/tests/test_retrieval_lexical.py ...........                      [ 95%]
backend/tests/test_retrieval_fusion.py .......                           [100%]

============================ 152 passed in 15.42s =============================
```

Database integrity check (`backend/tests/test_database.py -k "LegalKB"`): **4 passed in 1.35s**.

---

## 6. Git & File Integrity Verification

```text
git status --short --branch
## main...origin/main [ahead 1]
 M backend/app/legal/__init__.py
 M backend/app/legal/models.py
 M backend/app/legal/retrieval.py
 M backend/tests/test_legal_retrieval.py
 M docs/README.md
?? B4344_TEMPORAL_VERSION_GATING_IMPLEMENTATION_REPORT.md
?? backend/tests/test_legal_temporal.py
?? docs/implementation/B4344_TEMPORAL_VERSION_GATING_IMPLEMENTATION_REPORT.md

git diff --cached --check
(Zero warnings)

git diff --check
(Zero warnings)
```

Live Case Invariant:
- `data/cases/CASE-3E876C3B/case.db`: 413,696 bytes, `14-11-2026 04:06:27` (Untouched).
- `data/cases/CASE-3E876C3B/chroma/`: Untouched.

Zero cloud fallback, zero automatic downloads, zero GGUF runtime inference.
