"""
Extraction-run provenance tests (Step 10 Phase B1).

Exercises the real /claims/extract endpoint function against real (temporary)
case databases at the current schema:
- COMPLETED runs recorded atomically with their claims, fully linked.
- FAILED runs recorded for every failure class, with no claims.
- Raw model output stored only when explicitly enabled; SHA-256 always kept.
- extraction_runs is append-only; a claim's run link is immutable.
- Persistence failures roll back the run and its claims together.
- Case scoping of run records.
"""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.claims import extract_case_claims
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.evidence.service import ingest_evidence
from app.llm.provider import FakeLLMProvider
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.retrieval.embeddings import FakeEmbeddingModel, ModelNotReadyError
from app.retrieval.reranker import FakeReranker
from app.retrieval.service import RetrievalOrchestrator
from app.verification.extractor import (
    ERROR_MALFORMED_OUTPUT,
    ERROR_PERSISTENCE,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_RESPONSE_TOO_LARGE,
    ERROR_RETRIEVAL_UNAVAILABLE,
    ClaimExtractor,
)
from app.verification.persistence import (
    get_case_claims,
    get_claim_by_id,
    get_extraction_run,
    save_extraction_run,
)
from app.verification.schemas import ClaimExtractionRequest, ExtractionRunStatus, VerificationStatus

CASE = "CASE-XRUN"
OTHER = "CASE-XRUN-B"

LOG = (
    "Jan 15 10:20:30 server sshd[1234]: Failed password for invalid user hacker from 192.168.1.100 port 55432 ssh2\n"
    "Jan 15 10:21:00 server sshd[1235]: Accepted password for root from 10.0.0.1 port 55433 ssh2\n"
    "Jan 15 10:21:05 server sshd[1235]: pam_unix(sshd:session): session opened for user root by (uid=0)\n"
).encode("utf-8")


def _make_case(cases_dir: Path, case_id: str) -> None:
    cdir = cases_dir / case_id
    cdir.mkdir(parents=True)
    conn = initialize_case_db(cdir / "case.db", case_id, f"Case {case_id}")
    try:
        ev = ingest_evidence(conn, cdir, case_id, io.BytesIO(LOG), "auth.log", format_name="OPENSSH")
        persist_parse_result(case_id, OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id), conn=conn)
    finally:
        close_case_db(conn)


@pytest.fixture
def env(tmp_path: Path, monkeypatch):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir()
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("LLM_RETAIN_RAW_OUTPUT", raising=False)
    _make_case(cases_dir, CASE)
    _make_case(cases_dir, OTHER)
    orch = RetrievalOrchestrator(embedding_model=FakeEmbeddingModel(), reranker=FakeReranker())
    return {"cases_dir": cases_dir, "db": cases_dir / CASE / "case.db", "orch": orch}


def _req(query: str = "password") -> ClaimExtractionRequest:
    return ClaimExtractionRequest(query=query, retrievalMode="KEYWORD_ONLY", retrievalLimit=10)


def _runs(db: Path) -> list:
    conn = open_case_db(db)
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM extraction_runs ORDER BY started_at").fetchall()]
    finally:
        close_case_db(conn)


def _claim_rows(db: Path) -> list:
    conn = open_case_db(db)
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM claims").fetchall()]
    finally:
        close_case_db(conn)


# ---------------------------------------------------------------------------
# Completed runs
# ---------------------------------------------------------------------------


