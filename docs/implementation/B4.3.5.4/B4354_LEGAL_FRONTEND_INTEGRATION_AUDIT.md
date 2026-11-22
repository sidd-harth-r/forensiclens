# ForensicLens B4.3.5.4 — Phase 1R: Legal Frontend Integration Audit & Source-Level Contract Reconciliation

**Milestone:** B4.3.5.4 (Legal Frontend Integration — Phase 1R: Contract Reconciliation)
**Deliverable:** `B4354_LEGAL_FRONTEND_INTEGRATION_AUDIT.md`
**Dependencies:** Backend Legal APIs (B4.3.5.1, B4.3.5.2, B4.3.5.3), Frontend Architecture (`frontend/src/`)
**Status:** Source-Level Contract Audit Complete (Read-Only; Zero Application Code Changes)
**Date:** 2026-11-23

---

## 1. Executive Summary & Reconciliation Objectives

During Phase 1 of milestone B4.3.5.4, an initial frontend audit was completed. To eliminate discrepancies with the previously approved B4.3.5.1–B4.3.5.3 backend implementations, this Phase 1R audit performs a rigorous, source-level inspection of the FastAPI route registrations, Pydantic schemas, dependency injectors, and test suites.

### Key Corrections Established in Phase 1R:
1. **Total Legal Endpoints**: Exactly **12 registered legal endpoints** exist across two routers in `backend/app/api/legal.py`:
   - **5 Global Endpoints** (`router = APIRouter(prefix="/api/legal")`): Citation resolution, hybrid search, curated provisions list, provision details, and temporal assessment.
   - **7 Case-Scoped Endpoints** (`case_router = APIRouter(prefix="/api/cases/{case_id}/legal")`): Mappings list, candidate suggestion, provision mapping creation, element assessment update, evidence link creation, evidence unlinking, and mapping deletion/archival.
2. **HTTP Method Verification (PATCH vs. PUT)**:
   - Zero `PATCH` endpoints exist.
   - Element assessment updates strictly use **`PUT`** (`backend/app/api/legal.py:423`).
   - Unlinking and mapping deletion strictly use **`DELETE`** (`backend/app/api/legal.py:482`, `backend/app/api/legal.py:511`).
3. **Identifier Nomenclature in Case Routes**:
   - Routes operate on **`mapping_id`** (e.g., `CLM-588BA72FD777`), not `provision_id`.
   - Element evaluation routes operate on **`element_key`** (e.g., `BSA-65B-4-A`), not `element_id` (`evaluation_id` is an internal case-table primary key).
4. **Endpoint Path Corrections**:
   - Standalone temporal assessment is registered at **`POST /api/legal/temporal-assessment`** (`backend/app/api/legal.py:286`), *not* `/api/legal/temporal/assess`.
   - Single case provision retrieval endpoint does *not* exist; `GET /api/cases/{case_id}/legal/provisions` returns all mapped provisions with full element breakdowns and evidence counts.
5. **Examiner Identity Architecture**:
   - Authentication dependency `get_current_examiner` (`backend/app/api/deps.py:37-72`) strictly requires the **`X-Examiner-Id`** header in development/test mode. Missing header returns `HTTP 401 Unauthorized`.
   - In production mode (`ENVIRONMENT=production`), the dependency is strictly **fail-closed** and returns `HTTP 403 Forbidden` for all caller-supplied headers until an enterprise identity provider (OIDC/mTLS) is deployed.
6. **Frontend API Client Requirements**:
   - `frontend/src/services/apiClient.ts` requires:
     - `put<T>()` method for element evaluation updates.
     - `delete<T>()` method for evidence unlinking and provision mapping deletion.
     - Optional `headers?: Record<string, string>` support across all methods for passing `X-Examiner-Id`.

---

## 2. Authoritative Backend Endpoint Inventory

Every legal endpoint registered in `backend/app/api/legal.py` and included in `backend/main.py` is verified below with source paths, line numbers, models, dependencies, errors, and test coverage.

### 2.1 Global Legal Endpoints (`prefix="/api/legal"`)

