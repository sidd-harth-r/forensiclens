import { useState } from "react";
import { ShieldCheck, Cpu, ScanSearch, Scale, Lock } from "lucide-react";
import { cn } from "@/lib/utils";

type NodeId = "evidence" | "retrieval" | "privacy" | "verifier";

const NODE_TELEMETRY: Record<NodeId, { tag: string; line: string }> = {
  evidence: {
    tag: "[INGEST] SHA-256 + byte offsets persisted",
    line: "> EV_DEMO_AUTH_LOG parsed 6/6 OpenSSH records (100% coverage)",
  },
  retrieval: {
    tag: "[RETRIEVE] FTS5 + BGE-small + RRF k=60",
    line: "> Hybrid query matched 6 candidates; reranked via bge-reranker-base",
  },
  privacy: {
    tag: "[PRIVACY] L2 SHA-256-CTR + HMAC-SHA256",
    line: "> Masked PII tokens prior to Qwen2.5-1.5B GGUF local inference",
  },
  verifier: {
    tag: "[VERIFY] PRAGMA query_only = ON",
    line: "> RULE_AUTH_FAILURE_V1 matched RAW_EV_DEMO_1 (203.0.113.45:54321)",
  },
};

/**
 * Interactive forensic intelligence visualization for the hero viewport.
 * Displays clearly labeled synthetic metadata transforming into verified intelligence.
 */