def test_completed_run_is_recorded_and_linked(env):
    res = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(FakeLLMProvider()))
    assert res.extracted_claims and res.extraction_run_id

    runs = _runs(env["db"])
    assert len(runs) == 1
    run = runs[0]
    assert run["extraction_run_id"] == res.extraction_run_id
    assert run["status"] == "COMPLETED" and run["error_category"] is None
    assert run["provider"] == "fake" and run["extraction_method"] == "DETERMINISTIC_FAKE"
    assert run["retrieval_mode"] == "KEYWORD_ONLY" and run["retrieval_limit"] == 10
    assert run["query_sha256"] == hashlib.sha256(b"password").hexdigest()
    assert run["claims_extracted_count"] == len(res.extracted_claims)
    assert run["raw_output_sha256"] and run["raw_output_text"] is None  # retention off by default
    config = json.loads(run["extraction_config_json"])
    assert config["extraction"]["retain_raw_output"] is False
    assert "system_prompt_sha256" in config
    result = json.loads(run["result_json"])
    assert {i["claim_id"] for i in result["items"] if i["outcome"] == "ACCEPTED"} == {
        c.claim_id for c in res.extracted_claims
    }

    rows = _claim_rows(env["db"])
    assert len(rows) == len(res.extracted_claims)
    assert all(r["extraction_run_id"] == res.extraction_run_id for r in rows)
    assert all(r["status"] == "UNVERIFIED" for r in rows)

    # Read paths expose the link; the run reads back intact.
    one = get_claim_by_id(CASE, rows[0]["claim_id"], data_dir=env["cases_dir"])
    assert one.extraction_run_id == res.extraction_run_id
    listed, _, _ = get_case_claims(CASE, data_dir=env["cases_dir"])
    assert {c.extraction_run_id for c in listed} == {res.extraction_run_id}
    stored = get_extraction_run(CASE, res.extraction_run_id, data_dir=env["cases_dir"])
    assert stored.status == ExtractionRunStatus.COMPLETED
    assert stored.claims_extracted_count == len(res.extracted_claims)


def test_completed_run_with_zero_claims_is_recorded(env):
    ext = ClaimExtractor(FakeLLMProvider(failure_mode="empty"))
    res = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ext)
    assert res.extracted_claims == []
    runs = _runs(env["db"])
    assert len(runs) == 1 and runs[0]["status"] == "COMPLETED" and runs[0]["claims_extracted_count"] == 0


def test_raw_output_retained_only_when_enabled(env, monkeypatch):
    monkeypatch.setenv("LLM_RETAIN_RAW_OUTPUT", "true")
    extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(FakeLLMProvider()))
    run = _runs(env["db"])[0]
    assert run["raw_output_text"]
    assert hashlib.sha256(run["raw_output_text"].encode()).hexdigest() == run["raw_output_sha256"]


def test_model_cannot_set_verification_status(env):
    claim = {
        "claim_type": "AUTH_SUCCESS",
        "statement": "root logged in",
        "action": "LOGIN_SUCCESS",
        "status": "SUPPORTED",
        "currentStatus": "SUPPORTED",
        "citations": [],
    }
    # Citations are resolved against the retrieved candidates; use the fake's own
    # deterministic output for a valid citation, then append a hostile status field.
    ext = ClaimExtractor(FakeLLMProvider())
    res = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ext)
    assert all(c.current_status == VerificationStatus.UNVERIFIED for c in res.extracted_claims)
    ref = res.extracted_claims[0].evidence_references[0]
    claim["citations"] = [{"evidence_id": ref.evidence_id, "raw_record_id": ref.raw_record_id}]
    hostile = ClaimExtractor(FakeLLMProvider(responses=[{"claims": [claim]}]))
    res2 = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=hostile)
    assert [c.current_status for c in res2.extracted_claims] == [VerificationStatus.UNVERIFIED]
    assert {r["status"] for r in _claim_rows(env["db"])} == {"UNVERIFIED"}


# ---------------------------------------------------------------------------
# Failed runs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "provider, status_code, category",
    [
        (FakeLLMProvider(is_available=False), 503, ERROR_PROVIDER_UNAVAILABLE),
        (FakeLLMProvider(failure_mode="malformed_json"), 500, ERROR_MALFORMED_OUTPUT),
        (FakeLLMProvider(responses=["x" * 250_000]), 500, ERROR_RESPONSE_TOO_LARGE),
    ],
)
def test_failed_runs_are_recorded(env, provider, status_code, category):
    with pytest.raises(HTTPException) as exc_info:
        extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(provider))
    assert exc_info.value.status_code == status_code

    runs = _runs(env["db"])
    assert len(runs) == 1
    run = runs[0]
    assert run["status"] == "FAILED" and run["error_category"] == category
    assert run["claims_extracted_count"] == 0
    assert _claim_rows(env["db"]) == []
    if category != ERROR_PROVIDER_UNAVAILABLE:
        assert run["raw_output_sha256"]  # hash kept even for rejected output
    assert run["raw_output_text"] is None


