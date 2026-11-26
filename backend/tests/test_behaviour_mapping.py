"""
Tests for Milestone 8 ATT&CK Behaviour Mapping (FR-19, FR-20).
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

from app.api.behaviour import get_case_behaviours, trigger_behaviour_mapping
from app.api.sessions import reconstruct_and_persist_sessions
from app.cases.database import close_case_db, initialize_case_db
from app.evidence.service import ingest_evidence
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result


def test_attack_behaviour_mapping_and_persistence(tmp_path: Path):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir(parents=True)
    case_id = "CASE-BEH-01"
    case_dir = cases_dir / case_id
    case_dir.mkdir(parents=True)
    conn = initialize_case_db(case_dir / "case.db", case_id, "Behaviour Case")

    try:
        log = (
            "Jan 15 10:00:00 app01 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41001 ssh2\n"
            "Jan 15 10:00:10 app01 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41002 ssh2\n"
            "Jan 15 10:00:20 app01 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41003 ssh2\n"
            "Jan 15 10:01:00 app01 sshd[102]: Accepted password for alice from 8.8.8.8 port 41004 ssh2\n"
            "Jan 15 10:01:30 app01 sudo: alice : TTY=pts/0 ; PWD=/home/alice ; USER=root ; COMMAND=/bin/cat /etc/shadow\n"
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
        reconstruct_and_persist_sessions(case_id=case_id, conn=conn)

        res = trigger_behaviour_mapping(case_id=case_id, conn=conn)
        tech_ids = {item["techniqueId"] for item in res["items"]}
        assert "T1110" in tech_ids
        assert "T1078" in tech_ids
        assert "T1548.003" in tech_ids
        assert "T1059" in tech_ids
        assert "T1005" in tech_ids
        assert any(item["sessionId"] is not None for item in res["items"])

        fetched = get_case_behaviours(case_id=case_id, auto_map=False, conn=conn)
        assert fetched["total"] == res["total"]
    finally:
        close_case_db(conn)