export function HeroVisualization() {
  const [activeNode, setActiveNode] = useState<NodeId>("verifier");
  const telemetry = NODE_TELEMETRY[activeNode];

  return (
    <div
      className="relative overflow-hidden rounded-lg border border-border bg-surface/95 p-4 shadow-overlay sm:p-5"
      aria-label="Illustrative forensic pipeline visualization"
    >
      {/* Subtle scanning beam */}
      <div
        className="fl-scan-beam pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-transparent via-accent/10 to-transparent"
        aria-hidden="true"
      />

      {/* Top status bar */}
      <div className="mb-4 flex items-center justify-between border-b border-border-subtle pb-3 text-2xs">
        <span className="font-mono text-text-muted">
          SYNTHETIC PREVIEW · CASE-DEMO-01
        </span>
        <span className="inline-flex items-center gap-1.5 rounded border border-status-success/30 bg-status-success-bg px-2 py-0.5 font-mono text-status-success">
          <ShieldCheck className="h-3 w-3" aria-hidden="true" />
          SHA-256 VERIFIED
        </span>
      </div>

      {/* Connected node graph (SVG + interactive nodes) */}
      <div className="relative grid min-w-0 gap-3 sm:grid-cols-2">
        <svg
          viewBox="0 0 400 180"
          className="pointer-events-none absolute inset-0 hidden h-full w-full sm:block"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M195 45 L110 95"
            stroke={activeNode === "retrieval" || activeNode === "evidence" ? "rgb(34 211 238 / 0.85)" : "rgb(34 211 238 / 0.35)"}
            strokeWidth={activeNode === "retrieval" || activeNode === "evidence" ? "2" : "1.5"}
            className="fl-dash-flow transition-all duration-300"
          />
          <path
            d="M205 45 L290 95"
            stroke={activeNode === "privacy" || activeNode === "evidence" ? "rgb(56 189 248 / 0.85)" : "rgb(56 189 248 / 0.35)"}
            strokeWidth={activeNode === "privacy" || activeNode === "evidence" ? "2" : "1.5"}
            className="fl-dash-flow transition-all duration-300"
          />
          <path
            d="M110 115 L195 155"
            stroke={activeNode === "verifier" || activeNode === "retrieval" ? "rgb(167 139 250 / 0.85)" : "rgb(167 139 250 / 0.35)"}
            strokeWidth={activeNode === "verifier" || activeNode === "retrieval" ? "2" : "1.5"}
            className="fl-dash-flow transition-all duration-300"
          />
          <path
            d="M290 115 L205 155"
            stroke={activeNode === "verifier" || activeNode === "privacy" ? "rgb(52 211 153 / 0.85)" : "rgb(52 211 153 / 0.35)"}
            strokeWidth={activeNode === "verifier" || activeNode === "privacy" ? "2" : "1.5"}
            className="fl-dash-flow transition-all duration-300"
          />
        </svg>

        {/* Central Evidence Node */}
        <button
          type="button"
          onClick={() => setActiveNode("evidence")}
          onMouseEnter={() => setActiveNode("evidence")}
          className={cn(
            "fl-spring relative z-10 min-w-0 rounded border p-3 text-left transition-all duration-200 sm:col-span-2",
            activeNode === "evidence"
              ? "border-accent bg-surface-subtle shadow-sm"
              : "border-accent/35 bg-surface-subtle/80 hover:border-accent/70"
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-xs font-semibold text-text-primary">
              EV_DEMO_AUTH_LOG
            </span>
            <span className="font-mono text-2xs text-accent-text">OPENSSH · 6 EVENTS</span>
          </div>
          <p className="mt-1 truncate font-mono text-2xs text-text-muted">
            sha256:54fa971324529db7cadff6178a9b74c4b5dd25f2741f83a7ef8c8b7990195748
          </p>
        </button>

        {/* Retrieval Node */}
        <button
          type="button"
          onClick={() => setActiveNode("retrieval")}
          onMouseEnter={() => setActiveNode("retrieval")}
          className={cn(
            "fl-spring relative z-10 rounded border p-3 text-left transition-all duration-200",
            activeNode === "retrieval"
              ? " -translate-y-0.5 border-accent bg-surface-subtle"
              : "border-border bg-surface-subtle/80 hover:border-border-strong"
          )}
        >
          <div className="flex items-center gap-1.5 text-xs font-medium text-text-primary">
            <ScanSearch className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Hybrid Retrieval
          </div>
          <p className="mt-1 font-mono text-2xs text-text-muted">
            FTS5 + BGE-small · RRF k=60
          </p>
        </button>

        {/* Privacy & Local LLM Node */}
        <button
          type="button"
          onClick={() => setActiveNode("privacy")}
          onMouseEnter={() => setActiveNode("privacy")}
          className={cn(
            "fl-spring relative z-10 rounded border p-3 text-left transition-all duration-200",
            activeNode === "privacy"
              ? "-translate-y-0.5 border-status-human/60 bg-surface-subtle"
              : "border-border bg-surface-subtle/80 hover:border-border-strong"
          )}
        >
          <div className="flex items-center gap-1.5 text-xs font-medium text-text-primary">
            <Lock className="h-3.5 w-3.5 text-status-human" aria-hidden="true" />
            Privacy &amp; Local LLM
          </div>
          <p className="mt-1 font-mono text-2xs text-text-muted">
            L2 Masked · Qwen2.5-1.5B GGUF
          </p>
        </button>

        {/* Deterministic Verification & Legal Node */}
        <button
          type="button"
          onClick={() => setActiveNode("verifier")}
          onMouseEnter={() => setActiveNode("verifier")}
          className={cn(
            "fl-spring relative z-10 flex flex-wrap items-center justify-between gap-2 rounded border p-3 text-left transition-all duration-200 sm:col-span-2",
            activeNode === "verifier"
              ? "border-status-success/60 bg-surface-subtle"
              : "border-border bg-surface-subtle/80 hover:border-border-strong"
          )}
        >
          <div className="flex items-center gap-2">
            <Cpu className="h-3.5 w-3.5 text-status-success" aria-hidden="true" />
            <span className="text-xs font-medium text-text-primary">
              Deterministic Rule Verifier
            </span>
          </div>
          <div className="flex items-center gap-2 font-mono text-2xs">
            <span className="rounded bg-status-success-bg px-1.5 py-0.5 text-status-success">
              SUPPORTED: 1
            </span>
            <span className="inline-flex items-center gap-1 rounded bg-surface-muted px-1.5 py-0.5 text-text-secondary">
              <Scale className="h-3 w-3 text-status-info" aria-hidden="true" />
              IT Act s.66 · BSA s.63
            </span>
          </div>
        </button>
      </div>

      {/* Terminal-like activity strip */}
      <div
        key={activeNode}
        className="fl-tab-panel mt-4 rounded border border-border-subtle bg-code-bg px-3 py-2 font-mono text-2xs text-code-text"
      >
        <div className="flex items-center justify-between gap-2 text-text-muted">
          <span className="truncate">{telemetry.tag}</span>
          <span className="shrink-0">OFFLINE MODE</span>
        </div>
        <div className="mt-0.5 truncate text-accent-text">{telemetry.line}</div>
      </div>
    </div>
  );
}