```
+-------------------------------------------------------------------------------------------------------------------+
| 1. POST /api/legal/resolve                                                                                        |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:77-116                                                            |
| Service Implementation: LegalService.resolve_citation (backend/app/legal/service.py:101-163)                      |
| HTTP Method:           POST                                                                                       |
| Request Model:         CitationResolveRequest (backend/app/legal/models.py:378-393)                               |
|                        - Required: raw_query: str OR citation: str (non-empty string)                             |
| Response Model:        CitationResolveResponse (backend/app/legal/models.py:428-441)                              |
|                        - outcome: CitationResolutionOutcome ("RESOLVED" | "AMBIGUOUS" | "UNRESOLVED")             |
|                        - is_exact_match: bool, is_ambiguous: bool                                                 |
|                        - matched_alias, canonical_act, matched_section, matched_subsection                        |
|                        - ambiguity_candidates: List[str]                                                          |
|                        - resolved_provision: Optional[ResolvedProvisionMetadata]                                 |
|                        - explanation: str                                                                         |
| Auth / Dependency:     None (Depends(get_legal_service))                                                          |
| Error Responses:       - 503 Service Unavailable (legal_kb.db not found)                                          |
|                        - 500 Internal Server Error (sqlite3.DatabaseError or unexpected failure)                  |
| Status & Verification: Implemented & Tested (backend/tests/test_legal_api.py: lines 80-230)                       |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 2. POST /api/legal/search                                                                                         |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:119-176                                                           |
| Service Implementation: LegalService.search (backend/app/legal/service.py:165-245)                                 |
| HTTP Method:           POST                                                                                       |
| Request Model:         LegalRetrievalRequest (backend/app/legal/models.py:301-329)                                |
|                        - Required: raw_query: str                                                                 |
|                        - Optional: conduct_date, proceeding_date, proceeding_institution_date,                    |
|                          pending_at_commencement, proceeding_type, evidentiary_context,                           |
|                          include_historical, include_superseded, include_struck_down, limit                       |
| Response Model:        LegalRetrievalResponse (backend/app/legal/models.py:330-348)                               |
|                        - exact_citation_matches: List[ExactCitationMatchResult]                                   |
|                        - discovery_candidates: List[LegalCandidateResult]                                        |
|                        - total_candidates_found: int, unresolved_legal_questions: List[str]                       |
|                        - provenance: Dict[str, Any] (reports lexical degradation if vector index absent)          |
| Auth / Dependency:     None (Depends(get_legal_service))                                                          |
| Error Responses:       - 400 Bad Request (invalid date formats or validation errors)                             |
|                        - 503 Service Unavailable (legal_kb.db not found)                                          |
|                        - 500 Internal Server Error (sqlite3.DatabaseError, vector store operational errors)       |
| Status & Verification: Implemented & Tested (backend/tests/test_legal_api.py, test_legal_hybrid.py)                 |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 3. GET /api/legal/provisions                                                                                      |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:179-239                                                           |
| Service Implementation: LegalService.list_provisions (backend/app/legal/service.py:247-320)                       |
| HTTP Method:           GET                                                                                        |
| Query Parameters:      - act: Optional[str] (statute name or alias, e.g. "BSA", "IT Act")                         |
|                        - status: Optional[str] (IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED)                      |
|                        - classification: Optional[str]                                                            |
|                        - limit: int = 50 (1..100), offset: int = 0 (>= 0)                                         |
| Request Model:         None (Query parameters)                                                                    |
| Response Model:        LegalProvisionListResponse (backend/app/legal/models.py:464-470)                           |
|                        - total: int, limit: int, offset: int                                                      |
|                        - provisions: List[LegalProvisionSummary]                                                  |
| Auth / Dependency:     None (Depends(get_legal_service))                                                          |
| Error Responses:       - 400 Bad Request (invalid parameter values)                                               |
|                        - 503 Service Unavailable (legal_kb.db not found)                                          |
|                        - 500 Internal Server Error (sqlite3.DatabaseError)                                        |
| Status & Verification: Implemented & Tested (backend/tests/test_legal_api.py: lines 350-450)                       |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 4. GET /api/legal/provisions/{legal_id}                                                                           |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:241-283                                                           |
| Service Implementation: LegalService.get_provision_details (backend/app/legal/service.py:322-387)                  |
| HTTP Method:           GET                                                                                        |
| Path Parameter:        legal_id: str (validated via validate_identifier)                                          |
| Request Model:         None (Path parameter)                                                                      |
| Response Model:        LegalProvisionDetailResponse (backend/app/legal/models.py:472-497)                          |
|                        - legal_id, act, section, title, text, status, classification                              |
|                        - statutory_version, corpus_version, source_uri, source_hash, source_doc_id                |
|                        - source_title, source_document_sha256, superseded_by_legal_id                            |
|                        - judicial_status, judicial_invalidation_note, savings_provisions_note                      |
|                        - elements: List[LegalElementResult]                                                       |
| Auth / Dependency:     None (Depends(get_legal_service))                                                          |
| Error Responses:       - 400 Bad Request (malformed legal_id format)                                              |
|                        - 404 Not Found (provision not present in curated knowledge base)                          |
|                        - 503 Service Unavailable (legal_kb.db not found)                                          |
|                        - 500 Internal Server Error (sqlite3.DatabaseError)                                        |
| Status & Verification: Implemented & Tested (backend/tests/test_legal_api.py: lines 460-580)                       |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 5. POST /api/legal/temporal-assessment                                                                            |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:285-337                                                           |
| Service Implementation: LegalService.assess_temporal (backend/app/legal/service.py:389-425)                       |
| HTTP Method:           POST                                                                                       |
| Request Model:         TemporalAssessmentRequest (backend/app/legal/models.py:504-527)                            |
|                        - Required: legal_id: str                                                                  |
|                        - Optional: proceeding_date, conduct_date, proceeding_institution_date,                    |
|                          pending_at_commencement, proceeding_type, evidentiary_context                            |
| Response Model:        TemporalAssessmentResponse (backend/app/legal/models.py:529-542)                           |
|                        - legal_id: str                                                                            |
|                        - status: TemporalAssessmentStatus (CURRENT_IN_FORCE, NOT_COMMENCED_ON_DATE,                |
|                          HISTORICAL_SUPERSEDED, HISTORICAL_STRUCK_DOWN, UNRESOLVED_TRANSITIONAL,                  |
|                          HUMAN_REVIEW_REQUIRED)                                                                   |
|                        - explanation: str, unresolved_facts: List[str]                                            |
|                        - judicial_status: str, judicial_invalidation_note, savings_provisions_note                |
|                        - disclaimer: str (explicit non-judicial neutral notice)                                   |
| Auth / Dependency:     None (Depends(get_legal_service))                                                          |
| Error Responses:       - 400 Bad Request (invalid date or identifier)                                             |
|                        - 404 Not Found (legal_id not found in knowledge base)                                     |
|                        - 503 Service Unavailable (legal_kb.db not found)                                          |
|                        - 500 Internal Server Error (sqlite3.DatabaseError)                                        |
| Status & Verification: Implemented & Tested (backend/tests/test_legal_api.py: lines 590-720)                       |
+-------------------------------------------------------------------------------------------------------------------+
```

