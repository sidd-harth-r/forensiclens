"""
Investigation Reporting Service for ForensicLens (FR-22).

Generates structured, verifiable investigation reports from persisted SQLite case data.
Supports HTML (with print styling), Markdown, and JSON export formats.
Persists report metadata and integrity hashes in the SQLite reports table.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from jinja2 import Environment, select_autoescape

from app.config import get_cases_dir, get_llm_settings
from app.reports.schemas import (
    CaseOverview,
    EvidenceInventoryItem,
    GenerateReportRequest,
    InvestigationReportData,
    LegalContextItem,
    ReportClaimItem,
    ReportFindingItem,
    ReportFormat,
    ReportLimitations,
    ReportMetadata,
    ReportRecord,
    ReproducibilityManifest,
    TimelineSummary,
)

logger = logging.getLogger(__name__)

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Forensic Investigation Report &mdash; {{ overview.case_id }}</title>
  <style>
    :root {
      --bg: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --border-subtle: #e2e8f0;
      --primary: #0284c7;
      --surface-subtle: #f8fafc;
      --surface-card: #ffffff;
      --success-text: #15803d;
      --success-bg: #dcfce7;
      --danger-text: #b91c1c;
      --danger-bg: #fee2e2;
      --warning-text: #b45309;
      --warning-bg: #fef3c7;
      --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    body {
      margin: 0;
      padding: 2.5rem;
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      font-size: 13px;
      line-height: 1.6;
    }

    .report-container {
      max-width: 900px;
      margin: 0 auto;
    }

    header.report-header {
      border-bottom: 2px solid var(--border);
      padding-bottom: 1.5rem;
      margin-bottom: 2rem;
    }

    .header-badges {
      display: flex;
      gap: 0.5rem;
      margin-bottom: 0.75rem;
    }

    .badge {
      display: inline-block;
      padding: 0.2rem 0.5rem;
      border-radius: 4px;
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }

    .badge-primary { background: #e0f2fe; color: #0369a1; }
    .badge-success { background: var(--success-bg); color: var(--success-text); }
    .badge-danger { background: var(--danger-bg); color: var(--danger-text); }
    .badge-warning { background: var(--warning-bg); color: var(--warning-text); }
    .badge-neutral { background: #f1f5f9; color: #334155; }

    h1 {
      margin: 0 0 0.5rem 0;
      font-size: 24px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }

    h2 {
      margin: 2rem 0 1rem 0;
      font-size: 16px;
      font-weight: 700;
      border-bottom: 1px solid var(--border-subtle);
      padding-bottom: 0.4rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
    }

    h3 {
      margin: 1.25rem 0 0.5rem 0;
      font-size: 14px;
      font-weight: 600;
    }

    p { margin: 0 0 1rem 0; }

    .meta-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 1rem;
      background: var(--surface-subtle);
      border: 1px solid var(--border-subtle);
      border-radius: 6px;
      padding: 1rem;
      margin-bottom: 2rem;
    }

    .meta-item { display: flex; flex-direction: column; }
    .meta-label { font-size: 10px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); font-weight: 600; }
    .meta-value { font-family: var(--font-mono); font-size: 12px; font-weight: 600; margin-top: 0.2rem; }

    table {
      width: 100%;
      border-collapse: collapse;
      margin-bottom: 1.5rem;
      font-size: 12px;
    }

    th, td {
      text-align: left;
      padding: 0.6rem 0.75rem;
      border-bottom: 1px solid var(--border-subtle);
    }

    th {
      background: var(--surface-subtle);
      font-weight: 600;
      color: var(--muted);
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }

    tr:hover td { background: #fdfdfd; }

    .font-mono { font-family: var(--font-mono); }
    .hash-cell { font-family: var(--font-mono); font-size: 10px; word-break: break-all; }

    .card {
      background: var(--surface-card);
      border: 1px solid var(--border-subtle);
      border-radius: 6px;
      padding: 1rem;
      margin-bottom: 1rem;
    }

    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 0.5rem;
    }

    .citation-block {
      background: var(--surface-subtle);
      border-left: 3px solid var(--primary);
      padding: 0.5rem 0.75rem;
      margin-top: 0.5rem;
      font-family: var(--font-mono);
      font-size: 11px;
    }

    .manifest-box {
      background: #0f172a;
      color: #f8fafc;
      border-radius: 6px;
      padding: 1.25rem;
      font-family: var(--font-mono);
      font-size: 11px;
      line-height: 1.7;
      margin-top: 2rem;
    }

    .manifest-box pre {
      margin: 0;
      white-space: pre-wrap;
      word-break: break-all;
    }

    .manifest-title {
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: #38bdf8;
      margin-bottom: 0.75rem;
    }

    @media print {
      body {
        padding: 0;
        font-size: 11px;
      }
      .report-container { max-width: 100%; }
      .meta-grid { background: #fff; border: 1px solid #ccc; }
      .manifest-box { background: #eee; color: #000; border: 1px solid #ccc; }
      .manifest-title { color: #000; }
      .no-print { display: none !important; }
      h2 { page-break-after: avoid; }
      .card, table, tr { page-break-inside: avoid; }
    }
  </style>
</head>
<body>
  <div class="report-container">
    <div class="no-print" style="margin-bottom: 1.5rem; text-align: right;">
      <button onclick="window.print()" style="padding: 0.5rem 1rem; background: #0284c7; color: #fff; border: none; border-radius: 4px; font-weight: 600; cursor: pointer;">
        Print / Save to PDF
      </button>
    </div>

    <header class="report-header">
      <div class="header-badges">
        <span class="badge badge-primary">ForensicLens Investigation Report</span>
        <span class="badge badge-neutral">Schema v{{ metadata.schema_version }}</span>
        <span class="badge badge-success">Deterministic Verification</span>
      </div>
      <h1>{{ overview.case_name }}</h1>
      <p style="color: var(--muted); margin-bottom: 0;">{{ overview.description or "Automated, verifiable digital forensics investigation and evidentiary reconstruction." }}</p>
    </header>

    <div class="meta-grid">
      <div class="meta-item">
        <span class="meta-label">Case ID</span>
        <span class="meta-value">{{ overview.case_id }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Report ID</span>
        <span class="meta-value">{{ metadata.report_id }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Generated UTC</span>
        <span class="meta-value">{{ metadata.generated_at }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Generated By</span>
        <span class="meta-value">{{ metadata.generated_by }}</span>
      </div>
    </div>

    <h2>1. Executive Summary &amp; Case Overview</h2>
    <div class="meta-grid" style="grid-template-columns: repeat(4, 1fr); margin-bottom: 1.5rem;">
      <div class="meta-item">
        <span class="meta-label">Evidence Artifacts</span>
        <span class="meta-value">{{ overview.total_evidence_count }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Parsed Events</span>
        <span class="meta-value">{{ overview.total_events_count }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Extracted Claims</span>
        <span class="meta-value">{{ overview.total_claims_count }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Verified Findings</span>
        <span class="meta-value">{{ overview.total_findings_count }}</span>
      </div>
    </div>

    <h2>2. Evidence Inventory &amp; Cryptographic Provenance</h2>
    <table>
      <thead>
        <tr>
          <th>Evidence ID</th>
          <th>Original File</th>
          <th>Format</th>
          <th>Size</th>
          <th>SHA-256 Digest</th>
          <th>Records</th>
          <th>Events</th>
        </tr>
      </thead>
      <tbody>
        {% for item in evidence_inventory %}
        <tr>
          <td class="font-mono"><strong>{{ item.evidence_id }}</strong></td>
          <td>{{ item.filename }}</td>
          <td class="font-mono">{{ item.file_format }}</td>
          <td class="font-mono">{{ item.file_size_bytes }} B</td>
          <td class="hash-cell">{{ item.sha256_hash }}</td>
          <td class="font-mono">{{ item.record_count }}</td>
          <td class="font-mono">{{ item.event_count }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>

    <h2>3. Chronological Reconstruction &amp; Timeline Summary</h2>
    <div class="meta-grid" style="grid-template-columns: repeat(3, 1fr); margin-bottom: 1rem;">
      <div class="meta-item">
        <span class="meta-label">Earliest Event UTC</span>
        <span class="meta-value">{{ timeline_summary.earliest_event_utc or "N/A" }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Latest Event UTC</span>
        <span class="meta-value">{{ timeline_summary.latest_event_utc or "N/A" }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">Total Events</span>
        <span class="meta-value">{{ timeline_summary.total_events }}</span>
      </div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-bottom: 1.5rem;">
      <div class="card">
        <h3 style="margin-top: 0;">Events by Type</h3>
        <table>
          <thead>
            <tr><th>Type</th><th>Count</th></tr>
          </thead>
          <tbody>
            {% for k, v in timeline_summary.event_counts_by_type.items() %}
            <tr><td class="font-mono">{{ k }}</td><td class="font-mono">{{ v }}</td></tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
      <div class="card">
        <h3 style="margin-top: 0;">Events by Severity</h3>
        <table>
          <thead>
            <tr><th>Severity</th><th>Count</th></tr>
          </thead>
          <tbody>
            {% for k, v in timeline_summary.event_counts_by_severity.items() %}
            <tr><td class="font-mono">{{ k }}</td><td class="font-mono">{{ v }}</td></tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>

    <h2>4. Deterministically Verified Findings &amp; Claims</h2>
    {% if findings %}
      {% for f in findings %}
      <div class="card" style="border-left: 4px solid var(--success-text);">
        <div class="card-header">
          <span class="badge badge-success">Finding: {{ f.finding_id }}</span>
          <span class="badge badge-neutral font-mono">Claim: {{ f.claim_id }}</span>
        </div>
        <p style="font-weight: 600; font-size: 13px; margin-bottom: 0.4rem;">{{ f.statement }}</p>
        <div style="font-size: 11px; color: var(--muted);">
          Severity: <strong class="font-mono">{{ f.severity }}</strong> &bull;
          Cited Evidence: <strong class="font-mono">{{ f.cited_evidence_ids | join(', ') }}</strong>
        </div>
      </div>
      {% endfor %}
    {% else %}
      <p style="color: var(--muted); font-style: italic;">No verified evidentiary findings recorded.</p>
    {% endif %}

    <h3>Detailed Claims Verification Ledger</h3>
    <table>
      <thead>
        <tr>
          <th>Claim ID</th>
          <th>Claim Statement</th>
          <th>Type</th>
          <th>Status</th>
          <th>Confidence</th>
          <th>Verification Rationale</th>
        </tr>
      </thead>
      <tbody>
        {% for c in claims %}
        <tr>
          <td class="font-mono"><strong>{{ c.claim_id }}</strong></td>
          <td>{{ c.statement }}</td>
          <td class="font-mono">{{ c.claim_type }}</td>
          <td>
            {% if c.status == 'SUPPORTED' %}
              <span class="badge badge-success">SUPPORTED</span>
            {% elif c.status == 'CONTRADICTED' %}
              <span class="badge badge-danger">CONTRADICTED</span>
            {% else %}
              <span class="badge badge-warning">{{ c.status }}</span>
            {% endif %}
          </td>
          <td class="font-mono">{{ "%.2f"|format(c.confidence) if c.confidence is not none else "N/A" }}</td>
          <td style="font-size: 11px;">{{ c.rationale or "Evaluated against immutable evidence." }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>

    <h2>5. Statutory Provisions &amp; Legal Context</h2>
    {% if legal_context %}
      {% for leg in legal_context %}
      <div class="card">
        <div class="card-header">
          <span class="badge badge-primary font-mono">{{ leg.act_name }} &bull; Section {{ leg.section_number }}</span>
          <span class="badge badge-neutral font-mono">{{ leg.statutory_status }}</span>
        </div>
        <h3 style="margin: 0.2rem 0 0.5rem 0;">{{ leg.provision_title }}</h3>
        <p style="font-size: 12px; margin-bottom: 0.5rem;">{{ leg.temporal_explanation or leg.coverage_summary or "Mapped to case evidence for forensic element analysis." }}</p>
        <div style="font-size: 11px; color: var(--muted);">
          Temporal Status: <strong class="font-mono">{{ leg.case_temporal_status or "APPLICABLE" }}</strong> &bull;
          Linked Evidence Count: <strong class="font-mono">{{ leg.linked_evidence_count }}</strong>
        </div>
      </div>
      {% endfor %}
    {% else %}
      <p style="color: var(--muted); font-style: italic;">No statutory provisions mapped to this case.</p>
    {% endif %}

    <h2>6. Technical Limitations &amp; Caveats</h2>
    <div class="card" style="background: var(--surface-subtle);">
      <p><strong>Analysis Execution Mode:</strong> {{ limitations.analysis_mode }}</p>
      <p><strong>Offline Guarantee:</strong> {{ limitations.offline_guarantee }}</p>
      <p><strong>LLM Inference Mode:</strong> {{ limitations.llm_inference_mode }}</p>
      <p><strong>Parser &amp; Ingestion Coverage:</strong> {{ limitations.parser_coverage }}</p>
      <p><strong>Unverified Claims in Ledger:</strong> {{ limitations.unverified_claim_count }}</p>
      <ul style="margin: 0; padding-left: 1.25rem; font-size: 12px; color: var(--muted);">
        {% for c in limitations.caveats %}
        <li>{{ c }}</li>
        {% endfor %}
      </ul>
    </div>

    <div class="manifest-box">
      <div class="manifest-title">7. Reproducibility &amp; Integrity Manifest</div>
      <pre>
CASE DATABASE PRE-GENERATION SHA-256:  {{ reproducibility.case_db_sha256 }}
(Evidentiary snapshot prior to recording this report row in reports table)

AUDIT HEAD HASH:                        {{ reproducibility.audit_head_hash }}
PERSISTED REPORT PATH:                  {{ reproducibility.report_path }}

FILE INTEGRITY VERIFICATION:
The SHA-256 digest of this file is recorded in the SQLite 'reports' table
(column: content_hash). To verify this file against the database:
  sha256sum &lt;path_to_this_file&gt;
Verify that the output matches the content_hash recorded in the case ledger.

VERIFICATION INSTRUCTIONS:
{{ reproducibility.verification_instructions }}
      </pre>
    </div>
  </div>
</body>
</html>
"""


