"""
Unit and integration tests for Investigation Reporting (FR-22).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import pytest
from fastapi import HTTPException

from app.api.reports import (
    generate_report_endpoint,
    get_report_metadata_endpoint,
    list_reports_endpoint,
)
from app.cases.database import (
    close_case_db,
    initialize_case_db,
    open_case_db,
)
from app.evidence.service import ingest_evidence
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.reports.schemas import GenerateReportRequest, ReportFormat
from app.reports.service import (
    assemble_report_data,
    generate_and_persist_report,
    get_case_report_by_id,
    list_case_reports,
)


@pytest.fixture
def report_test_data(tmp_path: Path, monkeypatch):
    """Set up test case with evidence, events, and claims for report testing."""
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    c1_id = "CASE-RPT-1"
    c1_dir = cases_dir / c1_id
    c1_dir.mkdir(parents=True)
    c1_db = c1_dir / "case.db"
    conn_1 = initialize_case_db(c1_db, c1_id, "Report Test Case", created_by="Investigator R")

    # Ingest log lines
    log_content = (
        "Jan 15 10:20:30 server sshd[1234]: Failed password for invalid user hacker from 192.168.1.100 port 55432 ssh2\n"
        "Jan 15 10:21:00 server sshd[1235]: Accepted password for root from 10.0.0.1 port 55433 ssh2\n"
        "Jan 15 10:21:05 server sshd[1235]: pam_unix(sshd:session): session opened for user root by (uid=0)\n"
    ).encode("utf-8")

    ev_record = ingest_evidence(
        conn=conn_1,
        case_dir=c1_dir,
        case_id=c1_id,
        source=io.BytesIO(log_content),
        original_name="auth.log",
        format_name="OPENSSH",
    )

    parser = OpenSSHParser()
    parse_result = parser.parse(ev_record.storage_path, evidence_id=ev_record.evidence_id)
    persist_parse_result(case_id=c1_id, parse_result=parse_result, conn=conn_1)

    # Insert a verified claim into claims table
    conn_1.execute(
        """
        INSERT INTO claims (
            claim_id, case_id, claim_type, statement, status, confidence, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "CLM_TEST_001",
            c1_id,
            "UNAUTHORIZED_ACCESS",
            "Root session opened from 10.0.0.1",
            "SUPPORTED",
            1.0,
            "2026-01-15T10:25:00Z",
        ),
    )
    conn_1.commit()

    # Second isolated case
    c2_id = "CASE-RPT-2"
    c2_dir = cases_dir / c2_id
    c2_dir.mkdir(parents=True)
    c2_db = c2_dir / "case.db"
    conn_2 = initialize_case_db(c2_db, c2_id, "Isolated Case", created_by="Investigator 2")

    close_case_db(conn_1)
    close_case_db(conn_2)

    return {
        "case_1_id": c1_id,
        "case_1_dir": c1_dir,
        "case_2_id": c2_id,
        "case_2_dir": c2_dir,
    }


def test_generate_html_report(report_test_data):
    """Test generating, persisting, and rendering an HTML investigation report."""
    case_id = report_test_data["case_1_id"]
    case_dir = report_test_data["case_1_dir"]
    conn = open_case_db(case_dir / "case.db")

    req = GenerateReportRequest(
        format=ReportFormat.HTML,
        title="Test Incident Report",
        examiner_name="Lead Investigator",
    )

    record, content = generate_and_persist_report(conn, case_id, req, case_dir)

    assert record.report_id.startswith("RPT_")
    assert record.case_id == case_id
    assert record.content_hash is not None
    assert record.report_path.endswith(".html")

    # Verify file on disk
    file_path = case_dir / "reports" / Path(record.report_path).name
    assert file_path.is_file()
    saved_text = file_path.read_text(encoding="utf-8")

    assert "Test Incident Report" in saved_text
    assert "auth.log" in saved_text
    assert "CLM_TEST_001" in saved_text
    assert "Root session opened from 10.0.0.1" in saved_text
    assert "SUPPORTED" in saved_text
    assert "CASE DATABASE PRE-GENERATION SHA-256" in saved_text

    # Verify database persistence
    row = conn.execute("SELECT * FROM reports WHERE report_id = ?", (record.report_id,)).fetchone()
    assert row is not None
    assert row["content_hash"] == record.content_hash

    close_case_db(conn)


def test_generate_markdown_report(report_test_data):
    """Test generating a structured Markdown report."""
    case_id = report_test_data["case_1_id"]
    case_dir = report_test_data["case_1_dir"]
    conn = open_case_db(case_dir / "case.db")

    req = GenerateReportRequest(
        format=ReportFormat.MARKDOWN,
        title="Markdown Audit Report",
    )

    record, content = generate_and_persist_report(conn, case_id, req, case_dir)
    assert record.report_path.endswith(".md")
    assert "# Forensic Investigation Report" in content
    assert "## 2. Evidence Inventory" in content
    assert "CLM_TEST_001" in content

    close_case_db(conn)


def test_generate_json_report(report_test_data):
    """Test generating machine-readable JSON report."""
    case_id = report_test_data["case_1_id"]
    case_dir = report_test_data["case_1_dir"]
    conn = open_case_db(case_dir / "case.db")

    req = GenerateReportRequest(
        format=ReportFormat.JSON,
    )

    record, content = generate_and_persist_report(conn, case_id, req, case_dir)
    assert record.report_path.endswith(".json")

    data = json.loads(content)
    assert data["metadata"]["caseId"] == case_id
    assert data["overview"]["totalEvidenceCount"] == 1
    assert data["overview"]["totalEventsCount"] == 3
    assert len(data["claims"]) == 1

    close_case_db(conn)


def test_list_and_get_reports(report_test_data):
    """Test listing case reports and retrieving single report by ID."""
    case_id = report_test_data["case_1_id"]
    case_dir = report_test_data["case_1_dir"]
    conn = open_case_db(case_dir / "case.db")

    # Generate 2 reports
    r1, _ = generate_and_persist_report(conn, case_id, GenerateReportRequest(format=ReportFormat.HTML), case_dir)
    r2, _ = generate_and_persist_report(conn, case_id, GenerateReportRequest(format=ReportFormat.JSON), case_dir)

    reports = list_case_reports(conn, case_id)
    assert len(reports) == 2
    report_ids = [r.report_id for r in reports]
    assert r1.report_id in report_ids
    assert r2.report_id in report_ids

    # Fetch single report
    fetched = get_case_report_by_id(conn, case_id, r1.report_id)
    assert fetched is not None
    assert fetched.report_id == r1.report_id
    assert fetched.content_hash == r1.content_hash

    # Case isolation: reports from case 1 not visible in case 2
    case_2_id = report_test_data["case_2_id"]
    conn_2 = open_case_db(report_test_data["case_2_dir"] / "case.db")
    c2_reports = list_case_reports(conn_2, case_2_id)
    assert len(c2_reports) == 0

    c2_fetched = get_case_report_by_id(conn_2, case_2_id, r1.report_id)
    assert c2_fetched is None

    close_case_db(conn)
    close_case_db(conn_2)
