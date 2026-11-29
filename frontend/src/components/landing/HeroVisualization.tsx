import { ShieldCheck, Cpu, ScanSearch, Scale, Lock } from "lucide-react";

/**
 * Animated forensic intelligence visualization for the hero viewport.
 * Displays clearly labeled synthetic metadata transforming into verified intelligence.
 */
export function HeroVisualization() {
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

      {/* Connected node graph (SVG + structured nodes) */}
      <div className="relative grid min-w-0 gap-3 sm:grid-cols-2">
        {/* SVG connecting lines on sm+ */}
        <svg
          viewBox="0 0 400 180"
          className="pointer-events-none absolute inset-0 hidden h-full w-full sm:block"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M195 45 L110 95"
            stroke="rgb(34 211 238 / 0.45)"
            strokeWidth="1.5"
            className="fl-dash-flow"
          />
          <path
            d="M205 45 L290 95"
            stroke="rgb(56 189 248 / 0.45)"
            strokeWidth="1.5"
            className="fl-dash-flow"
          />
          <path
            d="M110 115 L195 155"
            stroke="rgb(167 139 250 / 0.45)"
            strokeWidth="1.5"
            className="fl-dash-flow"
          />
          <path
            d="M290 115 L205 155"
            stroke="rgb(52 211 153 / 0.45)"
            strokeWidth="1.5"
            className="fl-dash-flow"
          />
        </svg>

        {/* Central Evidence Node */}
        <div className="relative z-10 min-w-0 rounded border border-accent/40 bg-surface-subtle p-3 sm:col-span-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-xs font-semibold text-text-primary">
              EV_DEMO_AUTH_LOG
            </span>
            <span className="font-mono text-2xs text-accent-text">OPENSSH · 6 EVENTS</span>
          </div>
          <p className="mt-1 truncate font-mono text-2xs text-text-muted">
            sha256:54fa971324529db7cadff6178a9b74c4b5dd25f2741f83a7ef8c8b7990195748
          </p>
        </div>

        {/* Retrieval & Privacy Node */}
        <div className="relative z-10 rounded border border-border bg-surface-subtle p-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-text-primary">
            <ScanSearch className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Hybrid Retrieval
          </div>
          <p className="mt-1 font-mono text-2xs text-text-muted">
            FTS5 + BGE-small · RRF k=60
          </p>
        </div>

        {/* Local LLM & Privacy Gate Node */}
        <div className="relative z-10 rounded border border-border bg-surface-subtle p-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-text-primary">
            <Lock className="h-3.5 w-3.5 text-status-human" aria-hidden="true" />
            Privacy & Local LLM
          </div>
          <p className="mt-1 font-mono text-2xs text-text-muted">
            L2 Masked · Qwen2.5-1.5B GGUF
          </p>
        </div>

        {/* Deterministic Verification & Legal Node */}
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface-subtle p-3 sm:col-span-2">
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
        </div>
      </div>

      {/* Terminal-like activity strip */}
      <div className="mt-4 rounded border border-border-subtle bg-code-bg px-3 py-2 font-mono text-2xs text-code-text">
        <div className="flex items-center justify-between text-text-muted">
          <span>[VERIFY] PRAGMA query_only = ON</span>
          <span>OFFLINE MODE</span>
        </div>
        <div className="mt-0.5 truncate text-accent-text">
          &gt; RULE_AUTH_FAILURE_V1 matched RAW_EV_DEMO_1 (203.0.113.45:54321)
        </div>
      </div>
    </div>
  );
}
