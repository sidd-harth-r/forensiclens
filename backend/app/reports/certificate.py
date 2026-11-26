"""
BSA Section 63 Electronic Evidence Certificate Draft Generator (FR-37).

Generates a clearly marked DRAFT Section 63(4) certificate (Schedule format under
the Bharatiya Sakshya Adhiniyam, 2023) grounded strictly in persisted evidence
SHA-256 digests, system telemetry, and integrity indicators.

IMPORTANT:
Outputs are strictly marked as DRAFT templates requiring human review, factual
verification of custodian device operation, and formal physical/digital signature.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.config import SOFTWARE_VERSION
from app.correlation.integrity import list_case_integrity_findings

DRAFT_WATERMARK = "DRAFT - NOT AN EXECUTED ADMISSIBILITY CERTIFICATE - REQUIRES HUMAN CUSTODIAN & EXPERT SIGNATURE"


def generate_bsa_sec63_certificate_draft(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    custodian_name: str = "[PLACEHOLDER: Name & Designation of Person in Charge]",
    expert_name: str = "[PLACEHOLDER: Name & Designation of Examiner / Expert]",
    device_particulars: str = "[PLACEHOLDER: Make, Model, Serial Number, OS & Storage Media of Source Device]",
) -> dict[str, Any]:
    """
    Build a structured BSA Section 63(4) draft certificate covering Part A (Custodian)
    and Part B (Expert/Examiner), preserving any detected integrity anomalies honestly.
    """
    conn.row_factory = sqlite3.Row
    case_row = conn.execute(
        "SELECT case_id, name, description, created_at FROM cases WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    case_name = case_row["name"] if case_row else case_id

    ev_rows = conn.execute(
        """
        SELECT evidence_id, original_name, object_hash, object_size_bytes,
               format, total_lines, parsed_lines, created_at
        FROM evidence_files
        WHERE case_id = ?
        ORDER BY created_at ASC
        """,
        (case_id,),
    ).fetchall()

    hosts = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT host FROM events WHERE case_id = ? AND host IS NOT NULL AND TRIM(host) != '' ORDER BY host ASC",
            (case_id,),
        ).fetchall()
    ]
    sources = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT source FROM events WHERE case_id = ? AND source IS NOT NULL ORDER BY source ASC",
            (case_id,),
        ).fetchall()
    ]
    integrity_findings = list_case_integrity_findings(conn, case_id)

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    artifacts = [
        {
            "evidenceId": r["evidence_id"],
            "originalFilename": r["original_name"],
            "sha256Hash": r["object_hash"],
            "sizeBytes": int(r["object_size_bytes"] or 0),
            "format": r["format"],
            "totalLines": int(r["total_lines"] or 0),
            "parsedLines": int(r["parsed_lines"] or 0),
            "ingestedAtUtc": r["created_at"],
        }
        for r in ev_rows
    ]

    integrity_disclosures = [
        {
            "findingType": f["findingType"],
            "severity": f["severity"],
            "evidenceId": f["evidenceId"],
            "summary": f["details"].get("reason", f["findingType"]),
        }
        for f in integrity_findings
    ]

    md_lines = [
        f"# {DRAFT_WATERMARK}",
        "",
        "## CERTIFICATE DRAFT UNDER SECTION 63(4) OF THE BHARATIYA SAKSHYA ADHINIYAM, 2023",
        "### (Aligned with The Schedule — Part A & Part B Template)",
        "",
        f"- **Status:** `DRAFT` (Requires human completion, verification of Part A device facts, and signature)",
        f"- **Case ID / Name:** `{case_id}` — {case_name}",
        f"- **Draft Generated UTC:** `{now_utc}`",
        f"- **Forensic Software Tool:** ForensicLens v{SOFTWARE_VERSION}",
        "",
        "### PART A — Statement by Person in Charge of Computer / Communication Device [Section 63(4)]",
        f"- **Declarant (Custodian):** {custodian_name}",
        f"- **Observed Log Hostnames:** {', '.join(hosts) if hosts else '[None extracted]'}",
        f"- **Source Device Particulars:** {device_particulars}",
        "- **Section 63(2) Statutory Conditions (TO BE VERIFIED BY CUSTODIAN — NOT AUTO-ATTESTED):**",
        "  - `[ ]` 63(2)(a): Computer/device regularly used to store/process electronic record under lawful control.",
        "  - `[ ]` 63(2)(b): Information regularly fed into computer/device in the ordinary course of activities.",
        "  - `[ ]` 63(2)(c): Device operated properly throughout material period (or any interruption did not affect accuracy).",
        "  - `[ ]` 63(2)(d): Reproduced electronic output derives from information fed in the ordinary course.",
        "",
        "### Electronic Record Identification & Cryptographic Hashes [Section 63(4)(a)-(b)]",
        "| Evidence ID | Original File | Format | Size (Bytes) | SHA-256 Digest | Records (Parsed/Total) |",
        "|---|---|---|---|---|---|",
    ]
    for a in artifacts:
        md_lines.append(
            f"| `{a['evidenceId']}` | {a['originalFilename']} | {a['format']} | {a['sizeBytes']} | `{a['sha256Hash']}` | {a['parsedLines']}/{a['totalLines']} |"
        )
    if not artifacts:
        md_lines.append("| — | *No evidence artifacts registered* | — | — | — | — |")

    md_lines.extend([
        "",
        "### Integrity Anomalies & Disclosures Requiring Human Attestation Review",
    ])
    if integrity_disclosures:
        for d in integrity_disclosures:
            md_lines.append(f"- **[{d['severity']}] {d['findingType']}** (`{d['evidenceId'] or 'CASE'}`): {d['summary']}")
    else:
        md_lines.append("- No integrity anomalies flagged by automated detector at draft generation time (still requires independent custodian confirmation under s.63(2)(c)).")

    md_lines.extend([
        "",
        "### PART B — Expert Certification Block [Section 63(4) & Reference to Section 79A IT Act]",
        f"- **Expert / Examiner:** {expert_name}",
        "- **Observed Log Formats / Parsers:** " + (", ".join(sources) if sources else "None"),
        "- **Verification Note:** Hash values recorded above were computed deterministically upon evidence ingestion. "
        "This document is a **DRAFT** generated automatically from persisted case metadata and does not constitute "
        "executed legal certification until independently verified and signed.",
        "",
        "| Signatory Role | Signature Placeholder | Date & Place |",
        "|---|---|---|",
        "| Person in Charge (Part A) | ________________________ | Date: __________ Place: __________ |",
        "| Expert (Part B) | ________________________ | Date: __________ Place: __________ |",
    ])

    markdown_text = "\n".join(md_lines)
    draft_sha = hashlib.sha256(markdown_text.encode("utf-8")).hexdigest()

    return {
        "status": "DRAFT",
        "watermark": DRAFT_WATERMARK,
        "caseId": case_id,
        "caseName": case_name,
        "generatedAtUtc": now_utc,
        "draftSha256": draft_sha,
        "custodianName": custodian_name,
        "expertName": expert_name,
        "deviceParticulars": device_particulars,
        "observedHosts": hosts,
        "observedSources": sources,
        "artifacts": artifacts,
        "integrityDisclosures": integrity_disclosures,
        "humanAttestationRequired": True,
        "markdown": markdown_text,
    }
