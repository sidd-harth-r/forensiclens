"""
Privacy & Pseudonymization Gateway API Router (FR-30).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_case_connection, get_verified_case_dir, require_api_auth
from app.audit.service import AuditService
from app.privacy.gateway import PrivacyGateway, get_case_privacy_config, set_case_privacy_config

router = APIRouter(
    prefix="/api/cases/{case_id}/privacy",
    tags=["Privacy Gateway"],
    dependencies=[Depends(require_api_auth)],
)


class UpdatePrivacyConfigRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    level: str = Field(..., description="Privacy tier: L0 | L1 | L2 | L3")
    confirm_l0: bool = Field(False, alias="confirmL0", description="Must be True to activate L0 unredacted mode")


class PseudonymizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=50000)


class ReidentifyRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=50000)
    authorized: bool = Field(False, description="Explicit authorization acknowledgment")


@router.get("/config")
def get_privacy_config(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    return get_case_privacy_config(conn, case_id)


@router.put("/config")
def update_privacy_config(
    case_id: str,
    payload: UpdatePrivacyConfigRequest,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    try:
        return set_case_privacy_config(conn, case_id, level=payload.level, confirm_l0=payload.confirm_l0)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/pseudonymize")
def pseudonymize_case_text(
    case_id: str,
    payload: PseudonymizeRequest,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    case_dir = get_verified_case_dir(case_id)
    cfg = get_case_privacy_config(conn, case_id)
    gw = PrivacyGateway(level=cfg["level"])
    user_rows = conn.execute(
        "SELECT DISTINCT user_value FROM events WHERE case_id = ? AND user_value IS NOT NULL",
        (case_id,),
    ).fetchall()
    host_rows = conn.execute(
        "SELECT DISTINCT host FROM events WHERE case_id = ? AND host IS NOT NULL",
        (case_id,),
    ).fetchall()
    redacted, meta = gw.pseudonymize_text(
        payload.text,
        case_id=case_id,
        case_dir=case_dir,
        known_users=[r[0] for r in user_rows],
        known_hosts=[r[0] for r in host_rows],
    )
    return {"caseId": case_id, "transformedText": redacted, **meta}


@router.post("/reidentify")
def reidentify_case_text(
    case_id: str,
    payload: ReidentifyRequest,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    case_dir = get_verified_case_dir(case_id)
    gw = PrivacyGateway(level="L1")
    try:
        restored, count = gw.reidentify_text(
            payload.text,
            case_id=case_id,
            case_dir=case_dir,
            authorized=payload.authorized,
        )
        if isinstance(conn, sqlite3.Connection):
            AuditService.record_event(
                conn,
                case_id,
                event_type="PRIVACY_REIDENTIFIED",
                actor_id="examiner",
                object_type="PRIVACY_VAULT",
                object_id=case_id,
                metadata={"replacements": count},
            )
        return {"caseId": case_id, "restoredText": restored, "replacements": count}
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
