"""
Behaviour Mapping API Router (FR-19, FR-20).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_case_connection, require_api_auth
from app.behaviour.mapper import ATTACK_DATASET_VERSION, list_case_behaviours, map_case_behaviours

router = APIRouter(
    prefix="/api/cases/{case_id}/behaviours",
    tags=["Behaviour Mapping"],
    dependencies=[Depends(require_api_auth)],
)


@router.post("/map")
def trigger_behaviour_mapping(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Deterministically map case events onto MITRE ATT&CK techniques and persist results."""
    return map_case_behaviours(conn, case_id, persist=True)


@router.get("")
def get_case_behaviours(
    case_id: str,
    auto_map: bool = Query(default=True),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """List persisted ATT&CK behaviour mappings for a case."""
    if not isinstance(auto_map, bool):
        auto_map = True
    items = list_case_behaviours(conn, case_id)
    if not items and auto_map:
        res = map_case_behaviours(conn, case_id, persist=True)
        return res
    return {
        "caseId": case_id,
        "datasetVersion": ATTACK_DATASET_VERSION,
        "total": len(items),
        "items": items,
    }
