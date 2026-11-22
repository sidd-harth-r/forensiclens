"""
Legal Knowledge Base Pydantic Validation Models.

Provides structured schema definitions and validators for canonical
source documents, statutory provisions, elements, and importer reports.
"""

from __future__ import annotations

import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

LegalStatus = Literal["IN_FORCE", "REPEALED", "STRUCK_DOWN", "SUPERSEDED"]
Classification = Literal[
    "SUBSTANTIVE",
    "SUBSTANTIVE_CRIMINAL",
    "CIVIL_LIABILITY",
    "EVIDENTIARY",
    "PROCEDURAL",
    "REGULATORY",
]
ReviewStatus = Literal[
    "DRAFT",
    "PENDING_REVIEW",
    "PEER_REVIEWED",
    "VERIFIED",
    "DEPRECATED",
    "UNVERIFIED",
]
ElementCategory = Literal[
    "ACTUS_REUS",
    "MENS_REA",
    "TECHNICAL_CONDITION",
    "PROCEDURAL",
    "JURISDICTIONAL",
    "EVIDENTIARY",
]


class SourceDocument(BaseModel):
    """Canonical statutory source document metadata with cryptographic provenance."""

    source_doc_id: str = Field(..., description="Unique source document identifier, e.g. SRC-DOC-BSA-2023")
    title: str = Field(..., description="Official title of the statute or gazette notification")
    document_identifier: str = Field(..., description="Official Act number or gazette publication identifier")
    canonical_url: str = Field(..., description="Official India Code or Gazette URL")
    retrieval_date: str = Field(..., description="ISO-8601 date of retrieval")
    document_sha256: str = Field(..., description="Cryptographic SHA-256 of source file/text")
    extracted_text_sha256: str = Field(..., description="SHA-256 of extracted raw text corpus")
    extraction_tool: str = Field(..., description="Tool/method used for extraction")
    review_status: ReviewStatus = Field(default="VERIFIED")
    created_at: Optional[str] = None

    @field_validator("document_sha256", "extracted_text_sha256")
    @classmethod
    def validate_hash_hex(cls, v: str) -> str:
        v = v.strip().lower()
        if len(v) != 64 or not all(c in "0123456789abcdef" for c in v):
            raise ValueError(f"Invalid SHA-256 hex string: {v}")
        return v


class LegalElement(BaseModel):
    """Decomposed statutory element with strict human judgment annotation."""

    element_key: str = Field(..., description="Stable element key within provision, e.g. access_without_permission")
    description: str = Field(..., description="Factual and legal description of the statutory ingredient")
    category: ElementCategory = Field(default="ACTUS_REUS")
    requires_human_judgment: int = Field(..., ge=0, le=1, description="1 if element requires human assessment (e.g. intent/consent)")
    is_observable: int = Field(default=1, ge=0, le=1, description="1 if element can be observed from technical logs")
    source_reference: str = Field(default="", description="Specific statutory clause or sub-section reference")
    reviewer: str = Field(default="ForensicLens Legal Annotator")
    review_status: ReviewStatus = Field(default="PENDING_REVIEW")
    ordinal: int = Field(default=1, ge=1, description="Display order of element")


class LegalProvision(BaseModel):
    """Canonical statutory provision and version."""

    legal_id: str = Field(..., description="Stable provision key, e.g. LEG-BSA-SEC-61")
    act: str = Field(..., description="Official statute name, e.g. Bharatiya Sakshya Adhiniyam, 2023")
    section: str = Field(..., description="Section number or identifier, e.g. 61")
    title: str = Field(..., description="Official section heading")
    text: str = Field(..., description="Exact, non-paraphrased canonical statutory text")
    status: LegalStatus = Field(default="IN_FORCE")
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    version: str = Field(default="1.0", description="Legacy version string for backward compatibility")
    source_uri: str = Field(..., description="Official URL reference")
    source_hash: str = Field(..., description="SHA-256 hash of statutory text")
    created_at: Optional[str] = None

    # Enhanced metadata
    act_number: Optional[str] = None
    act_year: Optional[int] = None
    enactment_date: Optional[str] = None
    commencement_notification: Optional[str] = None
    statutory_version: str = Field(default="1.0")
    corpus_version: str = Field(default="2026.1.0")
    classification: Classification = Field(default="SUBSTANTIVE")
    review_status: ReviewStatus = Field(default="PENDING_REVIEW")
    source_doc_id: str = Field(..., description="Reference to parent source_documents table")
    superseded_by_legal_id: Optional[str] = None
    elements: List[LegalElement] = Field(default_factory=list)

    @field_validator("source_hash")
    @classmethod
    def validate_hash_hex(cls, v: str) -> str:
        v = v.strip().lower()
        if len(v) != 64 or not all(c in "0123456789abcdef" for c in v):
            raise ValueError(f"Invalid SHA-256 hex string: {v}")
        return v


