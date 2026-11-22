/**
 * ForensicLens Centralized Legal API Service Layer.
 *
 * Implements typed client functions for all 12 registered backend legal endpoints:
 * - 5 Global Knowledge Base Endpoints (/api/legal)
 * - 7 Case-Scoped Legal Mapping Endpoints (/api/cases/{case_id}/legal)
 *
 * Enforces examiner identity injection on the 5 mutation operations,
 * strict URL parameter encoding, query parameter serialization, and AbortSignal propagation.
 *
 * Reconciled against:
 * - B4354_LEGAL_FRONTEND_INTEGRATION_AUDIT.md
 * - backend/app/api/legal.py
 * - backend/app/legal/models.py
 */

import { apiClient, resolveApiMode } from "./apiClient.ts";
import { withExaminerHeaders } from "./examiner.ts";
import type {
  CaseLegalElementEvidenceItem,
  CaseLegalElementItem,
  CaseLegalProvisionItem,
  CaseLegalProvisionListResponse,
  CaseLegalSuggestionListResponse,
  CitationResolveRequest,
  CitationResolveResponse,
  CreateCaseLegalMappingRequest,
  DeleteMappingResponse,
  LegalProvision,
  LegalProvisionDetailResponse,
  LegalProvisionListResponse,
  LegalRetrievalRequest,
  LegalRetrievalResponse,
  LinkElementEvidenceRequest,
  TemporalAssessmentRequest,
  TemporalAssessmentResponse,
  UnlinkEvidenceResponse,
  UpdateElementEvaluationRequest,
} from "../types/legal.ts";

export interface LegalRequestOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
  timeoutMs?: number;
  headers?: Record<string, string>;
}

export interface LegalMutationOptions extends LegalRequestOptions {
  examinerId?: string;
}

export interface ListProvisionsParams {
  act?: string;
  status?: string;
  classification?: string;
  limit?: number;
  offset?: number;
}

// ===========================================================================
// Global Statutory Knowledge Base Endpoints (5 endpoints)
// ===========================================================================

/**
 * 1. Resolve an exact statutory citation string (e.g. 'BSA 63', 'Section 66C IT Act').
 * Endpoint: POST /api/legal/resolve (Read-Only; no examiner header)
 */
export async function resolveCitation(
  payload: CitationResolveRequest,
  options?: LegalRequestOptions
): Promise<CitationResolveResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Citation resolution is disabled in fixture mode. Statutory citation parsing requires live API mode (VITE_DATA_MODE=api)."
    );
  }

  return await apiClient.post<CitationResolveResponse>(
    "/api/legal/resolve",
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 2. Search statutory provisions using hybrid retrieval (citation, FTS5 lexical, dense semantic, reranking).
 * Endpoint: POST /api/legal/search (Read-Only; no examiner header)
 */
export async function searchLegalProvisions(
  payload: LegalRetrievalRequest,
  options?: LegalRequestOptions
): Promise<LegalRetrievalResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Legal discovery search is disabled in fixture mode. Statutory retrieval requires live API mode (VITE_DATA_MODE=api)."
    );
  }

  return await apiClient.post<LegalRetrievalResponse>(
    "/api/legal/search",
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 3. List curated statutory provisions in knowledge base with optional filters and pagination.
 * Endpoint: GET /api/legal/provisions (Read-Only; no examiner header)
 */
export async function listLegalProvisions(
  params?: ListProvisionsParams,
  options?: LegalRequestOptions
): Promise<LegalProvisionListResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    return {
      total: 0,
      limit: params?.limit ?? 50,
      offset: params?.offset ?? 0,
      provisions: [],
    };
  }

  return await apiClient.get<LegalProvisionListResponse>(
    "/api/legal/provisions",
    params as Record<string, unknown> | undefined,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 4. Retrieve canonical statutory text, decomposed elements, and cryptographic provenance for a provision.
 * Endpoint: GET /api/legal/provisions/{legal_id} (Read-Only; no examiner header)
 */
export async function getLegalProvisionDetails(
  legalId: string,
  options?: LegalRequestOptions
): Promise<LegalProvisionDetailResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Statutory provision detail lookup is disabled in fixture mode. Live API mode required."
    );
  }

  return await apiClient.get<LegalProvisionDetailResponse>(
    `/api/legal/provisions/${encodeURIComponent(legalId)}`,
    undefined,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 5. Assess statutory chronology and transitional applicability for a provision against factual dates.
 * Endpoint: POST /api/legal/temporal-assessment (Read-Only; no examiner header)
 */
export async function assessTemporalStatus(
  payload: TemporalAssessmentRequest,
  options?: LegalRequestOptions
): Promise<TemporalAssessmentResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Temporal assessment is disabled in fixture mode. Statutory chronology engine requires live API mode."
    );
  }

  return await apiClient.post<TemporalAssessmentResponse>(
    "/api/legal/temporal-assessment",
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

// ===========================================================================
// Case-Scoped Legal Mapping Endpoints (7 endpoints)
// ===========================================================================

/**
 * 6. Retrieve persisted legal provisions, relevance scores, and element evaluations for a case.
 * Endpoint: GET /api/cases/{case_id}/legal/provisions (Read-Only; no examiner header)
 */
export async function getCaseLegalProvisions(
  caseId: string,
  statusFilter = "ALL",
  options?: LegalRequestOptions
): Promise<CaseLegalProvisionListResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    return {
      caseId,
      provisions: [],
      totalCount: 0,
    };
  }

  const queryParams: Record<string, unknown> = {};
  if (statusFilter && statusFilter.toUpperCase() !== "ALL") {
    queryParams.status_filter = statusFilter.toUpperCase();
  }

  return await apiClient.get<CaseLegalProvisionListResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions`,
    queryParams,
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 7. On-demand statutory candidate suggestions based on case verified claims.
 * Endpoint: POST /api/cases/{case_id}/legal/suggest (Read-Only discovery; no examiner header)
 */
export async function suggestCaseLegalProvisions(
  caseId: string,
  limit = 10,
  options?: LegalRequestOptions
): Promise<CaseLegalSuggestionListResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    return {
      caseId,
      suggestions: [],
      totalCount: 0,
    };
  }

  return await apiClient.post<CaseLegalSuggestionListResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/suggest`,
    undefined,
    { limit },
    options?.signal,
    options?.timeoutMs,
    options?.headers
  );
}

