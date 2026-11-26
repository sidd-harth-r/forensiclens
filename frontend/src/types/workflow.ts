export type WorkflowStage =
  | "CASE_CREATION"
  | "EVIDENCE_INGESTION"
  | "RECORD_EXTRACTION"
  | "EVENT_PARSING"
  | "TIMELINE_READY"
  | "RETRIEVAL_INDEXING"
  | "CLAIM_EXTRACTION"
  | "DETERMINISTIC_VERIFICATION"
  | "LEGAL_CONTEXT"
  | "REPORT_READY";

export type StageStatus = "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "SKIPPED";
export type WorkflowStatus = "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";

export interface StageState {
  stage: WorkflowStage;
  displayName: string;
  status: StageStatus;
  startedAt?: string | null;
  completedAt?: string | null;
  durationMs?: number | null;
  metrics: Record<string, any>;
  errorMessage?: string | null;
}

export interface WorkflowRun {
  workflowId: string;
  caseId: string;
  caseName: string;
  leadInvestigator: string;
  status: WorkflowStatus;
  currentStage?: WorkflowStage | null;
  stages: StageState[];
  evidenceId?: string | null;
  originalFilename?: string | null;
  investigationQuery?: string | null;
  createdAt: string;
  updatedAt: string;
  completedAt?: string | null;
  totalDurationMs?: number | null;
  errorSummary?: string | null;
}

export interface StartWorkflowResponse {
  workflowId: string;
  caseId: string;
  caseName: string;
  status: WorkflowStatus;
  message: string;
}

export interface WorkflowStatusResponse {
  workflow: WorkflowRun;
  isFinished: boolean;
  progressPercent: number;
}
