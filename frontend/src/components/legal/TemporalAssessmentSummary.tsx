import { AlertTriangle, Calendar, Info, Scale, ShieldAlert } from "lucide-react";
import type { TemporalAssessmentStatus } from "../../types/legal";
import { LegalTemporalBadge } from "./LegalTemporalBadge";
import { TEMPORAL_DISCLAIMER_TEXT } from "./legalHelpers";
import { Notice } from "../common/Notice";
import { cn } from "../../lib/utils";

export interface TemporalAssessmentSummaryProps {
  temporalStatus?: TemporalAssessmentStatus | null;
  explanation?: string | null;
  unresolvedFacts?: string[];
  conductDate?: string | null;
  proceedingDate?: string | null;
  proceedingInstitutionDate?: string | null;
  pendingAtCommencement?: boolean | null;
  disclaimer?: string;
  judicialStatus?: string;
  judicialInvalidationNote?: string | null;
  savingsProvisionsNote?: string | null;
  className?: string;
  compact?: boolean;
}

/**
 * Displays the factual chronology inputs, legal status, transparency explanation,
 * unresolved factual questions, and judicial disclaimer for a provision's temporal assessment.
 */
export function TemporalAssessmentSummary({
  temporalStatus,
  explanation,
  unresolvedFacts = [],
  conductDate,
  proceedingDate,
  proceedingInstitutionDate,
  pendingAtCommencement,
  disclaimer = TEMPORAL_DISCLAIMER_TEXT,
  judicialStatus,
  judicialInvalidationNote,
  savingsProvisionsNote,
  className,
  compact = false,
}: TemporalAssessmentSummaryProps) {
  const formatPending = (val?: boolean | null) => {
    if (val === true) return "Yes (Pending at commencement)";
    if (val === false) return "No (Not pending)";
    return "Unspecified";
  };

  return (
    <div className={cn("space-y-3 rounded-md border border-border bg-surface-subtle/50 p-3.5", className)}>
      {/* Header Row: Status Badge & Judicial Info */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-2.5">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-text-secondary">Temporal Assessment:</span>
          <LegalTemporalBadge status={temporalStatus} />
        </div>
        {judicialStatus && judicialStatus !== "VALID" && (
          <span className="flex items-center gap-1 rounded bg-status-danger-bg px-2 py-0.5 text-2xs font-medium text-status-danger">
            <ShieldAlert className="h-3 w-3" aria-hidden="true" />
            Judicial Status: {judicialStatus}
          </span>
        )}
      </div>

      {/* Factual Chronology Parameters Grid */}
      <div className="grid grid-cols-2 gap-2 text-2xs sm:grid-cols-4">
        <div className="rounded border border-border-subtle bg-surface px-2.5 py-1.5">
          <span className="flex items-center gap-1 text-text-muted">
            <Calendar className="h-3 w-3" aria-hidden="true" />
            Conduct Date
          </span>
          <p className="mt-0.5 font-mono font-medium text-text-primary">
            {conductDate || "Not specified"}
          </p>
        </div>

        <div className="rounded border border-border-subtle bg-surface px-2.5 py-1.5">
          <span className="flex items-center gap-1 text-text-muted">
            <Calendar className="h-3 w-3" aria-hidden="true" />
            Institution Date
          </span>
          <p className="mt-0.5 font-mono font-medium text-text-primary">
            {proceedingInstitutionDate || "Not specified"}
          </p>
        </div>

        <div className="rounded border border-border-subtle bg-surface px-2.5 py-1.5">
          <span className="flex items-center gap-1 text-text-muted">
            <Calendar className="h-3 w-3" aria-hidden="true" />
            Proceeding Date
          </span>
          <p className="mt-0.5 font-mono font-medium text-text-primary">
            {proceedingDate || "Not specified"}
          </p>
        </div>

        <div className="rounded border border-border-subtle bg-surface px-2.5 py-1.5">
          <span className="flex items-center gap-1 text-text-muted">
            <Info className="h-3 w-3" aria-hidden="true" />
            Pending at Enactment
          </span>
          <p className="mt-0.5 font-medium text-text-primary">
            {formatPending(pendingAtCommencement)}
          </p>
        </div>
      </div>

      {/* Assessment Explanation */}
      {explanation && (
        <div className="text-xs leading-relaxed text-text-secondary">
          <p>{explanation}</p>
        </div>
      )}

      {/* Unresolved Factual Questions Notice */}
      {unresolvedFacts && unresolvedFacts.length > 0 && (
        <Notice
          tone="warning"
          icon={<AlertTriangle className="h-4 w-4" />}
          title="Unresolved Facts Required for Assessment"
        >
          <ul className="mt-1 list-inside list-disc space-y-0.5">
            {unresolvedFacts.map((fact, idx) => (
              <li key={idx} className="text-xs">
                {fact}
              </li>
            ))}
          </ul>
        </Notice>
      )}

      {/* Judicial Invalidation or Savings Provisions */}
      {judicialInvalidationNote && (
        <Notice tone="danger" title="Judicial Invalidation Notice">
          <p>{judicialInvalidationNote}</p>
        </Notice>
      )}

      {savingsProvisionsNote && (
        <Notice tone="info" title="Savings & Transitional Rules">
          <p>{savingsProvisionsNote}</p>
        </Notice>
      )}

      {/* Neutral Legal Disclaimer */}
      {!compact && disclaimer && (
        <p className="border-t border-border-subtle pt-2 text-2xs italic leading-normal text-text-muted">
          <Scale className="mr-1 inline-block h-3 w-3 align-text-bottom text-text-muted" aria-hidden="true" />
          {disclaimer}
        </p>
      )}
    </div>
  );
}