---

### 2.2 Case-Scoped Legal Mapping Endpoints (`prefix="/api/cases/{case_id}/legal"`)

```
+-------------------------------------------------------------------------------------------------------------------+
| 6. GET /api/cases/{case_id}/legal/provisions                                                                      |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:346-370                                                           |
| Service Implementation: CaseLegalService.get_case_legal_provisions (backend/app/legal/case_service.py:51-170)      |
| HTTP Method:           GET                                                                                        |
| Path Parameter:        case_id: str (validated via validate_identifier)                                           |
| Query Parameter:       status_filter: Optional[str] = "ALL" (ALL, IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED)     |
| Request Model:         None (Query parameters)                                                                    |
| Response Model:        CaseLegalProvisionListResponse (backend/app/legal/models.py:592-597)                        |
|                        - caseId: str                                                                              |
|                        - provisions: List[CaseLegalProvisionItem] (includes decomposed elements & evidenceCount)  |
|                        - totalCount: int                                                                          |
| Auth / Dependency:     get_case_connection (backend/app/api/deps.py:95-120; read-only case connection)             |
| Error Responses:       - 400 Bad Request (malformed case_id)                                                      |
|                        - 404 Not Found (case directory or case.db not found)                                      |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 85-93)                    |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 7. POST /api/cases/{case_id}/legal/suggest                                                                        |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:372-395                                                           |
| Service Implementation: CaseLegalService.suggest_case_legal_provisions (backend/app/legal/case_service.py:172-290) |
| HTTP Method:           POST                                                                                       |
| Path Parameter:        case_id: str (validated via validate_identifier)                                           |
| Query Parameter:       limit: int = Query(default=10, ge=1, le=50)                                                |
| Request Model:         None (Query parameters only; on-demand read-only discovery against case verified claims)   |
| Response Model:        CaseLegalSuggestionListResponse (backend/app/legal/models.py:662-666)                       |
|                        - caseId: str                                                                              |
|                        - suggestions: List[CaseLegalProvisionItem]                                                |
|                        - totalCount: int                                                                          |
| Auth / Dependency:     get_case_connection, get_legal_db_connection (read-only)                                   |
| Error Responses:       - 400 Bad Request (malformed case_id)                                                      |
|                        - 404 Not Found (case does not exist)                                                      |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 94-105)                   |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 8. POST /api/cases/{case_id}/legal/provisions                                                                     |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:397-421                                                           |
| Service Implementation: CaseLegalService.create_provision_mapping (backend/app/legal/case_service.py:292-600)      |
| HTTP Method:           POST (Status 201 Created)                                                                  |
| Path Parameter:        case_id: str                                                                               |
| Request Model:         CreateCaseLegalMappingRequest (backend/app/legal/models.py:599-630)                        |
|                        - Required: legalId: str                                                                   |
|                        - Optional: legalVersionId, relevanceScore, coverageSummary, caveatNotes, mappingSource,   |
|                          proceedingDate, proceedingType, conductDate, proceedingInstitutionDate,                  |
|                          pendingAtCommencement, transitionalFacts                                                 |
| Response Model:        CaseLegalProvisionItem (backend/app/legal/models.py:564-590)                               |
| Auth / Dependency:     current_user: str = Depends(get_current_examiner)                                          |
|                        Requires X-Examiner-Id header in dev/test; fail-closed 403 in production.                  |
| Error Responses:       - 400 Bad Request (malformed case_id, invalid dates, or reserved examiner identity)        |
|                        - 401 Unauthorized (missing or empty X-Examiner-Id header)                                 |
|                        - 403 Forbidden (header authentication disabled in production mode)                        |
|                        - 404 Not Found (case or legalId not found)                                                |
|                        - 409 Conflict (mapping already exists for this provision and version in case)             |
|                        - 500 Internal Server Error (missing canonical statutory metadata)                         |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 106-150)                  |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 9. PUT /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}                                  |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:423-450                                                           |
| Service Implementation: CaseLegalService.update_element_evaluation (backend/app/legal/case_service.py:602-716)     |
| HTTP Method:           PUT (Strictly PUT; zero PATCH routes)                                                      |
| Path Parameters:       - case_id: str                                                                             |
|                        - mapping_id: str (case mapping identifier, e.g. "CLM-XXXX")                               |
|                        - element_key: str (stable element slug, e.g. "BSA-65B-4-A" or "unauthorized_access")      |
| Request Model:         UpdateElementEvaluationRequest (backend/app/legal/models.py:631-635)                       |
|                        - Required: assessmentStatus: "SUPPORTED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE" |      |
|                                    "NOT_ASSESSED"                                                                 |
|                        - Optional: assessmentNotes: Optional[str] = ""                                            |
| Response Model:        CaseLegalElementItem (backend/app/legal/models.py:549-562)                                 |
|                        - elementId, elementKey, name, description, covered, assessmentStatus, notes,              |
|                          category, requiresHumanJudgment, ordinal, evidenceCount                                  |
| Auth / Dependency:     current_user: str = Depends(get_current_examiner) (Requires X-Examiner-Id)                 |
| Error Responses:       - 400 Bad Request (malformed IDs or invalid assessment status)                             |
|                        - 401 Unauthorized (missing X-Examiner-Id header)                                          |
|                        - 403 Forbidden (production environment)                                                   |
|                        - 404 Not Found (case, mapping_id, or element_key not found)                               |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 152-190)                  |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 10. POST /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence                       |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:452-480                                                           |
| Service Implementation: CaseLegalService.link_element_evidence (backend/app/legal/case_service.py:718-882)         |
| HTTP Method:           POST (Status 201 Created)                                                                  |
| Path Parameters:       case_id: str, mapping_id: str, element_key: str                                            |
| Request Model:         LinkElementEvidenceRequest (backend/app/legal/models.py:637-645)                           |
|                        - Required: evidenceId: str (must exist in case's evidence_files table)                    |
|                        - Optional: claimId, eventId, rawRecordId, role ("SUPPORTING" | "CONTRADICTING" |          |
|                          "CONTEXTUAL"), relevanceExplanation                                                      |
| Response Model:        CaseLegalElementEvidenceItem (backend/app/legal/models.py:647-660)                         |
|                        - linkId, caseId, evaluationId, evidenceId, claimId, eventId, rawRecordId, role,           |
|                          relevanceExplanation, createdAt, createdBy                                               |
| Auth / Dependency:     current_user: str = Depends(get_current_examiner) (Requires X-Examiner-Id)                 |
| Error Responses:       - 400 Bad Request (malformed IDs, reserved sentinel values, or case reference mismatch)   |
|                        - 401 Unauthorized (missing X-Examiner-Id header)                                          |
|                        - 403 Forbidden (production mode)                                                          |
|                        - 404 Not Found (case, mapping, element, or referenced evidence/claim/event not found)     |
|                        - 409 Conflict (duplicate evidence link)                                                   |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 192-230)                  |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 11. DELETE /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence/{link_id}           |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:482-509                                                           |
| Service Implementation: CaseLegalService.unlink_element_evidence (backend/app/legal/case_service.py:884-944)       |
| HTTP Method:           DELETE                                                                                     |
| Path Parameters:       case_id: str, mapping_id: str, element_key: str, link_id: str                              |
| Request Model:         None                                                                                       |
| Response Model:        Dict[str, Any] (returns {"unlinked": True, "linkId": link_id})                             |
| Auth / Dependency:     current_user: str = Depends(get_current_examiner) (Requires X-Examiner-Id)                 |
| Error Responses:       - 400 Bad Request (malformed identifier)                                                   |
|                        - 401 Unauthorized (missing X-Examiner-Id header)                                          |
|                        - 403 Forbidden (production mode)                                                          |
|                        - 404 Not Found (evidence link not found for element in mapping)                           |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 231-255)                  |
+-------------------------------------------------------------------------------------------------------------------+

+-------------------------------------------------------------------------------------------------------------------+
| 12. DELETE /api/cases/{case_id}/legal/provisions/{mapping_id}                                                      |
+-------------------------------------------------------------------------------------------------------------------+
| Source Location:       backend/app/api/legal.py:511-533                                                           |
| Service Implementation: CaseLegalService.delete_provision_mapping (backend/app/legal/case_service.py:946-1060)     |
| HTTP Method:           DELETE                                                                                     |
| Path Parameters:       case_id: str, mapping_id: str                                                              |
| Query Parameter:       archive_only: bool = Query(default=False)                                                  |
| Request Model:         None (Query parameter archive_only)                                                        |
| Response Model:        Dict[str, Any] (returns {"deleted": True, "mappingId": mapping_id} or                       |
|                        {"archived": True, "mappingId": mapping_id})                                               |
| Auth / Dependency:     current_user: str = Depends(get_current_examiner) (Requires X-Examiner-Id)                 |
| Error Responses:       - 400 Bad Request (malformed identifier)                                                   |
|                        - 401 Unauthorized (missing X-Examiner-Id header)                                          |
|                        - 403 Forbidden (production mode)                                                          |
|                        - 404 Not Found (case or mapping not found)                                                |
| Status & Verification: Implemented & Tested (backend/tests/test_case_legal_api.py: lines 257-285)                  |
+-------------------------------------------------------------------------------------------------------------------+
```

