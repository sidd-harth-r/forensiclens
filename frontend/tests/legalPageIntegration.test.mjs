import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("Forensic LegalPage Workflow Integration Tests (Milestone B4.3.5.4 Phase 2 Step 4)", () => {
  const mockProvisionItem = (
    mappingId = "MAP-001",
    section = "Section 63",
    status = "IN_FORCE",
    source = "MANUAL_EXAMINER"
  ) => ({
    provisionId: "LEG-BSA-SEC-63",
    mappingId,
    legalVersionId: "LEG-BSA-SEC-63-V1",
    corpusVersion: "1.0.0",
    act: "Bharatiya Sakshya Adhiniyam, 2023",
    section,
    title: "Admissibility of electronic records",
    description: "Governs admissibility of secondary electronic records produced by computer systems.",
    legalStatus: status,
    caseTemporalStatus: "CURRENT_IN_FORCE",
    temporalProceedingDate: "2024-09-01",
    temporalProceedingType: "INVESTIGATION",
    temporalConductDate: "2024-08-15",
    temporalProceedingInstitutionDate: "2024-08-20",
    temporalPendingAtCommencement: false,
    temporalExplanation: "Conduct occurred after 1 July 2024 commencement; BSA Section 63 governs.",
    temporalUnresolvedFacts: [],
    relevanceScore: 0.96,
    coverageSummary: "Certificate requirements satisfied via SHA-256 evidence hashing.",
    caveatNotes: "Potentially relevant provision. Application requires human judgment by legal counsel.",
    lastReviewed: "2026-01-01T00:00:00Z",
    mappingSource: source,
    mappingStatus: "ACTIVE",
    elements: [
      {
        elementId: "CLE_001",
        elementKey: "BSA63-E1",
        name: "Device custody and operational integrity",
        description: "The computer was operating properly during the relevant period.",
        covered: true,
        assessmentStatus: "SUPPORTED",
        notes: "Unbroken syslog service timelines verified.",
        category: "TECHNICAL_CONDITION",
        requiresHumanJudgment: false,
        ordinal: 1,
        evidenceCount: 2,
      },
      {
        elementId: "CLE_002",
        elementKey: "BSA63-E2",
        name: "Mens rea or intent verification",
        description: "Intentional unauthorized access under color of right.",
        covered: false,
        assessmentStatus: "NOT_ASSESSED",
        notes: null,
        category: "MENS_REA",
        requiresHumanJudgment: true,
        ordinal: 2,
        evidenceCount: 0,
      },
    ],
  });

  // =========================================================================
  // 1. Initial Rendering & Active Case Loading
  // =========================================================================
  describe("1. Initial Rendering & Active Case Loading", () => {
    test("loads active case mappings via GET /api/cases/{caseId}/legal/provisions", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";
      let requestedMethod = "";

      try {
        globalThis.fetch = async (url, init) => {
          requestedUrl = String(url);
          requestedMethod = init?.method || "GET";

          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-3E876C3B",
              provisions: [mockProvisionItem("MAP-001")],
              totalCount: 1,
            }),
          };
        };

        const { getCaseLegalProvisions } = await import("../src/services/legal.ts");
        const res = await getCaseLegalProvisions("CASE-3E876C3B", "ALL", { apiMode: true });

        assert.equal(requestedMethod, "GET");
        assert.ok(requestedUrl.includes("/api/cases/CASE-3E876C3B/legal/provisions"));
        assert.equal(res.caseId, "CASE-3E876C3B");
        assert.equal(res.provisions.length, 1);
        assert.equal(res.provisions[0].mappingId, "MAP-001");
      } finally {
        globalThis.fetch = originalFetch;
      }
    });

    test("handles unmapped case gracefully with empty list and zero count", async () => {
      const originalFetch = globalThis.fetch;
      try {
        globalThis.fetch = async () => ({
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-EMPTY",
            provisions: [],
            totalCount: 0,
          }),
        });

        const { getCaseLegalProvisions } = await import("../src/services/legal.ts");
        const res = await getCaseLegalProvisions("CASE-EMPTY", "ALL", { apiMode: true });

        assert.equal(res.provisions.length, 0);
        assert.equal(res.totalCount, 0);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 2. Provision Search & Exact / Discovery Candidate Segregation
  // =========================================================================
  describe("2. Provision Search & Retrieval Segregation", () => {
    test("searchLegalProvisions segregates deterministic citations from discovery candidates", async () => {
      const originalFetch = globalThis.fetch;
      let sentPayload = null;

      try {
        globalThis.fetch = async (url, init) => {
          sentPayload = init?.body ? JSON.parse(init.body) : null;

          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              raw_query: "BSA 63",
              conduct_date: "2024-08-15",
              proceeding_date: "2024-09-01",
              citation_match: {
                is_exact_match: true,
                matched_act_alias: "BSA",
                canonical_act: "Bharatiya Sakshya Adhiniyam, 2023",
                matched_section: "63",
                is_ambiguous: false,
                ambiguity_candidates: [],
              },
              exact_citation_matches: [
                {
                  legal_id: "LEG-BSA-SEC-63",
                  act_name: "Bharatiya Sakshya Adhiniyam, 2023",
                  section_number: "63",
                  matched_alias: "BSA",
                  title: "Admissibility of electronic records",
                  text: "Official statutory text...",
                  status: "IN_FORCE",
                  classification: "EVIDENTIARY",
                  statutory_version: "1.0",
                  source_uri: "gazette://bsa/sec63",
                  source_hash: "hash123",
                  retrieval_method: "EXACT_CITATION_PARSER",
                  temporal_assessment: "CURRENT_IN_FORCE",
                  temporal_explanation: "In force on conduct date.",
                  unresolved_facts: [],
                  judicial_status: "VALID",
                },
              ],
              discovery_candidates: [
                {
                  legal_id: "LEG-ITACT-SEC-66",
                  legal_version_id: "LEG-ITACT-SEC-66-V1",
                  act_name: "Information Technology Act, 2000",
                  section_number: "66",
                  heading: "Computer Related Offences",
                  statutory_text: "Text of Section 66...",
                  statutory_status: "IN_FORCE",
                  classification: "SUBSTANTIVE_CRIMINAL",
                  applicable_version: "1.0",
                  temporal_assessment: "CURRENT_IN_FORCE",
                  unresolved_facts: [],
                  judicial_status: "VALID",
                  source_uri: "gazette://itact/sec66",
                  source_hash: "hash456",
                  source_doc_id: "DOC-ITACT",
                  corpus_version: "1.0.0",
                  elements: [],
                  retrieval_method: "HYBRID_FUSION_RRF",
                  rrf_score: 0.032,
                },
              ],
              total_candidates_found: 2,
              unresolved_legal_questions: [],
              provenance: {},
            }),
          };
        };

        const { searchLegalProvisions } = await import("../src/services/legal.ts");
        const res = await searchLegalProvisions({
          raw_query: "BSA 63",
          conduct_date: "2024-08-15",
          proceeding_date: "2024-09-01",
        });

        assert.equal(sentPayload.raw_query, "BSA 63");
        assert.equal(sentPayload.conduct_date, "2024-08-15");
        assert.equal(res.exact_citation_matches.length, 1);
        assert.equal(res.exact_citation_matches[0].retrieval_method, "EXACT_CITATION_PARSER");
        assert.equal(res.discovery_candidates.length, 1);
        assert.equal(res.discovery_candidates[0].retrieval_method, "HYBRID_FUSION_RRF");
        assert.equal(res.discovery_candidates[0].rrf_score, 0.032);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 3. Provision Inspection & Cryptographic Provenance
  // =========================================================================
  describe("3. Provision Inspection & Cryptographic Provenance", () => {
    test("getLegalProvisionDetails retrieves canonical text and cryptographic hashes", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";

      try {
        globalThis.fetch = async (url) => {
          requestedUrl = String(url);
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              legal_id: "LEG-BSA-SEC-63",
              act: "Bharatiya Sakshya Adhiniyam, 2023",
              section: "Section 63",
              title: "Admissibility of electronic records",
              text: "Notwithstanding anything contained in this Act, any information contained in an electronic record...",
              status: "IN_FORCE",
              classification: "EVIDENTIARY",
              statutory_version: "1.0",
              corpus_version: "1.0.0",
              source_uri: "gazette://bsa/2023/act-47",
              source_hash: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
              source_doc_id: "DOC-BSA-2023",
              source_document_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
              judicial_status: "VALID",
              elements: [
                {
                  element_key: "BSA63-E1",
                  description: "Device operational integrity",
                  category: "TECHNICAL_CONDITION",
                  requires_human_judgment: false,
                  is_observable: true,
                  ordinal: 1,
                },
              ],
            }),
          };
        };

        const { getLegalProvisionDetails } = await import("../src/services/legal.ts");
        const res = await getLegalProvisionDetails("LEG-BSA-SEC-63");

        assert.ok(requestedUrl.endsWith("/api/legal/provisions/LEG-BSA-SEC-63"));
        assert.equal(res.legal_id, "LEG-BSA-SEC-63");
        assert.equal(res.source_document_sha256, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert.equal(res.elements.length, 1);
        assert.equal(res.elements[0].requires_human_judgment, false);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 4. Temporal Assessment Calculator
  // =========================================================================
  describe("4. Temporal Assessment Execution", () => {
    test("assessTemporalStatus submits chronological inputs and returns status and disclaimer", async () => {
      const originalFetch = globalThis.fetch;
      let sentPayload = null;

      try {
        globalThis.fetch = async (url, init) => {
          sentPayload = init?.body ? JSON.parse(init.body) : null;
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              legal_id: "LEG-BSA-SEC-63",
              status: "CURRENT_IN_FORCE",
              explanation: "Conduct occurred after 1 July 2024 repeal of IEA 1872; BSA Section 63 is active.",
              unresolved_facts: [],
              judicial_status: "VALID",
              disclaimer: "Temporal assessment is an automated heuristic. It does not constitute formal judicial interpretation.",
            }),
          };
        };

        const { assessTemporalStatus } = await import("../src/services/legal.ts");
        const res = await assessTemporalStatus({
          legal_id: "LEG-BSA-SEC-63",
          conduct_date: "2024-08-15",
          proceeding_date: "2024-09-01",
          pending_at_commencement: false,
        });

        assert.equal(sentPayload.legal_id, "LEG-BSA-SEC-63");
        assert.equal(sentPayload.conduct_date, "2024-08-15");
        assert.equal(res.status, "CURRENT_IN_FORCE");
        assert.ok(res.disclaimer.includes("automated heuristic"));
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 5. Existing Mappings & Candidate Suggestions Discrimination
  // =========================================================================
  describe("5. Candidate Suggestions vs Persisted Mappings", () => {
    test("suggestCaseLegalProvisions surfaces candidate provisions with DISCOVERY_CANDIDATE source", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";

      try {
        globalThis.fetch = async (url) => {
          requestedUrl = String(url);
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-3E876C3B",
              suggestions: [
                mockProvisionItem("MAP-SUG-1", "Section 66", "IN_FORCE", "DISCOVERY_CANDIDATE"),
              ],
              totalCount: 1,
            }),
          };
        };

        const { suggestCaseLegalProvisions } = await import("../src/services/legal.ts");
        const res = await suggestCaseLegalProvisions("CASE-3E876C3B", 5, { apiMode: true });

        assert.ok(requestedUrl.includes("/api/cases/CASE-3E876C3B/legal/suggest?limit=5"));
        assert.equal(res.suggestions.length, 1);
        assert.equal(res.suggestions[0].mappingSource, "DISCOVERY_CANDIDATE");
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 6. Explicit Mapping Confirmation
  // =========================================================================
  describe("6. Case Mapping Creation Workflow", () => {
    test("createCaseProvisionMapping sends POST with examiner header and frozen metadata", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";
      let sentHeaders = null;
      let sentPayload = null;

      try {
        globalThis.fetch = async (url, init) => {
          requestedUrl = String(url);
          sentHeaders = init?.headers;
          sentPayload = init?.body ? JSON.parse(init.body) : null;

          return {
            ok: true,
            status: 201,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => mockProvisionItem("MAP-NEW-001"),
          };
        };

        const { createCaseProvisionMapping } = await import("../src/services/legal.ts");
        const res = await createCaseProvisionMapping(
          "CASE-3E876C3B",
          {
            legalId: "LEG-BSA-SEC-63",
            conductDate: "2024-08-15",
            proceedingDate: "2024-09-01",
            proceedingInstitutionDate: "2024-08-20",
            pendingAtCommencement: false,
            relevanceScore: 0.95,
            caveatNotes: "Examiner confirmed alignment with syslog evidence.",
            mappingSource: "MANUAL_EXAMINER",
          },
          { apiMode: true }
        );

        assert.ok(requestedUrl.endsWith("/api/cases/CASE-3E876C3B/legal/provisions"));
        assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-1", "Mutation must attach X-Examiner-Id header");
        assert.equal(sentPayload.legalId, "LEG-BSA-SEC-63");
        assert.equal(sentPayload.conductDate, "2024-08-15");
        assert.equal(res.mappingId, "MAP-NEW-001");
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 7. Element Assessment Submission
  // =========================================================================
  describe("7. Element Assessment Submission Workflow", () => {
    test("updateElementEvaluation sends PUT with updated finding and examiner notes", async () => {
      const originalFetch = globalThis.fetch;
      let sentMethod = "";
      let sentHeaders = null;
      let sentPayload = null;

      try {
        globalThis.fetch = async (url, init) => {
          sentMethod = init?.method || "GET";
          sentHeaders = init?.headers;
          sentPayload = init?.body ? JSON.parse(init.body) : null;

          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              elementId: "CLE_002",
              elementKey: "BSA63-E2",
              name: "Mens rea verification",
              description: "Intentional unauthorized access.",
              covered: true,
              assessmentStatus: "SUPPORTED",
              notes: "Corroborated by credential dumping logs.",
              category: "MENS_REA",
              requiresHumanJudgment: true,
              ordinal: 2,
              evidenceCount: 1,
            }),
          };
        };

        const { updateElementEvaluation } = await import("../src/services/legal.ts");
        const res = await updateElementEvaluation(
          "CASE-3E876C3B",
          "MAP-001",
          "BSA63-E2",
          {
            assessmentStatus: "SUPPORTED",
            assessmentNotes: "Corroborated by credential dumping logs.",
          },
          { apiMode: true }
        );

        assert.equal(sentMethod, "PUT");
        assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-1");
        assert.equal(sentPayload.assessmentStatus, "SUPPORTED");
        assert.equal(sentPayload.assessmentNotes, "Corroborated by credential dumping logs.");
        assert.equal(res.assessmentStatus, "SUPPORTED");
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 8. Evidence Linking & Unlinking Workflows
  // =========================================================================
  describe("8. Evidence Linking & Unlinking Workflows", () => {
    test("linkElementEvidence grounds element with directional role and metadata", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";
      let sentMethod = "";
      let sentHeaders = null;
      let sentPayload = null;

      try {
        globalThis.fetch = async (url, init) => {
          requestedUrl = String(url);
          sentMethod = init?.method || "GET";
          sentHeaders = init?.headers;
          sentPayload = init?.body ? JSON.parse(init.body) : null;

          return {
            ok: true,
            status: 201,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              linkId: "LNK-001",
              caseId: "CASE-3E876C3B",
              evaluationId: "CLE_001",
              evidenceId: "EV-2026-001",
              claimId: "CLM-001",
              eventId: "EVT-1002",
              rawRecordId: "RAW-504",
              role: "SUPPORTING",
              relevanceExplanation: "Device integrity log matches Section 63 requirements.",
              createdAt: "2026-01-15T10:00:00Z",
              createdBy: "EXAMINER-1",
            }),
          };
        };

        const { linkElementEvidence } = await import("../src/services/legal.ts");
        const res = await linkElementEvidence(
          "CASE-3E876C3B",
          "MAP-001",
          "BSA63-E1",
          {
            evidenceId: "EV-2026-001",
            claimId: "CLM-001",
            eventId: "EVT-1002",
            rawRecordId: "RAW-504",
            role: "SUPPORTING",
            relevanceExplanation: "Device integrity log matches Section 63 requirements.",
          },
          { apiMode: true }
        );

        assert.equal(sentMethod, "POST");
        assert.ok(requestedUrl.includes("/provisions/MAP-001/elements/BSA63-E1/evidence"));
        assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-1");
        assert.equal(sentPayload.evidenceId, "EV-2026-001");
        assert.equal(sentPayload.role, "SUPPORTING");
        assert.equal(res.linkId, "LNK-001");
      } finally {
        globalThis.fetch = originalFetch;
      }
    });

    test("unlinkElementEvidence removes evidence grounding link via DELETE", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";
      let sentMethod = "";
      let sentHeaders = null;

      try {
        globalThis.fetch = async (url, init) => {
          requestedUrl = String(url);
          sentMethod = init?.method || "GET";
          sentHeaders = init?.headers;

          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              unlinked: true,
              linkId: "LNK-001",
            }),
          };
        };

        const { unlinkElementEvidence } = await import("../src/services/legal.ts");
        const res = await unlinkElementEvidence(
          "CASE-3E876C3B",
          "MAP-001",
          "BSA63-E1",
          "LNK-001",
          { apiMode: true }
        );

        assert.equal(sentMethod, "DELETE");
        assert.ok(requestedUrl.endsWith("/elements/BSA63-E1/evidence/LNK-001"));
        assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-1");
        assert.equal(res.unlinked, true);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 9. Archival vs. Permanent Delete Workflows
  // =========================================================================
  describe("9. Archival vs Permanent Deletion Workflows", () => {
    test("deleteCaseProvisionMapping with archiveOnly=true soft-archives mapping", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";
      let sentMethod = "";

      try {
        globalThis.fetch = async (url, init) => {
          requestedUrl = String(url);
          sentMethod = init?.method || "GET";

          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              archived: true,
              mappingId: "MAP-001",
            }),
          };
        };

        const { deleteCaseProvisionMapping } = await import("../src/services/legal.ts");
        const res = await deleteCaseProvisionMapping(
          "CASE-3E876C3B",
          "MAP-001",
          true,
          { apiMode: true }
        );

        assert.equal(sentMethod, "DELETE");
        assert.ok(requestedUrl.includes("/provisions/MAP-001?archive_only=true"));
        assert.equal(res.archived, true);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });

    test("deleteCaseProvisionMapping with archiveOnly=false permanently deletes mapping", async () => {
      const originalFetch = globalThis.fetch;
      let requestedUrl = "";

      try {
        globalThis.fetch = async (url) => {
          requestedUrl = String(url);
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              deleted: true,
              mappingId: "MAP-001",
            }),
          };
        };

        const { deleteCaseProvisionMapping } = await import("../src/services/legal.ts");
        const res = await deleteCaseProvisionMapping(
          "CASE-3E876C3B",
          "MAP-001",
          false,
          { apiMode: true }
        );

        assert.ok(requestedUrl.includes("/provisions/MAP-001?archive_only=false"));
        assert.equal(res.deleted, true);
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  });

  // =========================================================================
  // 10. Case Switching & Stale Response Safeguards
  // =========================================================================
  describe("10. Case Switching & Stale Response Safeguards", () => {
    test("aborted request signal immediately aborts in-flight case fetch", async () => {
      const originalFetch = globalThis.fetch;
      const controller = new AbortController();
      controller.abort();

      try {
        globalThis.fetch = async (_url, init) => {
          if (init?.signal?.aborted) {
            const err = new Error("This operation was aborted");
            err.name = "AbortError";
            throw err;
          }
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({ caseId: "CASE-SUPERSEDED", provisions: [], totalCount: 0 }),
          };
        };

        const { getCaseLegalProvisions } = await import("../src/services/legal.ts");

        await assert.rejects(
          () => getCaseLegalProvisions("CASE-SUPERSEDED", "ALL", { signal: controller.signal, apiMode: true }),
          (err) => err.name === "AbortError"
        );
      } finally {
        globalThis.fetch = originalFetch;
      }
    });

    test("generation counter logic discards superseded asynchronous responses", async () => {
      let generation = 0;

      const simulateCaseLoad = async (caseId, delayMs) => {
        const currentGen = ++generation;
        await new Promise((resolve) => setTimeout(resolve, delayMs));

        // If superseded by a newer case load, discard result
        if (currentGen !== generation) {
          return null;
        }
        return { caseId, gen: currentGen };
      };

      // Case A started with 50ms delay
      const promiseA = simulateCaseLoad("CASE-A", 50);
      // Case B started immediately after with 10ms delay (user switched cases)
      const promiseB = simulateCaseLoad("CASE-B", 10);

      const [resA, resB] = await Promise.all([promiseA, promiseB]);

      assert.equal(resA, null, "Superseded Case A response must be discarded");
      assert.notEqual(resB, null, "Active Case B response must be retained");
      assert.equal(resB?.caseId, "CASE-B");
    });
  });

  // =========================================================================
  // 11. Fixture Mode Isolation
  // =========================================================================
  describe("11. Fixture Mode Isolation", () => {
    test("mutations reject in fixture mode without network traffic", async () => {
      const { createCaseProvisionMapping } = await import("../src/services/legal.ts");

      await assert.rejects(
        () =>
          createCaseProvisionMapping(
            "CASE-FIXTURE",
            { legalId: "LEG-BSA-SEC-63" },
            { apiMode: false }
          ),
        /Provision mapping is disabled in fixture mode/
      );
    });
  });
});
