/**
 * ForensicLens Legal Presentation Helpers & Metadata Mappings.
 *
 * Provides pure utility functions, status metadata, and validation
 * helpers for Legal UI components.
 *
 * Adheres strictly to canonical backend status unions:
 * - LegalStatus: "IN_FORCE" | "REPEALED" | "STRUCK_DOWN" | "SUPERSEDED"
 * - TemporalAssessmentStatus:
 *     "CURRENT_IN_FORCE" | "HISTORICAL_SUPERSEDED" | "HISTORICAL_STRUCK_DOWN" |
 *     "NOT_COMMENCED_ON_DATE" | "UNRESOLVED_TRANSITIONAL" | "HUMAN_REVIEW_REQUIRED"
 * - ElementAssessmentStatus:
 *     "SUPPORTED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE" | "NOT_ASSESSED"
 * - EvidenceLinkRole:
 *     "SUPPORTING" | "CONTRADICTING" | "CONTEXTUAL"
 */

import type {
  LegalStatus,
  TemporalAssessmentStatus,
  ElementAssessmentStatus,
  EvidenceLinkRole,
  CaseLegalProvisionItem,
  CreateCaseLegalMappingRequest,
} from "../../types/legal";

export interface StatusMeta {
  label: string;
  variant: "default" | "verified" | "warning" | "danger" | "neutral" | "human" | "info" | "accent";
  description: string;
}

export const LEGAL_DISCLAIMER_TEXT =
  "Potentially relevant provision. Application requires human judgment by legal counsel; software assists evidentiary formatting but does not execute judicial admissibility determinations or establish guilt.";

export const TEMPORAL_DISCLAIMER_TEXT =
  "Temporal assessment is an automated heuristic based on factual conduct dates and legislative commencement timelines. It does not constitute formal judicial interpretation or guarantee statutory applicability.";

export const HUMAN_REVIEW_DISCLAIMER =
  "Statutory elements marked for human review require expert legal evaluation. Digital telemetry alone cannot establish mens rea or subjective mental state.";

/**
 * Returns UI metadata for canonical LegalStatus.
 */
export function getLegalStatusMeta(status?: LegalStatus | string | null): StatusMeta {
  switch (status) {
    case "IN_FORCE":
      return {
        label: "In Force",
        variant: "verified",
        description: "Statutory provision is currently active and published in the official gazette.",
      };
    case "STRUCK_DOWN":
      return {
        label: "Struck Down",
        variant: "danger",
        description: "Provision has been declared unconstitutional or void by judicial ruling.",
      };
    case "SUPERSEDED":
      return {
        label: "Superseded",
        variant: "warning",
        description: "Provision has been repealed and replaced by subsequent legislation.",
      };
    case "REPEALED":
      return {
        label: "Repealed",
        variant: "neutral",
        description: "Provision has been formally repealed by legislative enactment.",
      };
    default:
      return {
        label: status ? String(status).replace(/_/g, " ") : "Unknown Status",
        variant: "neutral",
        description: "Statutory status not verified in the authoritative corpus.",
      };
  }
}

/**
 * Returns UI metadata for canonical TemporalAssessmentStatus.
 */
export function getTemporalStatusMeta(status?: TemporalAssessmentStatus | string | null): StatusMeta {
  switch (status) {
    case "CURRENT_IN_FORCE":
      return {
        label: "Current In Force",
        variant: "verified",
        description: "Provision was in force on the conduct date and remains current.",
      };
    case "HISTORICAL_SUPERSEDED":
      return {
        label: "Historical (Superseded)",
        variant: "warning",
        description: "Provision was in force at conduct time but has since been superseded.",
      };
    case "HISTORICAL_STRUCK_DOWN":
      return {
        label: "Historical (Struck Down)",
        variant: "danger",
        description: "Provision was historically in force but has been judicially invalidated.",
      };
    case "NOT_COMMENCED_ON_DATE":
      return {
        label: "Not Commenced On Date",
        variant: "neutral",
        description: "Provision was not yet in force on the alleged conduct date.",
      };
    case "UNRESOLVED_TRANSITIONAL":
      return {
        label: "Unresolved Transitional",
        variant: "warning",
        description: "Transitional statutory overlap requires factual institution date or pending status.",
      };
    case "HUMAN_REVIEW_REQUIRED":
      return {
        label: "Human Review Required",
        variant: "human",
        description: "Statutory assessment requires expert legal evaluation and factual determination.",
      };
    default:
      return {
        label: status ? String(status).replace(/_/g, " ") : "Temporal Not Assessed",
        variant: "neutral",
        description: "Temporal chronology has not yet been assessed against case conduct dates.",
      };
  }
}

/**
 * Returns UI metadata for canonical ElementAssessmentStatus.
 */
