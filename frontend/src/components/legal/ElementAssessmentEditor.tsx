import { useState, useEffect, type FormEvent } from "react";
import { CheckSquare, UserCheck, Scale } from "lucide-react";
import type { CaseLegalElementItem, ElementAssessmentStatus, UpdateElementEvaluationRequest } from "../../types/legal";
import { getElementCategoryLabel } from "./legalHelpers";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui/Button";
import { Textarea } from "../ui/Input";
import { Badge } from "../ui/Badge";
import { Notice } from "../common/Notice";

export interface ElementAssessmentEditorProps {
  open: boolean;
  onClose: () => void;
  element: CaseLegalElementItem | null;
  provisionTitle?: string;
  onSave: (elementKey: string, payload: UpdateElementEvaluationRequest) => Promise<void> | void;
  saving?: boolean;
}

const ASSESSMENT_OPTIONS: {
  value: ElementAssessmentStatus;
  label: string;
  description: string;
  variant: "verified" | "danger" | "warning" | "neutral";
}[] = [
  {
    value: "SUPPORTED",
    label: "Supported",
    description: "Case evidence directly corroborates or satisfies the criteria of this statutory element.",
    variant: "verified",
  },
  {
    value: "CONTRADICTED",
    label: "Contradicted",
    description: "Evidence contradicts or refutes the criteria of this statutory element.",
    variant: "danger",
  },
  {
    value: "INSUFFICIENT_EVIDENCE",
    label: "Insufficient Evidence",
    description: "Available case telemetry is incomplete or ambiguous to support a finding.",
    variant: "warning",
  },
  {
    value: "NOT_ASSESSED",
    label: "Not Assessed",
    description: "Element has not yet been reviewed or assessed by an examiner.",
    variant: "neutral",
  },
];

/**
 * Dialog for human examiner evaluation of a case-mapped statutory element.
 */
export function ElementAssessmentEditor({
  open,
  onClose,
  element,
  provisionTitle,
  onSave,
  saving = false,
}: ElementAssessmentEditorProps) {
  const [status, setStatus] = useState<ElementAssessmentStatus>("NOT_ASSESSED");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (element) {
      setStatus(element.assessmentStatus || "NOT_ASSESSED");
      setNotes(element.notes || "");
    }
  }, [element]);

  if (!element) return null;

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    await onSave(element.elementKey, {
      assessmentStatus: status,
      assessmentNotes: notes.trim(),
    });
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="md"
      dismissible={!saving}
      title={`Evaluate Element: ${element.elementKey}`}
      description={provisionTitle || "Case Statutory Assessment"}
      eyebrow={
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="neutral">{getElementCategoryLabel(element.category)}</Badge>
          {element.requiresHumanJudgment && (
            <Badge variant="human" icon={<UserCheck className="h-3 w-3" />}>
              Human Review Required
            </Badge>
          )}
        </div>
      }
      footer={
        <div className="flex w-full items-center justify-between">
          <span className="text-2xs text-text-muted">Recorded in case audit trail</span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              loading={saving}
              onClick={handleSave}
              data-autofocus
            >
              <CheckSquare className="h-3.5 w-3.5" aria-hidden="true" />
              Save Evaluation
            </Button>
          </div>
        </div>
      }
    >
      <form onSubmit={handleSave} className="space-y-4">
        {/* Element details */}
        <div className="rounded border border-border-subtle bg-surface-subtle p-3 text-xs">
          <p className="font-semibold text-text-primary">{element.name}</p>
          <p className="mt-1 leading-relaxed text-text-secondary">{element.description}</p>
        </div>

        {/* Human judgment notice */}
        {element.requiresHumanJudgment && (
          <Notice tone="info" icon={<Scale className="h-4 w-4" />} title="Human Judgment Required">
            This element involves legal evaluation (e.g., subjective intent, mens rea, or procedural compliance).
            Recorded assessments reflect human examiner findings, not automated determinations.
          </Notice>
        )}

        {/* Status selection radio cards */}
        <div className="space-y-2">
          <label className="block text-xs font-semibold text-text-primary">
            Assessment Finding <span className="text-status-danger">*</span>
          </label>
          <div className="space-y-1.5" role="radiogroup" aria-label="Element assessment status">
            {ASSESSMENT_OPTIONS.map((opt) => (
              <label
                key={opt.value}
                className={`flex cursor-pointer items-start gap-3 rounded-md border p-2.5 text-xs transition-colors ${
                  status === opt.value
                    ? "border-accent bg-accent-subtle/30"
                    : "border-border bg-surface hover:bg-surface-subtle"
                }`}
              >
                <input
                  type="radio"
                  name="assessmentStatus"
                  value={opt.value}
                  checked={status === opt.value}
                  onChange={() => setStatus(opt.value)}
                  className="mt-0.5 text-accent focus:ring-accent"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-text-primary">{opt.label}</span>
                    <Badge variant={opt.variant} className="text-2xs">
                      {opt.value}
                    </Badge>
                  </div>
                  <p className="mt-0.5 text-2xs text-text-muted">{opt.description}</p>
                </div>
              </label>
            ))}
          </div>
        </div>

        {/* Assessment Notes */}
        <div className="space-y-1">
          <label htmlFor="assessment-notes" className="block text-xs font-semibold text-text-primary">
            Examiner Assessment Notes
          </label>
          <Textarea
            id="assessment-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Record factual basis, evidentiary analysis, and reasoning for this finding..."
            rows={4}
            className="text-xs"
          />
          <p className="text-2xs text-text-muted">
            Provide verifiable justification referencing specific timestamps, artifacts, or corroborated claims.
          </p>
        </div>
      </form>
    </Dialog>
  );
}
