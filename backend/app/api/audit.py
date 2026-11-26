"""
Audit Log Verification & Reproducibility Manifest API Router (FR-23, FR-36).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.audit.reproducibility import build_reproducibility_manifest
from app.audit.service import AuditService
from app.api.deps import get_case_connection, get_verified_case_dir, require_api_auth
from app.cases.database import get_case_db_path
from app.config import get_cases_dir

router = APIRouter(
    prefix="/api/cases/{case_id}",
    tags=["Audit & Reproducibility"],
    dependencies=[Depends(require_api_auth)],
)


@router.get("/audit")
def list_case_audit_records(
    case_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """List hash-chained audit trail records for a case."""
    if not isinstance(limit, int):
        limit = 200
    items = AuditService.list_records(conn, case_id, limit=limit)
    return {"caseId": case_id, "total": len(items), "items": items}


@router.post("/audit/verify")
def verify_case_audit_chain(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Verify full SHA-256 hash chain across all `audit_records` rows for the case."""
    return AuditService.verify_chain(conn, case_id)


@router.get("/reproducibility")
def get_case_reproducibility_manifest(
    case_id: str,
    _case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Generate full configuration, model-hash, and integrity reproducibility manifest."""
    db_path = get_case_db_path(get_cases_dir(), case_id)
    return build_reproducibility_manifest(conn, case_id, case_db_path=db_path)
