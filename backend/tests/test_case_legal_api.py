"""
API Integration Tests for Case-Specific Legal Mappings (Milestone B4.3.5.3).

Tests endpoint functions directly (consistent with test_api.py and test_claims_api.py):
- get_case_provisions (GET /api/cases/{case_id}/legal/provisions)
- suggest_case_provisions (POST /api/cases/{case_id}/legal/suggest)
- create_case_provision_mapping (POST /api/cases/{case_id}/legal/provisions)
- update_element_assessment (PUT /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key})
- link_element_evidence (POST /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence)
- unlink_element_evidence (DELETE /api/cases/{case_id}/legal/provisions/{mapping_id}/elements/{element_key}/evidence/{link_id})
- delete_case_provision_mapping (DELETE /api/cases/{case_id}/legal/provisions/{mapping_id})
- Parameter validation, error handling, and examiner identity
"""

from __future__ import annotations

import sqlite3
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException

from app.api.deps import get_current_examiner
from app.api.legal import (
    create_case_provision_mapping,
    delete_case_provision_mapping,
    get_case_provisions,
    link_element_evidence,
    suggest_case_provisions,
    unlink_element_evidence,
    update_element_assessment,
)
from app.cases.database import initialize_case_db
from app.config import get_legal_kb_path
from app.legal.models import (
    CreateCaseLegalMappingRequest,
    LinkElementEvidenceRequest,
    ProceedingType,
    UpdateElementEvaluationRequest,
)
from app.legal.schema import get_legal_kb_connection, initialize_legal_kb


@pytest.fixture
def case_api_env(tmp_path):
    """Sets up an isolated case database and legal KB database."""
    case_id = "CASE-API-DIRECT"
    case_db_path = tmp_path / case_id / "case.db"
    conn_case = initialize_case_db(case_db_path, case_id=case_id, case_name="API Test Case")

    # Seed evidence and claim
    conn_case.execute(
        """
        INSERT INTO evidence_files (
            evidence_id, case_id, object_hash, object_size_bytes, original_name,
            format, parser_status, created_at
        ) VALUES ('EVID-API-1', ?, 'hash1', 512, 'syslog.log', 'RAW', 'PARSED', '2026-01-01T00:00:00Z')
        """,
        (case_id,),
    )
    conn_case.execute(
        """
        INSERT INTO claims (claim_id, case_id, claim_type, statement, action, created_at)
        VALUES ('CLAIM-API-1', ?, 'BRUTE_FORCE', 'Multiple failed SSH attempts', 'AUTH', '2026-01-01T00:00:00Z')
        """,
        (case_id,),
    )
    conn_case.commit()

    global_legal_path = get_legal_kb_path()
    if global_legal_path.is_file():
        conn_legal = get_legal_kb_connection(global_legal_path, read_only=True)
    else:
        temp_legal_path = tmp_path / "legal_kb.db"
        conn_legal = initialize_legal_kb(temp_legal_path)

    yield case_id, conn_case, conn_legal
    conn_case.close()
    conn_legal.close()


def test_get_case_provisions_unmapped_returns_empty_response(case_api_env):
    """Verify get_case_provisions returns totalCount = 0 for unmapped cases."""
    case_id, conn_case, _ = case_api_env
    resp = get_case_provisions(case_id=case_id, status_filter="ALL", conn=conn_case)
    assert resp.caseId == case_id
    assert resp.totalCount == 0
    assert resp.provisions == []


def test_suggest_case_provisions_endpoint(case_api_env):
    """Verify suggest_case_provisions returns discovery candidates without persisting."""
    case_id, conn_case, conn_legal = case_api_env
    resp = suggest_case_provisions(case_id=case_id, limit=5, conn_case=conn_case, conn_legal=conn_legal)
    assert resp.caseId == case_id
    assert resp.totalCount >= 0
    # Case remains unmapped
    get_resp = get_case_provisions(case_id=case_id, status_filter="ALL", conn=conn_case)
    assert get_resp.totalCount == 0


def test_create_mapping_endpoint_lifecycle(case_api_env):
    """Verify creating a mapping, querying provisions, and checking response structure."""
    case_id, conn_case, conn_legal = case_api_env

    payload = CreateCaseLegalMappingRequest(
        legalId="LEG-BSA-SEC-63",
        relevanceScore=0.92,
        coverageSummary="Certificate requirement satisfied via SHA-256.",
        proceedingDate="2025-06-01",
        proceedingType=ProceedingType.TRIAL,
        conductDate="2025-05-01",
        proceedingInstitutionDate="2025-05-15",
        pendingAtCommencement=False,
    )

    created = create_case_provision_mapping(
        case_id=case_id,
        payload=payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user="LEAD_EXAMINER_ALICE",
    )

    assert created.provisionId == "LEG-BSA-SEC-63"
    assert created.mappingId.startswith("CLM_")
    assert created.caseTemporalStatus.value == "CURRENT_IN_FORCE"
    assert created.relevanceScore == 0.92
    assert len(created.elements) > 0

    # Retrieve provisions
    list_resp = get_case_provisions(case_id=case_id, status_filter="ALL", conn=conn_case)
    assert list_resp.totalCount == 1
    assert list_resp.provisions[0].mappingId == created.mappingId


