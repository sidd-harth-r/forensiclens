import { Link2, Trash2, CheckCircle2, XCircle, Info, Clock, User } from "lucide-react";
import type { CaseLegalElementEvidenceItem } from "../../types/legal";
import { getEvidenceRoleMeta } from "./legalHelpers";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { EmptyState } from "../common/EmptyState";
import { cn } from "../../lib/utils";

export interface LinkedEvidenceListProps {
  links: CaseLegalElementEvidenceItem[];
  onUnlink?: (linkId: string) => void;
  readOnly?: boolean;
  loading?: boolean;
  className?: string;
}

/**
 * Presents grounded case evidence linked to a statutory element, displaying
 * evidentiary role (SUPPORTING, CONTRADICTING, CONTEXTUAL), relevance explanation,
 * grounding IDs, and examiner provenance.
 */
export function LinkedEvidenceList({
  links,
  onUnlink,
  readOnly = false,
  loading = false,
  className,
}: LinkedEvidenceListProps) {
  if (!links || links.length === 0) {
    return (
      <EmptyState
        bare
        icon={<Link2 className="h-4 w-4" />}
        title="No Evidence Linked"
        description="No case evidence items are currently linked to this statutory element."
        className={className}
      />
    );
  }

  const renderRoleIcon = (role?: string) => {
    switch (role) {
      case "SUPPORTING":
        return <CheckCircle2 className="h-3 w-3" aria-hidden="true" />;
      case "CONTRADICTING":
        return <XCircle className="h-3 w-3" aria-hidden="true" />;
      default:
        return <Info className="h-3 w-3" aria-hidden="true" />;
    }
  };

  return (
    <div className={cn("space-y-2.5", className)}>
      <div className="flex items-center justify-between">
        <h5 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
          Linked Evidence ({links.length})
        </h5>
        <span className="text-2xs text-text-muted">Grounded case artifacts</span>
      </div>

      <div className="space-y-2">
        {links.map((link) => {
          const roleMeta = getEvidenceRoleMeta(link.role);

          return (
            <div
              key={link.linkId}
              className="rounded-md border border-border bg-surface p-3 transition-colors hover:border-border-strong"
            >
              {/* Header row: evidenceId + Role badge + unlink button */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-accent-text">
                    {link.evidenceId}
                  </span>
                  <Badge variant={roleMeta.variant} icon={renderRoleIcon(link.role)}>
                    {roleMeta.label}
                  </Badge>
                </div>

                {!readOnly && onUnlink && (
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    onClick={() => onUnlink(link.linkId)}
                    disabled={loading}
                    title="Unlink evidence from this element"
                    aria-label={`Unlink evidence ${link.evidenceId}`}
                    className="text-text-muted hover:text-status-danger"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                )}
              </div>

              {/* Grounding Context: Claim, Event, RawRecord IDs */}
              {(link.claimId || link.eventId || link.rawRecordId) && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-2xs">
                  {link.claimId && (
                    <span className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-text-secondary">
                      Claim: {link.claimId}
                    </span>
                  )}
                  {link.eventId && (
                    <span className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-text-secondary">
                      Event: {link.eventId}
                    </span>
                  )}
                  {link.rawRecordId && (
                    <span className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-text-secondary">
                      Record: {link.rawRecordId}
                    </span>
                  )}
                </div>
              )}

              {/* Relevance explanation */}
              {link.relevanceExplanation && (
                <p className="mt-2 text-xs leading-relaxed text-text-primary">
                  {link.relevanceExplanation}
                </p>
              )}

              {/* Provenance footer */}
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-2 text-2xs text-text-muted">
                <span className="flex items-center gap-1 font-mono">
                  <User className="h-3 w-3" aria-hidden="true" />
                  Linked by: {link.createdBy || "EXAMINER"}
                </span>
                <span className="flex items-center gap-1 font-mono">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  {link.createdAt ? new Date(link.createdAt).toLocaleString() : "Unknown date"}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
