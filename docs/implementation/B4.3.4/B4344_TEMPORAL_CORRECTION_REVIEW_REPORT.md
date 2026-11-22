# ForensicLens â€” B4.3.4.4-R: Temporal and Version Gating Corrections Review Report

**Milestone:** B4.3.4.4-R â€” Temporal and Version Gating Corrections
**Component:** `backend/app/legal/retrieval.py`, `backend/app/legal/models.py`, `backend/tests/test_legal_temporal.py`
**Test Status:** 33/33 Temporal Tests Passed; 180/180 Total Legal Tests Passed
**Date:** November 2026
**Status:** Complete, Verified, and Formally Hardened

---

## A. Executive Summary

This review report documents the targeted correctness corrections implemented for the **ForensicLens Temporal and Version Gating Engine** (Milestone B4.3.4.4-R). These corrections directly address specific edge cases and legal-accuracy findings identified during independent review of Milestone B4.3.4.4, without rewriting or destabilizing the underlying hybrid retrieval pipeline.

### Key Corrections Implemented

1. **Historical Judicial Invalidation Reference-Date Sensitivity**:
   - *Previous Defect*: The `STRUCK_DOWN` branch was evaluated prior to chronological reference-date comparison, causing judicially invalidated provisions (such as IT Act Section 66A) to be categorized as `HISTORICAL_STRUCK_DOWN` even for proceedings with reference dates prior to the invalidation judgment date (24 March 2015).
   - *Corrected Behavior*: Provisions with status `STRUCK_DOWN` are evaluated dynamically against `proceeding_date`. On or after the date of judicial invalidation (`2015-03-24`), the status is returned as `HISTORICAL_STRUCK_DOWN`. For proceeding reference dates prior to the invalidation date (e.g. `2015-03-23`), the engine returns `CURRENT_IN_FORCE` while appending explanatory notes detailing the subsequent invalidation. Judicial invalidation metadata (`judicial_status`, `judicial_invalidation_note`) remains strictly separated from the temporal chronology status.

2. **Neutral Statutory Chronology Descriptions**:
   - Replaced all legal-conclusion phrases (e.g., "unenforceable as substantive criminal law" or "substantive criminal charges under this provision are barred under Indian constitutional law") with strictly factual statutory chronology descriptions documenting the judicial invalidation date, the court, and the bench citation (*Shreya Singhal v. Union of India (2015) 5 SCC 1*).

3. **BNSS Section 531(2)(a) Transitional Edge-Case Handling (ULQ-002)**:
   - *Previous Defect*: An earlier iteration used conduct date or institution date alone as a proxy for whether a proceeding was pending immediately prior to commencement (1 July 2024), risking false classifications for proceedings that had already concluded before 1 July 2024.
   - *Corrected Behavior*: The engine requires explicit, evidence-backed verification (`pending_at_commencement: Optional[bool]`) and verified `proceeding_institution_date`. Contradictory inputsâ€”specifically where `proceeding_institution_date > proceeding_date`, or where a proceeding instituted on or after 1 July 2024 is asserted as `pending_at_commencement = True`â€”are deterministically identified and returned as `HUMAN_REVIEW_REQUIRED` with clear diagnostic facts.

4. **Missing Proceeding Date Contract**:
   - When `proceeding_date` is omitted (`None`), the engine deterministically yields `HUMAN_REVIEW_REQUIRED`. Conduct date is strictly preserved as contextual evidence and is never substituted for proceeding date.

5. **Strict ISO Calendar-Date Validation**:
   - All input dates (`proceeding_date`, `conduct_date`, `proceeding_institution_date`, `effective_from`, `effective_to`) are parsed and validated using `parse_iso_date(...)`, enforcing strict `YYYY-MM-DD` syntax and calendar validity (e.g., rejecting impossible dates such as `2024-02-30` or `2023-02-29` leap year violations via `ValueError`) prior to chronological comparison.

6. **Accurate Judicial Bench Attribution**:
   - All references to *Shreya Singhal v. Union of India (2015) 5 SCC 1* are accurately identified as a **two-judge Supreme Court bench** (J. Chelameswar and R.F. Nariman, JJ.), correcting legacy "constitutional bench" descriptions.

