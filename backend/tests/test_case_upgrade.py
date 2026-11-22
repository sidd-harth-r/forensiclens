"""
Migrations 005-006 and explicit case-database upgrade tests (Step 10 Phase B1).

All upgrades run against COPIES of version-4 databases:
- A realistic v4 case built with migrations 001-004 only (evidence, events,
  claims, citations, append-only verification history).
- A byte-for-byte file copy of each real case database under data/cases (if
  present); the original files are hashed before and after and must be unchanged.

Covers backup creation/verification, dry runs, verified upgrades, row-count
preservation, idempotency, atomic rollback of a failing migration, restoring a
backup, and continued operation of v4 databases without implicit migration.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import sqlite3
from pathlib import Path

import pytest

import app.cases.database as database
from app.cases.database import close_case_db, initialize_case_db, open_case_db
from app.cases.upgrade import (
    CaseUpgradeError,
    backup_case_db,
    get_schema_version,
    restore_case_db,
    upgrade_case_db,
)
from app.evidence.service import ingest_evidence
from app.llm.provider import FakeLLMProvider
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result
from app.verification.engine import DeterministicVerificationEngine
from app.verification.extractor import ClaimExtractor
from app.verification.persistence import (
    get_case_claims,
    save_claim_verification,
    save_extracted_claims,
    save_extraction_run,
)

CASE = "CASE-V4"
REPO_CASES_DIR = Path(__file__).resolve().parents[2] / "data" / "cases"

LOG = (
    "Jan 15 10:20:30 server sshd[1234]: Failed password for invalid user hacker from 192.168.1.100 port 55432 ssh2\n"
    "Jan 15 10:21:00 server sshd[1235]: Accepted password for root from 10.0.0.1 port 55433 ssh2\n"
).encode("utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tables(db: Path) -> set:
    conn = sqlite3.connect(db)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def _version(db: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        return get_schema_version(conn)
    finally:
        conn.close()


@pytest.fixture
def v4_case(tmp_path: Path, monkeypatch):
    """A populated case database at schema version 4 (migrations 001-004 only)."""
    cases_dir = tmp_path / "cases"
    case_dir = cases_dir / CASE
    case_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    real_files = database._get_migration_files
    with monkeypatch.context() as m:
        m.setattr(database, "_get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 4])
        m.setattr(database, "SCHEMA_VERSION", 4)
        conn = initialize_case_db(case_dir / "case.db", CASE, "Legacy v4 case")
    try:
        ev = ingest_evidence(conn, case_dir, CASE, io.BytesIO(LOG), "auth.log", format_name="OPENSSH")
        persist_parse_result(CASE, OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id), conn=conn)
    finally:
        close_case_db(conn)

    db = case_dir / "case.db"
    assert _version(db) == 4 and "extraction_runs" not in _tables(db)

    # Legacy claims + an append-only verification record, written by v4-compatible code paths.
    records = [
        {"raw_record_id": f"RAW_{ev.evidence_id}_2", "evidence_id": ev.evidence_id,
         "text": "Accepted password for root from 10.0.0.1 port 55433 ssh2"},
    ]
    claims = ClaimExtractor(FakeLLMProvider()).extract_claims(CASE, "q", records).extracted_claims
    for c in claims:
        c.extraction_run_id = None
    save_extracted_claims(CASE, claims, data_dir=cases_dir)
    engine = DeterministicVerificationEngine(data_dir=cases_dir)
    save_claim_verification(CASE, engine.verify_claim(CASE, claims[0]), claim=claims[0], data_dir=cases_dir)
    return {"cases_dir": cases_dir, "db": db, "claim_ids": [c.claim_id for c in claims]}


# ---------------------------------------------------------------------------
# Backups and dry runs
# ---------------------------------------------------------------------------


def test_backup_is_verified_self_contained_copy(v4_case, tmp_path):
    info = backup_case_db(v4_case["db"], tmp_path / "bk")
    path = Path(info.path)
    assert path.is_file() and info.integrity == "ok" and info.schema_version == 4
    assert info.sha256 == _sha256(path)
    assert not Path(str(path) + "-wal").exists()  # single self-contained file
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == len(v4_case["claim_ids"])
    finally:
        conn.close()


def test_dry_run_never_touches_the_original(v4_case):
    before = _sha256(v4_case["db"])
    report = upgrade_case_db(v4_case["db"], dry_run=True)
    assert report.verified, report.issues
    assert report.applied_migrations == [5, 6, 7]
    assert (report.from_version, report.to_version) == (4, 7)
    assert report.backup is None
    assert _sha256(v4_case["db"]) == before
    assert _version(v4_case["db"]) == 4
    assert not (v4_case["db"].parent / "backups").exists()


# ---------------------------------------------------------------------------
# Verified upgrade
# ---------------------------------------------------------------------------


def test_upgrade_backs_up_migrates_and_preserves_data(v4_case):
    db = v4_case["db"]
    report = upgrade_case_db(db)

    assert report.verified, report.issues
    assert report.applied_migrations == [5, 6, 7]
    assert _version(db) == 7
    assert "extraction_runs" in _tables(db)
    assert "case_legal_mappings" in _tables(db)

    # Backup taken before migrating, still at v4, verified.
    backup = Path(report.backup.path)
    assert backup.is_file() and report.backup.schema_version == 4 and report.backup.integrity == "ok"
    assert _version(backup) == 4 and "extraction_runs" not in _tables(backup)

    # Every pre-existing table keeps its row count.
    for table, count in report.row_counts_before.items():
        if table != "schema_migrations":
            assert report.row_counts_after[table] == count, table
    assert report.row_counts_after["extraction_runs"] == 0

    # Existing claims remain valid: readable, unlinked, verification history intact.
    claims, total, summary = get_case_claims(CASE, data_dir=v4_case["cases_dir"])
    assert total == len(v4_case["claim_ids"])
    assert all(c.extraction_run_id is None for c in claims)
    conn = open_case_db(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM claim_verifications").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        close_case_db(conn)


def test_upgrade_is_idempotent(v4_case):
    first = upgrade_case_db(v4_case["db"])
    backups = sorted((v4_case["db"].parent / "backups").iterdir())
    second = upgrade_case_db(v4_case["db"])
    assert first.verified and second.verified
    assert second.applied_migrations == [] and second.backup is None
    assert sorted((v4_case["db"].parent / "backups").iterdir()) == backups


def test_upgraded_case_records_runs(v4_case):
    upgrade_case_db(v4_case["db"])
    records = [{"raw_record_id": "R", "evidence_id": "E", "text": "Accepted password for bob from 2.2.2.2"}]
    outcome = ClaimExtractor(FakeLLMProvider()).extract_with_provenance(CASE, "q", records)
    # Only the run record is persisted here (the synthetic record is not real case evidence).
    assert save_extraction_run(CASE, outcome.run, [], data_dir=v4_case["cases_dir"]) is True


def test_failing_migration_rolls_back_atomically(v4_case, tmp_path, monkeypatch):
    broken_dir = tmp_path / "migrations"
    shutil.copytree(database._MIGRATIONS_DIR, broken_dir)
    (broken_dir / "005_extraction_runs.sql").write_text(
        "CREATE TABLE extraction_runs (extraction_run_id TEXT PRIMARY KEY);\n"
        "ALTER TABLE claims ADD COLUMN extraction_run_id TEXT;\n"
        "THIS IS NOT VALID SQL;\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(database, "_MIGRATIONS_DIR", broken_dir)

    report = upgrade_case_db(v4_case["db"])
    assert not report.verified
    assert any("migration failed" in i for i in report.issues)
    assert _version(v4_case["db"]) == 4
    assert "extraction_runs" not in _tables(v4_case["db"])  # partial DDL rolled back
    cols = {r[1] for r in sqlite3.connect(v4_case["db"]).execute("PRAGMA table_info(claims)")}
    assert "extraction_run_id" not in cols
    assert Path(report.backup.path).is_file()


# ---------------------------------------------------------------------------
# Restore (rollback of an upgrade)
# ---------------------------------------------------------------------------


def test_restore_returns_database_to_backup_state(v4_case):
    report = upgrade_case_db(v4_case["db"])
    assert _version(v4_case["db"]) == 7

    safety = restore_case_db(v4_case["db"], report.backup.path)
    assert _version(v4_case["db"]) == 4
    assert "extraction_runs" not in _tables(v4_case["db"])
    assert Path(safety.path).is_file() and safety.schema_version == 7  # pre-restore state kept

    claims, total, _ = get_case_claims(CASE, data_dir=v4_case["cases_dir"])
    assert total == len(v4_case["claim_ids"])
    conn = open_case_db(v4_case["db"])
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        close_case_db(conn)


def test_restore_refuses_corrupt_backup(v4_case, tmp_path):
    bad = tmp_path / "corrupt.bak"
    bad.write_bytes(b"this is not a sqlite database" * 100)
    before = _sha256(v4_case["db"])
    with pytest.raises((CaseUpgradeError, sqlite3.DatabaseError)):
        restore_case_db(v4_case["db"], bad)
    assert _sha256(v4_case["db"]) == before


def test_missing_database_is_reported(tmp_path):
    with pytest.raises(CaseUpgradeError):
        upgrade_case_db(tmp_path / "nope.db")


# ---------------------------------------------------------------------------
# v4 databases keep working without implicit migration
# ---------------------------------------------------------------------------


def test_v4_case_extraction_still_works_without_provenance(v4_case):
    from app.api.claims import extract_case_claims
    from app.retrieval.embeddings import FakeEmbeddingModel
    from app.retrieval.reranker import FakeReranker
    from app.retrieval.service import RetrievalOrchestrator
    from app.verification.schemas import ClaimExtractionRequest

    before_version = _version(v4_case["db"])
    res = extract_case_claims(
        CASE,
        payload=ClaimExtractionRequest(query="password", retrievalMode="KEYWORD_ONLY", retrievalLimit=10),
        orchestrator=RetrievalOrchestrator(embedding_model=FakeEmbeddingModel(), reranker=FakeReranker()),
        extractor=ClaimExtractor(FakeLLMProvider()),
    )
    assert res.extracted_claims
    assert res.extraction_run_id is None
    assert all(c.extraction_run_id is None for c in res.extracted_claims)
    assert any("predates extraction-run provenance" in w for w in res.warnings)
    assert _version(v4_case["db"]) == before_version == 4  # never migrated implicitly
    _, total, _ = get_case_claims(CASE, data_dir=v4_case["cases_dir"])
    assert total == len(v4_case["claim_ids"]) + len(res.extracted_claims)


# ---------------------------------------------------------------------------
# Real case databases (copied; originals must not change)
# ---------------------------------------------------------------------------


def _real_case_dbs():
    if not REPO_CASES_DIR.is_dir():
        return []
    return sorted(p for p in REPO_CASES_DIR.glob("*/case.db") if p.is_file())


@pytest.mark.skipif(not _real_case_dbs(), reason="no real case databases under data/cases")
@pytest.mark.parametrize("original", _real_case_dbs(), ids=lambda p: p.parent.name)
def test_upgrade_copy_of_real_case_database(original, tmp_path):
    originals = [original] + [Path(str(original) + s) for s in ("-wal", "-shm") if Path(str(original) + s).exists()]
    hashes_before = {p: _sha256(p) for p in originals}

    work = tmp_path / original.parent.name
    work.mkdir()
    for p in originals:
        shutil.copy2(p, work / p.name)
    copy = work / "case.db"

    dry = upgrade_case_db(copy, dry_run=True)
    assert dry.verified, dry.issues
    report = upgrade_case_db(copy, backup_dir=tmp_path / "bk")
    assert report.verified, report.issues
    assert _version(copy) == database.SCHEMA_VERSION
    if report.backup is None:
        # Case already at the current schema (e.g. upgraded live): verified, nothing applied.
        assert report.applied_migrations == [] and report.from_version == database.SCHEMA_VERSION
    else:
        restore_case_db(copy, report.backup.path, safety_backup_dir=tmp_path / "bk")
        assert _version(copy) == report.from_version

    assert {p: _sha256(p) for p in originals} == hashes_before, "original case database was modified"
