"""
Investigation Intelligence API Router (FR-14, FR-16, FR-25, FR-26, FR-35).

Exposes case-scoped endpoints for:
- Entity extraction and graph lookup
- Cross-source correlation and heuristic alias resolution
- Temporal sequence pattern detection
- Clock skew, log gap, and file integrity anomaly analysis
- Offline IP/GeoIP/ASN enrichment
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_case_connection, require_api_auth
from app.correlation.enrichment import enrich_case_ips, enrich_ip
from app.correlation.entities import (
    correlate_cross_source_events,
    extract_and_persist_entities,
    list_case_entities,
)
from app.correlation.integrity import analyze_case_integrity, list_case_integrity_findings
from app.correlation.patterns import (
    PRESET_DEFINITIONS,
    PatternDetectRequest,
    detect_temporal_patterns,
)

router = APIRouter(
    prefix="/api/cases/{case_id}",
    tags=["Investigation Intelligence"],
    dependencies=[Depends(require_api_auth)],
)


@router.post("/entities/extract")
def run_entity_extraction(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Extract forensic entities from normalized events and persist them to `entities` and `event_entities`."""
    return extract_and_persist_entities(conn, case_id)


@router.get("/entities")
def get_case_entities(
    case_id: str,
    entity_type: Optional[str] = Query(default=None, description="Filter by USER | IP | HOST | PROCESS | COMMAND | RESOURCE"),
    auto_extract: bool = Query(default=True, description="Automatically extract entities if table is empty"),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """List extracted forensic entities for a case."""
    if not isinstance(entity_type, str):
        entity_type = None
    if not isinstance(auto_extract, bool):
        auto_extract = True
    items = list_case_entities(conn, case_id, entity_type=entity_type)
    if not items and auto_extract:
        extract_and_persist_entities(conn, case_id)
        items = list_case_entities(conn, case_id, entity_type=entity_type)
    return {"caseId": case_id, "total": len(items), "items": items}


@router.get("/correlate")
def get_cross_source_correlation(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Run deterministic cross-source correlation and conservative alias cluster detection."""
    return correlate_cross_source_events(conn, case_id)


@router.get("/patterns/presets")
def get_pattern_presets(case_id: str) -> dict[str, Any]:
    """List supported built-in temporal forensic sequence presets."""
    return {
        "caseId": case_id,
        "presets": [
            {
                "name": name,
                "description": defn["description"],
                "defaultWithinSeconds": defn["default_within_seconds"],
                "defaultEqualityFields": defn["default_equality"],
            }
            for name, defn in PRESET_DEFINITIONS.items()
        ],
    }


@router.post("/patterns/detect")
def run_pattern_detection(
    case_id: str,
    payload: PatternDetectRequest,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Detect preset or custom multi-step temporal patterns in persisted events."""
    try:
        return detect_temporal_patterns(conn, case_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/integrity/analyze")
def run_integrity_analysis(
    case_id: str,
    gap_threshold_seconds: float = Query(default=3600.0, gt=0.0),
    skew_threshold_seconds: float = Query(default=60.0, gt=0.0),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Analyze log gaps, time reversals, sequence gaps, truncation, and inter-source clock skew."""
    if not isinstance(gap_threshold_seconds, (int, float)):
        gap_threshold_seconds = 3600.0
    if not isinstance(skew_threshold_seconds, (int, float)):
        skew_threshold_seconds = 60.0
    return analyze_case_integrity(
        conn,
        case_id,
        gap_threshold_seconds=float(gap_threshold_seconds),
        skew_threshold_seconds=float(skew_threshold_seconds),
        persist=True,
    )


@router.get("/integrity")
def get_integrity_findings(
    case_id: str,
    auto_analyze: bool = Query(default=True),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """List persisted integrity findings for a case."""
    if not isinstance(auto_analyze, bool):
        auto_analyze = True
    findings = list_case_integrity_findings(conn, case_id)
    if not findings and auto_analyze:
        res = analyze_case_integrity(conn, case_id, persist=True)
        findings = res["findings"]
    return {"caseId": case_id, "total": len(findings), "items": findings}


@router.get("/enrichment/ips")
def get_case_ip_enrichments(
    case_id: str,
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> dict[str, Any]:
    """Offline IP classification and optional local GeoIP/ASN enrichment for all case source IPs."""
    items = enrich_case_ips(conn, case_id)
    return {"caseId": case_id, "total": len(items), "items": items}


@router.get("/enrichment/ip/{ip_address}")
def get_single_ip_enrichment(case_id: str, ip_address: str) -> dict[str, Any]:
    """Offline single-IP classification and optional local GeoIP/ASN enrichment."""
    return {"caseId": case_id, **enrich_ip(ip_address)}
