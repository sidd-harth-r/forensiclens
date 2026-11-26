import { apiClient, resolveApiMode } from "./apiClient.ts";
import type { AuditChainVerification, AuditListResponse } from "../types/audit.ts";

export interface AuditServiceOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export async function getAuditRecords(
  caseId: string,
  limit = 200,
  options?: AuditServiceOptions
): Promise<AuditListResponse> {
  if (!caseId) {
    return { caseId: "", total: 0, items: [] };
  }
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, total: 0, items: [] };
  }

  return apiClient.get<AuditListResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/audit`,
    { limit },
    options?.signal
  );
}

export async function verifyAuditChain(
  caseId: string,
  options?: AuditServiceOptions
): Promise<AuditChainVerification> {
  if (!caseId) {
    throw new Error("Case ID is required to verify the audit hash chain.");
  }
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Audit chain verification requires live backend API mode.");
  }

  return apiClient.post<AuditChainVerification>(
    `/api/cases/${encodeURIComponent(caseId)}/audit/verify`,
    undefined,
    { signal: options?.signal, timeoutMs: options?.timeoutMs }
  );
}