---

## 3. Discrepancy Breakdown & Reconciliation

The source-level reconciliation identifies the following key contract alignments:

| Item | Phase 1 Initial Report Assumption | Actual Backend Contract | Resolution & Impact |
|:---|:---|:---|:---|
| **Total Registered Endpoints** | 10 endpoints | **12 registered endpoints** | Added citation resolution (`POST /resolve`) and candidate suggestions (`POST /suggest`); removed nonexistent single case provision GET. |
| **Element Assessment HTTP Method** | Ambiguous (some notes suggested PATCH) | Strictly **`PUT`** (`backend/app/api/legal.py:423`) | `apiClient` must provide `put<T>()`. Zero PATCH implementation needed. |
| **Evidence Unlinking / Deletion Method** | Mentioned DELETE | Strictly **`DELETE`** (`backend/app/api/legal.py:482, 511`) | `apiClient` must provide `delete<T>()`. |
| **Case Mapping Route Identifier** | Used `provisionId` (e.g. `/provisions/{provisionId}`) | Strictly **`mapping_id`** (e.g. `/provisions/{mapping_id}`) | Frontend service and UI components must pass `mapping.mappingId` (`CLM-XXXX`) when modifying or deleting mappings. |
| **Element Route Identifier** | Used `elementId` (`CLE-XXXX`) | Strictly **`element_key`** (e.g. `BSA-65B-4-A`) | Frontend must pass `element.elementKey` in the URL for element evaluations and evidence links. |
| **Temporal Assessment Route** | `/api/legal/temporal/assess` | **`/api/legal/temporal-assessment`** (`legal.py:286`) | Correct URL in service layer to avoid 404. |
| **Single Provision Fetch** | Assumed `GET /api/cases/{caseId}/legal/provisions/{provisionId}` | **Does NOT exist.** `GET /api/cases/{case_id}/legal/provisions` returns all mapped provisions with full element breakdowns. Global details use `GET /api/legal/provisions/{legal_id}`. | Avoid creating unused client methods. Provision details drawer renders from the active case mapping state or global lookup. |
| **Examiner Identity** | Stated dev header supported | Strictly enforced via `get_current_examiner`: required in dev/test, **fail-closed (403)** in prod. | Frontend must inject `X-Examiner-Id` on all 5 mutation endpoints and render an informative notification if 403 is received in production. |

