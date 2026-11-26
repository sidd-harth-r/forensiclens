import { useEffect, useState, useCallback, useRef } from "react";
import { CheckCircle2, AlertTriangle, ShieldCheck, RefreshCw } from "lucide-react";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel } from "@/components/ui/Card";
import { Button, LinkButton } from "@/components/ui/Button";
import { Badge, ClaimStatusBadge } from "@/components/ui/Badge";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { Notice } from "@/components/common/Notice";
import { useCase } from "@/context/CaseContext";
import { getCaseFindings, CaseFindings } from "@/services/findings";
import { isApiMode } from "@/services/apiClient";
import type { Claim } from "@/types/claims";
import { describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

function FindingClaimRow({ claim }: { claim: Claim }) {
  const refs = claim.evidenceReferences || [];
  const confidencePct =
    claim.confidence !== null && claim.confidence !== undefined
      ? `${Math.round(claim.confidence * 100)}%`
      : null;

  return (
    <li className="space-y-2.5 px-4 py-3.5 transition-colors hover:bg-surface-subtle/50">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <ClaimStatusBadge status={claim.currentStatus} />
          <Badge variant="outline" mono>
            {claim.claimType}
          </Badge>
          <span className="font-mono text-xs font-medium text-text-primary">{claim.claimId}</span>
          {confidencePct && (
            <span className="font-mono text-2xs tabular-nums text-text-muted">confidence {confidencePct}</span>
          )}
        </div>
        {claim.action && (
          <span className="font-mono text-2xs text-text-muted">
            action: <span className="text-text-secondary">{claim.action}</span>
          </span>
        )}
      </div>

      <p className="text-sm font-medium leading-relaxed text-text-primary">{claim.statement}</p>

      {/* Structured attributes */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-2xs text-text-muted">
        {claim.subject && (
          <span>
            subject: <span className="text-text-secondary">{claim.subject}</span>
          </span>
        )}
        {claim.object && (
          <span>
            object: <span className="text-text-secondary">{claim.object}</span>
          </span>
        )}
        {claim.sourceIp && (
          <span>
            src_ip: <span className="text-text-secondary">{claim.sourceIp}</span>
          </span>
        )}
        {claim.destinationIp && (
          <span>
            dst_ip: <span className="text-text-secondary">{claim.destinationIp}</span>
          </span>
        )}
        {claim.timestampClaimed && (
          <span>
            timestamp: <span className="text-text-secondary">{claim.timestampClaimed}</span>
          </span>
        )}
      </div>

      {/* Evidence Citations */}
      {refs.length > 0 && (
        <div className="space-y-1.5 pt-1">
          <span className="text-2xs font-medium uppercase tracking-wider text-text-muted">
            Evidence Citations ({refs.length})
          </span>
          <ul className="space-y-1 rounded border border-border-subtle bg-surface-subtle p-2">
            {refs.map((ref, idx) => (
              <li
                key={ref.claimEvidenceId || `${ref.evidenceId}-${idx}`}
                className="flex min-w-0 flex-col gap-0.5 font-mono text-2xs text-text-muted sm:flex-row sm:items-center sm:gap-2"
              >
                <span className="shrink-0 font-medium text-text-secondary">
                  [{ref.role}] {ref.evidenceId}
                  {ref.lineNumber !== null && ref.lineNumber !== undefined ? `:${ref.lineNumber}` : ""}
                  {ref.byteStart !== null && ref.byteStart !== undefined && ref.byteEnd !== null && ref.byteEnd !== undefined
                    ? ` (bytes ${ref.byteStart}–${ref.byteEnd})`
                    : ""}
                </span>
                {ref.snippet && (
                  <span className="truncate text-text-muted" title={ref.snippet}>
                    “{ref.snippet}”
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

export function FindingsPage() {
  const { currentCase } = useCase();
  const caseId = currentCase?.caseId;

  const [findings, setFindings] = useState<CaseFindings>({
    caseId: "",
    supported: [],
    contradicted: [],
    supportedTotal: 0,
    contradictedTotal: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Generation counter and AbortController to guarantee responses from a superseded
  // case reload can never overwrite the state of the currently active case.
  const generation = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  const loadFindings = useCallback(async () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const gen = ++generation.current;
    const isLive = () => gen === generation.current && !controller.signal.aborted;

    if (!caseId) {
      setFindings({
        caseId: "",
        supported: [],
        contradicted: [],
        supportedTotal: 0,
        contradictedTotal: 0,
      });
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const data = await getCaseFindings(caseId, { signal: controller.signal });
      if (!isLive()) return;
      setFindings(data);
    } catch (err) {
      if (controller.signal.aborted || !isLive()) return;
      setError(describeError(err, "Failed to load verified findings"));
    } finally {
      if (isLive()) {
        setLoading(false);
      }
    }
  }, [caseId]);

  useEffect(() => {
    loadFindings();
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, [loadFindings]);

  const { supported, contradicted, supportedTotal, contradictedTotal } = findings;
  const hasNoFindings = !loading && !error && supported.length === 0 && contradicted.length === 0;

  return (
    <>
      <PageHeader
        eyebrow={caseId ? <CaseScope caseId={caseId} /> : undefined}
        title="Findings"
        description="Deterministic verification outcomes for the active case: claims confirmed as SUPPORTED by evidence rules, and claims proven CONTRADICTED."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={loadFindings}
              disabled={loading || !caseId}
              title="Refresh verified findings"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
            <LinkButton to="/claims" variant="secondary" size="sm">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Claim Verification
            </LinkButton>
          </div>
        }
      />

      <div className="space-y-5">
        {!isApiMode && (
          <Notice tone="info" title="Fixture mode active">
            Verified findings require a live backend with deterministic verification rules. In fixture mode, no claims are fabricated.
          </Notice>
        )}

        {!caseId && !loading && (
          <EmptyState
            icon={<ShieldCheck />}
            title="No active case selected"
            description="Select or create a forensic case to inspect verified findings."
            action={
              <LinkButton to="/cases" variant="primary" size="sm">
                Open Cases
              </LinkButton>
            }
          />
        )}

        {loading && (
          <div className="space-y-4">
            <CardSkeleton lines={3} />
            <CardSkeleton lines={3} />
          </div>
        )}

        {error && !loading && (
          <ErrorState
            title="Could not load verified findings"
            message={error}
            onRetry={loadFindings}
          />
        )}

        {caseId && !loading && !error && (
          <>
            {hasNoFindings ? (
              <EmptyState
                icon={<ShieldCheck />}
                title="No verified findings yet"
                description="This case does not have any claims verified as SUPPORTED or CONTRADICTED yet. Run deterministic verification on the Claim Verification page to evaluate extracted claims."
                action={
                  <LinkButton to="/claims" variant="primary" size="sm">
                    Go to Claim Verification
                  </LinkButton>
                }
              />
            ) : (
              <>
                {/* 1. SUPPORTED Findings Panel */}
                <Panel
                  title={`Supported Findings (${supported.length}${supportedTotal > supported.length ? ` of ${supportedTotal}` : ""})`}
                  description="Factual assertions confirmed by deterministic evidence rules"
                  icon={<CheckCircle2 className="h-4 w-4 text-status-success" />}
                  actions={
                    <Badge variant="verified">
                      {supportedTotal} supported
                    </Badge>
                  }
                  flush
                >
                  {supported.length > 0 ? (
                    <ul className="divide-y divide-border-subtle">
                      {supported.map((claim) => (
                        <FindingClaimRow key={claim.claimId} claim={claim} />
                      ))}
                    </ul>
                  ) : (
                    <div className="p-6 text-center text-xs text-text-muted">
                      No claims have been verified as supported by evidence rules in this case.
                    </div>
                  )}
                </Panel>

                {/* 2. CONTRADICTED Findings Panel */}
                <Panel
                  title={`Contradicted Claims (${contradicted.length}${contradictedTotal > contradicted.length ? ` of ${contradictedTotal}` : ""})`}
                  description="Claims proven incompatible with case evidence records"
                  icon={<AlertTriangle className="h-4 w-4 text-status-danger" />}
                  actions={
                    <Badge variant="danger">
                      {contradictedTotal} contradicted
                    </Badge>
                  }
                  flush
                >
                  {contradicted.length > 0 ? (
                    <ul className="divide-y divide-border-subtle">
                      {contradicted.map((claim) => (
                        <FindingClaimRow key={claim.claimId} claim={claim} />
                      ))}
                    </ul>
                  ) : (
                    <div className="p-6 text-center text-xs text-text-muted">
                      No claims have been proven contradicted by evidence rules in this case.
                    </div>
                  )}
                </Panel>
              </>
            )}
          </>
        )}
      </div>
    </>
  );
}
