"""
Clock Skew, Log Gaps, Sequence Anomalies & Integrity Detection (FR-35).

Detects forensic timeline/file integrity anomalies:
- TIME_REVERSAL: timestamps moving backwards inside the same continuous log file
- LOG_GAP: unexpected temporal silence exceeding a configurable threshold
- INTER_SOURCE_CLOCK_SKEW: systematic offset across two log sources on shared anchors
- SEQUENCE_GAP: non-contiguous record_no / line_number jumps inside a log file
- TRUNCATED_OR_PARTIAL_FILE: failed/unparsed tail lines, zero-byte files, or encoding loss

Findings are persisted in `integrity_findings` and explicitly documented as
indicators for examiner review rather than automatic proof of tampering.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from app.correlation.sessions import parse_timestamp_to_seconds

DETECTOR_VERSION = "integrity-v1.0.0"


def _finding_id(case_id: str, evidence_id: Optional[str], finding_type: str, start_id: Optional[str], end_id: Optional[str]) -> str:
    raw = f"{case_id}|{evidence_id or ''}|{finding_type}|{start_id or ''}|{end_id or ''}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()
    return f"INT_{digest}"


def analyze_case_integrity(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    gap_threshold_seconds: float = 3600.0,
    skew_threshold_seconds: float = 60.0,
    persist: bool = True,
) -> dict[str, Any]:
    """
    Analyze all evidence files, raw records, and parsed events for integrity indicators.
    """
    conn.row_factory = sqlite3.Row
    now_utc = datetime.now(timezone.utc).isoformat()
    findings: list[dict[str, Any]] = []

    evidence_rows = conn.execute(
        """
        SELECT evidence_id, original_name, object_size_bytes, parser_status, total_lines, parsed_lines
        FROM evidence_files
        WHERE case_id = ?
        ORDER BY created_at ASC
        """,
        (case_id,),
    ).fetchall()

    for ev_file in evidence_rows:
        ev_id = ev_file["evidence_id"]
        orig_name = ev_file["original_name"]
        size_bytes = int(ev_file["object_size_bytes"] or 0)
        total_lines = int(ev_file["total_lines"] or 0)
        parsed_lines = int(ev_file["parsed_lines"] or 0)
        unparsed_lines = max(0, total_lines - parsed_lines)

        # 1. Truncated, empty, or failed parse detection
        if size_bytes == 0 or ev_file["parser_status"] == "FAILED":
            findings.append(
                {
                    "evidenceId": ev_id,
                    "findingType": "TRUNCATED_OR_PARTIAL_FILE",
                    "severity": "HIGH",
                    "startEventId": None,
                    "endEventId": None,
                    "details": {
                        "originalName": orig_name,
                        "sizeBytes": size_bytes,
                        "parserStatus": ev_file["parser_status"],
                        "reason": "Evidence artifact is zero bytes or failed parsing.",
                        "disclaimer": "Integrity indicator requiring examiner review; not proof of intentional tampering.",
                    },
                }
            )
        elif total_lines > 0 and unparsed_lines > 0:
            last_raw = conn.execute(
                """
                SELECT raw_record_id, record_no, line_number, raw_text, parse_status
                FROM raw_records
                WHERE case_id = ? AND evidence_id = ?
                ORDER BY record_no DESC
                LIMIT 1
                """,
                (case_id, ev_id),
            ).fetchone()
            last_text = (last_raw["raw_text"] if last_raw else "") or ""
            looks_truncated = (
                "\ufffd" in last_text
                or (last_raw is not None and last_raw["parse_status"] in ("UNPARSED", "FAILED"))
            )
            if looks_truncated:
                findings.append(
                    {
                        "evidenceId": ev_id,
                        "findingType": "TRUNCATED_OR_PARTIAL_FILE",
                        "severity": "MEDIUM",
                        "startEventId": None,
                        "endEventId": None,
                        "details": {
                            "originalName": orig_name,
                            "parsedLines": parsed_lines,
                            "unparsedLines": unparsed_lines,
                            "trailingRecordNo": last_raw["record_no"] if last_raw else None,
                            "trailingLineNumber": last_raw["line_number"] if last_raw else None,
                            "reason": "Trailing record appears incomplete, unparsed, or contains replacement characters.",
                            "disclaimer": "Integrity indicator requiring examiner review; not proof of intentional tampering.",
                        },
                    }
                )

        # 2. Sequence gap detection in raw_records
        raw_seq_rows = conn.execute(
            """
            SELECT raw_record_id, record_no, line_number
            FROM raw_records
            WHERE case_id = ? AND evidence_id = ?
            ORDER BY record_no ASC
            """,
            (case_id, ev_id),
        ).fetchall()
        for prev_r, curr_r in zip(raw_seq_rows, raw_seq_rows[1:]):
            if int(curr_r["record_no"]) - int(prev_r["record_no"]) > 1:
                findings.append(
                    {
                        "evidenceId": ev_id,
                        "findingType": "SEQUENCE_GAP",
                        "severity": "MEDIUM",
                        "startEventId": None,
                        "endEventId": None,
                        "details": {
                            "originalName": orig_name,
                            "previousRecordNo": prev_r["record_no"],
                            "currentRecordNo": curr_r["record_no"],
                            "missingCount": int(curr_r["record_no"]) - int(prev_r["record_no"]) - 1,
                            "reason": "Non-contiguous raw record sequence numbers observed.",
                        },
                    }
                )

        # 3. Time reversals and large temporal log gaps inside single evidence file
        ev_events = conn.execute(
            """
            SELECT e.event_id, e.timestamp_utc, e.timestamp_original, e.line_number, r.record_no
            FROM events e
            LEFT JOIN raw_records r ON e.raw_record_id = r.raw_record_id
            WHERE e.case_id = ? AND e.evidence_id = ?
            ORDER BY COALESCE(r.record_no, e.line_number, 0) ASC, e.created_at ASC
            """,
            (case_id, ev_id),
        ).fetchall()

        prev_timed: Optional[tuple[sqlite3.Row, float]] = None
        for row in ev_events:
            ts_str = row["timestamp_utc"] or row["timestamp_original"]
            sec = parse_timestamp_to_seconds(ts_str)
            if sec is None:
                continue
            if prev_timed is not None:
                prev_row, prev_sec = prev_timed
                delta = sec - prev_sec
                if delta < -1.0:
                    findings.append(
                        {
                            "evidenceId": ev_id,
                            "findingType": "TIME_REVERSAL",
                            "severity": "MEDIUM",
                            "startEventId": prev_row["event_id"],
                            "endEventId": row["event_id"],
                            "details": {
                                "originalName": orig_name,
                                "previousTimestamp": prev_row["timestamp_utc"] or prev_row["timestamp_original"],
                                "currentTimestamp": ts_str,
                                "deltaSeconds": round(delta, 3),
                                "previousLine": prev_row["line_number"],
                                "currentLine": row["line_number"],
                                "reason": "Timestamp decreased relative to earlier log line; may indicate clock step, log rotation, or out-of-order buffering.",
                                "disclaimer": "Integrity indicator requiring examiner review; not proof of intentional tampering.",
                            },
                        }
                    )
                elif delta > gap_threshold_seconds:
                    findings.append(
                        {
                            "evidenceId": ev_id,
                            "findingType": "LOG_GAP",
                            "severity": "LOW",
                            "startEventId": prev_row["event_id"],
                            "endEventId": row["event_id"],
                            "details": {
                                "originalName": orig_name,
                                "previousTimestamp": prev_row["timestamp_utc"] or prev_row["timestamp_original"],
                                "currentTimestamp": ts_str,
                                "gapSeconds": round(delta, 3),
                                "thresholdSeconds": gap_threshold_seconds,
                                "reason": f"Gap of {round(delta, 1)}s exceeds configured threshold of {gap_threshold_seconds}s.",
                            },
                        }
                    )
            prev_timed = (row, sec)

    # 4. Inter-source clock skew estimation using shared (user_value, src_ip, event_type) anchors
    all_events = conn.execute(
        """
        SELECT event_id, evidence_id, source, event_type, user_value, src_ip,
               timestamp_utc, timestamp_original
        FROM events
        WHERE case_id = ?
        ORDER BY COALESCE(timestamp_utc, timestamp_original) ASC, event_id ASC
        """,
        (case_id,),
    ).fetchall()

    by_evidence: dict[str, list[dict[str, Any]]] = {}
    for row in all_events:
        sec = parse_timestamp_to_seconds(row["timestamp_utc"] or row["timestamp_original"])
        if sec is None:
            continue
        item = dict(row)
        item["_ts_sec"] = sec
        by_evidence.setdefault(row["evidence_id"], []).append(item)

    ev_ids = sorted(by_evidence.keys())
    for i in range(len(ev_ids)):
        for j in range(i + 1, len(ev_ids)):
            e1, e2 = ev_ids[i], ev_ids[j]
            offsets: list[float] = []
            anchor_pairs: list[tuple[str, str, float]] = []
            for a in by_evidence[e1]:
                if not a.get("user_value") and not a.get("src_ip"):
                    continue
                for b in by_evidence[e2]:
                    same_user = bool(a.get("user_value") and b.get("user_value") and a["user_value"].lower() == b["user_value"].lower())
                    same_ip = bool(a.get("src_ip") and b.get("src_ip") and a["src_ip"] == b["src_ip"])
                    same_type = (a.get("event_type") or "") == (b.get("event_type") or "")
                    if (same_user or same_ip) and same_type:
                        diff = b["_ts_sec"] - a["_ts_sec"]
                        # Only plausible anchor offsets up to 24 hours
                        if abs(diff) <= 86400.0:
                            offsets.append(diff)
                            anchor_pairs.append((a["event_id"], b["event_id"], diff))
            if offsets:
                median_offset = statistics.median(offsets)
                if abs(median_offset) >= skew_threshold_seconds:
                    first_a, first_b, _ = anchor_pairs[0]
                    findings.append(
                        {
                            "evidenceId": e2,
                            "findingType": "INTER_SOURCE_CLOCK_SKEW",
                            "severity": "MEDIUM",
                            "startEventId": first_a,
                            "endEventId": first_b,
                            "details": {
                                "referenceEvidenceId": e1,
                                "comparedEvidenceId": e2,
                                "estimatedMedianOffsetSeconds": round(median_offset, 3),
                                "anchorPairsEvaluated": len(anchor_pairs),
                                "rawTimestampsPreserved": True,
                                "reason": "Observed systematic timestamp offset between correlated anchors across distinct evidence sources.",
                                "disclaimer": "Estimated clock skew indicator; raw timestamps are preserved unmodified.",
                            },
                        }
                    )

    persisted_records: list[dict[str, Any]] = []
    if persist:
        with conn:
            conn.execute("DELETE FROM integrity_findings WHERE case_id = ?", (case_id,))
            for f in findings:
                fid = _finding_id(
                    case_id,
                    f["evidenceId"],
                    f["findingType"],
                    f["startEventId"],
                    f["endEventId"],
                )
                details_str = json.dumps(f["details"], sort_keys=True)
                conn.execute(
                    """
                    INSERT INTO integrity_findings (
                        integrity_finding_id, case_id, evidence_id, finding_type, severity,
                        start_event_id, end_event_id, details_json, detector_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fid,
                        case_id,
                        f["evidenceId"],
                        f["findingType"],
                        f["severity"],
                        f["startEventId"],
                        f["endEventId"],
                        details_str,
                        DETECTOR_VERSION,
                        now_utc,
                    ),
                )
                persisted_records.append(
                    {
                        "integrityFindingId": fid,
                        "caseId": case_id,
                        **f,
                        "detectorVersion": DETECTOR_VERSION,
                        "createdAt": now_utc,
                    }
                )
    else:
        for f in findings:
            fid = _finding_id(case_id, f["evidenceId"], f["findingType"], f["startEventId"], f["endEventId"])
            persisted_records.append(
                {
                    "integrityFindingId": fid,
                    "caseId": case_id,
                    **f,
                    "detectorVersion": DETECTOR_VERSION,
                    "createdAt": now_utc,
                }
            )

    return {
        "caseId": case_id,
        "detectorVersion": DETECTOR_VERSION,
        "totalFindings": len(persisted_records),
        "findings": persisted_records,
    }


def list_case_integrity_findings(conn: sqlite3.Connection, case_id: str) -> list[dict[str, Any]]:
    """Fetch persisted integrity findings for a case."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT integrity_finding_id, case_id, evidence_id, finding_type, severity,
               start_event_id, end_event_id, details_json, detector_version, created_at
        FROM integrity_findings
        WHERE case_id = ?
        ORDER BY created_at DESC, integrity_finding_id ASC
        """,
        (case_id,),
    ).fetchall()
    out = []
    for r in rows:
        try:
            details = json.loads(r["details_json"])
        except Exception:
            details = {"raw": r["details_json"]}
        out.append(
            {
                "integrityFindingId": r["integrity_finding_id"],
                "caseId": r["case_id"],
                "evidenceId": r["evidence_id"],
                "findingType": r["finding_type"],
                "severity": r["severity"],
                "startEventId": r["start_event_id"],
                "endEventId": r["end_event_id"],
                "details": details,
                "detectorVersion": r["detector_version"],
                "createdAt": r["created_at"],
            }
        )
    return out
