"""
Explicit, verified upgrade of existing case databases to the current schema.

Migrations are only applied automatically when a case is first created
(`initialize_case_db`). Existing case databases are upgraded *explicitly* with
this module — never implicitly at application startup — because a case
database is forensic evidence and every structural change must be
backed up, verified and reversible.

Workflow (`upgrade_case_db`):
    1. Back up the live database with SQLite's online backup API (consistent
       even with an active WAL), convert the copy to a single self-contained
       file, verify it (`PRAGMA integrity_check`) and record its SHA-256.
    2. Apply pending migrations (each is atomic; a failure rolls back and
       leaves the database at its previous version).
    3. Verify the upgraded database: integrity check, foreign-key check,
       schema verification, unchanged row counts for every table that
       existed before the upgrade, and FTS5 index verification
       (`verify_fts_indexes`).

FTS5 verification never relies on row counts of the FTS table itself: for an
external-content table (content = '...'), ``SELECT COUNT(*)``/``SELECT rowid``
read the *content* table, so they report "populated" even when the search index
is empty. Instead each index is checked with
``INSERT INTO t(t, rank) VALUES('integrity-check', 1)`` (which compares the index
against the content table), its ``*_docsize`` shadow table, and real MATCH
queries for terms taken from the source rows, asserting that the expected
record IDs are returned.

`dry_run=True` performs steps 2-3 on a temporary copy and never touches the
original. `restore_case_db` puts a verified backup back in place (after taking
a safety backup of the current state).

Command line:
    python -m app.cases.upgrade --case CASE-ID [--dry-run]
    python -m app.cases.upgrade --db path/to/case.db [--dry-run] [--backup-dir DIR]

Run it while the API server is stopped: migrations take the write lock, but
an upgrade should not interleave with live writes to the same case.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.cases.database import (
    SCHEMA_VERSION,
    MigrationError,
    close_case_db,
    get_case_db_path,
    open_case_db,
    run_migrations,
    verify_schema,
)
from app.config import SAFE_ID_REGEX, get_cases_dir

logger = logging.getLogger(__name__)


class CaseUpgradeError(Exception):
    """Raised when a case database cannot be safely upgraded, verified or restored."""


@dataclass
class BackupInfo:
    path: str
    sha256: str
    size_bytes: int
    schema_version: int
    integrity: str


@dataclass
class UpgradeReport:
    db_path: str
    dry_run: bool
    from_version: int
    to_version: int
    target_version: int
    applied_migrations: List[int] = field(default_factory=list)
    backup: Optional[BackupInfo] = None
    row_counts_before: Dict[str, int] = field(default_factory=dict)
    row_counts_after: Dict[str, int] = field(default_factory=dict)
    fts_checks: List[dict] = field(default_factory=list)
    verified: bool = False
    issues: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _connect_plain(path: Path, read_only: bool = False) -> sqlite3.Connection:
    """A plain connection without the case-database pragmas (used for copies)."""
    if read_only:
        return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    return sqlite3.connect(str(path))


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Highest applied migration version, or 0 when untracked."""
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0]) if row and row[0] is not None else 0


_FTS5_SHADOW_SUFFIXES = ("_data", "_idx", "_docsize", "_config", "_content")


