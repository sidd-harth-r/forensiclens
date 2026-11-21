import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("Forensic Findings Service Tests", () => {
  const mockClaim = (id, status, type = "AUTH_SUCCESS") => ({
    claimId: id,
    caseId: "CASE-01",
    investigationId: null,
    claimType: type,
    statement: `Claim statement for ${id}`,
    subject: "admin",
    action: type,
    object: null,
    sourceIp: "192.168.1.50",
    destinationIp: null,
    sourcePort: 22,
    timestampClaimed: "2026-01-15T10:00:00Z",
    timeRangeStart: null,
    timeRangeEnd: null,
    attributes: {},
    modelOutputJson: null,
    extractionMethod: "LLM_ASSISTED",
    compilerVersion: "1.0.0",
    confidence: 0.95,
    evidenceReferences: [
      {
        claimEvidenceId: `CEV-${id}`,
        claimId: id,
        evidenceId: "EV-01",
        rawRecordId: "RAW-01",
        eventId: "EVT-01",
        role: "PRIMARY_CITING",
        recordNo: 1,
        lineNumber: 10,
        byteStart: 100,
        byteEnd: 200,
        snippet: "Accepted password for admin from 192.168.1.50 port 22",
        relevanceScore: 0.9,
        createdAt: "2026-01-15T10:00:00Z",
      },
    ],
    currentStatus: status,
    createdAt: "2026-01-15T10:00:00Z",
  });

  // -------------------------------------------------------------------------
  // 1. Separation of SUPPORTED and CONTRADICTED claims
  // -------------------------------------------------------------------------
  test("getCaseFindings retrieves and separates SUPPORTED and CONTRADICTED claims", async () => {
    const originalFetch = globalThis.fetch;
    const requestedUrls = [];

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        requestedUrls.push(urlStr);

        if (urlStr.includes("status=SUPPORTED")) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-01",
              total: 2,
              claims: [
                mockClaim("CLM-001", "SUPPORTED", "AUTH_SUCCESS"),
                mockClaim("CLM-002", "SUPPORTED", "SESSION_START"),
              ],
              summary: { SUPPORTED: 2, CONTRADICTED: 1, UNVERIFIED: 5, INSUFFICIENT_EVIDENCE: 1 },
              page: 1,
              pageSize: 50,
              totalPages: 1,
            }),
          };
        } else if (urlStr.includes("status=CONTRADICTED")) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-01",
              total: 1,
              claims: [
                mockClaim("CLM-003", "CONTRADICTED", "AUTH_FAILURE"),
              ],
              summary: { SUPPORTED: 2, CONTRADICTED: 1, UNVERIFIED: 5, INSUFFICIENT_EVIDENCE: 1 },
              page: 1,
              pageSize: 50,
              totalPages: 1,
            }),
          };
        }

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ caseId: "CASE-01", total: 0, claims: [], summary: {}, page: 1, pageSize: 50, totalPages: 1 }),
        };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-01", { apiMode: true });

      assert.equal(findings.caseId, "CASE-01");
      assert.equal(findings.supported.length, 2);
      assert.equal(findings.supportedTotal, 2);
      assert.equal(findings.supported[0].claimId, "CLM-001");
      assert.equal(findings.supported[0].currentStatus, "SUPPORTED");
      assert.equal(findings.supported[1].claimId, "CLM-002");
      assert.equal(findings.supported[1].currentStatus, "SUPPORTED");

      assert.equal(findings.contradicted.length, 1);
      assert.equal(findings.contradictedTotal, 1);
      assert.equal(findings.contradicted[0].claimId, "CLM-003");
      assert.equal(findings.contradicted[0].currentStatus, "CONTRADICTED");

      assert.ok(requestedUrls.some((u) => u.includes("status=SUPPORTED")));
      assert.ok(requestedUrls.some((u) => u.includes("status=CONTRADICTED")));
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 2. Strict exclusion of UNVERIFIED and INSUFFICIENT_EVIDENCE
  // -------------------------------------------------------------------------
  test("getCaseFindings strictly excludes UNVERIFIED and INSUFFICIENT_EVIDENCE claims", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        // Simulate backend returning a stray UNVERIFIED claim in the payload
        if (urlStr.includes("status=SUPPORTED")) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-01",
              total: 2,
              claims: [
                mockClaim("CLM-VALID-1", "SUPPORTED"),
                mockClaim("CLM-ROGUE-UNVERIFIED", "UNVERIFIED"),
              ],
              summary: {},
              page: 1,
              pageSize: 50,
              totalPages: 1,
            }),
          };
        } else if (urlStr.includes("status=CONTRADICTED")) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-01",
              total: 2,
              claims: [
                mockClaim("CLM-VALID-2", "CONTRADICTED"),
                mockClaim("CLM-ROGUE-INSUFFICIENT", "INSUFFICIENT_EVIDENCE"),
              ],
              summary: {},
              page: 1,
              pageSize: 50,
              totalPages: 1,
            }),
          };
        }

        return { ok: true, status: 200, json: async () => ({}) };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-01", { apiMode: true });

      // Only true SUPPORTED claims in supported group
      assert.equal(findings.supported.length, 1);
      assert.equal(findings.supported[0].claimId, "CLM-VALID-1");
      assert.ok(!findings.supported.some((c) => c.currentStatus === "UNVERIFIED"));

      // Only true CONTRADICTED claims in contradicted group
      assert.equal(findings.contradicted.length, 1);
      assert.equal(findings.contradicted[0].claimId, "CLM-VALID-2");
      assert.ok(!findings.contradicted.some((c) => c.currentStatus === "INSUFFICIENT_EVIDENCE"));
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 3. Multi-page backend pagination accumulation
  // -------------------------------------------------------------------------
  test("getCaseFindings accumulates all pages when totalPages > 1", async () => {
    const originalFetch = globalThis.fetch;
    const requestedPages = [];

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        const urlObj = new URL(urlStr, "http://localhost");
        const page = parseInt(urlObj.searchParams.get("page") || "1", 10);
        const status = urlObj.searchParams.get("status");

        if (status === "SUPPORTED") {
          requestedPages.push(page);
          if (page === 1) {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-PAGE",
                total: 3,
                claims: [mockClaim("CLM-P1-A", "SUPPORTED"), mockClaim("CLM-P1-B", "SUPPORTED")],
                summary: {},
                page: 1,
                pageSize: 2,
                totalPages: 2,
              }),
            };
          } else {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-PAGE",
                total: 3,
                claims: [mockClaim("CLM-P2-C", "SUPPORTED")],
                summary: {},
                page: 2,
                pageSize: 2,
                totalPages: 2,
              }),
            };
          }
        }

        // CONTRADICTED has 0 claims
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-PAGE",
            total: 0,
            claims: [],
            summary: {},
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-PAGE", { apiMode: true, pageSize: 2 });

      assert.equal(findings.supported.length, 3);
      assert.equal(findings.supportedTotal, 3);
      assert.deepEqual(
        findings.supported.map((c) => c.claimId),
        ["CLM-P1-A", "CLM-P1-B", "CLM-P2-C"]
      );
      assert.deepEqual(requestedPages, [1, 2], "Both page 1 and page 2 must be fetched");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 4. Empty findings when case has zero verified claims
  // -------------------------------------------------------------------------
  test("getCaseFindings returns empty lists when case has zero verified claims", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          caseId: "CASE-EMPTY",
          total: 0,
          claims: [],
          summary: { SUPPORTED: 0, CONTRADICTED: 0, UNVERIFIED: 10, INSUFFICIENT_EVIDENCE: 0 },
          page: 1,
          pageSize: 50,
          totalPages: 1,
        }),
      });

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-EMPTY", { apiMode: true });

      assert.equal(findings.caseId, "CASE-EMPTY");
      assert.equal(findings.supported.length, 0);
      assert.equal(findings.contradicted.length, 0);
      assert.equal(findings.supportedTotal, 0);
      assert.equal(findings.contradictedTotal, 0);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 5. Fixture mode isolation (zero fabrication)
  // -------------------------------------------------------------------------
  test("getCaseFindings returns empty state in fixture mode without network calls", async () => {
    const originalFetch = globalThis.fetch;
    let fetchCalled = false;

    try {
      globalThis.fetch = async () => {
        fetchCalled = true;
        return { ok: true, status: 200, json: async () => ({}) };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-FIXTURE", { apiMode: false });

      assert.equal(fetchCalled, false, "fetch should not be called in fixture mode");
      assert.equal(findings.supported.length, 0);
      assert.equal(findings.contradicted.length, 0);
      assert.equal(findings.supportedTotal, 0);
      assert.equal(findings.contradictedTotal, 0);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 6. API Error handling
  // -------------------------------------------------------------------------
  test("getCaseFindings propagates ApiError when backend fails", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 500,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ detail: "Database connection failed during claim query." }),
      });

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const { ApiError } = await import("../src/services/apiClient.ts");

      await assert.rejects(
        async () => {
          await getCaseFindings("CASE-FAIL", { apiMode: true });
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 500);
          assert.ok(err.message.includes("Database connection failed"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 7. AbortSignal handling for case switching / stale-response protection
  // -------------------------------------------------------------------------
  test("getCaseFindings respects AbortSignal for early cancellation", async () => {
    const originalFetch = globalThis.fetch;
    const controller = new AbortController();

    try {
      globalThis.fetch = async (_url, init) => {
        if (init?.signal?.aborted) {
          throw new DOMException("The operation was aborted.", "AbortError");
        }
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-ABORT",
            total: 10,
            claims: [mockClaim("CLM-01", "SUPPORTED")],
            summary: {},
            page: 1,
            pageSize: 1,
            totalPages: 10,
          }),
        };
      };

      // Abort immediately
      controller.abort();

      const { getCaseFindings } = await import("../src/services/findings.ts");
      await assert.rejects(
        async () => {
          await getCaseFindings("CASE-ABORT", { apiMode: true, signal: controller.signal });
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

  // -------------------------------------------------------------------------
  // 8. Helper getFindings and getFindingById
  // -------------------------------------------------------------------------
  test("getFindings and getFindingById return verified claims correctly", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        if (urlStr.includes("status=SUPPORTED")) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ "content-type": "application/json" }),
            json: async () => ({
              caseId: "CASE-01",
              total: 1,
              claims: [mockClaim("CLM-S1", "SUPPORTED")],
              summary: {},
              page: 1,
              pageSize: 50,
              totalPages: 1,
            }),
          };
        }
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-01",
            total: 1,
            claims: [mockClaim("CLM-C1", "CONTRADICTED")],
            summary: {},
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { getFindings, getFindingById } = await import("../src/services/findings.ts");

      const all = await getFindings("CASE-01", { apiMode: true });
      assert.equal(all.length, 2);
      assert.equal(all[0].claimId, "CLM-S1");
      assert.equal(all[1].claimId, "CLM-C1");

      const found = await getFindingById("CASE-01", "CLM-C1", { apiMode: true });
      assert.ok(found);
      assert.equal(found?.claimId, "CLM-C1");

      const missing = await getFindingById("CASE-01", "CLM-NONEXISTENT", { apiMode: true });
      assert.equal(missing, null);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 9. Abort during pagination after page 1 prevents page 2 fetch
  // -------------------------------------------------------------------------
  test("getCaseFindings aborts during pagination after page 1 without fetching page 2", async () => {
    const originalFetch = globalThis.fetch;
    const controller = new AbortController();
    const fetchedPages = [];

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        const urlObj = new URL(urlStr, "http://localhost");
        const page = parseInt(urlObj.searchParams.get("page") || "1", 10);
        const status = urlObj.searchParams.get("status");

        if (status === "SUPPORTED") {
          fetchedPages.push(page);
          if (page === 1) {
            // Signal abort immediately after page 1 completes its request
            controller.abort();
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-PAGINATE-ABORT",
                total: 4,
                claims: [mockClaim("CLM-P1", "SUPPORTED")],
                summary: {},
                page: 1,
                pageSize: 1,
                totalPages: 3,
              }),
            };
          }
          if (page > 1) {
            assert.fail(`Page ${page} must not be requested after signal has aborted`);
          }
        }

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-PAGINATE-ABORT",
            total: 0,
            claims: [],
            summary: {},
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");

      await assert.rejects(
        async () => {
          await getCaseFindings("CASE-PAGINATE-ABORT", {
            apiMode: true,
            signal: controller.signal,
            pageSize: 1,
          });
        },
        (err) => {
          assert.ok(err instanceof Error);
          return true;
        }
      );

      assert.deepEqual(fetchedPages, [1], "Only page 1 should have been fetched before abort");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 10. Empty intermediate page handling in multi-page response
  // -------------------------------------------------------------------------
  test("getCaseFindings gracefully handles empty intermediate page in multi-page response", async () => {
    const originalFetch = globalThis.fetch;
    const requestedPages = [];

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        const urlObj = new URL(urlStr, "http://localhost");
        const page = parseInt(urlObj.searchParams.get("page") || "1", 10);
        const status = urlObj.searchParams.get("status");

        if (status === "SUPPORTED") {
          requestedPages.push(page);
          if (page === 1) {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-INTERMEDIATE-EMPTY",
                total: 2,
                claims: [mockClaim("CLM-P1", "SUPPORTED")],
                summary: {},
                page: 1,
                pageSize: 1,
                totalPages: 3,
              }),
            };
          } else if (page === 2) {
            // Empty intermediate page
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-INTERMEDIATE-EMPTY",
                total: 2,
                claims: [],
                summary: {},
                page: 2,
                pageSize: 1,
                totalPages: 3,
              }),
            };
          } else if (page === 3) {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-INTERMEDIATE-EMPTY",
                total: 2,
                claims: [mockClaim("CLM-P3", "SUPPORTED")],
                summary: {},
                page: 3,
                pageSize: 1,
                totalPages: 3,
              }),
            };
          }
        }

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-INTERMEDIATE-EMPTY",
            total: 0,
            claims: [],
            summary: {},
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-INTERMEDIATE-EMPTY", {
        apiMode: true,
        pageSize: 1,
      });

      assert.deepEqual(requestedPages, [1, 2, 3], "All three pages must be traversed");
      assert.equal(findings.supported.length, 2);
      assert.deepEqual(
        findings.supported.map((c) => c.claimId),
        ["CLM-P1", "CLM-P3"]
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 11. Deduplication across pages preserving deterministic ordering
  // -------------------------------------------------------------------------
  test("getCaseFindings deduplicates claims across pages preserving deterministic ordering", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async (url) => {
        const urlStr = String(url);
        const urlObj = new URL(urlStr, "http://localhost");
        const page = parseInt(urlObj.searchParams.get("page") || "1", 10);
        const status = urlObj.searchParams.get("status");

        if (status === "SUPPORTED") {
          if (page === 1) {
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-DEDUP",
                total: 3,
                claims: [
                  mockClaim("CLM-001", "SUPPORTED"),
                  mockClaim("CLM-002", "SUPPORTED"),
                ],
                summary: {},
                page: 1,
                pageSize: 2,
                totalPages: 2,
              }),
            };
          } else {
            // Page 2 repeats CLM-002 and introduces CLM-003
            return {
              ok: true,
              status: 200,
              headers: new Headers({ "content-type": "application/json" }),
              json: async () => ({
                caseId: "CASE-DEDUP",
                total: 3,
                claims: [
                  mockClaim("CLM-002", "SUPPORTED"),
                  mockClaim("CLM-003", "SUPPORTED"),
                ],
                summary: {},
                page: 2,
                pageSize: 2,
                totalPages: 2,
              }),
            };
          }
        }

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-DEDUP",
            total: 0,
            claims: [],
            summary: {},
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { getCaseFindings } = await import("../src/services/findings.ts");
      const findings = await getCaseFindings("CASE-DEDUP", { apiMode: true, pageSize: 2 });

      assert.equal(findings.supported.length, 3, "CLM-002 duplicate should be removed");
      assert.deepEqual(
        findings.supported.map((c) => c.claimId),
        ["CLM-001", "CLM-002", "CLM-003"],
        "Deterministic ordering must be preserved"
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
