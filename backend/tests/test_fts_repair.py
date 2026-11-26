"""
Migration 006 (raw_records_fts rebuild) and FTS5 index verification tests.

Background: migration 002's initial population of the external-content table
raw_records_fts used ``WHERE rowid NOT IN (SELECT rowid FROM raw_records_fts)``.
On an external-content FTS5 table that subquery reads the *content* table, so
nothing was inserted and every raw record that existed when 002 ran was left
unindexed. Migration 006 rebuilds the index; ``verify_fts_indexes`` detects an
empty, partial or stale index with FTS5's ``integrity-check`` (rank = 1), the
docsize shadow table and real MATCH queries - never with ``COUNT(*)`` on the
FTS table, which reads the content table and always looks "populated".

Every database here is a fresh fixture or a COPY; real case databases under
data/cases are hashed before and after and must be unchanged.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import sqlite3
from pathlib import Path
from typing import List

import pytest

import app.cases.database as database
from app.cases.database import close_case_db, initialize_case_db, open_case_db, run_migrations
from app.cases.upgrade import get_schema_version, upgrade_case_db, verify_fts_indexes
from app.evidence.service import ingest_evidence
from app.evidence.storage import get_evidence_path
from app.parsers.openssh import OpenSSHParser
from app.parsers.persistence import persist_parse_result

CASE = "CASE-FTS"
REPO_CASES_DIR = Path(__file__).resolve().parents[2] / "data" / "cases"
REAL_CASE = REPO_CASES_DIR / "CASE-3E876C3B"

# The demo authentication log (same lines as the real case CASE-3E876C3B).
DEMO_LINES = [
    "Nov  2 10:31:02 forensic-host sshd[18291]: Failed password for admin from 192.168.1.10 port 51120 ssh2",
    "Nov  2 10:31:07 forensic-host sshd[18292]: Failed password for admin from 192.168.1.10 port 51121 ssh2",
    "Nov  2 10:31:13 forensic-host sshd[18293]: Accepted password for admin from 192.168.1.10 port 51122 ssh2",
    "Nov  2 10:31:13 forensic-host sshd[18293]: pam_unix(sshd:session): session opened for user admin(uid=1000) by (uid=0)",
    "Nov  2 10:31:14 forensic-host sshd[18293]: pam_unix(sshd:session): session opened for user admin(uid=1000) by admin(uid=1000)",
    "Nov  2 10:32:01 forensic-host sudo: admin : TTY=pts/0 ; PWD=/home/admin ; USER=root ; COMMAND=/usr/bin/id",
    "Nov  2 10:32:03 forensic-host sudo: admin : TTY=pts/0 ; PWD=/home/admin ; USER=root ; COMMAND=/usr/bin/cat /etc/shadow",
    "Nov  2 10:33:15 forensic-host sshd[18293]: Received disconnect from 192.168.1.10 port 51122:11: disconnected by user",
    "Nov  2 10:35:42 forensic-host sshd[18293]: pam_unix(sshd:session): session closed for user admin",
]
DEMO_LOG = ("\n".join(DEMO_LINES) + "\n").encode("utf-8")
PASSWORD_LINES = [1, 2, 3]  # 1-based line numbers containing "password"

# SHA-256 of every migration file already applied to existing case databases.
# These files must never change: run_migrations rejects a checksum mismatch.
APPLIED_MIGRATION_SHA256 = {
    1: "b5bfc885c20f4ebb610f032d9bcf5cdf903913fcecaefabbd13a67fd4d8d7bbe",
    2: "d4b467125e973f4a642ed8538453628b82a427b05adbde9b8946f39c654cf569",
    3: "84744a7a6955aa50f6195eb49e9b7b9eb385cd06d52e4e7b6bf7a859ea744e73",
    4: "348ccea01d2b56934b66c5054c5a20ab0de4210518e0bdce39e64dbbdf6be96c",
    5: "357a7939e6eb2a5b49956739e26623de51857f9b76aa664644005a52212cccba",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _limit_migrations(monkeypatch, max_version: int) -> None:
    files = [(v, p) for v, p in database._get_migration_files() if v <= max_version]
    monkeypatch.setattr(database, "_get_migration_files", lambda: files)
    monkeypatch.setattr(database, "SCHEMA_VERSION", max_version)


def _build_case(tmp_path: Path, monkeypatch, *, created_at: int, migrate_to: int) -> dict:
    """
    Create a case database at schema ``created_at``, ingest + parse the demo log
    (so raw records exist at that version), then apply migrations up to
    ``migrate_to`` - exactly how legacy cases reached their current version.
    """
    cases_dir = tmp_path / "cases"
    case_dir = cases_dir / CASE
    case_dir.mkdir(parents=True)
    monkeypatch.setenv("CASES_DIR", str(cases_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    with monkeypatch.context() as m:
        _limit_migrations(m, created_at)
        conn = initialize_case_db(case_dir / "case.db", CASE, "FTS repair case")
    try:
        ev = ingest_evidence(conn, case_dir, CASE, io.BytesIO(DEMO_LOG), "forensiclens_demo_auth.log", format_name="OPENSSH")
        persist_parse_result(CASE, OpenSSHParser().parse(ev.storage_path, evidence_id=ev.evidence_id), conn=conn)
    finally:
        close_case_db(conn)

    if migrate_to > created_at:
        with monkeypatch.context() as m:
            _limit_migrations(m, migrate_to)
            conn = open_case_db(case_dir / "case.db")
            try:
                run_migrations(conn)
            finally:
                close_case_db(conn)

    db = case_dir / "case.db"
    assert _version(db) == migrate_to
    return {"cases_dir": cases_dir, "case_dir": case_dir, "db": db, "evidence_id": ev.evidence_id}


def _version(db: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        return get_schema_version(conn)
    finally:
        conn.close()


def _raw_matches(db: Path, query: str) -> List[str]:
    """raw_record_ids returned by an actual FTS5 MATCH on raw_records_fts."""
    conn = sqlite3.connect(db)
    try:
        return [
            r[0]
            for r in conn.execute(
                "SELECT r.raw_record_id FROM raw_records_fts f JOIN raw_records r ON r.rowid = f.rowid "
                "WHERE raw_records_fts MATCH ? ORDER BY r.rowid",
                (query,),
            )
        ]
    finally:
        conn.close()


def _event_matches(db: Path, query: str) -> List[str]:
    conn = sqlite3.connect(db)
    try:
        return [
            r[0]
            for r in conn.execute(
                "SELECT e.event_id FROM events_fts f JOIN events e ON e.rowid = f.rowid "
                "WHERE events_fts MATCH ? ORDER BY e.rowid",
                (query,),
            )
        ]
    finally:
        conn.close()


def _docsize(db: Path, table: str) -> int:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}_docsize").fetchone()[0]
    finally:
        conn.close()


def _fts_checks(db: Path) -> dict:
    conn = sqlite3.connect(db)
    try:
        return {c.table: c for c in verify_fts_indexes(conn)}
    finally:
        conn.close()


def _raw_id(evidence_id: str, line: int) -> str:
    return f"RAW_{evidence_id}_{line}"


def _table_snapshot(db: Path) -> dict:
    """Full contents of every regular table (FTS shadow tables and schema_migrations excluded)."""
    conn = sqlite3.connect(db)
    try:
        names = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND sql NOT LIKE 'CREATE VIRTUAL TABLE%' AND name != 'schema_migrations' ORDER BY name"
            )
        ]
        fts = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE sql LIKE 'CREATE VIRTUAL TABLE%'")}
        names = [n for n in names if not any(n.startswith(f + "_") for f in fts)]
        snap = {}
        for n in names:
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{n}")')]
            snap[n] = (cols, conn.execute(f'SELECT * FROM "{n}" ORDER BY rowid').fetchall())
        return snap
    finally:
        conn.close()


def _assert_preserved(before: dict, after: dict) -> None:
    """
    Every pre-existing table keeps every row with identical values in every
    pre-existing column (compared by column name - migration 003 legitimately
    rebuilt the claim tables with a new column layout).
    """
    for table, (cols, rows) in before.items():
        assert table in after, f"table {table} disappeared"
        new_cols, new_rows = after[table]
        assert len(new_rows) == len(rows), f"row count changed in {table}"
        if not rows:
            continue
        missing = [c for c in cols if c not in new_cols]
        assert not missing, f"{table} lost populated column(s) {missing}"
        idx = [new_cols.index(c) for c in cols]
        projected = sorted((tuple(r[i] for i in idx) for r in new_rows), key=repr)
        assert projected == sorted(rows, key=repr), f"rows changed in {table}"


# ---------------------------------------------------------------------------
# Migration files and checksums
# ---------------------------------------------------------------------------


def test_applied_migration_files_are_unchanged():
    files = dict(database._get_migration_files())
    for version, expected in APPLIED_MIGRATION_SHA256.items():
        text = files[version].read_text(encoding="utf-8")
        assert database._compute_migration_checksum(text) == expected, f"migration {version:03d} was modified"


def test_migration_006_is_the_latest_and_only_rebuilds():
    files = dict(database._get_migration_files())
    assert max(files) == database.SCHEMA_VERSION == 7
    assert files[6].name == "006_rebuild_raw_records_fts.sql"
    assert files[7].name == "007_case_legal_mappings.sql"
    statements = [
        database._strip_sql_comments(s) for s in database._split_sql_statements(files[6].read_text(encoding="utf-8"))
    ]
    statements = [s for s in statements if s]
    assert statements == ["INSERT INTO raw_records_fts(raw_records_fts) VALUES('rebuild');"]


def test_upgrade_records_checksums_and_reruns_cleanly(tmp_path, monkeypatch):
    case = _build_case(tmp_path, monkeypatch, created_at=1, migrate_to=1)
    assert upgrade_case_db(case["db"]).verified

    conn = sqlite3.connect(case["db"])
    try:
        recorded = dict(conn.execute("SELECT version, checksum FROM schema_migrations"))
    finally:
        conn.close()
    files = dict(database._get_migration_files())
    for version, path in files.items():
        assert recorded[version] == database._compute_migration_checksum(path.read_text(encoding="utf-8"))
    for version, expected in APPLIED_MIGRATION_SHA256.items():
        assert recorded[version] == expected

    # Re-running migrations verifies every recorded checksum and applies nothing.
    conn = open_case_db(case["db"])
    try:
        assert run_migrations(conn) == []
    finally:
        close_case_db(conn)


# ---------------------------------------------------------------------------
# Upgrade paths
# ---------------------------------------------------------------------------


def test_populated_v1_database_upgrades_to_v6_with_working_search(tmp_path, monkeypatch):
    case = _build_case(tmp_path, monkeypatch, created_at=1, migrate_to=1)
    ev = case["evidence_id"]
    before = _table_snapshot(case["db"])

    report = upgrade_case_db(case["db"])

    assert report.verified, report.issues
    assert report.applied_migrations == [2, 3, 4, 5, 6, 7]
    assert (report.from_version, report.to_version) == (1, 7)
    assert _version(case["db"]) == 7
    _assert_preserved(before, _table_snapshot(case["db"]))

    # The actual index (not the content table) holds every raw record.
    assert _docsize(case["db"], "raw_records_fts") == len(DEMO_LINES)
    checks = _fts_checks(case["db"])
    assert set(checks) == {"events_fts", "raw_records_fts"}
    for check in checks.values():
        assert check.ok, check.issues
        assert check.integrity == "ok"
        assert check.indexed_documents == check.content_rows == len(DEMO_LINES)
        assert check.probes_run == check.probes_passed == len(DEMO_LINES)

    # Three expected password matches, by raw record ID.
    assert _raw_matches(case["db"], "password") == [_raw_id(ev, n) for n in PASSWORD_LINES]
    assert _raw_matches(case["db"], "accepted AND password") == [_raw_id(ev, 3)]
    assert _raw_matches(case["db"], '"session closed"') == [_raw_id(ev, 9)]
    assert len(_event_matches(case["db"], "password")) == 3


def test_v4_database_with_empty_raw_records_fts_is_repaired(tmp_path, monkeypatch):
    # Reproduce the defect: raw records existed when migration 002 ran.
    case = _build_case(tmp_path, monkeypatch, created_at=1, migrate_to=4)
    ev = case["evidence_id"]
    assert _docsize(case["db"], "raw_records_fts") == 0
    assert _raw_matches(case["db"], "password") == []

    report = upgrade_case_db(case["db"])
    assert report.verified, report.issues
    assert report.applied_migrations == [5, 6, 7]
    assert _docsize(case["db"], "raw_records_fts") == len(DEMO_LINES)
    assert _raw_matches(case["db"], "password") == [_raw_id(ev, n) for n in PASSWORD_LINES]
    assert all(c.ok for c in _fts_checks(case["db"]).values())


def test_already_populated_index_is_rebuilt_identically(tmp_path, monkeypatch):
    # Created directly at v4: the raw_records_ai trigger indexed every record on insert.
    case = _build_case(tmp_path, monkeypatch, created_at=4, migrate_to=4)
    ev = case["evidence_id"]
    checks = _fts_checks(case["db"])
    assert all(c.ok for c in checks.values()), [c.issues for c in checks.values()]
    queries = ["password", "admin", "session", '"cat /etc/shadow"', "forensic"]
    results_before = {q: _raw_matches(case["db"], q) for q in queries}
    assert results_before["password"] == [_raw_id(ev, n) for n in PASSWORD_LINES]

    report = upgrade_case_db(case["db"])
    assert report.verified, report.issues
    assert report.applied_migrations == [5, 6, 7]
    assert {q: _raw_matches(case["db"], q) for q in queries} == results_before
    assert _docsize(case["db"], "raw_records_fts") == len(DEMO_LINES)

    # The rebuild is idempotent: running it again changes nothing.
    sql = dict(database._get_migration_files())[6].read_text(encoding="utf-8")
    conn = sqlite3.connect(case["db"])
    try:
        conn.executescript(sql)
    finally:
        conn.close()
    assert {q: _raw_matches(case["db"], q) for q in queries} == results_before
    assert all(c.ok for c in _fts_checks(case["db"]).values())


def test_new_case_has_working_search(tmp_path, monkeypatch):
    case = _build_case(tmp_path, monkeypatch, created_at=6, migrate_to=6)
    assert _raw_matches(case["db"], "password") == [_raw_id(case["evidence_id"], n) for n in PASSWORD_LINES]
    assert all(c.ok for c in _fts_checks(case["db"]).values())


# ---------------------------------------------------------------------------
# Failure detection
# ---------------------------------------------------------------------------


def test_verifier_detects_empty_index_that_count_star_hides(tmp_path, monkeypatch):
    case = _build_case(tmp_path, monkeypatch, created_at=1, migrate_to=4)
    conn = sqlite3.connect(case["db"])
    try:
        # The misleading check: COUNT(*) on an external-content table reads raw_records.
        assert conn.execute("SELECT COUNT(*) FROM raw_records_fts").fetchone()[0] == len(DEMO_LINES)
        checks = {c.table: c for c in verify_fts_indexes(conn)}
        assert not conn.in_transaction  # the integrity-check leaves no open transaction
    finally:
        conn.close()

    raw = checks["raw_records_fts"]
    assert not raw.ok
    assert raw.integrity != "ok"
    assert raw.indexed_documents == 0 and raw.content_rows == len(DEMO_LINES)
    assert raw.probes_run == len(DEMO_LINES) and raw.probes_passed == 0
    assert any("integrity-check (rank=1) failed" in i for i in raw.issues)
    assert any("0 document(s) indexed" in i for i in raw.issues)
    assert any("MATCH probe(s) failed" in i and _raw_id(case["evidence_id"], 1) in i for i in raw.issues)
    assert all(i.startswith("raw_records_fts:") for i in raw.issues)
    assert checks["events_fts"].ok  # events_fts was populated explicitly by the parser


def _upgraded_case(tmp_path, monkeypatch) -> dict:
    case = _build_case(tmp_path, monkeypatch, created_at=1, migrate_to=1)
    assert upgrade_case_db(case["db"]).verified
    return case


def test_upgrade_report_fails_on_partially_missing_raw_index(tmp_path, monkeypatch):
    case = _upgraded_case(tmp_path, monkeypatch)
    victim = _raw_id(case["evidence_id"], 2)
    conn = sqlite3.connect(case["db"])
    try:
        conn.execute(
            "INSERT INTO raw_records_fts(raw_records_fts, rowid, raw_text) "
            "SELECT 'delete', rowid, raw_text FROM raw_records WHERE raw_record_id = ?",
            (victim,),
        )
        conn.commit()
    finally:
        conn.close()
    assert _raw_matches(case["db"], "password") == [_raw_id(case["evidence_id"], n) for n in (1, 3)]

    # An already-current database is still fully verified (no migration, no backup).
    report = upgrade_case_db(case["db"])
    assert report.applied_migrations == [] and report.backup is None
    assert not report.verified
    raw_issues = [i for i in report.issues if i.startswith("raw_records_fts:")]
    assert any("integrity-check (rank=1) failed" in i for i in raw_issues)
    assert any(f"8 document(s) indexed but content table 'raw_records' has {len(DEMO_LINES)}" in i for i in raw_issues)
    assert any("1/9 MATCH probe(s) failed" in i and victim in i for i in raw_issues)
    assert not any(i.startswith("events_fts:") for i in report.issues)
    fts = {c["table"]: c for c in report.fts_checks}
    assert fts["raw_records_fts"]["probes_passed"] == 8 and fts["events_fts"]["issues"] == []


def test_verifier_detects_stale_index_content(tmp_path, monkeypatch):
    """Index entries that no longer match the content table (same document count)."""
    case = _upgraded_case(tmp_path, monkeypatch)
    conn = sqlite3.connect(case["db"])
    try:
        rowid, text = conn.execute("SELECT rowid, raw_text FROM raw_records ORDER BY rowid LIMIT 1").fetchone()
        conn.execute(
            "INSERT INTO raw_records_fts(raw_records_fts, rowid, raw_text) VALUES ('delete', ?, ?)", (rowid, text)
        )
        conn.execute("INSERT INTO raw_records_fts(rowid, raw_text) VALUES (?, 'unrelated tampered tokens')", (rowid,))
        conn.commit()
        checks = {c.table: c for c in verify_fts_indexes(conn)}
    finally:
        conn.close()
    raw = checks["raw_records_fts"]
    assert raw.indexed_documents == raw.content_rows  # counts alone would pass
    assert any("integrity-check (rank=1) failed" in i for i in raw.issues)
    assert any("MATCH probe(s) failed" in i for i in raw.issues)


def test_verifier_identifies_inconsistent_events_fts(tmp_path, monkeypatch):
    case = _upgraded_case(tmp_path, monkeypatch)
    conn = sqlite3.connect(case["db"])
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(events_fts)")]
        col_list = ", ".join(cols)
        rowid = conn.execute("SELECT rowid FROM events ORDER BY rowid LIMIT 1").fetchone()[0]
        conn.execute(
            f"INSERT INTO events_fts(events_fts, rowid, {col_list}) "
            f"SELECT 'delete', rowid, {col_list} FROM events WHERE rowid = ?",
            (rowid,),
        )
        conn.commit()
        checks = {c.table: c for c in verify_fts_indexes(conn)}
    finally:
        conn.close()
    assert checks["raw_records_fts"].ok
    ev = checks["events_fts"]
    assert not ev.ok
    assert all(i.startswith("events_fts:") for i in ev.issues)
    assert any("does not match its content table 'events'" in i for i in ev.issues)
    assert any("MATCH probe(s) failed against 'events'" in i for i in ev.issues)


# ---------------------------------------------------------------------------
# Real case database (copied; original must not change)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not (REAL_CASE / "case.db").is_file(), reason="real case CASE-3E876C3B not present")
def test_real_case_copy_upgrades_with_search_and_hashes_preserved(tmp_path):
    originals = [p for p in REAL_CASE.rglob("*") if p.is_file() and "backups" not in p.relative_to(REAL_CASE).parts]
    hashes_before = {p: _sha256(p) for p in originals}

    work = tmp_path / REAL_CASE.name
    shutil.copytree(REAL_CASE, work, ignore=shutil.ignore_patterns("backups"))
    db = work / "case.db"
    before = _table_snapshot(db)

    report = upgrade_case_db(db, backup_dir=tmp_path / "bk")
    assert report.verified, report.issues
    assert _version(db) == 7
    _assert_preserved(before, _table_snapshot(db))
    assert all(c["issues"] == [] and c["integrity"] == "ok" for c in report.fts_checks)

    conn = sqlite3.connect(db)
    try:
        evidence = conn.execute("SELECT evidence_id, object_hash FROM evidence_files").fetchall()
    finally:
        conn.close()
    assert evidence
    for evidence_id, object_hash in evidence:
        assert _sha256(get_evidence_path(work, evidence_id)) == object_hash
    ev = evidence[0][0]
    assert _raw_matches(db, "password") == [_raw_id(ev, n) for n in PASSWORD_LINES]

    assert {p: _sha256(p) for p in originals} == hashes_before, "original case files were modified"