/**
 * 8. Map a statutory provision to a case with frozen snapshot and temporal assessment.
 * Endpoint: POST /api/cases/{case_id}/legal/provisions (MUTATION; requires X-Examiner-Id)
 */
export async function createCaseProvisionMapping(
  caseId: string,
  payload: CreateCaseLegalMappingRequest,
  options?: LegalMutationOptions
): Promise<CaseLegalProvisionItem> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Provision mapping is disabled in fixture mode. Case mutations require live API mode (VITE_DATA_MODE=api)."
    );
  }

  const headers = withExaminerHeaders(options?.headers, options?.examinerId);

  return await apiClient.post<CaseLegalProvisionItem>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions`,
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    headers
  );
}

/**
 * 9. Update human examiner assessment status of a statutory element.
 * Endpoint: PUT /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key} (MUTATION; requires X-Examiner-Id)
 */
export async function updateElementEvaluation(
  caseId: string,
  mappingId: string,
  elementKey: string,
  payload: UpdateElementEvaluationRequest,
  options?: LegalMutationOptions
): Promise<CaseLegalElementItem> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Element evaluation update is disabled in fixture mode. Case mutations require live API mode (VITE_DATA_MODE=api)."
    );
  }

  const headers = withExaminerHeaders(options?.headers, options?.examinerId);

  return await apiClient.put<CaseLegalElementItem>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions/${encodeURIComponent(mappingId)}/elements/${encodeURIComponent(elementKey)}`,
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    headers
  );
}

/**
 * 10. Ground a statutory element in case evidence, claims, events, or raw records.
 * Endpoint: POST /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence (MUTATION; requires X-Examiner-Id)
 */
export async function linkElementEvidence(
  caseId: string,
  mappingId: string,
  elementKey: string,
  payload: LinkElementEvidenceRequest,
  options?: LegalMutationOptions
): Promise<CaseLegalElementEvidenceItem> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Evidence linking is disabled in fixture mode. Case mutations require live API mode (VITE_DATA_MODE=api)."
    );
  }

  const headers = withExaminerHeaders(options?.headers, options?.examinerId);

  return await apiClient.post<CaseLegalElementEvidenceItem>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions/${encodeURIComponent(mappingId)}/elements/${encodeURIComponent(elementKey)}/evidence`,
    payload,
    undefined,
    options?.signal,
    options?.timeoutMs,
    headers
  );
}

/**
 * 11. Remove an evidence grounding link with audit trail.
 * Endpoint: DELETE /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence/{link_id} (MUTATION; requires X-Examiner-Id)
 */
export async function unlinkElementEvidence(
  caseId: string,
  mappingId: string,
  elementKey: string,
  linkId: string,
  options?: LegalMutationOptions
): Promise<UnlinkEvidenceResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Evidence unlinking is disabled in fixture mode. Case mutations require live API mode (VITE_DATA_MODE=api)."
    );
  }

  const headers = withExaminerHeaders(options?.headers, options?.examinerId);

  return await apiClient.delete<UnlinkEvidenceResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions/${encodeURIComponent(mappingId)}/elements/${encodeURIComponent(elementKey)}/evidence/${encodeURIComponent(linkId)}`,
    undefined,
    options?.signal,
    options?.timeoutMs,
    headers
  );
}

/**
 * 12. Delete or soft-archive a statutory provision mapping from a case with audit history retention.
 * Endpoint: DELETE /api/cases/{case_id}/legal/provisions/{mapping_id} (MUTATION; requires X-Examiner-Id)
 */
export async function deleteCaseProvisionMapping(
  caseId: string,
  mappingId: string,
  archiveOnly = false,
  options?: LegalMutationOptions
): Promise<DeleteMappingResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (!activeApiMode) {
    throw new Error(
      "Provision mapping deletion is disabled in fixture mode. Case mutations require live API mode (VITE_DATA_MODE=api)."
    );
  }

  const headers = withExaminerHeaders(options?.headers, options?.examinerId);

  return await apiClient.delete<DeleteMappingResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/legal/provisions/${encodeURIComponent(mappingId)}`,
    { archive_only: archiveOnly },
    options?.signal,
    options?.timeoutMs,
    headers
  );
}

// ===========================================================================
// Backward-Compatibility Fixture Exports
// ===========================================================================

/**
 * Legacy prototype function returning provision array for backward compatibility.
 */
export async function getLegalProvisions(): Promise<LegalProvision[]> {
  return Promise.resolve([]);
}

/**
 * Legacy prototype function finding provision by ID.
 */
export async function getLegalProvisionById(
  _provisionId: string
): Promise<LegalProvision | null> {
  return Promise.resolve(null);
}