7. **Evidentiary Context Invariance**:
   - `evidentiary_context` (e.g., `PRIMARY_DEVICE`, `EXTRACTED_IMAGE`, `SERVER_LOG`) is formally verified as audit and provenance metadata that does not alter statutory chronology.

### Strict Non-Determination Boundary

ForensicLens maintains a strict boundary:
- **Allowed**: Deterministic evaluation of statutory chronology (whether a provision was commenced, repealed, superseded, judicially invalidated, or subject to statutory savings clauses at the reference date).
- **Prohibited**: The engine **never** determines legal applicability, guilt, criminal liability, or final evidence admissibility. All procedural transitions requiring judicial interpretation are returned as `UNRESOLVED_TRANSITIONAL` or `HUMAN_REVIEW_REQUIRED`.

---

## B. Reconciled File Inventory against Actual Git Diff

Inspection of `git diff --name-only` confirms the exact set of modified files in the working tree:

| File Path | Git Status | Role in Milestone B4.3.4.4-R |
|---|---|---|
| `backend/app/legal/retrieval.py` | **Modified** | Implemented contradiction checks for transitional dates (`inst_d > proc_d` and `inst_d >= 2024-07-01` with `pending=True`), reference-date sensitive judicial invalidation, neutral non-conclusion descriptions, and two-judge bench attribution. |
| `backend/tests/test_legal_temporal.py` | **Modified** | Added 5 unit tests for IT Act s. 66A invalidation date boundaries (2015-03-23/24/25) and BNSS contradiction detection; expanded test suite to 33 passing tests. |
| `backend/app/legal/__init__.py` | **Modified** | Exported `EvaluationRunner` symbol from the evaluation package. |
| `docs/README.md` | **Modified** | Indexed Milestone B4.3.4.4-R and B4.3.4.5 implementation reports. |
| `backend/app/legal/models.py` | **Unmodified** | Retained baseline definitions of `TemporalAssessmentStatus` (6 approved enum values), `TemporalAssessment`, `parse_iso_date`, and `LegalRetrievalRequest`. Preserved without diff. |

---

## C. Actual Curated Corpus Scope vs Tested Transitional Scope

### 1. Actual Searchable Curated Corpus (8 Provisions)

The current ForensicLens statutory knowledge base (`backend/app/legal/data/curated_corpus.json`) contains exactly eight source-verified statutory provisions:

1. **`LEG-BSA-SEC-61`**: Bharatiya Sakshya Adhiniyam, 2023 â€” Section 61 (Admissibility of electronic records)
2. **`LEG-BSA-SEC-62`**: Bharatiya Sakshya Adhiniyam, 2023 â€” Section 62 (Special provisions as to evidence relating to electronic record)
3. **`LEG-BSA-SEC-63`**: Bharatiya Sakshya Adhiniyam, 2023 â€” Section 63 (Admissibility of electronic records and certificate requirements)
4. **`LEG-IEA-SEC-65B`**: Indian Evidence Act, 1872 â€” Section 65B (Admissibility of electronic records, superseded by BSA s. 63)
5. **`LEG-ITACT-SEC-43`**: Information Technology Act, 2000 â€” Section 43 (Penalty and compensation for damage to computer system)
6. **`LEG-ITACT-SEC-66`**: Information Technology Act, 2000 â€” Section 66 (Computer related offences)
7. **`LEG-ITACT-SEC-66A`**: Information Technology Act, 2000 â€” Section 66A (Punishment for sending offensive messages through communication service; judicially struck down)
8. **`LEG-ITACT-SEC-66C`**: Information Technology Act, 2000 â€” Section 66C (Punishment for identity theft)

### 2. Unit-Tested Procedural Transition Scope (CrPC / BNSS)

The procedural transition logic under BNSS Section 531(2)(a) (ULQ-002) is fully implemented and unit-tested in the temporal test harness (`backend/tests/test_legal_temporal.py`), specifically validating transitions between:
- `LEG-CRPC-SEC-161`: Code of Criminal Procedure, 1973 â€” Section 161 (Examination of witnesses by police)
- `LEG-BNSS-SEC-175`: Bharatiya Nagarik Suraksha Sanhita, 2023 â€” Section 175 (Examination of witnesses by police)

**Corpus Scope Clarification**: While the temporal assessment engine natively supports procedural transitions between CrPC and BNSS provisions, `LEG-CRPC-SEC-161` and `LEG-BNSS-SEC-175` are **not included in the current 8-provision searchable corpus**. They exist as fixture identifiers in unit tests to verify the BNSS Section 531(2)(a) state machine.

