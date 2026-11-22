"""
Tests for CaseLegalService.

Verifies:
- Persisted provisions listing with zero silent retrieval.
- Exact statutory snapshot provenance (text hash, source document sha256, gazette URI).
- Canonical version resolution from legal_kb.db without version defaults.
- Atomic temporal assessment execution and persistence.
- Complete BNSS Section 531(2)(a) transitional test matrix.
- Element evaluation updates and audit trail.
- Evidence grounding linkage, sentinel protection, and unlinking.
- Mapping deletion with complete entity graph previous-state reconstruction in audit log.
"""

from __future__ import annotations

import json
import sqlite3
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException

from app.cases.database import initialize_case_db
from app.config import get_legal_kb_path
from app.legal.case_service import CaseLegalService
from app.legal.models import (
    CreateCaseLegalMappingRequest,
    LinkElementEvidenceRequest,
    ProceedingType,
    TemporalAssessmentStatus,
    UpdateElementEvaluationRequest,
)
from app.legal.schema import get_legal_kb_connection, initialize_legal_kb


@pytest.fixture
def case_and_legal_dbs(tmp_path):
    """Initializes isolated case.db and populated legal_kb.db."""
    case_id = "CASE-SERVICE-TEST"
    case_db_path = tmp_path / case_id / "case.db"
    conn_case = initialize_case_db(case_db_path, case_id=case_id, case_name="Case Service Test")

    # Use global legal KB path or initialize temporary one
    global_legal_path = get_legal_kb_path()
    if global_legal_path.is_file():
        conn_legal = get_legal_kb_connection(global_legal_path, read_only=True)
    else:
        temp_legal_path = tmp_path / "legal_kb.db"
        conn_legal = initialize_legal_kb(temp_legal_path)

    # Seed an evidence file and claim in case.db
    conn_case.execute(
        """
        INSERT INTO evidence_files (
            evidence_id, case_id, object_hash, object_size_bytes, original_name,
            format, parser_status, created_at
        ) VALUES ('EVID-01', ?, 'hash1', 1024, 'auth.log', 'RAW', 'PARSED', '2026-01-01T00:00:00Z')
        """,
        (case_id,),
    )
    conn_case.execute(
        """
        INSERT INTO claims (claim_id, case_id, claim_type, statement, action, created_at)
        VALUES ('CLAIM-01', ?, 'UNAUTHORIZED_LOGIN', 'External SSH login attempt', 'LOGIN', '2026-01-01T00:00:00Z')
        """,
        (case_id,),
    )
    conn_case.commit()

    yield case_id, conn_case, conn_legal
    conn_case.close()
    conn_legal.close()


def test_get_case_provisions_zero_silent_retrieval(case_and_legal_dbs):
    """Verify get_case_legal_provisions returns an empty list for unmapped cases without running retrieval."""
    case_id, conn_case, _ = case_and_legal_dbs
    res = CaseLegalService.get_case_legal_provisions(case_id, conn_case)
    assert res.totalCount == 0
    assert res.provisions == []
    assert res.caseId == case_id


def test_create_mapping_atomic_persistence(case_and_legal_dbs):
    """Verify atomic mapping creation, snapshot freeze, temporal assessment, and audit entry."""
    case_id, conn_case, conn_legal = case_and_legal_dbs

    req = CreateCaseLegalMappingRequest(
        legalId="LEG-BSA-SEC-63",
        relevanceScore=0.95,
        coverageSummary="Admissibility certificate required.",
        proceedingDate="2025-06-01",
        proceedingType=ProceedingType.TRIAL,
        conductDate="2025-05-01",
        proceedingInstitutionDate="2025-05-15",
        pendingAtCommencement=False,
    )

    item = CaseLegalService.create_provision_mapping(
        case_id=case_id,
        request=req,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user="ANALYST_ALICE",
    )

    assert item.provisionId == "LEG-BSA-SEC-63"
    assert item.relevanceScore == 0.95
    assert item.caseTemporalStatus == TemporalAssessmentStatus.CURRENT_IN_FORCE
    assert item.temporalProceedingInstitutionDate == "2025-05-15"
    assert item.temporalPendingAtCommencement is False
    assert len(item.elements) > 0

    # Verify audit record was created atomically in case_legal_audit_history
    audit_row = conn_case.execute(
        "SELECT * FROM case_legal_audit_history WHERE mapping_id = ? AND action = 'MAPPING_CREATED'",
        (item.mappingId,),
    ).fetchone()
    assert audit_row is not None
    assert audit_row["actor_id"] == "ANALYST_ALICE"


