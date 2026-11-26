"""
Legal Knowledge Base API Router.

Provides global, read-only endpoints for:
- POST /api/legal/resolve: Deterministic statutory citation resolution
- POST /api/legal/search: Hybrid statutory retrieval combining citation lookup, FTS5 lexical, and dense semantic search
- GET  /api/legal/provisions: Curated statutory provisions listing with filtering
- GET  /api/legal/provisions/{legal_id}: Provision details, text, and elements
- POST /api/legal/temporal-assessment: Standalone statutory chronology assessment
"""

from __future__ import annotations

import logging
from pathlib import Path
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    get_case_connection,
    get_current_examiner,
    get_legal_db_connection,
    require_api_auth,
    validate_identifier,
)
from app.legal.case_service import CaseLegalService
from app.legal.elements_engine import (
    CaseLegalMapRequest,
    evaluate_legal_elements_coverage,
    map_case_legal_provisions,
)
from app.legal.validator import STATUTORY_CROSSWALK, validate_legal_ids
from app.legal.models import (
    CaseLegalElementEvidenceItem,
    CaseLegalElementItem,
    CaseLegalProvisionItem,
    CaseLegalProvisionListResponse,
    CaseLegalSuggestionListResponse,
    CitationResolveRequest,
    CitationResolveResponse,
    CreateCaseLegalMappingRequest,
    LegalProvisionDetailResponse,
    LegalProvisionListResponse,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
    LinkElementEvidenceRequest,
    TemporalAssessmentRequest,
    TemporalAssessmentResponse,
    UpdateElementEvaluationRequest,
)
from app.legal.service import LegalService
from app.legal.vector_store import (
    ActiveIndexCollectionMissingError,
    IncompatibleIndexModelError,
    LegalIndexError,
    ManifestAbsentError,
    ManifestMalformedError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/legal", tags=["Legal Knowledge Base"])

# Injectable module singleton
_legal_service: Optional[LegalService] = None


def get_legal_service() -> LegalService:
    """Dependency provider for LegalService."""
    global _legal_service
    if _legal_service is None:
        _legal_service = LegalService()
    return _legal_service


def set_legal_service(service: Optional[LegalService]) -> None:
    """Allows test fixtures to inject custom or mock legal service instances."""
    global _legal_service
    _legal_service = service


@router.post(
    "/resolve",
    response_model=CitationResolveResponse,
    summary="Resolve exact statutory citation",
)
def resolve_statutory_citation(
    payload: CitationResolveRequest,
    service: LegalService = Depends(get_legal_service),
) -> CitationResolveResponse:
    """
    Resolve an exact statutory citation string to its canonical legal provision.

    Outcomes:
    - RESOLVED: Exact unambiguous citation resolved to canonical legal provision.
    - AMBIGUOUS: Section citation missing Act specification or matching multiple Acts. Never guesses.
    - UNRESOLVED: Citation not recognized or provision not found in curated corpus.
    """
    if service is None or not isinstance(service, LegalService):
        service = get_legal_service()
    try:
        return service.resolve_citation(
            raw_query=payload.query_text,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except sqlite3.DatabaseError as exc:
        logger.exception("Database failure during citation resolution")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal knowledge base database error: {exc}",
        )
    except Exception as exc:
        logger.exception("Unexpected failure during citation resolution")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Citation resolution failure: {exc}",
        )


@router.post(
    "/search",
    response_model=LegalRetrievalResponse,
    summary="Search curated statutory provisions",
)
def search_statutory_provisions(
    payload: LegalRetrievalRequest,
    service: LegalService = Depends(get_legal_service),
) -> LegalRetrievalResponse:
    """
    Search statutory provisions using exact citation matching, FTS5 lexical discovery,
    dense vector search (if index available), RRF ranking, and cross-encoder reranking.

    Guarantees:
    - Preserves exact matches separately from discovery candidates.
    - Preserves candidate ordering, RRF, and reranker metadata.
    - Degrades cleanly to FTS5 lexical discovery if vector index is absent.
    - Explicitly reports degradation in response provenance without cloud fallback.
    """
    if service is None or not isinstance(service, LegalService):
        service = get_legal_service()
    try:
        return service.search(payload)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except sqlite3.DatabaseError as exc:
        logger.exception("Database failure during statutory discovery search")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal knowledge base database error: {exc}",
        )
    except (
        ManifestMalformedError,
        ManifestAbsentError,
        IncompatibleIndexModelError,
        ActiveIndexCollectionMissingError,
        LegalIndexError,
    ) as exc:
        logger.exception("Operational vector index failure during statutory discovery search: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal vector index operational error: {exc}",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Unexpected failure during statutory discovery search")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Statutory search failure: {exc}",
        )



