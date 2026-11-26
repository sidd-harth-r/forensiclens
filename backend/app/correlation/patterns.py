"""
Temporal Sequence & Forensic Pattern Matching Engine (FR-25).

Supports configurable multi-step temporal sequence detection ("A followed by B
within T seconds", equality constraints on user/src_ip/host, built-in forensic
presets, out-of-order sorting, missing-timestamp tracking, duplicate handling,
and session-boundary awareness).
"""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.correlation.sessions import parse_timestamp_to_seconds


class PatternStep(BaseModel):
    """Single step predicate in a temporal sequence pattern."""
    event_type: Optional[str] = Field(None, alias="eventType", description="Exact event_type match or comma-separated options")
    severity: Optional[str] = Field(None, description="Optional severity filter")
    source: Optional[str] = Field(None, description="Optional log source filter")
    command_contains: Optional[str] = Field(None, alias="commandContains", description="Optional case-insensitive command substring")
    min_count: int = Field(1, alias="minCount", ge=1, le=100, description="Minimum consecutive or windowed occurrences for this step")


class PatternDetectRequest(BaseModel):
    """Request to run a preset or custom temporal pattern detection against a case."""
    preset: Optional[str] = Field(
        None,
        description="Preset name: BRUTE_FORCE_THEN_SUCCESS | AUTH_THEN_PRIV_ESC | FAILURE_BURST | CROSS_SOURCE_PIVOT",
    )
    steps: Optional[list[PatternStep]] = Field(None, description="Custom ordered sequence steps")
    within_seconds: float = Field(300.0, alias="withinSeconds", gt=0.0, le=86400.0 * 30)
    equality_fields: list[str] = Field(
        default_factory=lambda: ["user_value"],
        alias="equalityFields",
        description="Fields required to match across steps (e.g. user_value, src_ip, host)",
    )
    deduplicate_identical: bool = Field(
        True,
        alias="deduplicateIdentical",
        description="Collapse consecutive duplicate events with identical timestamp, event_type, and message",
    )
    allow_cross_session: bool = Field(
        True,
        alias="allowCrossSession",
        description="Whether matches spanning different reconstructed sessions are allowed and annotated",
    )

    model_config = {"populate_by_name": True}


PRESET_DEFINITIONS: dict[str, dict[str, Any]] = {
    "BRUTE_FORCE_THEN_SUCCESS": {
        "steps": [
            PatternStep(eventType="AUTH_FAILURE", minCount=2),
            PatternStep(eventType="AUTH_SUCCESS", minCount=1),
        ],
        "default_equality": ["src_ip"],
        "default_within_seconds": 600.0,
        "description": "Repeated authentication failures followed by authentication success within window.",
    },
    "AUTH_THEN_PRIV_ESC": {
        "steps": [
            PatternStep(eventType="AUTH_SUCCESS", minCount=1),
            PatternStep(eventType="PRIVILEGE_ESCALATION,PROCESS_EXECUTION", minCount=1),
        ],
        "default_equality": ["user_value"],
        "default_within_seconds": 900.0,
        "description": "Successful login followed by privilege escalation / sudo execution by same user.",
    },
    "FAILURE_BURST": {
        "steps": [
            PatternStep(eventType="AUTH_FAILURE", minCount=3),
        ],
        "default_equality": ["src_ip"],
        "default_within_seconds": 120.0,
        "description": "Burst of >=3 authentication failures from a single source IP within window.",
    },
    "CROSS_SOURCE_PIVOT": {
        "steps": [
            PatternStep(eventType=None, minCount=1),
            PatternStep(eventType=None, minCount=1),
        ],
        "default_equality": ["user_value"],
        "default_within_seconds": 600.0,
        "require_distinct_sources": True,
        "description": "Activity by the same entity across distinct log sources within time window.",
    },
}


def _matches_step(ev: dict[str, Any], step: PatternStep) -> bool:
    if step.event_type:
        allowed = {t.strip().upper() for t in step.event_type.split(",") if t.strip()}
        if (ev.get("event_type") or "").upper() not in allowed:
            return False
    if step.severity:
        if (ev.get("severity") or "").upper() != step.severity.strip().upper():
            return False
    if step.source:
        if (ev.get("source") or "").lower() != step.source.strip().lower():
            return False
    if step.command_contains:
        cmd = (ev.get("command_value") or ev.get("message") or "").lower()
        if step.command_contains.lower() not in cmd:
            return False
    return True