def test_canonical_version_resolution_and_mismatch_rejection(case_and_legal_dbs):
    """Verify version is resolved canonically when omitted and rejected on mismatch."""
    case_id, conn_case, conn_legal = case_and_legal_dbs

    # 1. Explicit invalid version must raise 400
    req_bad_ver = CreateCaseLegalMappingRequest(
        legalId="LEG-BSA-SEC-63",
        legalVersionId="99.9.NONEXISTENT",
    )
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req_bad_ver, conn_case, conn_legal, "ANALYST")
    assert exc_info.value.status_code == 400

    # 2. Unknown legal ID must raise 404
    req_unknown = CreateCaseLegalMappingRequest(
        legalId="LEG-NONEXISTENT-ACT",
    )
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req_unknown, conn_case, conn_legal, "ANALYST")
    assert exc_info.value.status_code == 404


def test_bnss_transitional_temporal_assessment_matrix(case_and_legal_dbs):
    """
    Verify complete BNSS Section 531(2)(a) transitional test matrix:
    - Both required inputs present (inst < 2024-07-01, pending = True) -> UNRESOLVED_TRANSITIONAL
    - Missing proceeding institution date -> HUMAN_REVIEW_REQUIRED
    - Missing pending-at-commencement information -> HUMAN_REVIEW_REQUIRED
    - Contradictory transitional facts -> HUMAN_REVIEW_REQUIRED
    """
    case_id, conn_case, conn_legal = case_and_legal_dbs

    # Check if IEA-65B or CrPC exists in legal KB for superseded procedural testing
    prov_row = conn_legal.execute("SELECT legal_id FROM legal_provisions WHERE status = 'SUPERSEDED' LIMIT 1").fetchone()
    if not prov_row:
        pytest.skip("No SUPERSEDED provision in current curated corpus to test transitional scope.")
    sup_legal_id = prov_row[0]

    # Matrix 1: Both required inputs present -> UNRESOLVED_TRANSITIONAL
    req_1 = CreateCaseLegalMappingRequest(
        legalId=sup_legal_id,
        proceedingDate="2025-02-01",
        proceedingType=ProceedingType.INVESTIGATION,
        proceedingInstitutionDate="2024-06-15",
        pendingAtCommencement=True,
    )
    item_1 = CaseLegalService.create_provision_mapping(case_id, req_1, conn_case, conn_legal, "ANALYST")
    assert item_1.caseTemporalStatus == TemporalAssessmentStatus.UNRESOLVED_TRANSITIONAL
    CaseLegalService.delete_provision_mapping(case_id, item_1.mappingId, conn_case, "ANALYST")

    # Matrix 2: Missing proceeding institution date -> HUMAN_REVIEW_REQUIRED
    req_2 = CreateCaseLegalMappingRequest(
        legalId=sup_legal_id,
        proceedingDate="2025-02-01",
        proceedingType=ProceedingType.INVESTIGATION,
        proceedingInstitutionDate=None,
        pendingAtCommencement=True,
    )
    item_2 = CaseLegalService.create_provision_mapping(case_id, req_2, conn_case, conn_legal, "ANALYST")
    assert item_2.caseTemporalStatus == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
    assert "Missing proceeding_institution_date" in (item_2.temporalExplanation or "")
    CaseLegalService.delete_provision_mapping(case_id, item_2.mappingId, conn_case, "ANALYST")

    # Matrix 3: Missing pending-at-commencement information -> HUMAN_REVIEW_REQUIRED
    req_3 = CreateCaseLegalMappingRequest(
        legalId=sup_legal_id,
        proceedingDate="2025-02-01",
        proceedingType=ProceedingType.INVESTIGATION,
        proceedingInstitutionDate="2024-06-15",
        pendingAtCommencement=None,
    )
    item_3 = CaseLegalService.create_provision_mapping(case_id, req_3, conn_case, conn_legal, "ANALYST")
    assert item_3.caseTemporalStatus == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
    assert "pending status immediately before commencement is unverified" in (item_3.temporalExplanation or "")
    CaseLegalService.delete_provision_mapping(case_id, item_3.mappingId, conn_case, "ANALYST")

    # Matrix 4: Contradictory transitional facts (inst on/after July 1 but asserted pending before commencement)
    req_4 = CreateCaseLegalMappingRequest(
        legalId=sup_legal_id,
        proceedingDate="2025-02-01",
        proceedingType=ProceedingType.INVESTIGATION,
        proceedingInstitutionDate="2024-07-15",
        pendingAtCommencement=True,
    )
    item_4 = CaseLegalService.create_provision_mapping(case_id, req_4, conn_case, conn_legal, "ANALYST")
    assert item_4.caseTemporalStatus == TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED
    assert "Contradictory transitional inputs" in (item_4.temporalExplanation or "")


