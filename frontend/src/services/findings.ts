/**
 * Findings Service for ForensicLens.
 *
 * Connects to the FastAPI backend claims endpoints (/api/cases/{caseId}/claims)
 * to retrieve deterministically verified claims:
 * - SUPPORTED: Claims confirmed by read-only predicate evaluation against evidence.
 * - CONTRADICTED: Claims incompatible with evidence records.
 *
 * Excludes UNVERIFIED and INSUFFICIENT_EVIDENCE claims from verified findings.
 * In fixture mode (!isApiMode), returns empty results without fabricating findings.
 */

import { getCaseClaims } from "./claims.ts";
import { resolveApiMode } from "./apiClient.ts";
import type { Claim } from "../types/claims.ts";
import type { ClaimsServiceOptions } from "./claims.ts";

export interface CaseFindings {
  caseId: string;
  supported: Claim[];
  contradicted: Claim[];
  supportedTotal: number;
  contradictedTotal: number;
}

export interface FindingsServiceOptions extends ClaimsServiceOptions {
  pageSize?: number;
}

/**
 * Helper to fetch all pages for a given verification status, respecting backend pagination.
 */
async function fetchAllClaimsByStatus(
  caseId: string,
  status: "SUPPORTED" | "CONTRADICTED",
  options?: FindingsServiceOptions
): Promise<{ claims: Claim[]; total: number }> {
  if (options?.signal?.aborted) {
    throw new DOMException("The operation was aborted.", "AbortError");
  }

  const pageSize = Math.min(options?.pageSize ?? 50, 200);
  const firstPage = await getCaseClaims(
    caseId,
    { status, page: 1, pageSize },
    options
  );

  const seenClaimIds = new Set<string>();
  const allClaims: Claim[] = [];

  for (const claim of firstPage.claims) {
    if (claim.currentStatus === status && !seenClaimIds.has(claim.claimId)) {
      seenClaimIds.add(claim.claimId);
      allClaims.push(claim);
    }
  }
  const total = firstPage.total;

  if (firstPage.totalPages > 1) {
    for (let page = 2; page <= firstPage.totalPages; page++) {
      if (options?.signal?.aborted) {
        throw new DOMException("The operation was aborted.", "AbortError");
      }
      const nextPage = await getCaseClaims(
        caseId,
        { status, page, pageSize },
        options
      );
      for (const claim of nextPage.claims) {
        if (claim.currentStatus === status && !seenClaimIds.has(claim.claimId)) {
          seenClaimIds.add(claim.claimId);
          allClaims.push(claim);
        }
      }
    }
  }

  return { claims: allClaims, total };
}

/**
 * Retrieve verified findings (SUPPORTED and CONTRADICTED claims) for a case.
 */
export async function getCaseFindings(
  caseId: string,
  options?: FindingsServiceOptions
): Promise<CaseFindings> {
  const activeApiMode = resolveApiMode(options?.apiMode);

  if (options?.signal?.aborted) {
    throw new DOMException("The operation was aborted.", "AbortError");
  }

  if (!activeApiMode || !caseId) {
    return {
      caseId: caseId || "",
      supported: [],
      contradicted: [],
      supportedTotal: 0,
      contradictedTotal: 0,
    };
  }

  const [supportedResult, contradictedResult] = await Promise.all([
    fetchAllClaimsByStatus(caseId, "SUPPORTED", options),
    fetchAllClaimsByStatus(caseId, "CONTRADICTED", options),
  ]);

  return {
    caseId,
    supported: supportedResult.claims,
    contradicted: contradictedResult.claims,
    supportedTotal: supportedResult.total,
    contradictedTotal: contradictedResult.total,
  };
}

/**
 * Backwards-compatibility helper returning a combined array of verified findings.
 */
export async function getFindings(
  caseId?: string,
  options?: FindingsServiceOptions
): Promise<Claim[]> {
  if (!caseId) return [];
  const findings = await getCaseFindings(caseId, options);
  return [...findings.supported, ...findings.contradicted];
}

/**
 * Retrieve a single finding by claim ID.
 */
export async function getFindingById(
  caseId: string,
  claimId: string,
  options?: FindingsServiceOptions
): Promise<Claim | null> {
  if (!caseId || !claimId) return null;
  const findings = await getCaseFindings(caseId, options);
  return (
    findings.supported.find((c) => c.claimId === claimId) ||
    findings.contradicted.find((c) => c.claimId === claimId) ||
    null
  );
}