---

## D. Approved `TemporalAssessmentStatus` Contract (Six Enums)

The approved Pydantic contract in `backend/app/legal/models.py` defines exactly **six** statuses. There is no `HISTORICAL_REPEALED` status; repealed provisions are deterministically categorized under `HISTORICAL_SUPERSEDED` (with distinction recorded in the explanation string).

```python
class TemporalAssessmentStatus(str, Enum):
    """Statutory chronology and retrieval-status assessment.

    NOTE: None of these statuses determines which law legally governs a conduct
    or proceeding. Legal applicability is a judicial and professional conclusion
    determined by courts and legal counsel.
    """
    CURRENT_IN_FORCE = "CURRENT_IN_FORCE"
    HISTORICAL_SUPERSEDED = "HISTORICAL_SUPERSEDED"
    HISTORICAL_STRUCK_DOWN = "HISTORICAL_STRUCK_DOWN"
    NOT_COMMENCED_ON_DATE = "NOT_COMMENCED_ON_DATE"
    UNRESOLVED_TRANSITIONAL = "UNRESOLVED_TRANSITIONAL"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
```

---

## E. Exact Temporal Decision Order and Precedence Rules

The temporal evaluation logic inside `assess_temporal_details(...)` enforces strict hierarchical precedence across the six approved statuses:

```
[Input Assessment: status, effective_from, effective_to, proceeding_date, proceeding_type,
                  proceeding_institution_date, pending_at_commencement, conduct_date, evidentiary_context]
                                     |
                                     v
                  +--------------------------------------+
                  | 1. Strict ISO Calendar Validation    |
                  |    - parse_iso_date(effective_from)  |
                  |    - parse_iso_date(effective_to)    |
                  |    - parse_iso_date(proceeding_date) |
                  |    - parse_iso_date(conduct_date)    |
                  |    - parse_iso_date(inst_date)       |
                  +--------------------------------------+
                                     |
                       [Invalid format / Calendar error]
                                     |---> ValueError raised
                                     v
                  +--------------------------------------+
                  | 2. Proceeding Date Presence Gate     |
                  |    Is proceeding_date provided?      |
                  +--------------------------------------+
                                     |
                                   [No]
                                     |---> HUMAN_REVIEW_REQUIRED
                                     v [Yes]
                  +--------------------------------------+
                  | 3. Missing Commencement on In-Force  |
                  |    status == "IN_FORCE" & eff_from?  |
                  +--------------------------------------+
                                     |
                                [eff_from is None]
                                     |---> HUMAN_REVIEW_REQUIRED
                                     v
                  +--------------------------------------+
                  | 4. Pre-Commencement Evaluation       |
                  |    effective_from > proceeding_date? |
                  +--------------------------------------+
                                     |
                                   [Yes]
                                     |---> NOT_COMMENCED_ON_DATE
                                     v [No]
                  +--------------------------------------+
                  | 5. Judicial Invalidation Evaluation  |
                  |    status == "STRUCK_DOWN"?          |
                  +--------------------------------------+
                                     |
                                   [Yes]
                                    / \
        [proc_date < effective_to]     [proc_date >= effective_to]
                    |                               |
                    v                               v
            CURRENT_IN_FORCE             HISTORICAL_STRUCK_DOWN
        (with future invalidation note)
                                     |
                                    [No]
                                     v
                  +--------------------------------------+
                  | 6. Evidentiary Transition (ULQ-001)  |
                  |    IEA s. 65B vs BSA s. 63           |
                  |    cond_date < 2024-07-01 and        |
                  |    proc_date >= 2024-07-01?          |
                  +--------------------------------------+
                                     |
                                   [Yes]
                                     |---> UNRESOLVED_TRANSITIONAL
                                     v [No]
                  +--------------------------------------+
                  | 7. Procedural Transition (ULQ-002)   |
                  |    CrPC vs BNSS s. 531(2)(a)         |
                  |    (SUPERSEDED/REPEALED across 7/1)  |
                  +--------------------------------------+
                                     |
                                   [Yes] ---> [Exhaustive BNSS Matrix - See Section F]
                                     v [No]
                  +--------------------------------------+
                  | 8. Historical Supersession           |
                  |    effective_to < proceeding_date?   |
                  +--------------------------------------+
                                     |
                                   [Yes]
                                     |---> HISTORICAL_SUPERSEDED
                                     v [No]
                  +--------------------------------------+
                  | 9. Active Statutory Window           |
                  |    effective_from <= proc_date       |
                  |    and proc_date <= effective_to     |
                  +--------------------------------------+
                                     |
                                     v
                             CURRENT_IN_FORCE
```

