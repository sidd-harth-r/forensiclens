import { apiClient, resolveApiMode } from "./apiClient.ts";
import type { RetrievalMode } from "../types/retrieval.ts";
import type { PrivacyLevel } from "../types/investigation.ts";

export interface InvestigationServiceOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export interface RunInvestigationRequest {
  query: string;
  retrievalMode?: RetrievalMode;
  topK?: number;
  privacyLevel?: PrivacyLevel;
  asyncExecution?: boolean;
}

export interface RunInvestigationResponse {
  caseId: string;
  investigationId?: string;
  jobId?: string;
  status: string;
  [key: string]: unknown;
}

export interface InvestigationJobStatusResponse {
  caseId: string;
  investigationId: string;
  status: string;
  queryText?: string;
  privacyLevel?: string;
  errorMessage?: string | null;
  createdAt?: string;
  completedAt?: string | null;
  [key: string]: unknown;
}

/**
 * Execute or enqueue a local end-to-end investigation via POST /api/cases/{caseId}/investigate.
 */
export async function runCaseInvestigation(
  caseId: string,
  payload: RunInvestigationRequest,
  options?: InvestigationServiceOptions
): Promise<RunInvestigationResponse> {
  if (!caseId) {
    throw new Error("Case ID is required to run an investigation.");
  }
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Investigation execution is disabled in fixture mode.");
  }

  return apiClient.post<RunInvestigationResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/investigate`,
    {
      query: payload.query,
      retrievalMode: payload.retrievalMode ?? "HYBRID",
      topK: payload.topK ?? 12,
      privacyLevel: payload.privacyLevel ?? "L1",
      asyncExecution: payload.asyncExecution ?? false,
    },
    {
      signal: options?.signal,
      timeoutMs: options?.timeoutMs ?? 180_000,
    }
  );
}

/**
 * Poll SQLite-backed investigation & job status via GET /api/cases/{caseId}/investigations/{investigationId}/status.
 */
export async function getInvestigationStatus(
  caseId: string,
  investigationId: string,
  options?: InvestigationServiceOptions
): Promise<InvestigationJobStatusResponse> {
  if (!caseId || !investigationId) {
    throw new Error("Case ID and Investigation ID are required.");
  }
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Investigation status polling requires live backend API mode.");
  }

  return apiClient.get<InvestigationJobStatusResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/investigations/${encodeURIComponent(investigationId)}/status`,
    undefined,
    options?.signal
  );
}
