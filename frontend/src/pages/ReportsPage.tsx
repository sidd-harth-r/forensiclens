import { useState, useEffect, useCallback, useRef } from "react";
import {
  FileText,
  Plus,
  RefreshCw,
  Download,
  Eye,
  Printer,
  ShieldCheck,
  Clock,
  User,
} from "lucide-react";
import { toast } from "sonner";
import { useCase } from "@/context/CaseContext";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel, Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Select, Field } from "@/components/ui/Input";
import { Badge } from "@/components/ui/Badge";
import { Dialog } from "@/components/ui/Dialog";
import { HashValue } from "@/components/ui/DataDisplay";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/common/ErrorState";
import { EmptyState } from "@/components/common/EmptyState";
import {
  generateReport,
  generateCertificateDraft,
  listReports,
  getReportContent,
  getReportDownloadUrl,
} from "@/services/reports";
import { BsaCertificateDraft, ReportRecord, ReportFormat } from "@/types/report";
import { Notice } from "@/components/common/Notice";
import { describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

export function ReportsPage() {
  const { currentCase } = useCase();
  const [reports, setReports] = useState<ReportRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Generation Modal State
  const [generateOpen, setGenerateOpen] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [format, setFormat] = useState<ReportFormat>("HTML");
  const [title, setTitle] = useState("");
  const [examinerName, setExaminerName] = useState("Lead Forensic Examiner");
  const [investigationId, setInvestigationId] = useState("");

  // Preview Modal State
  const [previewOpen, setPreviewOpen] = useState(false);
  const [selectedReport, setSelectedReport] = useState<ReportRecord | null>(null);
  const [previewContent, setPreviewContent] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  // BSA Section 63 Draft State
  const [certOpen, setCertOpen] = useState(false);
  const [certLoading, setCertLoading] = useState(false);
  const [custodianName, setCustodianName] = useState("");
  const [certExpertName, setCertExpertName] = useState("Lead Forensic Examiner");
  const [deviceParticulars, setDeviceParticulars] = useState("");
  const [certDraft, setCertDraft] = useState<BsaCertificateDraft | null>(null);

  const iframeRef = useRef<HTMLIFrameElement>(null);

  const loadReports = useCallback(async () => {
    if (!currentCase?.caseId) {
      setReports([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await listReports(currentCase.caseId);
      setReports(res.items);
    } catch (err) {
      setError(describeError(err, "Failed to load investigation reports"));
    } finally {
      setLoading(false);
    }
  }, [currentCase?.caseId]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleOpenGenerate = () => {
    setTitle(`${currentCase?.name || currentCase?.caseId || "Case"} Forensic Investigation Report`);
    setGenerateOpen(true);
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentCase?.caseId) return;

    setGenerating(true);
    try {
      const record = await generateReport(currentCase.caseId, {
        format,
        title: title.trim() || undefined,
        examinerName: examinerName.trim() || undefined,
        investigationId: investigationId.trim() || undefined,
      });
      setGenerateOpen(false);
      await loadReports();
      // Auto-preview newly generated report
      handlePreview(record);
    } catch (err) {
      toast.error(describeError(err, "Failed to generate report"));
    } finally {
      setGenerating(false);
    }
  };

  const handlePreview = async (report: ReportRecord) => {
    if (!currentCase?.caseId) return;
    setSelectedReport(report);
    setPreviewOpen(true);
    setPreviewLoading(true);
    try {
      const content = await getReportContent(currentCase.caseId, report.reportId);
      setPreviewContent(content);
    } catch (err) {
      setPreviewContent(`Failed to load report content: ${describeError(err, "Network or server error")}`);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handlePrint = () => {
    if (iframeRef.current && iframeRef.current.contentWindow) {
      iframeRef.current.contentWindow.focus();
      iframeRef.current.contentWindow.print();
    }
  };

  return (
    <>
      <PageHeader
        title="Investigation Reports"
        eyebrow={<CaseScope caseId={currentCase?.caseId} name={currentCase?.name} />}
        description="Structured, verifiable investigation reports with complete evidence provenance, verified claims, and cryptographic reproducibility manifests."
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={loadReports}
              disabled={loading}
              aria-label="Refresh reports list"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setCertDraft(null);
                setCertOpen(true);
              }}
              disabled={!currentCase}
            >
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              BSA Sec. 63 Draft
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={handleOpenGenerate}
              disabled={!currentCase}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Generate Report
            </Button>
          </>
        }
      />

      {!currentCase && !loading ? (
        <EmptyState
          icon={<FileText />}
          title="No case selected"
          description="Select a case to view or generate forensic investigation reports."
        />
      ) : error ? (
        <ErrorState title="Failed to load reports" message={error} onRetry={loadReports} />
      ) : loading && reports.length === 0 ? (
        <div className="space-y-3">
          <CardSkeleton />
          <CardSkeleton />
        </div>
      ) : reports.length === 0 ? (
        <Panel>
          <EmptyState
            bare
            icon={<FileText />}
            title="No reports generated yet"
            description="Generate a structured forensic report from verified case evidence and findings."
            actionLabel="Generate First Report"
            onAction={handleOpenGenerate}
          />
        </Panel>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4">
            {reports.map((rpt) => {
              const ext = rpt.reportPath.split(".").pop()?.toUpperCase() || "HTML";
              return (
                <Card key={rpt.reportId} className="p-4 transition-colors hover:border-border-strong">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-text-primary">
                          {rpt.reportId}
                        </span>
                        <Badge
                          variant={ext === "HTML" ? "accent" : ext === "JSON" ? "info" : "outline"}
                          mono
                        >
                          {ext}
                        </Badge>
                        <Badge variant="verified" mono>
                          <ShieldCheck className="mr-1 h-3 w-3 inline" />
                          VERIFIABLE
                        </Badge>
                      </div>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-2xs text-text-muted">
                        <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                          <Clock className="h-3 w-3" aria-hidden="true" />
                          {rpt.createdAt}
                        </span>
                        {rpt.investigationId && (
                          <span className="inline-flex items-center gap-1 font-mono">
                            <User className="h-3 w-3" aria-hidden="true" />
                            {rpt.investigationId}
                          </span>
                        )}
                        <span className="font-mono break-all">Path: {rpt.reportPath}</span>
                      </div>

                      {/* Cryptographic Hashes */}
                      <div className="mt-2 space-y-1.5 rounded border border-border-subtle bg-surface-subtle p-2.5 font-mono text-2xs text-text-secondary">
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <span className="text-text-muted">CONTENT SHA-256:</span>
                          <HashValue value={rpt.contentHash} label="content SHA-256" truncate={false} className="text-text-primary" />
                        </div>
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <span className="text-text-muted">AUDIT HEAD:</span>
                          <HashValue value={rpt.auditHeadHash} label="audit head SHA-256" truncate={false} />
                        </div>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2 pt-2 sm:pt-0">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => handlePreview(rpt)}
                      >
                        <Eye className="h-3.5 w-3.5" />
                        Preview
                      </Button>
                      <a
                        href={currentCase ? getReportDownloadUrl(currentCase.caseId, rpt.reportId) : "#"}
                        download
                        className="inline-flex items-center justify-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 font-mono text-xs font-medium text-text-primary hover:bg-surface-subtle"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Download
                      </a>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      )}

      {/* Generate Report Dialog */}
      <Dialog
        open={generateOpen}
        onClose={() => setGenerateOpen(false)}
        title="Generate Investigation Report"
        description="Compile an immutable, structured forensic report containing evidence inventory, chronological reconstruction, verified findings, legal mapping, and reproducibility manifest."
        footer={
          <div className="flex justify-end gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setGenerateOpen(false)}
              disabled={generating}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={handleGenerate}
              disabled={generating}
            >
              {generating ? "Compiling..." : "Generate & Persist"}
            </Button>
          </div>
        }
      >
        <form onSubmit={handleGenerate} className="space-y-4">
          <Field label="Export Format" htmlFor="rpt-format">
            <Select
              id="rpt-format"
              value={format}
              onChange={(e) => setFormat(e.target.value as ReportFormat)}
            >
              <option value="HTML">HTML (Interactive &amp; Print / Save to PDF)</option>
              <option value="MARKDOWN">Markdown (GitHub-flavored MD for VCS)</option>
              <option value="JSON">JSON (Machine-readable Structured Manifest)</option>
            </Select>
          </Field>

          <Field label="Report Title" htmlFor="rpt-title">
            <Input
              id="rpt-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. CASE-DEMO Forensic Investigation Report"
            />
          </Field>

          <Field label="Examiner Name / Principal" htmlFor="rpt-examiner">
            <Input
              id="rpt-examiner"
              value={examinerName}
              onChange={(e) => setExaminerName(e.target.value)}
              placeholder="e.g. Lead Digital Forensics Analyst"
            />
          </Field>

          <Field label="Investigation ID (Optional)" htmlFor="rpt-inv-id">
            <Input
              id="rpt-inv-id"
              value={investigationId}
              onChange={(e) => setInvestigationId(e.target.value)}
              placeholder="e.g. INV-2026-001"
            />
          </Field>
        </form>
      </Dialog>

      {/* Preview Dialog */}
      <Dialog
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        size="xl"
        title={
          selectedReport
            ? `Report Preview: ${selectedReport.reportId}`
            : "Report Preview"
        }
        description={
          selectedReport
            ? `Format: ${selectedReport.reportPath.split(".").pop()?.toUpperCase()} · Generated: ${selectedReport.createdAt}`
            : undefined
        }
        headerActions={
          selectedReport && selectedReport.reportPath.endsWith(".html") ? (
            <Button variant="outline" size="sm" onClick={handlePrint}>
              <Printer className="h-3.5 w-3.5" />
              Print / Save to PDF
            </Button>
          ) : undefined
        }
        footer={
          <div className="flex items-center justify-between w-full">
            <div className="font-mono text-2xs text-text-muted">
              SHA-256: {selectedReport?.contentHash}
            </div>
            <div className="flex gap-2">
              {currentCase && selectedReport && (
                <a
                  href={getReportDownloadUrl(currentCase.caseId, selectedReport.reportId)}
                  download
                  className="inline-flex items-center justify-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 font-mono text-xs font-medium text-text-primary hover:bg-surface-subtle"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download File
                </a>
              )}
              <Button variant="secondary" size="sm" onClick={() => setPreviewOpen(false)}>
                Close
              </Button>
            </div>
          </div>
        }
      >
        {previewLoading ? (
          <div className="py-12 text-center text-text-muted">Loading report preview...</div>
        ) : selectedReport?.reportPath.endsWith(".html") ? (
          <iframe
            ref={iframeRef}
            srcDoc={previewContent || ""}
            title="Report HTML Preview"
            className="h-[650px] w-full rounded border border-border-subtle bg-white"
            sandbox="allow-same-origin allow-modals"
          />
        ) : (
          <pre className="max-h-[600px] overflow-auto rounded bg-surface-subtle p-4 font-mono text-xs leading-relaxed text-text-primary border border-border-subtle whitespace-pre-wrap">
            {previewContent}
          </pre>
        )}
      </Dialog>

      {/* BSA Section 63 Certificate Draft Dialog */}
      <Dialog
        open={certOpen}
        onClose={() => setCertOpen(false)}
        title="BSA Section 63 Certificate Draft (FR-37)"
        description="Generates a watermarked DRAFT Schedule template grounded in case evidence SHA-256 hashes."
        size="xl"
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCertOpen(false)}>
              Close
            </Button>
            {certDraft && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  const blob = new Blob([certDraft.markdown], { type: "text/markdown;charset=utf-8" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `${certDraft.caseId}_bsa_sec63_draft.md`;
                  a.click();
                  URL.revokeObjectURL(url);
                }}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Download Draft (.md)
              </Button>
            )}
            <Button
              type="submit"
              form="bsa-cert-form"
              variant="primary"
              size="sm"
              loading={certLoading}
            >
              {certDraft ? "Regenerate Draft" : "Generate Draft"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Notice tone="warning" title="DRAFT TEMPLATE ONLY — NOT AN EXECUTED ADMISSIBILITY CERTIFICATE">
            <p className="text-xs">
              This draft is generated from persisted case evidence metadata and SHA-256 digests. It does not establish court admissibility and requires independent custodian verification and physical/digital signature under Bharatiya Sakshya Adhiniyam, 2023 Section 63(4).
            </p>
          </Notice>

          <form
            id="bsa-cert-form"
            className="grid gap-3 sm:grid-cols-3"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!currentCase?.caseId) return;
              setCertLoading(true);
              try {
                const res = await generateCertificateDraft(currentCase.caseId, {
                  custodianName,
                  expertName: certExpertName,
                  deviceParticulars,
                });
                setCertDraft(res);
                toast.success("BSA Section 63 draft certificate generated");
              } catch (err) {
                toast.error(describeError(err, "Failed to generate BSA Section 63 draft"));
              } finally {
                setCertLoading(false);
              }
            }}
          >
            <Field label="Custodian / Person in charge" htmlFor="bsa-custodian">
              <Input
                id="bsa-custodian"
                value={custodianName}
                onChange={(e) => setCustodianName(e.target.value)}
                placeholder="Name & designation (optional)"
              />
            </Field>
            <Field label="Expert / Examiner" htmlFor="bsa-expert">
              <Input
                id="bsa-expert"
                value={certExpertName}
                onChange={(e) => setCertExpertName(e.target.value)}
                placeholder="Examiner name & designation"
              />
            </Field>
            <Field label="Device particulars" htmlFor="bsa-device">
              <Input
                id="bsa-device"
                value={deviceParticulars}
                onChange={(e) => setDeviceParticulars(e.target.value)}
                placeholder="Host / OS / storage particulars"
              />
            </Field>
          </form>

          {certDraft && (
            <div className="space-y-3">
              <div className="rounded border border-status-warning/40 bg-status-warning/10 px-3 py-2 font-mono text-2xs font-semibold text-status-warning">
                {certDraft.watermark}
              </div>
              <div className="flex flex-wrap items-center gap-3 text-2xs text-text-muted font-mono">
                <span>Case: {certDraft.caseId}</span>
                <span>Evidence items: {certDraft.artifacts.length}</span>
                <span>Integrity disclosures: {certDraft.integrityDisclosures.length}</span>
                <span>Draft SHA-256: {certDraft.draftSha256.slice(0, 16)}…</span>
              </div>
              <pre className="max-h-[380px] overflow-auto rounded border border-border-subtle bg-surface-subtle p-4 font-mono text-xs leading-relaxed text-text-primary whitespace-pre-wrap">
                {certDraft.markdown}
              </pre>
            </div>
          )}
        </div>
      </Dialog>
    </>
  );
}
