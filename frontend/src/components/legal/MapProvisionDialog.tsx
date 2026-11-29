import { useState, useEffect, type FormEvent } from "react";
import { Plus, Scale, Calendar } from "lucide-react";
import type {
  CaseLegalProvisionItem,
  CreateCaseLegalMappingRequest,
  LegalProvisionDetailResponse,
  ExactCitationMatchResult,
  LegalCandidateResult,
  ProceedingType,
} from "../../types/legal";
import { validateMappingRequest } from "./legalHelpers";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui/Button";
import { Input, Textarea, Select } from "../ui/Input";
import { Badge } from "../ui/Badge";
import { Notice } from "../common/Notice";

export interface MapProvisionDialogProps {
  open: boolean;
  onClose: () => void;
  provision:
    | LegalProvisionDetailResponse
    | ExactCitationMatchResult
    | LegalCandidateResult
    | CaseLegalProvisionItem
    | null;
  onConfirm: (payload: CreateCaseLegalMappingRequest) => Promise<void> | void;
  loading?: boolean;
  initialConductDate?: string | null;
  initialProceedingDate?: string | null;
  initialProceedingInstitutionDate?: string | null;
  initialPendingAtCommencement?: boolean | null;
}

/**
 * Confirmation dialog for mapping a statutory provision to the active case,
 * capturing factual chronology inputs and examiner caveat notes.
 */
