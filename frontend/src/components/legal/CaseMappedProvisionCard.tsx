import {
  ChevronDown,
  ChevronRight,
  Sparkles,
  Archive,
  Trash2,
  Scale,
} from "lucide-react";
import type { CaseLegalProvisionItem } from "../../types/legal";
import { LegalStatusBadge } from "./LegalStatusBadge";
import { LegalTemporalBadge } from "./LegalTemporalBadge";
import { TemporalAssessmentSummary } from "./TemporalAssessmentSummary";
import { StatutoryElementList } from "./StatutoryElementList";
import { formatScorePercent, isDiscoveryCandidate } from "./legalHelpers";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Notice } from "../common/Notice";
import { cn } from "../../lib/utils";

export interface CaseMappedProvisionCardProps {
  item: CaseLegalProvisionItem;
  isExpanded?: boolean;
  onToggleExpand?: () => void;
  onAssessElement?: (mappingId: string, elementKey: string) => void;
  onManageEvidence?: (mappingId: string, elementKey: string) => void;
  onArchiveOrDelete?: (item: CaseLegalProvisionItem) => void;
  readOnly?: boolean;
  className?: string;
}

/**
 * Card representing a statutory provision mapped to the active case.
 * Strictly preserves the distinction between automated discovery candidates
 * and persisted examiner mappings.
 */
export function CaseMappedProvisionCard({
  item,
  isExpanded = false,
  onToggleExpand,
  onAssessElement,
  onManageEvidence,
  onArchiveOrDelete,
  readOnly = false,
  className,
}: CaseMappedProvisionCardProps) {
  const isCandidate = isDiscoveryCandidate(item);
  const isArchived = item.mappingStatus === "ARCHIVED";
  const panelId = `case-provision-${item.mappingId || item.provisionId}`;

  return (
    <div
      className={cn(
        "rounded-md border bg-surface transition-colors",
        isArchived
          ? "border-border-subtle bg-surface-subtle/40 opacity-75"
          : isCandidate
          ? "border-status-warning/40 bg-surface"
          : "border-border hover:border-border-strong",
        className
      )}
    >
      {/* Header Row / Toggle Button */}
      <button
        type="button"
        onClick={onToggleExpand}
        aria-expanded={isExpanded}
        aria-controls={panelId}
        className="flex w-full items-start justify-between gap-3 p-4 text-left transition-colors hover:bg-surface-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
      >
        <div className="min-w-0 flex-1">
          {/* Metadata Badges Strip */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-accent-text">
              {item.section}
            </span>
            <span className="text-xs text-text-secondary">{item.act}</span>

            {/* Official Statutory Publication Status */}
            <LegalStatusBadge status={item.legalStatus} />

            {/* Factual Chronology Assessment Status */}
            <LegalTemporalBadge status={item.caseTemporalStatus} />

            {/* Distinction: Discovery Candidate vs Persisted Mapping */}
            {isCandidate ? (
              <Badge variant="warning" icon={<Sparkles className="h-3 w-3" />}>
                Candidate Suggestion
              </Badge>
            ) : isArchived ? (
              <Badge variant="neutral" icon={<Archive className="h-3 w-3" />}>
                Archived
              </Badge>
            ) : (
              <Badge variant="accent">Case Mapped</Badge>
            )}
          </div>

          {/* Title */}
          <h3 className="mt-1 text-sm font-semibold leading-snug text-text-primary">
            {item.title}
          </h3>
        </div>

        {/* Right side: Score & Expand Chevron */}
        <div className="flex shrink-0 items-center gap-3">
          {item.relevanceScore !== undefined && item.relevanceScore !== null && (
            <span
              className="font-mono text-2xs text-text-muted"
              title={`Relevance score: ${item.relevanceScore}`}
            >
              relevance {formatScorePercent(item.relevanceScore)}
            </span>
          )}
          {isExpanded ? (
            <ChevronDown className="h-4 w-4 text-text-muted" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-4 w-4 text-text-muted" aria-hidden="true" />
          )}
        </div>
      </button>

      {/* Expanded Content Panel */}
      {isExpanded && (
        <div id={panelId} className="space-y-4 border-t border-border-subtle p-4">
          {/* Candidate Notice if automated */}
          {isCandidate && (
            <Notice
              tone="warning"
              icon={<Sparkles className="h-4 w-4" />}
              title="Automated Discovery Candidate"
            >
              This provision is an automated heuristic recommendation based on case telemetry. It has not been
              confirmed or validated as an active case mapping by an examiner.
            </Notice>
          )}

          {/* Provision Description */}
          {item.description && (
            <p className="text-xs leading-relaxed text-text-secondary">{item.description}</p>
          )}

          {/* Caveat Notes / Legal Disclaimer */}
          {item.caveatNotes && (
            <Notice tone="info" icon={<Scale className="h-4 w-4" />} title="Examiner Caution">
              {item.caveatNotes}
            </Notice>
          )}

          {/* Coverage Summary */}
          {item.coverageSummary && (
            <div className="rounded border border-border-subtle bg-surface-subtle p-3 text-xs leading-relaxed text-text-secondary">
              <span className="font-semibold text-text-primary">Coverage Summary: </span>
              {item.coverageSummary}
            </div>
          )}

          {/* Temporal Assessment Summary */}
          <TemporalAssessmentSummary
            temporalStatus={item.caseTemporalStatus}
            explanation={item.temporalExplanation}
            unresolvedFacts={item.temporalUnresolvedFacts}
            conductDate={item.temporalConductDate}
            proceedingDate={item.temporalProceedingDate}
            proceedingInstitutionDate={item.temporalProceedingInstitutionDate}
            pendingAtCommencement={item.temporalPendingAtCommencement}
            compact
          />

          {/* Statutory Elements Breakdown */}
          {item.elements && item.elements.length > 0 && (
            <StatutoryElementList
              elements={item.elements}
              readOnly={readOnly || isArchived}
              onAssessElement={
                onAssessElement ? (elementKey) => onAssessElement(item.mappingId, elementKey) : undefined
              }
              onManageEvidence={
                onManageEvidence ? (elementKey) => onManageEvidence(item.mappingId, elementKey) : undefined
              }
            />
          )}

          {/* Provenance & Audit Footer */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-3 text-2xs text-text-muted">
            <div className="flex flex-wrap items-center gap-3 font-mono">
              <span>Mapping ID: {item.mappingId || "N/A"}</span>
              <span>Corpus: {item.corpusVersion}</span>
              <span>Version: {item.legalVersionId}</span>
              {item.lastReviewed && (
                <span>Reviewed: {new Date(item.lastReviewed).toLocaleDateString()}</span>
              )}
            </div>

            {!readOnly && onArchiveOrDelete && (
              <Button
                variant="destructive-outline"
                size="xs"
                onClick={() => onArchiveOrDelete(item)}
                aria-label={`Archive or remove mapping ${item.mappingId}`}
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
                Archive / Remove
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
