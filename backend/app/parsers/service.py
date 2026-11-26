"""
Evidence processing service for ForensicLens.

Orchestrates deterministic parser resolution, reading from immutable evidence storage,
executing BaseParser implementations, and persisting normalized records and events
via ParserPersistenceService while maintaining strict case isolation and idempotency.
"""

from __future__ import annotations

import inspect
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.cases.database import close_case_db, open_case_db
from app.evidence.storage import get_evidence_path
from app.parsers.persistence import (
    AlreadyPersistedError,
    CaseNotFoundError,
    EvidenceNotFoundError,
    ParserPersistenceService,
    PersistenceError,
    ReferentialIntegrityError,
)
from app.parsers.registry import ParserRegistry, UnknownParserError, default_registry

logger = logging.getLogger(__name__)


class EvidenceProcessingError(Exception):
    """Base exception for evidence processing failures."""


class UnsupportedParserError(EvidenceProcessingError):
    """Raised when no registered parser is available for the evidence format."""


class EvidenceArtifactNotFoundError(EvidenceProcessingError):
    """Raised when the immutable storage artifact is missing on disk."""


@dataclass(frozen=True)
class ProcessResult:
    """Structured summary of evidence parsing and persistence."""

    case_id: str
    evidence_id: str
    parser_name: str
    parser_version: Optional[str]
    raw_records_count: int
    events_count: int
    unparsed_records_count: int
    status: str
    error_summary: Optional[str] = None


def _set_failure_status_unless_persisted(
    conn: sqlite3.Connection, case_id: str, evidence_id: str, status: str
) -> bool:
    """
    Record a failure status (FAILED / UNSUPPORTED) for this processing attempt —
    but never over a persisted parse result.

    A request's own persistence is atomic, so if raw records exist for the
    evidence they belong to a concurrent request that succeeded; its committed
    status is authoritative. Single statement, so the guard and the write are
    atomic. Returns False (nothing written) when a persisted result exists.
    """
    cur = conn.execute(
        """
        UPDATE evidence_files
        SET parser_status = ?
        WHERE case_id = ? AND evidence_id = ?
          AND NOT EXISTS (
              SELECT 1 FROM raw_records WHERE case_id = ? AND evidence_id = ?
          )
        """,
        (status, case_id, evidence_id, case_id, evidence_id),
    )
    conn.commit()
    return cur.rowcount > 0


def _already_processed(case_id: str, evidence_id: str) -> AlreadyPersistedError:
    return AlreadyPersistedError(
        f"Evidence '{evidence_id}' in case '{case_id}' has already been processed."
    )


def _detect_format_from_sample(sample: str) -> Optional[str]:
    """Deterministically detect parser format from leading artifact content."""
    stripped = sample.lstrip()
    if not stripped:
        return None
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    if not lines:
        return None
    first = lines[0]

    # JSON / JSONL
    if first.startswith("{"):
        return "JSON"

    # Apache/Nginx CLF or Combined Log
    if re.match(r'^\S+\s+\S+\s+\S+\s+\[[^\]]+\]\s+"[A-Z]+\s+', first):
        return "APACHE"

    # OpenSSH / Linux auth log markers
    if any(marker in sample for marker in ("sshd", "Failed password", "Accepted password", "pam_unix", "sudo:")):
        return "OPENSSH"

    # CSV with comma-separated header containing timestamp/event/message/ip columns
    if "," in first and len(first.split(",")) >= 3:
        header_cols = {c.strip().lower() for c in first.split(",")}
        if header_cols & {"timestamp", "time", "ts", "datetime", "event_type", "src_ip", "message", "user"}:
            return "CSV"

    # General BSD or ISO syslog header
    if re.match(
        r"^(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}|\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})\s+\S+",
        first,
    ):
        return "SYSLOG"

    return None


