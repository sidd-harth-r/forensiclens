"""
ForensicLens Reports API Router (FR-22).

Exposes case-scoped endpoints for:
- POST /api/cases/{case_id}/reports/generate: Generate and persist structured report
- GET  /api/cases/{case_id}/reports: List generated reports
- GET  /api/cases/{case_id}/reports/{report_id}: Get report metadata
- GET  /api/cases/{case_id}/reports/{report_id}/download: Download report file
- GET  /api/cases/{case_id}/reports/{report_id}/content: View raw report content
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, PlainTextResponse, Response

from app.api.deps import (
    get_case_connection,
    get_readonly_case_connection,
    get_verified_case_dir,
    require_api_auth,
    validate_identifier,
)
from app.reports.certificate import generate_bsa_sec63_certificate_draft
from app.reports.schemas import (
    GenerateReportRequest,
    ReportListResponse,
    ReportRecord,
)
from app.reports.service import (
    generate_and_persist_report,
    get_case_report_by_id,
    list_case_reports,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/cases/{case_id}/reports",
    tags=["Reports"],
    dependencies=[Depends(require_api_auth)],
)


@router.post(
    "/generate",
    response_model=ReportRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist investigation report",
)
def generate_report_endpoint(
    case_id: str,
    req: GenerateReportRequest,
    case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> ReportRecord:
    """
    Generate a structured, verifiable investigation report from persisted case data.
    Saves the output file under data/cases/{case_id}/reports/ and stores an immutable
    metadata record in the SQLite reports table.
    """
    validate_identifier(case_id, "case_id")
    try:
        record, _ = generate_and_persist_report(conn, case_id, req, case_dir)
        return record
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.exception("Failed to generate report for case %s: %s", case_id, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Report generation failed: {e}",
        )


@router.get(
    "",
    response_model=ReportListResponse,
    summary="List investigation reports for case",
)
def list_reports_endpoint(
    case_id: str,
    _case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_readonly_case_connection),
) -> ReportListResponse:
    """
    Retrieve all generated investigation reports for the specified case.
    """
    validate_identifier(case_id, "case_id")
    items = list_case_reports(conn, case_id)
    return ReportListResponse(items=items, total=len(items))


@router.get(
    "/{report_id}",
    response_model=ReportRecord,
    summary="Get report metadata",
)
def get_report_metadata_endpoint(
    case_id: str,
    report_id: str,
    _case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_readonly_case_connection),
) -> ReportRecord:
    """
    Retrieve metadata and integrity hashes for a specific report.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(report_id, "report_id")

    record = get_case_report_by_id(conn, case_id, report_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found in case '{case_id}'.",
        )
    return record


@router.get(
    "/{report_id}/download",
    summary="Download report file",
)
def download_report_file_endpoint(
    case_id: str,
    report_id: str,
    case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_readonly_case_connection),
):
    """
    Download the generated report file with proper Content-Disposition header.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(report_id, "report_id")

    record = get_case_report_by_id(conn, case_id, report_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found in case '{case_id}'.",
        )

    # Resolve file path safely within case_dir/reports
    file_path = case_dir / "reports" / Path(record.report_path).name
    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report file for '{report_id}' not found on disk.",
        )

    # Determine media type
    ext = file_path.suffix.lower()
    media_type = "application/octet-stream"
    if ext == ".html":
        media_type = "text/html"
    elif ext == ".md":
        media_type = "text/markdown"
    elif ext == ".json":
        media_type = "application/json"

    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=file_path.name,
    )


@router.get(
    "/{report_id}/content",
    summary="View report content inline",
)
def view_report_content_endpoint(
    case_id: str,
    report_id: str,
    case_dir: Path = Depends(get_verified_case_dir),
    conn: sqlite3.Connection = Depends(get_readonly_case_connection),
):
    """
    Return raw text content of the report for inline rendering or preview.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(report_id, "report_id")

    record = get_case_report_by_id(conn, case_id, report_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found in case '{case_id}'.",
        )

    file_path = case_dir / "reports" / Path(record.report_path).name
    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report file for '{report_id}' not found on disk.",
        )

    content = file_path.read_text(encoding="utf-8")
    ext = file_path.suffix.lower()
    if ext == ".html":
        return Response(content=content, media_type="text/html")
    elif ext == ".json":
        return Response(content=content, media_type="application/json")
    else:
        return PlainTextResponse(content=content)


@router.get("/certificate-draft", summary="Generate BSA Section 63 draft certificate (GET)")
@router.post("/certificate-draft", summary="Generate BSA Section 63 draft certificate (POST)")
def generate_certificate_draft_endpoint(
    case_id: str,
    custodian_name: Optional[str] = Query(default=None),
    expert_name: Optional[str] = Query(default=None),
    device_particulars: Optional[str] = Query(default=None),
    conn: sqlite3.Connection = Depends(get_readonly_case_connection),
) -> dict:
    """
    Generate a clearly watermarked DRAFT BSA Section 63(4) electronic evidence
    certificate template grounded in case evidence SHA-256 digests and integrity warnings.
    """
    validate_identifier(case_id, "case_id")
    kwargs = {}
    if isinstance(custodian_name, str) and custodian_name.strip():
        kwargs["custodian_name"] = custodian_name.strip()
    if isinstance(expert_name, str) and expert_name.strip():
        kwargs["expert_name"] = expert_name.strip()
    if isinstance(device_particulars, str) and device_particulars.strip():
        kwargs["device_particulars"] = device_particulars.strip()
    return generate_bsa_sec63_certificate_draft(conn, case_id, **kwargs)