@router.get(
    "/provisions",
    response_model=LegalProvisionListResponse,
    summary="List curated statutory provisions",
)
def list_statutory_provisions(
    act: Optional[str] = Query(default=None, description="Filter by Act title or alias (e.g. 'BSA', 'IT Act')"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Filter by statutory status (IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED)"),
    classification: Optional[str] = Query(default=None, description="Filter by provision classification"),
    limit: int = Query(default=50, ge=1, le=100, description="Page limit"),
    offset: int = Query(default=0, ge=0, description="Page offset"),
    service: LegalService = Depends(get_legal_service),
) -> LegalProvisionListResponse:
    """
    List statutory provisions in the curated knowledge base with optional filters and pagination.
    """
    # Sanitize default arguments when called directly as Python function
    if not isinstance(act, str):
        act = None
    if not isinstance(status_filter, str):
        status_filter = None
    if not isinstance(classification, str):
        classification = None
    if not isinstance(limit, int) or limit < 1:
        limit = 50
    if not isinstance(offset, int) or offset < 0:
        offset = 0

    if service is None or not isinstance(service, LegalService):
        service = get_legal_service()
    try:
        return service.list_provisions(
            act=act,
            status=status_filter,
            classification=classification,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except sqlite3.DatabaseError as exc:
        logger.exception("Database failure during provision listing")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal knowledge base database error: {exc}",
        )
    except Exception as exc:
        logger.exception("Unexpected failure during provision listing")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list legal provisions: {exc}",
        )


@router.get(
    "/provisions/{legal_id}",
    response_model=LegalProvisionDetailResponse,
    summary="Get statutory provision details",
)
def get_statutory_provision_details(
    legal_id: str,
    service: LegalService = Depends(get_legal_service),
) -> LegalProvisionDetailResponse:
    """
    Retrieve full canonical statutory text, decomposed elements, and cryptographic provenance
    for a specific provision ID.
    """
    validate_identifier(legal_id, "legal_id")
    if service is None or not isinstance(service, LegalService):
        service = get_legal_service()
    try:
        details = service.get_provision_details(legal_id)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except sqlite3.DatabaseError as exc:
        logger.exception("Database failure during provision details lookup")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal knowledge base database error: {exc}",
        )
    except Exception as exc:
        logger.exception("Unexpected failure during provision details lookup")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve legal provision details: {exc}",
        )

    if details is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Legal provision '{legal_id}' not found in the statutory knowledge base.",
        )
    return details


@router.post(
    "/temporal-assessment",
    response_model=TemporalAssessmentResponse,
    summary="Standalone statutory chronology assessment",
)
def assess_provision_temporal_status(
    payload: TemporalAssessmentRequest,
    service: LegalService = Depends(get_legal_service),
) -> TemporalAssessmentResponse:
    """
    Assess statutory chronological status and version applicability for a specific provision.

    Guarantees:
    - Evaluates against supplied proceeding date, conduct date, and transitional facts.
    - Missing proceeding dates produce a human-review state rather than invented chronology.
    - Does not produce legal applicability, guilt, liability, or evidence admissibility conclusions.
    - Returns neutral disclaimer and transparent factual explanations.
    """
    validate_identifier(payload.legal_id, "legal_id")
    if service is None or not isinstance(service, LegalService):
        service = get_legal_service()
    try:
        return service.assess_temporal(payload)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Legal provision '{payload.legal_id}' not found in the statutory knowledge base.",
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except sqlite3.DatabaseError as exc:
        logger.exception("Database failure during temporal assessment")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal knowledge base database error: {exc}",
        )
    except Exception as exc:
        logger.exception("Unexpected failure during temporal assessment")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Temporal assessment failure: {exc}",
        )