class CuratedCorpus(BaseModel):
    """Top-level curated statutory corpus format."""

    corpus_version: str = Field(..., description="Semantic version of legal corpus release, e.g. 2026.1.0")
    release_date: str = Field(..., description="ISO-8601 release date")
    jurisdiction: str = Field(default="India")
    source_documents: List[SourceDocument]
    provisions: List[LegalProvision]


class ImportReport(BaseModel):
    """Summary of an idempotent legal corpus import run."""

    total_sources: int = 0
    total_provisions: int = 0
    inserted_sources: int = 0
    inserted_provisions: int = 0
    skipped_provisions: int = 0
    rejected_provisions: int = 0
    inserted_elements: int = 0
    fts_synced_provisions: int = 0
    historical_provisions_retained: int = 0
    errors: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Legal Retrieval Contracts & Enumerations (B4.3.4 Architecture)
# ---------------------------------------------------------------------------


class ProceedingType(str, Enum):
    """Formal legal proceeding classifications."""
    INVESTIGATION = "INVESTIGATION"
    TRIAL = "TRIAL"
    INQUIRY = "INQUIRY"


class EvidentiaryContext(str, Enum):
    """Technical source format of electronic forensic evidence."""
    PRIMARY_DEVICE = "PRIMARY_DEVICE"
    EXTRACTED_IMAGE = "EXTRACTED_IMAGE"
    SERVER_LOG = "SERVER_LOG"


class TemporalAssessmentStatus(str, Enum):
    """
    Statutory chronology and retrieval-status assessment.

    NOTE: None of these statuses determines which law legally governs a conduct
    or proceeding. Legal applicability is a judicial and professional conclusion
    determined by courts and legal counsel.
    """
    CURRENT_IN_FORCE = "CURRENT_IN_FORCE"
    HISTORICAL_SUPERSEDED = "HISTORICAL_SUPERSEDED"
    HISTORICAL_STRUCK_DOWN = "HISTORICAL_STRUCK_DOWN"
    NOT_COMMENCED_ON_DATE = "NOT_COMMENCED_ON_DATE"
    UNRESOLVED_TRANSITIONAL = "UNRESOLVED_TRANSITIONAL"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


class TemporalAssessment(BaseModel):
    """Deterministic statutory chronology assessment and transparency explanation."""
    status: TemporalAssessmentStatus
    explanation: str
    unresolved_facts: List[str] = Field(default_factory=list)


class LegalElementResult(BaseModel):
    """Decomposed statutory element formatted for retrieval output."""
    element_key: str
    description: str
    category: str
    requires_human_judgment: bool
    is_observable: bool
    ordinal: int


class ExactCitationMatchResult(BaseModel):
    """Deterministic statutory match resolved via parameterized SQL lookup."""
    legal_id: str
    act_name: str
    section_number: str
    matched_alias: str
    title: str
    text: str
    status: str
    classification: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    statutory_version: str = "1.0"
    source_uri: str
    source_hash: str
    retrieval_method: str = "EXACT_CITATION"

    # Chronological assessment & versioning (Factual metadata; NOT judicial determination)
    temporal_assessment: Optional[TemporalAssessmentStatus] = None
    temporal_explanation: Optional[str] = None
    unresolved_facts: List[str] = Field(default_factory=list)
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None
    superseded_by_legal_id: Optional[str] = None


class CitationMatchMetadata(BaseModel):
    """Metadata regarding exact citation extraction and ambiguity detection."""
    is_exact_match: bool = False
    matched_act_alias: Optional[str] = None
    canonical_act: Optional[str] = None
    matched_section: Optional[str] = None
    is_ambiguous: bool = False
    ambiguity_candidates: List[str] = Field(default_factory=list)