---

## 4. Examiner Identity Handling & Security Constraints

The examiner identity handling is implemented in `backend/app/api/deps.py:37-72`:

```python
def get_current_examiner(
    x_examiner_id: Optional[str] = Header(default=None, alias="X-Examiner-Id"),
) -> str:
    if not x_examiner_id or not x_examiner_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: Examiner identity must be provided.",
        )

    if is_production_mode():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Header-based examiner authentication is disabled in production environments. An authenticated identity provider is required.",
        )

    examiner = validate_identifier(x_examiner_id.strip(), "examiner_id")
    if examiner.lower() in ("system", "anonymous", "none"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reserved or unauthenticated identity cannot be used for human examiner operations.",
        )
    return examiner
```

### Architectural Constraints for Frontend:
1. **Development & Testing Mode (`ENVIRONMENT != "production"`)**:
   - Every mutation endpoint requires `X-Examiner-Id`.
   - The frontend will supply a helper `getExaminerId()`:
     ```typescript
     export function getExaminerId(): string {
       return localStorage.getItem("forensiclens_examiner_id") || "EXAMINER-1";
     }
     ```
   - If omitted, backend responds with `401 Unauthorized`.
   - If set to reserved words (`system`, `anonymous`, `none`), backend responds with `400 Bad Request`.
