import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("Forensic Legal UI Components & Presentation Tests (Milestone B4.3.5.4 Phase 2 Step 3)", () => {
  // =========================================================================
  // 1. Canonical Legal Status Metadata & Badges
  // =========================================================================
  describe("1. Canonical Legal Status Presentation", () => {
    test("getLegalStatusMeta maps IN_FORCE to verified variant with correct label", async () => {
      const { getLegalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getLegalStatusMeta("IN_FORCE");
      assert.equal(meta.label, "In Force");
      assert.equal(meta.variant, "verified");
      assert.ok(meta.description.includes("active"));
    });

    test("getLegalStatusMeta maps STRUCK_DOWN to danger variant", async () => {
      const { getLegalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getLegalStatusMeta("STRUCK_DOWN");
      assert.equal(meta.label, "Struck Down");
      assert.equal(meta.variant, "danger");
      assert.ok(meta.description.includes("unconstitutional") || meta.description.includes("void"));
    });

    test("getLegalStatusMeta maps SUPERSEDED to warning variant", async () => {
      const { getLegalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getLegalStatusMeta("SUPERSEDED");
      assert.equal(meta.label, "Superseded");
      assert.equal(meta.variant, "warning");
      assert.ok(meta.description.includes("repealed and replaced"));
    });

    test("getLegalStatusMeta maps REPEALED to neutral variant", async () => {
      const { getLegalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getLegalStatusMeta("REPEALED");
      assert.equal(meta.label, "Repealed");
      assert.equal(meta.variant, "neutral");
    });

    test("getLegalStatusMeta gracefully handles unknown and null statuses", async () => {
      const { getLegalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const nullMeta = getLegalStatusMeta(null);
      assert.equal(nullMeta.label, "Unknown Status");
      assert.equal(nullMeta.variant, "neutral");

      const customMeta = getLegalStatusMeta("CUSTOM_STATUS");
      assert.equal(customMeta.label, "CUSTOM STATUS");
      assert.equal(customMeta.variant, "neutral");
    });
  });

  // =========================================================================
  // 2. Canonical Temporal Assessment Status Presentation
  // =========================================================================
  describe("2. Canonical Temporal Assessment Status Presentation", () => {
    test("getTemporalStatusMeta maps all 6 canonical temporal values", async () => {
      const { getTemporalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");

      // 1. CURRENT_IN_FORCE
      const inForce = getTemporalStatusMeta("CURRENT_IN_FORCE");
      assert.equal(inForce.label, "Current In Force");
      assert.equal(inForce.variant, "verified");

      // 2. HISTORICAL_SUPERSEDED
      const histSup = getTemporalStatusMeta("HISTORICAL_SUPERSEDED");
      assert.equal(histSup.label, "Historical (Superseded)");
      assert.equal(histSup.variant, "warning");

      // 3. HISTORICAL_STRUCK_DOWN
      const histStruck = getTemporalStatusMeta("HISTORICAL_STRUCK_DOWN");
      assert.equal(histStruck.label, "Historical (Struck Down)");
      assert.equal(histStruck.variant, "danger");

      // 4. NOT_COMMENCED_ON_DATE
      const notComm = getTemporalStatusMeta("NOT_COMMENCED_ON_DATE");
      assert.equal(notComm.label, "Not Commenced On Date");
      assert.equal(notComm.variant, "neutral");

      // 5. UNRESOLVED_TRANSITIONAL
      const trans = getTemporalStatusMeta("UNRESOLVED_TRANSITIONAL");
      assert.equal(trans.label, "Unresolved Transitional");
      assert.equal(trans.variant, "warning");

      // 6. HUMAN_REVIEW_REQUIRED
      const human = getTemporalStatusMeta("HUMAN_REVIEW_REQUIRED");
      assert.equal(human.label, "Human Review Required");
      assert.equal(human.variant, "human");
    });

    test("getTemporalStatusMeta handles null or unassessed temporal status", async () => {
      const { getTemporalStatusMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getTemporalStatusMeta(null);
      assert.equal(meta.label, "Temporal Not Assessed");
      assert.equal(meta.variant, "neutral");
    });
  });

  // =========================================================================
  // 3. Statutory Element Assessment Status & Category Presentation
  // =========================================================================
  describe("3. Statutory Element Assessment Presentation", () => {
    test("getElementAssessmentMeta maps all 4 canonical assessment statuses", async () => {
      const { getElementAssessmentMeta } = await import("../src/components/legal/legalHelpers.ts");

      const sup = getElementAssessmentMeta("SUPPORTED");
      assert.equal(sup.label, "Supported");
      assert.equal(sup.variant, "verified");

      const cont = getElementAssessmentMeta("CONTRADICTED");
      assert.equal(cont.label, "Contradicted");
      assert.equal(cont.variant, "danger");

      const insuff = getElementAssessmentMeta("INSUFFICIENT_EVIDENCE");
      assert.equal(insuff.label, "Insufficient Evidence");
      assert.equal(insuff.variant, "warning");

      const notAss = getElementAssessmentMeta("NOT_ASSESSED");
      assert.equal(notAss.label, "Not Assessed");
      assert.equal(notAss.variant, "neutral");
    });

    test("getElementCategoryLabel formats legal categories with human-readable labels", async () => {
      const { getElementCategoryLabel } = await import("../src/components/legal/legalHelpers.ts");

      assert.equal(getElementCategoryLabel("ACTUS_REUS"), "Actus Reus (Physical Act)");
      assert.equal(getElementCategoryLabel("MENS_REA"), "Mens Rea (Mental State)");
      assert.equal(getElementCategoryLabel("TECHNICAL_CONDITION"), "Technical Condition");
      assert.equal(getElementCategoryLabel("PROCEDURAL"), "Procedural Requirement");
      assert.equal(getElementCategoryLabel("JURISDICTIONAL"), "Jurisdictional Ground");
      assert.equal(getElementCategoryLabel("EVIDENTIARY"), "Evidentiary Requirement");
      assert.equal(getElementCategoryLabel(null), "General Requirement");
    });
  });

  // =========================================================================
  // 4. Evidence Link Roles & Directionality
  // =========================================================================
  describe("4. Evidence Link Roles Presentation", () => {
    test("getEvidenceRoleMeta returns verified variant for SUPPORTING role", async () => {
      const { getEvidenceRoleMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getEvidenceRoleMeta("SUPPORTING");
      assert.equal(meta.label, "Supporting");
      assert.equal(meta.variant, "verified");
    });

    test("getEvidenceRoleMeta returns danger variant for CONTRADICTING role", async () => {
      const { getEvidenceRoleMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getEvidenceRoleMeta("CONTRADICTING");
      assert.equal(meta.label, "Contradicting");
      assert.equal(meta.variant, "danger");
    });

    test("getEvidenceRoleMeta returns neutral variant for CONTEXTUAL role", async () => {
      const { getEvidenceRoleMeta } = await import("../src/components/legal/legalHelpers.ts");
      const meta = getEvidenceRoleMeta("CONTEXTUAL");
      assert.equal(meta.label, "Contextual");
      assert.equal(meta.variant, "neutral");
    });
  });

  // =========================================================================
  // 5. Suggestion vs. Persisted Mapping Discrimination
  // =========================================================================
  describe("5. Suggestion vs Persisted Mapping Distinction", () => {
    test("isDiscoveryCandidate accurately distinguishes candidates from manual mappings", async () => {
      const { isDiscoveryCandidate, isPersistedMapping } = await import(
        "../src/components/legal/legalHelpers.ts"
      );

      const candidateItem = {
        provisionId: "LEG-BSA-63",
        mappingId: "",
        legalVersionId: "LEG-BSA-63-V1",
        corpusVersion: "1.0.0",
        act: "Bharatiya Sakshya Adhiniyam, 2023",
        section: "Section 63",
        title: "Admissibility of electronic records",
        description: "",
        legalStatus: "IN_FORCE",
        coverageSummary: "",
        caveatNotes: "",
        lastReviewed: "2026-01-01T00:00:00Z",
        mappingSource: "DISCOVERY_CANDIDATE",
        mappingStatus: "ACTIVE",
        elements: [],
        temporalUnresolvedFacts: [],
      };

      assert.equal(isDiscoveryCandidate(candidateItem), true);
      assert.equal(isPersistedMapping(candidateItem), false, "Candidate with empty mappingId must not be considered persisted mapping");

      const persistedItem = {
        ...candidateItem,
        mappingId: "MAP-BSA-001",
        mappingSource: "MANUAL_EXAMINER",
        mappingStatus: "ACTIVE",
      };

      assert.equal(isDiscoveryCandidate(persistedItem), false);
      assert.equal(isPersistedMapping(persistedItem), true);
    });

    test("isPersistedMapping returns false for ARCHIVED mappings", async () => {
      const { isPersistedMapping } = await import("../src/components/legal/legalHelpers.ts");

      const archivedItem = {
        provisionId: "LEG-BSA-63",
        mappingId: "MAP-BSA-001",
        legalVersionId: "LEG-BSA-63-V1",
        corpusVersion: "1.0.0",
        act: "Bharatiya Sakshya Adhiniyam, 2023",
        section: "Section 63",
        title: "Admissibility of electronic records",
        description: "",
        legalStatus: "IN_FORCE",
        coverageSummary: "",
        caveatNotes: "",
        lastReviewed: "2026-01-01T00:00:00Z",
        mappingSource: "MANUAL_EXAMINER",
        mappingStatus: "ARCHIVED",
        elements: [],
        temporalUnresolvedFacts: [],
      };

      assert.equal(isPersistedMapping(archivedItem), false, "Archived mappings must not be treated as active persisted mappings");
    });
  });

  // =========================================================================
  // 6. Mapping Request Validation Logic (MapProvisionDialog)
  // =========================================================================
  describe("6. Mapping Request Validation", () => {
    test("validateMappingRequest accepts valid payload with conduct and proceeding dates", async () => {
      const { validateMappingRequest } = await import("../src/components/legal/legalHelpers.ts");

      const payload = {
        legalId: "LEG-BSA-63",
        relevanceScore: 0.95,
        conductDate: "2024-08-15",
        proceedingDate: "2024-09-01",
        proceedingInstitutionDate: "2024-08-20",
        pendingAtCommencement: false,
        proceedingType: "INVESTIGATION",
      };

      const result = validateMappingRequest(payload);
      assert.equal(result.valid, true);
      assert.deepEqual(result.errors, {});
    });

    test("validateMappingRequest rejects missing legalId", async () => {
      const { validateMappingRequest } = await import("../src/components/legal/legalHelpers.ts");

      const payload = {
        legalId: "",
        relevanceScore: 0.9,
      };

      const result = validateMappingRequest(payload);
      assert.equal(result.valid, false);
      assert.ok(result.errors.legalId);
    });

    test("validateMappingRequest validates relevanceScore bounds [0.0, 1.0]", async () => {
      const { validateMappingRequest } = await import("../src/components/legal/legalHelpers.ts");

      const invalidNegative = validateMappingRequest({
        legalId: "LEG-1",
        relevanceScore: -0.1,
      });
      assert.equal(invalidNegative.valid, false);
      assert.ok(invalidNegative.errors.relevanceScore);

      const invalidHigh = validateMappingRequest({
        legalId: "LEG-1",
        relevanceScore: 1.5,
      });
      assert.equal(invalidHigh.valid, false);
      assert.ok(invalidHigh.errors.relevanceScore);
    });

    test("validateMappingRequest enforces YYYY-MM-DD date format", async () => {
      const { validateMappingRequest } = await import("../src/components/legal/legalHelpers.ts");

      const invalidDate = validateMappingRequest({
        legalId: "LEG-1",
        conductDate: "15/08/2024",
      });
      assert.equal(invalidDate.valid, false);
      assert.ok(invalidDate.errors.conductDate);
    });
  });

  // =========================================================================
  // 7. Human Review Required Indicators & Neutral Disclaimers
  // =========================================================================
  describe("7. Disclaimers & Human Review Principles", () => {
    test("Statutory neutral disclaimers clearly preclude judicial guilt determination", async () => {
      const { LEGAL_DISCLAIMER_TEXT, TEMPORAL_DISCLAIMER_TEXT, HUMAN_REVIEW_DISCLAIMER } =
        await import("../src/components/legal/legalHelpers.ts");

      assert.ok(LEGAL_DISCLAIMER_TEXT.includes("does not execute judicial admissibility determinations or establish guilt"));
      assert.ok(TEMPORAL_DISCLAIMER_TEXT.includes("does not constitute formal judicial interpretation"));
      assert.ok(HUMAN_REVIEW_DISCLAIMER.includes("cannot establish mens rea"));
    });

    test("formatScorePercent formats numeric scores and handles nulls", async () => {
      const { formatScorePercent } = await import("../src/components/legal/legalHelpers.ts");

      assert.equal(formatScorePercent(0.95), "95%");
      assert.equal(formatScorePercent(0), "0%");
      assert.equal(formatScorePercent(1), "100%");
      assert.equal(formatScorePercent(null), "N/A");
      assert.equal(formatScorePercent(undefined), "N/A");
      assert.equal(formatScorePercent(NaN), "N/A");
    });
  });

  // =========================================================================
  // 8. Component Module Structure & Exports Contract
  // =========================================================================
  describe("8. Component Module Exports Contract", () => {
    test("index.ts and component files declare all required components and helpers", async () => {
      const fs = await import("node:fs");
      const path = await import("node:path");
      const url = await import("node:url");

      const __dirname = path.dirname(url.fileURLToPath(import.meta.url));
      const legalDir = path.resolve(__dirname, "../src/components/legal");
      const indexPath = path.join(legalDir, "index.ts");

      assert.ok(fs.existsSync(indexPath), "index.ts must exist");
      const indexContent = fs.readFileSync(indexPath, "utf8");

      // Verify all 9 required components are re-exported
      const requiredComponents = [
        "LegalSearchResults",
        "GlobalProvisionDetail",
        "TemporalAssessmentSummary",
        "CaseMappedProvisionCard",
        "StatutoryElementList",
        "ElementAssessmentEditor",
        "LinkedEvidenceList",
        "MapProvisionDialog",
        "DeleteProvisionDialog",
        "ManageEvidenceDialog",
      ];

      for (const comp of requiredComponents) {
        assert.ok(
          indexContent.includes(comp),
          `index.ts must export component ${comp}`
        );
        const compPath = path.join(legalDir, `${comp}.tsx`);
        assert.ok(fs.existsSync(compPath), `${comp}.tsx must exist on disk`);
      }

      // Verify all 3 badge components are re-exported
      const requiredBadges = [
        "LegalStatusBadge",
        "LegalTemporalBadge",
        "ElementAssessmentBadge",
      ];

      for (const badge of requiredBadges) {
        assert.ok(
          indexContent.includes(badge),
          `index.ts must export badge ${badge}`
        );
        const badgePath = path.join(legalDir, `${badge}.tsx`);
        assert.ok(fs.existsSync(badgePath), `${badge}.tsx must exist on disk`);
      }

      // Verify presentation helpers are exported
      const helpers = await import("../src/components/legal/legalHelpers.ts");
      assert.equal(typeof helpers.getLegalStatusMeta, "function");
      assert.equal(typeof helpers.getTemporalStatusMeta, "function");
      assert.equal(typeof helpers.getElementAssessmentMeta, "function");
      assert.equal(typeof helpers.getEvidenceRoleMeta, "function");
      assert.equal(typeof helpers.getElementCategoryLabel, "function");
      assert.equal(typeof helpers.isDiscoveryCandidate, "function");
      assert.equal(typeof helpers.isPersistedMapping, "function");
      assert.equal(typeof helpers.validateMappingRequest, "function");
    });
  });
});