def _table_row_counts(conn: sqlite3.Connection) -> Dict[str, int]:
    """
    Row counts for every regular data table.

    Virtual tables, SQLite internals and FTS5 shadow tables (``<fts>_data``,
    ``_idx``, ``_docsize``, ``_config``, ``_content``) are excluded: shadow tables
    are index internals that a rebuild legitimately changes, and are verified by
    `verify_fts_indexes` instead.
    """
    fts_names = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE 'CREATE VIRTUAL TABLE%'"
        ).fetchall()
    }
    shadow = {f + s for f in fts_names for s in _FTS5_SHADOW_SUFFIXES}
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' AND sql NOT LIKE 'CREATE VIRTUAL TABLE%' ORDER BY name"
        ).fetchall()
        if r[0] not in shadow
    ]
    counts: Dict[str, int] = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        counts[name] = int(conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
    return counts


def _copy_database(src_path: Path, dst_path: Path) -> None:
    """
    Copy a live SQLite database consistently via the online backup API and make
    the copy a single self-contained file (rollback-journal mode, no -wal/-shm).
    """
    if dst_path.exists():
        raise CaseUpgradeError(f"Refusing to overwrite existing file: {dst_path}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src = _connect_plain(src_path, read_only=True)
    try:
        dst = _connect_plain(dst_path)
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()


def _inspect_copy(path: Path) -> BackupInfo:
    conn = _connect_plain(path, read_only=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        version = get_schema_version(conn)
    finally:
        conn.close()
    return BackupInfo(
        path=str(path),
        sha256=_sha256_file(path),
        size_bytes=path.stat().st_size,
        schema_version=version,
        integrity=str(integrity),
    )


# ---------------------------------------------------------------------------
# FTS5 index verification
# ---------------------------------------------------------------------------

#: Default number of source rows probed with MATCH queries per FTS index.
DEFAULT_FTS_PROBES = 50

_PROBE_TOKEN_RE = re.compile(r"[A-Za-z0-9]{3,}")


@dataclass
class FTSIndexCheck:
    """Verification result for one FTS5 table."""

    table: str
    content_table: Optional[str]
    content_rowid: str
    columns: List[str]
    content_rows: Optional[int] = None
    indexed_documents: Optional[int] = None
    integrity: str = "not run"
    probes_run: int = 0
    probes_passed: int = 0
    probe_samples: List[dict] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _fts_option(create_sql: str, name: str) -> Optional[str]:
    """Value of an FTS5 option (e.g. content, content_rowid) in a CREATE VIRTUAL TABLE statement."""
    pattern = r"\b" + name + r"""\s*=\s*(?:'([^']*)'|"([^"]*)"|([A-Za-z_][A-Za-z0-9_]*))"""
    m = re.search(pattern, create_sql, flags=re.IGNORECASE)
    if not m:
        return None
    return next(g for g in m.groups() if g is not None)


def _fts_tables(conn: sqlite3.Connection) -> List[Tuple[str, str]]:
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' "
        "AND sql LIKE 'CREATE VIRTUAL TABLE%' AND lower(sql) LIKE '%using fts5%' ORDER BY name"
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def _fts_integrity_check(conn: sqlite3.Connection, table: str, content_table: Optional[str]) -> str:
    """
    Run FTS5's integrity-check. For an external-content table ``rank = 1`` makes it
    also compare the index against the content table (an empty or stale index
    fails with SQLITE_CORRUPT_VTAB). Returns "ok" or the error text.
    """
    q = _q(table)
    if content_table:
        sql = f"INSERT INTO {q}({q}, rank) VALUES ('integrity-check', 1)"
    else:
        sql = f"INSERT INTO {q}({q}) VALUES ('integrity-check')"
    was_in_tx = conn.in_transaction
    try:
        conn.execute(sql)
        return "ok"
    except sqlite3.DatabaseError as exc:
        return f"{type(exc).__name__}: {exc}"
    finally:
        # The command writes nothing, but the sqlite3 module opens an implicit
        # transaction for INSERT; close it unless the caller already had one.
        if not was_in_tx and conn.in_transaction:
            conn.rollback()


def _probe_offsets(total: int, max_probes: int) -> List[int]:
    """Evenly spaced 0-based OFFSETs into the content table ordered by rowid (always incl. first and last)."""
    if total <= 0 or max_probes <= 0:
        return []
    if total <= max_probes:
        return list(range(total))
    step = total / max_probes
    return sorted({min(total - 1, int(i * step)) for i in range(max_probes)} | {total - 1})


def _check_fts_index(conn: sqlite3.Connection, table: str, create_sql: str, max_probes: int) -> FTSIndexCheck:
    content_table = _fts_option(create_sql, "content") or None
    content_rowid = _fts_option(create_sql, "content_rowid") or "rowid"
    columns = [r[1] for r in conn.execute(f"PRAGMA table_info({_q(table)})").fetchall()]
    check = FTSIndexCheck(table=table, content_table=content_table, content_rowid=content_rowid, columns=columns)

    # 1. FTS5 integrity-check (rank = 1: index vs. external content).
    check.integrity = _fts_integrity_check(conn, table, content_table)
    if check.integrity != "ok":
        if content_table:
            check.issues.append(
                f"{table}: FTS5 integrity-check (rank=1) failed - the search index does not match "
                f"its content table '{content_table}' ({check.integrity})"
            )
        else:
            check.issues.append(f"{table}: FTS5 integrity-check failed ({check.integrity})")

    # Source of the indexed text: the external content table, or the FTS table itself.
    source = content_table or table
    source_rowid = content_rowid if content_table else "rowid"
    try:
        check.content_rows = int(conn.execute(f"SELECT COUNT(*) FROM {_q(source)}").fetchone()[0])
    except sqlite3.DatabaseError as exc:
        check.issues.append(f"{table}: content table '{source}' is not readable ({exc})")
        return check

    # 2. Shadow-table document count (the index itself, not the content table).
    try:
        check.indexed_documents = int(
            conn.execute(f"SELECT COUNT(*) FROM {_q(table + '_docsize')}").fetchone()[0]
        )
    except sqlite3.DatabaseError:
        check.indexed_documents = None  # columnsize=0: no docsize shadow table
    if check.indexed_documents is not None and check.indexed_documents != check.content_rows:
        check.issues.append(
            f"{table}: {check.indexed_documents} document(s) indexed but content table "
            f"'{source}' has {check.content_rows} row(s)"
        )

    # 3. MATCH probes: a term taken from each sampled source row must find that row.
    pk_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({_q(source)})").fetchall() if r[5] == 1]
    id_expr = _q(pk_cols[0]) if content_table and len(pk_cols) == 1 else "NULL"
    select_cols = ", ".join(_q(c) for c in columns)
    misses: List[str] = []
    for offset in _probe_offsets(check.content_rows, max_probes):
        row = conn.execute(
            f"SELECT {_q(source_rowid)}, {id_expr}, {select_cols} FROM {_q(source)} "
            f"ORDER BY {_q(source_rowid)} LIMIT 1 OFFSET ?",
            (offset,),
        ).fetchone()
        if row is None:
            continue
        rowid, record_id = row[0], row[1]
        text = " ".join(str(v) for v in row[2:] if v is not None)
        tokens = _PROBE_TOKEN_RE.findall(text)
        if not tokens:
            continue
        term = max(tokens, key=len)
        found = conn.execute(
            f"SELECT 1 FROM {_q(table)} WHERE {_q(table)} MATCH ? AND rowid = ?",
            ('"' + term + '"', rowid),
        ).fetchone() is not None
        check.probes_run += 1
        expected = record_id if record_id is not None else f"rowid {rowid}"
        if found:
            check.probes_passed += 1
        else:
            misses.append(f"MATCH '{term}' did not return {expected}")
        if len(check.probe_samples) < 5:
            check.probe_samples.append({"term": term, "expected": expected, "found": found})
    if misses:
        shown = "; ".join(misses[:5]) + (f"; ... (+{len(misses) - 5} more)" if len(misses) > 5 else "")
        check.issues.append(
            f"{table}: {len(misses)}/{check.probes_run} MATCH probe(s) failed against '{source}': {shown}"
        )
    return check


def verify_fts_indexes(conn: sqlite3.Connection, *, max_probes: int = DEFAULT_FTS_PROBES) -> List[FTSIndexCheck]:
    """
    Verify every FTS5 table in a case database.

    Per table: FTS5 integrity-check (``rank = 1`` for external-content tables,
    comparing the index with its content table), the ``*_docsize`` shadow-table
    document count against the content row count, and up to ``max_probes`` MATCH
    queries, each for a term taken from a source row, which must return that
    row's record ID. Row counts of the FTS table itself are never used as
    evidence of indexing.

    The connection must be writable (the integrity-check is issued as an INSERT
    command, which writes nothing).
    """
    return [_check_fts_index(conn, name, sql, max_probes) for name, sql in _fts_tables(conn)]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def backup_case_db(db_path: str | Path, backup_dir: Optional[str | Path] = None, label: str = "backup") -> BackupInfo:
    """
    Create a verified, self-contained backup of a case database.

    The backup is written to ``<backup_dir or <case_dir>/backups>/case.db.<label>-<UTC>.bak``.

    Raises:
        CaseUpgradeError: If the source is missing or the backup fails verification.
    """
    db_path = Path(db_path)
    if not db_path.is_file():
        raise CaseUpgradeError(f"Case database not found: {db_path}")
    target_dir = Path(backup_dir) if backup_dir else db_path.parent / "backups"
    backup_path = target_dir / f"{db_path.name}.{label}-{_utc_stamp()}.bak"

    _copy_database(db_path, backup_path)
    info = _inspect_copy(backup_path)
    if info.integrity != "ok":
        raise CaseUpgradeError(f"Backup failed integrity check ({info.integrity}): {backup_path}")
    logger.info("Case database backup written: %s (sha256=%s)", backup_path, info.sha256)
    return info


def _verify_upgraded(conn: sqlite3.Connection, before: Dict[str, int], report: UpgradeReport) -> None:
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        report.issues.append(f"integrity_check: {integrity}")
    fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        report.issues.append(f"foreign_key_check: {len(fk_errors)} violation(s)")
    schema = verify_schema(conn)
    if not schema["valid"]:
        report.issues.extend(f"schema: {i}" for i in schema.get("issues", []))
    if schema["schema_version"] != SCHEMA_VERSION:
        report.issues.append(f"schema_version {schema['schema_version']} != {SCHEMA_VERSION}")

    after = _table_row_counts(conn)
    report.row_counts_after = after
    for table, count in before.items():
        if table == "schema_migrations":
            continue
        if table not in after:
            report.issues.append(f"table '{table}' disappeared")
        elif after[table] != count:
            report.issues.append(f"row count changed for '{table}': {count} -> {after[table]}")

    fts_checks = verify_fts_indexes(conn)
    report.fts_checks = [asdict(c) for c in fts_checks]
    for check in fts_checks:
        report.issues.extend(check.issues)

    report.verified = not report.issues


def _migrate_and_verify(db_path: Path, report: UpgradeReport) -> None:
    conn = open_case_db(db_path)
    try:
        report.from_version = get_schema_version(conn)
        before = _table_row_counts(conn)
        report.row_counts_before = before
        try:
            report.applied_migrations = run_migrations(conn)
        except MigrationError as exc:
            report.issues.append(f"migration failed: {exc}")
            report.to_version = get_schema_version(conn)
            report.verified = False
            return
        report.to_version = get_schema_version(conn)
        _verify_upgraded(conn, before, report)
    finally:
        close_case_db(conn)


def upgrade_case_db(
    db_path: str | Path,
    *,
    backup_dir: Optional[str | Path] = None,
    dry_run: bool = False,
) -> UpgradeReport:
    """
    Upgrade one case database to SCHEMA_VERSION with backup and verification.

    With ``dry_run=True`` the upgrade runs against a temporary copy; the original
    database is never opened for writing.

    Returns:
        UpgradeReport. ``report.verified`` is True only when the upgraded database
        passed every check. A failed migration leaves the database at its previous
        version (migrations are atomic) and the backup in place for restoration.

    Raises:
        CaseUpgradeError: If the database is missing or the backup cannot be created/verified.
    """
    db_path = Path(db_path)
    if not db_path.is_file():
        raise CaseUpgradeError(f"Case database not found: {db_path}")

    report = UpgradeReport(
        db_path=str(db_path),
        dry_run=dry_run,
        from_version=0,
        to_version=0,
        target_version=SCHEMA_VERSION,
    )

    if dry_run:
        work_dir = Path(tempfile.mkdtemp(prefix="fl-upgrade-dryrun-"))
        try:
            copy_path = work_dir / db_path.name
            _copy_database(db_path, copy_path)
            _migrate_and_verify(copy_path, report)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return report

    # Determine whether there is anything to do before taking a backup.
    probe = _connect_plain(db_path, read_only=True)
    try:
        current = get_schema_version(probe)
    finally:
        probe.close()
    if current >= SCHEMA_VERSION:
        report.from_version = report.to_version = current
        conn = open_case_db(db_path)
        try:
            before = _table_row_counts(conn)
            report.row_counts_before = before
            _verify_upgraded(conn, before, report)
        finally:
            close_case_db(conn)
        return report

    report.backup = backup_case_db(db_path, backup_dir, label=f"pre-v{SCHEMA_VERSION}")
    _migrate_and_verify(db_path, report)
    if report.verified:
        logger.info("Upgraded %s from v%s to v%s", db_path, report.from_version, report.to_version)
    else:
        logger.error("Upgrade of %s did not verify: %s (backup: %s)", db_path, report.issues, report.backup.path)
    return report


def restore_case_db(db_path: str | Path, backup_path: str | Path, *, safety_backup_dir: Optional[str | Path] = None) -> BackupInfo:
    """
    Restore a case database from a verified backup.

    The current state is first saved as a safety backup, then the backup's pages
    are copied over the live database with the online backup API.

    Returns:
        BackupInfo of the safety backup taken before restoring.

    Raises:
        CaseUpgradeError: If the backup is missing or fails its integrity check, or
        the restored database does not match the backup's schema version.
    """
    db_path = Path(db_path)
    backup_path = Path(backup_path)
    if not backup_path.is_file():
        raise CaseUpgradeError(f"Backup not found: {backup_path}")
    source_info = _inspect_copy(backup_path)
    if source_info.integrity != "ok":
        raise CaseUpgradeError(f"Backup failed integrity check ({source_info.integrity}); not restoring.")

    safety = backup_case_db(db_path, safety_backup_dir, label="pre-restore")

    src = _connect_plain(backup_path, read_only=True)
    try:
        dst = sqlite3.connect(str(db_path))
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = WAL")
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()

    check = _connect_plain(db_path, read_only=True)
    try:
        restored_version = get_schema_version(check)
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if integrity != "ok" or restored_version != source_info.schema_version:
        raise CaseUpgradeError(
            f"Restore verification failed (integrity={integrity}, version={restored_version}); "
            f"pre-restore state saved at {safety.path}"
        )
    logger.info("Restored %s from %s (safety backup: %s)", db_path, backup_path, safety.path)
    return safety


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Explicitly upgrade a ForensicLens case database.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--case", help="Case ID under the configured cases directory")
    target.add_argument("--db", help="Path to a case.db file")
    parser.add_argument("--dry-run", action="store_true", help="Upgrade a temporary copy only")
    parser.add_argument("--backup-dir", help="Directory for the pre-upgrade backup")
    args = parser.parse_args(argv)

    if args.case:
        if not SAFE_ID_REGEX.match(args.case) or ".." in args.case:
            parser.error("invalid case id")
        db_path = get_case_db_path(get_cases_dir(), args.case)
    else:
        db_path = Path(args.db)

    report = upgrade_case_db(db_path, backup_dir=args.backup_dir, dry_run=args.dry_run)
    print(json.dumps(report.to_dict(), indent=2))
    return 0 if report.verified else 1


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    sys.exit(_main())
