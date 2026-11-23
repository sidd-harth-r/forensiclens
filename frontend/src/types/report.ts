export type ReportFormat = "HTML" | "MARKDOWN" | "JSON";

export interface ReportRecord {
  reportId: string;
  caseId: string;
  investigationId?: string | null;
  reportPath: string;
  contentHash: string;
  auditHeadHash: string;
  signatureKeyId?: string | null;
  signedHash?: string | null;
  reproducibilityJson: Record<string, unknown>;
  createdAt: string;
}

export interface GenerateReportRequest {
  format: ReportFormat;
  title?: string;
  investigationId?: string;
  examinerName?: string;
}

export interface ReportListResponse {
  items: ReportRecord[];
  total: number;
}
