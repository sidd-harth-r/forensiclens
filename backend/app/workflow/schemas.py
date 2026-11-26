"""
Investigation Workflow Schemas for ForensicLens.

Defines the stages, statuses, metrics, and models for end-to-end automated
digital forensics investigations.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class WorkflowStage(str, Enum):
    CASE_CREATION = "CASE_CREATION"
    EVIDENCE_INGESTION = "EVIDENCE_INGESTION"
    RECORD_EXTRACTION = "RECORD_EXTRACTION"
    EVENT_PARSING = "EVENT_PARSING"
    TIMELINE_READY = "TIMELINE_READY"
    RETRIEVAL_INDEXING = "RETRIEVAL_INDEXING"
    CLAIM_EXTRACTION = "CLAIM_EXTRACTION"
    DETERMINISTIC_VERIFICATION = "DETERMINISTIC_VERIFICATION"
    LEGAL_CONTEXT = "LEGAL_CONTEXT"
    REPORT_READY = "REPORT_READY"


class StageStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class WorkflowStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


STAGE_DISPLAY_NAMES: Dict[WorkflowStage, str] = {
    WorkflowStage.CASE_CREATION: "Case Initialization & Database Isolation",
    WorkflowStage.EVIDENCE_INGESTION: "Evidence Vault Ingestion & Cryptographic Hashing",
    WorkflowStage.RECORD_EXTRACTION: "Raw Record Extraction & Offset Mapping",
    WorkflowStage.EVENT_PARSING: "OpenSSH Event Normalization & FTS5 Indexing",
    WorkflowStage.TIMELINE_READY: "Chronological Timeline Reconstruction",
    WorkflowStage.RETRIEVAL_INDEXING: "Dense Semantic Vector Indexing (BGE / ChromaDB)",
    WorkflowStage.CLAIM_EXTRACTION: "Evidence-Grounded Local LLM Claim Extraction",
    WorkflowStage.DETERMINISTIC_VERIFICATION: "Deterministic Rule Verification Against Raw Records",
    WorkflowStage.LEGAL_CONTEXT: "Statutory Legal Knowledge Base Association & Chronology",
    WorkflowStage.REPORT_READY: "Verifiable Multi-Format Investigation Report Generation",
}


class StageState(BaseModel):
    stage: WorkflowStage
    displayName: str
    status: StageStatus = StageStatus.PENDING
    startedAt: Optional[str] = None
    completedAt: Optional[str] = None
    durationMs: Optional[float] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)
    errorMessage: Optional[str] = None


class WorkflowRun(BaseModel):
    workflowId: str
    caseId: str
    caseName: str
    leadInvestigator: str = "Lead Analyst"
    status: WorkflowStatus = WorkflowStatus.PENDING
    currentStage: Optional[WorkflowStage] = None
    stages: List[StageState]
    evidenceId: Optional[str] = None
    originalFilename: Optional[str] = None
    investigationQuery: Optional[str] = None
    createdAt: str
    updatedAt: str
    completedAt: Optional[str] = None
    totalDurationMs: Optional[float] = None
    errorSummary: Optional[str] = None


class StartWorkflowResponse(BaseModel):
    workflowId: str
    caseId: str
    caseName: str
    status: WorkflowStatus
    message: str


class WorkflowStatusResponse(BaseModel):
    workflow: WorkflowRun
    isFinished: bool
    progressPercent: int
