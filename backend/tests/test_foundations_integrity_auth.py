"""
Focused tests for Phase 1 Foundations (FR-01, FR-02, FR-03, Cross-Cutting Auth).

Covers:
- On-demand evidence cryptographic re-verification (VERIFIED, MISMATCH, MISSING)
- Integrity mismatch persistence into integrity_findings
- Upload size limit enforcement
- Local API token authentication & fail-closed production mode across case endpoints
- Case isolation on verify endpoint
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence
from main import app


@pytest.fixture
def foundation_env(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("FORENSICLENS_API_TOKEN", raising=False)
    monkeypatch.delenv("REQUIRE_AUTH", raising=False)

    c1_id = "CASE-FOUND-1"
    c1_dir = cases_dir / c1_id
    conn_1 = initialize_case_db(c1_dir / "case.db", c1_id, "Foundation Test 1")
    ev = ingest_evidence(
        conn_1,
        c1_dir,
        c1_id,
        io.BytesIO(b"Jan 15 10:20:30 srv sshd[1]: Accepted password for u1 from 1.2.3.4 port 22 ssh2\n"),
        "auth.log",
        format_name="OPENSSH",
    )
    close_case_db(conn_1)

    c2_id = "CASE-FOUND-2"
    c2_dir = cases_dir / c2_id
    conn_2 = initialize_case_db(c2_dir / "case.db", c2_id, "Foundation Test 2")
    close_case_db(conn_2)

    return {
        "cases_dir": cases_dir,
        "case_1_id": c1_id,
        "case_2_id": c2_id,
        "case_1_dir": c1_dir,
        "evidence_id": ev.evidence_id,
        "storage_path": Path(ev.storage_path),
    }


def test_evidence_verify_endpoint_success_and_tamper_detection(foundation_env):
    client = TestClient(app)
    c1 = foundation_env["case_1_id"]
    ev_id = foundation_env["evidence_id"]

    # 1. Valid verification
    resp = client.post(f"/api/cases/{c1}/evidence/{ev_id}/verify")
    assert resp.status_code == 200
    data = resp.json()
    assert data["verified"] is True
    assert data["status"] == "VERIFIED"
    assert data["expectedHash"] == data["actualHash"]

    # 2. Tamper stored bytes on disk and re-verify
    foundation_env["storage_path"].write_bytes(b"TAMPERED_BYTES\n")
    resp2 = client.post(f"/api/cases/{c1}/evidence/{ev_id}/verify")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["verified"] is False
    assert data2["status"] == "MISMATCH"
    assert data2["actualHash"] != data2["expectedHash"]

    # Check integrity_findings table recorded the tampering
    conn = open_case_db(foundation_env["case_1_dir"] / "case.db")
    try:
        rows = conn.execute(
            "SELECT finding_type, severity, evidence_id FROM integrity_findings WHERE case_id = ?",
            (c1,),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["finding_type"] == "HASH_MISMATCH"
        assert rows[0]["severity"] == "CRITICAL"
        assert rows[0]["evidence_id"] == ev_id
    finally:
        close_case_db(conn)

    # 3. Missing artifact
    foundation_env["storage_path"].unlink()
    resp3 = client.post(f"/api/cases/{c1}/evidence/{ev_id}/verify")
    assert resp3.status_code == 200
    assert resp3.json()["verified"] is False
    assert resp3.json()["status"] == "MISSING"


def test_evidence_verify_cross_case_isolation(foundation_env):
    client = TestClient(app)
    resp = client.post(
        f"/api/cases/{foundation_env['case_2_id']}/evidence/{foundation_env['evidence_id']}/verify"
    )
    assert resp.status_code == 404


def test_upload_size_limit_enforced(foundation_env, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "32")
    client = TestClient(app)
    resp = client.post(
        f"/api/cases/{foundation_env['case_1_id']}/evidence",
        files={"file": ("big.log", b"x" * 100, "text/plain")},
    )
    assert resp.status_code == 400
    assert "exceeds configured limit" in resp.json()["detail"]


def test_api_token_auth_and_production_fail_closed(foundation_env, monkeypatch):
    client = TestClient(app)
    c1 = foundation_env["case_1_id"]

    # 1. Production mode with no token configured -> fail-closed 503
    monkeypatch.setenv("ENVIRONMENT", "production")
    r_no_cfg = client.get(f"/api/cases/{c1}/evidence")
    assert r_no_cfg.status_code == 503

    # 2. Production mode with token configured -> rejects missing/wrong token
    monkeypatch.setenv("FORENSICLENS_API_TOKEN", "super-secret-forensic-token")
    r_missing = client.get(f"/api/cases/{c1}/evidence")
    assert r_missing.status_code == 401

    r_wrong = client.get(
        f"/api/cases/{c1}/evidence",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert r_wrong.status_code == 403

    # Header-only X-Examiner-Id cannot bypass Bearer auth in production
    r_bypass = client.get(
        f"/api/cases/{c1}/evidence",
        headers={"X-Examiner-Id": "EXAMINER_1"},
    )
    assert r_bypass.status_code == 401

    # 3. Valid Bearer token succeeds
    r_ok = client.get(
        f"/api/cases/{c1}/evidence",
        headers={"Authorization": "Bearer super-secret-forensic-token"},
    )
    assert r_ok.status_code == 200

    # 4. Health endpoint exposes offline/auth readiness
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["authRequired"] is True
    assert h.json()["offlineMode"] is True