2. **Production Mode (`ENVIRONMENT == "production"`)**:
   - Backend operations are **fail-closed**: caller-supplied headers are strictly prohibited.
   - Any mutation request sending `X-Examiner-Id` receives `HTTP 403 Forbidden`.
   - Frontend must catch `HTTP 403` with detail containing `"Header-based examiner authentication is disabled in production environments"` and display an accessible, non-fatal notice informing the examiner that production authentication requires an enterprise identity provider.
3. **No Authentication Implementation in this Milestone**:
   - Per requirements, no new backend authentication system is introduced in B4.3.5.4. Frontend integrates cleanly with the existing dependency contract.

---

## 5. Reconciled API Client Requirements (`apiClient.ts`)

Inspection of `frontend/src/services/apiClient.ts` reveals:
- Current methods: `get<T>`, `post<T>`, `postFormData<T>`.
- Limitations:
  1. No `put<T>` method (blocks endpoint 9).
  2. No `delete<T>` method (blocks endpoints 11 and 12).
  3. No custom header support (`headers?: Record<string, string>`) in any method (blocks all 5 mutation endpoints requiring `X-Examiner-Id`).
  4. Query parameters are only supported in `get<T>`; `post<T>` and `delete<T>` do not accept query parameter dictionaries (required for `POST /suggest?limit=10` and `DELETE /provisions/{mapping_id}?archive_only=true`).

### Verified API Client Additions Required:
```typescript
// Extended signature across all methods:
export const apiClient = {
  async get<T>(path: string, params?: Record<string, unknown>, signal?: AbortSignal, timeoutMs = 15000, headers?: Record<string, string>): Promise<T>;
  async post<T>(path: string, body?: unknown, params?: Record<string, unknown>, signal?: AbortSignal, timeoutMs = 15000, headers?: Record<string, string>): Promise<T>;
  async put<T>(path: string, body?: unknown, params?: Record<string, unknown>, signal?: AbortSignal, timeoutMs = 15000, headers?: Record<string, string>): Promise<T>;
  async delete<T>(path: string, params?: Record<string, unknown>, signal?: AbortSignal, timeoutMs = 15000, headers?: Record<string, string>): Promise<T>;
};
```
*Note: No `PATCH` method will be added, keeping the client minimal and strictly aligned with backend capabilities.*

---

## 6. Exact TypeScript Type Definitions Matching Backend Models

The TypeScript types in `frontend/src/types/legal.ts` must exactly mirror the Pydantic schemas in `backend/app/legal/models.py`.