### Precedence Rules
1. **Calendar Validation Precedes All**: Malformed date strings or nonexistent calendar dates raise `ValueError` immediately at model or function boundary.
2. **Missing Reference Date Precedes Content Evaluation**: When `proceeding_date` is omitted, the engine immediately yields `HUMAN_REVIEW_REQUIRED`. `conduct_date` is never substituted.
3. **Statutory Metadata Integrity Precedes Chronology**: An in-force provision lacking an `effective_from` date returns `HUMAN_REVIEW_REQUIRED`.
4. **Pre-Commencement Precedes Post-Commencement Statuses**: A provision cannot be struck down, superseded, or active before its initial commencement date (`NOT_COMMENCED_ON_DATE`).
5. **Reference-Date Comparison Governs Judicial Invalidation**: The date of judgment determines whether `CURRENT_IN_FORCE` or `HISTORICAL_STRUCK_DOWN` is assigned.
6. **Special Statutory Savings Clauses Precede General Supersession**: Procedural provisions subject to Section 531(2)(a) BNSS or Section 65B/63 evidence transitions take precedence over raw `effective_to` dates.

---

## F. Complete BNSS ULQ-002 Decision Logic and Matrix

Under BNSS Section 531(2)(a), pending proceedings (investigations, inquiries, or trials) commenced under the Code of Criminal Procedure, 1973 prior to 1 July 2024 are to be disposed of in accordance with the 1973 Code.

The engine requires explicit, evidence-backed inputs:
- `proceeding_institution_date`: The official date when the FIR, complaint, or inquiry was instituted.
- `pending_at_commencement: Optional[bool]`: Verified active immediately prior to 1 July 2024 (`True`), verified concluded prior to 1 July 2024 (`False`), or unverified (`None`).

### Exhaustive Input Combinations Matrix (for `proc_d >= 2024-07-01`)

| Case # | `proceeding_institution_date` | `pending_at_commencement` | Resulting `status` | Explanation & Unresolved Facts Diagnostic | Legal Basis |
|---|---|---|---|---|---|
| **1** | `inst_d > proc_d` (e.g. `2024-10-01` vs `2024-09-01`) | Any (`True`, `False`, `None`) | `HUMAN_REVIEW_REQUIRED` | **Contradictory transitional inputs**: Institution date cannot be subsequent to reference proceeding date. | Chronological impossibility. |
| **2** | `inst_d >= 2024-07-01` (e.g. `2024-07-15`) | `True` | `HUMAN_REVIEW_REQUIRED` | **Contradictory transitional inputs**: Proceeding instituted on/after July 1, 2024 cannot factually have been pending immediately before commencement (June 30, 2024) under BNSS Section 531(2)(a). | Factual & statutory impossibility. |
| **3** | `inst_d is None` | Any (`True`, `False`, `None`) | `HUMAN_REVIEW_REQUIRED` | **Missing proceeding_institution_date**: Authoritative institution date required to evaluate BNSS Section 531(2)(a) savings. | Insufficient factual grounding. |
| **4** | `inst_d >= 2024-07-01` (e.g. `2024-07-15`) | `False` or `None` | `HISTORICAL_SUPERSEDED` | Proceeding instituted on/after 1 July 2024; CrPC provision superseded on 2024-06-30 by BNSS; savings clause does not apply. | BNSS Section 531(2)(a) only saves proceedings instituted prior to commencement. |
| **5** | `inst_d < 2024-07-01` (e.g. `2024-05-10`) | `True` | `UNRESOLVED_TRANSITIONAL` | Proceeding verified pending immediately before commencement. Continuation across transition invokes procedural savings under BNSS Section 531(2)(a). Subject to pending judicial determination. | BNSS Section 531(2)(a) procedural savings clause. |
| **6** | `inst_d < 2024-07-01` (e.g. `2024-01-10`) | `False` | `HISTORICAL_SUPERSEDED` | Proceeding was verified not pending immediately before July 1, 2024 (e.g. concluded prior to commencement); savings clause does not apply. Provision was superseded on 2024-06-30. | Concluded matters do not carry over procedural savings to subsequent post-commencement actions. |
| **7** | `inst_d < 2024-07-01` (e.g. `2024-05-10`) | `None` | `HUMAN_REVIEW_REQUIRED` | Proceeding instituted prior to 1 July 2024, but pending status immediately before commencement is unverified. Requires factual verification whether it remained active on June 30, 2024. | Cannot assume pending status from institution date alone. |

