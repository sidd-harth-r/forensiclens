import { CheckCircle2, XCircle, AlertTriangle, CircleDot, HelpCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import type { ElementAssessmentStatus } from "../../types/legal";
import { getElementAssessmentMeta } from "./legalHelpers";

export interface ElementAssessmentBadgeProps {
  status?: ElementAssessmentStatus | string | null;
  className?: string;
  showIcon?: boolean;
}

/**
 * Renders an examiner's assessment status for a statutory element:
 * - SUPPORTED: Corroborated by deterministic or grounded case evidence
 * - CONTRADICTED: Refuted by evidence
 * - INSUFFICIENT_EVIDENCE: Case facts do not fully establish element
 * - NOT_ASSESSED: Pending human review
 */
export function ElementAssessmentBadge({ status, className, showIcon = true }: ElementAssessmentBadgeProps) {
  const meta = getElementAssessmentMeta(status);

  const renderIcon = () => {
    if (!showIcon) return null;
    switch (status) {
      case "SUPPORTED":
        return <CheckCircle2 className="h-3 w-3" aria-hidden="true" />;
      case "CONTRADICTED":
        return <XCircle className="h-3 w-3" aria-hidden="true" />;
      case "INSUFFICIENT_EVIDENCE":
        return <AlertTriangle className="h-3 w-3" aria-hidden="true" />;
      case "NOT_ASSESSED":
        return <CircleDot className="h-3 w-3" aria-hidden="true" />;
      default:
        return <HelpCircle className="h-3 w-3" aria-hidden="true" />;
    }
  };

  return (
    <Badge
      variant={meta.variant}
      icon={renderIcon()}
      className={className}
      title={meta.description}
      aria-label={`Element assessment status: ${meta.label}`}
    >
      {meta.label}
    </Badge>
  );
}
