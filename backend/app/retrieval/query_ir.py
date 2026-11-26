"""
Constrained Query Intermediate Representation (Query IR) & Safe Executor (FR-27).

Compiles natural-language investigative queries into schema-validated structured
Query IR JSON with strict field, operator, and sorting allowlists. Rejects raw SQL
and executes strictly parameterized SQLite queries scoped to a single `case_id`.
"""

from __future__ import annotations

import ipaddress
import re
import sqlite3
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ALLOWED_SORT_FIELDS = {
    "timestamp": "COALESCE(e.timestamp_utc, e.timestamp_original)",
    "severity": "e.severity",
    "event_type": "e.event_type",
    "record_no": "r.record_no",
}

ALLOWED_EVENT_TYPES = {
    "AUTH_FAILURE",
    "AUTH_SUCCESS",
    "SESSION_OPENED",
    "SESSION_CLOSED",
    "PROCESS_EXECUTION",
    "PRIVILEGE_ESCALATION",
    "NETWORK_CONNECTION",
    "FILE_ACCESS",
    "ACCOUNT_MODIFICATION",
    "HTTP_REQUEST",
    "SYSTEM_EVENT",
}

ALLOWED_SEVERITIES = {"INFO", "WARNING", "ERROR", "CRITICAL"}
ALLOWED_IP_SCOPES = {"PUBLIC", "PRIVATE", "LOOPBACK", "LINK_LOCAL", "CGNAT", "DOCUMENTATION", "RESERVED", "UNKNOWN"}

_FORBIDDEN_SQL_RE = re.compile(
    r"(?:;\s*|\bUNION\b|\bDROP\b|\bDELETE\b|\bINSERT\b|\bUPDATE\b|\bALTER\b|\bATTACH\b|\bPRAGMA\b|--|/\*|\*/)",
    re.IGNORECASE,
)


class QueryIntent(str, Enum):
    EVENT_FILTER = "EVENT_FILTER"
    AGGREGATE_COUNT = "AGGREGATE_COUNT"
    TIMELINE_SLICE = "TIMELINE_SLICE"
    EVIDENCE_SEARCH = "EVIDENCE_SEARCH"
    HYBRID_INVESTIGATION = "HYBRID_INVESTIGATION"


class QueryIRFilters(BaseModel):
    """Allowlisted filter fields for deterministic case-scoped SQL execution."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    event_types: list[str] = Field(default_factory=list, alias="eventTypes", max_length=10)
    severities: list[str] = Field(default_factory=list, max_length=5)
    user_value: Optional[str] = Field(None, alias="userValue", max_length=128)
    src_ip: Optional[str] = Field(None, alias="srcIp", max_length=64)
    src_ip_scope: Optional[str] = Field(None, alias="srcIpScope", max_length=32)
    host: Optional[str] = Field(None, max_length=128)
    source: Optional[str] = Field(None, max_length=64)
    evidence_id: Optional[str] = Field(None, alias="evidenceId", max_length=64)
    from_time: Optional[str] = Field(None, alias="fromTime", max_length=64)
    to_time: Optional[str] = Field(None, alias="toTime", max_length=64)
    keywords: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("event_types")
    @classmethod
    def _validate_event_types(cls, vals: list[str]) -> list[str]:
        out: list[str] = []
        for v in vals:
            uv = v.strip().upper()
            if uv not in ALLOWED_EVENT_TYPES:
                raise ValueError(f"Unsupported event_type '{v}' in Query IR.")
            out.append(uv)
        return out

    @field_validator("severities")
    @classmethod
    def _validate_severities(cls, vals: list[str]) -> list[str]:
        out: list[str] = []
        for v in vals:
            uv = v.strip().upper()
            if uv not in ALLOWED_SEVERITIES:
                raise ValueError(f"Unsupported severity '{v}' in Query IR.")
            out.append(uv)
        return out

    @field_validator("src_ip_scope")
    @classmethod
    def _validate_scope(cls, val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        uv = val.strip().upper()
        if uv not in ALLOWED_IP_SCOPES:
            raise ValueError(f"Unsupported src_ip_scope '{val}' in Query IR.")
        return uv

    @field_validator("src_ip")
    @classmethod
    def _validate_ip(cls, val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        ipaddress.ip_address(val.strip())
        return str(ipaddress.ip_address(val.strip()))

    @model_validator(mode="after")
    def _reject_sql_injection_tokens(self) -> "QueryIRFilters":
        for text_field in (self.user_value, self.host, self.source, self.evidence_id, self.from_time, self.to_time):
            if text_field and _FORBIDDEN_SQL_RE.search(text_field):
                raise ValueError("Forbidden SQL syntax detected inside Query IR filter value.")
        for kw in self.keywords:
            if _FORBIDDEN_SQL_RE.search(kw):
                raise ValueError("Forbidden SQL syntax detected inside Query IR keyword.")
        return self


class QueryIR(BaseModel):
    """Schema-validated Constrained Query Intermediate Representation."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    version: Literal["1.0"] = "1.0"
    original_query: str = Field(..., alias="originalQuery", min_length=1, max_length=1000)
    intent: QueryIntent = QueryIntent.HYBRID_INVESTIGATION
    filters: QueryIRFilters = Field(default_factory=QueryIRFilters)
    group_by: Optional[Literal["event_type", "user_value", "src_ip", "host", "source", "severity"]] = Field(
        None, alias="groupBy"
    )
    sort_by: Literal["timestamp", "severity", "event_type", "record_no"] = Field("timestamp", alias="sortBy")
    sort_order: Literal["ASC", "DESC"] = Field("ASC", alias="sortOrder")
    limit: int = Field(50, ge=1, le=200)

    @model_validator(mode="after")
    def _reject_raw_sql_query(self) -> "QueryIR":
        # Reject raw SQL statements typed directly as queries when formatted as executable SQL
        low = self.original_query.strip()
        if re.match(r"^(SELECT|DROP|DELETE|INSERT|UPDATE|ALTER|PRAGMA|ATTACH)\b", low, re.IGNORECASE) and (
            ";" in low or " FROM " in low.upper() or " TABLE " in low.upper()
        ):
            raise ValueError("Direct raw SQL queries are rejected; Query IR permits only structured forensic intent.")
        return self


