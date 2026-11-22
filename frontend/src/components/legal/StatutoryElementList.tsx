import { UserCheck, Link2, CheckSquare, Layers } from "lucide-react";
import type { CaseLegalElementItem, LegalElementResult } from "../../types/legal";
import { ElementAssessmentBadge } from "./ElementAssessmentBadge";
import { getElementCategoryLabel } from "./legalHelpers";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { EmptyState } from "../common/EmptyState";
import { cn } from "../../lib/utils";

export interface StatutoryElementListProps {
  elements: (CaseLegalElementItem | LegalElementResult)[];
  readOnly?: boolean;
  onAssessElement?: (elementKey: string) => void;
  onManageEvidence?: (elementKey: string) => void;
  className?: string;
}

function isCaseElement(item: CaseLegalElementItem | LegalElementResult): item is CaseLegalElementItem {
  return "assessmentStatus" in item || "evidenceCount" in item;
}

/**
 * Renders decomposed statutory elements for a provision, clearly distinguishing
 * objective technical elements from subjective elements requiring human review.
 */
export function StatutoryElementList({
  elements,
  readOnly = false,
  onAssessElement,
  onManageEvidence,
  className,
}: StatutoryElementListProps) {
  if (!elements || elements.length === 0) {
    return (
      <EmptyState
        bare
        icon={<Layers className="h-4 w-4" />}
        title="No Statutory Elements"
        description="This provision has no decomposed statutory elements registered in the legal corpus."
        className={className}
      />
    );
  }

  return (
    <div className={cn("space-y-3", className)}>
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
          Statutory Elements ({elements.length})
        </h4>
        <span className="text-2xs text-text-muted">
          Decomposed legal ingredients & evidentiary criteria
        </span>
      </div>

      <div className="space-y-2.5">
        {elements.map((item, index) => {
          const isCase = isCaseElement(item);
          const key = isCase ? item.elementKey : item.element_key;
          const name = isCase ? item.name : item.element_key;
          const desc = item.description;
          const category = item.category;
          const requiresHuman = isCase ? item.requiresHumanJudgment : item.requires_human_judgment;
          const ordinal = item.ordinal ?? index + 1;

          return (
            <div
              key={key || index}
              className={cn(
                "rounded-md border border-border bg-surface p-3 transition-colors hover:border-border-strong",
                requiresHuman && "border-status-human/30 bg-status-human-bg/10"
              )}
            >
              {/* Element Header */}
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex h-5 w-5 items-center justify-center rounded bg-surface-muted font-mono text-2xs font-semibold text-text-secondary">
                    {ordinal}
                  </span>
                  <span className="font-mono text-xs font-medium text-text-primary">
                    {key}
                  </span>
                  <Badge variant="neutral" className="text-2xs">
                    {getElementCategoryLabel(category)}
                  </Badge>
                  {requiresHuman && (
                    <Badge
                      variant="human"
                      icon={<UserCheck className="h-3 w-3" aria-hidden="true" />}
                      title="Requires human examiner evaluation; software cannot deterministically evaluate mental state"
                    >
                      Human Review Required
                    </Badge>
                  )}
                </div>

                {/* Case-specific Status Badges */}
                {isCase && (
                  <div className="flex items-center gap-2">
                    <ElementAssessmentBadge status={item.assessmentStatus} />
                    <span
                      className="inline-flex items-center gap-1 rounded bg-surface-muted px-2 py-0.5 text-2xs font-medium text-text-secondary"
                      title={`${item.evidenceCount} case evidence items linked to this element`}
                    >
                      <Link2 className="h-3 w-3" aria-hidden="true" />
                      {item.evidenceCount}
                    </span>
                  </div>
                )}
              </div>

              {/* Element Name & Description */}
              <div className="mt-2 space-y-1">
                {name && name !== key && (
                  <p className="text-xs font-semibold text-text-primary">{name}</p>
                )}
                <p className="text-xs leading-relaxed text-text-secondary">{desc}</p>
              </div>

              {/* Examiner Assessment Notes */}
              {isCase && item.notes && (
                <div className="mt-2 rounded border border-border-subtle bg-surface-subtle p-2 text-2xs text-text-secondary">
                  <span className="font-semibold text-text-primary">Examiner Notes: </span>
                  {item.notes}
                </div>
              )}

              {/* Action Buttons for Active Case Mapping */}
              {isCase && !readOnly && (onAssessElement || onManageEvidence) && (
                <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-border-subtle pt-2.5">
                  {onManageEvidence && (
                    <Button
                      variant="outline"
                      size="xs"
                      onClick={() => onManageEvidence(key)}
                      aria-label={`Manage evidence for element ${key}`}
                    >
                      <Link2 className="h-3 w-3" aria-hidden="true" />
                      Manage Evidence ({item.evidenceCount})
                    </Button>
                  )}
                  {onAssessElement && (
                    <Button
                      variant="secondary"
                      size="xs"
                      onClick={() => onAssessElement(key)}
                      aria-label={`Assess element ${key}`}
                    >
                      <CheckSquare className="h-3 w-3" aria-hidden="true" />
                      Assess Element
                    </Button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
