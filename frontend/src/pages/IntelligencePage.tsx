import { useCallback, useEffect, useState } from "react";
import { Network, RefreshCw, ShieldAlert, Cpu, GitBranch, Search, Radar } from "lucide-react";
import { toast } from "sonner";
import { useCase } from "@/context/CaseContext";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel, Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { Input, Field, Select } from "@/components/ui/Input";
import { Notice } from "@/components/common/Notice";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import {
  listEntities,
  extractEntities,
  getCorrelations,
  getPatternPresets,
  detectPatterns,
  getIntegrityFindings,
  analyzeIntegrity,
  getIpEnrichments,
  getBehaviours,
  mapBehaviours,
  generateHypotheses,
  searchGraph,
} from "@/services/intelligence";
import { describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

type IntelTab = "entities" | "patterns" | "attack" | "hypotheses" | "graph";

const TABS: Array<{ id: IntelTab; label: string }> = [
  { id: "entities", label: "Entities & Correlations" },
  { id: "patterns", label: "Patterns, Integrity & IPs" },
  { id: "attack", label: "MITRE ATT&CK" },
  { id: "hypotheses", label: "Competing Hypotheses" },
  { id: "graph", label: "Graph Retrieval" },
];

export function IntelligencePage() {
  const { currentCase } = useCase();
  const [tab, setTab] = useState<IntelTab>("entities");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Data slices
  const [entities, setEntities] = useState<Array<Record<string, unknown>>>([]);
  const [correlations, setCorrelations] = useState<Record<string, unknown> | null>(null);
  const [presets, setPresets] = useState<Array<Record<string, unknown>>>([]);
  const [selectedPreset, setSelectedPreset] = useState("");
  const [patternResults, setPatternResults] = useState<Record<string, unknown> | null>(null);
  const [integrityFindings, setIntegrityFindings] = useState<Array<Record<string, unknown>>>([]);
  const [ipEnrichments, setIpEnrichments] = useState<Array<Record<string, unknown>>>([]);
  const [behaviours, setBehaviours] = useState<Array<Record<string, unknown>>>([]);
  const [datasetVersion, setDatasetVersion] = useState<string | null>(null);
  const [hypothesesRes, setHypothesesRes] = useState<Record<string, unknown> | null>(null);
  const [hypothesisQuery, setHypothesisQuery] = useState("");
  const [graphQuery, setGraphQuery] = useState("");
  const [graphHops, setGraphHops] = useState(2);
  const [graphResult, setGraphResult] = useState<Record<string, unknown> | null>(null);

  const loadTabData = useCallback(async () => {
    if (!currentCase?.caseId) return;
    setLoading(true);
    setError(null);
    try {
      if (tab === "entities") {
        const [ent, corr] = await Promise.all([
          listEntities(currentCase.caseId),
          getCorrelations(currentCase.caseId),
        ]);
        setEntities(ent.items || []);
        setCorrelations(corr);
      } else if (tab === "patterns") {
        const [pr, integ, ips] = await Promise.all([
          getPatternPresets(currentCase.caseId),
          getIntegrityFindings(currentCase.caseId),
          getIpEnrichments(currentCase.caseId),
        ]);
        setPresets(pr.presets || []);
        setIntegrityFindings(integ.items || []);
        setIpEnrichments(ips.items || []);
      } else if (tab === "attack") {
        const beh = await getBehaviours(currentCase.caseId);
        setBehaviours(beh.items || []);
        setDatasetVersion(beh.datasetVersion || null);
      } else if (tab === "hypotheses" && !hypothesesRes) {
        const hyp = await generateHypotheses(currentCase.caseId, hypothesisQuery);
        setHypothesesRes(hyp);
      }
    } catch (err) {
      setError(describeError(err, "Failed to load forensic intelligence data"));
    } finally {
      setLoading(false);
    }
  }, [currentCase?.caseId, tab, hypothesesRes, hypothesisQuery]);

  useEffect(() => {
    setHypothesesRes(null);
    setGraphResult(null);
    setPatternResults(null);
  }, [currentCase?.caseId]);

  useEffect(() => {
    void loadTabData();
  }, [loadTabData]);

  if (!currentCase) {
    return (
      <div className="max-w-6xl">
        <PageHeader title="Forensic Intelligence" description="Cross-artifact entity correlation, temporal patterns, ATT&CK mapping, competing hypotheses, and graph retrieval." />
        <EmptyState
          icon={<Network />}
          title="No active case selected"
          description="Select a case to inspect entities, correlations, behavioural mappings, and competing hypotheses."
        />
      </div>
    );
  }

  return (
    <div className="max-w-6xl space-y-5">
      <PageHeader
        title="Forensic Intelligence"
        description={
          <>
            Observed entities, inferred correlations, temporal patterns, and competing hypotheses for{" "}
            <CaseScope caseId={currentCase.caseId} name={currentCase.name} />.
          </>
        }
        actions={
          <Button variant="ghost" size="sm" onClick={loadTabData} loading={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <Notice tone="info">
        Deterministic correlations, ATT&CK mappings, and IP classifications are analytical indicators derived from persisted case events — they do not independently prove attribution or malicious intent.
      </Notice>

      <div className="flex flex-wrap gap-1.5 border-b border-border pb-2" role="tablist" aria-label="Intelligence views">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={cn(
              "rounded px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id
                ? "bg-accent-solid text-accent-on"
                : "bg-surface-subtle text-text-secondary hover:text-text-primary"
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {error && <ErrorState message={error} onRetry={loadTabData} />}

      {tab === "entities" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Panel
            title={`Extracted Entities (${entities.length})`}
            icon={<Cpu />}
            actions={
              <Button
                variant="secondary"
                size="sm"
                onClick={async () => {
                  try {
                    await extractEntities(currentCase.caseId);
                    toast.success("Entity extraction refreshed");
                    await loadTabData();
                  } catch (err) {
                    toast.error(describeError(err, "Entity extraction failed"));
                  }
                }}
              >
                Re-extract
              </Button>
            }
          >
            {entities.length === 0 ? (
              <p className="text-xs text-text-muted">No entities extracted yet for this case.</p>
            ) : (
              <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
                {entities.slice(0, 100).map((ent, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-2 rounded border border-border-subtle bg-surface-subtle px-3 py-2 text-xs">
                    <div className="min-w-0">
                      <span className="font-mono font-medium text-text-primary break-all">
                        {String(ent.canonicalValue ?? ent.value ?? ent.entityValue ?? ent.name ?? "Unknown")}
                      </span>
                      <span className="ml-2 text-2xs text-text-muted">
                        {String(ent.entityType ?? ent.type ?? "ENTITY")}
                      </span>
                    </div>
                    <Badge variant="outline" mono>
                      Observed · {String(ent.mentionCount ?? ent.count ?? 1)}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Cross-Event Correlations (Inferred)" icon={<Network />}>
            <p className="mb-3 text-2xs text-text-muted">
              Clusters link shared entities or close temporal proximity across events; treat links as inferred leads requiring verification.
            </p>
            <pre className="max-h-[400px] overflow-auto rounded border border-border-subtle bg-surface-subtle p-3 font-mono text-2xs text-text-primary whitespace-pre-wrap">
              {correlations ? JSON.stringify(correlations, null, 2) : "No correlation data loaded."}
            </pre>
          </Panel>
        </div>
      )}

      {tab === "patterns" && (
        <div className="space-y-5">
          <div className="grid gap-5 lg:grid-cols-2">
            <Panel title="Temporal Pattern Detection" icon={<Radar />}>
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Pattern preset" htmlFor="pattern-preset" className="min-w-[200px] flex-1">
                  <Select
                    id="pattern-preset"
                    value={selectedPreset}
                    onChange={(e) => setSelectedPreset(e.target.value)}
                  >
                    <option value="">All presets</option>
                    {presets.map((p, idx) => {
                      const key = String(p.name ?? p.id ?? idx);
                      return (
                        <option key={key} value={key}>
                          {String(p.label ?? p.name ?? key)}
                        </option>
                      );
                    })}
                  </Select>
                </Field>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={async () => {
                    try {
                      const res = await detectPatterns(currentCase.caseId, selectedPreset || undefined);
                      setPatternResults(res);
                      toast.success("Temporal pattern scan completed");
                    } catch (err) {
                      toast.error(describeError(err, "Pattern scan failed"));
                    }
                  }}
                >
                  Run Pattern Scan
                </Button>
              </div>
              {patternResults && (
                <pre className="mt-3 max-h-[280px] overflow-auto rounded border border-border-subtle bg-surface-subtle p-3 font-mono text-2xs text-text-primary whitespace-pre-wrap">
                  {JSON.stringify(patternResults, null, 2)}
                </pre>
              )}
            </Panel>

            <Panel
              title={`Clock Skew & Log Gap Findings (${integrityFindings.length})`}
              icon={<ShieldAlert />}
              actions={
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={async () => {
                    try {
                      await analyzeIntegrity(currentCase.caseId);
                      toast.success("Integrity analysis updated");
                      await loadTabData();
                    } catch (err) {
                      toast.error(describeError(err, "Integrity analysis failed"));
                    }
                  }}
                >
                  Re-analyze
                </Button>
              }
            >
              {integrityFindings.length === 0 ? (
                <p className="text-xs text-text-muted">No clock skew or log gap anomalies flagged.</p>
              ) : (
                <div className="max-h-[280px] space-y-2 overflow-y-auto">
                  {integrityFindings.map((f, idx) => (
                    <Card key={idx} className="p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-text-primary">
                          {String(f.findingType ?? "ANOMALY")}
                        </span>
                        <Badge variant={String(f.severity) === "HIGH" ? "danger" : "warning"}>
                          {String(f.severity ?? "INFO")}
                        </Badge>
                      </div>
                      <p className="mt-1 text-text-muted">
                        {JSON.stringify(f.details ?? {})}
                      </p>
                    </Card>
                  ))}
                </div>
              )}
            </Panel>
          </div>

          <Panel title={`Offline IP Classification & Enrichment (${ipEnrichments.length})`} icon={<Network />}>
            <p className="mb-3 text-2xs text-text-muted">
              Classifies RFC1918 private, loopback, reserved, and public IP ranges offline (plus local GeoIP/ASN DB if installed). Classification does not imply maliciousness.
            </p>
            {ipEnrichments.length === 0 ? (
              <p className="text-xs text-text-muted">No source IP addresses found in persisted case events.</p>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {ipEnrichments.map((ip, idx) => (
                  <Card key={idx} className="p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-text-primary">
                        {String(ip.ip ?? ip.ipAddress ?? "—")}
                      </span>
                      <Badge variant="outline">
                        {String(ip.scope ?? ip.classification ?? "IP")}
                      </Badge>
                    </div>
                    <p className="mt-1 text-2xs text-text-muted">
                      {ip.asn ? `ASN: ${String(ip.asn)} · ` : ""}
                      {ip.country ? `Geo: ${String(ip.country)}` : "Offline classification only"}
                    </p>
                  </Card>
                ))}
              </div>
            )}
          </Panel>
        </div>
      )}

      {tab === "attack" && (
        <Panel
          title={`MITRE ATT&CK Behaviour Mapping (${behaviours.length})`}
          icon={<ShieldAlert />}
          actions={
            <div className="flex items-center gap-2">
              {datasetVersion && <Badge variant="outline" mono>{datasetVersion}</Badge>}
              <Button
                variant="secondary"
                size="sm"
                onClick={async () => {
                  try {
                    await mapBehaviours(currentCase.caseId);
                    toast.success("ATT&CK mapping refreshed");
                    await loadTabData();
                  } catch (err) {
                    toast.error(describeError(err, "ATT&CK mapping failed"));
                  }
                }}
              >
                Re-map
              </Button>
            </div>
          }
        >
          {behaviours.length === 0 ? (
            <p className="text-xs text-text-muted">No ATT&CK techniques matched persisted case events.</p>
          ) : (
            <div className="space-y-2">
              {behaviours.map((b, idx) => (
                <Card key={idx} className="p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant="info" mono>{String(b.techniqueId ?? b.technique_id ?? "T????")}</Badge>
                      <span className="font-medium text-text-primary">
                        {String(b.techniqueName ?? b.technique_name ?? b.name ?? "Technique")}
                      </span>
                    </div>
                    <span className="font-mono text-2xs text-text-muted">
                      {String(b.tactic ?? "")}
                    </span>
                  </div>
                  {b.rationale != null && (
                    <p className="mt-1.5 text-text-secondary">{String(b.rationale)}</p>
                  )}
                </Card>
              ))}
            </div>
          )}
        </Panel>
      )}

      {tab === "hypotheses" && (
        <Panel title="Competing Forensic Hypotheses (FR-39)" icon={<GitBranch />}>
          <form
            className="mb-4 flex flex-wrap items-end gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              setLoading(true);
              try {
                const res = await generateHypotheses(currentCase.caseId, hypothesisQuery);
                setHypothesesRes(res);
              } catch (err) {
                toast.error(describeError(err, "Failed to generate competing hypotheses"));
              } finally {
                setLoading(false);
              }
            }}
          >
            <Field label="Optional focus query" htmlFor="hyp-query" className="min-w-[240px] flex-1">
              <Input
                id="hyp-query"
                value={hypothesisQuery}
                onChange={(e) => setHypothesisQuery(e.target.value)}
                placeholder="e.g. unauthorized SSH access or maintenance activity"
              />
            </Field>
            <Button type="submit" variant="primary" size="sm" loading={loading}>
              Generate Competing Hypotheses
            </Button>
          </form>

          <pre className="max-h-[460px] overflow-auto rounded border border-border-subtle bg-surface-subtle p-3 font-mono text-2xs text-text-primary whitespace-pre-wrap">
            {hypothesesRes ? JSON.stringify(hypothesesRes, null, 2) : "Click Generate Competing Hypotheses to evaluate competing explanations and counter-evidence."}
          </pre>
        </Panel>
      )}

      {tab === "graph" && (
        <Panel title="Entity-Event Graph Retrieval (FR-40)" icon={<Search />}>
          <form
            className="mb-4 flex flex-wrap items-end gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!graphQuery.trim()) return;
              setLoading(true);
              try {
                const res = await searchGraph(currentCase.caseId, graphQuery, graphHops, 10);
                setGraphResult(res);
              } catch (err) {
                toast.error(describeError(err, "Graph search failed"));
              } finally {
                setLoading(false);
              }
            }}
          >
            <Field label="Graph query" htmlFor="graph-query" className="min-w-[240px] flex-1">
              <Input
                id="graph-query"
                value={graphQuery}
                onChange={(e) => setGraphQuery(e.target.value)}
                placeholder="Search entity, IP, username, or event term…"
              />
            </Field>
            <Field label="Max hops" htmlFor="graph-hops" className="w-28">
              <Select
                id="graph-hops"
                value={String(graphHops)}
                onChange={(e) => setGraphHops(Number(e.target.value))}
              >
                <option value="1">1 hop</option>
                <option value="2">2 hops</option>
                <option value="3">3 hops</option>
              </Select>
            </Field>
            <Button type="submit" variant="primary" size="sm" loading={loading} disabled={!graphQuery.trim()}>
              Search Graph
            </Button>
          </form>

          <pre className="max-h-[460px] overflow-auto rounded border border-border-subtle bg-surface-subtle p-3 font-mono text-2xs text-text-primary whitespace-pre-wrap">
            {graphResult ? JSON.stringify(graphResult, null, 2) : "Enter a query to traverse the case entity-event graph."}
          </pre>
        </Panel>
      )}
    </div>
  );
}
