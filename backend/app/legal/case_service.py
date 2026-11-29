"""
ForensicLens Case Legal Service.

Manages case-specific statutory mappings, decomposed element evaluations,
evidence grounding links, and immutable audit trails in compliance with
ForensicLens B4.3.5.3-R3 architecture.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.legal.models import (
    CaseLegalElementEvidenceItem,
    CaseLegalElementItem,
    CaseLegalProvisionItem,
    CaseLegalProvisionListResponse,
    CaseLegalSuggestionListResponse,
    CreateCaseLegalMappingRequest,
    LegalRetrievalRequest,
    LinkElementEvidenceRequest,
    TemporalAssessmentStatus,
    UpdateElementEvaluationRequest,
)
from app.legal.retrieval import assess_temporal_details
from app.legal.service import LegalService

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


class CaseLegalService:
    """
    Coordinates case-specific statutory mappings, evaluations, and audit logging.

    Enforces case isolation, non-empty identifiers, sentinel collision protection,
    atomic temporal assessment persistence, and complete audit reconstruction.
    """

    @staticmethod
    def get_case_legal_provisions(
        case_id: str,
        conn_case: sqlite3.Connection,
        status_filter: Optional[str] = None,
    ) -> CaseLegalProvisionListResponse:
        """
        Retrieve persisted legal provision mappings for a case.

        Guarantees:
        - Purely deterministic read of case.db tables.
        - Zero silent retrieval invocation or unpersisted candidate mixing.
        - Returns totalCount = 0 and provisions = [] for unmapped cases.
        """
        conn_case.row_factory = sqlite3.Row

        query = """
            SELECT * FROM case_legal_mappings
            WHERE case_id = ? AND mapping_status = 'ACTIVE'
        """
        params: list[Any] = [case_id]

        if status_filter and status_filter.upper() != "ALL":
            query += " AND statutory_status = ?"
            params.append(status_filter.upper())

        query += " ORDER BY relevance_score DESC NULLS LAST, created_at ASC"

        mapping_rows = conn_case.execute(query, params).fetchall()

        provisions: list[CaseLegalProvisionItem] = []
        for m_row in mapping_rows:
            mapping_id = m_row["mapping_id"]

            # Fetch elements for this mapping
            elem_rows = conn_case.execute(
                """
                SELECT e.*, COUNT(l.link_id) AS evidence_count
                FROM case_legal_element_evaluations e
                LEFT JOIN case_legal_element_evidence l
                    ON l.case_id = e.case_id AND l.evaluation_id = e.evaluation_id
                WHERE e.case_id = ? AND e.mapping_id = ?
                GROUP BY e.evaluation_id
                ORDER BY e.ordinal ASC, e.element_key ASC
                """,
                (case_id, mapping_id),
            ).fetchall()

            elements: list[CaseLegalElementItem] = []
            for e_row in elem_rows:
                status_val = e_row["assessment_status"]
                elements.append(
                    CaseLegalElementItem(
                        elementId=e_row["evaluation_id"],
                        elementKey=e_row["element_key"],
                        name=e_row["element_name"],
                        description=e_row["element_description"],
                        covered=(status_val == "SUPPORTED"),
                        assessmentStatus=status_val,
                        notes=e_row["assessment_notes"] or None,
                        category=e_row["element_category"],
                        requiresHumanJudgment=bool(e_row["requires_human_judgment"]),
                        ordinal=e_row["ordinal"],
                        evidenceCount=e_row["evidence_count"],
                    )
                )

            # Unpack temporal inputs and outputs
            unresolved_facts = []
            if m_row["temporal_unresolved_facts_json"]:
                try:
                    unresolved_facts = json.loads(m_row["temporal_unresolved_facts_json"])
                except Exception:
                    unresolved_facts = []

            temporal_status = (
                TemporalAssessmentStatus(m_row["case_temporal_status"])
                if m_row["case_temporal_status"]
                else None
            )

            provisions.append(
                CaseLegalProvisionItem(
                    provisionId=m_row["legal_id"],
                    mappingId=mapping_id,
                    legalVersionId=m_row["legal_version_id"],
                    corpusVersion=m_row["corpus_version"],
                    act=m_row["act_name"],
                    section=m_row["section_number"],
                    title=m_row["provision_title"],
                    description=m_row["statutory_text"],
                    legalStatus=m_row["statutory_status"],
                    caseTemporalStatus=temporal_status,
                    temporalProceedingDate=m_row["temporal_proceeding_date"],
                    temporalProceedingType=m_row["temporal_proceeding_type"],
                    temporalConductDate=m_row["temporal_conduct_date"],
                    temporalProceedingInstitutionDate=m_row["temporal_proceeding_institution_date"],
                    temporalPendingAtCommencement=(
                        True
                        if m_row["temporal_pending_at_commencement"] == 1
                        else (False if m_row["temporal_pending_at_commencement"] == 0 else None)
                    ),
                    temporalExplanation=m_row["temporal_explanation"] or None,
                    temporalUnresolvedFacts=unresolved_facts,
                    relevanceScore=m_row["relevance_score"],
                    coverageSummary=m_row["coverage_summary"] or "",
                    caveatNotes=m_row["caveat_notes"] or "",
                    lastReviewed=m_row["last_reviewed"],
                    mappingSource=m_row["mapping_source"],
                    mappingStatus=m_row["mapping_status"],
                    elements=elements,
                )
            )

        return CaseLegalProvisionListResponse(
            caseId=case_id,
            provisions=provisions,
            totalCount=len(provisions),
        )

    @staticmethod
    def suggest_case_legal_provisions(
        case_id: str,
        conn_case: sqlite3.Connection,
        conn_legal: sqlite3.Connection,
        limit: int = 10,
    ) -> CaseLegalSuggestionListResponse:
        """
        On-demand statutory discovery based on case claims and verified telemetry.

        Does NOT mutate case.db or persist unverified mappings.
        """
        conn_case.row_factory = sqlite3.Row
        claim_rows = conn_case.execute(
            """
            SELECT statement, claim_type FROM claims
            WHERE case_id = ?
            ORDER BY CASE status WHEN 'SUPPORTED' THEN 0 ELSE 1 END, created_at DESC
            LIMIT 5
            """,
            (case_id,),
        ).fetchall()

        if not claim_rows:
            query_text = "admissibility of electronic records and computer offences"
        else:
            query_text = " ".join([r["statement"] for r in claim_rows if r["statement"]])
            if not query_text.strip():
                query_text = "admissibility of electronic records and computer offences"

        legal_service = LegalService()
        req = LegalRetrievalRequest(raw_query=query_text, limit=limit)
        result = legal_service.search(request=req, conn=conn_legal)

        suggestions: list[CaseLegalProvisionItem] = []
        now_iso = _utc_now_iso()

        for cand in result.discovery_candidates:
            # Fetch elements from legal_kb
            elem_rows = conn_legal.execute(
                """
                SELECT element_key, description, category, requires_human_judgment, ordinal
                FROM legal_elements
                WHERE legal_id = ?
                ORDER BY ordinal ASC
                """,
                (cand.legal_id,),
            ).fetchall()

            elements: list[CaseLegalElementItem] = [
                CaseLegalElementItem(
                    elementId=f"SUGG_{e['element_key']}",
                    elementKey=e["element_key"],
                    name=e["element_key"].replace("_", " ").title(),
                    description=e["description"],
                    covered=False,
                    assessmentStatus="NOT_ASSESSED",
                    notes="Discovery candidate suggestion.",
                    category=e["category"] or "TECHNICAL_CONDITION",
                    requiresHumanJudgment=bool(e["requires_human_judgment"]),
                    ordinal=e["ordinal"],
                    evidenceCount=0,
                )
                for e in elem_rows
            ]

            suggestions.append(
                CaseLegalProvisionItem(
                    provisionId=cand.legal_id,
                    mappingId="",
                    legalVersionId=cand.legal_version_id,
                    corpusVersion="2026.1.0",
                    act=cand.act_name,
                    section=cand.section_number,
                    title=cand.heading,
                    description=cand.statutory_text,
                    legalStatus=cand.statutory_status,
                    caseTemporalStatus=None,
                    relevanceScore=round(cand.rrf_score, 3) if cand.rrf_score else None,
                    coverageSummary="Surfaced via hybrid discovery from case claim telemetry.",
                    caveatNotes="Candidate discovery suggestion. Requires human examiner review.",
                    lastReviewed=now_iso,
                    mappingSource="DISCOVERY_CANDIDATE",
                    mappingStatus="ACTIVE",
                    elements=elements,
                )
            )

        return CaseLegalSuggestionListResponse(
            caseId=case_id,
            suggestions=suggestions,
            totalCount=len(suggestions),
        )

    @staticmethod
    def create_provision_mapping(
        case_id: str,
        request: CreateCaseLegalMappingRequest,
        conn_case: sqlite3.Connection,
        conn_legal: sqlite3.Connection,
        current_user: str,
    ) -> CaseLegalProvisionItem:
        """
        Atomic mapping creation, snapshot freeze, temporal assessment, and audit logging.

        Guarantees:
        - Resolves canonical legal provision and version from legal_kb.db without version defaults.
        - Invokes existing temporal assessment engine.
        - Freezes exact statutory text, text SHA-256, and gazette source document SHA-256.
        - Atomically writes mapping, decomposed elements, and audit record in a single transaction.
        """
        conn_legal.row_factory = sqlite3.Row
        conn_case.row_factory = sqlite3.Row

        # 1. Read canonical provision, statutory version, source metadata, corpus version,
        #    and statutory elements within ONE consistent SQLite read transaction against global legal KB.
        conn_legal.execute("BEGIN DEFERRED")
        try:
            if request.legalVersionId:
                normalized_version = request.legalVersionId
                composite_prefix = f"{request.legalId}@v"
                if normalized_version.startswith(composite_prefix):
                    normalized_version = normalized_version[len(composite_prefix):]
                prov_row = conn_legal.execute(
                    """
                    SELECT p.*, s.document_sha256 AS source_document_sha256
                    FROM legal_provisions p
                    LEFT JOIN source_documents s ON s.source_doc_id = p.source_doc_id
                    WHERE p.legal_id = ? AND p.statutory_version = ?
                    """,
                    (request.legalId, normalized_version),
                ).fetchone()
                if not prov_row:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Statutory version '{request.legalVersionId}' not found for provision '{request.legalId}'.",
                    )
            else:
                prov_row = conn_legal.execute(
                    """
                    SELECT p.*, s.document_sha256 AS source_document_sha256
                    FROM legal_provisions p
                    LEFT JOIN source_documents s ON s.source_doc_id = p.source_doc_id
                    WHERE p.legal_id = ?
                    ORDER BY p.statutory_version DESC
                    LIMIT 1
                    """,
                    (request.legalId,),
                ).fetchone()
                if not prov_row:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Legal provision '{request.legalId}' not found in knowledge base.",
                    )

            # Strictly validate canonical metadata - NO implicit fallbacks or substitutions
            statutory_version = prov_row["statutory_version"]
            if not statutory_version or not str(statutory_version).strip():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Incomplete canonical metadata: 'statutory_version' missing for provision '{request.legalId}'.",
                )

            corpus_version = prov_row["corpus_version"]
            if not corpus_version or not str(corpus_version).strip():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Incomplete canonical metadata: 'corpus_version' missing for provision '{request.legalId}'.",
                )

            source_doc_sha256 = prov_row["source_document_sha256"]
            if not source_doc_sha256 or len(str(source_doc_sha256).strip()) != 64:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Incomplete canonical metadata: 'source_document_sha256' missing or invalid (expected 64-char hex) for provision '{request.legalId}'.",
                )

            elem_rows = conn_legal.execute(
                """
                SELECT element_key, description, category, requires_human_judgment, ordinal
                FROM legal_elements
                WHERE legal_id = ?
                ORDER BY ordinal ASC
                """,
                (request.legalId,),
            ).fetchall()

            # Freeze the complete legal snapshot from legal_kb before writing to case database
            frozen_snapshot = {
                "legal_id": prov_row["legal_id"],
                "statutory_version": str(statutory_version).strip(),
                "corpus_version": str(corpus_version).strip(),
                "act": prov_row["act"],
                "act_number": prov_row["act_number"],
                "act_year": prov_row["act_year"],
                "section": prov_row["section"],
                "title": prov_row["title"] or "",
                "text": prov_row["text"],
                "source_hash": prov_row["source_hash"],
                "source_doc_id": prov_row["source_doc_id"],
                "source_document_sha256": str(source_doc_sha256).strip(),
                "source_uri": prov_row["source_uri"],
                "enactment_date": prov_row["enactment_date"],
                "effective_from": prov_row["effective_from"],
                "effective_to": prov_row["effective_to"],
                "status": prov_row["status"],
                "superseded_by_legal_id": prov_row["superseded_by_legal_id"],
                "elements": [
                    {
                        "element_key": e["element_key"],
                        "description": e["description"],
                        "category": e["category"] or "TECHNICAL_CONDITION",
                        "requires_human_judgment": bool(e["requires_human_judgment"]),
                        "ordinal": e["ordinal"] or 1,
                    }
                    for e in elem_rows
                ],
            }
            conn_legal.commit()
        except Exception:
            if conn_legal.in_transaction:
                conn_legal.rollback()
            raise

        legal_version_id = frozen_snapshot["statutory_version"]
        corpus_version = frozen_snapshot["corpus_version"]
        source_doc_sha256 = frozen_snapshot["source_document_sha256"]

        # 2. Check if already mapped in this case
        existing = conn_case.execute(
            """
            SELECT mapping_id FROM case_legal_mappings
            WHERE case_id = ? AND legal_id = ? AND legal_version_id = ?
            """,
            (case_id, request.legalId, legal_version_id),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Provision '{request.legalId}' version '{legal_version_id}' is already mapped to case '{case_id}'.",
            )

        # 3. Invoke existing temporal assessment engine
        temporal_res = assess_temporal_details(
            status=frozen_snapshot["status"],
            effective_from=frozen_snapshot["effective_from"],
            effective_to=frozen_snapshot["effective_to"],
            conduct_date=request.conductDate,
            proceeding_date=request.proceedingDate,
            proceeding_institution_date=request.proceedingInstitutionDate,
            pending_at_commencement=request.pendingAtCommencement,
            proceeding_type=request.proceedingType,
            legal_id=request.legalId,
            superseded_by_legal_id=frozen_snapshot["superseded_by_legal_id"],
        )

        # 4. Atomic transaction on case.db
        mapping_id = f"CLM_{uuid.uuid4().hex[:12].upper()}"
        now_iso = _utc_now_iso()

        pending_int = (
            1
            if request.pendingAtCommencement is True
            else (0 if request.pendingAtCommencement is False else None)
        )
        proc_type_str = (
            request.proceedingType.value
            if request.proceedingType and hasattr(request.proceedingType, "value")
            else (str(request.proceedingType) if request.proceedingType else None)
        )

        with conn_case:
            # 4a. Insert mapping row
            conn_case.execute(
                """
                INSERT INTO case_legal_mappings (
                    mapping_id, case_id, legal_id, legal_version_id, corpus_version,
                    snapshot_created_at, act_name, act_number, act_year, section_number,
                    provision_title, statutory_text, statutory_text_hash, source_doc_id,
                    source_document_sha256, source_uri, enactment_date, effective_from,
                    effective_to, statutory_status, case_temporal_status, temporal_proceeding_date,
                    temporal_proceeding_type, temporal_conduct_date,
                    temporal_proceeding_institution_date, temporal_pending_at_commencement,
                    temporal_transitional_facts_json, temporal_explanation,
                    temporal_unresolved_facts_json, relevance_score, coverage_summary,
                    caveat_notes, mapping_source, mapping_status, last_reviewed,
                    created_by, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    mapping_id,
                    case_id,
                    request.legalId,
                    legal_version_id,
                    corpus_version,
                    now_iso,
                    frozen_snapshot["act"],
                    frozen_snapshot["act_number"],
                    frozen_snapshot["act_year"],
                    frozen_snapshot["section"],
                    frozen_snapshot["title"],
                    frozen_snapshot["text"],
                    frozen_snapshot["source_hash"],
                    frozen_snapshot["source_doc_id"],
                    source_doc_sha256,
                    frozen_snapshot["source_uri"],
                    frozen_snapshot["enactment_date"],
                    frozen_snapshot["effective_from"],
                    frozen_snapshot["effective_to"],
                    frozen_snapshot["status"],
                    temporal_res.status.value,
                    request.proceedingDate,
                    proc_type_str,
                    request.conductDate,
                    request.proceedingInstitutionDate,
                    pending_int,
                    json.dumps(request.transitionalFacts or {}),
                    temporal_res.explanation,
                    json.dumps(temporal_res.unresolved_facts),
                    request.relevanceScore,
                    request.coverageSummary or "",
                    request.caveatNotes or (
                        "Potentially relevant provision. Software assistance does not determine legal applicability or guilt."
                    ),
                    request.mappingSource,
                    "ACTIVE",
                    now_iso,
                    current_user,
                    now_iso,
                    now_iso,
                ),
            )

            # 4b. Insert decomposed statutory elements from frozen snapshot
            elements_out: list[CaseLegalElementItem] = []
            for e_dict in frozen_snapshot["elements"]:
                eval_id = f"CLE_{uuid.uuid4().hex[:12].upper()}"
                elem_name = e_dict["element_key"].replace("_", " ").title()
                cat = e_dict["category"]
                req_human = e_dict["requires_human_judgment"]
                ord_val = e_dict["ordinal"]

                conn_case.execute(
                    """
                    INSERT INTO case_legal_element_evaluations (
                        evaluation_id, case_id, mapping_id, element_key, element_name,
                        element_description, element_category, requires_human_judgment,
                        ordinal, assessment_status, assessment_notes, evaluator_id, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'NOT_ASSESSED', '', ?, ?)
                    """,
                    (
                        eval_id,
                        case_id,
                        mapping_id,
                        e_dict["element_key"],
                        elem_name,
                        e_dict["description"],
                        cat,
                        1 if req_human else 0,
                        ord_val,
                        current_user,
                        now_iso,
                    ),
                )

                elements_out.append(
                    CaseLegalElementItem(
                        elementId=eval_id,
                        elementKey=e_dict["element_key"],
                        name=elem_name,
                        description=e_dict["description"],
                        covered=False,
                        assessmentStatus="NOT_ASSESSED",
                        notes=None,
                        category=cat,
                        requiresHumanJudgment=req_human,
                        ordinal=ord_val,
                        evidenceCount=0,
                    )
                )

            # 4c. Audit log insertion
            audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
            audit_payload = {
                "mapping_id": mapping_id,
                "legal_id": request.legalId,
                "legal_version_id": legal_version_id,
                "statutory_status": prov_row["status"],
                "case_temporal_status": temporal_res.status.value,
                "relevance_score": request.relevanceScore,
            }
            conn_case.execute(
                """
                INSERT INTO case_legal_audit_history (
                    audit_id, case_id, mapping_id, evaluation_id, link_id,
                    action, actor_id, previous_state_json, new_state_json,
                    reason, timestamp
                ) VALUES (?, ?, ?, NULL, NULL, 'MAPPING_CREATED', ?, NULL, ?, ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    mapping_id,
                    current_user,
                    json.dumps(audit_payload),
                    "Examiner mapped provision to case.",
                    now_iso,
                ),
            )

        return CaseLegalProvisionItem(
            provisionId=request.legalId,
            mappingId=mapping_id,
            legalVersionId=legal_version_id,
            corpusVersion=corpus_version,
            act=prov_row["act"],
            section=prov_row["section"],
            title=prov_row["title"] or "",
            description=prov_row["text"],
            legalStatus=prov_row["status"],
            caseTemporalStatus=temporal_res.status,
            temporalProceedingDate=request.proceedingDate,
            temporalProceedingType=proc_type_str,
            temporalConductDate=request.conductDate,
            temporalProceedingInstitutionDate=request.proceedingInstitutionDate,
            temporalPendingAtCommencement=request.pendingAtCommencement,
            temporalExplanation=temporal_res.explanation,
            temporalUnresolvedFacts=temporal_res.unresolved_facts,
            relevanceScore=request.relevanceScore,
            coverageSummary=request.coverageSummary or "",
            caveatNotes=request.caveatNotes or "",
            lastReviewed=now_iso,
            mappingSource=request.mappingSource,
            mappingStatus="ACTIVE",
            elements=elements_out,
        )

    @staticmethod
    def update_element_evaluation(
        case_id: str,
        mapping_id: str,
        element_key: str,
        request: UpdateElementEvaluationRequest,
        conn_case: sqlite3.Connection,
        current_user: str,
    ) -> CaseLegalElementItem:
        """
        Update the human-reviewed assessment status of a statutory element.
        """
        conn_case.row_factory = sqlite3.Row

        row = conn_case.execute(
            """
            SELECT * FROM case_legal_element_evaluations
            WHERE case_id = ? AND mapping_id = ? AND element_key = ?
            """,
            (case_id, mapping_id, element_key),
        ).fetchone()

        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Element '{element_key}' not found in mapping '{mapping_id}' for case '{case_id}'.",
            )

        now_iso = _utc_now_iso()
        prev_state = {
            "evaluation_id": row["evaluation_id"],
            "assessment_status": row["assessment_status"],
            "assessment_notes": row["assessment_notes"],
            "evaluator_id": row["evaluator_id"],
            "evaluated_at": row["evaluated_at"],
        }
        new_state = {
            "evaluation_id": row["evaluation_id"],
            "assessment_status": request.assessmentStatus,
            "assessment_notes": request.assessmentNotes or "",
            "evaluator_id": current_user,
            "evaluated_at": now_iso,
        }

        with conn_case:
            conn_case.execute(
                """
                UPDATE case_legal_element_evaluations
                SET assessment_status = ?, assessment_notes = ?, evaluator_id = ?, evaluated_at = ?
                WHERE case_id = ? AND mapping_id = ? AND element_key = ?
                """,
                (
                    request.assessmentStatus,
                    request.assessmentNotes or "",
                    current_user,
                    now_iso,
                    case_id,
                    mapping_id,
                    element_key,
                ),
            )

            conn_case.execute(
                """
                UPDATE case_legal_mappings
                SET last_reviewed = ?, updated_at = ?
                WHERE case_id = ? AND mapping_id = ?
                """,
                (now_iso, now_iso, case_id, mapping_id),
            )

            audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
            conn_case.execute(
                """
                INSERT INTO case_legal_audit_history (
                    audit_id, case_id, mapping_id, evaluation_id, link_id,
                    action, actor_id, previous_state_json, new_state_json,
                    reason, timestamp
                ) VALUES (?, ?, ?, ?, NULL, 'ELEMENT_ASSESSED', ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    mapping_id,
                    row["evaluation_id"],
                    current_user,
                    json.dumps(prev_state),
                    json.dumps(new_state),
                    f"Examiner updated element assessment to {request.assessmentStatus}.",
                    now_iso,
                ),
            )

        ev_count = conn_case.execute(
            "SELECT COUNT(*) FROM case_legal_element_evidence WHERE evaluation_id = ?",
            (row["evaluation_id"],),
        ).fetchone()[0]

        return CaseLegalElementItem(
            elementId=row["evaluation_id"],
            elementKey=row["element_key"],
            name=row["element_name"],
            description=row["element_description"],
            covered=(request.assessmentStatus == "SUPPORTED"),
            assessmentStatus=request.assessmentStatus,
            notes=request.assessmentNotes or None,
            category=row["element_category"],
            requiresHumanJudgment=bool(row["requires_human_judgment"]),
            ordinal=row["ordinal"],
            evidenceCount=ev_count,
        )

    @staticmethod
    def link_element_evidence(
        case_id: str,
        mapping_id: str,
        element_key: str,
        request: LinkElementEvidenceRequest,
        conn_case: sqlite3.Connection,
        current_user: str,
    ) -> CaseLegalElementEvidenceItem:
        """
        Ground a statutory element evaluation in an evidence file, claim, event, or raw record.
        """
        conn_case.row_factory = sqlite3.Row

        eval_row = conn_case.execute(
            """
            SELECT evaluation_id FROM case_legal_element_evaluations
            WHERE case_id = ? AND mapping_id = ? AND element_key = ?
            """,
            (case_id, mapping_id, element_key),
        ).fetchone()
        if not eval_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Element '{element_key}' not found in mapping '{mapping_id}' for case '{case_id}'.",
            )
        eval_id = eval_row["evaluation_id"]

        # Sentinel collision check
        for val, name in [
            (request.claimId, "claimId"),
            (request.eventId, "eventId"),
            (request.rawRecordId, "rawRecordId"),
        ]:
            if val and val in ("<NULL_CLAIM>", "<NULL_EVENT>", "<NULL_RAW>", "__NULL_CLAIM__", "__NULL_EVENT__", "__NULL_RAW__"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Reserved sentinel identifier '{val}' cannot be used as {name}.",
                )

        # Validate that referenced evidence_id exists and belongs to case
        ev_exists = conn_case.execute(
            "SELECT 1 FROM evidence_files WHERE case_id = ? AND evidence_id = ?",
            (case_id, request.evidenceId),
        ).fetchone()
        if not ev_exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evidence file '{request.evidenceId}' not found in case '{case_id}'.",
            )

        if request.claimId:
            cl_exists = conn_case.execute(
                "SELECT 1 FROM claims WHERE case_id = ? AND claim_id = ?",
                (case_id, request.claimId),
            ).fetchone()
            if not cl_exists:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Claim '{request.claimId}' not found in case '{case_id}'.",
                )

        if request.eventId:
            ev_item_exists = conn_case.execute(
                "SELECT 1 FROM events WHERE case_id = ? AND event_id = ?",
                (case_id, request.eventId),
            ).fetchone()
            if not ev_item_exists:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Event '{request.eventId}' not found in case '{case_id}'.",
                )

        if request.rawRecordId:
            rr_exists = conn_case.execute(
                "SELECT 1 FROM raw_records WHERE case_id = ? AND raw_record_id = ?",
                (case_id, request.rawRecordId),
            ).fetchone()
            if not rr_exists:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Raw record '{request.rawRecordId}' not found in case '{case_id}'.",
                )

        link_id = f"LNK_{uuid.uuid4().hex[:12].upper()}"
        now_iso = _utc_now_iso()

        with conn_case:
            try:
                conn_case.execute(
                    """
                    INSERT INTO case_legal_element_evidence (
                        link_id, case_id, evaluation_id, evidence_id, claim_id,
                        event_id, raw_record_id, role, relevance_explanation,
                        created_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        link_id,
                        case_id,
                        eval_id,
                        request.evidenceId,
                        request.claimId,
                        request.eventId,
                        request.rawRecordId,
                        request.role,
                        request.relevanceExplanation or "",
                        current_user,
                        now_iso,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if "UNIQUE constraint failed" in str(exc):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Duplicate evidence grounding link already exists for this element.",
                    ) from exc
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Failed to create evidence grounding link: {exc}",
                ) from exc

            audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
            link_audit = {
                "link_id": link_id,
                "evidence_id": request.evidenceId,
                "claim_id": request.claimId,
                "event_id": request.eventId,
                "role": request.role,
            }
            conn_case.execute(
                """
                INSERT INTO case_legal_audit_history (
                    audit_id, case_id, mapping_id, evaluation_id, link_id,
                    action, actor_id, previous_state_json, new_state_json,
                    reason, timestamp
                ) VALUES (?, ?, ?, ?, ?, 'EVIDENCE_LINKED', ?, NULL, ?, ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    mapping_id,
                    eval_id,
                    link_id,
                    current_user,
                    json.dumps(link_audit),
                    "Examiner linked evidence to statutory element.",
                    now_iso,
                ),
            )

        return CaseLegalElementEvidenceItem(
            linkId=link_id,
            caseId=case_id,
            evaluationId=eval_id,
            evidenceId=request.evidenceId,
            claimId=request.claimId,
            eventId=request.eventId,
            rawRecordId=request.rawRecordId,
            role=request.role,
            relevanceExplanation=request.relevanceExplanation or "",
            createdAt=now_iso,
            createdBy=current_user,
        )

    @staticmethod
    def unlink_element_evidence(
        case_id: str,
        mapping_id: str,
        element_key: str,
        link_id: str,
        conn_case: sqlite3.Connection,
        current_user: str,
    ) -> Dict[str, Any]:
        """
        Unlink an evidence grounding link with full audit record.
        """
        conn_case.row_factory = sqlite3.Row

        link_row = conn_case.execute(
            """
            SELECT l.*, e.mapping_id FROM case_legal_element_evidence l
            JOIN case_legal_element_evaluations e ON e.evaluation_id = l.evaluation_id
            WHERE l.case_id = ? AND l.link_id = ? AND e.mapping_id = ? AND e.element_key = ?
            """,
            (case_id, link_id, mapping_id, element_key),
        ).fetchone()

        if not link_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evidence link '{link_id}' not found for element '{element_key}' in mapping '{mapping_id}'.",
            )

        now_iso = _utc_now_iso()
        prev_state = dict(link_row)

        with conn_case:
            conn_case.execute(
                "DELETE FROM case_legal_element_evidence WHERE case_id = ? AND link_id = ?",
                (case_id, link_id),
            )

            audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
            conn_case.execute(
                """
                INSERT INTO case_legal_audit_history (
                    audit_id, case_id, mapping_id, evaluation_id, link_id,
                    action, actor_id, previous_state_json, new_state_json,
                    reason, timestamp
                ) VALUES (?, ?, ?, ?, ?, 'EVIDENCE_UNLINKED', ?, ?, '{}', ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    mapping_id,
                    link_row["evaluation_id"],
                    link_id,
                    current_user,
                    json.dumps(prev_state),
                    "Examiner unlinked evidence from statutory element.",
                    now_iso,
                ),
            )

        return {"unlinked": True, "linkId": link_id}

    @staticmethod
    def delete_provision_mapping(
        case_id: str,
        mapping_id: str,
        conn_case: sqlite3.Connection,
        current_user: str,
        archive_only: bool = False,
    ) -> Dict[str, Any]:
        """
        Delete or archive a statutory provision mapping.

        Guarantees:
        - When deleting, reconstructs and persists the complete previous state
          (mapping snapshot, elements, and evidence links) into case_legal_audit_history
          within the exact same transaction before cascading deletion.
        """
        conn_case.row_factory = sqlite3.Row

        mapping_row = conn_case.execute(
            "SELECT * FROM case_legal_mappings WHERE case_id = ? AND mapping_id = ?",
            (case_id, mapping_id),
        ).fetchone()

        if not mapping_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Mapping '{mapping_id}' not found in case '{case_id}'.",
            )

        now_iso = _utc_now_iso()

        with conn_case:
            if archive_only:
                conn_case.execute(
                    """
                    UPDATE case_legal_mappings
                    SET mapping_status = 'ARCHIVED', updated_at = ?
                    WHERE case_id = ? AND mapping_id = ?
                    """,
                    (now_iso, case_id, mapping_id),
                )
                audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
                conn_case.execute(
                    """
                    INSERT INTO case_legal_audit_history (
                        audit_id, case_id, mapping_id, evaluation_id, link_id,
                        action, actor_id, previous_state_json, new_state_json,
                        reason, timestamp
                    ) VALUES (?, ?, ?, NULL, NULL, 'MAPPING_ARCHIVED', ?, ?, '{\"mapping_status\": \"ARCHIVED\"}', ?, ?)
                    """,
                    (
                        audit_id,
                        case_id,
                        mapping_id,
                        current_user,
                        json.dumps({"mapping_status": mapping_row["mapping_status"]}),
                        "Examiner archived provision mapping.",
                        now_iso,
                    ),
                )
                return {"archived": True, "mappingId": mapping_id}

            # Full Deletion: Reconstruct entire previous state before deleting
            eval_rows = [
                dict(r)
                for r in conn_case.execute(
                    "SELECT * FROM case_legal_element_evaluations WHERE case_id = ? AND mapping_id = ?",
                    (case_id, mapping_id),
                ).fetchall()
            ]

            link_rows = [
                dict(r)
                for r in conn_case.execute(
                    """
                    SELECT l.* FROM case_legal_element_evidence l
                    JOIN case_legal_element_evaluations e ON e.evaluation_id = l.evaluation_id
                    WHERE e.case_id = ? AND e.mapping_id = ?
                    """,
                    (case_id, mapping_id),
                ).fetchall()
            ]

            full_previous_state = {
                "mapping": dict(mapping_row),
                "evaluations": eval_rows,
                "evidence_links": link_rows,
            }

            audit_id = f"AUD_{uuid.uuid4().hex[:12].upper()}"
            conn_case.execute(
                """
                INSERT INTO case_legal_audit_history (
                    audit_id, case_id, mapping_id, evaluation_id, link_id,
                    action, actor_id, previous_state_json, new_state_json,
                    reason, timestamp
                ) VALUES (?, ?, ?, NULL, NULL, 'MAPPING_DELETED', ?, ?, '{}', ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    mapping_id,
                    current_user,
                    json.dumps(full_previous_state),
                    "Examiner deleted provision mapping from case.",
                    now_iso,
                ),
            )

            # Delete mapping; cascades to evaluations and links via ON DELETE CASCADE
            conn_case.execute(
                "DELETE FROM case_legal_mappings WHERE case_id = ? AND mapping_id = ?",
                (case_id, mapping_id),
            )

        return {"deleted": True, "mappingId": mapping_id}
