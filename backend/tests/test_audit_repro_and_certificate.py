"""
Tests for Milestones 10 & 11 (FR-22, FR-23, FR-36, FR-37):
- Hash-chained immutable audit records & tamper detection (modify, delete, reorder)
- Deterministic reproducibility manifest & repeat-run comparison
- BSA Section 63(4) draft certificate generation & watermark enforcement
- Enhanced investigation reports with entities, behaviours, integrity & audit head
"""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from pathlib import Path

from app.api.audit import list_case_audit_records, verify_case_audit_chain
from app.audit.reproducibility import build_reproducibility_manifest, compare_reproducibility_manifests
from app.audit.service import AuditService
from app.behaviour.mapper import map_case_behaviours
from app.cases.database import close_case_db, initialize_case_db
from app.correlation.entities import extract_and_persist_entities
from app.correlation.integrity import analyze_case_integrity
from app.evidence.service import ingest_evidence
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.reports.certificate import DRAFT_WATERMARK, generate_bsa_sec63_certificate_draft
from app.reports.schemas import GenerateReportRequest, ReportFormat
from app.reports.service import generate_and_persist_report


def test_audit_hash_chain_verification_and_tamper_detection(tmp_path: Path):
    case_id = "CASE-AUD-01"
    case_dir = tmp_path / case_id
    case_dir.mkdir(parents=True)
    conn = initialize_case_db(case_dir / "case.db", case_id, "Audit Case")

    try:
        AuditService.record_event(conn, case_id, event_type="CASE_CREATED", actor_id="examiner", object_type="CASE", object_id=case_id)
        AuditService.record_event(conn, case_id, event_type="EVIDENCE_INGESTED", actor_id="examiner", object_type="EVIDENCE", object_id="EV_1", metadata={"sha256": "abc"})
        AuditService.record_event(conn, case_id, event_type="CLAIMS_VERIFIED", actor_id="system", object_type="CLAIM", object_id="CLM_1", metadata={"status": "SUPPORTED"})

        check = verify_case_audit_chain(case_id=case_id, conn=conn)
        assert check["valid"] is True
        assert check["recordCount"] == 3
        listed = list_case_audit_records(case_id=case_id, conn=conn)
        assert [r["sequenceNo"] for r in listed["items"]] == [1, 2, 3]

        # 1. Tamper metadata_json on record #2 -> detected as RECORD_HASH_TAMPER_DETECTED
        with conn:
            conn.execute(
                "UPDATE audit_records SET metadata_json = '{\"sha256\":\"tampered\"}' WHERE case_id = ? AND sequence_no = 2",
                (case_id,),
            )
        tamper_res = AuditService.verify_chain(conn, case_id)
        assert tamper_res["valid"] is False
        assert any(a["issue"] == "RECORD_HASH_TAMPER_DETECTED" for a in tamper_res["anomalies"])

        # 2. Delete record #2 on a second isolated case -> detects sequence discontinuity & prev_hash break
        case2 = "CASE-AUD-02"
        conn2 = initialize_case_db(tmp_path / "case2.db", case2, "Audit Delete Case")
        try:
            AuditService.record_event(conn2, case2, event_type="E1")
            AuditService.record_event(conn2, case2, event_type="E2")
            AuditService.record_event(conn2, case2, event_type="E3")
            with conn2:
                conn2.execute("DELETE FROM audit_records WHERE case_id = ? AND sequence_no = 2", (case2,))
            del_res = AuditService.verify_chain(conn2, case2)
            assert del_res["valid"] is False
            issues = {a["issue"] for a in del_res["anomalies"]}
            assert "SEQUENCE_DISCONTINUITY_OR_REORDER" in issues
            assert "PREV_HASH_LINK_MISMATCH" in issues
        finally:
            close_case_db(conn2)
    finally:
        close_case_db(conn)


def test_reproducibility_manifest_bsa_certificate_and_enriched_report(tmp_path: Path):
    case_id = "CASE-REP-01"
    case_dir = tmp_path / case_id
    case_dir.mkdir(parents=True)
    db_path = case_dir / "case.db"
    conn = initialize_case_db(db_path, case_id, "Certificate & Report Case")

    try:
        log = (
            "Jan 15 10:02:00 app01 sshd[101]: Failed password for invalid user bob from 8.8.8.8 port 41001 ssh2\n"
            "Jan 15 10:00:00 app01 sshd[102]: Accepted password for bob from 8.8.8.8 port 41002 ssh2\n"
        ).encode("utf-8")
        ev = ingest_evidence(
            conn=conn,
            case_dir=case_dir,
            case_id=case_id,
            source=io.BytesIO(log),
            original_name="auth.log",
            format_name="OPENSSH",
        )
        p_res = OpenSSHParser().parse(
            ev.storage_path,
            evidence_id=ev.evidence_id,
            reference_time=datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc),
            assumed_tz="UTC",
        )
        persist_parse_result(case_id=case_id, parse_result=p_res, conn=conn)
        extract_and_persist_entities(conn, case_id)
        map_case_behaviours(conn, case_id, persist=True)
        analyze_case_integrity(conn, case_id, persist=True)

        m1 = build_reproducibility_manifest(conn, case_id, case_db_path=db_path)
        m2 = build_reproducibility_manifest(conn, case_id, case_db_path=db_path)
        cmp_res = compare_reproducibility_manifests(m1, m2)
        assert cmp_res["reproducible"] is True
        assert cmp_res["manifestDigestEqual"] is True
        assert m1["evidenceHashes"][0]["sha256"] == ev.object_hash

        # BSA Sec 63 draft certificate
        cert = generate_bsa_sec63_certificate_draft(conn, case_id)
        assert cert["status"] == "DRAFT"
        assert cert["watermark"] == DRAFT_WATERMARK
        assert cert["humanAttestationRequired"] is True
        assert ev.object_hash in cert["markdown"]
        assert "TIME_REVERSAL" in cert["markdown"]
        assert "63(2)(a)" in cert["markdown"]

        # Enhanced JSON & Markdown reports record audit entry cleanly
        rec_json, content_json = generate_and_persist_report(
            conn,
            case_id,
            GenerateReportRequest(format=ReportFormat.JSON, examinerName="Inspector Rao"),
            case_dir,
        )
        parsed = json.loads(content_json)
        assert len(parsed["entitiesSummary"]) >= 2
        assert len(parsed["integrityFindings"]) >= 1
        assert parsed["certificateDraftNotice"] is not None

        rec_md, content_md = generate_and_persist_report(
            conn,
            case_id,
            GenerateReportRequest(format=ReportFormat.MARKDOWN, examinerName="Inspector Rao"),
            case_dir,
        )
        assert "## 8. Entities, Behaviours & Integrity Indicators" in content_md
        assert "BSA Section 63 Draft Notice" in content_md

        audits = AuditService.list_records(conn, case_id)
        assert any(a["eventType"] == "REPORT_GENERATED" for a in audits)
        assert AuditService.verify_chain(conn, case_id)["valid"] is True
    finally:
        close_case_db(conn)