class LegalCandidateResult(BaseModel):
    """Candidate statutory provision produced by the discovery pipeline."""
    legal_id: str
    legal_version_id: str
    act_name: str
    section_number: str
    heading: str
    statutory_text: str
    statutory_status: str  # IN_FORCE, SUPERSEDED, STRUCK_DOWN, REPEALED
    classification: str    # SUBSTANTIVE_CRIMINAL, EVIDENTIARY, PROCEDURAL, etc.
    applicable_version: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None

    # Chronological assessment (Factual metadata; NOT judicial determination)
    temporal_assessment: TemporalAssessmentStatus
    temporal_explanation: Optional[str] = None
    unresolved_facts: List[str] = Field(default_factory=list)
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None
    source_uri: str
    source_hash: str
    source_doc_id: str
    corpus_version: str
    superseded_by_legal_id: Optional[str] = None
    elements: List[LegalElementResult]

    # Discovery provenance & scores (Raw algorithm metrics; strictly NOT guilt or legal proof)
    retrieval_method: str  # HYBRID_RRF, LEXICAL_FTS5, SEMANTIC_DENSE
    lexical_rank: Optional[int] = None
    lexical_score: Optional[float] = None
    semantic_rank: Optional[int] = None
    semantic_score: Optional[float] = None
    fused_rank: Optional[int] = None
    rrf_score: Optional[float] = None
    reranker_rank: Optional[int] = None
    reranker_score: Optional[float] = None


def parse_iso_date(date_val: Optional[str | datetime.date], field_name: str = "date") -> Optional[datetime.date]:
    """
    Validate and parse an ISO calendar date string (YYYY-MM-DD).

    Rejects:
    - Non-string / non-date types
    - Incorrect formats (e.g. YYYY/MM/DD, DD-MM-YYYY)
    - Impossible calendar dates (e.g. 2024-02-30, 2023-02-29, month > 12)
    - Malformed strings
    """
    if date_val is None:
        return None
    if isinstance(date_val, datetime.date):
        return date_val
    if not isinstance(date_val, str):
        raise ValueError(f"Invalid {field_name}: expected ISO date string 'YYYY-MM-DD', got {type(date_val).__name__}")

    val = date_val.strip()
    if not val:
        return None

    if len(val) != 10 or val[4] != "-" or val[7] != "-":
        raise ValueError(f"Invalid {field_name} format: '{val}'. Expected ISO date string 'YYYY-MM-DD'.")

    try:
        return datetime.datetime.strptime(val, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name} calendar date: '{val}'. {exc}") from exc


