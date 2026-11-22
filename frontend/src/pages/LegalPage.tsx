import { useState, useEffect, useCallback, useRef, useMemo, type FormEvent } from "react";
import {
  Scale,
  Search,
  Sparkles,
  RefreshCw,
  Clock,
  Layers,
  Plus,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { SegmentedControl } from "@/components/ui/Tabs";
import { Card } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { Notice, PreviewModuleNotice } from "@/components/common/Notice";
import { EmptyState } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { Skeleton } from "@/components/ui/Skeleton";
import { useCase } from "@/context/CaseContext";
import { isApiMode } from "@/services/apiClient";
import { describeError } from "@/lib/formatters";
import { FIXTURE_LEGAL } from "@/fixtures/legal";

// Legal UI Components
import {
  LegalSearchResults,
  GlobalProvisionDetail,
  TemporalAssessmentSummary,
  CaseMappedProvisionCard,
  ElementAssessmentEditor,
  ManageEvidenceDialog,
  MapProvisionDialog,
  DeleteProvisionDialog,
  LEGAL_DISCLAIMER_TEXT,
} from "@/components/legal";

// Legal Service Operations
import {
  getCaseLegalProvisions,
  suggestCaseLegalProvisions,
  createCaseProvisionMapping,
  updateElementEvaluation,
  linkElementEvidence,
  unlinkElementEvidence,
  deleteCaseProvisionMapping,
  searchLegalProvisions,
  getLegalProvisionDetails,
  assessTemporalStatus,
} from "@/services/legal";

import type {
  CaseLegalProvisionItem,
  CaseLegalElementItem,
  CaseLegalElementEvidenceItem,
  LegalProvisionDetailResponse,
  ExactCitationMatchResult,
  LegalCandidateResult,
  LegalRetrievalResponse,
  TemporalAssessmentResponse,
  CreateCaseLegalMappingRequest,
  UpdateElementEvaluationRequest,
  LinkElementEvidenceRequest,
  ProceedingType,
  LegalProvision,
} from "@/types/legal";

type LegalTab = "mappings" | "search" | "temporal";
const STATUTORY_FILTERS = ["ALL", "IN_FORCE", "SUPERSEDED", "STRUCK_DOWN"] as const;
type StatutoryFilter = (typeof STATUTORY_FILTERS)[number];

/**
 * Adapter converting legacy prototype fixtures into CaseLegalProvisionItem format
 * for offline fixture mode preview.
 */
function fixtureToCaseItems(fixtures: LegalProvision[]): CaseLegalProvisionItem[] {
  return fixtures.map((f) => ({
    provisionId: f.provisionId,
    mappingId: `MAP-${f.provisionId}`,
    legalVersionId: `${f.provisionId}-V1`,
    corpusVersion: "1.0.0",
    act: f.act,
    section: f.section,
    title: f.title,
    description: f.description,
    legalStatus: f.legalStatus,
    caseTemporalStatus:
      f.legalStatus === "IN_FORCE"
        ? "CURRENT_IN_FORCE"
        : f.legalStatus === "SUPERSEDED"
        ? "HISTORICAL_SUPERSEDED"
        : "HISTORICAL_STRUCK_DOWN",
    temporalConductDate: null,
    temporalProceedingDate: null,
    temporalProceedingInstitutionDate: null,
    temporalPendingAtCommencement: null,
    temporalExplanation: "Sample fixture data loaded in preview mode.",
    temporalUnresolvedFacts: [],
    relevanceScore: f.relevanceScore,
    coverageSummary: f.coverageSummary,
    caveatNotes: f.caveatNotes,
    lastReviewed: f.lastReviewed,
    mappingSource: "MANUAL_EXAMINER",
    mappingStatus: "ACTIVE",
    elements: f.elements.map((e, idx) => ({
      elementId: e.elementId,
      elementKey: e.elementId,
      name: e.name,
      description: e.description,
      covered: e.covered,
      assessmentStatus: e.covered ? "SUPPORTED" : "NOT_ASSESSED",
      notes: e.notes || null,
      category: idx === 0 ? "TECHNICAL_CONDITION" : idx === 1 ? "ACTUS_REUS" : "PROCEDURAL",
      requiresHumanJudgment: !e.covered,
      ordinal: idx + 1,
      evidenceCount: e.covered ? 2 : 0,
    })),
  }));
}

export function LegalPage() {
  const { currentCase, selectedCaseId } = useCase();
  const caseId = currentCase?.caseId || selectedCaseId;
  const isLive = isApiMode;

  // Active view tab
  const [activeTab, setActiveTab] = useState<LegalTab>("mappings");

  // =========================================================================
  // Workflow 4: Case Mappings & Candidate Suggestions State
  // =========================================================================
  const [provisions, setProvisions] = useState<CaseLegalProvisionItem[]>([]);
  const [candidateSuggestions, setCandidateSuggestions] = useState<CaseLegalProvisionItem[]>([]);
  const [loadingProvisions, setLoadingProvisions] = useState(false);
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);
  const [provisionsError, setProvisionsError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatutoryFilter>("ALL");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  // Generation counter and AbortController to guarantee responses from an aborted
  // or superseded case query cannot overwrite active component state.
  const generation = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  // =========================================================================
  // Workflow 1: Provision Discovery State
  // =========================================================================
  const [searchQuery, setSearchQuery] = useState("");
  const [searchConductDate, setSearchConductDate] = useState("");
  const [searchProceedingDate, setSearchProceedingDate] = useState("");
  const [searchResults, setSearchResults] = useState<LegalRetrievalResponse | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  // =========================================================================
  // Workflow 2: Provision Inspection State
  // =========================================================================
  const [inspectedProvision, setInspectedProvision] = useState<LegalProvisionDetailResponse | null>(null);
  const [inspectingLoading, setInspectingLoading] = useState(false);

  // =========================================================================
  // Workflow 3: Temporal Assessment Calculator State
  // =========================================================================
  const [calcLegalId, setCalcLegalId] = useState("LEG-BSA-SEC-63");
  const [calcConductDate, setCalcConductDate] = useState("");
  const [calcProceedingDate, setCalcProceedingDate] = useState("");
  const [calcInstitutionDate, setCalcInstitutionDate] = useState("");
  const [calcPendingAtCommencement, setCalcPendingAtCommencement] = useState(false);
  const [calcProceedingType, setCalcProceedingType] = useState<ProceedingType>("INVESTIGATION");
  const [temporalResult, setTemporalResult] = useState<TemporalAssessmentResponse | null>(null);
  const [isAssessingTemporal, setIsAssessingTemporal] = useState(false);
  const [temporalError, setTemporalError] = useState<string | null>(null);

  // =========================================================================
  // Modals & Action Dialogs State
  // =========================================================================
  const [mappingTarget, setMappingTarget] = useState<
    LegalProvisionDetailResponse | ExactCitationMatchResult | LegalCandidateResult | null
  >(null);
  const [isMapping, setIsMapping] = useState(false);

  const [evaluatingElement, setEvaluatingElement] = useState<{
    mappingId: string;
    element: CaseLegalElementItem;
    provisionTitle: string;
  } | null>(null);
  const [isEvaluating, setIsEvaluating] = useState(false);

  const [managingEvidence, setManagingEvidence] = useState<{
    mappingId: string;
    elementKey: string;
    elementName: string;
  } | null>(null);
  const [evidenceLinksMap, setEvidenceLinksMap] = useState<Record<string, CaseLegalElementEvidenceItem[]>>({});
  const [isEvidenceLoading, setIsEvidenceLoading] = useState(false);

  const [deletingMapping, setDeletingMapping] = useState<CaseLegalProvisionItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // =========================================================================
  // Active Case Data Loading & Stale-Response Safeguard
  // =========================================================================
  const loadCaseProvisions = useCallback(async () => {
    if (!caseId) {
      setProvisions([]);
      setCandidateSuggestions([]);
      setLoadingProvisions(false);
      return;
    }

    if (!isLive) {
      // Offline fixture mode
      const adapted = fixtureToCaseItems(FIXTURE_LEGAL);
      setProvisions(adapted);
      if (adapted.length > 0) {
        setExpandedIds(new Set([adapted[0].mappingId]));
      }
      return;
    }

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const currentGen = ++generation.current;
    const isResponseCurrent = () => currentGen === generation.current && !controller.signal.aborted;

    setLoadingProvisions(true);
    setProvisionsError(null);

    try {
      const res = await getCaseLegalProvisions(caseId, statusFilter, {
        signal: controller.signal,
      });

      if (!isResponseCurrent()) return;

      setProvisions(res.provisions);
      if (res.provisions.length > 0 && expandedIds.size === 0) {
        setExpandedIds(new Set([res.provisions[0].mappingId]));
      }
    } catch (err) {
      if (controller.signal.aborted || !isResponseCurrent()) return;
      setProvisionsError(describeError(err, "Failed to load case statutory mappings"));
    } finally {
      if (isResponseCurrent()) {
        setLoadingProvisions(false);
      }
    }
  }, [caseId, isLive, statusFilter, expandedIds.size]);

  // Case switching safeguard: reset transient dialogs and reload provisions
  useEffect(() => {
    setInspectedProvision(null);
    setMappingTarget(null);
    setEvaluatingElement(null);
    setManagingEvidence(null);
    setDeletingMapping(null);
    setCandidateSuggestions([]);
    setExpandedIds(new Set());
    loadCaseProvisions();

    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, [caseId, loadCaseProvisions]);

  // =========================================================================
  // Workflow 1: Provision Search & Discovery Execution
  // =========================================================================
  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    const query = searchQuery.trim();
    if (!query) {
      toast.error("Please enter a legal citation or statutory query.");
      return;
    }

    setIsSearching(true);
    setSearchError(null);

    try {
      const res = await searchLegalProvisions({
        raw_query: query,
        conduct_date: searchConductDate ? searchConductDate.trim() : null,
        proceeding_date: searchProceedingDate ? searchProceedingDate.trim() : null,
      });
      setSearchResults(res);
    } catch (err) {
      setSearchError(describeError(err, "Legal search failed"));
    } finally {
      setIsSearching(false);
    }
  };

  // =========================================================================
  // Workflow 2: Provision Inspection Execution
  // =========================================================================
  const handleInspectProvision = async (legalId: string) => {
    setInspectingLoading(true);
    try {
      const detail = await getLegalProvisionDetails(legalId);
      setInspectedProvision(detail);
    } catch (err) {
      toast.error(describeError(err, `Failed to load details for ${legalId}`));
    } finally {
      setInspectingLoading(false);
    }
  };

  // =========================================================================
  // Workflow 3: Temporal Assessment Execution
  // =========================================================================
  const handleAssessTemporal = async (e: FormEvent) => {
    e.preventDefault();
    if (!calcLegalId.trim()) {
      toast.error("Legal ID is required for temporal assessment.");
      return;
    }

    setIsAssessingTemporal(true);
    setTemporalError(null);

    try {
      const res = await assessTemporalStatus({
        legal_id: calcLegalId.trim(),
        conduct_date: calcConductDate ? calcConductDate.trim() : null,
        proceeding_date: calcProceedingDate ? calcProceedingDate.trim() : null,
        proceeding_institution_date: calcInstitutionDate ? calcInstitutionDate.trim() : null,
        pending_at_commencement: calcPendingAtCommencement,
        proceeding_type: calcProceedingType,
      });
      setTemporalResult(res);
    } catch (err) {
      setTemporalError(describeError(err, "Temporal assessment failed"));
    } finally {
      setIsAssessingTemporal(false);
    }
  };

  // =========================================================================
  // Workflow 4: Case Mapping & Discovery Suggestion Execution
  // =========================================================================
  const handleDiscoverSuggestions = async () => {
    if (!caseId) {
      toast.error("Select an active case first.");
      return;
    }

    setLoadingSuggestions(true);
    try {
      const res = await suggestCaseLegalProvisions(caseId, 10);
      setCandidateSuggestions(res.suggestions);
      if (res.suggestions.length === 0) {
        toast.info("No new candidate statutory suggestions discovered for this case.");
      } else {
        toast.success(`Discovered ${res.suggestions.length} candidate statutory provisions.`);
      }
    } catch (err) {
      toast.error(describeError(err, "Failed to retrieve candidate suggestions"));
    } finally {
      setLoadingSuggestions(false);
    }
  };

  const handleConfirmMapping = async (payload: CreateCaseLegalMappingRequest) => {
    if (!caseId) {
      toast.error("Active case required for statutory mapping.");
      return;
    }

    setIsMapping(true);
    try {
      await createCaseProvisionMapping(caseId, payload);
      toast.success(`Mapped Section to case ${caseId}.`);
      setMappingTarget(null);
      await loadCaseProvisions();
      setActiveTab("mappings");
    } catch (err) {
      toast.error(describeError(err, "Failed to map provision to case"));
    } finally {
      setIsMapping(false);
    }
  };

  // =========================================================================
  // Workflow 5: Element Assessment Execution
  // =========================================================================
  const handleSaveElementAssessment = async (
    elementKey: string,
    payload: UpdateElementEvaluationRequest
  ) => {
    if (!caseId || !evaluatingElement) return;

    setIsEvaluating(true);
    try {
      await updateElementEvaluation(
        caseId,
        evaluatingElement.mappingId,
        elementKey,
        payload
      );
      toast.success(`Element ${elementKey} assessment updated.`);
      setEvaluatingElement(null);
      await loadCaseProvisions();
    } catch (err) {
      toast.error(describeError(err, "Failed to update element assessment"));
    } finally {
      setIsEvaluating(false);
    }
  };

  // =========================================================================
  // Workflow 6: Evidence Linking Execution
  // =========================================================================
  const handleLinkEvidence = async (payload: LinkElementEvidenceRequest) => {
    if (!caseId || !managingEvidence) return;

    setIsEvidenceLoading(true);
    try {
      const newLink = await linkElementEvidence(
        caseId,
        managingEvidence.mappingId,
        managingEvidence.elementKey,
        payload
      );

      // Append to local evidence links map
      const key = `${managingEvidence.mappingId}:${managingEvidence.elementKey}`;
      setEvidenceLinksMap((prev) => ({
        ...prev,
        [key]: [...(prev[key] || []), newLink],
      }));

      toast.success(`Evidence ${payload.evidenceId} linked to element.`);
      await loadCaseProvisions();
    } catch (err) {
      toast.error(describeError(err, "Failed to link evidence to element"));
      throw err;
    } finally {
      setIsEvidenceLoading(false);
    }
  };

  const handleUnlinkEvidence = async (linkId: string) => {
    if (!caseId || !managingEvidence) return;

    setIsEvidenceLoading(true);
    try {
      await unlinkElementEvidence(
        caseId,
        managingEvidence.mappingId,
        managingEvidence.elementKey,
        linkId
      );

      const key = `${managingEvidence.mappingId}:${managingEvidence.elementKey}`;
      setEvidenceLinksMap((prev) => ({
        ...prev,
        [key]: (prev[key] || []).filter((l) => l.linkId !== linkId),
      }));

      toast.success("Evidence unlinked from statutory element.");
      await loadCaseProvisions();
    } catch (err) {
      toast.error(describeError(err, "Failed to unlink evidence"));
    } finally {
      setIsEvidenceLoading(false);
    }
  };

  // =========================================================================
  // Workflow 7: Mapping Archival / Removal Execution
  // =========================================================================
  const handleConfirmDelete = async (mappingId: string, archiveOnly: boolean) => {
    if (!caseId) return;

    setIsDeleting(true);
    try {
      await deleteCaseProvisionMapping(caseId, mappingId, archiveOnly);
      if (archiveOnly) {
        toast.success("Statutory provision mapping archived.");
      } else {
        toast.success("Statutory provision mapping permanently removed.");
      }
      setDeletingMapping(null);
      await loadCaseProvisions();
    } catch (err) {
      toast.error(describeError(err, "Failed to remove mapping"));
    } finally {
      setIsDeleting(false);
    }
  };

  // Filtered case mappings
  const filteredProvisions = useMemo(() => {
    return provisions.filter(
      (p) => statusFilter === "ALL" || p.legalStatus === statusFilter
    );
  }, [provisions, statusFilter]);

  const toggleExpand = (mappingId: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(mappingId)) {
        next.delete(mappingId);
      } else {
        next.add(mappingId);
      }
      return next;
    });
  };

  return (
    <>
      <PageHeader
        title="Legal Mapping"
        meta={
          isLive ? (
            <Badge variant="verified">Live API</Badge>
          ) : (
            <Badge variant="warning">Preview Fixtures</Badge>
          )
        }
        showFixtureBadge={!isLive}
        description="Ground verified digital forensics telemetry and claims into statutory provisions of the Bharatiya Sakshya Adhiniyam 2023, IT Act 2000, and Bharatiya Nyaya Sanhita 2023."
      />

      <div className="space-y-5">
        {!isLive && <PreviewModuleNotice module="Legal Mapping" />}

        {/* Human-in-the-loop Statutory Governance Policy Notice */}
        <Notice tone="info" title="Human-in-the-loop Principle" icon={<Scale className="h-4 w-4" />}>
          {LEGAL_DISCLAIMER_TEXT}
        </Notice>

        {/* Primary View Navigation Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-2">
          <SegmentedControl<LegalTab>
            label="Legal Investigation Module View"
            value={activeTab}
            onChange={setActiveTab}
            options={[
              {
                value: "mappings",
                label: `Case Mappings (${provisions.length})`,
              },
              {
                value: "search",
                label: "Search & Discovery",
              },
              {
                value: "temporal",
                label: "Temporal Assessment",
              },
            ]}
          />

          {activeTab === "mappings" && (
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="xs"
                onClick={handleDiscoverSuggestions}
                loading={loadingSuggestions}
                disabled={!caseId}
              >
                <Sparkles className="h-3 w-3" aria-hidden="true" />
                Discover Suggestions
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                onClick={loadCaseProvisions}
                loading={loadingProvisions}
                title="Refresh case mappings"
                aria-label="Refresh case mappings"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            </div>
          )}
        </div>

        {/* ================================================================= */}
        {/* TAB 1: Case Mapped Provisions & Candidate Suggestions             */}
        {/* ================================================================= */}
        {activeTab === "mappings" && (
          <div className="space-y-5">
            {/* Filter Bar */}
            <Card className="flex flex-wrap items-center justify-between gap-3 p-3">
              <div className="flex items-center gap-2">
                <span className="text-2xs font-semibold text-text-secondary">Statutory Status:</span>
                <SegmentedControl<StatutoryFilter>
                  label="Filter by statutory status"
                  value={statusFilter}
                  onChange={setStatusFilter}
                  options={STATUTORY_FILTERS.map((f) => ({
                    value: f,
                    label:
                      f === "ALL"
                        ? "All"
                        : f.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()),
                  }))}
                />
              </div>

              <div className="flex items-center gap-2 text-2xs text-text-muted font-mono">
                <span>Active Case: {caseId || "None"}</span>
              </div>
            </Card>

            {/* Error State */}
            {provisionsError && (
              <ErrorState
                title="Failed to Load Case Provisions"
                message={provisionsError}
                onRetry={loadCaseProvisions}
              />
            )}

            {/* Loading State */}
            {loadingProvisions && !provisionsError && (
              <div className="space-y-3">
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-20 w-full" />
              </div>
            )}

            {/* Empty State */}
            {!loadingProvisions && !provisionsError && filteredProvisions.length === 0 && (
              <EmptyState
                icon={<Layers className="h-5 w-5" />}
                title="No Statutory Provisions Mapped"
                description={
                  <span>
                    No legal provisions have been mapped to case <strong>{caseId}</strong>.
                    Search the legal knowledge base or discover automated candidate suggestions.
                  </span>
                }
                actionLabel="Search Legal Provisions"
                onAction={() => setActiveTab("search")}
                action={
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleDiscoverSuggestions}
                    loading={loadingSuggestions}
                  >
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    Discover Suggestions
                  </Button>
                }
              />
            )}

            {/* Active Persisted Case Mappings List */}
            {!loadingProvisions && !provisionsError && filteredProvisions.length > 0 && (
              <div className="space-y-3">
                {filteredProvisions.map((item) => (
                  <CaseMappedProvisionCard
                    key={item.mappingId || item.provisionId}
                    item={item}
                    isExpanded={expandedIds.has(item.mappingId)}
                    onToggleExpand={() => toggleExpand(item.mappingId)}
                    onAssessElement={(mappingId, elementKey) => {
                      const elem = item.elements.find((e) => e.elementKey === elementKey);
                      if (elem) {
                        setEvaluatingElement({
                          mappingId,
                          element: elem,
                          provisionTitle: `${item.section} — ${item.act}`,
                        });
                      }
                    }}
                    onManageEvidence={(mappingId, elementKey) => {
                      const elem = item.elements.find((e) => e.elementKey === elementKey);
                      setManagingEvidence({
                        mappingId,
                        elementKey,
                        elementName: elem?.name || elementKey,
                      });
                    }}
                    onArchiveOrDelete={(provisionItem) => {
                      setDeletingMapping(provisionItem);
                    }}
                  />
                ))}
              </div>
            )}

            {/* Candidate Suggestions Section (if any discovered) */}
            {candidateSuggestions.length > 0 && (
              <div className="space-y-3 border-t border-border pt-4">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-status-warning" aria-hidden="true" />
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-text-primary">
                    Candidate Suggestions Discovered ({candidateSuggestions.length})
                  </h3>
                  <Badge variant="warning">Automated Recommendations</Badge>
                </div>

                <Notice
                  tone="warning"
                  title="Automated Heuristic Suggestions"
                  icon={<Sparkles className="h-4 w-4" />}
                >
                  Candidate suggestions are surfaced via case telemetry and claim alignment.
                  They do not become active case mappings until explicitly reviewed and mapped by an examiner.
                </Notice>

                <div className="space-y-3">
                  {candidateSuggestions.map((cand) => (
                    <div key={cand.provisionId} className="relative">
                      <CaseMappedProvisionCard
                        item={cand}
                        isExpanded={expandedIds.has(cand.provisionId)}
                        onToggleExpand={() => toggleExpand(cand.provisionId)}
                        readOnly
                      />
                      <div className="mt-2 flex justify-end">
                        <Button
                          variant="primary"
                          size="xs"
                          onClick={() => setMappingTarget(cand as any)}
                        >
                          <Plus className="h-3 w-3" aria-hidden="true" />
                          Confirm & Map to Case
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* ================================================================= */}
        {/* TAB 2: Statutory Search & Discovery                               */}
        {/* ================================================================= */}
        {activeTab === "search" && (
          <div className="space-y-5">
            {/* Search Query Form */}
            <Card className="p-4">
              <form onSubmit={handleSearch} className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative min-w-0 flex-1">
                    <Input
                      icon={<Search className="h-3.5 w-3.5" />}
                      placeholder='Search by citation (e.g. "BSA 63", "IT Act 66", "Section 65B") or factual keywords...'
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="text-xs"
                    />
                  </div>
                  <Button variant="primary" size="default" type="submit" loading={isSearching}>
                    <Search className="h-3.5 w-3.5" aria-hidden="true" />
                    Search Provisions
                  </Button>
                </div>

                {/* Optional Chronology Filters for Search */}
                <div className="grid grid-cols-1 gap-3 border-t border-border-subtle pt-3 text-2xs sm:grid-cols-2">
                  <div>
                    <label htmlFor="search-conduct-date" className="block text-text-muted">
                      Alleged Conduct Date (Optional)
                    </label>
                    <Input
                      id="search-conduct-date"
                      type="date"
                      value={searchConductDate}
                      onChange={(e) => setSearchConductDate(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>
                  <div>
                    <label htmlFor="search-proceeding-date" className="block text-text-muted">
                      Current Proceeding Date (Optional)
                    </label>
                    <Input
                      id="search-proceeding-date"
                      type="date"
                      value={searchProceedingDate}
                      onChange={(e) => setSearchProceedingDate(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>
                </div>
              </form>
            </Card>

            {/* Search Error */}
            {searchError && (
              <ErrorState title="Search Failed" message={searchError} />
            )}

            {/* Search Results Display */}
            <LegalSearchResults
              results={searchResults}
              loading={isSearching}
              onSelectProvision={handleInspectProvision}
              onMapProvision={(provision) => setMappingTarget(provision)}
            />
          </div>
        )}

        {/* ================================================================= */}
        {/* TAB 3: Temporal Assessment Calculator                             */}
        {/* ================================================================= */}
        {activeTab === "temporal" && (
          <div className="space-y-5">
            <Card className="p-4">
              <form onSubmit={handleAssessTemporal} className="space-y-4">
                <div className="border-b border-border-subtle pb-3">
                  <h3 className="text-sm font-semibold text-text-primary">
                    Statutory Temporal Assessment Tool
                  </h3>
                  <p className="mt-0.5 text-xs text-text-muted">
                    Evaluates statutory commencement timelines (e.g., BNSS/BSA 1 July 2024 repeal dates)
                    against case conduct dates, proceeding dates, and transitional saving clauses.
                  </p>
                </div>

                {temporalError && (
                  <p className="rounded bg-status-danger-bg p-2 text-2xs text-status-danger">
                    {temporalError}
                  </p>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="calc-legal-id" className="block text-2xs font-medium text-text-secondary">
                      Statutory Provision (Legal ID) <span className="text-status-danger">*</span>
                    </label>
                    <Select
                      id="calc-legal-id"
                      value={calcLegalId}
                      onChange={(e) => setCalcLegalId(e.target.value)}
                      className="mt-1 text-xs"
                    >
                      <option value="LEG-BSA-SEC-63">BSA, 2023 — Section 63 (Electronic Records Admissibility)</option>
                      <option value="LEG-IEA-SEC-65B">IEA, 1872 — Section 65B (Repealed / Historical)</option>
                      <option value="LEG-ITACT-SEC-66">IT Act, 2000 — Section 66 (Computer Related Offences)</option>
                      <option value="LEG-ITACT-SEC-66A">IT Act, 2000 — Section 66A (Judicially Struck Down)</option>
                      <option value="LEG-BNS-SEC-316">BNS, 2023 — Section 316 (Criminal Breach of Trust)</option>
                      <option value="LEG-IPC-SEC-409">IPC, 1860 — Section 409 (Repealed / Historical)</option>
                    </Select>
                  </div>

                  <div>
                    <label htmlFor="calc-proceeding-type" className="block text-2xs font-medium text-text-secondary">
                      Proceeding Type
                    </label>
                    <Select
                      id="calc-proceeding-type"
                      value={calcProceedingType}
                      onChange={(e) => setCalcProceedingType(e.target.value as ProceedingType)}
                      className="mt-1 text-xs"
                    >
                      <option value="INVESTIGATION">Investigation</option>
                      <option value="TRIAL">Trial</option>
                      <option value="INQUIRY">Inquiry</option>
                    </Select>
                  </div>

                  <div>
                    <label htmlFor="calc-conduct-date" className="block text-2xs font-medium text-text-secondary">
                      Alleged Conduct Date
                    </label>
                    <Input
                      id="calc-conduct-date"
                      type="date"
                      value={calcConductDate}
                      onChange={(e) => setCalcConductDate(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>

                  <div>
                    <label htmlFor="calc-institution-date" className="block text-2xs font-medium text-text-secondary">
                      Proceeding Institution Date
                    </label>
                    <Input
                      id="calc-institution-date"
                      type="date"
                      value={calcInstitutionDate}
                      onChange={(e) => setCalcInstitutionDate(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>

                  <div>
                    <label htmlFor="calc-proceeding-date" className="block text-2xs font-medium text-text-secondary">
                      Current Proceeding Date
                    </label>
                    <Input
                      id="calc-proceeding-date"
                      type="date"
                      value={calcProceedingDate}
                      onChange={(e) => setCalcProceedingDate(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>

                  <div className="flex items-center pt-5">
                    <label className="flex cursor-pointer items-center gap-2 text-xs text-text-primary">
                      <input
                        type="checkbox"
                        checked={calcPendingAtCommencement}
                        onChange={(e) => setCalcPendingAtCommencement(e.target.checked)}
                        className="rounded border-border text-accent focus:ring-accent"
                      />
                      <span>Proceeding was pending at commencement (1 July 2024)</span>
                    </label>
                  </div>
                </div>

                <div className="flex justify-end border-t border-border-subtle pt-3">
                  <Button variant="primary" size="default" type="submit" loading={isAssessingTemporal}>
                    <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                    Assess Temporal Applicability
                  </Button>
                </div>
              </form>
            </Card>

            {/* Temporal Result Display */}
            {temporalResult && (
              <TemporalAssessmentSummary
                temporalStatus={temporalResult.status}
                explanation={temporalResult.explanation}
                unresolvedFacts={temporalResult.unresolved_facts}
                conductDate={calcConductDate || null}
                proceedingDate={calcProceedingDate || null}
                proceedingInstitutionDate={calcInstitutionDate || null}
                pendingAtCommencement={calcPendingAtCommencement}
                judicialStatus={temporalResult.judicial_status}
                judicialInvalidationNote={temporalResult.judicial_invalidation_note}
                savingsProvisionsNote={temporalResult.savings_provisions_note}
                disclaimer={temporalResult.disclaimer}
              />
            )}
          </div>
        )}
      </div>

      {/* =================================================================== */}
      {/* MODAL 1: Global Provision Detail Inspector                          */}
      {/* =================================================================== */}
      <Dialog
        open={Boolean(inspectedProvision)}
        onClose={() => setInspectedProvision(null)}
        size="xl"
        title={inspectedProvision?.title || "Statutory Provision Detail"}
        description={
          inspectedProvision
            ? `${inspectedProvision.section} — ${inspectedProvision.act}`
            : undefined
        }
      >
        <GlobalProvisionDetail
          provision={inspectedProvision}
          loading={inspectingLoading}
          onClose={() => setInspectedProvision(null)}
          onMapToCase={(p) => {
            setInspectedProvision(null);
            setMappingTarget(p);
          }}
        />
      </Dialog>

      {/* =================================================================== */}
      {/* MODAL 2: Mapping Confirmation Dialog                                */}
      {/* =================================================================== */}
      <MapProvisionDialog
        open={Boolean(mappingTarget)}
        onClose={() => setMappingTarget(null)}
        provision={mappingTarget}
        onConfirm={handleConfirmMapping}
        loading={isMapping}
        initialConductDate={searchConductDate}
        initialProceedingDate={searchProceedingDate}
      />

      {/* =================================================================== */}
      {/* MODAL 3: Element Assessment Editor                                  */}
      {/* =================================================================== */}
      <ElementAssessmentEditor
        open={Boolean(evaluatingElement)}
        onClose={() => setEvaluatingElement(null)}
        element={evaluatingElement?.element || null}
        provisionTitle={evaluatingElement?.provisionTitle}
        onSave={handleSaveElementAssessment}
        saving={isEvaluating}
      />

      {/* =================================================================== */}
      {/* MODAL 4: Manage Evidence Linking Dialog                             */}
      {/* =================================================================== */}
      {managingEvidence && (
        <ManageEvidenceDialog
          open={Boolean(managingEvidence)}
          onClose={() => setManagingEvidence(null)}
          caseId={caseId}
          mappingId={managingEvidence.mappingId}
          elementKey={managingEvidence.elementKey}
          elementName={managingEvidence.elementName}
          links={
            evidenceLinksMap[`${managingEvidence.mappingId}:${managingEvidence.elementKey}`] || []
          }
          onLink={handleLinkEvidence}
          onUnlink={handleUnlinkEvidence}
          loading={isEvidenceLoading}
        />
      )}

      {/* =================================================================== */}
      {/* MODAL 5: Delete / Archive Confirmation Dialog                       */}
      {/* =================================================================== */}
      <DeleteProvisionDialog
        open={Boolean(deletingMapping)}
        onClose={() => setDeletingMapping(null)}
        item={deletingMapping}
        onConfirm={handleConfirmDelete}
        loading={isDeleting}
      />
    </>
  );
}