def _hash_file(path: Path) -> str:
    """Compute SHA-256 digest of a local file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def assemble_report_data(
    conn: sqlite3.Connection,
    case_id: str,
    req: GenerateReportRequest,
    case_db_path: Path,
) -> InvestigationReportData:
    """
    Extract, validate, and assemble all investigation sections from persisted SQLite tables.
    """
    # 1. Case Metadata
    case_row = conn.execute(
        "SELECT case_id, name, description, created_at FROM cases WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    if not case_row:
        raise ValueError(f"Case '{case_id}' not found in case database.")

    case_name = case_row["name"] if isinstance(case_row, sqlite3.Row) else case_row[1]
    case_desc = case_row["description"] if isinstance(case_row, sqlite3.Row) else case_row[2]
    case_created_at = case_row["created_at"] if isinstance(case_row, sqlite3.Row) else case_row[3]

    # 2. Evidence Inventory
    ev_rows = conn.execute(
        """
        SELECT evidence_id, original_name, format, object_size_bytes,
               object_hash, total_lines, parsed_lines, created_at
        FROM evidence_files
        WHERE case_id = ?
        ORDER BY evidence_id ASC
        """,
        (case_id,),
    ).fetchall()

    evidence_inventory: List[EvidenceInventoryItem] = []
    for r in ev_rows:
        if isinstance(r, sqlite3.Row):
            item = EvidenceInventoryItem(
                evidenceId=r["evidence_id"],
                filename=r["original_name"] or r["evidence_id"],
                fileFormat=r["format"] or "RAW",
                fileSizeBytes=r["object_size_bytes"] or 0,
                sha256Hash=r["object_hash"] or "",
                recordCount=r["total_lines"] or 0,
                eventCount=r["parsed_lines"] or 0,
                ingestedAt=r["created_at"],
            )
        else:
            item = EvidenceInventoryItem(
                evidenceId=r[0],
                filename=r[1] or r[0],
                fileFormat=r[2] or "RAW",
                fileSizeBytes=r[3] or 0,
                sha256Hash=r[4] or "",
                recordCount=r[5] or 0,
                eventCount=r[6] or 0,
                ingestedAt=r[7],
            )
        evidence_inventory.append(item)

    # 3. Timeline Summary
    stats = conn.execute(
        """
        SELECT COUNT(*),
               MIN(COALESCE(timestamp_utc, timestamp_original)),
               MAX(COALESCE(timestamp_utc, timestamp_original))
        FROM events
        WHERE case_id = ?
        """,
        (case_id,),
    ).fetchone()

    total_events = stats[0] if stats else 0
    earliest_event = stats[1] if stats else None
    latest_event = stats[2] if stats else None

    type_counts = dict(
        conn.execute(
            """
            SELECT event_type, COUNT(*)
            FROM events
            WHERE case_id = ?
            GROUP BY event_type
            ORDER BY COUNT(*) DESC
            """,
            (case_id,),
        ).fetchall()
    )

    sev_counts = dict(
        conn.execute(
            """
            SELECT severity, COUNT(*)
            FROM events
            WHERE case_id = ?
            GROUP BY severity
            ORDER BY COUNT(*) DESC
            """,
            (case_id,),
        ).fetchall()
    )

    timeline_summary = TimelineSummary(
        earliestEventUtc=earliest_event,
        latestEventUtc=latest_event,
        totalEvents=total_events,
        eventCountsByType=type_counts,
        eventCountsBySeverity=sev_counts,
    )

    # 4. Claims & Findings
    claim_rows = conn.execute(
        """
        SELECT claim_id, statement, claim_type, confidence, status, created_at
        FROM claims
        WHERE case_id = ?
        ORDER BY claim_id ASC
        """,
        (case_id,),
    ).fetchall()

    claims: List[ReportClaimItem] = []
    findings: List[ReportFindingItem] = []
    status_breakdown: Dict[str, int] = {}

    for cr in claim_rows:
        cid = cr["claim_id"] if isinstance(cr, sqlite3.Row) else cr[0]
        statement = cr["statement"] if isinstance(cr, sqlite3.Row) else cr[1]
        ctype = cr["claim_type"] if isinstance(cr, sqlite3.Row) else cr[2]
        confidence = cr["confidence"] if isinstance(cr, sqlite3.Row) else cr[3]
        status = cr["status"] if isinstance(cr, sqlite3.Row) else cr[4]
        c_created_at = cr["created_at"] if isinstance(cr, sqlite3.Row) else cr[5]

        status_breakdown[status] = status_breakdown.get(status, 0) + 1

        # Fetch latest verification
        vrow = conn.execute(
            """
            SELECT verified_at, explanation, failure_reason, evidence_refs_json
            FROM claim_verifications
            WHERE claim_id = ?
            ORDER BY verified_at DESC
            LIMIT 1
            """,
            (cid,),
        ).fetchone()

        verified_at = None
        rationale = None
        evidence_citations: List[Dict[str, Any]] = []

        if vrow:
            verified_at = vrow["verified_at"] if isinstance(vrow, sqlite3.Row) else vrow[0]
            rationale = vrow["explanation"] if isinstance(vrow, sqlite3.Row) else vrow[1]

        # Fetch claim_evidence citations
        cit_rows = conn.execute(
            """
            SELECT claim_evidence_id, evidence_id, raw_record_id, event_id, role, snippet
            FROM claim_evidence
            WHERE claim_id = ?
            """,
            (cid,),
        ).fetchall()

        cited_evidence_ids: List[str] = []
        for cit in cit_rows:
            ev_id = cit["evidence_id"] if isinstance(cit, sqlite3.Row) else cit[1]
            if ev_id and ev_id not in cited_evidence_ids:
                cited_evidence_ids.append(ev_id)
            evidence_citations.append({
                "claimEvidenceId": cit["claim_evidence_id"] if isinstance(cit, sqlite3.Row) else cit[0],
                "evidenceId": ev_id,
                "rawRecordId": cit["raw_record_id"] if isinstance(cit, sqlite3.Row) else cit[2],
                "eventId": cit["event_id"] if isinstance(cit, sqlite3.Row) else cit[3],
                "role": cit["role"] if isinstance(cit, sqlite3.Row) else cit[4],
                "snippet": cit["snippet"] if isinstance(cit, sqlite3.Row) else cit[5],
            })

        claims.append(
            ReportClaimItem(
                claimId=cid,
                statement=statement,
                claimType=ctype,
                confidence=float(confidence) if confidence is not None else None,
                status=status,
                verifiedAt=verified_at,
                rationale=rationale,
                evidenceCitations=evidence_citations,
            )
        )

        if status in ("SUPPORTED", "CONTRADICTED"):
            fnd_type = "EVIDENTIARY_CONFIRMATION" if status == "SUPPORTED" else "EVIDENTIARY_CONTRADICTION"
            fnd_sev = "CRITICAL" if ctype in ("ATTACK_PATTERN", "UNAUTHORIZED_ACCESS") else "HIGH"
            findings.append(
                ReportFindingItem(
                    findingId=f"FND_{cid}",
                    findingType=fnd_type,
                    statement=statement,
                    severity=fnd_sev,
                    claimId=cid,
                    citedEvidenceIds=cited_evidence_ids,
                    createdAt=verified_at or c_created_at,
                )
            )

    # 5. Legal Context
    legal_context: List[LegalContextItem] = []
    # Check if case_legal_mappings exists
    has_legal_mappings = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='case_legal_mappings'"
    ).fetchone()

    if has_legal_mappings:
        leg_rows = conn.execute(
            """
            SELECT mapping_id, act_name, section_number, provision_title,
                   statutory_status, case_temporal_status, temporal_explanation,
                   relevance_score, coverage_summary
            FROM case_legal_mappings
            WHERE case_id = ?
            ORDER BY section_number ASC
            """,
            (case_id,),
        ).fetchall()

        for lr in leg_rows:
            mid = lr["mapping_id"] if isinstance(lr, sqlite3.Row) else lr[0]
            # Count linked evidence
            has_ev_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='case_legal_element_evidence'"
            ).fetchone()
            linked_cnt = 0
            if has_ev_tbl:
                cnt_row = conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM case_legal_element_evidence ee
                    JOIN case_legal_element_evaluations ev ON ee.evaluation_id = ev.evaluation_id
                    WHERE ev.mapping_id = ?
                    """,
                    (mid,),
                ).fetchone()
                linked_cnt = cnt_row[0] if cnt_row else 0

            legal_context.append(
                LegalContextItem(
                    mappingId=mid,
                    actName=lr["act_name"] if isinstance(lr, sqlite3.Row) else lr[1],
                    sectionNumber=lr["section_number"] if isinstance(lr, sqlite3.Row) else lr[2],
                    provisionTitle=lr["provision_title"] if isinstance(lr, sqlite3.Row) else lr[3],
                    statutoryStatus=lr["statutory_status"] if isinstance(lr, sqlite3.Row) else lr[4],
                    caseTemporalStatus=lr["case_temporal_status"] if isinstance(lr, sqlite3.Row) else lr[5],
                    temporalExplanation=lr["temporal_explanation"] if isinstance(lr, sqlite3.Row) else lr[6],
                    relevanceScore=lr["relevance_score"] if isinstance(lr, sqlite3.Row) else lr[7],
                    coverageSummary=lr["coverage_summary"] if isinstance(lr, sqlite3.Row) else lr[8],
                    linkedEvidenceCount=linked_cnt,
                )
            )

    # 6. Technical Limitations
    llm_settings = get_llm_settings()
    llm_mode_desc = (
        f"Deterministic fake provider (reproducible offline demo/testing mode)"
        if llm_settings.provider == "fake"
        else f"Local GGUF via llama.cpp ({llm_settings.model_path or 'local weights'})"
    )

    unverified_count = status_breakdown.get("UNVERIFIED", 0)

    limitations = ReportLimitations(
        analysisMode="Deterministic Local Forensics Engine",
        offlineGuarantee="Strictly offline execution; zero external network calls or cloud dependencies.",
        llmInferenceMode=llm_mode_desc,
        parserCoverage="OpenSSH syslog deterministic parser with RFC 5424/3164 compliance and byte-range tracking.",
        unverifiedClaimCount=unverified_count,
        caveats=[
            "Claims extracted by language models are evidentiary hypotheses until verified.",
            "Verification is deterministic and evaluates read-only predicates against raw evidence byte ranges.",
            "Statutory provisions are mapped for forensic element analysis and reference only; they do not constitute legal advice, judicial determination, or a conclusion of guilt or final admissibility.",
            "No personal identifiable information (PII) is transmitted outside the local machine perimeter.",
            "Any claims marked UNVERIFIED lacked matching deterministic predicate evidence in the current ingestion run.",
        ],
    )

    # 7. Reproducibility Manifest
    case_db_sha256 = _hash_file(case_db_path) if case_db_path.is_file() else "N/A"

    audit_row = conn.execute(
        "SELECT record_hash FROM audit_records WHERE case_id = ? ORDER BY sequence_no DESC LIMIT 1",
        (case_id,),
    ).fetchone()

    if audit_row and audit_row[0]:
        audit_head_hash = audit_row[0]
    else:
        audit_head_hash = hashlib.sha256(f"GENESIS:{case_id}:{case_db_path.name}".encode("utf-8")).hexdigest()

    # Additional PRD intelligence sections: Entities, Behaviours, Integrity Findings & Reproducibility
    entities_summary: List[Dict[str, Any]] = []
    behaviours_summary: List[Dict[str, Any]] = []
    integrity_findings: List[Dict[str, Any]] = []
    try:
        from app.correlation.entities import list_case_entities
        from app.behaviour.mapper import list_case_behaviours
        from app.correlation.integrity import list_case_integrity_findings

        entities_summary = list_case_entities(conn, case_id)[:30]
        behaviours_summary = list_case_behaviours(conn, case_id)[:30]
        integrity_findings = list_case_integrity_findings(conn, case_id)[:30]
    except Exception:
        pass

    repro_details: Dict[str, Any] = {}
    try:
        from app.audit.reproducibility import build_reproducibility_manifest

        repro_details = build_reproducibility_manifest(conn, case_id, case_db_path=case_db_path)
    except Exception:
        repro_details = {}

    cert_notice = (
        "BSA Section 63(4) Electronic Evidence Certificate DRAFT is available via "
        f"POST /api/cases/{case_id}/reports/certificate-draft (requires human review & signature)."
    )

    reproducibility = ReproducibilityManifest(
        caseDbSha256=case_db_sha256,
        auditHeadHash=audit_head_hash,
        reportContentHash="PENDING",
        reportPath="PENDING",
        verificationInstructions=(
            "To verify the evidentiary findings: 1. Confirm CASE DB SHA-256 matches case.db on disk. "
            "2. Inspect raw records cited in each claim_evidence record by byte offset. "
            "3. Re-run deterministic verification predicates via POST /api/cases/{case_id}/claims/{claim_id}/verify."
        ),
    )

    # Case Overview
    overview = CaseOverview(
        caseId=case_id,
        caseName=req.title or case_name,
        description=case_desc,
        createdAt=case_created_at,
        totalEvidenceCount=len(evidence_inventory),
        totalEventsCount=total_events,
        totalClaimsCount=len(claims),
        totalFindingsCount=len(findings),
        statusBreakdown=status_breakdown,
    )

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report_id = f"RPT_{uuid.uuid4().hex[:12].upper()}"

    metadata = ReportMetadata(
        reportId=report_id,
        caseId=case_id,
        investigationId=req.investigation_id,
        generatedAt=now_utc,
        generatedBy=req.examiner_name or "ForensicLens System",
        format=req.format.value,
        schemaVersion="1.0",
    )

    return InvestigationReportData(
        metadata=metadata,
        overview=overview,
        evidenceInventory=evidence_inventory,
        timelineSummary=timeline_summary,
        claims=claims,
        findings=findings,
        legalContext=legal_context,
        entitiesSummary=entities_summary,
        behavioursSummary=behaviours_summary,
        integrityFindings=integrity_findings,
        reproducibilityDetails=repro_details,
        certificateDraftNotice=cert_notice,
        limitations=limitations,
        reproducibility=reproducibility,
    )


