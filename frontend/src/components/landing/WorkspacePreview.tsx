import { useState } from "react";
import { ShieldCheck, Clock, Scale, CheckCircle2, HelpCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";

type PreviewTab = "evidence" | "timeline" | "verification";

const PREVIEW_TABS: Array<{ id: PreviewTab; label: string }> = [
  { id: "evidence", label: "Evidence & Integrity" },
  { id: "timeline", label: "Timeline & Retrieval" },
  { id: "verification", label: "Claims & Legal" },
];

export function WorkspacePreview() {
  const [tab, setTab] = useState<PreviewTab>("evidence");
  const activeIdx = PREVIEW_TABS.findIndex((t) => t.id === tab);

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface shadow-overlay">
      {/* Window chrome */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface-subtle px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-semibold text-text-primary">
            ForensicLens Workspace
          </span>
          <Badge variant="outline" mono>
            ILLUSTRATIVE PREVIEW · SYNTHETIC DATA
          </Badge>
        </div>

        {/* Watermelon-style sliding pill segmented tabs */}
        <div
          className="relative grid grid-cols-3 rounded-md border border-border bg-background/80 p-0.5"
          role="tablist"
          aria-label="Workspace preview tabs"
        >
          <span
            aria-hidden="true"
            className="fl-spring pointer-events-none absolute inset-y-0.5 left-0.5 w-[calc((100%-4px)/3)] rounded bg-accent-solid transition-transform duration-300"
            style={{ transform: `translateX(${activeIdx * 100}%)` }}
          />
          {PREVIEW_TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => setTab(item.id)}
              className={cn(
                "relative z-10 whitespace-nowrap rounded px-2.5 py-1 text-center text-xs font-medium transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                tab === item.id
                  ? "text-accent-on"
                  : "text-text-secondary hover:text-text-primary"
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {/* Preview body */}
      <div key={tab} className="fl-tab-panel p-4 sm:p-6">
        {tab === "evidence" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-border-subtle bg-surface-subtle p-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-text-primary">
                    demo_auth.log
                  </span>
                  <Badge variant="outline" mono>OPENSSH</Badge>
                  <Badge variant="verified">PARSED · 6/6</Badge>
                </div>
                <p className="mt-1 font-mono text-2xs text-text-muted break-all">
                  Expected SHA-256: 54fa971324529db7cadff6178a9b74c4b5dd25f2741f83a7ef8c8b7990195748
                </p>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded border border-status-success/30 bg-status-success-bg px-2.5 py-1 font-mono text-2xs text-status-success">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                Live Digest Match
              </span>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded border border-border-subtle p-3">
                <div className="label-caps">Case Isolation</div>
                <div className="mt-1 font-mono text-sm font-semibold text-text-primary">CASE-DEMO</div>
                <p className="mt-0.5 text-2xs text-text-muted">Dedicated SQLite + FTS5 &amp; vault</p>
              </div>
              <div className="rounded border border-border-subtle p-3">
                <div className="label-caps">Byte Provenance</div>
                <div className="mt-1 font-mono text-sm font-semibold text-text-primary">Lines 1–6</div>
                <p className="mt-0.5 text-2xs text-text-muted">Exact byte offsets persisted</p>
              </div>
              <div className="rounded border border-border-subtle p-3">
                <div className="label-caps">Audit Ledger</div>
                <div className="mt-1 font-mono text-sm font-semibold text-status-success">Chain Valid</div>
                <p className="mt-0.5 text-2xs text-text-muted">SHA-256 hash-chained events</p>
              </div>
            </div>
          </div>
        )}

        {tab === "timeline" && (
          <div className="space-y-2.5 font-mono text-xs">
            {[
              {
                ts: "Nov 29 10:15:01",
                type: "AUTH_FAILURE",
                detail: "Failed password for invalid user admin from 203.0.113.45 port 54321",
                tone: "text-status-warning",
              },
              {
                ts: "Nov 29 10:15:12",
                type: "AUTH_SUCCESS",
                detail: "Accepted publickey for alice from 10.0.0.15 port 55110",
                tone: "text-status-success",
              },
              {
                ts: "Nov 29 10:16:00",
                type: "PROCESS_EXECUTION",
                detail: "sudo: alice : USER=root ; COMMAND=/bin/cat /etc/shadow",
                tone: "text-status-info",
              },
            ].map((row, idx) => (
              <div
                key={idx}
                className="flex flex-col gap-1 rounded border border-border-subtle bg-surface-subtle px-3 py-2 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-center gap-2">
                  <Clock className="h-3.5 w-3.5 shrink-0 text-text-muted" aria-hidden="true" />
                  <span className="text-text-muted">{row.ts}</span>
                  <span className={cn("font-semibold", row.tone)}>{row.type}</span>
                </div>
                <span className="truncate text-2xs text-text-secondary">{row.detail}</span>
              </div>
            ))}
          </div>
        )}

        {tab === "verification" && (
          <div className="space-y-3">
            <div className="rounded border border-border-subtle bg-surface-subtle p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-text-primary">
                  &ldquo;Failed password for invalid user admin from 203.0.113.45&rdquo;
                </span>
                <span className="inline-flex items-center gap-1 rounded bg-status-success-bg px-2 py-0.5 font-mono text-2xs text-status-success">
                  <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                  SUPPORTED (RULE_AUTH_FAILURE_V1)
                </span>
              </div>
              <p className="mt-1 font-mono text-2xs text-text-muted">
                Citation: RAW_EV_DEMO_1 · Matched 1 normalized AUTH_FAILURE row via read-only SQLite
              </p>
            </div>

            <div className="rounded border border-border-subtle bg-surface-subtle p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-text-primary">
                  &ldquo;Session opened for user alice&rdquo; (mismatched sudo citation)
                </span>
                <span className="inline-flex items-center gap-1 rounded bg-surface-muted px-2 py-0.5 font-mono text-2xs text-text-secondary">
                  <HelpCircle className="h-3 w-3" aria-hidden="true" />
                  UNVERIFIED (No session-open marker)
                </span>
              </div>
              <p className="mt-1 flex items-center gap-1.5 font-mono text-2xs text-text-muted">
                <Scale className="h-3 w-3 text-status-info" aria-hidden="true" />
                Statutory Context: IT Act s.66 · BSA s.63 Certificate Draft (Watermark: DRAFT)
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
