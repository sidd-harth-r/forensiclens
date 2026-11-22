import { useState, type FormEvent } from "react";
import { Link2, Plus, Scale } from "lucide-react";
import type {
  CaseLegalElementEvidenceItem,
  LinkElementEvidenceRequest,
  EvidenceLinkRole,
} from "../../types/legal";
import { LinkedEvidenceList } from "./LinkedEvidenceList";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui/Button";
import { Input, Textarea, Select } from "../ui/Input";
import { Badge } from "../ui/Badge";
import { Notice } from "../common/Notice";

export interface ManageEvidenceDialogProps {
  open: boolean;
  onClose: () => void;
  caseId: string;
  mappingId: string;
  elementKey: string;
  elementName?: string;
  links: CaseLegalElementEvidenceItem[];
  onLink: (payload: LinkElementEvidenceRequest) => Promise<void>;
  onUnlink: (linkId: string) => Promise<void>;
  loading?: boolean;
}

/**
 * Dialog allowing an examiner to view, attach, and remove grounded case evidence
 * (evidence files, verified claims, events, or raw records) for a statutory element evaluation.
 */
export function ManageEvidenceDialog({
  open,
  onClose,
  caseId: _caseId,
  mappingId: _mappingId,
  elementKey,
  elementName,
  links,
  onLink,
  onUnlink,
  loading = false,
}: ManageEvidenceDialogProps) {
  const [evidenceId, setEvidenceId] = useState("");
  const [claimId, setClaimId] = useState("");
  const [eventId, setEventId] = useState("");
  const [rawRecordId, setRawRecordId] = useState("");
  const [role, setRole] = useState<EvidenceLinkRole>("SUPPORTING");
  const [relevanceExplanation, setRelevanceExplanation] = useState("");
  const [showAddForm, setShowAddForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleAddLink = async (e: FormEvent) => {
    e.preventDefault();
    if (!evidenceId.trim()) {
      setError("Evidence ID is required.");
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      await onLink({
        evidenceId: evidenceId.trim(),
        claimId: claimId.trim() || undefined,
        eventId: eventId.trim() || undefined,
        rawRecordId: rawRecordId.trim() || undefined,
        role,
        relevanceExplanation: relevanceExplanation.trim() || "Grounded evidentiary link.",
      });

      // Reset form
      setEvidenceId("");
      setClaimId("");
      setEventId("");
      setRawRecordId("");
      setRole("SUPPORTING");
      setRelevanceExplanation("");
      setShowAddForm(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to link evidence.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      dismissible={!loading && !submitting}
      title={`Manage Evidence: ${elementKey}`}
      description={elementName || "Statutory Element Grounding"}
      eyebrow={
        <div className="flex items-center gap-1.5">
          <Badge variant="accent">Evidence Grounding</Badge>
          <span className="font-mono text-2xs text-text-muted">{links.length} linked items</span>
        </div>
      }
      footer={
        <div className="flex w-full items-center justify-between">
          <span className="text-2xs text-text-muted">Recorded with examiner provenance in case audit trail</span>
          <Button variant="ghost" size="sm" onClick={onClose} disabled={loading || submitting}>
            Close
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {/* Top Action Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-3">
          <span className="text-xs text-text-secondary">
            Attach verified artifacts, telemetry events, or raw records to substantiate this statutory element.
          </span>
          {!showAddForm && (
            <Button
              variant="primary"
              size="xs"
              onClick={() => setShowAddForm(true)}
              aria-label="Add new evidence link"
            >
              <Plus className="h-3 w-3" aria-hidden="true" />
              Link Evidence
            </Button>
          )}
        </div>

        {/* Add Link Form Panel */}
        {showAddForm && (
          <form
            onSubmit={handleAddLink}
            className="space-y-3 rounded-md border border-accent/30 bg-accent-subtle/20 p-3.5"
          >
            <div className="flex items-center justify-between">
              <h5 className="flex items-center gap-1.5 text-xs font-semibold text-text-primary">
                <Link2 className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                Ground Element in Evidence
              </h5>
              <Button
                variant="ghost"
                size="xs"
                onClick={() => setShowAddForm(false)}
                disabled={submitting}
              >
                Cancel
              </Button>
            </div>

            {error && (
              <p className="rounded bg-status-danger-bg p-2 text-2xs text-status-danger">{error}</p>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="link-evidence-id" className="block text-2xs font-medium text-text-secondary">
                  Evidence ID <span className="text-status-danger">*</span>
                </label>
                <Input
                  id="link-evidence-id"
                  placeholder="e.g. EV-2026-001"
                  value={evidenceId}
                  onChange={(e) => setEvidenceId(e.target.value)}
                  className="mt-1 font-mono text-xs"
                  required
                />
              </div>

              <div>
                <label htmlFor="link-role" className="block text-2xs font-medium text-text-secondary">
                  Evidentiary Role
                </label>
                <Select
                  id="link-role"
                  value={role}
                  onChange={(e) => setRole(e.target.value as EvidenceLinkRole)}
                  className="mt-1 text-xs"
                >
                  <option value="SUPPORTING">Supporting (Corroborating)</option>
                  <option value="CONTRADICTING">Contradicting (Exculpatory)</option>
                  <option value="CONTEXTUAL">Contextual (Timeline Background)</option>
                </Select>
              </div>

              <div>
                <label htmlFor="link-claim-id" className="block text-2xs font-medium text-text-secondary">
                  Claim ID (Optional)
                </label>
                <Input
                  id="link-claim-id"
                  placeholder="e.g. CLM-001"
                  value={claimId}
                  onChange={(e) => setClaimId(e.target.value)}
                  className="mt-1 font-mono text-xs"
                />
              </div>

              <div>
                <label htmlFor="link-event-id" className="block text-2xs font-medium text-text-secondary">
                  Event ID (Optional)
                </label>
                <Input
                  id="link-event-id"
                  placeholder="e.g. EVT-1002"
                  value={eventId}
                  onChange={(e) => setEventId(e.target.value)}
                  className="mt-1 font-mono text-xs"
                />
              </div>

              <div className="sm:col-span-2">
                <label htmlFor="link-raw-record-id" className="block text-2xs font-medium text-text-secondary">
                  Raw Record ID (Optional)
                </label>
                <Input
                  id="link-raw-record-id"
                  placeholder="e.g. RAW-504"
                  value={rawRecordId}
                  onChange={(e) => setRawRecordId(e.target.value)}
                  className="mt-1 font-mono text-xs"
                />
              </div>
            </div>

            <div>
              <label htmlFor="link-relevance" className="block text-2xs font-medium text-text-secondary">
                Relevance Explanation
              </label>
              <Textarea
                id="link-relevance"
                placeholder="Explain why this evidence corroborates or refutes the statutory element..."
                value={relevanceExplanation}
                onChange={(e) => setRelevanceExplanation(e.target.value)}
                rows={2}
                className="mt-1 text-xs"
              />
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <Button
                variant="primary"
                size="xs"
                loading={submitting}
                type="submit"
              >
                <Plus className="h-3 w-3" aria-hidden="true" />
                Attach Link
              </Button>
            </div>
          </form>
        )}

        {/* Existing Evidence Links List */}
        <LinkedEvidenceList
          links={links}
          onUnlink={onUnlink}
          loading={loading}
        />

        {/* Legal Disclaimer */}
        <Notice tone="info" icon={<Scale className="h-4 w-4" />} title="Evidentiary Standard">
          Linking an evidence artifact associates telemetry with a statutory element for investigative reporting.
          Judicial admissibility remains subject to the competent court under Section 63 BSA / Section 65B IEA.
        </Notice>
      </div>
    </Dialog>
  );
}
