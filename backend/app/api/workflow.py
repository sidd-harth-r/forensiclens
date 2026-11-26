"""
Investigation Workflow API Router for ForensicLens.

Provides endpoints for launching, monitoring, and retrying unified,
end-to-end digital forensic investigations.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.deps import require_api_auth, validate_identifier
from app.config import get_cases_dir
from app.workflow.orchestrator import InvestigationOrchestrator
from app.workflow.persistence import get_case_workflow, get_workflow
from app.workflow.schemas import (
    StageStatus,
    StartWorkflowResponse,
    WorkflowRun,
    WorkflowStatus,
    WorkflowStatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/workflow",
    tags=["Investigation Workflow"],
    dependencies=[Depends(require_api_auth)],
)

_orchestrator: Optional[InvestigationOrchestrator] = None


def get_workflow_orchestrator() -> InvestigationOrchestrator:
    """Dependency provider for InvestigationOrchestrator."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = InvestigationOrchestrator()
    return _orchestrator


def set_workflow_orchestrator(orch: Optional[InvestigationOrchestrator]) -> None:
    """Testing hook to inject custom orchestrator."""
    global _orchestrator
    _orchestrator = orch


@router.post(
    "/start",
    response_model=StartWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start an automated end-to-end forensic investigation from an uploaded evidence file",
)
async def start_investigation_workflow(
    file: UploadFile = File(...),
    case_name: str = Form(..., min_length=1, max_length=200),
    lead_investigator: str = Form("Lead Analyst", max_length=100),
    case_id: Optional[str] = Form(None),
    investigation_query: Optional[str] = Form(None),
    orchestrator: InvestigationOrchestrator = Depends(get_workflow_orchestrator),
) -> StartWorkflowResponse:
    """
    Accepts an uploaded evidence log, generates an isolated case, and initiates
    the 10-stage forensic workflow in the background.
    """
    if case_id:
        validate_identifier(case_id, "case_id")

    filename = file.filename or "evidence.log"
    file_bytes = await file.read()

    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded evidence file is empty (0 bytes).",
        )

    try:
        run = orchestrator.start_investigation(
            file_bytes=file_bytes,
            filename=filename,
            case_name=case_name,
            lead_investigator=lead_investigator,
            case_id=case_id,
            investigation_query=investigation_query,
        )
        return StartWorkflowResponse(
            workflowId=run.workflowId,
            caseId=run.caseId,
            caseName=run.caseName,
            status=run.status,
            message="Investigation pipeline initiated in background.",
        )
    except Exception as exc:
        logger.exception("Failed to initiate investigation workflow: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to initiate investigation workflow: {exc}",
        )


@router.get(
    "/{workflow_id}/status",
    response_model=WorkflowStatusResponse,
    summary="Poll real-time status of an ongoing investigation workflow",
)
def get_workflow_status(
    workflow_id: str,
) -> WorkflowStatusResponse:
    """
    Poll the live state, per-stage progress, timing durations, and output metrics
    of an active or completed investigation workflow.
    """
    validate_identifier(workflow_id, "workflow_id")
    cases_dir = get_cases_dir()
    run = get_workflow(workflow_id, cases_dir)

    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow '{workflow_id}' not found.",
        )

    completed_count = sum(1 for s in run.stages if s.status == StageStatus.COMPLETED)
    total_stages = len(run.stages)
    progress_percent = int((completed_count / total_stages) * 100) if total_stages > 0 else 0
    is_finished = run.status in [WorkflowStatus.COMPLETED, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED]

    return WorkflowStatusResponse(
        workflow=run,
        isFinished=is_finished,
        progressPercent=progress_percent,
    )


@router.post(
    "/{workflow_id}/retry",
    response_model=StartWorkflowResponse,
    summary="Retry a failed investigation workflow from the first failed stage",
)
def retry_failed_workflow(
    workflow_id: str,
    orchestrator: InvestigationOrchestrator = Depends(get_workflow_orchestrator),
) -> StartWorkflowResponse:
    """
    Resume an investigation that encountered a recoverable error without re-creating
    the case or re-ingesting evidence.
    """
    validate_identifier(workflow_id, "workflow_id")
    cases_dir = get_cases_dir()
    run = orchestrator.retry_investigation(workflow_id, cases_dir)

    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow '{workflow_id}' not found.",
        )

    return StartWorkflowResponse(
        workflowId=run.workflowId,
        caseId=run.caseId,
        caseName=run.caseName,
        status=run.status,
        message="Workflow execution resumed.",
    )


@router.get(
    "/cases/{case_id}",
    response_model=Optional[WorkflowRun],
    summary="Retrieve the most recent investigation workflow for a specific case",
)
def get_workflow_for_case(
    case_id: str,
) -> Optional[WorkflowRun]:
    """Retrieve the workflow state associated with a case ID."""
    validate_identifier(case_id, "case_id")
    cases_dir = get_cases_dir()
    return get_case_workflow(case_id, cases_dir)
