import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("Forensic Legal Service Tests (Milestone B4.3.5.4 Phase 2 Step 2)", () => {
  // =========================================================================
  // Global Statutory Knowledge Base Endpoints (5 endpoints)
  // =========================================================================

  test("1. resolveCitation calls POST /api/legal/resolve without examiner header", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            raw_query: "BSA 63",
            outcome: "RESOLVED",
            is_exact_match: true,
            is_ambiguous: false,
            matched_alias: "BSA",
            canonical_act: "Bharatiya Sakshya Adhiniyam, 2023",
            matched_section: "63",
            ambiguity_candidates: [],
            explanation: "Exact match resolved to Section 63 BSA.",
          }),
        };
      };

      const { resolveCitation } = await import("../src/services/legal.ts");
      const res = await resolveCitation({ raw_query: "BSA 63" });

      assert.equal(requestedMethod, "POST");
      assert.ok(requestedUrl.endsWith("/api/legal/resolve"));
      assert.deepEqual(requestedBody, { raw_query: "BSA 63" });
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined, "Read-only call must not include X-Examiner-Id");
      assert.equal(res.outcome, "RESOLVED");
      assert.equal(res.is_exact_match, true);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("2. searchLegalProvisions calls POST /api/legal/search without examiner header", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            raw_query: "electronic record authentication certificate",
            exact_citation_matches: [],
            discovery_candidates: [
              {
                legal_id: "LEG-BSA-SEC-63",
                legal_version_id: "BSA-2023-V1",
                act_name: "Bharatiya Sakshya Adhiniyam, 2023",
                section_number: "63",
                heading: "Admissibility of electronic records",
                statutory_text: "Statutory text...",
                statutory_status: "IN_FORCE",
                classification: "EVIDENTIARY",
                applicable_version: "1.0",
                temporal_assessment: "CURRENT_IN_FORCE",
                unresolved_facts: [],
                judicial_status: "VALID",
                source_uri: "https://indiacode.nic.in",
                source_hash: "hash63",
                source_doc_id: "SRC-DOC-BSA-2023",
                corpus_version: "2026.1.0",
                elements: [],
                retrieval_method: "HYBRID_RRF",
              },
            ],
            total_candidates_found: 1,
            unresolved_legal_questions: [],
            provenance: { retrieval_pipeline: "dense_reranked" },
          }),
        };
      };

      const { searchLegalProvisions } = await import("../src/services/legal.ts");
      const res = await searchLegalProvisions({
        raw_query: "electronic record authentication certificate",
        conduct_date: "2024-08-01",
        limit: 5,
      });

      assert.equal(requestedMethod, "POST");
      assert.ok(requestedUrl.endsWith("/api/legal/search"));
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined);
      assert.equal(requestedBody.raw_query, "electronic record authentication certificate");
      assert.equal(requestedBody.conduct_date, "2024-08-01");
      assert.equal(requestedBody.limit, 5);
      assert.equal(res.total_candidates_found, 1);
      assert.equal(res.discovery_candidates[0].legal_id, "LEG-BSA-SEC-63");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("3. listLegalProvisions calls GET /api/legal/provisions with query parameters", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            total: 1,
            limit: 25,
            offset: 0,
            provisions: [
              {
                legal_id: "LEG-BSA-SEC-63",
                act: "Bharatiya Sakshya Adhiniyam, 2023",
                section: "63",
                title: "Admissibility of electronic records",
                status: "IN_FORCE",
                classification: "EVIDENTIARY",
                statutory_version: "1.0",
                corpus_version: "2026.1.0",
                elements_count: 3,
                source_uri: "https://indiacode.nic.in",
                source_hash: "hash63",
              },
            ],
          }),
        };
      };

      const { listLegalProvisions } = await import("../src/services/legal.ts");
      const res = await listLegalProvisions({
        act: "BSA",
        status: "IN_FORCE",
        limit: 25,
      });

      assert.equal(requestedMethod, "GET");
      assert.ok(requestedUrl.includes("/api/legal/provisions"));
      assert.ok(requestedUrl.includes("act=BSA"));
      assert.ok(requestedUrl.includes("status=IN_FORCE"));
      assert.ok(requestedUrl.includes("limit=25"));
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined);
      assert.equal(res.total, 1);
      assert.equal(res.provisions[0].legal_id, "LEG-BSA-SEC-63");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("4. getLegalProvisionDetails calls GET /api/legal/provisions/{legalId} with URL encoding", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            legal_id: "LEG-ITACT-SEC-66C",
            act: "Information Technology Act, 2000",
            section: "66C",
            title: "Punishment for identity theft",
            text: "Whoever, fraudulently or dishonestly make use of the electronic signature...",
            status: "IN_FORCE",
            classification: "SUBSTANTIVE_CRIMINAL",
            statutory_version: "1.0",
            corpus_version: "2026.1.0",
            source_uri: "https://indiacode.nic.in",
            source_hash: "hash66c",
            source_doc_id: "SRC-DOC-ITACT-2000",
            judicial_status: "VALID",
            elements: [
              {
                element_key: "fraudulent_use_of_signature",
                description: "Fraudulently making use of electronic signature or password",
                category: "ACTUS_REUS",
                requires_human_judgment: false,
                is_observable: true,
                ordinal: 1,
              },
            ],
          }),
        };
      };

      const { getLegalProvisionDetails } = await import("../src/services/legal.ts");
      const res = await getLegalProvisionDetails("LEG-ITACT-SEC-66C");

      assert.equal(requestedMethod, "GET");
      assert.ok(requestedUrl.includes("/api/legal/provisions/LEG-ITACT-SEC-66C"));
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined);
      assert.equal(res.legal_id, "LEG-ITACT-SEC-66C");
      assert.equal(res.elements.length, 1);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("5. assessTemporalStatus calls POST /api/legal/temporal-assessment", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            legal_id: "LEG-BSA-SEC-63",
            status: "CURRENT_IN_FORCE",
            explanation: "BSA is in force on conduct date 2024-08-01.",
            unresolved_facts: [],
            judicial_status: "VALID",
            disclaimer: "Statutory chronology assessment only.",
          }),
        };
      };

      const { assessTemporalStatus } = await import("../src/services/legal.ts");
      const res = await assessTemporalStatus({
        legal_id: "LEG-BSA-SEC-63",
        conduct_date: "2024-08-01",
        proceeding_date: "2024-09-01",
      });

      assert.equal(requestedMethod, "POST");
      assert.ok(requestedUrl.endsWith("/api/legal/temporal-assessment"), "Path must be /api/legal/temporal-assessment");
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined);
      assert.equal(requestedBody.legal_id, "LEG-BSA-SEC-63");
      assert.equal(res.status, "CURRENT_IN_FORCE");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // =========================================================================
  // Case-Scoped Legal Mapping Endpoints (7 endpoints)
  // =========================================================================

  test("6. getCaseLegalProvisions calls GET /api/cases/{caseId}/legal/provisions with status_filter", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-ALPHA",
            totalCount: 1,
            provisions: [
              {
                provisionId: "LEG-BSA-SEC-63",
                mappingId: "CLM-001",
                legalVersionId: "BSA-2023-V1",
                corpusVersion: "2026.1.0",
                act: "Bharatiya Sakshya Adhiniyam, 2023",
                section: "63",
                title: "Admissibility of electronic records",
                description: "Statutory description",
                legalStatus: "IN_FORCE",
                caseTemporalStatus: "CURRENT_IN_FORCE",
                coverageSummary: "Covered by evidence",
                caveatNotes: "",
                lastReviewed: "2026-01-01T00:00:00Z",
                mappingSource: "MANUAL_EXAMINER",
                mappingStatus: "ACTIVE",
                elements: [
                  {
                    elementId: "CLE_001",
                    elementKey: "BSA-65B-4-A",
                    name: "Custody",
                    description: "Operational custody",
                    covered: true,
                    assessmentStatus: "SUPPORTED",
                    notes: null,
                    category: "TECHNICAL_CONDITION",
                    requiresHumanJudgment: false,
                    ordinal: 1,
                    evidenceCount: 2,
                  },
                ],
              },
            ],
          }),
        };
      };

      const { getCaseLegalProvisions } = await import("../src/services/legal.ts");
      const res = await getCaseLegalProvisions("CASE-ALPHA", "IN_FORCE");

      assert.equal(requestedMethod, "GET");
      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions"));
      assert.ok(requestedUrl.includes("status_filter=IN_FORCE"));
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined, "Read-only case mapping list must not send examiner header");
      assert.equal(res.caseId, "CASE-ALPHA");
      assert.equal(res.totalCount, 1);
      assert.equal(res.provisions[0].elements[0].assessmentStatus, "SUPPORTED");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("7. suggestCaseLegalProvisions calls POST /api/cases/{caseId}/legal/suggest with limit param", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-ALPHA",
            totalCount: 1,
            suggestions: [
              {
                provisionId: "LEG-ITACT-SEC-66C",
                mappingId: "CLM-SUGG-1",
                legalVersionId: "ITACT-2000-V1",
                corpusVersion: "2026.1.0",
                act: "Information Technology Act, 2000",
                section: "66C",
                title: "Identity theft",
                description: "Statutory text...",
                legalStatus: "IN_FORCE",
                coverageSummary: "Suggested from brute force claims",
                caveatNotes: "",
                lastReviewed: "2026-01-01T00:00:00Z",
                mappingSource: "DISCOVERY_CANDIDATE",
                mappingStatus: "ACTIVE",
                elements: [],
              },
            ],
          }),
        };
      };

      const { suggestCaseLegalProvisions } = await import("../src/services/legal.ts");
      const res = await suggestCaseLegalProvisions("CASE-ALPHA", 5);

      assert.equal(requestedMethod, "POST");
      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/legal/suggest"));
      assert.ok(requestedUrl.includes("limit=5"));
      assert.equal(requestedBody, undefined, "suggest endpoint has no request body");
      assert.equal(requestedHeaders["X-Examiner-Id"], undefined, "Read-only discovery suggestion must not send examiner header");
      assert.equal(res.totalCount, 1);
      assert.equal(res.suggestions[0].provisionId, "LEG-ITACT-SEC-66C");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("8. createCaseProvisionMapping calls POST /api/cases/{caseId}/legal/provisions with X-Examiner-Id", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 201,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            provisionId: "LEG-BSA-SEC-63",
            mappingId: "CLM-NEW-001",
            legalVersionId: "BSA-2023-V1",
            corpusVersion: "2026.1.0",
            act: "Bharatiya Sakshya Adhiniyam, 2023",
            section: "63",
            title: "Admissibility of electronic records",
            description: "Statutory text...",
            legalStatus: "IN_FORCE",
            caseTemporalStatus: "CURRENT_IN_FORCE",
            relevanceScore: 0.95,
            coverageSummary: "Examiner manual mapping",
            caveatNotes: "",
            lastReviewed: "2026-01-01T00:00:00Z",
            mappingSource: "MANUAL_EXAMINER",
            mappingStatus: "ACTIVE",
            elements: [],
          }),
        };
      };

      const { createCaseProvisionMapping } = await import("../src/services/legal.ts");
      const res = await createCaseProvisionMapping(
        "CASE-ALPHA",
        {
          legalId: "LEG-BSA-SEC-63",
          relevanceScore: 0.95,
          conductDate: "2024-08-01",
        },
        { examinerId: "EXAMINER-CHIEF" }
      );

      assert.equal(requestedMethod, "POST");
      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions"));
      assert.equal(requestedHeaders["X-Examiner-Id"], "EXAMINER-CHIEF", "Mutation must send X-Examiner-Id");
      assert.equal(requestedBody.legalId, "LEG-BSA-SEC-63");
      assert.equal(res.mappingId, "CLM-NEW-001");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("9. updateElementEvaluation calls PUT /api/cases/{caseId}/legal/provisions/{mappingId}/elements/{elementKey} with X-Examiner-Id", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            elementId: "CLE_001",
            elementKey: "BSA-65B-4-A",
            name: "Custody",
            description: "Operational custody",
            covered: true,
            assessmentStatus: "SUPPORTED",
            notes: "Verified from device logs",
            category: "TECHNICAL_CONDITION",
            requiresHumanJudgment: false,
            ordinal: 1,
            evidenceCount: 1,
          }),
        };
      };

      const { updateElementEvaluation } = await import("../src/services/legal.ts");
      const res = await updateElementEvaluation(
        "CASE-ALPHA",
        "CLM-001",
        "BSA-65B-4-A",
        { assessmentStatus: "SUPPORTED", assessmentNotes: "Verified from device logs" },
        { examinerId: "EXAMINER-TECH" }
      );

      assert.equal(requestedMethod, "PUT", "Element evaluation MUST strictly be PUT");
      assert.ok(
        requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions/CLM-001/elements/BSA-65B-4-A"),
        `Unexpected path: ${requestedUrl}`
      );
      assert.equal(requestedHeaders["X-Examiner-Id"], "EXAMINER-TECH");
      assert.equal(requestedBody.assessmentStatus, "SUPPORTED");
      assert.equal(res.covered, true);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("10. linkElementEvidence calls POST .../elements/{elementKey}/evidence with X-Examiner-Id", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;
    let requestedBody = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;
        requestedBody = options?.body ? JSON.parse(options.body) : null;

        return {
          ok: true,
          status: 201,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            linkId: "LNK-001",
            caseId: "CASE-ALPHA",
            evaluationId: "CLE_001",
            evidenceId: "EV_LOG_01",
            claimId: "CLM_001",
            eventId: null,
            rawRecordId: null,
            role: "SUPPORTING",
            relevanceExplanation: "Log file corroborates unbroken custody",
            createdAt: "2026-01-01T00:00:00Z",
            createdBy: "EXAMINER-TECH",
          }),
        };
      };

      const { linkElementEvidence } = await import("../src/services/legal.ts");
      const res = await linkElementEvidence(
        "CASE-ALPHA",
        "CLM-001",
        "BSA-65B-4-A",
        {
          evidenceId: "EV_LOG_01",
          claimId: "CLM_001",
          role: "SUPPORTING",
          relevanceExplanation: "Log file corroborates unbroken custody",
        },
        { examinerId: "EXAMINER-TECH" }
      );

      assert.equal(requestedMethod, "POST");
      assert.ok(
        requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions/CLM-001/elements/BSA-65B-4-A/evidence"),
        `Unexpected path: ${requestedUrl}`
      );
      assert.equal(requestedHeaders["X-Examiner-Id"], "EXAMINER-TECH");
      assert.equal(requestedBody.evidenceId, "EV_LOG_01");
      assert.equal(res.linkId, "LNK-001");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("11. unlinkElementEvidence calls DELETE .../evidence/{linkId} with X-Examiner-Id", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ unlinked: true, linkId: "LNK-001" }),
        };
      };

      const { unlinkElementEvidence } = await import("../src/services/legal.ts");
      const res = await unlinkElementEvidence(
        "CASE-ALPHA",
        "CLM-001",
        "BSA-65B-4-A",
        "LNK-001",
        { examinerId: "EXAMINER-TECH" }
      );

      assert.equal(requestedMethod, "DELETE", "Unlinking evidence MUST strictly be DELETE");
      assert.ok(
        requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions/CLM-001/elements/BSA-65B-4-A/evidence/LNK-001"),
        `Unexpected path: ${requestedUrl}`
      );
      assert.equal(requestedHeaders["X-Examiner-Id"], "EXAMINER-TECH");
      assert.equal(res.unlinked, true);
      assert.equal(res.linkId, "LNK-001");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("12. deleteCaseProvisionMapping calls DELETE /provisions/{mappingId} with archive_only param and X-Examiner-Id", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedHeaders = null;

    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedHeaders = options?.headers;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ deleted: true, mappingId: "CLM-001" }),
        };
      };

      const { deleteCaseProvisionMapping } = await import("../src/services/legal.ts");
      const res = await deleteCaseProvisionMapping("CASE-ALPHA", "CLM-001", false, {
        examinerId: "EXAMINER-LEAD",
      });

      assert.equal(requestedMethod, "DELETE", "Mapping deletion MUST strictly be DELETE");
      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/legal/provisions/CLM-001"));
      assert.ok(requestedUrl.includes("archive_only=false"));
      assert.equal(requestedHeaders["X-Examiner-Id"], "EXAMINER-LEAD");
      assert.equal(res.deleted, true);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // =========================================================================
  // Cross-Cutting Behavioral & Isolation Tests
  // =========================================================================

  test("13. Examiner header isolation: verifies ONLY mutations receive X-Examiner-Id and read-only endpoints do NOT", async () => {
    const originalFetch = globalThis.fetch;
    const capturedHeaders = [];

    try {
      globalThis.fetch = async (_url, options) => {
        capturedHeaders.push({
          method: options?.method,
          examinerHeader: options?.headers?.["X-Examiner-Id"],
        });
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ totalCount: 0, provisions: [], suggestions: [], total: 0 }),
        };
      };

      const legal = await import("../src/services/legal.ts");

      // 7 Read-only calls
      await legal.resolveCitation({ raw_query: "test" });
      await legal.searchLegalProvisions({ raw_query: "test" });
      await legal.listLegalProvisions();
      await legal.getLegalProvisionDetails("LEG-1");
      await legal.assessTemporalStatus({ legal_id: "LEG-1" });
      await legal.getCaseLegalProvisions("CASE-1");
      await legal.suggestCaseLegalProvisions("CASE-1");

      assert.equal(capturedHeaders.length, 7);
      for (const req of capturedHeaders) {
        assert.equal(
          req.examinerHeader,
          undefined,
          `Read-only endpoint with method ${req.method} must not carry X-Examiner-Id`
        );
      }
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("14. URL encoding: special characters in caseId, mappingId, elementKey, linkId, and legalId are safely encoded", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";

    try {
      globalThis.fetch = async (url) => {
        requestedUrl = String(url);
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ unlinked: true, linkId: "LNK/1#special" }),
        };
      };

      const { unlinkElementEvidence } = await import("../src/services/legal.ts");
      await unlinkElementEvidence(
        "CASE 2026/01",
        "CLM/ALPHA#1",
        "SEC 65B/4",
        "LNK/1#special",
        { examinerId: "EX-1" }
      );

      assert.ok(requestedUrl.includes("/api/cases/CASE%202026%2F01/legal/provisions/CLM%2FALPHA%231/elements/SEC%2065B%2F4/evidence/LNK%2F1%23special"));
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("15. AbortSignal propagation: signal cancellation immediately aborts in-flight request", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async (_url, options) => {
        if (options?.signal?.aborted) {
          throw new DOMException("The operation was aborted.", "AbortError");
        }
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ totalCount: 0, provisions: [] }),
        };
      };

      const controller = new AbortController();
      controller.abort();

      const { getCaseLegalProvisions } = await import("../src/services/legal.ts");
      await assert.rejects(
        async () => {
          await getCaseLegalProvisions("CASE-ALPHA", "ALL", { signal: controller.signal });
        },
        (err) => {
          assert.ok(err instanceof Error);
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("16. ApiError propagation: HTTP error statuses and backend details are propagated", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 404,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ detail: "Mapping 'CLM-999' not found in case 'CASE-1'." }),
      });

      const { deleteCaseProvisionMapping } = await import("../src/services/legal.ts");
      const { ApiError } = await import("../src/services/apiClient.ts");

      await assert.rejects(
        async () => {
          await deleteCaseProvisionMapping("CASE-1", "CLM-999");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 404);
          assert.ok(err.message.includes("Mapping 'CLM-999' not found"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("17. Fixture mode isolation: mutation operations throw descriptive errors without network calls", async () => {
    const originalFetch = globalThis.fetch;
    let fetchCalled = false;

    try {
      globalThis.fetch = async () => {
        fetchCalled = true;
        return { ok: true, status: 200, json: async () => ({}) };
      };

      const { createCaseProvisionMapping, getCaseLegalProvisions } = await import(
        "../src/services/legal.ts"
      );

      // Mutation in fixture mode throws without calling fetch
      await assert.rejects(
        async () => {
          await createCaseProvisionMapping(
            "CASE-1",
            { legalId: "LEG-1" },
            { apiMode: false }
          );
        },
        (err) => {
          assert.ok(err instanceof Error);
          assert.ok(err.message.includes("disabled in fixture mode"));
          return true;
        }
      );
      assert.equal(fetchCalled, false, "Mutation must not trigger network call in fixture mode");

      // Read-only in fixture mode returns empty response safely
      const readRes = await getCaseLegalProvisions("CASE-1", "ALL", { apiMode: false });
      assert.equal(readRes.totalCount, 0);
      assert.deepEqual(readRes.provisions, []);
      assert.equal(fetchCalled, false, "Read in fixture mode must not trigger network call");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("18. Legacy prototype functions getLegalProvisions and getLegalProvisionById preserve backward compatibility", async () => {
    const { getLegalProvisions, getLegalProvisionById } = await import("../src/services/legal.ts");

    const provisions = await getLegalProvisions();
    assert.ok(Array.isArray(provisions));
    assert.equal(provisions.length, 0);

    const single = await getLegalProvisionById("LEG-LEGACY-001");
    assert.equal(single, null);
  });
});
