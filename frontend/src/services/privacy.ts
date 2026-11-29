import { apiClient, resolveApiMode } from "./apiClient.ts";

export type PrivacyLevel = "L0" | "L1" | "L2" | "L3";

export interface PrivacyConfig {
  caseId: string;
  level: PrivacyLevel;
  description: string;
}

export interface PseudonymizeResponse {
  caseId: string;
  level: PrivacyLevel;
  transformedText: string;
  redactionsApplied: number;
  vaultTokensIssued: number;
}

export interface ReidentifyResponse {
  caseId: string;
  restoredText: string;
  replacements: number;
  examinerId: string;
}

export interface PrivacyServiceOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
}

export async function getPrivacyConfig(
  caseId: string,
  options?: PrivacyServiceOptions
): Promise<PrivacyConfig> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.get<PrivacyConfig>(
      `/api/cases/${encodeURIComponent(caseId)}/privacy/config`,
      { signal: options?.signal }
    );
  }

  return {
    caseId,
    level: "L2",
    description: "Deterministic pseudonymization (fixture preview).",
  };
}

export async function updatePrivacyConfig(
  caseId: string,
  level: PrivacyLevel,
  confirmL0 = false,
  options?: PrivacyServiceOptions
): Promise<PrivacyConfig> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.put<PrivacyConfig>(
      `/api/cases/${encodeURIComponent(caseId)}/privacy/config`,
      { level, confirmL0 },
      { signal: options?.signal }
    );
  }

  if (level === "L0" && !confirmL0) {
    throw new Error("L0 unredacted mode requires explicit confirmation.");
  }
  return {
    caseId,
    level,
    description: `Privacy level updated to ${level} (fixture preview).`,
  };
}

export async function pseudonymizeText(
  caseId: string,
  text: string,
  options?: PrivacyServiceOptions
): Promise<PseudonymizeResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.post<PseudonymizeResponse>(
      `/api/cases/${encodeURIComponent(caseId)}/privacy/pseudonymize`,
      { text },
      { signal: options?.signal }
    );
  }

  return {
    caseId,
    level: "L2",
    transformedText: text,
    redactionsApplied: 0,
    vaultTokensIssued: 0,
  };
}

export async function reidentifyText(
  caseId: string,
  text: string,
  examinerToken: string,
  options?: PrivacyServiceOptions
): Promise<ReidentifyResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.post<ReidentifyResponse>(
      `/api/cases/${encodeURIComponent(caseId)}/privacy/reidentify`,
      { text },
      {
        signal: options?.signal,
        headers: {
          "X-Examiner-Token": examinerToken,
        },
      }
    );
  }

  throw new Error("Re-identification requires live backend verification.");
}
