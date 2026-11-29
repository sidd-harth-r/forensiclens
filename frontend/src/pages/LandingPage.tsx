import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  ChevronDown,
  Cpu,
  FileText,
  GanttChart,
  HardDrive,
  History,
  KeyRound,
  Lock,
  Network,
  Scale,
  ScanSearch,
  ShieldCheck,
} from "lucide-react";
import { BrandMark } from "@/components/layout/BrandMark";
import { HeroVisualization } from "@/components/landing/HeroVisualization";
import { WorkspacePreview } from "@/components/landing/WorkspacePreview";

const TRUST_STRIP = [
  "Local AI-assisted investigation",
  "Evidence integrity verification",
  "Hybrid evidence retrieval",
  "Privacy-preserving workflows",
  "Indian legal provision mapping",
];

const WORKFLOW_STAGES = [
  {
    step: "01",
    title: "Ingest Evidence",
    detail: "Upload logs into case-isolated, content-addressed storage with byte-offset provenance.",
    icon: HardDrive,
  },
  {
    step: "02",
    title: "Verify Integrity",
    detail: "Compute SHA-256 digests on arrival and trigger live re-verification recorded to the audit chain.",
    icon: ShieldCheck,
  },
  {
    step: "03",
    title: "Investigate & Retrieve",
    detail: "Combine SQLite FTS5, BGE dense vectors, RRF fusion, and local Qwen2.5-1.5B claim extraction.",
    icon: ScanSearch,
  },
  {
    step: "04",
    title: "Correlate Findings",
    detail: "Verify claims with read-only SQLite rules and inspect timelines, sessions, ATT&CK, and legal mappings.",
    icon: Network,
  },
  {
    step: "05",
    title: "Generate Reports",
    detail: "Export verifiable HTML, Markdown, and JSON reports plus watermarked BSA Section 63 draft templates.",
    icon: FileText,
  },
];

const CAPABILITIES = [
  {
    icon: HardDrive,
    title: "Evidence Management & Integrity",
    description:
      "Immutable per-case artifact storage with SHA-256 hashing, byte-offset tracking, and on-demand cryptographic re-verification.",
  },
  {
    icon: ScanSearch,
    title: "Hybrid Retrieval & Reranking",
    description:
      "Fuses SQLite FTS5 lexical search and ChromaDB dense vectors via Reciprocal Rank Fusion (k=60) with cross-encoder reranking.",
  },
  {
    icon: Cpu,
    title: "Local AI & Deterministic Verification",
    description:
      "Runs quantized Qwen2.5-1.5B GGUF locally while read-only SQLite rules independently evaluate every claim without trusting LLM confidence.",
  },
  {
    icon: GanttChart,
    title: "Timeline, Sessions & Intelligence",
    description:
      "Reconstructs chronological event timelines, user/IP sessions, cross-source entity correlations, temporal patterns, and MITRE ATT&CK mappings.",
  },
  {
    icon: Lock,
    title: "Privacy Gateway & Audit Ledger",
    description:
      "Applies L0–L3 case-scoped redaction, credential-verified token re-identification, and SHA-256 hash-chained audit verification.",
  },
  {
    icon: Scale,
    title: "Indian Legal Provision Mapping",
    description:
      "Searches curated BNS, BSA, and IT Act provisions, checks statutory temporal applicability, and generates BSA Section 63 draft templates.",
  },
];

const PRIVACY_CONTROLS = [
  {
    icon: HardDrive,
    title: "Case-Scoped SQLite + FTS5 Isolation",
    detail:
      "Each case maintains its own directory, SQLite database, ChromaDB index, and privacy vault under identifier validation.",
  },
  {
    icon: Lock,
    title: "L0–L3 Pseudonymization Vault",
    detail:
      "Masks emails, secrets, usernames, and IPs prior to LLM prompting using a case-scoped SHA-256-CTR + HMAC-SHA256 token vault.",
  },
  {
    icon: KeyRound,
    title: "Credential-Verified Re-identification",
    detail:
      "Vault token restoration requires server-configured examiner credentials (X-Examiner-Token) and allowlist authorization, logged to the audit ledger.",
  },
  {
    icon: History,
    title: "Prompt Isolation & Read-Only Rules",
    detail:
      "Untrusted log snippets are XML/CDATA-isolated before inference; claim verification executes strictly over PRAGMA query_only = ON connections.",
  },
];