class LegalRetrievalRequest(BaseModel):
    """Investigator query and chronological context for statutory retrieval."""
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_institution_date: Optional[str] = None
    pending_at_commencement: Optional[bool] = Field(
        default=None,
        description="Whether an inquiry, investigation, or trial was verified pending immediately before 2024-07-01 under BNSS Section 531(2)(a).",
    )
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = Field(
        default=None,
        description="Investigatory context for provenance and audit trails; does not independently determine statutory chronology.",
    )
    include_historical: bool = False
    include_superseded: bool = False
    include_struck_down: bool = False
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("conduct_date", "proceeding_date", "proceeding_institution_date")
    @classmethod
    def validate_iso_dates(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        parsed = parse_iso_date(v, field_name="date")
        return parsed.isoformat() if parsed else None


class LegalRetrievalResponse(BaseModel):
    """Response containing exact citation matches and ranked discovery candidates."""
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_institution_date: Optional[str] = None
    pending_at_commencement: Optional[bool] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    citation_match: Optional[CitationMatchMetadata] = None

    # Structural separation between exact matches and discovery candidates
    exact_citation_matches: List[ExactCitationMatchResult] = Field(default_factory=list)
    discovery_candidates: List[LegalCandidateResult] = Field(default_factory=list)

    total_candidates_found: int
    unresolved_legal_questions: List[str] = Field(default_factory=list)
    provenance: Dict[str, Any]


class LegalIndexManifest(BaseModel):
    """Metadata manifest recorded in global legal vector store collection."""
    index_version: str = "1.0"
    corpus_version: str = "2026.1.0"
    corpus_manifest_hash: str
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_model_revision: Optional[str] = None
    model_artifact_hash: Optional[str] = None
    embedding_dimension: int = 384
    normalization_configuration: str = "L2_COSINE"
    document_construction_version: str = "legal-doc-repr/v1"
    distance_metric: str = "cosine"
    indexed_document_count: int
    built_at: str


# ---------------------------------------------------------------------------
# Legal API Models (Milestone B4.3.5.1)
# ---------------------------------------------------------------------------


class CitationResolutionOutcome(str, Enum):
    """Resolution outcomes for statutory citation parsing and lookup."""
    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"


class CitationResolveRequest(BaseModel):
    """Request payload for statutory citation resolution."""
    raw_query: Optional[str] = Field(default=None, description="Statutory citation string, e.g. 'Section 66C IT Act' or 'BSA 63'")
    citation: Optional[str] = Field(default=None, description="Alternative field name for statutory citation string")

    @model_validator(mode="after")
    def validate_query_present(self) -> CitationResolveRequest:
        q = (self.raw_query or self.citation or "").strip()
        if not q:
            raise ValueError("Citation query string must not be empty. Provide 'raw_query' or 'citation'.")
        return self

    @property
    def query_text(self) -> str:
        return (self.raw_query or self.citation or "").strip()


class ResolvedProvisionMetadata(BaseModel):
    """Complete statutory metadata, versioning, provenance, and elements for a resolved citation."""
    legal_id: str
    act_name: str
    act: str
    section_number: str
    section: str
    matched_section: str
    matched_subsection: Optional[str] = None
    matched_alias: str
    canonical_act: str
    title: str
    text: str
    status: str
    classification: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    statutory_version: str = "1.0"
    corpus_version: str = "2026.1.0"
    enactment_date: Optional[str] = None
    commencement_notification: Optional[str] = None
    source_uri: str
    source_hash: str
    source_doc_id: str
    source_title: Optional[str] = None
    source_document_sha256: Optional[str] = None
    superseded_by_legal_id: Optional[str] = None
    elements: List[LegalElementResult] = Field(default_factory=list)
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None


class CitationResolveResponse(BaseModel):
    """Response returned by POST /api/legal/resolve."""
    raw_query: str
    outcome: CitationResolutionOutcome
    is_exact_match: bool
    is_ambiguous: bool
    matched_alias: Optional[str] = None
    canonical_act: Optional[str] = None
    matched_section: Optional[str] = None
    matched_subsection: Optional[str] = None
    ambiguity_candidates: List[str] = Field(default_factory=list)
    resolved_provision: Optional[ResolvedProvisionMetadata] = None
    explanation: str


class LegalProvisionSummary(BaseModel):
    """Summary item for curated legal provision listing."""
    legal_id: str
    act: str
    section: str
    title: str
    status: str
    classification: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    statutory_version: str
    corpus_version: str
    elements_count: int
    source_uri: str
    source_hash: str
    superseded_by_legal_id: Optional[str] = None


LegalProvisionListItem = LegalProvisionSummary


class LegalProvisionListResponse(BaseModel):
    """Response returned by GET /api/legal/provisions."""
    total: int
    limit: int
    offset: int
    provisions: List[LegalProvisionSummary]


class LegalProvisionDetailResponse(BaseModel):
    """Complete provision detail response returned by GET /api/legal/provisions/{legal_id}."""
    legal_id: str
    act: str
    section: str
    title: str
    text: str
    status: str
    classification: str
    statutory_version: str
    corpus_version: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    enactment_date: Optional[str] = None
    commencement_notification: Optional[str] = None
    source_uri: str
    source_hash: str
    source_doc_id: str
    source_title: Optional[str] = None
    source_document_sha256: Optional[str] = None
    superseded_by_legal_id: Optional[str] = None
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None
    elements: List[LegalElementResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Legal API Models (Milestone B4.3.5.2)
# ---------------------------------------------------------------------------


class TemporalAssessmentRequest(BaseModel):
    """Request payload for standalone statutory chronology assessment."""
    legal_id: str = Field(..., description="Canonical legal ID, e.g. LEG-ITACT-SEC-66A")
    proceeding_date: Optional[str] = Field(default=None, description="ISO date of the proceeding (YYYY-MM-DD)")
    conduct_date: Optional[str] = Field(default=None, description="ISO date of the alleged conduct (YYYY-MM-DD)")
    proceeding_institution_date: Optional[str] = Field(default=None, description="ISO date of proceeding institution (YYYY-MM-DD)")
    pending_at_commencement: Optional[bool] = Field(
        default=None,
        description="Whether an inquiry, investigation, or trial was verified pending immediately before 2024-07-01 under BNSS Section 531(2)(a).",
    )
    proceeding_type: Optional[ProceedingType] = Field(default=None, description="INVESTIGATION, TRIAL, INQUIRY")
    evidentiary_context: Optional[EvidentiaryContext] = Field(
        default=None,
        description="Investigatory context for provenance and audit trails; does not independently determine statutory chronology.",
    )

    @field_validator("conduct_date", "proceeding_date", "proceeding_institution_date")
    @classmethod
    def validate_iso_dates(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        parsed = parse_iso_date(v, field_name="date")
        return parsed.isoformat() if parsed else None


class TemporalAssessmentResponse(BaseModel):
    """Response returned by POST /api/legal/temporal-assessment."""
    legal_id: str
    status: TemporalAssessmentStatus
    explanation: str
    unresolved_facts: List[str] = Field(default_factory=list)
    judicial_status: str = "VALID"
    judicial_invalidation_note: Optional[str] = None
    savings_provisions_note: Optional[str] = None
    disclaimer: str = (
        "Statutory chronology assessment only. Does not determine legal applicability, "
        "evidentiary admissibility, or the outcome of any case."
    )


# ---------------------------------------------------------------------------
# Case-Specific Legal Mapping Models (Milestone B4.3.5.3)
# ---------------------------------------------------------------------------


class CaseLegalElementItem(BaseModel):
    """Decomposed statutory element evaluation within a case."""
    elementId: str
    elementKey: str
    name: str
    description: str
    covered: bool
    assessmentStatus: Literal["SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE", "NOT_ASSESSED"]
    notes: Optional[str] = None
    category: str
    requiresHumanJudgment: bool
    ordinal: int = 1
    evidenceCount: int = 0


class CaseLegalProvisionItem(BaseModel):
    """Statutory provision mapped to a specific forensic case."""
    provisionId: str
    mappingId: str
    legalVersionId: str
    corpusVersion: str
    act: str
    section: str
    title: str
    description: str
    legalStatus: str  # Official statutory publication status
    caseTemporalStatus: Optional[TemporalAssessmentStatus] = None
    temporalProceedingDate: Optional[str] = None
    temporalProceedingType: Optional[str] = None
    temporalConductDate: Optional[str] = None
    temporalProceedingInstitutionDate: Optional[str] = None
    temporalPendingAtCommencement: Optional[bool] = None
    temporalExplanation: Optional[str] = None
    temporalUnresolvedFacts: List[str] = Field(default_factory=list)
    relevanceScore: Optional[float] = None
    coverageSummary: str = ""
    caveatNotes: str = ""
    lastReviewed: str
    mappingSource: Literal["MANUAL_EXAMINER", "DISCOVERY_CANDIDATE"]
    mappingStatus: Literal["ACTIVE", "ARCHIVED"] = "ACTIVE"
    elements: List[CaseLegalElementItem] = Field(default_factory=list)


class CaseLegalProvisionListResponse(BaseModel):
    """Response returned by GET /api/cases/{case_id}/legal/provisions."""
    caseId: str
    provisions: List[CaseLegalProvisionItem]
    totalCount: int


class CreateCaseLegalMappingRequest(BaseModel):
    """Request payload to map a statutory provision to a case."""
    legalId: str = Field(..., description="Canonical legal ID in legal_kb.db, e.g. LEG-BSA-SEC-63")
    legalVersionId: Optional[str] = Field(
        default=None,
        description="Statutory version. If omitted, resolved from legal_kb.db. Never assumes '1.0'."
    )
    relevanceScore: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    coverageSummary: Optional[str] = ""
    caveatNotes: Optional[str] = ""
    mappingSource: Literal["MANUAL_EXAMINER", "DISCOVERY_CANDIDATE"] = "MANUAL_EXAMINER"

    # Canonical temporal inputs
    proceedingDate: Optional[str] = None
    proceedingType: Optional[ProceedingType] = None
    conductDate: Optional[str] = None
    proceedingInstitutionDate: Optional[str] = None
    pendingAtCommencement: Optional[bool] = Field(
        default=None,
        description="Whether proceeding was verified pending immediately before 2024-07-01 under BNSS Section 531(2)(a).",
    )
    transitionalFacts: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("conductDate", "proceedingDate", "proceedingInstitutionDate")
    @classmethod
    def validate_dates(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        parsed = parse_iso_date(v, field_name="date")
        return parsed.isoformat() if parsed else None


class UpdateElementEvaluationRequest(BaseModel):
    """Request payload to update human examiner evaluation of an element."""
    assessmentStatus: Literal["SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE", "NOT_ASSESSED"]
    assessmentNotes: Optional[str] = ""


class LinkElementEvidenceRequest(BaseModel):
    """Request payload to ground an element evaluation in case evidence or claims."""
    evidenceId: str = Field(..., description="ID of the evidence file in the case")
    claimId: Optional[str] = None
    eventId: Optional[str] = None
    rawRecordId: Optional[str] = None
    role: Literal["SUPPORTING", "CONTRADICTING", "CONTEXTUAL"] = "SUPPORTING"
    relevanceExplanation: Optional[str] = ""


class CaseLegalElementEvidenceItem(BaseModel):
    """Grounding link between an element evaluation and case evidence."""
    linkId: str
    caseId: str
    evaluationId: str
    evidenceId: str
    claimId: Optional[str] = None
    eventId: Optional[str] = None
    rawRecordId: Optional[str] = None
    role: str
    relevanceExplanation: str
    createdAt: str
    createdBy: str


class CaseLegalSuggestionListResponse(BaseModel):
    """Response returned by POST /api/cases/{case_id}/legal/suggest."""
    caseId: str
    suggestions: List[CaseLegalProvisionItem]
    totalCount: int