def process_evidence(
    case_dir: str | Path,
    case_id: str,
    evidence_id: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
    parser_name_or_format: Optional[str] = None,
    registry: Optional[ParserRegistry] = None,
    reference_time: Optional[datetime] = None,
    assumed_tz: Optional[str] = None,
) -> ProcessResult:
    """
    Process an ingested, immutable evidence artifact through the parser pipeline.

    Workflow:
    1. Verify case and evidence existence and ownership.
    2. Check idempotency (prevent duplicate parsing).
    3. Determine and resolve parser deterministically from ParserRegistry.
    4. Mark parser_status as 'PROCESSING'.
    5. Read and parse from immutable storage path (<case_dir>/evidence/objects/<evidence_id>).
    6. Persist raw_records, events, and update events_fts atomically via ParserPersistenceService.
    7. Return structured processing summary.

    Args:
        case_dir: Root directory of the case (containing case.db and evidence/).
        case_id: Target case identifier.
        evidence_id: Target evidence file identifier.
        conn: Optional existing sqlite3 database connection.
        parser_name_or_format: Optional explicit parser name (e.g. 'openssh') or format ('OPENSSH').
        registry: Optional custom ParserRegistry instance (defaults to global default_registry).

    Returns:
        ProcessResult summarizing parsed lines, events, and final status.
    """
    case_dir = Path(case_dir)
    db_path = case_dir / "case.db"
    close_on_exit = False

    if conn is None:
        conn = open_case_db(db_path)
        close_on_exit = True

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        # 1. Verify case existence
        case_row = conn.execute(
            "SELECT case_id FROM cases WHERE case_id = ?",
            (case_id,),
        ).fetchone()
        if not case_row:
            raise CaseNotFoundError(f"Case '{case_id}' not found in database.")

        # 2. Verify evidence existence and case ownership
        ev_row = conn.execute(
            """
            SELECT evidence_id, case_id, original_name, format, parser_status
            FROM evidence_files
            WHERE evidence_id = ?
            """,
            (evidence_id,),
        ).fetchone()

        if not ev_row:
            raise EvidenceNotFoundError(
                f"Evidence '{evidence_id}' not found in database."
            )

        if ev_row["case_id"] != case_id:
            raise ReferentialIntegrityError(
                f"Evidence '{evidence_id}' belongs to case '{ev_row['case_id']}', "
                f"not requested case '{case_id}'."
            )

        # 3. Check duplicate / idempotency boundary
        existing_raw_count = conn.execute(
            "SELECT COUNT(*) FROM raw_records WHERE case_id = ? AND evidence_id = ?",
            (case_id, evidence_id),
        ).fetchone()[0]

        if existing_raw_count > 0:
            raise AlreadyPersistedError(
                f"Evidence '{evidence_id}' in case '{case_id}' has already been processed "
                f"({existing_raw_count} raw records present)."
            )

        # 4. Resolve parser deterministically
        reg = registry or default_registry
        format_candidate = (parser_name_or_format or ev_row["format"] or "").strip()

        # Heuristic format fallback for generic, text, or extensionless logs
        if format_candidate.upper() in ("TXT", "UNKNOWN", "GENERIC", ""):
            orig_name = ev_row["original_name"].lower()
            sniffed: Optional[str] = None
            try:
                artifact_path = get_evidence_path(case_dir, evidence_id)
                if artifact_path.exists():
                    with open(artifact_path, "r", encoding="utf-8", errors="ignore") as f:
                        sample = f.read(2048)
                    sniffed = _detect_format_from_sample(sample)
            except Exception as ex:
                logger.debug("Content sniffing failed for %s: %s", evidence_id, ex)

            if sniffed:
                format_candidate = sniffed
            elif "auth" in orig_name or "ssh" in orig_name:
                format_candidate = "OPENSSH"
            elif orig_name.endswith(".json") or orig_name.endswith(".jsonl") or orig_name.endswith(".ndjson"):
                format_candidate = "JSON"
            elif orig_name.endswith(".csv"):
                format_candidate = "CSV"

        try:
            parser = reg.get(format_candidate)
        except UnknownParserError:
            # Mark evidence as UNSUPPORTED in database (never over a persisted result)
            if not _set_failure_status_unless_persisted(conn, case_id, evidence_id, "UNSUPPORTED"):
                raise _already_processed(case_id, evidence_id)

            return ProcessResult(
                case_id=case_id,
                evidence_id=evidence_id,
                parser_name=format_candidate or "UNKNOWN",
                parser_version=None,
                raw_records_count=0,
                events_count=0,
                unparsed_records_count=0,
                status="UNSUPPORTED",
                error_summary=f"No registered parser available for format '{format_candidate}'",
            )

        # 5. Mark status as PROCESSING — only if no parse result exists yet. The
        #    step-3 check is not atomic with this write: a concurrent request for the
        #    same evidence may have persisted (and set PARSED/PARTIAL) in between.
        #    Making the update conditional in a single statement ensures a losing
        #    request never overwrites a completed status with PROCESSING.
        cur = conn.execute(
            """
            UPDATE evidence_files
            SET parser_status = 'PROCESSING'
            WHERE case_id = ? AND evidence_id = ?
              AND NOT EXISTS (
                  SELECT 1 FROM raw_records WHERE case_id = ? AND evidence_id = ?
              )
            """,
            (case_id, evidence_id, case_id, evidence_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise _already_processed(case_id, evidence_id)

        # 6. Verify immutable storage artifact exists
        storage_path = get_evidence_path(case_dir, evidence_id)
        if not storage_path.is_file():
            _set_failure_status_unless_persisted(conn, case_id, evidence_id, "FAILED")
            raise EvidenceArtifactNotFoundError(
                f"Immutable evidence artifact not found on disk: {storage_path}"
            )

        # 7. Execute parser (forwarding optional timestamp metadata to parsers that accept it)
        try:
            parse_sig = inspect.signature(parser.parse)
            parse_kwargs: dict = {"evidence_id": evidence_id}
            if "reference_time" in parse_sig.parameters and reference_time is not None:
                parse_kwargs["reference_time"] = reference_time
            if "assumed_tz" in parse_sig.parameters and assumed_tz is not None:
                parse_kwargs["assumed_tz"] = assumed_tz
            parse_result = parser.parse(storage_path, **parse_kwargs)
        except Exception as pe:
            if not _set_failure_status_unless_persisted(conn, case_id, evidence_id, "FAILED"):
                raise _already_processed(case_id, evidence_id) from pe
            return ProcessResult(
                case_id=case_id,
                evidence_id=evidence_id,
                parser_name=parser.parser_name,
                parser_version=parser.parser_version,
                raw_records_count=0,
                events_count=0,
                unparsed_records_count=0,
                status="FAILED",
                error_summary=f"Parser execution failed: {pe}",
            )

        # 8. Persist parsed output atomically
        try:
            persistence_service = ParserPersistenceService(data_dir=case_dir.parent.parent)
            persist_res = persistence_service.persist_parse_result(
                case_id=case_id,
                parse_result=parse_result,
                conn=conn,
            )
        except AlreadyPersistedError:
            # A concurrent request for the same evidence persisted first (the
            # persistence layer re-checks atomically under its write lock). That
            # result is complete and authoritative: leave its status untouched and
            # surface a conflict (HTTP 409) instead of marking the evidence FAILED.
            raise
        except Exception as pse:
            if not _set_failure_status_unless_persisted(conn, case_id, evidence_id, "FAILED"):
                # Another request's result was persisted meanwhile; keep it.
                raise _already_processed(case_id, evidence_id) from pse
            raise PersistenceError(f"Persistence transaction failed: {pse}") from pse

        error_summary = None
        if parse_result.unparsed_lines > 0:
            error_summary = f"{parse_result.unparsed_lines} unparsed or unrecognized lines"

        return ProcessResult(
            case_id=case_id,
            evidence_id=evidence_id,
            parser_name=parse_result.parser_name,
            parser_version=parse_result.parser_version,
            raw_records_count=parse_result.total_lines,
            events_count=persist_res.events_count,
            unparsed_records_count=parse_result.unparsed_lines,
            status=persist_res.parser_status,
            error_summary=error_summary,
        )

    finally:
        if close_on_exit:
            close_case_db(conn)
