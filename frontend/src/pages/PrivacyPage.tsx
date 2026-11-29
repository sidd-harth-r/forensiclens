import { useCallback, useEffect, useState } from "react";
import { Shield, Lock, Unlock, RefreshCw, KeyRound, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { useCase } from "@/context/CaseContext";
import { PageHeader, CaseScope } from "@/components/layout/PageHeader";
import { Panel } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { Notice } from "@/components/common/Notice";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import {
  getPrivacyConfig,
  updatePrivacyConfig,
  pseudonymizeText,
  reidentifyText,
  type PrivacyConfig,
  type PrivacyLevel,
  type PseudonymizeResponse,
  type ReidentifyResponse,
} from "@/services/privacy";
import { describeError } from "@/lib/formatters";
import { cn } from "@/lib/utils";

const PRIVACY_LEVELS: Array<{
  id: PrivacyLevel;
  name: string;
  detail: string;
  warning?: string;
}> = [
  {
    id: "L0",
    name: "Raw (unredacted)",
    detail: "No token replacement. Raw evidence strings, IPs and usernames are passed directly.",
    warning: "Sensitive PII, secrets, and raw identifiers are NOT masked in L0.",
  },
  {
    id: "L1",
    name: "Basic redaction",
    detail: "Masks passwords, tokens, emails, phone numbers and PAN patterns. Public IPs remain visible.",
  },
  {
    id: "L2",
    name: "Deterministic pseudonymization",
    detail: "Reversible case-scoped vault tokens ([EMAIL_...], [PUB_IP_...]). Private RFC1918 IPs stay intact for triage.",
  },
  {
    id: "L3",
    name: "Strict",
    detail: "All IPs (public and private), usernames, PII and secrets are tokenized into opaque vault identifiers.",
  },
];

export function PrivacyPage() {
  const { currentCase } = useCase();
  const [config, setConfig] = useState<PrivacyConfig | null>(null);
  const [selectedLevel, setSelectedLevel] = useState<PrivacyLevel>("L2");
  const [confirmL0, setConfirmL0] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Pseudonymize preview state
  const [sampleText, setSampleText] = useState("");
  const [pseudonymizing, setPseudonymizing] = useState(false);
  const [pseudoResult, setPseudoResult] = useState<PseudonymizeResponse | null>(null);

  // Controlled Re-identification state (token is NEVER persisted to storage)
  const [maskedInput, setMaskedInput] = useState("");
  const [examinerToken, setExaminerToken] = useState("");
  const [confirmReidentify, setConfirmReidentify] = useState(false);
  const [reidentifying, setReidentifying] = useState(false);
  const [reidentifyError, setReidentifyError] = useState<string | null>(null);
  const [reidentifyResult, setReidentifyResult] = useState<ReidentifyResponse | null>(null);

  const loadConfig = useCallback(async () => {
    if (!currentCase?.caseId) {
      setConfig(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await getPrivacyConfig(currentCase.caseId);
      setConfig(res);
      setSelectedLevel(res.level);
      setConfirmL0(false);
    } catch (err) {
      setError(describeError(err, "Failed to load case privacy configuration"));
    } finally {
      setLoading(false);
    }
  }, [currentCase?.caseId]);

  useEffect(() => {
    void loadConfig();
    setPseudoResult(null);
    setReidentifyResult(null);
    setReidentifyError(null);
    setExaminerToken("");
    setConfirmReidentify(false);
  }, [loadConfig]);

  const handleSaveConfig = async () => {
    if (!currentCase?.caseId) return;
    if (selectedLevel === "L0" && !confirmL0) {
      toast.error("Confirm unredacted L0 mode before saving");
      return;
    }
    setSaving(true);
    try {
      const updated = await updatePrivacyConfig(currentCase.caseId, selectedLevel, confirmL0);
      setConfig(updated);
      toast.success(`Privacy tier updated to ${updated.level} for ${currentCase.caseId}`);
    } catch (err) {
      toast.error(describeError(err, "Failed to update privacy configuration"));
    } finally {
      setSaving(false);
    }
  };

  const handlePseudonymize = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentCase?.caseId || !sampleText.trim()) return;
    setPseudonymizing(true);
    try {
      const res = await pseudonymizeText(currentCase.caseId, sampleText);
      setPseudoResult(res);
      setMaskedInput(res.transformedText);
    } catch (err) {
      toast.error(describeError(err, "Pseudonymization failed"));
    } finally {
      setPseudonymizing(false);
    }
  };

  const handleReidentify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentCase?.caseId) return;
    if (!confirmReidentify) {
      toast.error("Confirm authorized re-identification before submitting");
      return;
    }
    if (!examinerToken.trim()) {
      toast.error("Enter your server-issued examiner credential");
      return;
    }
    setReidentifying(true);
    setReidentifyError(null);
    try {
      const res = await reidentifyText(currentCase.caseId, maskedInput, examinerToken);
      setReidentifyResult(res);
      toast.success("Tokens re-identified and recorded in Audit Ledger", {
        description: `Authenticated examiner: ${res.examinerId} · ${res.replacements} replacement(s)`,
      });
    } catch (err) {
      const msg = describeError(err, "Re-identification denied");
      setReidentifyError(msg);
      setReidentifyResult(null);
      toast.error(msg);
    } finally {
      setReidentifying(false);
    }
  };

  if (!currentCase) {
    return (
      <div className="max-w-5xl">
        <PageHeader title="Privacy Gateway" description="Case-scoped PII redaction, vault tokenization, and authorized re-identification." />
        <EmptyState
          icon={<Shield />}
          title="No active case selected"
          description="Select or create a case to configure its privacy tier and vault controls."
        />
      </div>
    );
  }

  return (
    <div className="max-w-5xl space-y-5">
      <PageHeader
        title="Privacy Gateway"
        description={
          <>
            Configure case-scoped privacy tiers and controlled vault re-identification for{" "}
            <CaseScope caseId={currentCase.caseId} name={currentCase.name} />.
          </>
        }
        actions={
          <Button variant="ghost" size="sm" onClick={loadConfig} loading={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {error && <ErrorState message={error} onRetry={loadConfig} />}

      <Panel
        title="Active case privacy tier"
        icon={<Shield />}
        actions={
          config ? (
            <Badge variant={config.level === "L0" ? "danger" : "info"}>
              Current: {config.level}
            </Badge>
          ) : null
        }
      >
        <div className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            {PRIVACY_LEVELS.map((tier) => {
              const active = selectedLevel === tier.id;
              return (
                <button
                  key={tier.id}
                  type="button"
                  onClick={() => {
                    setSelectedLevel(tier.id);
                    if (tier.id !== "L0") setConfirmL0(false);
                  }}
                  className={cn(
                    "rounded border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    active
                      ? "border-accent bg-accent-subtle"
                      : "border-border bg-surface-subtle hover:border-border-strong"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-sm font-semibold text-text-primary">{tier.id}</span>
                    <span className="text-xs font-medium text-text-secondary">{tier.name}</span>
                  </div>
                  <p className="mt-1 text-xs text-text-muted">{tier.detail}</p>
                </button>
              );
            })}
          </div>

          {selectedLevel === "L0" && (
            <Notice tone="warning" title="Unredacted L0 mode confirmation required">
              <p className="text-xs">
                Selecting L0 disables PII, IP, and secret masking for this case. Confirm only when unredacted local processing is explicitly required.
              </p>
              <label className="mt-2 flex items-center gap-2 text-xs font-medium text-text-primary">
                <input
                  type="checkbox"
                  checked={confirmL0}
                  onChange={(e) => setConfirmL0(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-border"
                />
                I confirm that unredacted L0 mode should be enabled for {currentCase.caseId}.
              </label>
            </Notice>
          )}

          <div className="flex items-center justify-between gap-3 pt-1">
            <span className="text-2xs text-text-muted">
              Vault keys and tokens are isolated to <span className="font-mono">{currentCase.caseId}</span>.
            </span>
            <Button
              variant="primary"
              size="sm"
              loading={saving}
              disabled={selectedLevel === "L0" && !confirmL0}
              onClick={handleSaveConfig}
            >
              Save privacy tier
            </Button>
          </div>
        </div>
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Pseudonymize preview" icon={<EyeOff />}>
          <form onSubmit={handlePseudonymize} className="space-y-3">
            <Field label="Input text" htmlFor="pseudo-input">
              <Textarea
                id="pseudo-input"
                rows={4}
                value={sampleText}
                onChange={(e) => setSampleText(e.target.value)}
                placeholder="Paste log line or text containing IPs, emails, or secrets…"
              />
            </Field>
            <Button
              type="submit"
              variant="secondary"
              size="sm"
              loading={pseudonymizing}
              disabled={!sampleText.trim()}
            >
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              Pseudonymize under {config?.level ?? selectedLevel}
            </Button>
          </form>

          {pseudoResult && (
            <div className="mt-4 space-y-2 rounded border border-border bg-surface-subtle p-3">
              <div className="flex items-center justify-between text-2xs text-text-muted">
                <span>Tier: <strong className="font-mono text-text-primary">{pseudoResult.level}</strong></span>
                <span>
                  {pseudoResult.redactionsApplied} redaction(s) · {pseudoResult.vaultTokensIssued} vault token(s)
                </span>
              </div>
              <pre className="whitespace-pre-wrap break-all font-mono text-xs text-text-primary">
                {pseudoResult.transformedText}
              </pre>
            </div>
          )}
        </Panel>

        <Panel title="Controlled re-identification" icon={<KeyRound />}>
          <Notice tone="info" className="mb-3">
            Re-identification requires a server-verified examiner credential (<code className="font-mono">X-Examiner-Token</code>) and server-side allowlist authorization. Credentials are held in memory only and never persisted in browser storage.
          </Notice>
          <form onSubmit={handleReidentify} className="space-y-3">
            <Field label="Tokenized text" htmlFor="reid-input">
              <Textarea
                id="reid-input"
                rows={3}
                value={maskedInput}
                onChange={(e) => setMaskedInput(e.target.value)}
                placeholder="Paste text containing vault tokens (e.g. [EMAIL_...])"
              />
            </Field>
            <Field label="Examiner credential (X-Examiner-Token)" htmlFor="examiner-token-input">
              <Input
                id="examiner-token-input"
                type="password"
                autoComplete="off"
                value={examinerToken}
                onChange={(e) => setExaminerToken(e.target.value)}
                placeholder="Enter server-issued examiner token"
              />
            </Field>
            <label className="flex items-start gap-2 text-xs text-text-secondary">
              <input
                type="checkbox"
                checked={confirmReidentify}
                onChange={(e) => setConfirmReidentify(e.target.checked)}
                className="mt-0.5 h-3.5 w-3.5 rounded border-border"
              />
              <span>
                I confirm an authorized forensic need to re-identify tokens for <span className="font-mono">{currentCase.caseId}</span>. This action is logged to the immutable Audit Ledger.
              </span>
            </label>
            <div className="flex items-center gap-2">
              <Button
                type="submit"
                variant="primary"
                size="sm"
                loading={reidentifying}
                disabled={!maskedInput.trim() || !examinerToken.trim() || !confirmReidentify}
              >
                <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
                Re-identify tokens
              </Button>
              {examinerToken && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setExaminerToken("")}
                >
                  Clear credential
                </Button>
              )}
            </div>
          </form>

          {reidentifyError && (
            <Notice tone="danger" title="Authorization failed" className="mt-3">
              {reidentifyError}
            </Notice>
          )}

          {reidentifyResult && (
            <div className="mt-4 space-y-2 rounded border border-border bg-surface-subtle p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-2xs text-text-muted">
                <span>
                  Verified examiner: <strong className="font-mono text-text-primary">{reidentifyResult.examinerId}</strong>
                </span>
                <span>{reidentifyResult.replacements} replacement(s) · Logged to Audit Ledger</span>
              </div>
              <pre className="whitespace-pre-wrap break-all font-mono text-xs text-text-primary">
                {reidentifyResult.restoredText}
              </pre>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