_IP_EXTRACT_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
_USER_HINT_RE = re.compile(r"\b(?:for\s+user|for\s+account|user|account|for|by)\s+([A-Za-z0-9_.\\@-]{2,40})\b", re.IGNORECASE)
_STOP_USER_TOKENS = {
    "the", "all", "this", "that", "any", "root_or", "failed", "invalid",
    "password", "ssh", "ip", "events", "logs", "user", "users", "account",
    "accounts", "host", "hosts", "login", "logins",
}


def compile_nl_to_query_ir(query_text: str, *, limit: int = 50) -> QueryIR:
    """
    Deterministically translate a natural-language forensic query into constrained Query IR.
    Raises ValueError if raw SQL injection patterns are submitted.
    """
    cleaned = (query_text or "").strip()
    if not cleaned:
        raise ValueError("Query text cannot be empty.")

    if re.match(r"^(SELECT|DROP|DELETE|INSERT|UPDATE|ALTER|PRAGMA|ATTACH)\b", cleaned, re.IGNORECASE) and (
        ";" in cleaned or " FROM " in cleaned.upper() or " TABLE " in cleaned.upper()
    ):
        raise ValueError("Direct raw SQL is prohibited; submit a natural-language forensic question.")

    low = cleaned.lower()

    # Intent classification
    intent = QueryIntent.HYBRID_INVESTIGATION
    group_by: Optional[str] = None
    if any(w in low for w in ("how many", "count", "summary", "breakdown", "top ", "distribution")):
        intent = QueryIntent.AGGREGATE_COUNT
        if "ip" in low:
            group_by = "src_ip"
        elif "user" in low:
            group_by = "user_value"
        elif "host" in low:
            group_by = "host"
        else:
            group_by = "event_type"
    elif any(w in low for w in ("timeline", "chronological", "sequence", "when did")):
        intent = QueryIntent.TIMELINE_SLICE

    event_types: list[str] = []
    if any(w in low for w in ("failed", "brute", "invalid user", "denied", "failure")):
        event_types.append("AUTH_FAILURE")
    if any(w in low for w in ("accepted", "successful login", "logged in", "succeeded")):
        event_types.append("AUTH_SUCCESS")
    if any(w in low for w in ("sudo", "privilege", "escalat", "command")):
        event_types.append("PROCESS_EXECUTION")
    if any(w in low for w in ("session opened", "session_start")):
        event_types.append("SESSION_OPENED")
    if any(w in low for w in ("session closed", "disconnect", "logout")):
        event_types.append("SESSION_CLOSED")

    severities: list[str] = []
    if "critical" in low:
        severities.append("CRITICAL")
    elif "warning" in low or "warn" in low:
        severities.append("WARNING")

    src_ip: Optional[str] = None
    ip_match = _IP_EXTRACT_RE.search(cleaned)
    if ip_match:
        try:
            src_ip = str(ipaddress.ip_address(ip_match.group(1)))
        except ValueError:
            src_ip = None

    src_ip_scope: Optional[str] = None
    if "public ip" in low or "external ip" in low:
        src_ip_scope = "PUBLIC"
    elif "private ip" in low or "internal ip" in low:
        src_ip_scope = "PRIVATE"

    user_val: Optional[str] = None
    for m in _USER_HINT_RE.finditer(cleaned):
        cand = m.group(1).strip(".,;:\"'()")
        if cand.lower() not in _STOP_USER_TOKENS and not _IP_EXTRACT_RE.match(cand):
            user_val = cand
            break

    # Extract meaningful fallback keywords avoiding punctuation
    stop = {
        "show", "find", "list", "get", "what", "which", "when", "where", "all",
        "the", "and", "for", "from", "with", "into", "about", "events", "logs",
        "did", "how", "many", "between", "during", "any", "user", "users",
    }
    keywords: list[str] = []
    for tok in re.findall(r"[A-Za-z0-9_.:/-]{3,32}", low):
        if tok not in stop and not _FORBIDDEN_SQL_RE.search(tok) and tok != src_ip:
            if tok not in keywords:
                keywords.append(tok)
        if len(keywords) >= 5:
            break

    return QueryIR(
        originalQuery=cleaned,
        intent=intent,
        filters=QueryIRFilters(
            eventTypes=event_types,
            severities=severities,
            userValue=user_val,
            srcIp=src_ip,
            srcIpScope=src_ip_scope,
            keywords=keywords,
        ),
        groupBy=group_by,  # type: ignore[arg-type]
        limit=max(1, min(limit, 200)),
    )


