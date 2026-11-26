"""
Investigation, Query IR & Predicate Verification API Router (FR-13, FR-27, FR-28, FR-29).
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_case_connection, get_verified_case_dir, require_api_auth, validate_identifier
from app.cases.database import close_case_db, get_case_db_path, open_case_db
from app.config import get_cases_dir
from app.investigation.hypotheses import HypothesesRequest, generate_competing_hypotheses
from app.investigation.pipeline import run_local_investigation
from app.jobs.manager import JobManager
from app.retrieval.query_ir import QueryIR, compile_nl_to_query_ir, execute_query_ir
from app.retrieval.schemas import RetrievalMode
from app.verification.compiler import PredicateSpec, VerificationCompiler
from app.verification.persistence import get_claim_by_id

router = APIRouter(
    prefix="/api/cases/{case_id}",
    tags=["Investigation & Query IR"],
    dependencies=[Depends(require_api_auth)],
)


class QueryIRCompileRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    limit: int = Field(50, ge=1, le=200)


class InvestigateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(..., min_length=1, max_length=1000)
    retrieval_mode: RetrievalMode = Field(RetrievalMode.HYBRID, alias="retrievalMode")
    top_k: int = Field(12, alias="topK", ge=1, le=50)
    privacy_level: str = Field("L1", alias="privacyLevel")
    async_execution: bool = Field(False, alias="asyncExecution")


@router.post("/query-ir/compile")
def compile_query_ir_endpoint(case_id: str, payload: QueryIRCompileRequest) -> dict[str, Any]:
    """Compile a natural-language question into a schema-validated constrained Query IR."""
    get_verified_case_dir(case_id)
    try:
        ir = compile_nl_to_query_ir(payload.query, limit=payload.limit)
        return {"caseId": case_id, "queryIR": ir.model_dump(by_alias=True)}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/query-ir/execute")
def execute_query_ir_endpoint(
    case_id: str,
    payload: QueryIR,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Execute a schema-validated constrained Query IR safely via parameterized SQL."""
    return execute_query_ir(conn, case_id, payload)


def _bg_run_investigation(
    case_id: str,
    query: str,
    retrieval_mode: RetrievalMode,
    top_k: int,
    privacy_level: str,
    job_id: str,
    investigation_id: str,
) -> None:
    try:
        run_local_investigation(
            case_id=case_id,
            query_text=query,
            retrieval_mode=retrieval_mode,
            top_k=top_k,
            privacy_level=privacy_level,
            job_id=job_id,
            investigation_id=investigation_id,
        )
    except Exception:
        pass


@router.post("/investigate")
def investigate_case(
    case_id: str,
    payload: InvestigateRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """
    Execute or enqueue an end-to-end grounded local investigation.
    """
    get_verified_case_dir(case_id)
    cases_dir = get_cases_dir()

    if payload.async_execution:
        db_path = get_case_db_path(cases_dir, case_id)
        conn = open_case_db(db_path)
        try:
            jm = JobManager()
            ids = jm.create_investigation(
                conn,
                case_id,
                query_text=payload.query,
                privacy_level=payload.privacy_level,
                job_type="INVESTIGATION",
            )
        finally:
            close_case_db(conn)
        background_tasks.add_task(
            _bg_run_investigation,
            case_id,
            payload.query,
            payload.retrieval_mode,
            payload.top_k,
            payload.privacy_level,
            ids["jobId"],
            ids["investigationId"],
        )
        return {
            "caseId": case_id,
            "status": "QUEUED",
            **ids,
        }

    try:
        return run_local_investigation(
            case_id=case_id,
            query_text=payload.query,
            retrieval_mode=payload.retrieval_mode,
            top_k=payload.top_k,
            privacy_level=payload.privacy_level,
            cases_dir=cases_dir,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/investigations/{investigation_id}/status")
def get_investigation_job_status(
    case_id: str,
    investigation_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Poll SQLite-backed investigation & job status."""
    validate_identifier(investigation_id, "investigation_id")
    status_res = JobManager().get_investigation_status(conn, case_id, investigation_id)
    if status_res is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation '{investigation_id}' not found in case '{case_id}'.",
        )
    return status_res


@router.post("/predicates/evaluate")
def evaluate_predicate_endpoint(case_id: str, payload: PredicateSpec) -> dict[str, Any]:
    """Evaluate a typed SQL predicate (`EXISTS`, `COUNT`, `ATTRIBUTE_EQ`, `TIME_ORDER`, `SEQUENCE`) read-only."""
    get_verified_case_dir(case_id)
    try:
        return VerificationCompiler().evaluate_predicate(case_id, payload, data_dir=get_cases_dir())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/claims/{claim_id}/compile-slots")
def compile_claim_slots_endpoint(
    case_id: str,
    claim_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Compile and persist typed `claim_slots` for an existing claim."""
    validate_identifier(claim_id, "claim_id")
    claim = get_claim_by_id(case_id, claim_id, data_dir=get_cases_dir())
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Claim '{claim_id}' not found.")
    slots = VerificationCompiler().compile_claim_slots(conn, case_id, claim)
    return {"caseId": case_id, "claimId": claim_id, "slots": slots}


@router.post("/hypotheses")
def generate_hypotheses_endpoint(
    case_id: str,
    payload: Optional[HypothesesRequest] = None,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Generate ranked competing forensic hypotheses with mandatory counter-evidence (FR-39)."""
    return generate_competing_hypotheses(conn, case_id, payload)