@router.get("/crosswalk", summary="Indian statutory crosswalk (IEA->BSA, IPC->BNS, CrPC->BNSS)")
def get_statutory_crosswalk() -> dict:
    """Return authoritative statutory replacement crosswalk across Indian cyber and criminal codes."""
    return {"total": len(STATUTORY_CROSSWALK), "items": STATUTORY_CROSSWALK}


@router.post("/validate-ids", summary="Closed-set legal provision ID validator")
def validate_legal_ids_endpoint(
    proposed_ids: list[str],
    conn_legal: sqlite3.Connection = Depends(get_legal_db_connection),
) -> dict:
    """Validate candidate legal IDs strictly against loaded legal_kb provisions."""
    return validate_legal_ids(proposed_ids, conn_legal)


# ---------------------------------------------------------------------------
# Case-Scoped Legal Mapping Router (Milestone B4.3.5.3)
# ---------------------------------------------------------------------------

case_router = APIRouter(
    prefix="/api/cases/{case_id}/legal",
    tags=["Case Legal Mappings"],
    dependencies=[Depends(require_api_auth)],
)


@case_router.get(
    "/provisions",
    response_model=CaseLegalProvisionListResponse,
    summary="List persisted case legal provisions and element evaluations",
)
def get_case_provisions(
    case_id: str,
    status_filter: Optional[str] = Query(default="ALL", description="Filter by statutory status: ALL, IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED"),
    conn: sqlite3.Connection = Depends(get_case_connection),
) -> CaseLegalProvisionListResponse:
    """
    Retrieve persisted legal provisions, relevance scores, and element evaluations for a case.

    Guarantees:
    - Pure read of persisted mappings from case.db.
    - Zero silent retrieval invocation or unpersisted candidate mixing.
    - Returns totalCount = 0 and provisions = [] for unmapped cases.
    """
    validate_identifier(case_id, "case_id")
    return CaseLegalService.get_case_legal_provisions(
        case_id=case_id,
        conn_case=conn,
        status_filter=status_filter,
    )


@case_router.post(
    "/suggest",
    response_model=CaseLegalSuggestionListResponse,
    summary="On-demand candidate statutory suggestions based on case claims",
)
def suggest_case_provisions(
    case_id: str,
    limit: int = Query(default=10, ge=1, le=50, description="Maximum discovery candidates"),
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    conn_legal: sqlite3.Connection = Depends(get_legal_db_connection),
) -> CaseLegalSuggestionListResponse:
    """
    Discover candidate statutory provisions by matching case verified claims against the statutory corpus.

    This is an on-demand candidate discovery endpoint that does not persist or mutate case.db.
    """
    validate_identifier(case_id, "case_id")
    return CaseLegalService.suggest_case_legal_provisions(
        case_id=case_id,
        conn_case=conn_case,
        conn_legal=conn_legal,
        limit=limit,
    )


@case_router.post(
    "/provisions",
    response_model=CaseLegalProvisionItem,
    status_code=status.HTTP_201_CREATED,
    summary="Map a statutory provision to a case with frozen snapshot",
)
def create_case_provision_mapping(
    case_id: str,
    payload: CreateCaseLegalMappingRequest,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    conn_legal: sqlite3.Connection = Depends(get_legal_db_connection),
    current_user: str = Depends(get_current_examiner),
) -> CaseLegalProvisionItem:
    """
    Map a statutory provision to a case with full frozen snapshot provenance and temporal assessment.
    """
    validate_identifier(case_id, "case_id")
    return CaseLegalService.create_provision_mapping(
        case_id=case_id,
        request=payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user=current_user,
    )


