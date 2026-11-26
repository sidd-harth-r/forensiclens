"""
Deterministic ATT&CK Forensic Behaviour Mapper (FR-19, FR-20).

Maps normalized forensic events, sessions, and patterns onto a local versioned
MITRE ATT&CK subset with explicit confidence scores, rationale metadata, and
persistence into `behaviour_mappings`. Never fabricates attribution or intent.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

ATTACK_DATASET_VERSION = "mitre-attack-enterprise-v15-subset"

ATTACK_TECHNIQUES: dict[str, dict[str, str]] = {
    "T1110": {
        "techniqueId": "T1110",
        "name": "Brute Force",
        "tactic": "Credential Access",
        "description": "Adversaries may use brute force techniques to gain access to accounts when passwords are unknown.",
    },
    "T1078": {
        "techniqueId": "T1078",
        "name": "Valid Accounts",
        "tactic": "Initial Access / Persistence",
        "description": "Adversaries may obtain and abuse credentials of existing accounts as a means of gaining access.",
    },
    "T1548.003": {
        "techniqueId": "T1548.003",
        "name": "Abuse Elevation Control Mechanism: Sudo and Sudo Caching",
        "tactic": "Privilege Escalation",
        "description": "Adversaries may perform sudo caching and/or use the sudoers file to elevate privileges.",
    },
    "T1059": {
        "techniqueId": "T1059",
        "name": "Command and Scripting Interpreter",
        "tactic": "Execution",
        "description": "Adversaries may abuse command and script interpreters to execute commands or binaries.",
    },
    "T1005": {
        "techniqueId": "T1005",
        "name": "Data from Local System",
        "tactic": "Collection",
        "description": "Adversaries may search local system sources to find files of interest and sensitive data.",
    },
    "T1087": {
        "techniqueId": "T1087",
        "name": "Account Discovery",
        "tactic": "Discovery",
        "description": "Adversaries may attempt to get a listing of valid accounts or account permissions.",
    },
}

_SENSITIVE_FILE_TOKENS = ("/etc/shadow", "/etc/passwd", ".ssh/", "id_rsa", "authorized_keys", "sam", "ntds.dit")
_DISCOVERY_TOKENS = ("whoami", "id ", "cat /etc/passwd", "net user", "getent passwd", "w ", "last")


def _mapping_id(case_id: str, technique_id: str, event_id: Optional[str]) -> str:
    digest = hashlib.sha256(f"{case_id}|{technique_id}|{event_id or ''}".encode("utf-8")).hexdigest()[:16].upper()
    return f"BMAP_{digest}"


def map_case_behaviours(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    """
    Deterministically map case events/sessions to local MITRE ATT&CK techniques.
    """
    conn.row_factory = sqlite3.Row
    now_utc = datetime.now(timezone.utc).isoformat()

    events = conn.execute(
        """
        SELECT e.event_id, e.evidence_id, e.event_type, e.severity, e.user_value,
               e.src_ip, e.src_ip_scope, e.host, e.process, e.command_value,
               e.resource, e.message, COALESCE(e.timestamp_utc, e.timestamp_original) AS ts
        FROM events e
        WHERE e.case_id = ?
        ORDER BY COALESCE(e.timestamp_utc, e.timestamp_original) ASC, e.event_id ASC
        """,
        (case_id,),
    ).fetchall()

    # Load session lookup if persisted
    sess_by_event: dict[str, str] = {}
    try:
        for sr in conn.execute(
            """
            SELECT se.event_id, se.session_id
            FROM session_events se
            JOIN sessions s ON se.session_id = s.session_id
            WHERE s.case_id = ?
            """,
            (case_id,),
        ).fetchall():
            sess_by_event[sr["event_id"]] = sr["session_id"]
    except sqlite3.OperationalError:
        pass

    failures_by_ip: dict[str, list[sqlite3.Row]] = {}
    mappings: list[dict[str, Any]] = []

    for ev in events:
        etype = (ev["event_type"] or "").upper()
        cmd = (ev["command_value"] or "").lower()
        res = (ev["resource"] or "").lower()
        msg = (ev["message"] or "").lower()
        proc = (ev["process"] or "").lower()
        ip = ev["src_ip"]

        if etype in ("AUTH_FAILURE", "INVALID_USER") and ip:
            failures_by_ip.setdefault(ip, []).append(ev)

        # T1548.003: Privilege Escalation / sudo execution
        if etype in ("PRIVILEGE_ESCALATION", "PROCESS_EXECUTION") and ("sudo" in proc or "sudo" in msg or ev["user_value"]):
            if "sudo" in proc or "sudo" in msg or etype == "PRIVILEGE_ESCALATION":
                mappings.append(
                    {
                        "eventId": ev["event_id"],
                        "sessionId": sess_by_event.get(ev["event_id"]),
                        "techniqueId": "T1548.003",
                        "confidence": 0.85,
                        "reason": {
                            "rule": "SUDO_PRIVILEGE_EXECUTION",
                            "eventType": etype,
                            "user": ev["user_value"],
                            "command": ev["command_value"],
                            "datasetVersion": ATTACK_DATASET_VERSION,
                        },
                    }
                )

        # T1059: Command execution
        if cmd:
            mappings.append(
                {
                    "eventId": ev["event_id"],
                    "sessionId": sess_by_event.get(ev["event_id"]),
                    "techniqueId": "T1059",
                    "confidence": 0.78,
                    "reason": {
                        "rule": "COMMAND_EXECUTION_OBSERVED",
                        "command": ev["command_value"],
                        "process": ev["process"],
                        "datasetVersion": ATTACK_DATASET_VERSION,
                    },
                }
            )

        # T1005: Sensitive file access
        combined = f"{cmd} {res} {msg}"
        if any(tok in combined for tok in _SENSITIVE_FILE_TOKENS):
            mappings.append(
                {
                    "eventId": ev["event_id"],
                    "sessionId": sess_by_event.get(ev["event_id"]),
                    "techniqueId": "T1005",
                    "confidence": 0.80,
                    "reason": {
                        "rule": "SENSITIVE_LOCAL_FILE_REFERENCE",
                        "matchedText": ev["command_value"] or ev["resource"] or ev["message"],
                        "datasetVersion": ATTACK_DATASET_VERSION,
                    },
                }
            )

        # T1087: Account discovery indicators
        if any(tok in combined for tok in _DISCOVERY_TOKENS):
            mappings.append(
                {
                    "eventId": ev["event_id"],
                    "sessionId": sess_by_event.get(ev["event_id"]),
                    "techniqueId": "T1087",
                    "confidence": 0.72,
                    "reason": {
                        "rule": "ACCOUNT_DISCOVERY_COMMAND",
                        "matchedText": ev["command_value"] or ev["message"],
                        "datasetVersion": ATTACK_DATASET_VERSION,
                    },
                }
            )

        # T1078: Valid Accounts when public/unexpected source succeeds or prior failures exist
        if etype == "AUTH_SUCCESS":
            prior_fails = len(failures_by_ip.get(ip or "", []))
            scope = (ev["src_ip_scope"] or "").upper()
            if prior_fails >= 2 or scope == "PUBLIC":
                mappings.append(
                    {
                        "eventId": ev["event_id"],
                        "sessionId": sess_by_event.get(ev["event_id"]),
                        "techniqueId": "T1078",
                        "confidence": 0.82 if prior_fails >= 2 else 0.65,
                        "reason": {
                            "rule": "VALID_ACCOUNT_LOGIN_AFTER_FAILURES_OR_PUBLIC_IP",
                            "priorFailuresFromIp": prior_fails,
                            "srcIpScope": scope or "UNKNOWN",
                            "user": ev["user_value"],
                            "srcIp": ip,
                            "datasetVersion": ATTACK_DATASET_VERSION,
                        },
                    }
                )

    # T1110: Brute Force burst (>=3 failures from same IP)
    for ip, fail_rows in sorted(failures_by_ip.items()):
        if len(fail_rows) >= 3:
            anchor = fail_rows[0]
            mappings.append(
                {
                    "eventId": anchor["event_id"],
                    "sessionId": sess_by_event.get(anchor["event_id"]),
                    "techniqueId": "T1110",
                    "confidence": min(0.95, 0.75 + 0.03 * len(fail_rows)),
                    "reason": {
                        "rule": "REPEATED_AUTH_FAILURES_BURST",
                        "srcIp": ip,
                        "failureCount": len(fail_rows),
                        "eventIds": [r["event_id"] for r in fail_rows[:25]],
                        "datasetVersion": ATTACK_DATASET_VERSION,
                    },
                }
            )

    # Deduplicate (techniqueId, eventId)
    deduped: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, Optional[str]]] = set()
    for m in mappings:
        k = (m["techniqueId"], m["eventId"])
        if k in seen_pairs:
            continue
        seen_pairs.add(k)
        tech_meta = ATTACK_TECHNIQUES[m["techniqueId"]]
        mid = _mapping_id(case_id, m["techniqueId"], m["eventId"])
        deduped.append(
            {
                "behaviourMappingId": mid,
                "caseId": case_id,
                "techniqueName": tech_meta["name"],
                "tactic": tech_meta["tactic"],
                **m,
                "createdAt": now_utc,
            }
        )

    if persist:
        with conn:
            conn.execute("DELETE FROM behaviour_mappings WHERE case_id = ?", (case_id,))
            for item in deduped:
                conn.execute(
                    """
                    INSERT INTO behaviour_mappings (
                        behaviour_mapping_id, case_id, event_id, session_id,
                        technique_id, confidence, reason_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["behaviourMappingId"],
                        case_id,
                        item["eventId"],
                        item["sessionId"],
                        item["techniqueId"],
                        item["confidence"],
                        json.dumps(item["reason"], sort_keys=True),
                        item["createdAt"],
                    ),
                )

    return {
        "caseId": case_id,
        "datasetVersion": ATTACK_DATASET_VERSION,
        "total": len(deduped),
        "items": deduped,
        "note": "Behaviour mappings indicate observed technical telemetry patterns only; they do not establish malicious intent.",
    }


def list_case_behaviours(conn: sqlite3.Connection, case_id: str) -> list[dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT behaviour_mapping_id, case_id, event_id, session_id, technique_id,
               confidence, reason_json, created_at
        FROM behaviour_mappings
        WHERE case_id = ?
        ORDER BY confidence DESC, behaviour_mapping_id ASC
        """,
        (case_id,),
    ).fetchall()
    out = []
    for r in rows:
        meta = ATTACK_TECHNIQUES.get(r["technique_id"], {})
        try:
            reason = json.loads(r["reason_json"]) if r["reason_json"] else {}
        except Exception:
            reason = {}
        out.append(
            {
                "behaviourMappingId": r["behaviour_mapping_id"],
                "caseId": r["case_id"],
                "eventId": r["event_id"],
                "sessionId": r["session_id"],
                "techniqueId": r["technique_id"],
                "techniqueName": meta.get("name", r["technique_id"]),
                "tactic": meta.get("tactic", "Unknown"),
                "confidence": float(r["confidence"]) if r["confidence"] is not None else 0.0,
                "reason": reason,
                "createdAt": r["created_at"],
            }
        )
    return out
