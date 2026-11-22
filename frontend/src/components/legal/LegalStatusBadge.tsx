import { CheckCircle2, AlertTriangle, XCircle, Archive, HelpCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import type { LegalStatus } from "../../types/legal";
import { getLegalStatusMeta } from "./legalHelpers";

export interface LegalStatusBadgeProps {
  status?: LegalStatus | string | null;
  className?: string;
  showIcon?: boolean;
}

/**
 * Renders the authoritative publication status of a statutory provision
 * (IN_FORCE, STRUCK_DOWN, SUPERSEDED, REPEALED).
 */
export function LegalStatusBadge({ status, className, showIcon = true }: LegalStatusBadgeProps) {
  const meta = getLegalStatusMeta(status);

  const renderIcon = () => {
    if (!showIcon) return null;
    switch (status) {
      case "IN_FORCE":
        return <CheckCircle2 className="h-3 w-3" aria-hidden="true" />;
      case "STRUCK_DOWN":
        return <XCircle className="h-3 w-3" aria-hidden="true" />;
      case "SUPERSEDED":
        return <AlertTriangle className="h-3 w-3" aria-hidden="true" />;
      case "REPEALED":
        return <Archive className="h-3 w-3" aria-hidden="true" />;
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
      aria-label={`Legal status: ${meta.label}`}
    >
      {meta.label}
    </Badge>
  );
}