def execute_query_ir(
    conn: sqlite3.Connection,
    case_id: str,
    ir: QueryIR,
) -> dict[str, Any]:
    """
    Execute a validated QueryIR safely using purely parameterized SQL bound to `case_id`.
    """
    conn.row_factory = sqlite3.Row
    f = ir.filters

    where_clauses: list[str] = ["e.case_id = ?"]
    params: list[Any] = [case_id]

    if f.event_types:
        placeholders = ",".join("?" for _ in f.event_types)
        where_clauses.append(f"e.event_type IN ({placeholders})")
        params.extend(f.event_types)

    if f.severities:
        placeholders = ",".join("?" for _ in f.severities)
        where_clauses.append(f"e.severity IN ({placeholders})")
        params.extend(f.severities)

    if f.user_value:
        where_clauses.append("LOWER(e.user_value) = LOWER(?)")
        params.append(f.user_value)

    if f.src_ip:
        where_clauses.append("e.src_ip = ?")
        params.append(f.src_ip)

    if f.src_ip_scope:
        where_clauses.append("e.src_ip_scope = ?")
        params.append(f.src_ip_scope)

    if f.host:
        where_clauses.append("LOWER(e.host) = LOWER(?)")
        params.append(f.host)

    if f.source:
        where_clauses.append("LOWER(e.source) = LOWER(?)")
        params.append(f.source)

    if f.evidence_id:
        where_clauses.append("e.evidence_id = ?")
        params.append(f.evidence_id)

    if f.from_time:
        where_clauses.append("COALESCE(e.timestamp_utc, e.timestamp_original) >= ?")
        params.append(f.from_time)

    if f.to_time:
        where_clauses.append("COALESCE(e.timestamp_utc, e.timestamp_original) <= ?")
        params.append(f.to_time)

    if f.keywords and not (f.event_types or f.user_value or f.src_ip):
        kw_clauses = []
        for kw in f.keywords:
            kw_clauses.append("(LOWER(e.message) LIKE ? OR LOWER(r.raw_text) LIKE ?)")
            like_kw = f"%{kw.lower()}%"
            params.extend([like_kw, like_kw])
        where_clauses.append("(" + " OR ".join(kw_clauses) + ")")

    where_sql = " AND ".join(where_clauses)
    sort_expr = ALLOWED_SORT_FIELDS[ir.sort_by]
    order_dir = ir.sort_order

    select_sql = f"""
        SELECT
            e.event_id, e.evidence_id, e.raw_record_id,
            COALESCE(e.timestamp_utc, e.timestamp_original) AS timestamp,
            e.event_type, e.severity, e.user_value, e.src_ip, e.src_ip_scope,
            e.host, e.source, e.command_value, e.message, e.line_number,
            r.record_no, r.raw_text
        FROM events e
        LEFT JOIN raw_records r ON e.raw_record_id = r.raw_record_id AND e.case_id = r.case_id
        WHERE {where_sql}
        ORDER BY {sort_expr} {order_dir}, e.event_id {order_dir}
        LIMIT ?
    """
    rows = conn.execute(select_sql, [*params, ir.limit]).fetchall()

    aggregates: list[dict[str, Any]] = []
    if ir.group_by:
        agg_col_map = {
            "event_type": "e.event_type",
            "user_value": "e.user_value",
            "src_ip": "e.src_ip",
            "host": "e.host",
            "source": "e.source",
            "severity": "e.severity",
        }
        col_sql = agg_col_map[ir.group_by]
        agg_sql = f"""
            SELECT COALESCE({col_sql}, 'UNKNOWN') AS group_key, COUNT(*) AS cnt
            FROM events e
            LEFT JOIN raw_records r ON e.raw_record_id = r.raw_record_id AND e.case_id = r.case_id
            WHERE {where_sql}
            GROUP BY group_key
            ORDER BY cnt DESC, group_key ASC
            LIMIT 50
        """
        agg_rows = conn.execute(agg_sql, params).fetchall()
        aggregates = [{"key": r["group_key"], "count": int(r["cnt"])} for r in agg_rows]

    return {
        "caseId": case_id,
        "queryIR": ir.model_dump(by_alias=True),
        "totalMatched": len(rows),
        "items": [dict(r) for r in rows],
        "aggregates": aggregates,
        "sqlTemplate": select_sql.strip(),
        "parameterized": True,
    }
