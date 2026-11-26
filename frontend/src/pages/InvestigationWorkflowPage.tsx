import { useState, useEffect, useCallback, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Sparkles,
  Upload,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Clock,
  ArrowRight,
  HardDrive,
  ListTree,
  GanttChart,
  ScanSearch,
  Cpu,
  ShieldCheck,
  Scale,
  FileCheck,
  FolderPlus,
  Play,
  Copy,
  Check,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Field } from "@/components/ui/Input";
import { Badge } from "@/components/ui/Badge";
import { useCase } from "@/context/CaseContext";
import {
  startWorkflow,
  getWorkflowStatus,
  retryWorkflow,
  getCaseWorkflow,
} from "@/services/workflow";
import type {
  WorkflowRun,
  StageState,
  StageStatus,
  WorkflowStage,
} from "@/types/workflow";
import { describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

const STAGE_ICONS: Record<WorkflowStage, any> = {
  CASE_CREATION: FolderPlus,
  EVIDENCE_INGESTION: HardDrive,
  RECORD_EXTRACTION: HardDrive,
  EVENT_PARSING: ListTree,
  TIMELINE_READY: GanttChart,
  RETRIEVAL_INDEXING: ScanSearch,
  CLAIM_EXTRACTION: Cpu,
  DETERMINISTIC_VERIFICATION: ShieldCheck,
  LEGAL_CONTEXT: Scale,
  REPORT_READY: FileCheck,
};

const STAGE_LINKS: Record<WorkflowStage, { label: string; to: string } | null> = {
  CASE_CREATION: { label: "View Cases", to: "/cases" },
  EVIDENCE_INGESTION: { label: "Inspect Evidence", to: "/evidence" },
  RECORD_EXTRACTION: { label: "View Raw Logs", to: "/events" },
  EVENT_PARSING: { label: "Explore Events", to: "/events" },
  TIMELINE_READY: { label: "Open Timeline", to: "/timeline" },
  RETRIEVAL_INDEXING: { label: "Retrieval Explorer", to: "/retrieval" },
  CLAIM_EXTRACTION: { label: "Inspect Claims", to: "/claims" },
  DETERMINISTIC_VERIFICATION: { label: "Verification Findings", to: "/findings" },
  LEGAL_CONTEXT: { label: "Case Legal Mappings", to: "/legal" },
  REPORT_READY: { label: "Investigation Reports", to: "/reports" },
};

export function InvestigationWorkflowPage() {
  const { currentCase, setSelectedCaseId, refreshCases } = useCase();
  const [searchParams, setSearchParams] = useSearchParams();

  // Workflow State
  const [activeWorkflow, setActiveWorkflow] = useState<WorkflowRun | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [polling, setPolling] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedHash, setCopiedHash] = useState<string | null>(null);

  // Form State
  const [caseName, setCaseName] = useState<string>("");
  const [investigator, setInvestigator] = useState<string>("Lead Forensic Analyst");
  const [query, setQuery] = useState<string>(
    "Identify unauthorized SSH login attempts, credential brute force, and privilege escalation"
  );
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState<boolean>(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const pollTimerRef = useRef<number | null>(null);

  // Global window drop prevention so dragging anywhere never navigates to about:blank#blocked
  useEffect(() => {
    const preventWindowDrop = (e: DragEvent) => {
      e.preventDefault();
    };
    window.addEventListener("dragover", preventWindowDrop);
    window.addEventListener("drop", preventWindowDrop);
    return () => {
      window.removeEventListener("dragover", preventWindowDrop);
      window.removeEventListener("drop", preventWindowDrop);
    };
  }, []);

  const initialWfId = searchParams.get("workflowId");

  // Load workflow by ID
  const pollWorkflowStatus = useCallback(async (wfId: string) => {
    try {
      const resp = await getWorkflowStatus(wfId);
      setActiveWorkflow(resp.workflow);

      // Auto-switch case in context once case_id is known
      if (resp.workflow.caseId && (!currentCase || currentCase.caseId !== resp.workflow.caseId)) {
        setSelectedCaseId(resp.workflow.caseId);
        refreshCases();
      }

      if (resp.isFinished) {
        setPolling(false);
      } else {
        setPolling(true);
      }
    } catch (err) {
      setError(describeError(err, "Failed to fetch workflow status"));
      setPolling(false);
    }
  }, [currentCase, setSelectedCaseId, refreshCases]);

  // Initial workflow load from URL param or case
  useEffect(() => {
    if (initialWfId) {
      pollWorkflowStatus(initialWfId);
    } else if (currentCase?.caseId) {
      getCaseWorkflow(currentCase.caseId).then((wf) => {
        if (wf && wf.workflowId && Array.isArray(wf.stages)) {
          setActiveWorkflow(wf);
        } else {
          setActiveWorkflow(null);
        }
      });
    }
  }, [initialWfId, currentCase?.caseId, pollWorkflowStatus]);

  // Polling loop
  useEffect(() => {
    if (polling && activeWorkflow && !pollTimerRef.current) {
      pollTimerRef.current = window.setInterval(() => {
        if (activeWorkflow.workflowId) {
          pollWorkflowStatus(activeWorkflow.workflowId);
        }
      }, 1000);
    }

    return () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [polling, activeWorkflow, pollWorkflowStatus]);

  const handleStartWorkflow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setError("Please select an evidence log file to analyze.");
      return;
    }
    if (!caseName.trim()) {
      setError("Please provide an investigation case name.");
      return;
    }

    setLoading(true);
    setError(null);

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("case_name", caseName.trim());
    formData.append("lead_investigator", investigator.trim() || "Lead Analyst");
    if (query.trim()) {
      formData.append("investigation_query", query.trim());
    }

    try {
      const res = await startWorkflow(formData);
      setSearchParams({ workflowId: res.workflowId });
      setPolling(true);
      await pollWorkflowStatus(res.workflowId);
    } catch (err) {
      setError(describeError(err, "Failed to start investigation workflow"));
    } finally {
      setLoading(false);
    }
  };

  const handleRetry = async () => {
    if (!activeWorkflow) return;
    setLoading(true);
    setError(null);
    try {
      const res = await retryWorkflow(activeWorkflow.workflowId);
      setPolling(true);
      await pollWorkflowStatus(res.workflowId);
    } catch (err) {
      setError(describeError(err, "Failed to retry workflow"));
    } finally {
      setLoading(false);
    }
  };

  const handleReset = () => {
    setActiveWorkflow(null);
    setSelectedFile(null);
    setCaseName("");
    setSearchParams({});
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedHash(text);
    setTimeout(() => setCopiedHash(null), 2000);
  };

  const completedStagesCount =
    activeWorkflow?.stages?.filter((s) => s.status === "COMPLETED").length || 0;
  const totalStagesCount = activeWorkflow?.stages?.length || 10;
  const progressPercent = Math.round((completedStagesCount / totalStagesCount) * 100);

  return (
    <div className="space-y-6">
      <PageHeader
        title="End-to-End Investigation Workflow"
        description="Unified, real-time pipeline: evidence ingestion, OpenSSH parsing, timeline reconstruction, local vector indexing, local AI claim extraction, deterministic verification, and reporting."
        actions={
          activeWorkflow && activeWorkflow.stages ? (
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={handleReset}>
                <PlusIcon className="w-4 h-4 mr-1.5" />
                New Investigation
              </Button>
              {activeWorkflow.status === "FAILED" && (
                <Button variant="primary" size="sm" onClick={handleRetry} disabled={loading}>
                  <RefreshCw className={cn("w-4 h-4 mr-1.5", loading && "animate-spin")} />
                  Retry Failed Stage
                </Button>
              )}
            </div>
          ) : undefined
        }
      />

      {error && (
        <div className="flex items-start gap-3 rounded-md border border-status-danger/30 bg-status-danger-bg p-4 text-status-danger">
          <AlertCircle className="mt-0.5 h-5 w-5 flex-shrink-0" aria-hidden="true" />
          <div className="text-sm">
            <span className="font-semibold">Pipeline Error: </span>
            {error}
          </div>
        </div>
      )}

      {/* Form: Start New Investigation */}
      {!activeWorkflow || !activeWorkflow.stages ? (
        <Card className="max-w-3xl border-border p-6">
          <form onSubmit={handleStartWorkflow} className="space-y-5">
            <div className="flex items-center gap-3 border-b border-border-subtle pb-3">
              <div className="rounded-md border border-accent/30 bg-accent-subtle p-2 text-accent">
                <Sparkles className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-text-primary">
                  Initialize Single-Action Digital Investigation
                </h3>
                <p className="text-xs text-text-muted">
                  Provide evidence and title. ForensicLens will orchestrate all 10 stages automatically.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Field label="Investigation Title" htmlFor="case-name" required>
                <Input
                  id="case-name"
                  placeholder="e.g. Unauthorized SSH Intrusion Incident"
                  value={caseName}
                  onChange={(e) => setCaseName(e.target.value)}
                  disabled={loading}
                />
              </Field>

              <Field label="Lead Forensic Examiner" htmlFor="lead-investigator">
                <Input
                  id="lead-investigator"
                  placeholder="Examiner Name"
                  value={investigator}
                  onChange={(e) => setInvestigator(e.target.value)}
                  disabled={loading}
                />
              </Field>
            </div>

            <Field
              label="Target Evidence Log Artifact"
              htmlFor="evidence-file"
              required
              hint="Supported formats: OpenSSH syslog / auth.log text files"
            >
              <div
                id="evidence-file"
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setDragOver(true);
                }}
                onDragEnter={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setDragOver(true);
                }}
                onDragLeave={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setDragOver(false);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setDragOver(false);
                  if (e.dataTransfer?.files && e.dataTransfer.files[0]) {
                    const f = e.dataTransfer.files[0];
                    setSelectedFile(f);
                    if (!caseName.trim()) {
                      setCaseName(`Investigation - ${f.name}`);
                    }
                  }
                }}
                className={cn(
                  "cursor-pointer select-none rounded-md border border-dashed p-6 text-center transition-colors",
                  dragOver
                    ? "border-accent bg-accent-subtle ring-2 ring-accent/30"
                    : selectedFile
                    ? "border-accent/50 bg-accent-subtle/40"
                    : "border-border-strong bg-surface-subtle hover:border-accent/50"
                )}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  className="hidden"
                  accept=".log,.txt"
                  onChange={(e) => {
                    if (e.target.files && e.target.files[0]) {
                      const f = e.target.files[0];
                      setSelectedFile(f);
                      if (!caseName.trim()) {
                        setCaseName(`Investigation - ${f.name}`);
                      }
                    }
                  }}
                />
                <Upload className={cn("mx-auto mb-2 h-7 w-7 transition-transform duration-150", dragOver ? "scale-110 text-accent" : "text-text-muted")} aria-hidden="true" />
                {selectedFile ? (
                  <div className="space-y-1">
                    <p className="font-mono text-sm font-medium text-text-primary">{selectedFile.name}</p>
                    <p className="font-mono text-xs tabular-nums text-text-muted">
                      {(selectedFile.size / 1024).toFixed(1)} KB — Ready for ingestion (Click or drop another to replace)
                    </p>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-text-primary">
                      {dragOver ? "Drop evidence log file here" : "Click to browse or drag file here"}
                    </p>
                    <p className="text-xs text-text-muted">OpenSSH syslog auth.log up to 50 MB</p>
                  </div>
                )}
              </div>
            </Field>

            <Field
              label="Investigative Hypothesis / Query"
              htmlFor="investigation-query"
              hint="Guiding query for hybrid retrieval and local AI claim extraction"
            >
              <Input
                id="investigation-query"
                placeholder="e.g. Identify unauthorized SSH login attempts and credential brute force"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                disabled={loading}
              />
            </Field>

            <div className="pt-2 flex justify-end">
              <Button type="submit" variant="primary" disabled={loading || !selectedFile || !caseName.trim()}>
                {loading ? (
                  <>
                    <RefreshCw className="w-4 h-4 mr-2 animate-spin" />
                    Initializing Case & Ingesting...
                  </>
                ) : (
                  <>
                    <Play className="w-4 h-4 mr-2" />
                    Start Full Investigation
                  </>
                )}
              </Button>
            </div>
          </form>
        </Card>
      ) : (
        /* Active Workflow Progress Dashboard */
        <div className="space-y-6">
          {/* Header Summary Card */}
          <Card className="border-border p-6">
            <div className="flex flex-col justify-between gap-4 border-b border-border-subtle pb-4 md:flex-row md:items-center">
              <div className="space-y-1">
                <div className="flex items-center gap-3">
                  <h2 className="text-lg font-bold text-text-primary">{activeWorkflow.caseName}</h2>
                  <WorkflowStatusBadge status={activeWorkflow.status} />
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-text-muted">
                  <span>
                    Case ID: <code className="font-mono text-accent-text">{activeWorkflow.caseId}</code>
                  </span>
                  <span>•</span>
                  <span>Evidence: <span className="font-mono text-text-primary">{activeWorkflow.originalFilename}</span></span>
                  <span>•</span>
                  <span>Examiner: <span className="text-text-primary">{activeWorkflow.leadInvestigator}</span></span>
                  {activeWorkflow.totalDurationMs ? (
                    <>
                      <span>•</span>
                      <span>Total Time: <span className="font-mono tabular-nums text-text-primary">{(activeWorkflow.totalDurationMs / 1000).toFixed(2)}s</span></span>
                    </>
                  ) : null}
                </div>
              </div>

              <div className="flex items-center gap-3">
                <div className="text-right">
                  <div className="font-mono text-2xl font-bold tabular-nums text-accent">{progressPercent}%</div>
                  <div className="font-mono text-xs tabular-nums text-text-muted">
                    {completedStagesCount} of {totalStagesCount} stages complete
                  </div>
                </div>
              </div>
            </div>

            {/* Progress Bar */}
            <div className="mt-4 h-2.5 w-full overflow-hidden rounded-full bg-surface-muted">
              <div
                className={cn(
                  "h-full rounded-full transition-all duration-300",
                  activeWorkflow.status === "FAILED"
                    ? "bg-status-danger"
                    : activeWorkflow.status === "COMPLETED"
                    ? "bg-status-success"
                    : "bg-accent-solid"
                )}
                style={{ width: `${progressPercent}%` }}
              />
            </div>
          </Card>

          {/* 10 Stages Sequential Grid */}
          <div className="space-y-3">
            {(activeWorkflow?.stages || []).map((st, idx) => (
              <StageCard
                key={st.stage}
                stage={st}
                index={idx + 1}
                onCopy={copyToClipboard}
                copiedHash={copiedHash}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function StageCard({
  stage,
  index,
  onCopy,
  copiedHash,
}: {
  stage: StageState;
  index: number;
  onCopy: (text: string) => void;
  copiedHash: string | null;
}) {
  const Icon = STAGE_ICONS[stage.stage] || Sparkles;
  const linkInfo = STAGE_LINKS[stage.stage];
  const isRunning = stage.status === "RUNNING";
  const isCompleted = stage.status === "COMPLETED";
  const isFailed = stage.status === "FAILED";

  return (
    <Card
      className={cn(
        "border p-4 transition-colors duration-150",
        isRunning && "border-accent/50 bg-accent-subtle/20",
        isCompleted && "border-status-success/25 bg-surface",
        isFailed && "border-status-danger/35 bg-status-danger-bg/30",
        stage.status === "PENDING" && "border-border-subtle opacity-80"
      )}
    >
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <div
            className={cn(
              "mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-md font-mono text-xs font-bold tabular-nums",
              isCompleted && "border border-status-success/30 bg-status-success-bg text-status-success",
              isRunning && "border border-accent/35 bg-accent-subtle text-accent",
              isFailed && "border border-status-danger/30 bg-status-danger-bg text-status-danger",
              stage.status === "PENDING" && "border border-border bg-surface-muted text-text-muted"
            )}
          >
            {isCompleted ? <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> : index}
          </div>

          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Icon className="h-4 w-4 text-accent" aria-hidden="true" />
              <span className="text-sm font-semibold text-text-primary">{stage.displayName}</span>
              <StageStatusPill status={stage.status} />
            </div>

            {/* Stage Metrics & Details */}
            <div className="text-xs text-text-muted">
              <StageMetricsDisplay stage={stage} onCopy={onCopy} copiedHash={copiedHash} />
            </div>

            {stage.errorMessage && (
              <p className="mt-1 font-mono text-xs text-status-danger">Error: {stage.errorMessage}</p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3 self-end sm:self-center">
          {stage.durationMs ? (
            <div className="flex items-center gap-1 font-mono text-xs tabular-nums text-text-muted">
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              {stage.durationMs < 1000
                ? `${Math.round(stage.durationMs)} ms`
                : `${(stage.durationMs / 1000).toFixed(2)} s`}
            </div>
          ) : isRunning ? (
            <div className="flex items-center gap-1.5 font-mono text-xs text-accent-text">
              <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Processing...
            </div>
          ) : null}

          {isCompleted && linkInfo && (
            <Link
              to={linkInfo.to}
              className="flex items-center gap-1 rounded bg-accent-subtle px-2.5 py-1 text-xs font-medium text-accent-text transition-colors hover:bg-accent/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {linkInfo.label}
              <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>
    </Card>
  );
}

function StageMetricsDisplay({
  stage,
  onCopy,
  copiedHash,
}: {
  stage: StageState;
  onCopy: (t: string) => void;
  copiedHash: string | null;
}) {
  const m = stage.metrics || {};

  switch (stage.stage) {
    case "CASE_CREATION":
      if (!m.caseId) return <span>Isolated case database & Chroma directory structure</span>;
      return <span>Initialized case database: <code className="font-mono text-text-primary">{m.caseId}</code></span>;

    case "EVIDENCE_INGESTION":
      if (!m.sha256) return <span>Cryptographic hashing & vault object creation</span>;
      return (
        <span className="flex flex-wrap items-center gap-2">
          <span>SHA-256:</span>
          <code className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-text-primary">
            {m.sha256.slice(0, 16)}...{m.sha256.slice(-8)}
          </code>
          <button
            type="button"
            onClick={() => onCopy(m.sha256)}
            className="text-text-muted hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-sm"
            title="Copy SHA-256"
            aria-label="Copy SHA-256"
          >
            {copiedHash === m.sha256 ? <Check className="h-3 w-3 text-status-success" /> : <Copy className="h-3 w-3" />}
          </button>
          <span className="font-mono tabular-nums">({m.sizeBytes} bytes)</span>
        </span>
      );

    case "RECORD_EXTRACTION":
      if (!m.rawRecordsCount) return <span>Byte offset extraction & raw line preservation</span>;
      return <span>Extracted <strong>{m.rawRecordsCount}</strong> raw records using {m.parserName || "OpenSSH Parser"}.</span>;

    case "EVENT_PARSING":
      if (!m.eventsCount) return <span>Security event normalization & FTS5 indexing</span>;
      return <span>Parsed <strong>{m.eventsCount}</strong> normalized events (Severity & IP mapped).</span>;

    case "TIMELINE_READY":
      if (!m.timelineEventCount) return <span>Chronological spine ordering</span>;
      return <span>Unified spine verified: <strong>{m.timelineEventCount}</strong> chronological events.</span>;

    case "RETRIEVAL_INDEXING":
      if (!m.indexedCount && !m.totalIndexed) return <span>Local BGE dense semantic embedding indexing</span>;
      return <span>Indexed <strong>{m.totalIndexed || m.indexedCount}</strong> vectors in ChromaDB (384-dim BGE Small).</span>;

    case "CLAIM_EXTRACTION":
      if (!m.extractedClaimsCount) return <span>Constrained atomic claim extraction via local Qwen 2.5 1.5B GGUF</span>;
      return <span>Extracted <strong>{m.extractedClaimsCount}</strong> atomic claims with byte citations using {m.modelIdentifier || "local Qwen GGUF"}.</span>;

    case "DETERMINISTIC_VERIFICATION":
      if (!m.totalEvaluated) return <span>Non-LLM boolean rule verification against raw records</span>;
      return (
        <span>
          Evaluated {m.totalEvaluated} claims: <strong className="text-status-success">{m.supportedCount} Supported</strong>,{" "}
          {m.unverifiedCount} Unverified.
        </span>
      );

    case "LEGAL_CONTEXT":
      if (!m.mappedProvisionsCount) return <span>Statutory provision association & temporal resolution</span>;
      return <span>Mapped <strong>{m.mappedProvisionsCount}</strong> provisions: BSA 2023 Section 63 & IT Act Section 43.</span>;

    case "REPORT_READY":
      if (!m.contentHash) return <span>Print-ready investigation report compilation</span>;
      return (
        <span className="flex flex-wrap items-center gap-2">
          <span>Report: <strong>{m.reportId}</strong></span>
          <span>•</span>
          <span>SHA-256: <code className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-[11px] text-text-primary">{m.contentHash.slice(0, 12)}...</code></span>
        </span>
      );

    default:
      return null;
  }
}

function StageStatusPill({ status }: { status: StageStatus }) {
  switch (status) {
    case "COMPLETED":
      return <Badge variant="verified">Completed</Badge>;
    case "RUNNING":
      return <Badge variant="accent" className="animate-pulse">Running</Badge>;
    case "FAILED":
      return <Badge variant="danger">Failed</Badge>;
    case "SKIPPED":
      return <Badge variant="neutral">Skipped</Badge>;
    case "PENDING":
    default:
      return <Badge variant="outline">Pending</Badge>;
  }
}

function WorkflowStatusBadge({ status }: { status: string }) {
  switch (status) {
    case "COMPLETED":
      return <Badge variant="verified">Investigation Completed</Badge>;
    case "RUNNING":
      return <Badge variant="accent" className="animate-pulse">Investigation Active</Badge>;
    case "FAILED":
      return <Badge variant="danger">Investigation Failed</Badge>;
    default:
      return <Badge variant="outline">{status}</Badge>;
  }
}

function PlusIcon({ className }: { className?: string }) {
  return (
    <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
    </svg>
  );
}