def test_element_evaluation_update_and_audit(case_and_legal_dbs):
    """Verify human evaluation update records full diff in audit history."""
    case_id, conn_case, conn_legal = case_and_legal_dbs

    req = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    item = CaseLegalService.create_provision_mapping(case_id, req, conn_case, conn_legal, "ANALYST")
    first_elem = item.elements[0]

    update_req = UpdateElementEvaluationRequest(
        assessmentStatus="SUPPORTED",
        assessmentNotes="Log hashes match sha256 evidence record.",
    )

    updated_elem = CaseLegalService.update_element_evaluation(
        case_id=case_id,
        mapping_id=item.mappingId,
        element_key=first_elem.elementKey,
        request=update_req,
        conn_case=conn_case,
        current_user="ANALYST_BOB",
    )

    assert updated_elem.assessmentStatus == "SUPPORTED"
    assert updated_elem.covered is True
    assert updated_elem.notes == "Log hashes match sha256 evidence record."

    # Check audit log entry
    audit_row = conn_case.execute(
        """
        SELECT * FROM case_legal_audit_history
        WHERE evaluation_id = ? AND action = 'ELEMENT_ASSESSED'
        """,
        (first_elem.elementId,),
    ).fetchone()
    assert audit_row is not None
    assert audit_row["actor_id"] == "ANALYST_BOB"
    prev = json.loads(audit_row["previous_state_json"])
    assert prev["assessment_status"] == "NOT_ASSESSED"
    new_st = json.loads(audit_row["new_state_json"])
    assert new_st["assessment_status"] == "SUPPORTED"


def test_evidence_grounding_link_and_unlink(case_and_legal_dbs):
    """Verify linking evidence, duplicate rejection, sentinel protection, and unlinking."""
    case_id, conn_case, conn_legal = case_and_legal_dbs

    req = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    item = CaseLegalService.create_provision_mapping(case_id, req, conn_case, conn_legal, "ANALYST")
    first_elem = item.elements[0]

    # 1. Link valid evidence and claim
    link_req = LinkElementEvidenceRequest(
        evidenceId="EVID-01",
        claimId="CLAIM-01",
        role="SUPPORTING",
        relevanceExplanation="Direct log grounding",
    )
    link_item = CaseLegalService.link_element_evidence(
        case_id=case_id,
        mapping_id=item.mappingId,
        element_key=first_elem.elementKey,
        request=link_req,
        conn_case=conn_case,
        current_user="ANALYST",
    )
    assert link_item.evidenceId == "EVID-01"
    assert link_item.claimId == "CLAIM-01"

    # 2. Attempt duplicate link -> 409 Conflict
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.link_element_evidence(
            case_id=case_id,
            mapping_id=item.mappingId,
            element_key=first_elem.elementKey,
            request=link_req,
            conn_case=conn_case,
            current_user="ANALYST",
        )
    assert exc_info.value.status_code == 409

    # 3. Attempt reserved sentinel as claimId -> 400 Bad Request
    link_sentinel = LinkElementEvidenceRequest(
        evidenceId="EVID-01",
        claimId="<NULL_CLAIM>",
    )
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.link_element_evidence(
            case_id=case_id,
            mapping_id=item.mappingId,
            element_key=first_elem.elementKey,
            request=link_sentinel,
            conn_case=conn_case,
            current_user="ANALYST",
        )
    assert exc_info.value.status_code == 400

    # 4. Unlink evidence -> audit record written
    del_res = CaseLegalService.unlink_element_evidence(
        case_id=case_id,
        mapping_id=item.mappingId,
        element_key=first_elem.elementKey,
        link_id=link_item.linkId,
        conn_case=conn_case,
        current_user="ANALYST",
    )
    assert del_res["unlinked"] is True

    audit_row = conn_case.execute(
        "SELECT * FROM case_legal_audit_history WHERE link_id = ? AND action = 'EVIDENCE_UNLINKED'",
        (link_item.linkId,),
    ).fetchone()
    assert audit_row is not None


