"""
Claim Slot Compiler & Typed Predicate Verification Engine (FR-28, FR-29).

Compiles atomic claims into typed evidence slots (`claim_slots` table) and
executes read-only deterministic SQL predicates (`EXISTS`, `COUNT`,
`ATTRIBUTE_EQ`, `TIME_ORDER`, `SEQUENCE`) using strict allowlists and
`open_case_db_readonly` (`PRAGMA query_only = ON`).
"""

from __future__ import annotations

import hashlib
import sqlite3
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.cases.database import close_case_db, get_case_db_path, open_case_db, open_case_db_readonly
from app.config import get_cases_dir
from app.correlation.sessions import parse_timestamp_to_seconds
from app.verification.schemas import Claim, VerificationStatus

COMPILER_VERSION = "compiler-v1.0.0"


class PredicateOp(str, Enum):
    EXISTS = "EXISTS"
    COUNT = "COUNT"
    ATTRIBUTE_EQ = "ATTRIBUTE_EQ"
    TIME_ORDER = "TIME_ORDER"
    SEQUENCE = "SEQUENCE"


ALLOWED_ATTR_COLUMNS = {
    "event_type": "e.event_type",
    "severity": "e.severity",
    "user_value": "e.user_value",
    "src_ip": "e.src_ip",
    "src_ip_scope": "e.src_ip_scope",
    "host": "e.host",
    "source": "e.source",
    "process": "e.process",
    "command_value": "e.command_value",
}


class PredicateSpec(BaseModel):
    """Typed declarative predicate specification compiled from claims or submitted directly."""

    model_config = ConfigDict(populate_by_name=True)

    predicate_type: PredicateOp = Field(..., alias="predicateType")
    event_type: Optional[str] = Field(None, alias="eventType")
    user_value: Optional[str] = Field(None, alias="userValue")
    src_ip: Optional[str] = Field(None, alias="srcIp")
    host: Optional[str] = Field(None)
    attribute_name: Optional[str] = Field(None, alias="attributeName")
    expected_value: Optional[str] = Field(None, alias="expectedValue")
    comparator: Literal["eq", "gte", "lte", "gt", "lt"] = "eq"
    expected_count: Optional[int] = Field(None, alias="expectedCount", ge=0)
    first_event_id: Optional[str] = Field(None, alias="firstEventId")
    second_event_id: Optional[str] = Field(None, alias="secondEventId")
    sequence_event_types: list[str] = Field(default_factory=list, alias="sequenceEventTypes")
    within_seconds: Optional[float] = Field(None, alias="withinSeconds", gt=0.0)
    raw_record_id: Optional[str] = Field(None, alias="rawRecordId")
    event_id: Optional[str] = Field(None, alias="eventId")


def _slot_id(claim_id: str, slot_name: str, token: str) -> str:
    digest = hashlib.sha256(f"{claim_id}|{slot_name}|{token}".encode("utf-8")).hexdigest()[:16].upper()
    return f"CSLOT_{digest}"


def _build_filtered_where(case_id: str, spec: PredicateSpec) -> tuple[str, list[Any]]:
    clauses = ["e.case_id = ?"]
    params: list[Any] = [case_id]
    if spec.event_type:
        clauses.append("e.event_type = ?")
        params.append(spec.event_type.strip().upper())
    if spec.user_value:
        clauses.append("LOWER(e.user_value) = LOWER(?)")
        params.append(spec.user_value.strip())
    if spec.src_ip:
        clauses.append("e.src_ip = ?")
        params.append(spec.src_ip.strip())
    if spec.host:
        clauses.append("LOWER(e.host) = LOWER(?)")
        params.append(spec.host.strip())
    if spec.raw_record_id:
        clauses.append("e.raw_record_id = ?")
        params.append(spec.raw_record_id.strip())
    if spec.event_id:
        clauses.append("e.event_id = ?")
        params.append(spec.event_id.strip())
    return " AND ".join(clauses), params


def _resolve_entity_id(conn: sqlite3.Connection, case_id: str, entity_type: str, token: str) -> Optional[str]:
    try:
        row = conn.execute(
            """
            SELECT entity_id FROM entities
            WHERE case_id = ? AND entity_type = ? AND LOWER(canonical_value) = LOWER(?)
            LIMIT 1
            """,
            (case_id, entity_type, token.strip()),
        ).fetchone()
        return row["entity_id"] if row else None
    except sqlite3.OperationalError:
        return None