@case_router.put(
    "/provisions/{mapping_id}/elements/{element_key}",
    response_model=CaseLegalElementItem,
    summary="Update human examiner assessment of a statutory element",
)
def update_element_assessment(
    case_id: str,
    mapping_id: str,
    element_key: str,
    payload: UpdateElementEvaluationRequest,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    current_user: str = Depends(get_current_examiner),
) -> CaseLegalElementItem:
    """
    Update the human-reviewed assessment status (SUPPORTED, CONTRADICTED, INSUFFICIENT_EVIDENCE, NOT_ASSESSED).
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(mapping_id, "mapping_id")
    validate_identifier(element_key, "element_key")
    return CaseLegalService.update_element_evaluation(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=element_key,
        request=payload,
        conn_case=conn_case,
        current_user=current_user,
    )


@case_router.post(
    "/provisions/{mapping_id}/elements/{element_key}/evidence",
    response_model=CaseLegalElementEvidenceItem,
    status_code=status.HTTP_201_CREATED,
    summary="Ground a statutory element in case evidence, claims, or events",
)
def link_element_evidence(
    case_id: str,
    mapping_id: str,
    element_key: str,
    payload: LinkElementEvidenceRequest,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    current_user: str = Depends(get_current_examiner),
) -> CaseLegalElementEvidenceItem:
    """
    Link a specific evidence file, verified claim, normalized event, or raw record to an element evaluation.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(mapping_id, "mapping_id")
    validate_identifier(element_key, "element_key")
    return CaseLegalService.link_element_evidence(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=element_key,
        request=payload,
        conn_case=conn_case,
        current_user=current_user,
    )


@case_router.delete(
    "/provisions/{mapping_id}/elements/{element_key}/evidence/{link_id}",
    summary="Unlink evidence from a statutory element",
)
def unlink_element_evidence(
    case_id: str,
    mapping_id: str,
    element_key: str,
    link_id: str,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    current_user: str = Depends(get_current_examiner),
) -> dict:
    """
    Remove an evidence grounding link with full audit logging.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(mapping_id, "mapping_id")
    validate_identifier(element_key, "element_key")
    validate_identifier(link_id, "link_id")
    return CaseLegalService.unlink_element_evidence(
        case_id=case_id,
        mapping_id=mapping_id,
        element_key=element_key,
        link_id=link_id,
        conn_case=conn_case,
        current_user=current_user,
    )


@case_router.delete(
    "/provisions/{mapping_id}",
    summary="Delete or archive a statutory provision mapping",
)
def delete_case_provision_mapping(
    case_id: str,
    mapping_id: str,
    archive_only: bool = Query(default=False, description="If true, soft-archives the mapping instead of deleting it"),
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    current_user: str = Depends(get_current_examiner),
) -> dict:
    """
    Delete or archive a provision mapping. Full previous state is recorded in audit history.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(mapping_id, "mapping_id")
    return CaseLegalService.delete_provision_mapping(
        case_id=case_id,
        mapping_id=mapping_id,
        conn_case=conn_case,
        current_user=current_user,
        archive_only=archive_only,
    )


@case_router.post(
    "/map",
    summary="Auto-map validated statutes to case and compute Elements Coverage Matrix",
)
def map_case_legal(
    case_id: str,
    payload: CaseLegalMapRequest,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    conn_legal: sqlite3.Connection = Depends(get_legal_db_connection),
    current_user: str = Depends(get_current_examiner),
) -> dict:
    """Discover/validate statutes via closed corpus check, persist mappings, and compute element coverage."""
    validate_identifier(case_id, "case_id")
    return map_case_legal_provisions(
        case_id=case_id,
        request=payload,
        conn_case=conn_case,
        conn_legal=conn_legal,
        current_user=current_user,
    )


@case_router.get(
    "/elements-coverage",
    summary="Compute automated statutory Elements Coverage Matrix for active case mappings",
)
def get_case_elements_coverage(
    case_id: str,
    conn_case: sqlite3.Connection = Depends(get_case_connection),
    conn_legal: sqlite3.Connection = Depends(get_legal_db_connection),
) -> dict:
    """Return status-aware statutory element coverage matrix grounded in verified telemetry."""
    validate_identifier(case_id, "case_id")
    return evaluate_legal_elements_coverage(conn_case, conn_legal, case_id)