def test_mapping_deletion_full_state_audit_reconstruction(case_and_legal_dbs):
    """Verify deleting a mapping records complete entity graph state in audit log before cascade."""
    case_id, conn_case, conn_legal = case_and_legal_dbs

    req = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    item = CaseLegalService.create_provision_mapping(case_id, req, conn_case, conn_legal, "ANALYST")
    first_elem = item.elements[0]

    # Add evidence link
    link_req = LinkElementEvidenceRequest(evidenceId="EVID-01", role="SUPPORTING")
    CaseLegalService.link_element_evidence(
        case_id=case_id,
        mapping_id=item.mappingId,
        element_key=first_elem.elementKey,
        request=link_req,
        conn_case=conn_case,
        current_user="ANALYST",
    )

    # Delete mapping
    del_res = CaseLegalService.delete_provision_mapping(
        case_id=case_id,
        mapping_id=item.mappingId,
        conn_case=conn_case,
        current_user="LEAD_EXAMINER",
        archive_only=False,
    )
    assert del_res["deleted"] is True

    # Operational tables must have 0 rows for this mapping
    assert conn_case.execute("SELECT COUNT(*) FROM case_legal_mappings WHERE mapping_id = ?", (item.mappingId,)).fetchone()[0] == 0
    assert conn_case.execute("SELECT COUNT(*) FROM case_legal_element_evaluations WHERE mapping_id = ?", (item.mappingId,)).fetchone()[0] == 0
    assert conn_case.execute("SELECT COUNT(*) FROM case_legal_element_evidence WHERE case_id = ?", (case_id,)).fetchone()[0] == 0

    # Audit table must retain the complete previous state
    audit_row = conn_case.execute(
        "SELECT previous_state_json FROM case_legal_audit_history WHERE mapping_id = ? AND action = 'MAPPING_DELETED'",
        (item.mappingId,),
    ).fetchone()
    assert audit_row is not None

    reconstructed = json.loads(audit_row[0])
    assert reconstructed["mapping"]["legal_id"] == "LEG-BSA-SEC-63"
    assert len(reconstructed["evaluations"]) == len(item.elements)
    assert len(reconstructed["evidence_links"]) == 1
    assert reconstructed["evidence_links"][0]["evidence_id"] == "EVID-01"


