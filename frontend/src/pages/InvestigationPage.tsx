import { useState, useCallback, useRef, useEffect, useMemo } from "react";
import {
  Search,
  Sparkles,
  Shield,
  FileCheck,
  Cpu,
  ScanSearch,
  ShieldCheck,
  RefreshCw,
  AlertTriangle,
} from "lucide-react";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel } from "@/components/ui/Card";
import { Button, LinkButton } from "@/components/ui/Button";
import { Badge, ClaimStatusBadge } from "@/components/ui/Badge";
import { Textarea } from "@/components/ui/Input";
import { Tabs, TabPanel } from "@/components/ui/Tabs";
import { EvidenceText } from "@/components/ui/DataDisplay";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { Notice } from "@/components/common/Notice";
import { useCase } from "@/context/CaseContext";
import { extractClaims } from "@/services/claims";
import { isApiMode } from "@/services/apiClient";
import type { Claim, ClaimExtractionResponse } from "@/types/claims";
import { describeError } from "@/lib/formatters";

const PIPELINE = [
  { n: 1, title: "Privacy gate", detail: "Pseudonymize identities at the selected level (L0–L3)", icon: Shield },
  { n: 2, title: "Hybrid retrieval", detail: "FTS5 + vector search fused with RRF", icon: Search },
  { n: 3, title: "Local claim extraction", detail: "Schema-constrained output from a local model", icon: Cpu },
  { n: 4, title: "Deterministic verification", detail: "Read-only predicate evaluation per claim", icon: FileCheck },
];

export interface DeduplicatedEvidenceRecord {
  key: string;
  evidenceId: string;
  recordNo?: number | null;
  lineNumber?: number | null;
  byteStart?: number | null;
  byteEnd?: number | null;
  snippet: string;
  role: string;
}

/**
 * Deduplicate repeated evidence references across extracted claims while preserving FIFO encounter order.
 */
export function extractDeduplicatedContext(claims: Claim[]): DeduplicatedEvidenceRecord[] {
  const seen = new Set<string>();
  const records: DeduplicatedEvidenceRecord[] = [];

  for (const claim of claims) {
    for (const ref of claim.evidenceReferences || []) {
      if (!ref.snippet) continue;
      const key = `${ref.evidenceId}:${ref.lineNumber ?? ""}:${ref.byteStart ?? ""}:${ref.byteEnd ?? ""}:${ref.snippet}`;
      if (!seen.has(key)) {
        seen.add(key);
        records.push({
          key,
          evidenceId: ref.evidenceId,
          recordNo: ref.recordNo,
          lineNumber: ref.lineNumber,
          byteStart: ref.byteStart,
          byteEnd: ref.byteEnd,
          snippet: ref.snippet,
          role: ref.role || "PRIMARY_CITING",
        });
      }
    }
  }

  return records;
}

