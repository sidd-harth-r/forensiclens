"""
Pydantic Schemas for Investigation Reporting (FR-22).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReportFormat(str, Enum):
    HTML = "HTML"
    MARKDOWN = "MARKDOWN"
    JSON = "JSON"


class ReportMetadata(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    report_id: str = Field(..., alias="reportId")
    case_id: str = Field(..., alias="caseId")
    investigation_id: Optional[str] = Field(None, alias="investigationId")
    generated_at: str = Field(..., alias="generatedAt")
    generated_by: str = Field("ForensicLens System", alias="generatedBy")
    format: str
    schema_version: str = Field("1.0", alias="schemaVersion")


class CaseOverview(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    case_id: str = Field(..., alias="caseId")
    case_name: str = Field(..., alias="caseName")
    description: Optional[str] = None
    created_at: str = Field(..., alias="createdAt")
    total_evidence_count: int = Field(0, alias="totalEvidenceCount")
    total_events_count: int = Field(0, alias="totalEventsCount")
    total_claims_count: int = Field(0, alias="totalClaimsCount")
    total_findings_count: int = Field(0, alias="totalFindingsCount")
    status_breakdown: Dict[str, int] = Field(default_factory=dict, alias="statusBreakdown")


class EvidenceInventoryItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    evidence_id: str = Field(..., alias="evidenceId")
    filename: str
    file_format: str = Field(..., alias="fileFormat")
    file_size_bytes: int = Field(0, alias="fileSizeBytes")
    sha256_hash: str = Field(..., alias="sha256Hash")
    record_count: int = Field(0, alias="recordCount")
    event_count: int = Field(0, alias="eventCount")
    ingested_at: Optional[str] = Field(None, alias="ingestedAt")


class TimelineSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    earliest_event_utc: Optional[str] = Field(None, alias="earliestEventUtc")
    latest_event_utc: Optional[str] = Field(None, alias="latestEventUtc")
    total_events: int = Field(0, alias="totalEvents")
    event_counts_by_type: Dict[str, int] = Field(default_factory=dict, alias="eventCountsByType")
    event_counts_by_severity: Dict[str, int] = Field(default_factory=dict, alias="eventCountsBySeverity")


class ReportClaimItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    claim_id: str = Field(..., alias="claimId")
    statement: str
    claim_type: str = Field(..., alias="claimType")
    confidence: Optional[float] = None
    status: str
    verified_at: Optional[str] = Field(None, alias="verifiedAt")
    rationale: Optional[str] = None
    evidence_citations: List[Dict[str, Any]] = Field(default_factory=list, alias="evidenceCitations")


class ReportFindingItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    finding_id: str = Field(..., alias="findingId")
    finding_type: str = Field(..., alias="findingType")
    statement: str
    severity: str
    claim_id: str = Field(..., alias="claimId")
    cited_evidence_ids: List[str] = Field(default_factory=list, alias="citedEvidenceIds")
    created_at: str = Field(..., alias="createdAt")


class LegalContextItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mapping_id: str = Field(..., alias="mappingId")
    act_name: str = Field(..., alias="actName")
    section_number: str = Field(..., alias="sectionNumber")
    provision_title: str = Field(..., alias="provisionTitle")
    statutory_status: str = Field(..., alias="statutoryStatus")
    case_temporal_status: Optional[str] = Field(None, alias="caseTemporalStatus")
    temporal_explanation: Optional[str] = Field(None, alias="temporalExplanation")
    relevance_score: Optional[float] = Field(None, alias="relevanceScore")
    coverage_summary: Optional[str] = Field(None, alias="coverageSummary")
    linked_evidence_count: int = Field(0, alias="linkedEvidenceCount")


class ReportLimitations(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    analysis_mode: str = Field(..., alias="analysisMode")
    offline_guarantee: str = Field(..., alias="offlineGuarantee")
    llm_inference_mode: str = Field(..., alias="llmInferenceMode")
    parser_coverage: str = Field(..., alias="parserCoverage")
    unverified_claim_count: int = Field(0, alias="unverifiedClaimCount")
    caveats: List[str] = Field(default_factory=list)


class ReproducibilityManifest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    case_db_sha256: str = Field(..., alias="caseDbSha256")
    audit_head_hash: str = Field(..., alias="auditHeadHash")
    report_content_hash: str = Field(..., alias="reportContentHash")
    report_path: str = Field(..., alias="reportPath")
    verification_instructions: str = Field(..., alias="verificationInstructions")


class InvestigationReportData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    metadata: ReportMetadata
    overview: CaseOverview
    evidence_inventory: List[EvidenceInventoryItem] = Field(default_factory=list, alias="evidenceInventory")
    timeline_summary: TimelineSummary = Field(..., alias="timelineSummary")
    claims: List[ReportClaimItem] = Field(default_factory=list)
    findings: List[ReportFindingItem] = Field(default_factory=list)
    legal_context: List[LegalContextItem] = Field(default_factory=list, alias="legalContext")
    entities_summary: List[Dict[str, Any]] = Field(default_factory=list, alias="entitiesSummary")
    behaviours_summary: List[Dict[str, Any]] = Field(default_factory=list, alias="behavioursSummary")
    integrity_findings: List[Dict[str, Any]] = Field(default_factory=list, alias="integrityFindings")
    reproducibility_details: Dict[str, Any] = Field(default_factory=dict, alias="reproducibilityDetails")
    certificate_draft_notice: Optional[str] = Field(None, alias="certificateDraftNotice")
    limitations: ReportLimitations
    reproducibility: ReproducibilityManifest


class GenerateReportRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    format: ReportFormat = ReportFormat.HTML
    title: Optional[str] = None
    investigation_id: Optional[str] = Field(None, alias="investigationId")
    examiner_name: Optional[str] = Field(None, alias="examinerName")

    @field_validator("format", mode="before")
    @classmethod
    def _normalize_format(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().upper()
        return v


class ReportRecord(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    report_id: str = Field(..., alias="reportId")
    case_id: str = Field(..., alias="caseId")
    investigation_id: Optional[str] = Field(None, alias="investigationId")
    report_path: str = Field(..., alias="reportPath")
    content_hash: str = Field(..., alias="contentHash")
    audit_head_hash: str = Field(..., alias="auditHeadHash")
    signature_key_id: Optional[str] = Field(None, alias="signatureKeyId")
    signed_hash: Optional[str] = Field(None, alias="signedHash")
    reproducibility_json: Dict[str, Any] = Field(..., alias="reproducibilityJson")
    created_at: str = Field(..., alias="createdAt")


class ReportListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: List[ReportRecord]
    total: int