export function MapProvisionDialog({
  open,
  onClose,
  provision,
  onConfirm,
  loading = false,
  initialConductDate = "",
  initialProceedingDate = "",
  initialProceedingInstitutionDate = "",
  initialPendingAtCommencement = null,
}: MapProvisionDialogProps) {
  const [conductDate, setConductDate] = useState(initialConductDate || "");
  const [proceedingDate, setProceedingDate] = useState(initialProceedingDate || "");
  const [proceedingInstitutionDate, setProceedingInstitutionDate] = useState(initialProceedingInstitutionDate || "");
  const [pendingAtCommencement, setPendingAtCommencement] = useState<boolean | null>(initialPendingAtCommencement);
  const [proceedingType, setProceedingType] = useState<ProceedingType>("INVESTIGATION");
  const [relevanceScore, setRelevanceScore] = useState<number>(0.85);
  const [caveatNotes, setCaveatNotes] = useState("");
  const [coverageSummary, setCoverageSummary] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (provision) {
      setConductDate(initialConductDate || "");
      setProceedingDate(initialProceedingDate || "");
      setProceedingInstitutionDate(initialProceedingInstitutionDate || "");
      setPendingAtCommencement(initialPendingAtCommencement);
      setCaveatNotes(
        "Potentially relevant provision. Application requires human judgment by legal counsel; software assists evidentiary formatting but does not execute judicial determinations."
      );
      setCoverageSummary("");
      setErrors({});
    }
  }, [provision, initialConductDate, initialProceedingDate, initialProceedingInstitutionDate, initialPendingAtCommencement]);

  if (!provision) return null;

  const legalId = "legal_id" in provision ? provision.legal_id : provision.provisionId;
  const legalVersionId =
    "legal_version_id" in provision
      ? provision.legal_version_id
      : "legalVersionId" in provision
      ? provision.legalVersionId
      : null;
  const section = "section_number" in provision ? provision.section_number : provision.section;
  const act = "act_name" in provision ? provision.act_name : provision.act;
  const title = "heading" in provision ? provision.heading : provision.title;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();

    const payload: CreateCaseLegalMappingRequest = {
      legalId,
      legalVersionId,
      relevanceScore,
      coverageSummary: coverageSummary.trim() || undefined,
      caveatNotes: caveatNotes.trim() || undefined,
      mappingSource: "MANUAL_EXAMINER",
      conductDate: conductDate ? conductDate.trim() : null,
      proceedingDate: proceedingDate ? proceedingDate.trim() : null,
      proceedingInstitutionDate: proceedingInstitutionDate ? proceedingInstitutionDate.trim() : null,
      pendingAtCommencement,
      proceedingType,
    };

    const validation = validateMappingRequest(payload);
    if (!validation.valid) {
      setErrors(validation.errors);
      return;
    }

    setErrors({});
    await onConfirm(payload);
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      dismissible={!loading}
      title={`Map to Case: Section ${section}`}
      description={act}
      eyebrow={<Badge variant="accent">Case Mapping Confirmation</Badge>}
      footer={
        <div className="flex w-full items-center justify-between">
          <span className="text-2xs text-text-muted">Recorded with examiner attribution</span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={onClose} disabled={loading}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              loading={loading}
              onClick={handleSubmit}
              data-autofocus
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Confirm Mapping
            </Button>
          </div>
        </div>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Selected Provision Overview */}
        <div className="rounded border border-border-subtle bg-surface-subtle p-3 text-xs">
          <p className="font-semibold text-text-primary">{title}</p>
          <p className="mt-0.5 font-mono text-2xs text-text-muted">Legal ID: {legalId}</p>
        </div>

        {/* Factual Chronology Inputs */}
        <div className="space-y-2">
          <h4 className="flex items-center gap-1.5 text-xs font-semibold text-text-primary">
            <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
            Factual Chronology Inputs (Temporal Assessment)
          </h4>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="map-conduct-date" className="block text-2xs font-medium text-text-secondary">
                Alleged Conduct Date
              </label>
              <Input
                id="map-conduct-date"
                type="date"
                value={conductDate}
                onChange={(e) => setConductDate(e.target.value)}
                className="mt-1 text-xs"
              />
              {errors.conductDate && (
                <p className="mt-1 text-2xs text-status-danger">{errors.conductDate}</p>
              )}
            </div>

            <div>
              <label htmlFor="map-institution-date" className="block text-2xs font-medium text-text-secondary">
                Proceeding Institution Date
              </label>
              <Input
                id="map-institution-date"
                type="date"
                value={proceedingInstitutionDate}
                onChange={(e) => setProceedingInstitutionDate(e.target.value)}
                className="mt-1 text-xs"
              />
              {errors.proceedingInstitutionDate && (
                <p className="mt-1 text-2xs text-status-danger">{errors.proceedingInstitutionDate}</p>
              )}
            </div>

            <div>
              <label htmlFor="map-proceeding-date" className="block text-2xs font-medium text-text-secondary">
                Current Proceeding Date
              </label>
              <Input
                id="map-proceeding-date"
                type="date"
                value={proceedingDate}
                onChange={(e) => setProceedingDate(e.target.value)}
                className="mt-1 text-xs"
              />
              {errors.proceedingDate && (
                <p className="mt-1 text-2xs text-status-danger">{errors.proceedingDate}</p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-6 pt-1">
            <div className="flex items-center gap-2">
              <input
                id="map-pending"
                type="checkbox"
                checked={pendingAtCommencement === true}
                onChange={(e) => setPendingAtCommencement(e.target.checked ? true : null)}
                className="rounded border-border text-accent focus:ring-accent"
              />
              <label htmlFor="map-pending" className="cursor-pointer text-xs text-text-primary">
                Proceeding was pending at commencement (1 July 2024)
              </label>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="map-proceeding-type" className="text-2xs text-text-secondary">
                Proceeding Type:
              </label>
              <Select
                id="map-proceeding-type"
                value={proceedingType}
                onChange={(e) => setProceedingType(e.target.value as ProceedingType)}
                wrapperClassName="w-36"
              >
                <option value="INVESTIGATION">Investigation</option>
                <option value="TRIAL">Trial</option>
                <option value="INQUIRY">Inquiry</option>
              </Select>
            </div>
          </div>
        </div>

        {/* Relevance Score & Coverage */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="map-relevance" className="block text-2xs font-medium text-text-secondary">
              Initial Relevance Score (0.0 to 1.0)
            </label>
            <Input
              id="map-relevance"
              type="number"
              min="0"
              max="1"
              step="0.05"
              value={relevanceScore}
              onChange={(e) => setRelevanceScore(parseFloat(e.target.value) || 0)}
              className="mt-1 text-xs"
            />
            {errors.relevanceScore && (
              <p className="mt-1 text-2xs text-status-danger">{errors.relevanceScore}</p>
            )}
          </div>

          <div>
            <label htmlFor="map-coverage" className="block text-2xs font-medium text-text-secondary">
              Coverage Summary
            </label>
            <Input
              id="map-coverage"
              type="text"
              placeholder="e.g. Preliminary alignment with extracted logs"
              value={coverageSummary}
              onChange={(e) => setCoverageSummary(e.target.value)}
              className="mt-1 text-xs"
            />
          </div>
        </div>

        {/* Caveat Notes */}
        <div>
          <label htmlFor="map-caveat" className="block text-2xs font-medium text-text-secondary">
            Caveat & Examiner Scope Notes
          </label>
          <Textarea
            id="map-caveat"
            value={caveatNotes}
            onChange={(e) => setCaveatNotes(e.target.value)}
            rows={2}
            className="mt-1 text-xs"
          />
        </div>

        {/* Neutral Legal Notice */}
        <Notice tone="info" icon={<Scale className="h-4 w-4" />} title="Investigative Scope">
          Mapping a provision creates a case-specific baseline for linking evidence and evaluating elements.
          It does not determine guilt or statutory admissibility.
        </Notice>
      </form>
    </Dialog>
  );
}
