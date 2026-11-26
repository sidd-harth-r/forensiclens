"""
Automated Statutory Elements Coverage & Case Legal Mapping Engine (FR-31..FR-34).

Evaluates statutory elements deterministically against verified case facts
(supported claims, normalized events, evidence SHA-256 artifacts, and integrity
findings) into four strict outcomes:
- SUPPORTED
- PARTIAL
- NOT_SUPPORTED
- REQUIRES_HUMAN_JUDGMENT

Never asserts guilt, criminal liability, or evidentiary admissibility.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.legal.case_service import CaseLegalService
from app.legal.importer import import_curated_corpus
from app.legal.models import CreateCaseLegalMappingRequest, ProceedingType
from app.legal.validator import STATUTORY_CROSSWALK, validate_legal_ids

logger = logging.getLogger(__name__)

EXTENDED_CORPUS_PATH = Path(__file__).resolve().parent / "data" / "extended_statutes_2026.json"


class CaseLegalMapRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    proposed_legal_ids: Optional[list[str]] = Field(None, alias="proposedLegalIds")
    conduct_date: Optional[str] = Field(None, alias="conductDate")
    proceeding_date: Optional[str] = Field(None, alias="proceedingDate")
    proceeding_institution_date: Optional[str] = Field(None, alias="proceedingInstitutionDate")
    pending_at_commencement: Optional[bool] = Field(None, alias="pendingAtCommencement")
    proceeding_type: Optional[ProceedingType] = Field(None, alias="proceedingType")


def import_extended_statutes(db_path: Path) -> Any:
    """Idempotently load the extended Indian statutory dataset into `legal_kb.db`."""
    return import_curated_corpus(EXTENDED_CORPUS_PATH, db_path)


def _gather_case_fact_signals(conn_case: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    conn_case.row_factory = sqlite3.Row
    ev_files = conn_case.execute(
        "SELECT evidence_id, object_hash, original_name FROM evidence_files WHERE case_id = ?",
        (case_id,),
    ).fetchall()
    supported_claims = conn_case.execute(
        "SELECT claim_id, claim_type, statement, subject, action, source_ip FROM claims WHERE case_id = ? AND status = 'SUPPORTED'",
        (case_id,),
    ).fetchall()
    event_types = {
        str(r["event_type"]).upper()
        for r in conn_case.execute(
            "SELECT DISTINCT event_type FROM events WHERE case_id = ? AND event_type IS NOT NULL",
            (case_id,),
        ).fetchall()
    }
    int_types = {
        str(r["finding_type"]).upper()
        for r in conn_case.execute(
            "SELECT DISTINCT finding_type FROM integrity_findings WHERE case_id = ?",
            (case_id,),
        ).fetchall()
    }
    beh_ids: set[str] = set()
    try:
        beh_ids = {
            str(r["technique_id"]).upper()
            for r in conn_case.execute(
                "SELECT DISTINCT technique_id FROM behaviour_mappings WHERE case_id = ?",
                (case_id,),
            ).fetchall()
        }
    except sqlite3.OperationalError:
        pass

    return {
        "hasEvidenceHashes": any(bool(r["object_hash"]) for r in ev_files),
        "evidenceCount": len(ev_files),
        "supportedClaims": [dict(r) for r in supported_claims],
        "eventTypes": event_types,
        "integrityTypes": int_types,
        "behaviourTechniques": beh_ids,
    }


def _score_element(
    element_key: str,
    requires_human_judgment: int,
    signals: dict[str, Any],
) -> tuple[str, str]:
    """
    Deterministically evaluate a statutory element without ever automating human/judicial determinations.
    """
    if int(requires_human_judgment or 0) == 1:
        return (
            "REQUIRES_HUMAN_JUDGMENT",
            "Element requires judicial / legal human determination (e.g., intent, lawful control, or statutory authorization); telemetry alone cannot establish this.",
        )

    key = element_key.lower()
    ev_types = signals["eventTypes"]
    supported_types = {str(c.get("claim_type") or "").upper() for c in signals["supportedClaims"]}
    has_evidence = signals["evidenceCount"] > 0 and signals["hasEvidenceHashes"]
    int_types = signals["integrityTypes"]
    beh = signals["behaviourTechniques"]

    if "section_63" in key or "admissibility" in key or "electronic_communication_preservation" in key:
        if has_evidence:
            return ("PARTIAL", "Cryptographic SHA-256 evidence hashes exist; formal BSA Section 63 certificate execution remains draft/human-verified.")
        return ("NOT_SUPPORTED", "No hashed electronic evidence records registered in this case.")

    if "log_retention" in key or "time_sync" in key:
        if "INTER_SOURCE_CLOCK_SKEW" in int_types:
            return ("PARTIAL", "Electronic logs preserved, but inter-source clock skew anomaly detected requiring NTP verification.")
        if has_evidence:
            return ("SUPPORTED", "Electronic logs preserved with no inter-source clock skew anomalies flagged.")
        return ("NOT_SUPPORTED", "No electronic logs available.")

    if "conceal" in key or "alter" in key or "false_electronic" in key:
        if int_types & {"TIME_REVERSAL", "TRUNCATED_OR_PARTIAL_FILE", "SEQUENCE_GAP", "HASH_MISMATCH"}:
            return ("PARTIAL", "Integrity indicator(s) observed in case evidence; forensic review required to distinguish benign cause from alteration.")
        return ("NOT_SUPPORTED", "No log alteration or integrity anomaly indicators observed.")

    if "access" in key or "identity" in key or "impersonation" in key or "stolen" in key or "deception" in key:
        if "AUTH_SUCCESS" in supported_types or "AUTH_FAILURE" in supported_types or ("T1110" in beh or "T1078" in beh or "T1548.003" in beh):
            if signals["supportedClaims"]:
                return ("SUPPORTED", "Observable technical authentication/access telemetry supported by verified claim(s).")
            return ("PARTIAL", "Relevant authentication telemetry observed, but lacking verified atomic claims or contextual intent proof.")
        if ev_types & {"AUTH_FAILURE", "AUTH_SUCCESS", "PROCESS_EXECUTION"}:
            return ("PARTIAL", "Raw event telemetry exists; formal supported claims or ownership facts are incomplete.")
        return ("NOT_SUPPORTED", "No supporting authentication or access events observed.")

    if "unauthorized_disclosure" in key or "personal_data" in key:
        if "T1005" in beh or "FILE_ACCESS" in ev_types:
            return ("PARTIAL", "File access or sensitive resource telemetry observed; confidentiality scope requires examiner review.")
        return ("NOT_SUPPORTED", "No sensitive file disclosure telemetry observed.")

    # Default observable technical element fallback
    if signals["supportedClaims"]:
        return ("PARTIAL", "Verified technical telemetry exists; complete statutory fulfillment requires contextual review.")
    return ("NOT_SUPPORTED", "No verified technical facts mapped to this element.")


def evaluate_legal_elements_coverage(
    conn_case: sqlite3.Connection,
    conn_legal: sqlite3.Connection,
    case_id: str,
    legal_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    """
    Build a deterministic Elements Coverage Matrix across mapped (or specified) statutes.
    """
    signals = _gather_case_fact_signals(conn_case, case_id)
    conn_legal.row_factory = sqlite3.Row

    if legal_ids is None:
        existing_resp = CaseLegalService.get_case_legal_provisions(
            case_id=case_id,
            conn_case=conn_case,
            status_filter="ALL",
        )
        target_ids = [
            p.provisionId
            for p in existing_resp.provisions
            if p.mappingStatus == "ACTIVE"
        ]
    else:
        target_ids = list(dict.fromkeys(legal_ids))

    matrix: list[dict[str, Any]] = []
    for lid in target_ids:
        prov = conn_legal.execute(
            "SELECT legal_id, act, section, title, status FROM legal_provisions WHERE legal_id = ?",
            (lid,),
        ).fetchone()
        if not prov:
            continue
        elems = conn_legal.execute(
            """
            SELECT element_key, description, category, requires_human_judgment, ordinal
            FROM legal_elements
            WHERE legal_id = ?
            ORDER BY ordinal ASC
            """,
            (lid,),
        ).fetchall()
        eval_items = []
        counts = {"SUPPORTED": 0, "PARTIAL": 0, "NOT_SUPPORTED": 0, "REQUIRES_HUMAN_JUDGMENT": 0}
        for el in elems:
            st, reason = _score_element(el["element_key"], el["requires_human_judgment"], signals)
            counts[st] += 1
            eval_items.append(
                {
                    "elementKey": el["element_key"],
                    "description": el["description"],
                    "category": el["category"],
                    "requiresHumanJudgment": bool(el["requires_human_judgment"]),
                    "coverageStatus": st,
                    "rationale": reason,
                }
            )
        matrix.append(
            {
                "legalId": prov["legal_id"],
                "act": prov["act"],
                "section": prov["section"],
                "title": prov["title"],
                "statutoryStatus": prov["status"],
                "summaryCounts": counts,
                "elements": eval_items,
            }
        )

    return {
        "caseId": case_id,
        "supportedClaimsCount": len(signals["supportedClaims"]),
        "provisionsEvaluated": len(matrix),
        "coverageMatrix": matrix,
        "disclaimer": (
            "Automated element coverage maps technical telemetry only. Elements marked "
            "REQUIRES_HUMAN_JUDGMENT cannot be resolved without human legal analysis. "
            "No guilt, liability, or admissibility determination is made."
        ),
    }


def _candidate_legal_ids_from_signals(signals: dict[str, Any]) -> list[str]:
    candidates: list[str] = ["LEG-BSA-SEC-63", "LEG-BSA-SEC-61"]
    ev_types = signals["eventTypes"]
    beh = signals["behaviourTechniques"]
    int_types = signals["integrityTypes"]

    if ev_types & {"AUTH_FAILURE", "AUTH_SUCCESS", "PROCESS_EXECUTION", "PRIVILEGE_ESCALATION"} or beh & {"T1110", "T1078", "T1548.003"}:
        candidates.extend(["LEG-ITACT-SEC-43", "LEG-ITACT-SEC-66", "LEG-ITACT-SEC-66C"])

    if int_types & {"TIME_REVERSAL", "TRUNCATED_OR_PARTIAL_FILE", "SEQUENCE_GAP", "HASH_MISMATCH"}:
        candidates.extend(["LEG-ITACT-SEC-65", "LEG-BNS-SEC-336"])

    if "T1005" in beh or "FILE_ACCESS" in ev_types:
        candidates.extend(["LEG-ITACT-SEC-72", "LEG-DPDP-SEC-8"])

    if signals["evidenceCount"] > 0:
        candidates.append("LEG-CERTIN-2022-DIR")

    return list(dict.fromkeys(candidates))


def map_case_legal_provisions(
    case_id: str,
    request: CaseLegalMapRequest,
    conn_case: sqlite3.Connection,
    conn_legal: sqlite3.Connection,
    current_user: str = "system",
) -> dict[str, Any]:
    """
    Auto-suggest and persist validated statutory mappings for a case + compute Elements Coverage Matrix.
    Strictly filters proposed legal_ids through the closed corpus validator (FR-34).
    """
    signals = _gather_case_fact_signals(conn_case, case_id)
    proposed = list(request.proposed_legal_ids) if request.proposed_legal_ids else _candidate_legal_ids_from_signals(signals)

    validation = validate_legal_ids(proposed, conn_legal)
    accepted_ids = [row["legal_id"] for row in validation["accepted"]]

    existing_resp = CaseLegalService.get_case_legal_provisions(
        case_id=case_id,
        conn_case=conn_case,
        status_filter="ALL",
    )
    existing_set = {
        p.provisionId
        for p in existing_resp.provisions
        if p.mappingStatus == "ACTIVE"
    }

    created_mappings: list[dict[str, Any]] = []
    skipped_existing: list[str] = []
    for lid in accepted_ids:
        if lid in existing_set:
            skipped_existing.append(lid)
            continue
        req = CreateCaseLegalMappingRequest(
            legalId=lid,
            relevanceScore=0.75,
            coverageSummary="Mapped from verified telemetry and closed statutory corpus validation.",
            caveatNotes="Automated statutory candidate mapping; requires human legal review before reliance.",
            mappingSource="DISCOVERY_CANDIDATE",
            conductDate=request.conduct_date,
            proceedingDate=request.proceeding_date,
            proceedingInstitutionDate=request.proceeding_institution_date,
            pendingAtCommencement=request.pending_at_commencement,
            proceedingType=request.proceeding_type,
        )
        mapped_item = CaseLegalService.create_provision_mapping(
            case_id=case_id,
            request=req,
            conn_case=conn_case,
            conn_legal=conn_legal,
            current_user=current_user,
        )
        created_mappings.append(mapped_item.model_dump())

    coverage = evaluate_legal_elements_coverage(conn_case, conn_legal, case_id, legal_ids=accepted_ids)
    return {
        "caseId": case_id,
        "mappedCount": len(created_mappings),
        "skippedExistingIds": skipped_existing,
        "acceptedLegalIds": accepted_ids,
        "droppedInvalidIds": validation["droppedInvalidIds"],
        "createdMappings": created_mappings,
        "elementsCoverage": coverage["coverageMatrix"],
        "crosswalkReferences": STATUTORY_CROSSWALK,
        "disclaimer": coverage["disclaimer"],
    }
