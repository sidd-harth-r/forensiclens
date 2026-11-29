import { apiClient, resolveApiMode } from "./apiClient.ts";

export interface IntelligenceServiceOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
}

export async function extractEntities(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Entity extraction requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/entities/extract`,
    undefined,
    { signal: options?.signal }
  );
}

export async function listEntities(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, total: 0, items: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<{ caseId: string; total: number; items: Array<Record<string, unknown>> }>(
    `/api/cases/${encodeURIComponent(caseId)}/entities`,
    { params: { auto_extract: true }, signal: options?.signal }
  );
}

export async function getCorrelations(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, clusters: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/correlate`,
    { signal: options?.signal }
  );
}

export async function getPatternPresets(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { presets: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<{ presets: Array<Record<string, unknown>> }>(
    `/api/cases/${encodeURIComponent(caseId)}/patterns/presets`,
    { signal: options?.signal }
  );
}

export async function detectPatterns(
  caseId: string,
  preset?: string,
  options?: IntelligenceServiceOptions
) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Pattern detection requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/patterns/detect`,
    preset ? { preset } : {},
    { signal: options?.signal }
  );
}

export async function getIntegrityFindings(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, total: 0, items: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<{ caseId: string; total: number; items: Array<Record<string, unknown>> }>(
    `/api/cases/${encodeURIComponent(caseId)}/integrity`,
    { params: { auto_analyze: true }, signal: options?.signal }
  );
}

export async function analyzeIntegrity(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Integrity analysis requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/integrity/analyze`,
    undefined,
    { signal: options?.signal }
  );
}

export async function getIpEnrichments(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, total: 0, items: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<{ caseId: string; total: number; items: Array<Record<string, unknown>> }>(
    `/api/cases/${encodeURIComponent(caseId)}/enrichment/ips`,
    { signal: options?.signal }
  );
}

export async function getBehaviours(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    return { caseId, datasetVersion: "offline", total: 0, items: [] as Array<Record<string, unknown>> };
  }
  return apiClient.get<{
    caseId: string;
    datasetVersion?: string;
    total: number;
    items: Array<Record<string, unknown>>;
  }>(`/api/cases/${encodeURIComponent(caseId)}/behaviours`, {
    params: { auto_map: true },
    signal: options?.signal,
  });
}

export async function mapBehaviours(caseId: string, options?: IntelligenceServiceOptions) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Behaviour mapping requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/behaviours/map`,
    undefined,
    { signal: options?.signal }
  );
}

export async function generateHypotheses(
  caseId: string,
  focusQuery?: string,
  options?: IntelligenceServiceOptions
) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Hypothesis generation requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/hypotheses`,
    focusQuery?.trim() ? { query: focusQuery.trim() } : {},
    { signal: options?.signal }
  );
}

export async function searchGraph(
  caseId: string,
  query: string,
  maxHops = 2,
  topK = 10,
  options?: IntelligenceServiceOptions
) {
  if (!resolveApiMode(options?.apiMode)) {
    throw new Error("Graph retrieval requires live backend API mode.");
  }
  return apiClient.post<Record<string, unknown>>(
    `/api/cases/${encodeURIComponent(caseId)}/retrieval/graph`,
    { query, mode: "KEYWORD_ONLY", maxHops, topK },
    { signal: options?.signal }
  );
}
