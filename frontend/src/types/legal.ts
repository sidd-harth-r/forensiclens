/**
 * ForensicLens Legal Knowledge Base & Case Mapping Type Definitions.
 *
 * Models authoritative statutory provisions, elements, exact citation matches,
 * discovery candidates, temporal chronology assessments, and case-scoped
 * statutory mappings/evaluations/evidence links.
 *
 * Reconciled against backend models:
 * - backend/app/legal/models.py
 * - backend/app/api/legal.py
 */

// ===========================================================================
// Enumerations & Status Unions
// ===========================================================================

export type LegalStatus = "IN_FORCE" | "REPEALED" | "STRUCK_DOWN" | "SUPERSEDED";

export type Classification =
  | "SUBSTANTIVE"
  | "SUBSTANTIVE_CRIMINAL"
  | "CIVIL_LIABILITY"
  | "EVIDENTIARY"
  | "PROCEDURAL"
  | "REGULATORY";

export type ReviewStatus =
  | "DRAFT"
  | "PENDING_REVIEW"
  | "PEER_REVIEWED"
  | "VERIFIED"
  | "DEPRECATED"
  | "UNVERIFIED";

export type ElementCategory =
  | "ACTUS_REUS"
  | "MENS_REA"
  | "TECHNICAL_CONDITION"
  | "PROCEDURAL"
  | "JURISDICTIONAL"
  | "EVIDENTIARY";

export type ProceedingType = "INVESTIGATION" | "TRIAL" | "INQUIRY";

export type EvidentiaryContext = "PRIMARY_DEVICE" | "EXTRACTED_IMAGE" | "SERVER_LOG";

export type TemporalAssessmentStatus =
  | "CURRENT_IN_FORCE"
  | "HISTORICAL_SUPERSEDED"
  | "HISTORICAL_STRUCK_DOWN"
  | "NOT_COMMENCED_ON_DATE"
  | "UNRESOLVED_TRANSITIONAL"
  | "HUMAN_REVIEW_REQUIRED";

export type ElementAssessmentStatus =
  | "SUPPORTED"
  | "CONTRADICTED"
  | "INSUFFICIENT_EVIDENCE"
  | "NOT_ASSESSED";

export type CitationResolutionOutcome = "RESOLVED" | "AMBIGUOUS" | "UNRESOLVED";

export type EvidenceLinkRole = "SUPPORTING" | "CONTRADICTING" | "CONTEXTUAL";

export type MappingSource = "MANUAL_EXAMINER" | "DISCOVERY_CANDIDATE";

export type MappingStatus = "ACTIVE" | "ARCHIVED";

// ===========================================================================
// Global Statutory Knowledge Base Models
// ===========================================================================

export interface LegalElementResult {
  element_key: string;
  description: string;
  category: string;
  requires_human_judgment: boolean;
  is_observable: boolean;
  ordinal: number;
}

export interface LegalProvisionSummary {
  legal_id: string;
  act: string;
  section: string;
  title: string;
  status: string;
  classification: string;
  effective_from?: string | null;
  effective_to?: string | null;
  statutory_version: string;
  corpus_version: string;
  elements_count: number;
  source_uri: string;
  source_hash: string;
  superseded_by_legal_id?: string | null;
}

export interface LegalProvisionListResponse {
  total: number;
  limit: number;
  offset: number;
  provisions: LegalProvisionSummary[];
}

export interface LegalProvisionDetailResponse {
  legal_id: string;
  act: string;
  section: string;
  title: string;
  text: string;
  status: string;
  classification: string;
  statutory_version: string;
  corpus_version: string;
  effective_from?: string | null;
  effective_to?: string | null;
  enactment_date?: string | null;
  commencement_notification?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  source_title?: string | null;
  source_document_sha256?: string | null;
  superseded_by_legal_id?: string | null;
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  elements: LegalElementResult[];
}

export interface CitationResolveRequest {
  raw_query?: string;
  citation?: string;
}

