"""
ForensicLens Claim Verification API Router.

Exposes case-scoped endpoints for:
- POST /api/cases/{case_id}/claims/extract: Retrieve evidence and extract atomic claims
- GET  /api/cases/{case_id}/claims: List paginated claims with filtering and status summary
- POST /api/cases/{case_id}/claims/{claim_id}/verify: Deterministically verify claim against evidence
- GET  /api/cases/{case_id}/claims/{claim_id}/history: Retrieve append-only verification history
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_verified_case_dir, require_api_auth, validate_identifier
from app.api.retrieval import get_retrieval_orchestrator
from app.config import get_cases_dir, get_llm_settings, get_retain_raw_llm_output
from app.llm.factory import get_llm_provider
from app.llm.provider import (
    ExtractionConfig,
    LLMOutputFormatError,
    LLMProviderError,
    LLMProviderUnavailableError,
    LLMTimeoutError,
)
from app.retrieval.embeddings import ModelNotReadyError
from app.retrieval.schemas import RetrievalMode, RetrievalSearchRequest
from app.retrieval.service import RetrievalOrchestrator
from app.verification.engine import (
    CaseDatabaseNotFoundError,
    CrossCaseViolationError,
    DeterministicVerificationEngine,
)
from app.verification.extractor import (
    ERROR_INTERNAL,
    ERROR_MALFORMED_OUTPUT,
    ERROR_PERSISTENCE,
    ERROR_PROVIDER_FAILURE,
    ERROR_PROVIDER_TIMEOUT,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_RETRIEVAL_FAILURE,
    ERROR_RETRIEVAL_UNAVAILABLE,
    ClaimExtractor,
    new_extraction_run_id,
)
from app.verification.persistence import (
    get_case_claims,
    get_claim_by_id,
    get_claim_verification_history,
    save_claim_verification,
    save_extraction_run,
)
from app.verification.schemas import (
    ClaimExtractionRequest,
    ClaimExtractionResponse,
    ClaimListResponse,
    ClaimType,
    ClaimVerificationResult,
    ExtractionRun,
    ExtractionRunStatus,
    VerificationStatus,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/cases/{case_id}/claims",
    tags=["Claims"],
    dependencies=[Depends(require_api_auth)],
)

# Injectable module singletons
_claim_extractor: Optional[ClaimExtractor] = None
_verification_engine: Optional[DeterministicVerificationEngine] = None


def get_claim_extractor() -> ClaimExtractor:
    """
    Dependency provider for ClaimExtractor, backed by the explicitly configured
    LLM provider (LLM_PROVIDER: 'fake' by default, or 'llama_cpp'). Creating the
    provider never loads a model; a llama_cpp model loads on first extraction.
    """
    global _claim_extractor
    if _claim_extractor is None:
        _claim_extractor = ClaimExtractor(get_llm_provider())
    return _claim_extractor


def set_claim_extractor(extractor: Optional[ClaimExtractor]) -> None:
    """Allows test fixtures to inject custom or mock extractor instances."""
    global _claim_extractor
    _claim_extractor = extractor


def get_verification_engine() -> DeterministicVerificationEngine:
    """Dependency provider for DeterministicVerificationEngine."""
    global _verification_engine
    if _verification_engine is None:
        _verification_engine = DeterministicVerificationEngine()
    return _verification_engine


def set_verification_engine(engine: Optional[DeterministicVerificationEngine]) -> None:
    """Allows test fixtures to inject custom or mock verification engine instances."""
    global _verification_engine
    _verification_engine = engine


@router.post(
    "/extract",
    response_model=ClaimExtractionResponse,
    summary="Retrieve evidence and extract grounded atomic claims",
)
def extract_case_claims(
    case_id: str,
    payload: ClaimExtractionRequest,
    orchestrator: RetrievalOrchestrator = Depends(get_retrieval_orchestrator),
    extractor: ClaimExtractor = Depends(get_claim_extractor),
) -> ClaimExtractionResponse:
    """
    Retrieve case evidence, construct a bounded evidence context, extract atomic claims
    via LLM provider abstraction, validate candidate citations, and persist extracted
    claims with strictly UNVERIFIED initial status without executing verification.
    """
    validate_identifier(case_id, "case_id")
    get_verified_case_dir(case_id)
    cases_dir = get_cases_dir()

    # Parse retrieval mode safely
    mode = RetrievalMode.HYBRID
    if payload.retrieval_mode:
        try:
            mode = RetrievalMode(payload.retrieval_mode.upper())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid retrieval_mode '{payload.retrieval_mode}'. Valid modes: {[m.value for m in RetrievalMode]}",
            )

    run_id = new_extraction_run_id()
    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    llm_settings = get_llm_settings()
    cfg = ExtractionConfig(
        retain_raw_output=get_retain_raw_llm_output(),
        max_output_tokens=llm_settings.max_output_tokens,
        timeout_seconds=llm_settings.timeout_seconds,
    )

    def record_failure(exc: BaseException, category: str) -> None:
        """Best-effort FAILED-run record; never masks the original error."""
        try:
            run = getattr(exc, "extraction_run", None)
            if run is None:
                run = extractor.build_run(
                    run_id=run_id,
                    case_id=case_id,
                    query=payload.query,
                    investigation_id=payload.investigation_id,
                    cfg=cfg,
                    started_at=started_at,
                    status=ExtractionRunStatus.FAILED,
                    retrieval_mode=mode.value,
                    retrieval_limit=payload.retrieval_limit,
                    evidence_candidate_count=0,
                    error_category=category,
                    error_message=str(exc),
                )
            save_extraction_run(case_id, run, [], data_dir=cases_dir)
        except Exception:  # noqa: BLE001
            logger.exception("Could not record FAILED extraction run %s for case '%s'", run_id, case_id)

    # Step 1: Retrieve candidate evidence using existing retrieval orchestrator
    try:
        search_req = RetrievalSearchRequest(
            query=payload.query,
            topK=payload.retrieval_limit,
            mode=mode,
        )
        search_res = orchestrator.search(cases_dir, case_id, search_req)
    except ModelNotReadyError as exc:
        record_failure(exc, ERROR_RETRIEVAL_UNAVAILABLE)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forensic case '{case_id}' does not exist.",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Evidence retrieval failed during claim extraction for case '%s'", case_id)
        record_failure(exc, ERROR_RETRIEVAL_FAILURE)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while extracting claims.",
        )

    # Step 2: Extract atomic claims grounded in retrieved evidence (with provenance)
    try:
        outcome = extractor.extract_with_provenance(
            case_id=case_id,
            query=payload.query,
            evidence_records=search_res.items,
            investigation_id=payload.investigation_id,
            config=cfg,
            run_id=run_id,
            retrieval_mode=mode.value,
            retrieval_limit=payload.retrieval_limit,
            started_at=started_at,
        )
    except LLMProviderUnavailableError as exc:
        record_failure(exc, ERROR_PROVIDER_UNAVAILABLE)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except LLMOutputFormatError as exc:
        logger.warning("Model output rejected for case '%s' (run %s): %s", case_id, run_id, exc)
        record_failure(exc, ERROR_MALFORMED_OUTPUT)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            # The message describes the defect only; it never echoes model text.
            detail=f"Claim extraction model failed to produce valid output: {exc}",
        )
    except LLMTimeoutError as exc:
        logger.warning("Model inference timed out for case '%s' (run %s)", case_id, run_id)
        record_failure(exc, ERROR_PROVIDER_TIMEOUT)
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc))
    except LLMProviderError as exc:
        logger.exception("LLM extraction failed for case '%s'", case_id)
        record_failure(exc, ERROR_PROVIDER_FAILURE)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Claim extraction model failed to produce valid output.",
        )
    except Exception as exc:
        logger.exception("Claim extraction failed for case '%s'", case_id)
        record_failure(exc, ERROR_INTERNAL)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while extracting claims.",
        )

    # Step 3: Controlled persistence — run record and claims in one transaction
    # (claims strictly UNVERIFIED, zero verification run)
    extraction_res = outcome.response
    try:
        recorded = save_extraction_run(
            case_id, outcome.run, extraction_res.extracted_claims, data_dir=cases_dir
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forensic case '{case_id}' does not exist.",
        )
    except Exception as exc:
        logger.exception("Persisting extraction run %s failed for case '%s'", run_id, case_id)
        try:
            failed = ExtractionRun.model_validate(
                {
                    **outcome.run.model_dump(by_alias=True),
                    "status": ExtractionRunStatus.FAILED.value,
                    "errorCategory": ERROR_PERSISTENCE,
                    "errorMessage": str(exc)[:1000],
                    "claimsExtractedCount": 0,
                }
            )
            exc.extraction_run = failed  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            logger.exception("Could not build FAILED run after persistence error")
        record_failure(exc, ERROR_PERSISTENCE)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while extracting claims.",
        )

    if not recorded:
        extraction_res.extraction_run_id = None
        extraction_res.warnings.append(
            "Extraction provenance was not recorded: this case database predates "
            "extraction-run provenance (schema version < 5). Upgrade it explicitly with "
            f"`python -m app.cases.upgrade --case {case_id}`."
        )
    return extraction_res


@router.get(
    "",
    response_model=ClaimListResponse,
    summary="List paginated claims for a case",
)
def list_case_claims(
    case_id: str,
    claim_type: Optional[ClaimType] = Query(None, alias="claimType", description="Filter by claim type"),
    status_filter: Optional[VerificationStatus] = Query(None, alias="status", description="Filter by verification status"),
    page: int = Query(1, ge=1, description="1-based page index"),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize", description="Items per page"),
) -> ClaimListResponse:
    """
    Retrieve paginated claims scoped strictly to the specified case with optional
    claim_type and verification status filters, including global case status summary counts.
    """
    validate_identifier(case_id, "case_id")
    get_verified_case_dir(case_id)
    cases_dir = get_cases_dir()

    # Sanitize default arguments when called directly as a Python function
    if not isinstance(page, int) or page < 1:
        page = 1
    if not isinstance(page_size, int) or page_size < 1:
        page_size = 50

    claim_type_val: Optional[str] = None
    if isinstance(claim_type, ClaimType):
        claim_type_val = claim_type.value
    elif isinstance(claim_type, str):
        claim_type_val = claim_type

    status_val: Optional[str] = None
    if isinstance(status_filter, VerificationStatus):
        status_val = status_filter.value
    elif isinstance(status_filter, str):
        status_val = status_filter

    try:
        claims, total, summary = get_case_claims(
            case_id=case_id,
            claim_type=claim_type_val,
            status=status_val,
            page=page,
            page_size=page_size,
            data_dir=cases_dir,
        )
        total_pages = max(1, math.ceil(total / page_size))
        return ClaimListResponse(
            caseId=case_id,
            total=total,
            claims=claims,
            summary=summary,
            page=page,
            pageSize=page_size,
            totalPages=total_pages,
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forensic case '{case_id}' does not exist.",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to list claims for case '%s'", case_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while retrieving claims.",
        )


@router.post(
    "/{claim_id}/verify",
    response_model=ClaimVerificationResult,
    summary="Deterministically verify a single claim against case evidence",
)
def verify_case_claim(
    case_id: str,
    claim_id: str,
    engine: DeterministicVerificationEngine = Depends(get_verification_engine),
) -> ClaimVerificationResult:
    """
    Deterministically evaluate a single claim against case evidence using read-only
    parameterized queries and deterministic predicate rules.

    Persists the verification record and atomically updates the denormalized
    claims.status cache in a single transaction. Callers cannot supply their own
    status or rules.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(claim_id, "claim_id")
    get_verified_case_dir(case_id)
    cases_dir = get_cases_dir()

    claim = get_claim_by_id(case_id, claim_id, data_dir=cases_dir)
    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{claim_id}' not found in case '{case_id}'.",
        )

    try:
        result = engine.verify_claim(case_id, claim)
        save_claim_verification(case_id, result, claim=claim, data_dir=cases_dir)
        return result
    except CrossCaseViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except CaseDatabaseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forensic case '{case_id}' does not exist.",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Claim verification failed for claim '%s' in case '%s'", claim_id, case_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while verifying the claim.",
        )


@router.get(
    "/{claim_id}/history",
    response_model=List[ClaimVerificationResult],
    summary="Get immutable verification history for a claim",
)
def get_claim_history(
    case_id: str,
    claim_id: str,
) -> List[ClaimVerificationResult]:
    """
    Retrieve the immutable append-only verification audit history for a single claim
    in deterministic reverse chronological order.
    """
    validate_identifier(case_id, "case_id")
    validate_identifier(claim_id, "claim_id")
    get_verified_case_dir(case_id)
    cases_dir = get_cases_dir()

    claim = get_claim_by_id(case_id, claim_id, data_dir=cases_dir)
    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{claim_id}' not found in case '{case_id}'.",
        )

    try:
        return get_claim_verification_history(case_id, claim_id, data_dir=cases_dir)
    except (ValueError, FileNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{claim_id}' not found in case '{case_id}'.",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to retrieve verification history for claim '%s' in case '%s'", claim_id, case_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal error occurred while retrieving verification history.",
        )