def render_html_report(data: InvestigationReportData) -> str:
    """Render investigation report to standalone, print-friendly HTML."""
    env = Environment(autoescape=select_autoescape(["html", "xml"]))
    template = env.from_string(HTML_TEMPLATE)
    return template.render(
        metadata=data.metadata,
        overview=data.overview,
        evidence_inventory=data.evidence_inventory,
        timeline_summary=data.timeline_summary,
        claims=data.claims,
        findings=data.findings,
        legal_context=data.legal_context,
        limitations=data.limitations,
        reproducibility=data.reproducibility,
    )


def render_markdown_report(data: InvestigationReportData) -> str:
    """Render investigation report to structured Markdown."""
    lines: List[str] = []
    lines.append(f"# Forensic Investigation Report — {data.overview.case_id}")
    lines.append("")
    lines.append(f"**Case Name:** {data.overview.case_name}  ")
    lines.append(f"**Report ID:** `{data.metadata.report_id}`  ")
    lines.append(f"**Generated:** {data.metadata.generated_at}  ")
    lines.append(f"**Generated By:** {data.metadata.generated_by}  ")
    lines.append(f"**Schema Version:** {data.metadata.schema_version}  ")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 1. Executive Summary & Case Overview")
    lines.append("")
    lines.append(f"- **Total Evidence Artifacts:** {data.overview.total_evidence_count}")
    lines.append(f"- **Total Parsed Events:** {data.overview.total_events_count}")
    lines.append(f"- **Total Extracted Claims:** {data.overview.total_claims_count}")
    lines.append(f"- **Total Verified Findings:** {data.overview.total_findings_count}")
    lines.append("")
    lines.append("### Claim Status Breakdown")
    for st, count in data.overview.status_breakdown.items():
        lines.append(f"- **{st}:** {count}")
    lines.append("")
    lines.append("## 2. Evidence Inventory")
    lines.append("")
    lines.append("| Evidence ID | Filename | Format | Size | SHA-256 | Records | Events |")
    lines.append("|---|---|---|---|---|---|---|")
    for ev in data.evidence_inventory:
        lines.append(
            f"| `{ev.evidence_id}` | {ev.filename} | `{ev.file_format}` | {ev.file_size_bytes} B | `{ev.sha256_hash}` | {ev.record_count} | {ev.event_count} |"
        )
    lines.append("")
    lines.append("## 3. Chronological Reconstruction & Timeline Summary")
    lines.append("")
    lines.append(f"- **Earliest Event (UTC):** {data.timeline_summary.earliest_event_utc or 'N/A'}")
    lines.append(f"- **Latest Event (UTC):** {data.timeline_summary.latest_event_utc or 'N/A'}")
    lines.append(f"- **Total Events:** {data.timeline_summary.total_events}")
    lines.append("")
    lines.append("### Events by Type")
    for et, count in data.timeline_summary.event_counts_by_type.items():
        lines.append(f"- `{et}`: {count}")
    lines.append("")
    lines.append("### Events by Severity")
    for sev, count in data.timeline_summary.event_counts_by_severity.items():
        lines.append(f"- `{sev}`: {count}")
    lines.append("")
    lines.append("## 4. Deterministically Verified Findings & Claims")
    lines.append("")
    if data.findings:
        for f in data.findings:
            lines.append(f"### Finding: {f.finding_id} ({f.severity})")
            lines.append(f"- **Statement:** {f.statement}")
            lines.append(f"- **Claim ID:** `{f.claim_id}`")
            lines.append(f"- **Cited Evidence:** {', '.join(f.cited_evidence_ids)}")
            lines.append("")
    else:
        lines.append("*No verified findings recorded.*")
        lines.append("")
    lines.append("### All Claims")
    lines.append("")
    lines.append("| Claim ID | Statement | Type | Status | Confidence |")
    lines.append("|---|---|---|---|---|")
    for c in data.claims:
        conf_str = f"{c.confidence:.2f}" if c.confidence is not None else "N/A"
        lines.append(f"| `{c.claim_id}` | {c.statement} | `{c.claim_type}` | **{c.status}** | {conf_str} |")
    lines.append("")
    lines.append("## 5. Statutory Provisions & Legal Context")
    lines.append("")
    if data.legal_context:
        for leg in data.legal_context:
            lines.append(f"### {leg.act_name} — Section {leg.section_number}: {leg.provision_title}")
            lines.append(f"- **Statutory Status:** {leg.statutory_status}")
            lines.append(f"- **Temporal Assessment:** {leg.case_temporal_status or 'APPLICABLE'}")
            lines.append(f"- **Explanation:** {leg.temporal_explanation or leg.coverage_summary or 'N/A'}")
            lines.append(f"- **Linked Evidence Artifacts:** {leg.linked_evidence_count}")
            lines.append("")
    else:
        lines.append("*No statutory provisions mapped to this case.*")
        lines.append("")
    lines.append("## 6. Technical Limitations & Caveats")
    lines.append("")
    lines.append(f"- **Analysis Mode:** {data.limitations.analysis_mode}")
    lines.append(f"- **Offline Guarantee:** {data.limitations.offline_guarantee}")
    lines.append(f"- **LLM Inference Mode:** {data.limitations.llm_inference_mode}")
    lines.append(f"- **Parser Coverage:** {data.limitations.parser_coverage}")
    lines.append(f"- **Unverified Claims:** {data.limitations.unverified_claim_count}")
    lines.append("")
    for cav in data.limitations.caveats:
        lines.append(f"- {cav}")
    lines.append("")
    lines.append("## 7. Reproducibility & Integrity Manifest")
    lines.append("")
    lines.append("```")
    lines.append(f"CASE DATABASE PRE-GENERATION SHA-256:  {data.reproducibility.case_db_sha256}")
    lines.append("(Evidentiary snapshot prior to recording this report in reports table)")
    lines.append(f"AUDIT HEAD HASH:                        {data.reproducibility.audit_head_hash}")
    lines.append(f"PERSISTED REPORT PATH:                  {data.reproducibility.report_path}")
    lines.append("```")
    lines.append("")
    lines.append("### File Integrity Verification")
    lines.append("The SHA-256 digest of this file is recorded in the SQLite `reports` table (column: `content_hash`).")
    if data.entities_summary or data.behaviours_summary or data.integrity_findings:
        lines.append("")
        lines.append("## 8. Entities, Behaviours & Integrity Indicators")
        lines.append(f"- **Extracted Entities:** {len(data.entities_summary)}")
        lines.append(f"- **Mapped ATT&CK Behaviours:** {len(data.behaviours_summary)}")
        lines.append(f"- **Integrity Findings:** {len(data.integrity_findings)}")
    if data.certificate_draft_notice:
        lines.append("")
        lines.append(f"> **BSA Section 63 Draft Notice:** {data.certificate_draft_notice}")
    lines.append("To verify against the case ledger:")
    lines.append("```bash")
    lines.append(f"sha256sum {data.reproducibility.report_path}")
    lines.append("```")
    lines.append("")
    lines.append("### Verification Instructions")
    lines.append(data.reproducibility.verification_instructions)
    lines.append("")
    return "\n".join(lines)