def _fingerprint_event(ev: dict[str, Any]) -> str:
    payload = "|".join(
        [
            str(ev.get("timestamp_utc") or ev.get("timestamp_original") or ""),
            str(ev.get("event_type") or ""),
            str(ev.get("user_value") or ""),
            str(ev.get("src_ip") or ""),
            str(ev.get("message") or ""),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_session_lookup(conn: sqlite3.Connection, case_id: str) -> dict[str, str]:
    """Map event_id -> session_id if sessions were persisted for the case."""
    try:
        rows = conn.execute(
            """
            SELECT se.event_id, se.session_id
            FROM session_events se
            JOIN sessions s ON se.session_id = s.session_id
            WHERE s.case_id = ?
            """,
            (case_id,),
        ).fetchall()
        return {str(r["event_id"]): str(r["session_id"]) for r in rows}
    except sqlite3.OperationalError:
        return {}


def detect_temporal_patterns(
    conn: sqlite3.Connection,
    case_id: str,
    request: PatternDetectRequest,
) -> dict[str, Any]:
    """
    Execute deterministic temporal sequence matching over persisted case events.
    """
    require_distinct_sources = False
    equality_fields = list(request.equality_fields)
    within_seconds = float(request.within_seconds)
    steps: list[PatternStep]

    if request.preset:
        preset_key = request.preset.strip().upper()
        if preset_key not in PRESET_DEFINITIONS:
            raise ValueError(f"Unsupported pattern preset '{request.preset}'.")
        defn = PRESET_DEFINITIONS[preset_key]
        steps = defn["steps"]
        require_distinct_sources = bool(defn.get("require_distinct_sources", False))
        if not request.equality_fields or request.equality_fields == ["user_value"]:
            equality_fields = list(defn["default_equality"])
    elif request.steps and len(request.steps) >= 1:
        steps = list(request.steps)
        preset_key = "CUSTOM"
    else:
        raise ValueError("Either 'preset' or at least one step in 'steps' must be provided.")

    conn.row_factory = sqlite3.Row
    raw_rows = conn.execute(
        """
        SELECT event_id, evidence_id, source, host, timestamp_utc, timestamp_original,
               timestamp_confidence, event_type, severity, user_value, src_ip,
               command_value, message, line_number
        FROM events
        WHERE case_id = ?
        """,
        (case_id,),
    ).fetchall()

    session_lookup = _load_session_lookup(conn, case_id)

    timed_events: list[dict[str, Any]] = []
    skipped_no_ts: list[str] = []
    out_of_order_swaps = 0

    prev_file_ts: dict[str, float] = {}
    for row in raw_rows:
        d = dict(row)
        ts_val = d.get("timestamp_utc") or d.get("timestamp_original")
        sec = parse_timestamp_to_seconds(ts_val)
        if sec is None:
            skipped_no_ts.append(d["event_id"])
            continue
        ev_id_file = str(d.get("evidence_id") or "")
        if ev_id_file in prev_file_ts and sec < prev_file_ts[ev_id_file]:
            out_of_order_swaps += 1
        prev_file_ts[ev_id_file] = sec
        d["_ts_sec"] = sec
        d["_ts_iso"] = ts_val
        d["_session_id"] = session_lookup.get(d["event_id"])
        timed_events.append(d)

    # Sort deterministically by timestamp, then event_id
    timed_events.sort(key=lambda e: (e["_ts_sec"], e["event_id"]))

    # Optional deduplication of consecutive identical events
    duplicates_collapsed = 0
    if request.deduplicate_identical and timed_events:
        deduped: list[dict[str, Any]] = []
        seen_fp: set[str] = set()
        for ev in timed_events:
            fp = _fingerprint_event(ev)
            if fp in seen_fp:
                duplicates_collapsed += 1
                continue
            seen_fp.add(fp)
            deduped.append(ev)
        events_stream = deduped
    else:
        events_stream = timed_events

    allowed_eq_cols = {"user_value", "src_ip", "host", "source", "evidence_id"}
    clean_eq = [f for f in equality_fields if f in allowed_eq_cols]

    # Partition stream by equality tuple (or single partition if no equality fields)
    partitions: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for ev in events_stream:
        if clean_eq:
            vals = []
            missing_key = False
            for f in clean_eq:
                raw_v = ev.get(f)
                if not raw_v or not str(raw_v).strip():
                    missing_key = True
                    break
                vals.append(str(raw_v).strip().lower())
            if missing_key:
                continue
            key = tuple(vals)
        else:
            key = ("ALL",)
        partitions.setdefault(key, []).append(ev)

    matches: list[dict[str, Any]] = []
    seen_match_keys: set[tuple[str, ...]] = set()

    for key_tuple, stream in partitions.items():
        n = len(stream)
        for i in range(n):
            first_ev = stream[i]
            if not _matches_step(first_ev, steps[0]):
                continue

            # Greedily collect min_count occurrences of step 0 starting at i, then step 1..k-1
            matched_events: list[dict[str, Any]] = [first_ev]
            cursor = i + 1
            step_failed = False

            # Remaining count needed for step 0
            rem_0 = steps[0].min_count - 1
            while rem_0 > 0:
                found = False
                while cursor < n:
                    cand = stream[cursor]
                    cursor += 1
                    if (cand["_ts_sec"] - first_ev["_ts_sec"]) > within_seconds:
                        break
                    if _matches_step(cand, steps[0]):
                        matched_events.append(cand)
                        rem_0 -= 1
                        found = True
                        break
                if not found:
                    step_failed = True
                    break

            if step_failed:
                continue

            # Now match steps 1..len-1 in order within [first_ev._ts_sec, first_ev._ts_sec + within_seconds]
            for step in steps[1:]:
                needed = step.min_count
                while needed > 0:
                    found = False
                    while cursor < n:
                        cand = stream[cursor]
                        cursor += 1
                        if (cand["_ts_sec"] - first_ev["_ts_sec"]) > within_seconds:
                            break
                        if require_distinct_sources and cand.get("source") == matched_events[-1].get("source"):
                            continue
                        if _matches_step(cand, step):
                            matched_events.append(cand)
                            needed -= 1
                            found = True
                            break
                    if not found:
                        step_failed = True
                        break
                if step_failed:
                    break

            if step_failed:
                continue

            session_ids = {m["_session_id"] for m in matched_events if m.get("_session_id")}
            cross_session = len(session_ids) > 1
            if not request.allow_cross_session and cross_session:
                continue

            match_sig = tuple(m["event_id"] for m in matched_events)
            if match_sig in seen_match_keys:
                continue
            seen_match_keys.add(match_sig)

            span = round(max(0.0, matched_events[-1]["_ts_sec"] - matched_events[0]["_ts_sec"]), 3)
            matches.append(
                {
                    "patternName": preset_key,
                    "equalityKey": dict(zip(clean_eq, key_tuple)) if clean_eq else {},
                    "startTime": matched_events[0]["_ts_iso"],
                    "endTime": matched_events[-1]["_ts_iso"],
                    "spanSeconds": span,
                    "crossSession": cross_session,
                    "sessionIds": sorted(session_ids),
                    "matchedEventCount": len(matched_events),
                    "events": [
                        {
                            "eventId": m["event_id"],
                            "eventType": m["event_type"],
                            "source": m["source"],
                            "timestamp": m["_ts_iso"],
                            "userValue": m["user_value"],
                            "srcIp": m["src_ip"],
                            "host": m["host"],
                            "sessionId": m.get("_session_id"),
                            "message": m["message"],
                        }
                        for m in matched_events
                    ],
                }
            )

    return {
        "caseId": case_id,
        "pattern": preset_key,
        "withinSeconds": within_seconds,
        "equalityFields": clean_eq,
        "totalMatches": len(matches),
        "matches": matches,
        "diagnostics": {
            "totalCaseEvents": len(raw_rows),
            "timedEventsAnalyzed": len(events_stream),
            "skippedNoTimestampCount": len(skipped_no_ts),
            "outOfOrderEventsDetected": out_of_order_swaps,
            "duplicatesCollapsed": duplicates_collapsed,
        },
    }
