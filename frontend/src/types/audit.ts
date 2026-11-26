export interface AuditRecord {
  auditId: string;
  caseId: string;
  sequenceNo: number;
  eventType: string;
  actorId: string;
  objectType: string | null;
  objectId: string | null;
  recordHash: string;
  prevHash: string | null;
  createdAt: string;
  metadata?: Record<string, unknown>;
  metadataJson?: string;
}

export interface AuditListResponse {
  caseId: string;
  total: number;
  items: AuditRecord[];
}

export interface AuditAnomaly {
  auditId?: string;
  sequenceNo?: number;
  issue: string;
  [key: string]: unknown;
}

export interface AuditChainVerification {
  caseId: string;
  valid: boolean;
  recordCount: number;
  headHash: string;
  anomalies: AuditAnomaly[];
}

export interface AuditChainIntegrity {
  caseId: string;
  totalRecords: number;
  chainValid: boolean;
  genesisHash: string;
  headHash: string;
  verifiedAt: string;
}
