import { apiClient, resolveApiMode, buildUrl } from "./apiClient.ts";
import type {
  BsaCertificateDraft,
  GenerateCertificateDraftParams,
  GenerateReportRequest,
  ReportListResponse,
  ReportRecord,
} from "../types/report.ts";

export interface ReportsServiceOptions {
  apiMode?: boolean;
  signal?: AbortSignal;
}

export async function generateReport(
  caseId: string,
  req: GenerateReportRequest,
  options?: ReportsServiceOptions
): Promise<ReportRecord> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.post<ReportRecord>(
      `/api/cases/${encodeURIComponent(caseId)}/reports/generate`,
      req,
      undefined,
      options?.signal
    );
  }

  // Fixture Mode: return a client-side placeholder without mock fabrication
  return {
    reportId: `RPT_FIXTURE_${Date.now()}`,
    caseId,
    investigationId: req.investigationId || null,
    reportPath: `data/cases/${caseId}/reports/fixture.${req.format.toLowerCase()}`,
    contentHash: "FIXTURE_MODE_CONTENT_HASH",
    auditHeadHash: "FIXTURE_MODE_AUDIT_HEAD_HASH",
    signatureKeyId: null,
    signedHash: null,
    reproducibilityJson: { note: "Generated in fixture offline mode." },
    createdAt: new Date().toISOString(),
  };
}

export async function listReports(
  caseId: string,
  options?: ReportsServiceOptions
): Promise<ReportListResponse> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    if (!caseId) {
      return { items: [], total: 0 };
    }
    return await apiClient.get<ReportListResponse>(
      `/api/cases/${encodeURIComponent(caseId)}/reports`,
      undefined,
      options?.signal
    );
  }

  return { items: [], total: 0 };
}

export async function getReportMetadata(
  caseId: string,
  reportId: string,
  options?: ReportsServiceOptions
): Promise<ReportRecord> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.get<ReportRecord>(
      `/api/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}`,
      undefined,
      options?.signal
    );
  }

  throw new Error("Report inspection requires live API mode.");
}

export async function getReportContent(
  caseId: string,
  reportId: string,
  options?: ReportsServiceOptions
): Promise<string> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    return await apiClient.get<string>(
      `/api/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}/content`,
      undefined,
      options?.signal
    );
  }

  return "Fixture mode: report content not available without live backend.";
}

export async function generateCertificateDraft(
  caseId: string,
  params?: GenerateCertificateDraftParams,
  options?: ReportsServiceOptions
): Promise<BsaCertificateDraft> {
  const activeApiMode = resolveApiMode(options?.apiMode);
  if (activeApiMode) {
    const query: Record<string, string> = {};
    if (params?.custodianName?.trim()) query.custodian_name = params.custodianName.trim();
    if (params?.expertName?.trim()) query.expert_name = params.expertName.trim();
    if (params?.deviceParticulars?.trim()) query.device_particulars = params.deviceParticulars.trim();
    return await apiClient.post<BsaCertificateDraft>(
      `/api/cases/${encodeURIComponent(caseId)}/reports/certificate-draft`,
      undefined,
      { params: query, signal: options?.signal }
    );
  }

  throw new Error("BSA Section 63 certificate draft generation requires live API mode.");
}

export function getReportDownloadUrl(caseId: string, reportId: string): string {
  return buildUrl(
    `/api/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}/download`
  );
}
