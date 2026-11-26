import { useCallback, useEffect, useState } from "react";
import { ShieldCheck, Hash, Link as LinkIcon, History, RefreshCw, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { HashValue, StatTile } from "@/components/ui/DataDisplay";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/Table";
import { TableSkeleton, CardSkeleton } from "@/components/ui/Skeleton";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { Notice } from "@/components/common/Notice";
import { useCase } from "@/context/CaseContext";
import { getAuditRecords, verifyAuditChain } from "@/services/audit";
import { isApiMode } from "@/services/apiClient";
import type { AuditChainVerification, AuditRecord } from "@/types/audit";
import { formatHash, formatDateTime, describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

export function AuditPage() {
  const { currentCase } = useCase();
  const caseId = currentCase?.caseId;

  const [records, setRecords] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState<boolean>(false);
  const [verification, setVerification] = useState<AuditChainVerification | null>(null);

  const loadAudit = useCallback(async () => {
    if (!caseId) {
      setRecords([]);
      setVerification(null);
      setLoading(false);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await getAuditRecords(caseId);
      setRecords(res.items);
      setVerification(null);
    } catch (err) {
      setError(describeError(err, "Failed to load audit records"));
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    void loadAudit();
  }, [loadAudit]);

  const handleVerify = async () => {
    if (!caseId) return;
    setVerifying(true);
    try {
      const res = await verifyAuditChain(caseId);
      setVerification(res);
      if (res.valid) {
        toast.success(`Audit chain verified (${res.recordCount} records intact)`);
      } else {
        toast.error(`Audit chain integrity failed (${res.anomalies.length} anomalies detected)`);
      }
    } catch (err) {
      toast.error(describeError(err, "Failed to verify audit hash chain"));
    } finally {
      setVerifying(false);
    }
  };

  const genesisHash = records.length > 0 ? records[0].recordHash : null;
  const headHash = verification?.headHash ?? (records.length > 0 ? records[records.length - 1].recordHash : null);
  const latestTime = records.length > 0 ? records[records.length - 1].createdAt : null;

  return (
    <>
      <PageHeader
        title="Audit Ledger"
        eyebrow={<CaseScope caseId={currentCase?.caseId} name={currentCase?.name} />}
        description="Append-only SHA-256 hash-chained ledger recording material case operations. Verifying the chain recomputes every link from genesis to head."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void loadAudit()}
              disabled={loading || !caseId}
              aria-label="Refresh audit records"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleVerify()}
              loading={verifying}
              disabled={!caseId || loading || !isApiMode}
            >
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Verify hash chain
            </Button>
          </div>
        }
      />

      {!caseId && !loading ? (
        <EmptyState
          icon={<History />}
          title="No case selected"
          description="Select a case to inspect its hash-chained audit ledger and verify chain integrity."
        />
      ) : error ? (
        <ErrorState title="Failed to load audit ledger" message={error} onRetry={loadAudit} />
      ) : (
        <div className="space-y-5">
          {verification && (
            <Notice
              tone={verification.valid ? "info" : "danger"}
              icon={verification.valid ? <ShieldCheck className="h-4 w-4 text-status-success" /> : undefined}
              title={
                verification.valid
                  ? `Hash chain intact (${verification.recordCount} records verified)`
                  : `Tamper or discontinuity detected (${verification.anomalies.length} anomalies)`
              }
            >
              {verification.valid ? (
                <span className="font-mono text-xs">Head digest: {verification.headHash}</span>
              ) : (
                <ul className="mt-1 space-y-1 font-mono text-2xs">
                  {verification.anomalies.map((a, idx) => (
                    <li key={idx} className="flex items-center gap-1.5">
                      <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                      <span>
                        Seq {a.sequenceNo ?? "?"} ({a.auditId ?? "unknown"}): {a.issue}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Notice>
          )}

          {loading ? (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <CardSkeleton lines={1} />
              <CardSkeleton lines={1} />
              <CardSkeleton lines={1} />
              <CardSkeleton lines={1} />
            </div>
          ) : (
            <section aria-label="Audit chain summary" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatTile label="Records" value={records.length} icon={<History />} />
              <StatTile
                label="First record digest"
                value={<span className="text-sm">{genesisHash ? formatHash(genesisHash, 6, 6) : "—"}</span>}
                icon={<Hash />}
              />
              <StatTile
                label="Head digest"
                value={<span className="text-sm">{headHash ? formatHash(headHash, 6, 6) : "—"}</span>}
                icon={<LinkIcon />}
              />
              <StatTile
                label="Chain status"
                tone={verification ? (verification.valid ? "success" : "danger") : "default"}
                value={
                  <span className="text-sm">
                    {verification ? (verification.valid ? "Valid" : "Tampered") : "Not verified"}
                  </span>
                }
                hint={latestTime ? `Latest: ${formatDateTime(latestTime).slice(0, 10)}` : undefined}
              />
            </section>
          )}

          <Panel
            title="Chain records"
            description="Sequential SHA-256 hash-linked entries in audit_records."
            actions={
              verification && (
                <Badge variant={verification.valid ? "verified" : "danger"}>
                  {verification.valid ? "Chain verified" : "Anomaly detected"}
                </Badge>
              )
            }
            flush
          >
            {loading ? (
              <TableSkeleton rows={5} columns={8} label="Loading audit records" />
            ) : records.length === 0 ? (
              <EmptyState
                bare
                icon={<History />}
                title="No audit records yet"
                description={`No audit events have been recorded for ${caseId} yet.`}
              />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[60px] text-right">Seq</TableHead>
                    <TableHead className="w-[170px]">Timestamp (UTC)</TableHead>
                    <TableHead className="w-[160px]">Event</TableHead>
                    <TableHead className="w-[120px]">Actor</TableHead>
                    <TableHead className="w-[170px]">Object</TableHead>
                    <TableHead className="w-[170px]">Record hash</TableHead>
                    <TableHead className="w-[150px]">Previous hash</TableHead>
                    <TableHead>Metadata</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {records.map((rec) => {
                    const metaText =
                      rec.metadataJson ?? (rec.metadata ? JSON.stringify(rec.metadata) : "{}");
                    const isGenesis = !rec.prevHash || rec.prevHash === "0".repeat(64);
                    return (
                      <TableRow key={rec.auditId}>
                        <TableCell className="text-right font-mono text-xs tabular-nums">
                          {rec.sequenceNo}
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-2xs tabular-nums text-text-muted">
                          {formatDateTime(rec.createdAt)}
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline" mono>
                            {rec.eventType}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-xs text-text-secondary">{rec.actorId}</TableCell>
                        <TableCell className="font-mono text-xs">
                          {rec.objectType && <span className="text-2xs text-text-muted">{rec.objectType} </span>}
                          {rec.objectId ?? "—"}
                        </TableCell>
                        <TableCell>
                          <HashValue value={rec.recordHash} label="record hash" leading={6} trailing={6} />
                        </TableCell>
                        <TableCell className="font-mono text-2xs text-text-muted">
                          {isGenesis ? (
                            <span className="italic">genesis</span>
                          ) : (
                            <span title={rec.prevHash ?? ""}>{formatHash(rec.prevHash ?? "", 6, 6)}</span>
                          )}
                        </TableCell>
                        <TableCell className="max-w-xs truncate font-mono text-2xs text-text-secondary">
                          <span title={metaText}>{metaText}</span>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
