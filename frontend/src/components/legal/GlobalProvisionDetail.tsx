import {
  FileText,
  ShieldCheck,
  Plus,
  X,
  Scale,
  ShieldAlert,
} from "lucide-react";
import type { LegalProvisionDetailResponse } from "../../types/legal";
import { LegalStatusBadge } from "./LegalStatusBadge";
import { StatutoryElementList } from "./StatutoryElementList";
import { LEGAL_DISCLAIMER_TEXT } from "./legalHelpers";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Notice } from "../common/Notice";
import { Skeleton } from "../ui/Skeleton";
import { cn } from "../../lib/utils";

export interface GlobalProvisionDetailProps {
  provision: LegalProvisionDetailResponse | null;
  loading?: boolean;
  onClose?: () => void;
  onMapToCase?: (provision: LegalProvisionDetailResponse) => void;
  className?: string;
}

/**
 * Inspector component for full canonical statutory provisions from the global knowledge base,
 * displaying official text, decomposed elements, and cryptographic provenance.
 */
export function GlobalProvisionDetail({
  provision,
  loading = false,
  onClose,
  onMapToCase,
  className,
}: GlobalProvisionDetailProps) {
  if (loading) {
    return (
      <div className={cn("space-y-4 rounded-md border border-border bg-surface p-5", className)}>
        <Skeleton className="h-6 w-3/4" />
        <Skeleton className="h-4 w-1/2" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }

  if (!provision) {
    return null;
  }

  return (
    <div className={cn("space-y-5 rounded-md border border-border bg-surface p-5", className)}>
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-bold text-accent-text">
              {provision.section}
            </span>
            <span className="text-xs text-text-secondary">{provision.act}</span>
            <LegalStatusBadge status={provision.status} />
            <Badge variant="neutral">{provision.classification}</Badge>
            {provision.judicial_status && provision.judicial_status !== "VALID" && (
              <Badge variant="danger" icon={<ShieldAlert className="h-3 w-3" />}>
                {provision.judicial_status}
              </Badge>
            )}
          </div>
          <h2 className="text-base font-semibold leading-snug text-text-primary">
            {provision.title}
          </h2>
        </div>

        {/* Header Actions */}
        <div className="flex shrink-0 items-center gap-2">
          {onMapToCase && (
            <Button
              variant="primary"
              size="sm"
              onClick={() => onMapToCase(provision)}
              aria-label={`Map provision ${provision.section} to active case`}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Map to Active Case
            </Button>
          )}
          {onClose && (
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={onClose}
              aria-label="Close provision detail"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </Button>
          )}
        </div>
      </div>

      {/* Judicial & Savings Warnings */}
      {provision.judicial_invalidation_note && (
        <Notice tone="danger" title="Judicial Ruling / Invalidation Notice">
          <p>{provision.judicial_invalidation_note}</p>
        </Notice>
      )}

      {provision.savings_provisions_note && (
        <Notice tone="info" title="Savings & Transitional Scope">
          <p>{provision.savings_provisions_note}</p>
        </Notice>
      )}

      {/* Official Statutory Text */}
      <div className="space-y-2">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-text-secondary">
          <FileText className="h-3.5 w-3.5" aria-hidden="true" />
          Authoritative Statutory Text
        </h4>
        <div className="rounded-md border border-border-subtle bg-surface-subtle p-4 font-serif text-xs leading-relaxed text-text-primary">
          <p className="whitespace-pre-wrap">{provision.text}</p>
        </div>
      </div>

      {/* Statutory Elements Breakdown */}
      {provision.elements && provision.elements.length > 0 && (
        <div className="border-t border-border-subtle pt-4">
          <StatutoryElementList elements={provision.elements} readOnly />
        </div>
      )}

      {/* Cryptographic Provenance & Corpus Alignment */}
      <div className="space-y-2 border-t border-border-subtle pt-4">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-text-secondary">
          <ShieldCheck className="h-3.5 w-3.5 text-status-success" aria-hidden="true" />
          Cryptographic Corpus Provenance
        </h4>

        <div className="grid grid-cols-1 gap-2 text-2xs sm:grid-cols-2">
          <div className="rounded border border-border-subtle bg-surface-subtle p-2">
            <span className="text-text-muted">Legal Provision ID:</span>
            <p className="font-mono font-medium text-text-primary">{provision.legal_id}</p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2">
            <span className="text-text-muted">Corpus Version:</span>
            <p className="font-mono font-medium text-text-primary">{provision.corpus_version}</p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2">
            <span className="text-text-muted">Statutory Version:</span>
            <p className="font-mono font-medium text-text-primary">{provision.statutory_version}</p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2">
            <span className="text-text-muted">Source Document ID:</span>
            <p className="font-mono font-medium text-text-primary">{provision.source_doc_id}</p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2 sm:col-span-2">
            <span className="text-text-muted">Source Document SHA-256:</span>
            <p className="break-all font-mono text-2xs text-text-primary">
              {provision.source_document_sha256 || "N/A"}
            </p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2 sm:col-span-2">
            <span className="text-text-muted">Source Hash:</span>
            <p className="break-all font-mono text-2xs text-text-primary">
              {provision.source_hash}
            </p>
          </div>
          <div className="rounded border border-border-subtle bg-surface-subtle p-2 sm:col-span-2">
            <span className="text-text-muted">Source URI:</span>
            <p className="break-all font-mono text-2xs text-text-primary">{provision.source_uri}</p>
          </div>
        </div>
      </div>

      {/* Neutral Legal Disclaimer */}
      <p className="border-t border-border-subtle pt-3 text-2xs italic leading-normal text-text-muted">
        <Scale className="mr-1 inline-block h-3 w-3 align-text-bottom" aria-hidden="true" />
        {LEGAL_DISCLAIMER_TEXT}
      </p>
    </div>
  );
}
