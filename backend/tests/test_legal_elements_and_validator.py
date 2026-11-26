"""
Tests for Milestone 9 Legal Elements Coverage, Closed-Set Validator & Extended Statutes (FR-31..FR-34).
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

from app.behaviour.mapper import map_case_behaviours
from app.cases.database import close_case_db, initialize_case_db
from app.correlation.integrity import analyze_case_integrity
from app.evidence.service import ingest_evidence
from app.legal.elements_engine import (
    EXTENDED_CORPUS_PATH,
    CaseLegalMapRequest,
    evaluate_legal_elements_coverage,
    import_extended_statutes,
    map_case_legal_provisions,
)
from app.legal.importer import import_curated_corpus
from app.legal.schema import get_legal_kb_connection
from app.legal.validator import STATUTORY_CROSSWALK, validate_legal_ids
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result


def test_extended_statutes_import_and_closed_set_validator(tmp_path: Path):
    base_corpus = Path("backend/app/legal/data/curated_corpus.json")
    legal_db = tmp_path / "legal_kb.db"

    rep1 = import_curated_corpus(base_corpus, legal_db)
    assert rep1.total_provisions == 8
    rep2 = import_extended_statutes(legal_db)
    assert EXTENDED_CORPUS_PATH.is_file()
    assert rep2.inserted_provisions == 10

    conn_legal = get_legal_kb_connection(legal_db, read_only=True)
    try:
        total = conn_legal.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
        assert total == 18

        val = validate_legal_ids(
            ["LEG-BSA-SEC-63", "LEG-ITACT-SEC-65", "LEG-BNS-SEC-336", "LEG-HALLUCINATED-999Z", ""],
            conn_legal,
        )
        assert val["acceptedCount"] == 3
        assert val["droppedCount"] == 1
        assert val["droppedInvalidIds"][0]["legalId"] == "LEG-HALLUCINATED-999Z"
    finally:
        conn_legal.close()

    assert any(x["legacyCode"] == "LEG-IEA-SEC-65B" and x["currentCode"] == "LEG-BSA-SEC-63" for x in STATUTORY_CROSSWALK)


def test_case_legal_mapping_and_elements_coverage_matrix(tmp_path: Path):
    base_corpus = Path("backend/app/legal/data/curated_corpus.json")
    legal_db = tmp_path / "legal_kb.db"
    import_curated_corpus(base_corpus, legal_db)
    import_extended_statutes(legal_db)

    cases_dir = tmp_path / "cases"
    case_id = "CASE-LEG-01"
    case_dir = cases_dir / case_id
    case_dir.mkdir(parents=True)
    conn_case = initialize_case_db(case_dir / "case.db", case_id, "Legal Elements Case")
    conn_legal = get_legal_kb_connection(legal_db, read_only=True)

    try:
        log = (
            "Jan 15 10:00:00 host1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41001 ssh2\n"
            "Jan 15 10:00:10 host1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41002 ssh2\n"
            "Jan 15 10:00:20 host1 sshd[101]: Failed password for invalid user alice from 8.8.8.8 port 41003 ssh2\n"
            "Jan 15 10:01:00 host1 sshd[102]: Accepted password for alice from 8.8.8.8 port 41004 ssh2\n"
        ).encode("utf-8")
        ev = ingest_evidence(
            conn=conn_case,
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
        persist_parse_result(case_id=case_id, parse_result=p_res, conn=conn_case)
        map_case_behaviours(conn_case, case_id, persist=True)
        analyze_case_integrity(conn_case, case_id, persist=True)

        req = CaseLegalMapRequest(
            proposedLegalIds=["LEG-BSA-SEC-63", "LEG-ITACT-SEC-66", "LEG-FAKE-INVENTED-123"],
            conductDate="2026-01-15",
            proceedingDate="2026-02-01",
            proceedingType="INVESTIGATION",
        )
        res = map_case_legal_provisions(
            case_id=case_id,
            request=req,
            conn_case=conn_case,
            conn_legal=conn_legal,
            current_user="examiner",
        )
        assert res["mappedCount"] == 2
        assert len(res["droppedInvalidIds"]) == 1
        assert res["droppedInvalidIds"][0]["legalId"] == "LEG-FAKE-INVENTED-123"
        assert "No guilt, liability, or admissibility determination is made" in res["disclaimer"]

        # Ensure human-judgment mens rea / lawful control elements are NEVER marked SUPPORTED automatically
        matrix_by_id = {m["legalId"]: m for m in res["elementsCoverage"]}
        sec66_elems = {e["elementKey"]: e for e in matrix_by_id["LEG-ITACT-SEC-66"]["elements"]}
        for elem in sec66_elems.values():
            if elem["requiresHumanJudgment"]:
                assert elem["coverageStatus"] == "REQUIRES_HUMAN_JUDGMENT"

        # Re-running is idempotent (skips existing)
        res2 = map_case_legal_provisions(
            case_id=case_id,
            request=req,
            conn_case=conn_case,
            conn_legal=conn_legal,
            current_user="examiner",
        )
        assert res2["mappedCount"] == 0
        assert set(res2["skippedExistingIds"]) == {"LEG-BSA-SEC-63", "LEG-ITACT-SEC-66"}

        cov = evaluate_legal_elements_coverage(conn_case, conn_legal, case_id)
        assert cov["provisionsEvaluated"] == 2
    finally:
        close_case_db(conn_case)
        conn_legal.close()