export function InvestigationPage() {
  const { currentCase } = useCase();
  const caseId = currentCase?.caseId;

  const [queryInput, setQueryInput] = useState("");
  const [activeTab, setActiveTab] = useState<"findings" | "evidence">("findings");
  const [extracting, setExtracting] = useState(false);
  const [extractionResult, setExtractionResult] = useState<ClaimExtractionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Generation counter and AbortController to guarantee responses from an aborted
  // or superseded investigation query cannot overwrite active component state.
  const generation = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Abort in-flight requests on case switch and reset state
  useEffect(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setExtractionResult(null);
    setError(null);
    setExtracting(false);
  }, [caseId]);

  // Clean up in-flight requests on unmount
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  const handleRunInvestigation = useCallback(
    async (e?: React.FormEvent) => {
      if (e) e.preventDefault();
      if (!caseId) return;

      const trimmedQuery = queryInput.trim();
      if (!trimmedQuery) return;

      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const controller = new AbortController();
      abortControllerRef.current = controller;

      const gen = ++generation.current;
      const isLive = () => gen === generation.current && !controller.signal.aborted;

      setExtracting(true);
      setError(null);

      try {
        const res = await extractClaims(
          caseId,
          { query: trimmedQuery },
          { signal: controller.signal }
        );
        if (!isLive()) return;
        setExtractionResult(res);
        setActiveTab("findings");
      } catch (err) {
        if (controller.signal.aborted || !isLive()) return;
        setError(describeError(err, "Failed to execute investigation"));
      } finally {
        if (isLive()) {
          setExtracting(false);
        }
      }
    },
    [caseId, queryInput]
  );

  const contextRecords = useMemo(
    () => (extractionResult ? extractDeduplicatedContext(extractionResult.extractedClaims) : []),
    [extractionResult]
  );

  return (
    <>
      <PageHeader
        eyebrow={caseId ? <CaseScope caseId={caseId} /> : undefined}
        title="Investigation"
        description="End-to-end investigation workflow: submit an investigative question to execute hybrid retrieval and extract grounded claims using the local LLM."
        actions={
          <div className="flex items-center gap-2">
            <LinkButton to="/retrieval" variant="secondary" size="sm">
              <ScanSearch className="h-3.5 w-3.5" aria-hidden="true" />
              Retrieval Explorer
            </LinkButton>
            <LinkButton to="/claims" variant="primary" size="sm">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Claim Verification
            </LinkButton>
          </div>
        }
      />

      <div className="space-y-5">
        {!isApiMode && (
          <Notice tone="info" title="Fixture mode active">
            Investigative query execution requires a live backend API (VITE_DATA_MODE=api) with retrieval and LLM provider services. In fixture mode, no claims or citations are fabricated.
          </Notice>
        )}

        {!caseId ? (
          <EmptyState
            icon={<ShieldCheck />}
            title="No active case selected"
            description="Select or create a forensic case to execute an investigative query."
            action={
              <LinkButton to="/cases" variant="primary" size="sm">
                Open Cases
              </LinkButton>
            }
          />
        ) : (
          <>
            {/* Working equivalents helper */}
            <Panel title="Interactive investigation stages" icon={<Sparkles />}>
              <p className="mb-3 text-xs text-text-muted">
                Each stage of the investigation pipeline can also be explored individually:
              </p>
              <div className="flex flex-wrap gap-2">
                <LinkButton to="/retrieval" variant="secondary" size="sm">
                  <ScanSearch className="h-3.5 w-3.5" aria-hidden="true" />
                  Explore Hybrid Retrieval (FTS5 + Dense)
                </LinkButton>
                <LinkButton to="/claims" variant="secondary" size="sm">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Inspect Claim Verification History
                </LinkButton>
              </div>
            </Panel>

            {/* Investigative question panel */}
            <Panel
              title="Investigative question"
              icon={<Search />}
              actions={
                extracting ? (
                  <Badge variant="warning">
                    <RefreshCw className="mr-1 h-3 w-3 animate-spin" aria-hidden="true" />
                    Extracting claims…
                  </Badge>
                ) : extractionResult ? (
                  <Badge variant="verified">Completed</Badge>
                ) : (
                  <Badge variant="outline">Ready</Badge>
                )
              }
            >
              <form onSubmit={handleRunInvestigation} className="space-y-3">
                <label htmlFor="investigation-query" className="sr-only">
                  Investigative question
                </label>
                <Textarea
                  id="investigation-query"
                  rows={3}
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                  placeholder="Enter an investigative hypothesis or question (e.g. Identify public IP addresses conducting brute-force authentication against port 22 between 10:00 and 11:00 UTC)"
                  aria-describedby="investigation-query-note"
                  disabled={extracting}
                />
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p id="investigation-query-note" className="text-2xs text-text-muted">
                    {!isApiMode
                      ? "Execution is disabled in fixture mode: live extraction requires a running backend."
                      : extracting
                      ? "Running hybrid retrieval and extracting claims via local model (this may take up to 2–3 minutes on CPU)..."
                      : "Submitting this question executes hybrid retrieval and schema-constrained LLM claim extraction."}
                  </p>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    disabled={extracting || !queryInput.trim() || !caseId || !isApiMode}
                  >
                    {extracting ? (
                      <>
                        <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        Extracting claims…
                      </>
                    ) : (
                      <>
                        <Search className="h-3.5 w-3.5" aria-hidden="true" />
                        Run investigation
                      </>
                    )}
                  </Button>
                </div>
              </form>

              {error && (
                <div className="mt-3">
                  <ErrorState
                    inline
                    title="Could not execute investigation"
                    message={error}
                    onRetry={() => handleRunInvestigation()}
                  />
                </div>
              )}
            </Panel>

            {/* Planned pipeline overview (architectural reference) */}
            <Panel title="Pipeline stages" description="Architectural stages executed during investigation" flush>
              <ol className="grid grid-cols-1 divide-y divide-border-subtle md:grid-cols-4 md:divide-x md:divide-y-0">
                {PIPELINE.map((s) => {
                  const Icon = s.icon;
                  return (
                    <li key={s.n} className="flex items-start gap-2.5 px-4 py-3">
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded border border-border bg-surface-subtle font-mono text-2xs text-text-muted">
                        {s.n}
                      </span>
                      <span>
                        <span className="flex items-center gap-1.5 text-sm text-text-primary">
                          <Icon className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
                          {s.title}
                        </span>
                        <span className="block text-2xs text-text-muted">{s.detail}</span>
                      </span>
                    </li>
                  );
                })}
              </ol>
            </Panel>

            {/* Investigation Results */}
            {extractionResult ? (
              <Panel
                title="Investigation results"
                description={`Grounded claims and evidence context extracted for query: "${extractionResult.query}"`}
                icon={<FileCheck className="h-4 w-4 text-accent-text" />}
                actions={
                  <div className="flex items-center gap-2">
                    <Badge variant="accent">
                      {extractionResult.extractedClaims.length} claim(s)
                    </Badge>
                    <Badge variant="neutral">
                      {extractionResult.evidenceRetrievedCount} candidate(s)
                    </Badge>
                  </div>
                }
                flush
              >
                {extractionResult.warnings && extractionResult.warnings.length > 0 && (
                  <div className="border-b border-border-subtle bg-status-warning/10 p-3">
                    <ul className="space-y-1 text-xs text-status-warning">
                      {extractionResult.warnings.map((w, idx) => (
                        <li key={idx} className="flex items-start gap-1.5">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                          <span>{w}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="border-b border-border">
                  <Tabs<"findings" | "evidence">
                    label="Investigation output sections"
                    idPrefix="inv-output"
                    value={activeTab}
                    onChange={setActiveTab}
                    items={[
                      { id: "findings", label: "Findings", count: extractionResult.extractedClaims.length },
                      { id: "evidence", label: "Retrieved context", count: contextRecords.length },
                    ]}
                  />
                </div>

                <div>
                  {activeTab === "findings" && (
                    <TabPanel idPrefix="inv-output" id="findings">
                      {extractionResult.extractedClaims.length === 0 ? (
                        <div className="p-8">
                          <EmptyState
                            bare
                            icon={<ShieldCheck />}
                            title="No atomic claims extracted"
                            description="The retrieval phase returned evidence candidates, but no atomic claims were formulated for this query."
                          />
                        </div>
                      ) : (
                        <ul className="divide-y divide-border-subtle">
                          {extractionResult.extractedClaims.map((claim) => {
                            const refs = claim.evidenceReferences || [];
                            const confidencePct =
                              claim.confidence !== null && claim.confidence !== undefined
                                ? `${Math.round(claim.confidence * 100)}%`
                                : null;

                            return (
                              <li
                                key={claim.claimId}
                                className="space-y-2.5 px-4 py-3.5 transition-colors hover:bg-surface-subtle/50"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <ClaimStatusBadge status={claim.currentStatus} />
                                    <Badge variant="outline" mono>
                                      {claim.claimType}
                                    </Badge>
                                    <span className="font-mono text-xs font-medium text-text-primary">
                                      {claim.claimId}
                                    </span>
                                    {confidencePct && (
                                      <span className="font-mono text-2xs text-text-muted">
                                        confidence {confidencePct}
                                      </span>
                                    )}
                                  </div>
                                  {claim.action && (
                                    <span className="font-mono text-2xs text-text-muted">
                                      action: <span className="text-text-secondary">{claim.action}</span>
                                    </span>
                                  )}
                                </div>

                                <p className="text-sm font-medium leading-relaxed text-text-primary">
                                  {claim.statement}
                                </p>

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
                                            {ref.lineNumber !== null && ref.lineNumber !== undefined
                                              ? `:${ref.lineNumber}`
                                              : ""}
                                            {ref.byteStart !== null &&
                                            ref.byteStart !== undefined &&
                                            ref.byteEnd !== null &&
                                            ref.byteEnd !== undefined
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
                          })}
                        </ul>
                      )}
                    </TabPanel>
                  )}

                  {activeTab === "evidence" && (
                    <TabPanel idPrefix="inv-output" id="evidence">
                      {contextRecords.length === 0 ? (
                        <div className="p-8">
                          <EmptyState
                            bare
                            icon={<Search />}
                            title="No retrieved context"
                            description="No evidence snippets were cited by the extracted claims."
                          />
                        </div>
                      ) : (
                        <div className="space-y-3 p-4">
                          {contextRecords.map((rec, i) => (
                            <div
                              key={rec.key}
                              className="space-y-1 rounded-md border border-border bg-surface-subtle/50 p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-2xs text-text-muted">
                                <span className="font-semibold text-text-secondary">
                                  Record #{i + 1} — [{rec.role}] {rec.evidenceId}
                                  {rec.lineNumber !== null && rec.lineNumber !== undefined ? `:${rec.lineNumber}` : ""}
                                  {rec.byteStart !== null &&
                                  rec.byteStart !== undefined &&
                                  rec.byteEnd !== null &&
                                  rec.byteEnd !== undefined
                                    ? ` (bytes ${rec.byteStart}–${rec.byteEnd})`
                                    : ""}
                                </span>
                                {rec.recordNo !== null && rec.recordNo !== undefined && (
                                  <span>record #{rec.recordNo}</span>
                                )}
                              </div>
                              <EvidenceText>{rec.snippet}</EvidenceText>
                            </div>
                          ))}
                        </div>
                      )}
                    </TabPanel>
                  )}
                </div>
              </Panel>
            ) : (
              <Panel
                title="Investigation output"
                description="Results will appear here after executing an investigative question."
                icon={<FileCheck className="h-4 w-4 text-text-muted" />}
                actions={<Badge variant="outline">Awaiting query</Badge>}
                flush
              >
                <div className="p-8 text-center text-xs text-text-muted">
                  No investigation has been executed for this active case session yet. Submit a query above to run the hybrid retrieval and claim extraction pipeline.
                </div>
              </Panel>
            )}
          </>
        )}
      </div>
    </>
  );
}