def test_update_element_assessment_endpoint(case_api_env):
    """Verify updating element assessment status and notes."""
    case_id, conn_case, conn_legal = case_api_env

    create_payload = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    mapping = create_case_provision_mapping(
        case_id=case_id,
        payload=create_payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user="EXAMINER",
    )
    mapping_id = mapping.mappingId
    elem_key = mapping.elements[0].elementKey

    # Update assessment
    put_payload = UpdateElementEvaluationRequest(
        assessmentStatus="SUPPORTED",
        assessmentNotes="Hashes verified against Bit-level disk image.",
    )
    updated = update_element_assessment(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=elem_key,
        payload=put_payload,
        conn_case=conn_case,
        current_user="EXAMINER",
    )
    assert updated.assessmentStatus == "SUPPORTED"
    assert updated.covered is True
    assert updated.notes == "Hashes verified against Bit-level disk image."


def test_link_and_unlink_evidence_endpoint(case_api_env):
    """Verify linking evidence and unlinking."""
    case_id, conn_case, conn_legal = case_api_env

    create_payload = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    mapping = create_case_provision_mapping(
        case_id=case_id,
        payload=create_payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user="EXAMINER",
    )
    mapping_id = mapping.mappingId
    elem_key = mapping.elements[0].elementKey

    # Link evidence
    link_payload = LinkElementEvidenceRequest(
        evidenceId="EVID-API-1",
        claimId="CLAIM-API-1",
        role="SUPPORTING",
        relevanceExplanation="Primary syslog evidence file",
    )
    link_data = link_element_evidence(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=elem_key,
        payload=link_payload,
        conn_case=conn_case,
        current_user="EXAMINER",
    )
    assert link_data.evidenceId == "EVID-API-1"
    assert link_data.linkId.startswith("LNK_")

    # Unlink evidence
    link_id = link_data.linkId
    del_res = unlink_element_evidence(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=elem_key,
        link_id=link_id,
        conn_case=conn_case,
        current_user="EXAMINER",
    )
    assert del_res["unlinked"] is True


def test_delete_provision_mapping_endpoint(case_api_env):
    """Verify deleting a provision mapping via delete endpoint."""
    case_id, conn_case, conn_legal = case_api_env

    create_payload = CreateCaseLegalMappingRequest(legalId="LEG-BSA-SEC-63")
    mapping = create_case_provision_mapping(
        case_id=case_id,
        payload=create_payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user="EXAMINER",
    )
    mapping_id = mapping.mappingId

    del_res = delete_case_provision_mapping(
        case_id=case_id,
        mapping_id=mapping_id,
        archive_only=False,
        conn_case=conn_case,
        current_user="EXAMINER",
    )
    assert del_res["deleted"] is True

    # Verification: provisions list is empty
    list_resp = get_case_provisions(case_id=case_id, status_filter="ALL", conn=conn_case)
    assert list_resp.totalCount == 0


def test_invalid_identifiers_raise_http_400(case_api_env):
    """Verify validate_identifier raises 400 Bad Request on invalid characters or traversal."""
    case_id, conn_case, conn_legal = case_api_env
    with pytest.raises(HTTPException) as exc_info:
        get_case_provisions(case_id="case/../bad", status_filter="ALL", conn=conn_case)
    assert exc_info.value.status_code == 400


def test_examiner_identity_missing_header_raises_401():
    """Verify missing X-Examiner-Id header raises 401 Unauthorized without implicit system fallback."""
    with pytest.raises(HTTPException) as exc_info:
        get_current_examiner(None)
    assert exc_info.value.status_code == 401
    assert "Authentication required" in exc_info.value.detail

    with pytest.raises(HTTPException) as exc_info:
        get_current_examiner("   ")
    assert exc_info.value.status_code == 401


def test_examiner_identity_reserved_names_raise_400():
    """Verify reserved identities like 'system' or 'anonymous' cannot be used."""
    for reserved in ("system", "SYSTEM", "anonymous", "none"):
        with pytest.raises(HTTPException) as exc_info:
            get_current_examiner(reserved)
        assert exc_info.value.status_code == 400
        assert "Reserved or unauthenticated identity" in exc_info.value.detail


def test_examiner_identity_production_mode_rejects_header(monkeypatch):
    """Verify header-based identity is strictly prohibited in production mode."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(HTTPException) as exc_info:
        get_current_examiner("EXAMINER-1")
    assert exc_info.value.status_code == 403
    assert "disabled in production" in exc_info.value.detail


def test_examiner_identity_dev_mode_accepts_valid_id(monkeypatch):
    """Verify valid identifier is accepted in development/testing mode."""
    monkeypatch.setenv("ENVIRONMENT", "development")
    result = get_current_examiner("EXAMINER_007")
    assert result == "EXAMINER_007"