```typescript
// ===========================================================================
// Enumerations & Literals
// ===========================================================================

export type LegalStatus = "IN_FORCE" | "REPEALED" | "STRUCK_DOWN" | "SUPERSEDED";

export type Classification =
  | "SUBSTANTIVE"
  | "SUBSTANTIVE_CRIMINAL"
  | "CIVIL_LIABILITY"
  | "EVIDENTIARY"
  | "PROCEDURAL"
  | "REGULATORY";

export type ElementCategory =
  | "ACTUS_REUS"
  | "MENS_REA"
  | "TECHNICAL_CONDITION"
  | "PROCEDURAL"
  | "JURISDICTIONAL"
  | "EVIDENTIARY";

export type ProceedingType = "INVESTIGATION" | "TRIAL" | "INQUIRY";

export type EvidentiaryContext = "PRIMARY_DEVICE" | "EXTRACTED_IMAGE" | "SERVER_LOG";

export type TemporalAssessmentStatus =
  | "CURRENT_IN_FORCE"
  | "HISTORICAL_SUPERSEDED"
  | "HISTORICAL_STRUCK_DOWN"
  | "NOT_COMMENCED_ON_DATE"
  | "UNRESOLVED_TRANSITIONAL"
  | "HUMAN_REVIEW_REQUIRED";

export type ElementAssessmentStatus =
  | "SUPPORTED"
  | "CONTRADICTED"
  | "INSUFFICIENT_EVIDENCE"
  | "NOT_ASSESSED";

export type CitationResolutionOutcome = "RESOLVED" | "AMBIGUOUS" | "UNRESOLVED";

export type EvidenceLinkRole = "SUPPORTING" | "CONTRADICTING" | "CONTEXTUAL";

// ===========================================================================
// Global Legal Models
// ===========================================================================

export interface LegalElementResult {
  element_key: string;
  description: string;
  category: string;
  requires_human_judgment: boolean;
  is_observable: boolean;
  ordinal: number;
}

export interface LegalProvisionSummary {
  legal_id: string;
  act: string;
  section: string;
  title: string;
  status: LegalStatus;
  classification: Classification;
  effective_from?: string | null;
  effective_to?: string | null;
  statutory_version: string;
  corpus_version: string;
  elements_count: number;
  source_uri: string;
  source_hash: string;
  superseded_by_legal_id?: string | null;
}

export interface LegalProvisionListResponse {
  total: int;
  limit: int;
  offset: int;
  provisions: LegalProvisionSummary[];
}

export interface LegalProvisionDetailResponse {
  legal_id: string;
  act: string;
  section: string;
  title: string;
  text: string;
  status: LegalStatus;
  classification: Classification;
  statutory_version: string;
  corpus_version: string;
  effective_from?: string | null;
  effective_to?: string | null;
  enactment_date?: string | null;
  commencement_notification?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  source_title?: string | null;
  source_document_sha256?: string | null;
  superseded_by_legal_id?: string | null;
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  elements: LegalElementResult[];
}

export interface CitationResolveRequest {
  raw_query?: string;
  citation?: string;
}

export interface ResolvedProvisionMetadata {
  legal_id: string;
  act_name: string;
  act: string;
  section_number: string;
  section: string;
  matched_section: string;
  matched_subsection?: string | null;
  matched_alias: string;
  canonical_act: string;
  title: string;
  text: string;
  status: string;
  classification: string;
  effective_from?: string | null;
  effective_to?: string | null;
  statutory_version: string;
  corpus_version: string;
  enactment_date?: string | null;
  commencement_notification?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  source_title?: string | null;
  source_document_sha256?: string | null;
  superseded_by_legal_id?: string | null;
  elements: LegalElementResult[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
}

export interface CitationResolveResponse {
  raw_query: string;
  outcome: CitationResolutionOutcome;
  is_exact_match: boolean;
  is_ambiguous: boolean;
  matched_alias?: string | null;
  canonical_act?: string | null;
  matched_section?: string | null;
  matched_subsection?: string | null;
  ambiguity_candidates: string[];
  resolved_provision?: ResolvedProvisionMetadata | null;
  explanation: string;
}

export interface TemporalAssessmentRequest {
  legal_id: string;
  proceeding_date?: string | null;
  conduct_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
}

export interface TemporalAssessmentResponse {
  legal_id: string;
  status: TemporalAssessmentStatus;
  explanation: string;
  unresolved_facts: string[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  disclaimer: string;
}

export interface LegalRetrievalRequest {
  raw_query: string;
  conduct_date?: string | null;
  proceeding_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
  include_historical?: boolean;
  include_superseded?: boolean;
  include_struck_down?: boolean;
  limit?: number;
}

export interface LegalCandidateResult {
  legal_id: string;
  legal_version_id: string;
  act_name: string;
  section_number: string;
  heading: string;
  statutory_text: string;
  statutory_status: string;
  classification: string;
  applicable_version: string;
  effective_from?: string | null;
  effective_to?: string | null;
  temporal_assessment: TemporalAssessmentStatus;
  temporal_explanation?: string | null;
  unresolved_facts: string[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  corpus_version: string;
  superseded_by_legal_id?: string | null;
  elements: LegalElementResult[];
  retrieval_method: string;
  fused_rank?: number | null;
  rrf_score?: number | null;
  reranker_score?: number | null;
}

export interface LegalRetrievalResponse {
  raw_query: string;
  conduct_date?: string | null;
  proceeding_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
  exact_citation_matches: ResolvedProvisionMetadata[];
  discovery_candidates: LegalCandidateResult[];
  total_candidates_found: number;
  unresolved_legal_questions: string[];
  provenance: Record<string, unknown>;
}

// ===========================================================================
// Case-Specific Legal Mapping Models
// ===========================================================================

export interface CaseLegalElementItem {
  elementId: string;
  elementKey: string;
  name: string;
  description: string;
  covered: boolean;
  assessmentStatus: ElementAssessmentStatus;
  notes?: string | null;
  category: string;
  requiresHumanJudgment: boolean;
  ordinal: number;
  evidenceCount: number;
}

export interface CaseLegalProvisionItem {
  provisionId: string;
  mappingId: string;
  legalVersionId: string;
  corpusVersion: string;
  act: string;
  section: string;
  title: string;
  description: string;
  legalStatus: string;
  caseTemporalStatus?: TemporalAssessmentStatus | null;
  temporalProceedingDate?: string | null;
  temporalProceedingType?: string | null;
  temporalConductDate?: string | null;
  temporalProceedingInstitutionDate?: string | null;
  temporalPendingAtCommencement?: boolean | null;
  temporalExplanation?: string | null;
  temporalUnresolvedFacts: string[];
  relevanceScore?: number | null;
  coverageSummary: string;
  caveatNotes: string;
  lastReviewed: string;
  mappingSource: "MANUAL_EXAMINER" | "DISCOVERY_CANDIDATE";
  mappingStatus: "ACTIVE" | "ARCHIVED";
  elements: CaseLegalElementItem[];
}

export interface CaseLegalProvisionListResponse {
  caseId: string;
  provisions: CaseLegalProvisionItem[];
  totalCount: number;
}

export interface CaseLegalSuggestionListResponse {
  caseId: string;
  suggestions: CaseLegalProvisionItem[];
  totalCount: number;
}

export interface CreateCaseLegalMappingRequest {
  legalId: string;
  legalVersionId?: string | null;
  relevanceScore?: number | null;
  coverageSummary?: string;
  caveatNotes?: string;
  mappingSource?: "MANUAL_EXAMINER" | "DISCOVERY_CANDIDATE";
  proceedingDate?: string | null;
  proceedingType?: ProceedingType | null;
  conductDate?: string | null;
  proceedingInstitutionDate?: string | null;
  pendingAtCommencement?: boolean | null;
  transitionalFacts?: Record<string, unknown>;
}

export interface UpdateElementEvaluationRequest {
  assessmentStatus: ElementAssessmentStatus;
  assessmentNotes?: string;
}

export interface LinkElementEvidenceRequest {
  evidenceId: string;
  claimId?: string | null;
  eventId?: string | null;
  rawRecordId?: string | null;
  role?: EvidenceLinkRole;
  relevanceExplanation?: string;
}

export interface CaseLegalElementEvidenceItem {
  linkId: string;
  caseId: string;
  evaluationId: string;
  evidenceId: string;
  claimId?: string | null;
  eventId?: string | null;
  rawRecordId?: string | null;
  role: string;
  relevanceExplanation: string;
  createdAt: string;
  createdBy: string;
}
```