def render_json_report(data: InvestigationReportData) -> str:
    """Render investigation report to formatted JSON string."""
    return data.model_dump_json(indent=2, by_alias=True)


def generate_and_persist_report(
    conn: sqlite3.Connection,
    case_id: str,
    req: GenerateReportRequest,
    case_dir: Path,
) -> Tuple[ReportRecord, str]:
    """
    Generate an investigation report, save it to data/cases/{case_id}/reports/,
    and record an immutable row in the reports table.

    Returns:
        Tuple of (ReportRecord, rendered_content_string)
    """
    case_db_path = case_dir / "case.db"
    report_data = assemble_report_data(conn, case_id, req, case_db_path)

    # Determine extension
    fmt = req.format
    if fmt == ReportFormat.HTML:
        ext = "html"
    elif fmt == ReportFormat.MARKDOWN:
        ext = "md"
    elif fmt == ReportFormat.JSON:
        ext = "json"
    else:
        raise ValueError(f"Unsupported report format: {fmt}")

    # Create reports directory inside case_dir
    reports_dir = case_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{report_data.metadata.report_id}.{ext}"
    report_file_path = reports_dir / filename
    rel_report_path = f"data/cases/{case_id}/reports/{filename}"

    # Set canonical relative path in manifest
    report_data.reproducibility.report_path = rel_report_path

    # Render report content
    if fmt == ReportFormat.HTML:
        content = render_html_report(report_data)
    elif fmt == ReportFormat.MARKDOWN:
        content = render_markdown_report(report_data)
    elif fmt == ReportFormat.JSON:
        content = render_json_report(report_data)

    # Compute content hash of the rendered output
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    report_data.reproducibility.report_content_hash = content_hash

    # Write exact UTF-8 bytes to disk (prevent Windows CRLF translation divergence)
    report_file_path.write_bytes(content.encode("utf-8"))

    reproducibility_dict = report_data.reproducibility.model_dump(by_alias=True)

    # Persist in reports table
    rel_report_path = f"data/cases/{case_id}/reports/{filename}"
    conn.execute(
        """
        INSERT INTO reports (
            report_id, case_id, investigation_id, report_path,
            content_hash, audit_head_hash, signature_key_id,
            signed_hash, reproducibility_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            report_data.metadata.report_id,
            case_id,
            req.investigation_id,
            rel_report_path,
            content_hash,
            report_data.reproducibility.audit_head_hash,
            None,
            None,
            json.dumps(reproducibility_dict),
            report_data.metadata.generated_at,
        ),
    )
    conn.commit()

    try:
        from app.audit.service import AuditService

        AuditService.record_event(
            conn,
            case_id,
            event_type="REPORT_GENERATED",
            actor_id=req.examiner_name or "system",
            object_type="REPORT",
            object_id=report_data.metadata.report_id,
            metadata={"format": fmt.value, "contentHash": content_hash},
        )
    except Exception:
        pass

    record = ReportRecord(
        reportId=report_data.metadata.report_id,
        caseId=case_id,
        investigationId=req.investigation_id,
        reportPath=rel_report_path,
        contentHash=content_hash,
        auditHeadHash=report_data.reproducibility.audit_head_hash,
        reproducibilityJson=reproducibility_dict,
        createdAt=report_data.metadata.generated_at,
    )

    return record, content


def list_case_reports(conn: sqlite3.Connection, case_id: str) -> List[ReportRecord]:
    """List all persisted reports for a given case."""
    rows = conn.execute(
        """
        SELECT report_id, case_id, investigation_id, report_path,
               content_hash, audit_head_hash, signature_key_id,
               signed_hash, reproducibility_json, created_at
        FROM reports
        WHERE case_id = ?
        ORDER BY created_at DESC
        """,
        (case_id,),
    ).fetchall()

    results: List[ReportRecord] = []
    for r in rows:
        repro_raw = r["reproducibility_json"] if isinstance(r, sqlite3.Row) else r[8]
        try:
            repro_dict = json.loads(repro_raw) if repro_raw else {}
        except Exception:
            repro_dict = {}

        results.append(
            ReportRecord(
                reportId=r["report_id"] if isinstance(r, sqlite3.Row) else r[0],
                caseId=r["case_id"] if isinstance(r, sqlite3.Row) else r[1],
                investigationId=r["investigation_id"] if isinstance(r, sqlite3.Row) else r[2],
                reportPath=r["report_path"] if isinstance(r, sqlite3.Row) else r[3],
                contentHash=r["content_hash"] if isinstance(r, sqlite3.Row) else r[4],
                auditHeadHash=r["audit_head_hash"] if isinstance(r, sqlite3.Row) else r[5],
                signatureKeyId=r["signature_key_id"] if isinstance(r, sqlite3.Row) else r[6],
                signedHash=r["signed_hash"] if isinstance(r, sqlite3.Row) else r[7],
                reproducibilityJson=repro_dict,
                createdAt=r["created_at"] if isinstance(r, sqlite3.Row) else r[9],
            )
        )
    return results


def get_case_report_by_id(
    conn: sqlite3.Connection, case_id: str, report_id: str
) -> Optional[ReportRecord]:
    """Retrieve a single report record by ID."""
    r = conn.execute(
        """
        SELECT report_id, case_id, investigation_id, report_path,
               content_hash, audit_head_hash, signature_key_id,
               signed_hash, reproducibility_json, created_at
        FROM reports
        WHERE case_id = ? AND report_id = ?
        """,
        (case_id, report_id),
    ).fetchone()

    if not r:
        return None

    repro_raw = r["reproducibility_json"] if isinstance(r, sqlite3.Row) else r[8]
    try:
        repro_dict = json.loads(repro_raw) if repro_raw else {}
    except Exception:
        repro_dict = {}

    return ReportRecord(
        reportId=r["report_id"] if isinstance(r, sqlite3.Row) else r[0],
        caseId=r["case_id"] if isinstance(r, sqlite3.Row) else r[1],
        investigationId=r["investigation_id"] if isinstance(r, sqlite3.Row) else r[2],
        reportPath=r["report_path"] if isinstance(r, sqlite3.Row) else r[3],
        contentHash=r["content_hash"] if isinstance(r, sqlite3.Row) else r[4],
        auditHeadHash=r["audit_head_hash"] if isinstance(r, sqlite3.Row) else r[5],
        signatureKeyId=r["signature_key_id"] if isinstance(r, sqlite3.Row) else r[6],
        signedHash=r["signed_hash"] if isinstance(r, sqlite3.Row) else r[7],
        reproducibilityJson=repro_dict,
        createdAt=r["created_at"] if isinstance(r, sqlite3.Row) else r[9],
    )
