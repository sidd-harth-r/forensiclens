import {
  Search,
  CheckCircle2,
  Sparkles,
  HelpCircle,
  Plus,
  AlertTriangle,
  Scale,
  Calendar,
} from "lucide-react";
import type {
  LegalRetrievalResponse,
  ExactCitationMatchResult,
  LegalCandidateResult,
} from "../../types/legal";
import { LegalStatusBadge } from "./LegalStatusBadge";
import { LegalTemporalBadge } from "./LegalTemporalBadge";
import { LEGAL_DISCLAIMER_TEXT } from "./legalHelpers";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Notice } from "../common/Notice";
import { EmptyState } from "../common/EmptyState";
import { Skeleton } from "../ui/Skeleton";
import { cn } from "../../lib/utils";

export interface LegalSearchResultsProps {
  results: LegalRetrievalResponse | null;
  loading?: boolean;
  onSelectProvision?: (legalId: string) => void;
  onMapProvision?: (provision: ExactCitationMatchResult | LegalCandidateResult) => void;
  className?: string;
}

/**
 * Displays legal search and retrieval results, strictly segregating deterministic
 * exact citation matches from heuristic / hybrid discovery candidates.
 */
export function LegalSearchResults({
  results,
  loading = false,
  onSelectProvision,
  onMapProvision,
  className,
}: LegalSearchResultsProps) {
  if (loading) {
    return (
      <div className={cn("space-y-4", className)}>
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
      </div>
    );
  }

  if (!results) {
    return null;
  }

  const hasExactMatches = results.exact_citation_matches && results.exact_citation_matches.length > 0;
  const hasCandidates = results.discovery_candidates && results.discovery_candidates.length > 0;
  const totalFound = (results.exact_citation_matches?.length || 0) + (results.discovery_candidates?.length || 0);

  if (totalFound === 0) {
    return (
      <EmptyState
        icon={<Search className="h-4 w-4" />}
        title="No Matching Provisions Found"
        description={
          <span>
            No statutory provisions matched your query <strong>"{results.raw_query}"</strong>.
            Try searching by specific citation (e.g., "BSA 63", "IT Act 66", "Section 65B") or broader keywords.
          </span>
        }
        className={className}
      />
    );
  }

  return (
    <div className={cn("space-y-6", className)}>
      {/* Search Query Context Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div>
          <p className="text-xs text-text-muted">
            Search results for: <span className="font-semibold text-text-primary">"{results.raw_query}"</span>
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-2xs text-text-secondary">
            <span>Total results: {totalFound}</span>
            {results.conduct_date && (
              <span className="flex items-center gap-1 font-mono">
                <Calendar className="h-3 w-3" /> Conduct: {results.conduct_date}
              </span>
            )}
            {results.proceeding_date && (
              <span className="flex items-center gap-1 font-mono">
                <Calendar className="h-3 w-3" /> Proceeding: {results.proceeding_date}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Citation Ambiguity Notice */}
      {results.citation_match?.is_ambiguous && (
        <Notice
          tone="warning"
          icon={<AlertTriangle className="h-4 w-4" />}
          title="Ambiguous Citation Match"
        >
          The citation was ambiguous across statutes. Candidates:{" "}
          {results.citation_match.ambiguity_candidates.join(", ")}. Review candidates below.
        </Notice>
      )}

      {/* SECTION 1: Exact Citation Matches */}
      {hasExactMatches && (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-status-success" aria-hidden="true" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-text-primary">
              Exact Citation Matches ({results.exact_citation_matches.length})
            </h3>
            <Badge variant="verified">Deterministic</Badge>
          </div>

          <div className="space-y-2.5">
            {results.exact_citation_matches.map((item) => (
              <div
                key={item.legal_id}
                className="rounded-md border border-status-success/30 bg-surface p-4 transition-colors hover:border-status-success"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-accent-text">
                        Section {item.section_number}
                      </span>
                      <span className="text-xs text-text-secondary">{item.act_name}</span>
                      <LegalStatusBadge status={item.status} />
                      <LegalTemporalBadge status={item.temporal_assessment} />
                      <Badge variant="neutral">{item.classification}</Badge>
                    </div>
                    <h4 className="mt-1 text-sm font-semibold text-text-primary">{item.title}</h4>
                    <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-text-secondary">
                      {item.text}
                    </p>
                  </div>

                  {/* Actions */}
                  <div className="flex shrink-0 items-center gap-2">
                    {onSelectProvision && (
                      <Button
                        variant="secondary"
                        size="xs"
                        onClick={() => onSelectProvision(item.legal_id)}
                      >
                        View Details
                      </Button>
                    )}
                    {onMapProvision && (
                      <Button
                        variant="primary"
                        size="xs"
                        onClick={() => onMapProvision(item)}
                      >
                        <Plus className="h-3 w-3" aria-hidden="true" />
                        Map to Case
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SECTION 2: Discovery Candidates */}
      {hasCandidates && (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-status-warning" aria-hidden="true" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-text-primary">
              Discovery Candidates ({results.discovery_candidates.length})
            </h3>
            <Badge variant="warning">Hybrid Model Assisted</Badge>
          </div>

          <p className="text-2xs text-text-muted">
            Ranked using BM25 lexical + dense semantic retrieval and Reciprocal Rank Fusion (RRF).
            These are heuristic candidates, not confirmed statutory mappings.
          </p>

          <div className="space-y-2.5">
            {results.discovery_candidates.map((cand) => (
              <div
                key={cand.legal_id}
                className="rounded-md border border-border bg-surface p-4 transition-colors hover:border-border-strong"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-text-primary">
                        Section {cand.section_number}
                      </span>
                      <span className="text-xs text-text-secondary">{cand.act_name}</span>
                      <LegalStatusBadge status={cand.statutory_status} />
                      <LegalTemporalBadge status={cand.temporal_assessment} />
                      {cand.rrf_score !== null && cand.rrf_score !== undefined && (
                        <span className="font-mono text-2xs text-text-muted">
                          RRF Score: {cand.rrf_score.toFixed(4)}
                        </span>
                      )}
                    </div>
                    <h4 className="mt-1 text-sm font-semibold text-text-primary">{cand.heading}</h4>
                    <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-text-secondary">
                      {cand.statutory_text}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-3 text-2xs text-text-muted">
                      <span>Elements: {cand.elements?.length || 0}</span>
                      <span>Classification: {cand.classification}</span>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex shrink-0 items-center gap-2">
                    {onSelectProvision && (
                      <Button
                        variant="secondary"
                        size="xs"
                        onClick={() => onSelectProvision(cand.legal_id)}
                      >
                        View Details
                      </Button>
                    )}
                    {onMapProvision && (
                      <Button
                        variant="primary"
                        size="xs"
                        onClick={() => onMapProvision(cand)}
                      >
                        <Plus className="h-3 w-3" aria-hidden="true" />
                        Map to Case
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Unresolved Legal Questions */}
      {results.unresolved_legal_questions && results.unresolved_legal_questions.length > 0 && (
        <Notice
          tone="info"
          icon={<HelpCircle className="h-4 w-4" />}
          title="Unresolved Legal Questions Identified"
        >
          <ul className="mt-1 list-inside list-disc space-y-0.5">
            {results.unresolved_legal_questions.map((q, idx) => (
              <li key={idx} className="text-xs">
                {q}
              </li>
            ))}
          </ul>
        </Notice>
      )}

      {/* Neutral Legal Disclaimer */}
      <p className="border-t border-border-subtle pt-3 text-2xs italic leading-normal text-text-muted">
        <Scale className="mr-1 inline-block h-3 w-3 align-text-bottom" aria-hidden="true" />
        {LEGAL_DISCLAIMER_TEXT}
      </p>
    </div>
  );
}
