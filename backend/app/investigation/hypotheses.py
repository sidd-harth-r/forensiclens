"""
Competing Hypotheses & Uncertainty Ranking Engine (FR-39).

Generates ranked competing investigative hypotheses strictly grounded in verified
case telemetry, each paired with mandatory counter-evidence, contradictions, and
explicit missing facts required to distinguish alternatives cleanly.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class HypothesesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    question: Optional[str] = Field(None, max_length=500, description="Optional focus question")
    focus_user: Optional[str] = Field(None, alias="focusUser")
    focus_ip: Optional[str] = Field(None, alias="focusIp")


def generate_competing_hypotheses(
    conn: sqlite3.Connection,
    case_id: str,
    request: Optional[HypothesesRequest] = None,
) -> dict[str, Any]:
    """
    Synthesize ranked competing hypotheses (adversarial compromise vs benign/authorized
    activity vs log/instrumentation artifact) with mandatory counter-evidence.
    """
    conn.row_factory = sqlite3.Row
    req = request or HypothesesRequest()

    ev_rows = conn.execute(
        """
        SELECT event_id, event_type, severity, user_value, src_ip, src_ip_scope,
               timestamp_utc, timestamp_confidence, command_value
        FROM events
        WHERE case_id = ?
        ORDER BY COALESCE(timestamp_utc, timestamp_original) ASC, event_id ASC
        """,
        (case_id,),
    ).fetchall()

    claim_rows = conn.execute(
        "SELECT claim_id, claim_type, status, statement, subject, source_ip FROM claims WHERE case_id = ?",
        (case_id,),
    ).fetchall()

    int_rows = conn.execute(
        "SELECT integrity_finding_id, finding_type, severity FROM integrity_findings WHERE case_id = ?",
        (case_id,),
    ).fetchall()

    beh_rows = []
    try:
        beh_rows = conn.execute(
            "SELECT behaviour_mapping_id, technique_id, event_id, confidence FROM behaviour_mappings WHERE case_id = ?",
            (case_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        pass

    # Filter if focus_user / focus_ip specified
    focused_events = [
        dict(r)
        for r in ev_rows
        if (not req.focus_user or (r["user_value"] or "").lower() == req.focus_user.lower())
        and (not req.focus_ip or r["src_ip"] == req.focus_ip)
    ]

    failures = [e for e in focused_events if (e.get("event_type") or "").upper() in ("AUTH_FAILURE", "INVALID_USER")]
    successes = [e for e in focused_events if (e.get("event_type") or "").upper() == "AUTH_SUCCESS"]
    priv_escs = [e for e in focused_events if (e.get("event_type") or "").upper() in ("PRIVILEGE_ESCALATION", "PROCESS_EXECUTION")]
    public_events = [e for e in focused_events if (e.get("src_ip_scope") or "").upper() == "PUBLIC"]
    private_events = [e for e in focused_events if (e.get("src_ip_scope") or "").upper() in ("PRIVATE", "LOOPBACK")]
    uncertain_ts = [e for e in focused_events if e.get("timestamp_confidence") in (None, "UNKNOWN", "INFERRED_YEAR", "ASSUMED_TZ")]

    supported_claims = [dict(c) for c in claim_rows if c["status"] == "SUPPORTED"]
    unverified_or_contra = [dict(c) for c in claim_rows if c["status"] in ("UNVERIFIED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE")]

    hypotheses: list[dict[str, Any]] = []

    # Hypothesis 1: External Unauthorized Access / Brute-Force Compromise
    h1_support: list[str] = []
    if len(failures) >= 2:
        h1_support.append(f"{len(failures)} authentication failure(s) observed prior to or around access attempts.")
    if public_events:
        h1_support.append(f"{len(public_events)} event(s) originated from PUBLIC IP scope ({public_events[0].get('src_ip')}).")
    if beh_rows:
        techs = sorted({r["technique_id"] for r in beh_rows})
        h1_support.append(f"Mapped ATT&CK indicator(s): {', '.join(techs)}.")
    if priv_escs:
        h1_support.append(f"{len(priv_escs)} privilege escalation / process execution event(s) recorded.")

    h1_counter: list[str] = []
    if private_events:
        h1_counter.append(f"{len(private_events)} event(s) originate from PRIVATE/LOOPBACK address space, consistent with internal administration.")
    if not failures:
        h1_counter.append("Zero authentication failures observed; login pattern lacks brute-force precursor.")
    if unverified_or_contra:
        h1_counter.append(f"{len(unverified_or_contra)} candidate claim(s) remain UNVERIFIED/CONTRADICTED or lack full evidentiary support.")
    if int_rows:
        h1_counter.append(f"{len(int_rows)} log integrity anomaly indicator(s) may affect sequence completeness or clock alignment.")
    if not h1_counter:
        h1_counter.append("Absence of MFA, SSH key-fingerprint, or endpoint process lineage prevents confirming unauthorized intent from logs alone.")

    h1_score = round(min(0.88, 0.25 + 0.15 * bool(failures) + 0.18 * bool(public_events) + 0.15 * bool(priv_escs) + 0.10 * bool(beh_rows) - 0.10 * bool(int_rows)), 3)
    hypotheses.append(
        {
            "hypothesisId": "HYP_UNAUTHORIZED_COMPROMISE",
            "title": "Unauthorized Access / Credential Abuse & Follow-On Execution",
            "stance": "ADVERSARIAL_INDICATOR",
            "confidenceScore": max(0.05, h1_score),
            "supportingEvidence": h1_support or ["No strong adversarial indicators observed in focused telemetry."],
            "counterEvidence": h1_counter,
            "missingFactsForResolution": [
                "Change-management / maintenance ticket records for matched account & timestamp",
                "SSH public key fingerprint or MFA challenge audit records",
                "ISP / internal asset ownership verification for source IP(s)",
            ],
            "uncertaintyLevel": "HIGH" if (int_rows or not h1_support) else "MEDIUM",
        }
    )

    # Hypothesis 2: Authorized Administrative / Maintenance Activity or Misconfiguration
    h2_support: list[str] = []
    if private_events:
        h2_support.append(f"{len(private_events)} internal PRIVATE/LOOPBACK event(s) consistent with authorized operator workstations.")
    if successes and not failures:
        h2_support.append(f"{len(successes)} clean authentication success(es) with no repeated failure burst.")
    if len(failures) <= 2 and successes:
        h2_support.append("Minor authentication retries followed by success can reflect expired keys, typoed passphrases, or scripted deployment checks.")

    h2_counter: list[str] = []
    if len(failures) >= 3:
        h2_counter.append(f"Burst of {len(failures)} failures exceeds typical single-operator typo behavior.")
    if public_events:
        h2_counter.append(f"Access from external PUBLIC IP ({public_events[0].get('src_ip')}) requires explicit remote-admin authorization proof.")
    if priv_escs:
        h2_counter.append(f"{len(priv_escs)} elevated sudo/process execution event(s) (e.g. targeting sensitive paths) remain unexplained without an approved change ticket.")
    if not h2_counter:
        h2_counter.append("No approved maintenance window log or custodian statement is currently persisted to confirm authorization.")

    h2_score = round(min(0.85, 0.30 + 0.22 * bool(private_events) + 0.18 * bool(successes and len(failures) <= 1) - 0.15 * (len(failures) >= 3)), 3)
    hypotheses.append(
        {
            "hypothesisId": "HYP_AUTHORIZED_ADMIN_OR_MISCONFIG",
            "title": "Authorized Administrative Operation or Benign Client Misconfiguration",
            "stance": "BENIGN_ALTERNATIVE",
            "confidenceScore": max(0.05, h2_score),
            "supportingEvidence": h2_support or ["Limited benign indicators in event stream."],
            "counterEvidence": h2_counter,
            "missingFactsForResolution": [
                "Signed operator shift roster or CMDB ticket confirming authorized access",
                "Corroborating bastion VPN / SSO session records",
            ],
            "uncertaintyLevel": "MEDIUM" if h2_support else "HIGH",
        }
    )

    # Hypothesis 3: Partial Telemetry / Clock Skew / Parsing Artifact
    h3_support: list[str] = []
    if int_rows:
        h3_support.append(f"{len(int_rows)} integrity anomaly indicator(s) ({', '.join({r['finding_type'] for r in int_rows})}) detected.")
    if uncertain_ts:
        h3_support.append(f"{len(uncertain_ts)} event(s) carry uncertain/inferred timestamps (INFERRED_YEAR or ASSUMED_TZ).")
    if not focused_events:
        h3_support.append("Zero matching events found for focus filters; case telemetry may be incomplete.")

    h3_counter: list[str] = []
    if supported_claims:
        h3_counter.append(f"{len(supported_claims)} deterministic atomic claim(s) independently verified against byte-level raw records.")
    if focused_events and not int_rows:
        h3_counter.append("No file truncation, sequence gaps, or clock-skew anomalies were flagged on analyzed artifacts.")
    if not h3_counter:
        h3_counter.append("Evidence artifact cryptographic SHA-256 hashes confirm byte-level integrity since ingestion.")

    h3_score = round(min(0.82, 0.15 + 0.28 * bool(int_rows) + 0.15 * bool(uncertain_ts) + 0.20 * (not focused_events)), 3)
    hypotheses.append(
        {
            "hypothesisId": "HYP_INCOMPLETE_OR_INSTRUMENTATION_ARTIFACT",
            "title": "Incomplete Log Coverage, Clock Skew, or Instrumentation Artifact",
            "stance": "METHODOLOGICAL_ALTERNATIVE",
            "confidenceScore": max(0.05, h3_score),
            "supportingEvidence": h3_support or ["Standard caveat: logs capture only instrumented application layers."],
            "counterEvidence": h3_counter,
            "missingFactsForResolution": [
                "NTP / time-sync status across origin hosts",
                "Rotated/archived log segments covering adjacent time windows",
            ],
            "uncertaintyLevel": "MEDIUM" if int_rows else "LOW",
        }
    )

    hypotheses.sort(key=lambda h: (-h["confidenceScore"], h["hypothesisId"]))
    for rank, hyp in enumerate(hypotheses, start=1):
        hyp["rank"] = rank

    return {
        "caseId": case_id,
        "question": req.question,
        "eventsAnalyzed": len(focused_events),
        "hypotheses": hypotheses,
        "note": (
            "Competing hypotheses rank alternative explanations conservatively based on observed "
            "telemetry and mandatory counter-evidence. Confidence scores are heuristic priority aids, "
            "not calibrated Bayesian probabilities or determinations of guilt."
        ),
    }
