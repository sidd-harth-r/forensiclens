import { CheckCircle2, Clock, XCircle, AlertTriangle, UserCheck, HelpCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import type { TemporalAssessmentStatus } from "../../types/legal";
import { getTemporalStatusMeta } from "./legalHelpers";

export interface LegalTemporalBadgeProps {
  status?: TemporalAssessmentStatus | string | null;
  className?: string;
  showIcon?: boolean;
}

/**
 * Renders the chronological/transitional assessment status of a provision
 * relative to case conduct dates and enactment timelines.
 */
export function LegalTemporalBadge({ status, className, showIcon = true }: LegalTemporalBadgeProps) {
  const meta = getTemporalStatusMeta(status);

  const renderIcon = () => {
    if (!showIcon) return null;
    switch (status) {
      case "CURRENT_IN_FORCE":
        return <CheckCircle2 className="h-3 w-3" aria-hidden="true" />;
      case "HISTORICAL_SUPERSEDED":
        return <Clock className="h-3 w-3" aria-hidden="true" />;
      case "HISTORICAL_STRUCK_DOWN":
        return <XCircle className="h-3 w-3" aria-hidden="true" />;
      case "NOT_COMMENCED_ON_DATE":
        return <Clock className="h-3 w-3" aria-hidden="true" />;
      case "UNRESOLVED_TRANSITIONAL":
        return <AlertTriangle className="h-3 w-3" aria-hidden="true" />;
      case "HUMAN_REVIEW_REQUIRED":
        return <UserCheck className="h-3 w-3" aria-hidden="true" />;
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
      aria-label={`Temporal status: ${meta.label}`}
    >
      {meta.label}
    </Badge>
  );
}