export interface ResolvedProvisionMetadata {
  legal_id: string;
  act_name: string;
  act: string;
  section_number: string;
  section: string;
  matched_section: string;
  matched_subsection?: string | null;
  matched_alias: string;
  canonical_act: string;
  title: string;
  text: string;
  status: string;
  classification: string;
  effective_from?: string | null;
  effective_to?: string | null;
  statutory_version: string;
  corpus_version: string;
  enactment_date?: string | null;
  commencement_notification?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  source_title?: string | null;
  source_document_sha256?: string | null;
  superseded_by_legal_id?: string | null;
  elements: LegalElementResult[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
}

export interface CitationResolveResponse {
  raw_query: string;
  outcome: CitationResolutionOutcome;
  is_exact_match: boolean;
  is_ambiguous: boolean;
  matched_alias?: string | null;
  canonical_act?: string | null;
  matched_section?: string | null;
  matched_subsection?: string | null;
  ambiguity_candidates: string[];
  resolved_provision?: ResolvedProvisionMetadata | null;
  explanation: string;
}

export interface TemporalAssessmentRequest {
  legal_id: string;
  proceeding_date?: string | null;
  conduct_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
}

export interface TemporalAssessmentResponse {
  legal_id: string;
  status: TemporalAssessmentStatus;
  explanation: string;
  unresolved_facts: string[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  disclaimer: string;
}

export interface LegalRetrievalRequest {
  raw_query: string;
  conduct_date?: string | null;
  proceeding_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
  include_historical?: boolean;
  include_superseded?: boolean;
  include_struck_down?: boolean;
  limit?: number;
}

export interface CitationMatchMetadata {
  is_exact_match: boolean;
  matched_act_alias?: string | null;
  canonical_act?: string | null;
  matched_section?: string | null;
  is_ambiguous: boolean;
  ambiguity_candidates: string[];
}

export interface ExactCitationMatchResult {
  legal_id: string;
  act_name: string;
  section_number: string;
  matched_alias: string;
  title: string;
  text: string;
  status: string;
  classification: string;
  effective_from?: string | null;
  effective_to?: string | null;
  statutory_version: string;
  source_uri: string;
  source_hash: string;
  retrieval_method: string;
  temporal_assessment?: TemporalAssessmentStatus | null;
  temporal_explanation?: string | null;
  unresolved_facts: string[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  superseded_by_legal_id?: string | null;
}

export interface LegalCandidateResult {
  legal_id: string;
  legal_version_id: string;
  act_name: string;
  section_number: string;
  heading: string;
  statutory_text: string;
  statutory_status: string;
  classification: string;
  applicable_version: string;
  effective_from?: string | null;
  effective_to?: string | null;
  temporal_assessment: TemporalAssessmentStatus;
  temporal_explanation?: string | null;
  unresolved_facts: string[];
  judicial_status: string;
  judicial_invalidation_note?: string | null;
  savings_provisions_note?: string | null;
  source_uri: string;
  source_hash: string;
  source_doc_id: string;
  corpus_version: string;
  superseded_by_legal_id?: string | null;
  elements: LegalElementResult[];
  retrieval_method: string;
  lexical_rank?: number | null;
  lexical_score?: number | null;
  semantic_rank?: number | null;
  semantic_score?: number | null;
  fused_rank?: number | null;
  rrf_score?: number | null;
  reranker_rank?: number | null;
  reranker_score?: number | null;
}

export interface LegalRetrievalResponse {
  raw_query: string;
  conduct_date?: string | null;
  proceeding_date?: string | null;
  proceeding_institution_date?: string | null;
  pending_at_commencement?: boolean | null;
  proceeding_type?: ProceedingType | null;
  evidentiary_context?: EvidentiaryContext | null;
  citation_match?: CitationMatchMetadata | null;
  exact_citation_matches: ExactCitationMatchResult[];
  discovery_candidates: LegalCandidateResult[];
  total_candidates_found: number;
  unresolved_legal_questions: string[];
  provenance: Record<string, unknown>;
}

// ===========================================================================
// Case-Specific Legal Mapping Models (Milestone B4.3.5.3)
// ===========================================================================

export interface CaseLegalElementItem {
  elementId: string;
  elementKey: string;
  name: string;
  description: string;
  covered: boolean;
  assessmentStatus: ElementAssessmentStatus;
  notes?: string | null;
  category: string;
  requiresHumanJudgment: boolean;
  ordinal: number;
  evidenceCount: number;
}

export interface CaseLegalProvisionItem {
  provisionId: string;
  mappingId: string;
  legalVersionId: string;
  corpusVersion: string;
  act: string;
  section: string;
  title: string;
  description: string;
  legalStatus: string;
  caseTemporalStatus?: TemporalAssessmentStatus | null;
  temporalProceedingDate?: string | null;
  temporalProceedingType?: string | null;
  temporalConductDate?: string | null;
  temporalProceedingInstitutionDate?: string | null;
  temporalPendingAtCommencement?: boolean | null;
  temporalExplanation?: string | null;
  temporalUnresolvedFacts: string[];
  relevanceScore?: number | null;
  coverageSummary: string;
  caveatNotes: string;
  lastReviewed: string;
  mappingSource: MappingSource;
  mappingStatus: MappingStatus;
  elements: CaseLegalElementItem[];
}

export interface CaseLegalProvisionListResponse {
  caseId: string;
  provisions: CaseLegalProvisionItem[];
  totalCount: number;
}

export interface CaseLegalSuggestionListResponse {
  caseId: string;
  suggestions: CaseLegalProvisionItem[];
  totalCount: number;
}

export interface CreateCaseLegalMappingRequest {
  legalId: string;
  legalVersionId?: string | null;
  relevanceScore?: number | null;
  coverageSummary?: string;
  caveatNotes?: string;
  mappingSource?: MappingSource;
  proceedingDate?: string | null;
  proceedingType?: ProceedingType | null;
  conductDate?: string | null;
  proceedingInstitutionDate?: string | null;
  pendingAtCommencement?: boolean | null;
  transitionalFacts?: Record<string, unknown>;
}

export interface UpdateElementEvaluationRequest {
  assessmentStatus: ElementAssessmentStatus;
  assessmentNotes?: string;
}

export interface LinkElementEvidenceRequest {
  evidenceId: string;
  claimId?: string | null;
  eventId?: string | null;
  rawRecordId?: string | null;
  role?: EvidenceLinkRole;
  relevanceExplanation?: string;
}

export interface CaseLegalElementEvidenceItem {
  linkId: string;
  caseId: string;
  evaluationId: string;
  evidenceId: string;
  claimId?: string | null;
  eventId?: string | null;
  rawRecordId?: string | null;
  role: string;
  relevanceExplanation: string;
  createdAt: string;
  createdBy: string;
}

export interface UnlinkEvidenceResponse {
  unlinked: boolean;
  linkId: string;
}

export interface DeleteMappingResponse {
  deleted?: boolean;
  archived?: boolean;
  mappingId: string;
}

// ===========================================================================
// Backward-Compatibility Fixture / Legacy Aliases
// ===========================================================================

export interface LegalElement {
  elementId: string;
  name: string;
  description: string;
  covered: boolean;
  notes?: string;
}

export interface LegalProvision {
  provisionId: string;
  act: string;
  section: string;
  title: string;
  description: string;
  legalStatus: LegalStatus;
  relevanceScore: number;
  coverageSummary: string;
  elements: LegalElement[];
  caveatNotes: string;
  lastReviewed: string;
}