class VerificationCompiler:
    """
    Compiles atomic claims into typed `claim_slots` and evaluates typed SQL predicates
    strictly via read-only database connections.
    """

    def compile_claim_slots(self, conn: sqlite3.Connection, case_id: str, claim: Claim) -> list[dict[str, Any]]:
        """
        Resolve and persist claim slots into `claim_slots` table cleanly.
        """
        conn.row_factory = sqlite3.Row
        cited_event_ids = [ref.event_id for ref in claim.evidence_references if ref.event_id]
        cited_raw_ids = [ref.raw_record_id for ref in claim.evidence_references if ref.raw_record_id]

        anchor_event_id: Optional[str] = cited_event_ids[0] if cited_event_ids else None
        if not anchor_event_id and cited_raw_ids:
            row = conn.execute(
                "SELECT event_id FROM events WHERE case_id = ? AND raw_record_id = ? LIMIT 1",
                (case_id, cited_raw_ids[0]),
            ).fetchone()
            if row:
                anchor_event_id = row["event_id"]

        candidate_slots: list[tuple[str, str, Optional[str]]] = [
            ("subject", "USER", claim.subject),
            ("source_ip", "IP", claim.source_ip),
            ("object", "PROCESS", claim.object),
            ("timestamp_claimed", "TIMESTAMP", claim.timestamp_claimed),
        ]

        compiled: list[dict[str, Any]] = []
        for slot_name, entity_type, token in candidate_slots:
            if not token or not str(token).strip():
                continue
            tok = str(token).strip()
            resolved_ent = _resolve_entity_id(conn, case_id, entity_type, tok) if entity_type != "TIMESTAMP" else None

            # Verify slot token against persisted events
            matched_event_id = anchor_event_id
            resolution_status = "UNKNOWN_TOKEN"
            if slot_name == "subject":
                r = conn.execute(
                    "SELECT event_id FROM events WHERE case_id = ? AND LOWER(user_value) = LOWER(?) LIMIT 1",
                    (case_id, tok),
                ).fetchone()
                if r:
                    matched_event_id = matched_event_id or r["event_id"]
                    resolution_status = "RESOLVED"
            elif slot_name == "source_ip":
                r = conn.execute(
                    "SELECT event_id FROM events WHERE case_id = ? AND src_ip = ? LIMIT 1",
                    (case_id, tok),
                ).fetchone()
                if r:
                    matched_event_id = matched_event_id or r["event_id"]
                    resolution_status = "RESOLVED"
            elif slot_name == "object":
                r = conn.execute(
                    """
                    SELECT event_id FROM events
                    WHERE case_id = ? AND (LOWER(process) = LOWER(?) OR LOWER(command_value) LIKE LOWER(?) OR LOWER(resource) = LOWER(?))
                    LIMIT 1
                    """,
                    (case_id, tok, f"%{tok}%", tok),
                ).fetchone()
                if r:
                    matched_event_id = matched_event_id or r["event_id"]
                    resolution_status = "RESOLVED"
            elif slot_name == "timestamp_claimed":
                r = conn.execute(
                    "SELECT event_id FROM events WHERE case_id = ? AND (timestamp_utc = ? OR timestamp_original = ?) LIMIT 1",
                    (case_id, tok, tok),
                ).fetchone()
                if r:
                    matched_event_id = matched_event_id or r["event_id"]
                    resolution_status = "RESOLVED"

            slot_id = _slot_id(claim.claim_id, slot_name, tok)
            compiled.append(
                {
                    "claim_slot_id": slot_id,
                    "claim_id": claim.claim_id,
                    "slot_name": slot_name,
                    "entity_type": entity_type,
                    "token": tok,
                    "event_id": matched_event_id,
                    "resolved_entity_id": resolved_ent,
                    "resolution_status": resolution_status,
                    "is_checked": 1,
                }
            )

        # Persist only if parent claim row exists in `claims` table
        parent_exists = conn.execute(
            "SELECT 1 FROM claims WHERE claim_id = ? AND case_id = ?",
            (claim.claim_id, case_id),
        ).fetchone()
        if parent_exists and compiled:
            with conn:
                conn.execute("DELETE FROM claim_slots WHERE claim_id = ?", (claim.claim_id,))
                for cs in compiled:
                    conn.execute(
                        """
                        INSERT INTO claim_slots (
                            claim_slot_id, claim_id, slot_name, entity_type, token,
                            event_id, resolved_entity_id, resolution_status, is_checked
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cs["claim_slot_id"],
                            cs["claim_id"],
                            cs["slot_name"],
                            cs["entity_type"],
                            cs["token"],
                            cs["event_id"],
                            cs["resolved_entity_id"],
                            cs["resolution_status"],
                            cs["is_checked"],
                        ),
                    )
        return compiled

    def evaluate_predicate(
        self,
        case_id: str,
        spec: PredicateSpec,
        *,
        data_dir: Optional[str | Path] = None,
    ) -> dict[str, Any]:
        """
        Evaluate a typed predicate in strict read-only SQL mode (`PRAGMA query_only = ON`).
        """
        cases_dir = Path(data_dir) if data_dir else get_cases_dir()
        db_path = get_case_db_path(cases_dir, case_id)
        if not db_path.is_file():
            raise FileNotFoundError(f"Case database '{case_id}' not found.")

        conn = open_case_db_readonly(db_path)
        try:
            conn.row_factory = sqlite3.Row
            return self._evaluate_on_conn(conn, case_id, spec)
        finally:
            close_case_db(conn)

    def _evaluate_on_conn(self, conn: sqlite3.Connection, case_id: str, spec: PredicateSpec) -> dict[str, Any]:
        op = spec.predicate_type
        where_sql, params = _build_filtered_where(case_id, spec)

        if op == PredicateOp.EXISTS:
            rows = conn.execute(
                f"SELECT event_id, raw_record_id, timestamp_utc, event_type, user_value, src_ip FROM events e WHERE {where_sql} LIMIT 25",
                params,
            ).fetchall()
            status = VerificationStatus.SUPPORTED if len(rows) > 0 else VerificationStatus.INSUFFICIENT_EVIDENCE
            return {
                "predicateType": op.value,
                "status": status.value,
                "matchedCount": len(rows),
                "matchedRows": [dict(r) for r in rows],
                "explanation": f"EXISTS matched {len(rows)} case event(s)." if rows else "No matching events exist in case DB.",
                "compilerVersion": COMPILER_VERSION,
            }

        if op == PredicateOp.COUNT:
            actual = int(conn.execute(f"SELECT COUNT(*) FROM events e WHERE {where_sql}", params).fetchone()[0])
            exp = spec.expected_count if spec.expected_count is not None else 1
            comp = spec.comparator
            passed = (
                (comp == "eq" and actual == exp)
                or (comp == "gte" and actual >= exp)
                or (comp == "lte" and actual <= exp)
                or (comp == "gt" and actual > exp)
                or (comp == "lt" and actual < exp)
            )
            status = VerificationStatus.SUPPORTED if passed else VerificationStatus.CONTRADICTED
            return {
                "predicateType": op.value,
                "status": status.value,
                "actualCount": actual,
                "expectedCount": exp,
                "comparator": comp,
                "matchedRows": [],
                "explanation": f"Observed count {actual} {'satisfies' if passed else 'contradicts'} {comp} {exp}.",
                "compilerVersion": COMPILER_VERSION,
            }

        if op == PredicateOp.ATTRIBUTE_EQ:
            attr = (spec.attribute_name or "").strip()
            if attr not in ALLOWED_ATTR_COLUMNS:
                raise ValueError(f"Attribute '{spec.attribute_name}' is not in predicate column allowlist.")
            col_sql = ALLOWED_ATTR_COLUMNS[attr]
            rows = conn.execute(
                f"SELECT event_id, {col_sql} AS observed_value FROM events e WHERE {where_sql} LIMIT 50",
                params,
            ).fetchall()
            if not rows:
                return {
                    "predicateType": op.value,
                    "status": VerificationStatus.INSUFFICIENT_EVIDENCE.value,
                    "matchedRows": [],
                    "explanation": "No target events found to evaluate ATTRIBUTE_EQ.",
                    "compilerVersion": COMPILER_VERSION,
                }
            expected = (spec.expected_value or "").strip().lower()
            matching = [dict(r) for r in rows if str(r["observed_value"] or "").strip().lower() == expected]
            contradicting = [dict(r) for r in rows if str(r["observed_value"] or "").strip().lower() != expected]
            if matching and not contradicting:
                status = VerificationStatus.SUPPORTED
            elif contradicting:
                status = VerificationStatus.CONTRADICTED
            else:
                status = VerificationStatus.INSUFFICIENT_EVIDENCE
            return {
                "predicateType": op.value,
                "status": status.value,
                "attributeName": attr,
                "expectedValue": spec.expected_value,
                "matchedRows": matching,
                "contradictingRows": contradicting,
                "explanation": f"{len(matching)} matched, {len(contradicting)} differed for {attr} == '{spec.expected_value}'.",
                "compilerVersion": COMPILER_VERSION,
            }

        if op == PredicateOp.TIME_ORDER:
            if not spec.first_event_id or not spec.second_event_id:
                raise ValueError("TIME_ORDER requires firstEventId and secondEventId.")
            r1 = conn.execute(
                "SELECT event_id, COALESCE(timestamp_utc, timestamp_original) AS ts FROM events WHERE case_id = ? AND event_id = ?",
                (case_id, spec.first_event_id),
            ).fetchone()
            r2 = conn.execute(
                "SELECT event_id, COALESCE(timestamp_utc, timestamp_original) AS ts FROM events WHERE case_id = ? AND event_id = ?",
                (case_id, spec.second_event_id),
            ).fetchone()
            if not r1 or not r2:
                return {
                    "predicateType": op.value,
                    "status": VerificationStatus.INSUFFICIENT_EVIDENCE.value,
                    "explanation": "One or both event IDs for TIME_ORDER were not found in this case.",
                    "compilerVersion": COMPILER_VERSION,
                }
            s1 = parse_timestamp_to_seconds(r1["ts"])
            s2 = parse_timestamp_to_seconds(r2["ts"])
            if s1 is None or s2 is None:
                return {
                    "predicateType": op.value,
                    "status": VerificationStatus.INSUFFICIENT_EVIDENCE.value,
                    "explanation": "Cannot verify TIME_ORDER because one or both events lack parseable timestamps.",
                    "compilerVersion": COMPILER_VERSION,
                }
            delta = s2 - s1
            within_ok = spec.within_seconds is None or delta <= spec.within_seconds
            passed = delta >= 0 and within_ok
            return {
                "predicateType": op.value,
                "status": (VerificationStatus.SUPPORTED if passed else VerificationStatus.CONTRADICTED).value,
                "deltaSeconds": round(delta, 3),
                "matchedRows": [dict(r1), dict(r2)],
                "explanation": f"Event order delta is {round(delta, 3)}s ({'valid' if passed else 'violated'}).",
                "compilerVersion": COMPILER_VERSION,
            }

        if op == PredicateOp.SEQUENCE:
            if len(spec.sequence_event_types) < 2:
                raise ValueError("SEQUENCE predicate requires at least two event types.")
            rows = conn.execute(
                f"""
                SELECT event_id, event_type, COALESCE(timestamp_utc, timestamp_original) AS ts, user_value, src_ip
                FROM events e
                WHERE {where_sql}
                ORDER BY COALESCE(timestamp_utc, timestamp_original) ASC, event_id ASC
                """,
                params,
            ).fetchall()
            wanted = [t.strip().upper() for t in spec.sequence_event_types]
            seq_rows: list[dict[str, Any]] = []
            idx = 0
            for r in rows:
                sec = parse_timestamp_to_seconds(r["ts"])
                if sec is None:
                    continue
                if (r["event_type"] or "").upper() == wanted[idx]:
                    d = dict(r)
                    d["_sec"] = sec
                    seq_rows.append(d)
                    idx += 1
                    if idx == len(wanted):
                        break
            if idx < len(wanted):
                return {
                    "predicateType": op.value,
                    "status": VerificationStatus.INSUFFICIENT_EVIDENCE.value,
                    "matchedRows": [{k: v for k, v in r.items() if k != "_sec"} for r in seq_rows],
                    "explanation": f"Matched {idx}/{len(wanted)} sequence stages.",
                    "compilerVersion": COMPILER_VERSION,
                }
            span = seq_rows[-1]["_sec"] - seq_rows[0]["_sec"]
            within_ok = spec.within_seconds is None or span <= spec.within_seconds
            return {
                "predicateType": op.value,
                "status": (VerificationStatus.SUPPORTED if within_ok else VerificationStatus.CONTRADICTED).value,
                "spanSeconds": round(span, 3),
                "matchedRows": [{k: v for k, v in r.items() if k != "_sec"} for r in seq_rows],
                "explanation": f"Observed full sequence over {round(span, 3)}s.",
                "compilerVersion": COMPILER_VERSION,
            }

        raise ValueError(f"Unsupported predicate type '{op}'.")