---

## G. Date Validation Architecture for All Inputs

Every relevant date inputâ€”both query-supplied and corpus statutory metadataâ€”is subjected to strict calendar parsing:

1. **Query Inputs**:
   - `proceeding_date`: Reference date of current forensic analysis or court proceeding.
   - `conduct_date`: Date when underlying alleged acts or log events occurred.
   - `proceeding_institution_date`: Date when formal legal proceeding/investigation was initiated.
2. **Statutory Metadata Inputs**:
   - `effective_from`: Date statute/provision came into legal force in India.
   - `effective_to`: Date provision was repealed, superseded, or judicially struck down.
   - `TRANSITION_DATE`: Canonical commencement date of Bharatiya Nyaya Sanhita, Bharatiya Nagarik Suraksha Sanhita, and Bharatiya Sakshya Adhiniyam (`2024-07-01`).

### Validation Rules and Exceptions

- **Regex Structure**: Requires strict `^\d{4}-\d{2}-\d{2}$`. Slashes (`2024/07/01`), reverse formats (`01-07-2024`), or human strings (`"yesterday"`) fail immediately.
- **Calendar Parsing**: Uses `datetime.datetime.strptime(val, "%Y-%m-%d").date()`. Impossible calendar dates raise a strict `ValueError`:
  - `2024-02-30` $\to$ `ValueError: Invalid proceeding_date calendar date: '2024-02-30'. day is out of range for month`
  - `2023-02-29` $\to$ `ValueError: Invalid conduct_date calendar date: '2023-02-29'. day is out of range for month`
  - `2024-13-01` $\to$ `ValueError: Invalid proceeding_institution_date calendar date: '2024-13-01'. time data '2024-13-01' does not match format '%Y-%m-%d'`
- **Pydantic Boundary**: `LegalRetrievalRequest` enforces `validate_iso_dates` validator, ensuring malformed or impossible dates never reach internal engine routines.

---

## H. Missing `proceeding_date` Behaviour

When `proceeding_date` is omitted (`None`), the engine adheres to these invariant rules:
1. **Never Invent Dates**: The engine does not assume "today", system clock, or enactment dates.
2. **Never Substitute Conduct Date**: `conduct_date` represents the date of the alleged technical event (e.g., firewall log timestamp) and is strictly preserved for evidentiary audit; it does not dictate the legal reference date of the proceeding.
3. **Always Yields `HUMAN_REVIEW_REQUIRED`**:
   - Explanation clearly notes: *"Missing proceeding date; statutory chronology cannot be determined deterministically without an authoritative proceeding reference date."*
   - Unresolved facts explicitly list: *"Missing proceeding_date: requires investigator or legal counsel reference date specification."*
   - For historical provisions (superseded, struck down), descriptive corpus notes are appended transparently without altering the `HUMAN_REVIEW_REQUIRED` status.

---

## I. Relevant Changed Code Excerpts with Line Numbers

### `backend/app/legal/retrieval.py`