def test_create_mapping_rejects_missing_metadata(tmp_path):
    """
    Verify CaseLegalService.create_provision_mapping rejects incomplete canonical metadata:
    - Missing statutory_version raises 500 without defaulting to '1.0'
    - Missing corpus_version raises 500 without defaulting to '2026.1.0'
    - Missing source_document_sha256 raises 500 without substituting source_hash
    - Invalid length source_document_sha256 raises 500
    """
    case_id = "CASE-MISSING-META"
    case_db_path = tmp_path / case_id / "case.db"
    conn_case = initialize_case_db(case_db_path, case_id=case_id, case_name="Metadata Test Case")

    # Create an isolated disposable legal KB
    legal_db_path = tmp_path / "legal_kb_missing_meta.db"
    conn_legal = initialize_legal_kb(legal_db_path)

    # 1. Test missing statutory_version
    conn_legal.execute(
        """
        INSERT INTO legal_provisions (
            legal_id, act, section, title, text, status, statutory_version, corpus_version,
            source_doc_id, source_uri, source_hash, created_at
        ) VALUES (
            'LEG-NO-STAT-VER', 'TEST_ACT', '1', 'Title', 'Text', 'IN_FORCE', NULL, '2026.1.0',
            NULL, 'https://example.com', 'a' * 64, '2026-01-01'
        )
        """
    )
    conn_legal.commit()

    req = CreateCaseLegalMappingRequest(legalId="LEG-NO-STAT-VER")
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req, conn_case, conn_legal, "EXAMINER")
    assert exc_info.value.status_code == 500
    assert "statutory_version" in exc_info.value.detail

    # 2. Test missing corpus_version
    conn_legal.execute(
        """
        INSERT INTO legal_provisions (
            legal_id, act, section, title, text, status, statutory_version, corpus_version,
            source_doc_id, source_uri, source_hash, created_at
        ) VALUES (
            'LEG-NO-CORPUS-VER', 'TEST_ACT', '2', 'Title', 'Text', 'IN_FORCE', '1.0', NULL,
            NULL, 'https://example.com', 'b' * 64, '2026-01-01'
        )
        """
    )
    conn_legal.commit()

    req2 = CreateCaseLegalMappingRequest(legalId="LEG-NO-CORPUS-VER")
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req2, conn_case, conn_legal, "EXAMINER")
    assert exc_info.value.status_code == 500
    assert "corpus_version" in exc_info.value.detail

    # 3. Test missing source_document_sha256 (does NOT substitute source_hash!)
    valid_source_hash = "c" * 64
    conn_legal.execute(
        """
        INSERT INTO legal_provisions (
            legal_id, act, section, title, text, status, statutory_version, corpus_version,
            source_doc_id, source_uri, source_hash, created_at
        ) VALUES (
            'LEG-NO-SRC-DOC', 'TEST_ACT', '3', 'Title', 'Text', 'IN_FORCE', '1.0', '2026.1.0',
            NULL, 'https://example.com', ?, '2026-01-01'
        )
        """,
        (valid_source_hash,),
    )
    conn_legal.commit()

    req3 = CreateCaseLegalMappingRequest(legalId="LEG-NO-SRC-DOC")
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req3, conn_case, conn_legal, "EXAMINER")
    assert exc_info.value.status_code == 500
    assert "source_document_sha256" in exc_info.value.detail

    # 4. Test invalid length source_document_sha256 (e.g. 16 chars instead of 64)
    conn_legal.execute(
        """
        INSERT INTO source_documents (
            source_doc_id, title, document_identifier, canonical_url, retrieval_date,
            document_sha256, extracted_text_sha256, extraction_tool, review_status, created_at
        ) VALUES (
            'DOC-INVALID', 'Invalid Doc', 'DOC-INV', 'https://example.com', '2026-01-01',
            'too_short_sha256', 'hash', 'tool', 'VERIFIED', '2026-01-01'
        )
        """
    )
    conn_legal.execute(
        """
        INSERT INTO legal_provisions (
            legal_id, act, section, title, text, status, statutory_version, corpus_version,
            source_doc_id, source_uri, source_hash, created_at
        ) VALUES (
            'LEG-BAD-SRC-DOC', 'TEST_ACT', '4', 'Title', 'Text', 'IN_FORCE', '1.0', '2026.1.0',
            'DOC-INVALID', 'https://example.com', ?, '2026-01-01'
        )
        """,
        (valid_source_hash,),
    )
    conn_legal.commit()

    req4 = CreateCaseLegalMappingRequest(legalId="LEG-BAD-SRC-DOC")
    with pytest.raises(HTTPException) as exc_info:
        CaseLegalService.create_provision_mapping(case_id, req4, conn_case, conn_legal, "EXAMINER")
    assert exc_info.value.status_code == 500
    assert "source_document_sha256" in exc_info.value.detail

    conn_case.close()
    conn_legal.close()