def test_malformed_output_error_is_clear(env):
    with pytest.raises(HTTPException) as exc_info:
        extract_case_claims(
            CASE, payload=_req(), orchestrator=env["orch"],
            extractor=ClaimExtractor(FakeLLMProvider(failure_mode="malformed_json")),
        )
    assert "failed to produce valid output" in exc_info.value.detail
    assert "not valid JSON" in exc_info.value.detail


def test_retrieval_failure_is_recorded(env):
    class NotReady:
        def search(self, *args, **kwargs):
            raise ModelNotReadyError("embedding model files are not available offline")

    with pytest.raises(HTTPException) as exc_info:
        extract_case_claims(CASE, payload=_req(), orchestrator=NotReady(), extractor=ClaimExtractor(FakeLLMProvider()))
    assert exc_info.value.status_code == 503
    run = _runs(env["db"])[0]
    assert run["status"] == "FAILED" and run["error_category"] == ERROR_RETRIEVAL_UNAVAILABLE
    assert run["evidence_candidate_count"] == 0


def test_persistence_failure_rolls_back_run_and_claims(env):
    conn = open_case_db(env["db"])
    try:
        conn.execute(
            "CREATE TRIGGER fail_citations BEFORE INSERT ON claim_evidence "
            "BEGIN SELECT RAISE(ABORT, 'injected citation failure'); END;"
        )
        conn.commit()
    finally:
        close_case_db(conn)

    with pytest.raises(HTTPException) as exc_info:
        extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(FakeLLMProvider()))
    assert exc_info.value.status_code == 500

    assert _claim_rows(env["db"]) == []  # nothing partial
    runs = _runs(env["db"])
    assert len(runs) == 1
    assert runs[0]["status"] == "FAILED" and runs[0]["error_category"] == ERROR_PERSISTENCE
    assert runs[0]["claims_extracted_count"] == 0


def test_failed_run_cannot_carry_claims(env):
    outcome = ClaimExtractor(FakeLLMProvider()).extract_with_provenance(CASE, "q", [
        {"raw_record_id": "R1", "evidence_id": "E1", "text": "Accepted password for root from 1.1.1.1"}
    ])
    failed = outcome.run.model_copy(update={"status": ExtractionRunStatus.FAILED, "error_category": "X"})
    with pytest.raises(ValueError, match="FAILED"):
        save_extraction_run(CASE, failed, outcome.response.extracted_claims, data_dir=env["cases_dir"])


# ---------------------------------------------------------------------------
# Immutability and scoping
# ---------------------------------------------------------------------------


def test_runs_are_append_only_and_links_immutable(env):
    res = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(FakeLLMProvider()))
    conn = open_case_db(env["db"])
    try:
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            conn.execute("UPDATE extraction_runs SET status = 'FAILED'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM extraction_runs")
        with pytest.raises(sqlite3.DatabaseError, match="immutable once set"):
            conn.execute("UPDATE claims SET extraction_run_id = NULL")
        conn.rollback()
        # Verification status updates on claims are unaffected by the link trigger.
        conn.execute("UPDATE claims SET status = 'SUPPORTED' WHERE claim_id = ?", (res.extracted_claims[0].claim_id,))
        conn.rollback()
    finally:
        close_case_db(conn)


def test_run_records_are_case_scoped(env):
    res = extract_case_claims(CASE, payload=_req(), orchestrator=env["orch"], extractor=ClaimExtractor(FakeLLMProvider()))
    assert get_extraction_run(OTHER, res.extraction_run_id, data_dir=env["cases_dir"]) is None
    outcome = ClaimExtractor(FakeLLMProvider()).extract_with_provenance(OTHER, "q", [])
    with pytest.raises(ValueError, match="Cross-case"):
        save_extraction_run(CASE, outcome.run, [], data_dir=env["cases_dir"])