---

## 7. Phased Implementation Plan (Phase 2)

Following this source-level reconciliation, implementation will proceed through 4 strictly scoped, verifiable steps:

```mermaid
flowchart TD
    Step1["Step 1: API Client & Types\n- Add put, delete, headers & params to apiClient.ts\n- Update types/legal.ts to match backend models\n- Verify with npm run lint"]
    --> Step2["Step 2: Service Layer & Unit Tests\n- Implement 12 methods in services/legal.ts\n- Create frontend/tests/legal.test.mjs\n- Run node --test tests/*.test.mjs"]
    --> Step3["Step 3: Specialized Legal UI Components\n- Create LegalTemporalBadge & ElementAssessmentBadge\n- Create MapProvisionDialog & LinkEvidenceDialog\n- Reusable design system primitives"]
    --> Step4["Step 4: LegalPage Integration & UI\n- Connect LegalPage to useCase()\n- Replace mock fixtures with real service calls\n- Loading skeleton, error retry, and empty states\n- Zero regressions across entire test suite"]
```

---

## 8. Conclusion

All 12 backend legal API endpoints have been verified directly against backend source code. Path parameters, query parameters, request/response models, HTTP methods, and examiner authentication headers are completely reconciled. Zero application code was modified during this reconciliation.

Upon user confirmation, Phase 2 implementation can proceed with Step 1.