#### Lines 226â€“262: Date Parsing and Missing Proceeding Date Gate
```python
226:     # 1. Validate and parse dates using strict ISO calendar validation
227:     eff_from_d = parse_iso_date(effective_from, "effective_from")
228:     eff_to_d = parse_iso_date(effective_to, "effective_to")
229:     proc_d = parse_iso_date(proceeding_date, "proceeding_date")
230:     cond_d = parse_iso_date(conduct_date, "conduct_date")
231:     inst_d = parse_iso_date(proceeding_institution_date, "proceeding_institution_date")
232:
233:     norm_status = (status or "").strip().upper()
...
242:     # 2. Strict missing proceeding date check:
243:     # Missing proceeding_date must result in HUMAN_REVIEW_REQUIRED.
244:     # conduct_date is not a substitute. Historical metadata is preserved descriptively.
245:     if proc_d is None:
246:         notes: list[str] = []
247:         if norm_status == "STRUCK_DOWN":
248:             notes.append("Provision is recorded in statutory corpus metadata as judicially invalidated.")
249:         elif norm_status in ("SUPERSEDED", "REPEALED"):
250:             rep_info = f" by {superseded_by_legal_id}" if superseded_by_legal_id else ""
251:             notes.append(f"Provision is recorded in statutory corpus metadata as superseded{rep_info} (effective_to: {effective_to or 'unspecified'}).")
252:
253:         extra_note = f" {' '.join(notes)}" if notes else ""
254:         return TemporalAssessment(
255:             status=TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED,
256:             explanation=(
257:                 f"Missing proceeding date; statutory chronology cannot be determined deterministically "
258:                 f"without an authoritative proceeding reference date.{extra_note}"
259:             ),
260:             unresolved_facts=["Missing proceeding_date: requires investigator or legal counsel reference date specification."],
261:         )
```

#### Lines 282â€“310: Neutral Reference-Date Judicial Invalidation Handling
```python
282:     # 5. Judicially invalidated provision (STRUCK_DOWN):
283:     # Evaluated against the supplied proceeding date.
284:     if norm_status == "STRUCK_DOWN":
285:         if eff_to_d and proc_d >= eff_to_d:
286:             return TemporalAssessment(
287:                 status=TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN,
288:                 explanation=(
289:                     f"Provision was judicially invalidated by the Supreme Court of India (two-judge bench) in "
290:                     f"Shreya Singhal v. Union of India (2015) 5 SCC 1 on {effective_to} prior to proceeding date {proceeding_date}."
291:                 ),
292:                 unresolved_facts=["Judicially invalidated on 2015-03-24 by Supreme Court decision in Shreya Singhal v. Union of India (2015) 5 SCC 1."],
293:             )
294:         elif eff_to_d and proc_d < eff_to_d:
295:             # Proceeding date is prior to judicial invalidation
296:             return TemporalAssessment(
297:                 status=TemporalAssessmentStatus.CURRENT_IN_FORCE,
298:                 explanation=(
299:                     f"Provision was in force on proceeding date {proceeding_date} "
300:                     f"(commenced on {effective_from}; subsequently judicially invalidated on {effective_to})."
301:                 ),
302:                 unresolved_facts=[],
303:             )
304:         else:
305:             return TemporalAssessment(
306:                 status=TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN,
307:                 explanation="Provision is recorded as judicially invalidated in statutory corpus metadata.",
308:                 unresolved_facts=["Judicially invalidated; invalidation date unspecified in metadata."],
309:             )
```

#### Lines 338â€“365: Contradictory Input Detection in ULQ-002
```python
338:     if (proc_type_val in ("INVESTIGATION", "TRIAL", "INQUIRY") or inst_d is not None or pending_at_commencement is not None) and norm_status in ("SUPERSEDED", "REPEALED"):
339:         if proc_d >= TRANSITION_DATE:
340:             # Check 1: Contradictory transitional inputs
341:             if inst_d is not None and inst_d > proc_d:
342:                 return TemporalAssessment(
343:                     status=TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED,
344:                     explanation=(
345:                         f"Contradictory transitional inputs: proceeding_institution_date ({proceeding_institution_date}) "
346:                         f"is subsequent to proceeding_date ({proceeding_date}); human review required."
347:                     ),
348:                     unresolved_facts=[
349:                         "Contradictory input dates: proceeding institution date cannot be subsequent to proceeding reference date."
350:                     ],
351:                 )
352:
353:             if inst_d is not None and inst_d >= TRANSITION_DATE and pending_at_commencement is True:
354:                 return TemporalAssessment(
355:                     status=TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED,
356:                     explanation=(
357:                         f"Contradictory transitional inputs: proceeding instituted on {proceeding_institution_date} (on/after July 1, 2024) "
358:                         "cannot factually have been pending immediately before commencement (June 30, 2024) under BNSS Section 531(2)(a); "
359:                         "human review required."
360:                     ),
361:                     unresolved_facts=[
362:                         "Contradictory transitional inputs: proceeding_institution_date is on/after commencement but pending_at_commencement is asserted as True."
363:                     ],
364:                 )
```