export function getElementAssessmentMeta(status?: ElementAssessmentStatus | string | null): StatusMeta {
  switch (status) {
    case "SUPPORTED":
      return {
        label: "Supported",
        variant: "verified",
        description: "Deterministic or grounded case evidence corroborates this statutory element.",
      };
    case "CONTRADICTED":
      return {
        label: "Contradicted",
        variant: "danger",
        description: "Case evidence refutes or contradicts the criteria of this statutory element.",
      };
    case "INSUFFICIENT_EVIDENCE":
      return {
        label: "Insufficient Evidence",
        variant: "warning",
        description: "Available case evidence is insufficient to assess this statutory element.",
      };
    case "NOT_ASSESSED":
      return {
        label: "Not Assessed",
        variant: "neutral",
        description: "Element has not yet been reviewed or assessed by an examiner.",
      };
    default:
      return {
        label: status ? String(status).replace(/_/g, " ") : "Not Assessed",
        variant: "neutral",
        description: "Element assessment status is undefined.",
      };
  }
}

/**
 * Returns UI metadata for canonical EvidenceLinkRole.
 */
export function getEvidenceRoleMeta(role?: EvidenceLinkRole | string | null): StatusMeta {
  switch (role) {
    case "SUPPORTING":
      return {
        label: "Supporting",
        variant: "verified",
        description: "Evidence directly corroborates the statutory element.",
      };
    case "CONTRADICTING":
      return {
        label: "Contradicting",
        variant: "danger",
        description: "Evidence refutes or provides exculpatory contradiction.",
      };
    case "CONTEXTUAL":
      return {
        label: "Contextual",
        variant: "neutral",
        description: "Evidence provides factual background or timeline context.",
      };
    default:
      return {
        label: role ? String(role).replace(/_/g, " ") : "Contextual",
        variant: "neutral",
        description: "General evidentiary link without specific directional role.",
      };
  }
}

/**
 * Human-readable element category label.
 */
export function getElementCategoryLabel(category?: string | null): string {
  switch (category) {
    case "ACTUS_REUS":
      return "Actus Reus (Physical Act)";
    case "MENS_REA":
      return "Mens Rea (Mental State)";
    case "TECHNICAL_CONDITION":
      return "Technical Condition";
    case "PROCEDURAL":
      return "Procedural Requirement";
    case "JURISDICTIONAL":
      return "Jurisdictional Ground";
    case "EVIDENTIARY":
      return "Evidentiary Requirement";
    default:
      return category ? category.replace(/_/g, " ") : "General Requirement";
  }
}

/**
 * Distinguishes discovery suggestions from persisted case mappings.
 */
export function isDiscoveryCandidate(item: CaseLegalProvisionItem): boolean {
  return item.mappingSource === "DISCOVERY_CANDIDATE";
}

/**
 * Checks whether an item represents an active persisted case mapping.
 */
export function isPersistedMapping(item: CaseLegalProvisionItem): boolean {
  return item.mappingStatus === "ACTIVE" && Boolean(item.mappingId);
}

/**
 * Formats a score as percentage string.
 */
export function formatScorePercent(score?: number | null): string {
  if (score === null || score === undefined || Number.isNaN(score)) {
    return "N/A";
  }
  return `${Math.round(score * 100)}%`;
}

/**
 * Validates a mapping creation request before submission.
 */
export function validateMappingRequest(payload: CreateCaseLegalMappingRequest): {
  valid: boolean;
  errors: Record<string, string>;
} {
  const errors: Record<string, string> = {};

  if (!payload.legalId || payload.legalId.trim() === "") {
    errors.legalId = "Statutory provision ID (legalId) is required.";
  }

  if (payload.relevanceScore !== undefined && payload.relevanceScore !== null) {
    if (payload.relevanceScore < 0 || payload.relevanceScore > 1) {
      errors.relevanceScore = "Relevance score must be between 0.0 and 1.0.";
    }
  }

  if (payload.conductDate && !/^\d{4}-\d{2}-\d{2}$/.test(payload.conductDate)) {
    errors.conductDate = "Conduct date must be in YYYY-MM-DD format.";
  }

  if (payload.proceedingDate && !/^\d{4}-\d{2}-\d{2}$/.test(payload.proceedingDate)) {
    errors.proceedingDate = "Proceeding date must be in YYYY-MM-DD format.";
  }

  if (payload.proceedingInstitutionDate && !/^\d{4}-\d{2}-\d{2}$/.test(payload.proceedingInstitutionDate)) {
    errors.proceedingInstitutionDate = "Proceeding institution date must be in YYYY-MM-DD format.";
  }

  return {
    valid: Object.keys(errors).length === 0,
    errors,
  };
}
