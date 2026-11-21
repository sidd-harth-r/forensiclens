"""
Legal Knowledge Base Pydantic Validation Models.

Provides structured schema definitions and validators for canonical
source documents, statutory provisions, elements, and importer reports.
"""

from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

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
    errors: List[str] = Field(default_factory=list)