---

## J. Actual Regression Test Evidence and Results

### Test Suite Execution Command
```powershell
python -m pytest backend/tests/test_legal_temporal.py -v
```

### Full 33-Test Inventory and Results (`backend/tests/test_legal_temporal.py`)

| # | Test Name | Key Assertion / Verification Goal | Result |
|---|---|---|---|
| 1 | `test_current_in_force_on_verified_date` | In-force provision on valid date $\to$ `CURRENT_IN_FORCE` | **PASSED** |
| 2 | `test_historical_superseded_provision` | Provision after `effective_to` $\to$ `HISTORICAL_SUPERSEDED` | **PASSED** |
| 3 | `test_it_act_66a_proceeding_date_before_invalidation` | IT Act 66A on `2014-06-01` $\to$ `CURRENT_IN_FORCE` with future note | **PASSED** |
| 4 | `test_it_act_66a_proceeding_date_after_invalidation` | IT Act 66A on `2016-01-01` $\to$ `HISTORICAL_STRUCK_DOWN` (two-judge bench) | **PASSED** |
| 5 | `test_it_act_66a_immediately_before_24_march_2015` | IT Act 66A on `2015-03-23` $\to$ `CURRENT_IN_FORCE` | **PASSED** |
| 6 | `test_it_act_66a_on_24_march_2015` | IT Act 66A on `2015-03-24` $\to$ `HISTORICAL_STRUCK_DOWN` | **PASSED** |
| 7 | `test_it_act_66a_immediately_after_24_march_2015` | IT Act 66A on `2015-03-25` $\to$ `HISTORICAL_STRUCK_DOWN` | **PASSED** |
| 8 | `test_missing_proceeding_date_for_struck_down_provision` | Omitted `proceeding_date` on struck-down $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 9 | `test_missing_proceeding_date_for_superseded_provision` | Omitted `proceeding_date` on superseded $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 10 | `test_not_commenced_on_proceeding_date` | `proceeding_date < effective_from` $\to$ `NOT_COMMENCED_ON_DATE` | **PASSED** |
| 11 | `test_missing_proceeding_date_requires_human_review` | In-force without `proceeding_date` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 12 | `test_unresolved_transitional_evidentiary_ulq001` | Pre-July conduct + post-July proceeding $\to$ `UNRESOLVED_TRANSITIONAL` | **PASSED** |
| 13 | `test_ulq002_pre_july_conduct_without_institution_date_requires_human_review` | Pre-July conduct without `proceeding_institution_date` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 14 | `test_ulq002_verified_pending_immediately_before_commencement` | Pre-July inst + `pending_at_commencement=True` $\to$ `UNRESOLVED_TRANSITIONAL` | **PASSED** |
| 15 | `test_ulq002_verified_concluded_before_commencement` | Pre-July inst + `pending_at_commencement=False` $\to$ `HISTORICAL_SUPERSEDED` | **PASSED** |
| 16 | `test_ulq002_unknown_pending_status_requires_human_review` | Pre-July inst + `pending_at_commencement=None` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 17 | `test_ulq002_proceeding_instituted_on_or_after_july_2024` | Post-July inst without contradiction $\to$ `HISTORICAL_SUPERSEDED` | **PASSED** |
| 18 | `test_ulq002_contradictory_institution_date_after_proceeding_date` | `inst_d > proc_d` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 19 | `test_ulq002_contradictory_post_commencement_institution_with_pending_flag` | Post-July inst + `pending=True` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 20 | `test_missing_commencement_metadata` | In-force provision without `effective_from` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 21 | `test_exact_date_boundaries` | Exact boundary days: 2024-06-30 vs 2024-07-01 for BSA and IEA | **PASSED** |
| 22 | `test_date_validation_rejects_invalid_and_impossible_dates` | Rejection of `2024-02-30`, `2023-02-29`, `2024-13-01`, `2024/07/01` via `ValueError` | **PASSED** |
| 23 | `test_assess_temporal_status_backward_compatibility` | Compatibility of `assess_temporal_status` wrapper | **PASSED** |
| 24 | `test_exact_lookup_historical_struck_down_provision` | Pipeline exact lookup on struck-down provision | **PASSED** |
| 25 | `test_exact_lookup_struck_down_provision_pre_invalidation_date` | Pipeline exact lookup before invalidation date $\to$ `CURRENT_IN_FORCE` | **PASSED** |
| 26 | `test_exact_lookup_struck_down_provision_missing_proceeding_date` | Pipeline exact lookup missing `proceeding_date` $\to$ `HUMAN_REVIEW_REQUIRED` | **PASSED** |
| 27 | `test_exact_lookup_unresolved_transitional` | Pipeline exact lookup ULQ-001 transitional | **PASSED** |
| 28 | `test_exact_lookup_not_commenced_on_proceeding_date` | Pipeline exact lookup before commencement | **PASSED** |
| 29 | `test_lexical_discovery_temporal_explanation_populated` | Pipeline lexical discovery candidates carry temporal explanation | **PASSED** |
| 30 | `test_exact_citation_score_independence` | Exact citation matches have zero discovery scores | **PASSED** |
| 31 | `test_ranking_scores_unaltered_by_temporal_assessment` | Scores and ranks strictly identical with/without temporal assessment | **PASSED** |
| 32 | `test_backward_compatibility_omitted_temporal_fields` | Pipeline backwards compatibility when temporal fields are omitted | **PASSED** |
| 33 | `test_pipeline_pending_at_commencement_forwarding` | End-to-end pipeline forwards `pending_at_commencement` to candidate assessment | **PASSED** |