function handleSpotlightMove(e: MouseEvent<HTMLElement>) {
  const rect = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--mx", `${e.clientX - rect.left}px`);
  e.currentTarget.style.setProperty("--my", `${e.clientY - rect.top}px`);
}

export function LandingPage() {
  const rootRef = useRef<HTMLDivElement>(null);
  const [activeStage, setActiveStage] = useState(0);
  const [workflowPaused, setWorkflowPaused] = useState(false);

  useEffect(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || workflowPaused) return;
    const timer = window.setInterval(() => {
      setActiveStage((prev) => (prev + 1) % WORKFLOW_STAGES.length);
    }, 3200);
    return () => window.clearInterval(timer);
  }, [workflowPaused]);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const targets = root.querySelectorAll<HTMLElement>(".fl-reveal");
    if (!("IntersectionObserver" in window)) {
      targets.forEach((el) => el.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -30px 0px" }
    );

    targets.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={rootRef} className="min-h-screen bg-background text-text-primary">
      {/* Minimal sticky header */}
      <header className="sticky top-0 z-30 border-b border-border/80 bg-background/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <Link
            to="/"
            className="flex items-center gap-2.5 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <BrandMark />
            <span className="text-sm font-semibold tracking-tight text-text-primary">
              ForensicLens
            </span>
          </Link>

          <nav aria-label="Landing navigation" className="hidden items-center gap-6 text-xs font-medium text-text-secondary md:flex">
            <a href="#workflow" className="transition-colors hover:text-text-primary">
              Workflow
            </a>
            <a href="#capabilities" className="transition-colors hover:text-text-primary">
              Capabilities
            </a>
            <a href="#privacy" className="transition-colors hover:text-text-primary">
              Privacy
            </a>
            <a href="#preview" className="transition-colors hover:text-text-primary">
              Preview
            </a>
          </nav>

          <Link
            to="/dashboard"
            className="inline-flex h-8 items-center gap-1.5 rounded bg-accent-solid px-3.5 text-xs font-semibold text-accent-on transition-colors hover:bg-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            Enter Workspace
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-border">
          <div className="fl-grid-bg pointer-events-none absolute inset-0 opacity-45" aria-hidden="true" />
          <div
            className="pointer-events-none absolute inset-0 bg-gradient-to-b from-background/40 via-background/70 to-background"
            aria-hidden="true"
          />

          <div className="relative mx-auto grid max-w-7xl items-center gap-10 px-4 py-14 sm:px-6 sm:py-20 lg:grid-cols-[1.08fr_0.92fr] lg:gap-12 lg:px-8 lg:py-24">
            <div className="min-w-0 space-y-6">
              <p className="fl-hero-enter inline-flex items-center gap-2 rounded border border-accent/30 bg-accent-subtle px-2.5 py-1 font-mono text-2xs font-medium uppercase tracking-[0.1em] text-accent-text">
                PRIVACY-FIRST DIGITAL FORENSICS
              </p>

              <h1 className="fl-hero-enter-delay-1 max-w-2xl text-3xl font-semibold tracking-[-0.025em] text-text-primary sm:text-4xl lg:text-[2.85rem] lg:leading-[1.12]">
                Turn Digital Evidence Into Defensible Intelligence.
              </h1>

              <p className="fl-hero-enter-delay-2 max-w-[60ch] text-base leading-relaxed text-text-secondary">
                Investigate digital evidence with intelligent retrieval, local AI analysis, timeline reconstruction, and privacy-preserving workflows — all in one investigation platform.
              </p>

              <div className="fl-hero-enter-delay-2 flex flex-wrap items-center gap-3 pt-1">
                <Link
                  to="/dashboard"
                  className="fl-spring inline-flex h-10 items-center justify-center gap-2 rounded bg-accent-solid px-5 text-sm font-semibold text-accent-on transition-all duration-200 hover:-translate-y-0.5 hover:bg-accent-hover active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  Enter Investigation Workspace
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <a
                  href="#capabilities"
                  className="fl-spring inline-flex h-10 items-center justify-center gap-1.5 rounded border border-border-strong bg-surface px-4 text-sm font-medium text-text-primary transition-all duration-200 hover:-translate-y-0.5 hover:border-accent/50 hover:bg-surface-subtle active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  Explore Capabilities
                  <ChevronDown className="h-4 w-4 text-text-muted" aria-hidden="true" />
                </a>
              </div>
            </div>

            <div className="fl-hero-enter-delay-1 min-w-0">
              <HeroVisualization />
            </div>
          </div>
        </section>

        {/* A. Trust / Capability Strip */}
        <section className="border-b border-border bg-surface/60" aria-label="Core platform characteristics">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-6 gap-y-2.5 px-4 py-4 sm:px-6 lg:px-8">
            {TRUST_STRIP.map((item) => (
              <div key={item} className="flex items-center gap-2 text-xs font-medium text-text-secondary">
                <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </section>

        {/* B. Investigation Workflow */}
        <section id="workflow" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <div className="fl-reveal max-w-2xl">
            <h2 className="text-xl font-semibold tracking-tight text-text-primary sm:text-2xl">
              Structured Investigation Workflow
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-text-secondary">
              Every step preserves evidence provenance, separates AI-assisted discovery from deterministic verification, and records investigator actions.
            </p>
          </div>

          <div
            className="fl-reveal relative mt-10 grid gap-4 md:grid-cols-5"
            onMouseEnter={() => setWorkflowPaused(true)}
            onMouseLeave={() => setWorkflowPaused(false)}
          >
            {/* Animated horizontal progress line on md+ */}
            <div
              className="pointer-events-none absolute left-6 right-6 top-6 hidden h-px bg-border md:block"
              aria-hidden="true"
            >
              <div
                className="fl-spring h-full bg-gradient-to-r from-accent via-status-info to-status-success transition-all duration-500"
                style={{ width: `${(activeStage / (WORKFLOW_STAGES.length - 1)) * 100}%` }}
              />
            </div>
            {WORKFLOW_STAGES.map((stage, idx) => {
              const Icon = stage.icon;
              const isActive = idx === activeStage;
              const isPassed = idx <= activeStage;
              return (
                <button
                  key={stage.step}
                  type="button"
                  onClick={() => setActiveStage(idx)}
                  onMouseMove={handleSpotlightMove}
                  className={`fl-spotlight-card fl-spring relative rounded-md border p-4 text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                    isActive
                      ? "-translate-y-0.5 border-accent/60 bg-surface-subtle shadow-sm"
                      : "border-border bg-surface hover:border-border-strong"
                  }`}
                >
                  <div className="mb-3 flex items-center justify-between">
                    <span
                      className={`fl-spring inline-flex h-8 w-8 items-center justify-center rounded border transition-colors duration-200 ${
                        isPassed
                          ? "border-accent/45 bg-accent-subtle text-accent"
                          : "border-border bg-surface-subtle text-text-muted"
                      }`}
                    >
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <span className="font-mono text-2xs font-semibold text-text-muted">
                      {stage.step}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold text-text-primary">{stage.title}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-text-muted">{stage.detail}</p>
                </button>
              );
            })}
          </div>
        </section>

        {/* C. Core Capabilities */}
        <section id="capabilities" className="border-y border-border bg-surface/40">
          <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
            <div className="fl-reveal max-w-2xl">
              <h2 className="text-xl font-semibold tracking-tight text-text-primary sm:text-2xl">
                Core Investigative Capabilities
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-text-secondary">
                Built around verifiable local execution, deterministic checks, and Indian statutory context.
              </p>
            </div>

            <div className="fl-reveal mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {CAPABILITIES.map((cap, idx) => {
                const Icon = cap.icon;
                return (
                  <article
                    key={cap.title}
                    onMouseMove={handleSpotlightMove}
                    style={{ transitionDelay: `${idx * 45}ms` }}
                    className="fl-spotlight-card fl-spring group rounded-md border border-border bg-surface p-5 transition-all duration-200 hover:-translate-y-0.5 hover:border-accent/45 hover:bg-surface-subtle"
                  >
                    <div className="mb-3 inline-flex h-9 w-9 items-center justify-center rounded border border-border bg-surface-subtle text-accent transition-colors group-hover:border-accent/40 group-hover:bg-accent-subtle">
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <h3 className="text-sm font-semibold text-text-primary">{cap.title}</h3>
                    <p className="mt-1.5 text-xs leading-relaxed text-text-secondary">
                      {cap.description}
                    </p>
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        {/* D. Privacy-First Architecture */}
        <section id="privacy" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <div className="fl-reveal grid items-start gap-8 lg:grid-cols-[0.9fr_1.1fr] lg:gap-12">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-text-primary sm:text-2xl">
                Privacy-First Local Architecture
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-text-secondary">
                ForensicLens runs local models and storage on the investigator&apos;s machine with software-level offline flags (<code className="font-mono text-xs text-text-primary">HF_HUB_OFFLINE=1</code>, <code className="font-mono text-xs text-text-primary">TRANSFORMERS_OFFLINE=1</code>, telemetry disabled), keeping sensitive evidence out of external cloud APIs.
              </p>
              <p className="mt-3 text-xs leading-relaxed text-text-muted">
                The current prototype uses per-case SQLite + FTS5 databases and a SHA-256-CTR + HMAC-SHA256 privacy vault. Legal outputs and BSA Section 63 drafts provide structured investigative assistance and require independent human review.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              {PRIVACY_CONTROLS.map((ctrl) => {
                const Icon = ctrl.icon;
                return (
                  <div
                    key={ctrl.title}
                    onMouseMove={handleSpotlightMove}
                    className="fl-spotlight-card fl-spring rounded-md border border-border bg-surface p-4 transition-colors duration-200 hover:border-status-human/45"
                  >
                    <div className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                      <Icon className="h-3.5 w-3.5 text-status-human" aria-hidden="true" />
                      {ctrl.title}
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-text-muted">
                      {ctrl.detail}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* E. Investigation Workspace Preview */}
        <section id="preview" className="border-y border-border bg-surface/40">
          <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
            <div className="fl-reveal mb-8 max-w-2xl">
              <h2 className="text-xl font-semibold tracking-tight text-text-primary sm:text-2xl">
                Inside the Investigation Workspace
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-text-secondary">
                Inspect how raw evidence, chronological timelines, deterministic claim verification, and legal mapping work together inside ForensicLens.
              </p>
            </div>

            <div className="fl-reveal">
              <WorkspacePreview />
            </div>
          </div>
        </section>

        {/* F. Final CTA */}
        <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <div className="fl-reveal rounded-lg border border-border bg-surface p-8 text-center sm:p-12">
            <h2 className="text-xl font-semibold tracking-tight text-text-primary sm:text-2xl">
              Your Investigation Starts With the Evidence.
            </h2>
            <p className="mx-auto mt-2 max-w-lg text-sm text-text-secondary">
              Bring evidence, context, and investigative intelligence together.
            </p>
            <div className="mt-6">
              <Link
                to="/dashboard"
                className="inline-flex h-10 items-center justify-center gap-2 rounded bg-accent-solid px-6 text-sm font-semibold text-accent-on transition-colors hover:bg-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                Open ForensicLens
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* G. Minimal Footer */}
      <footer className="border-t border-border bg-surface/60">
        <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-8 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <BrandMark />
              <span className="text-sm font-semibold text-text-primary">ForensicLens</span>
            </div>
            <p className="text-xs text-text-muted">
              Digital Evidence. Intelligent Investigation. Privacy Preserved.
            </p>
          </div>

          <nav aria-label="Workspace routes" className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-text-secondary">
            <Link to="/dashboard" className="hover:text-text-primary">Overview</Link>
            <Link to="/cases" className="hover:text-text-primary">Cases</Link>
            <Link to="/evidence" className="hover:text-text-primary">Evidence</Link>
            <Link to="/investigation" className="hover:text-text-primary">Investigation</Link>
            <Link to="/intelligence" className="hover:text-text-primary">Intelligence</Link>
            <Link to="/legal" className="hover:text-text-primary">Legal Mapping</Link>
            <Link to="/privacy" className="hover:text-text-primary">Privacy Gateway</Link>
            <Link to="/audit" className="hover:text-text-primary">Audit Ledger</Link>
            <Link to="/reports" className="hover:text-text-primary">Reports</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
