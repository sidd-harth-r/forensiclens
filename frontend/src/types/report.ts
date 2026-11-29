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

export interface BsaCertificateArtifact {
  evidenceId: string;
  originalFilename: string;
  sha256Hash: string;
  sizeBytes: number;
  format: string;
  totalLines: number;
  parsedLines: number;
  ingestedAtUtc: string;
}

export interface BsaCertificateIntegrityDisclosure {
  findingType: string;
  severity: string;
  evidenceId?: string | null;
  summary: string;
}

export interface BsaCertificateDraft {
  status: string;
  watermark: string;
  caseId: string;
  caseName: string;
  generatedAtUtc: string;
  draftSha256: string;
  custodianName: string;
  expertName: string;
  deviceParticulars: string;
  observedHosts: string[];
  observedSources: string[];
  artifacts: BsaCertificateArtifact[];
  integrityDisclosures: BsaCertificateIntegrityDisclosure[];
  humanAttestationRequired: boolean;
  markdown: string;
}

export interface GenerateCertificateDraftParams {
  custodianName?: string;
  expertName?: string;
  deviceParticulars?: string;
}