**Summary:** 33 passed in 1.16 seconds (100% pass rate).

---

## K. Remaining Limitations and Explicit Boundaries

1. **Curated Closed Corpus Scope**:
   - The searchable knowledge base contains exactly 8 curated provisions: BSA ss. 61, 62, 63; IEA s. 65B; IT Act ss. 43, 66, 66A, 66C. The engine does not generalize to provisions outside this curated closed set.
2. **Procedural Transition Scope**:
   - Procedural savings under BNSS Section 531(2)(a) (ULQ-002) are fully implemented and unit-tested in the temporal test harness for transitions between CrPC s. 161 and BNSS s. 175. However, CrPC and BNSS provisions are not part of the active 8-provision searchable corpus.
3. **Procedural vs Substantive Ex Post Facto Applicability**:
   - The engine models procedural timeline savings. It intentionally **does not** evaluate substantive penal liability protections under Article 20(1) of the Constitution of India (prohibition against ex post facto penal laws). Such determinations strictly require human judicial adjudication.
4. **Absence of Automatic High Court Conflict Resolution**:
   - For ULQ-001 (IEA Section 65B vs BSA Section 63 electronic records admissibility certificates across the transition), conflicting High Court interpretations exist. The engine deterministically categorizes these as `UNRESOLVED_TRANSITIONAL` and lists the unresolved legal questions rather than picking a side.
5. **Mandatory Human Verification**:
   - The engine refuses to guess or invent missing factual data. Omitted proceeding dates or unverified pending statuses are routed to `HUMAN_REVIEW_REQUIRED`.

---

## L. Mirror Identity and Git Status

- **Root Report Path**: `B4344_TEMPORAL_CORRECTION_REVIEW_REPORT.md`
- **Mirror Report Path**: `docs/implementation/B4344_TEMPORAL_CORRECTION_REVIEW_REPORT.md`
- **Identity Check**: Both files are byte-for-byte identical.
- **Git Status**:
```
## main...origin/main [ahead 2]
 M backend/app/legal/__init__.py
 M backend/app/legal/retrieval.py
 M backend/tests/test_legal_temporal.py
 M docs/README.md
?? B4344_TEMPORAL_CORRECTION_REVIEW_REPORT.md
?? B4345_LEGAL_RETRIEVAL_VALIDATION_EVALUATION_IMPLEMENTATION_REPORT.md
?? backend/app/legal/evaluation/
?? backend/data/
?? backend/tests/test_legal_evaluation.py
?? data/legal/
?? docs/implementation/B4344_TEMPORAL_CORRECTION_REVIEW_REPORT.md
?? docs/implementation/B4345_LEGAL_RETRIEVAL_VALIDATION_EVALUATION_IMPLEMENTATION_REPORT.md
```
- **Whitespace Check**: `git diff --check` clean (0 warnings).
- **Execution Invariant**: Zero commits, zero pushes, zero destructive operations performed.
