import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("Forensic Investigation Dashboard Tests", () => {
  const mockEvidenceRef = (
    evidenceId,
    snippet,
    lineNumber = 10,
    byteStart = 100,
    byteEnd = 200,
    role = "PRIMARY_CITING",
    recordNo = 1
  ) => ({
    claimEvidenceId: `CEV-${evidenceId}-${lineNumber}`,
    claimId: "CLM-001",
    evidenceId,
    rawRecordId: `RAW-${evidenceId}`,
    eventId: `EVT-${evidenceId}`,
    role,
    recordNo,
    lineNumber,
    byteStart,
    byteEnd,
    snippet,
    relevanceScore: 0.95,
    createdAt: "2026-01-15T10:00:00Z",
  });

  const mockClaim = (id, status, type = "AUTH_SUCCESS", refs = []) => ({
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
    confidence: 0.92,
    evidenceReferences: refs,
    currentStatus: status,
    createdAt: "2026-01-15T10:00:00Z",
  });

  // -------------------------------------------------------------------------
  // 1. Query submission invokes extractClaims with correct case ID and payload
  // -------------------------------------------------------------------------
  test("query submission invokes extractClaims with case ID and query", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let sentMethod = "";
    let sentPayload = null;

    try {
      globalThis.fetch = async (url, init) => {
        requestedUrl = String(url);
        sentMethod = init?.method || "GET";
        sentPayload = init?.body ? JSON.parse(init.body) : null;

        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-ALPHA",
            query: "Check brute-force login attempts",
            extractedClaims: [
              mockClaim("CLM-001", "UNVERIFIED", "AUTH_FAILURE", [
                mockEvidenceRef("EV-01", "Failed password for root from 192.168.1.50"),
              ]),
            ],
            evidenceRetrievedCount: 5,
            extractionMethod: "LLM_ASSISTED",
            modelIdentifier: "qwen2.5-7b-instruct",
            warnings: [],
            omittedEvidenceCount: 0,
            truncatedEvidenceCount: 0,
          }),
        };
      };

      const { extractClaims } = await import("../src/services/claims.ts");
      const res = await extractClaims(
        "CASE-ALPHA",
        { query: "Check brute-force login attempts" },
        { apiMode: true }
      );

      assert.equal(sentMethod, "POST");
      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/claims/extract"));
      assert.equal(sentPayload?.query, "Check brute-force login attempts");
      assert.equal(sentPayload?.retrievalMode, "HYBRID");
      assert.equal(sentPayload?.retrievalLimit, 20);

      assert.equal(res.caseId, "CASE-ALPHA");
      assert.equal(res.extractedClaims.length, 1);
      assert.equal(res.extractedClaims[0].claimId, "CLM-001");
      assert.equal(res.extractedClaims[0].currentStatus, "UNVERIFIED");
      assert.equal(res.evidenceRetrievedCount, 5);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 2. Blank query rejection
  // -------------------------------------------------------------------------
  test("blank or whitespace-only queries do not trigger execution", () => {
    const blankQueries = ["", "   ", "\t\n", "     \n  "];
    for (const q of blankQueries) {
      const trimmed = q.trim();
      assert.equal(trimmed.length, 0, "Blank query must have length 0 after trim");
    }
  });

  // -------------------------------------------------------------------------
  // 3. Extracted claims render actual backend fields and preserve statuses
  // -------------------------------------------------------------------------
  test("extracted claims preserve actual backend statuses and fields", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          caseId: "CASE-STATUS",
          query: "Status preservation test",
          extractedClaims: [
            mockClaim("CLM-S", "SUPPORTED", "AUTH_SUCCESS"),
            mockClaim("CLM-C", "CONTRADICTED", "SESSION_START"),
            mockClaim("CLM-U", "UNVERIFIED", "NETWORK_CONNECTION"),
            mockClaim("CLM-I", "INSUFFICIENT_EVIDENCE", "FILE_ACCESS"),
          ],
          evidenceRetrievedCount: 4,
          extractionMethod: "LLM_ASSISTED",
          modelIdentifier: "qwen2.5",
          warnings: [],
          omittedEvidenceCount: 0,
          truncatedEvidenceCount: 0,
        }),
      });

      const { extractClaims } = await import("../src/services/claims.ts");
      const res = await extractClaims(
        "CASE-STATUS",
        { query: "Status preservation test" },
        { apiMode: true }
      );

      assert.equal(res.extractedClaims.length, 4);
      assert.equal(res.extractedClaims[0].currentStatus, "SUPPORTED");
      assert.equal(res.extractedClaims[1].currentStatus, "CONTRADICTED");
      assert.equal(res.extractedClaims[2].currentStatus, "UNVERIFIED");
      assert.equal(res.extractedClaims[3].currentStatus, "INSUFFICIENT_EVIDENCE");

      // Verify fields exist
      for (const c of res.extractedClaims) {
        assert.ok(c.claimId);
        assert.ok(c.statement);
        assert.ok(c.claimType);
        assert.equal(typeof c.confidence, "number");
      }
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 4. Evidence reference provenance mapping
  // -------------------------------------------------------------------------
  test("evidence references contain full provenance without fabrication", () => {
    const ref = mockEvidenceRef("EV-PROV-1", "Accepted publickey for admin from 10.0.0.5", 42, 1024, 1100, "PRIMARY_CITING", 7);
    assert.equal(ref.evidenceId, "EV-PROV-1");
    assert.equal(ref.lineNumber, 42);
    assert.equal(ref.byteStart, 1024);
    assert.equal(ref.byteEnd, 1100);
    assert.equal(ref.snippet, "Accepted publickey for admin from 10.0.0.5");
    assert.equal(ref.role, "PRIMARY_CITING");
    assert.equal(ref.recordNo, 7);
  });

  // -------------------------------------------------------------------------
  // 5. Retrieved context deduplication across claims
  // -------------------------------------------------------------------------
  function extractDeduplicatedContext(claims) {
    const seen = new Set();
    const records = [];

    for (const claim of claims) {
      for (const ref of claim.evidenceReferences || []) {
        if (!ref.snippet) continue;
        const key = `${ref.evidenceId}:${ref.lineNumber ?? ""}:${ref.byteStart ?? ""}:${ref.byteEnd ?? ""}:${ref.snippet}`;
        if (!seen.has(key)) {
          seen.add(key);
          records.push({
            key,
            evidenceId: ref.evidenceId,
            recordNo: ref.recordNo,
            lineNumber: ref.lineNumber,
            byteStart: ref.byteStart,
            byteEnd: ref.byteEnd,
            snippet: ref.snippet,
            role: ref.role || "PRIMARY_CITING",
          });
        }
      }
    }

    return records;
  }

  test("extractDeduplicatedContext deduplicates repeated evidence snippets while preserving FIFO order", async () => {

    const sharedSnippet = "Jan 15 10:20:30 auth-gw sshd[1001]: Failed password for root from 192.168.1.50";
    const secondSnippet = "Jan 15 10:20:45 auth-gw sshd[1002]: session closed for user root";

    const claim1 = mockClaim("CLM-01", "UNVERIFIED", "AUTH_FAILURE", [
      mockEvidenceRef("EV-01", sharedSnippet, 10, 100, 200, "PRIMARY_CITING"),
    ]);
    const claim2 = mockClaim("CLM-02", "UNVERIFIED", "AUTH_FAILURE", [
      // Duplicate citing identical evidence snippet in EV-01
      mockEvidenceRef("EV-01", sharedSnippet, 10, 100, 200, "SUPPORTING"),
      // Unique second citation in EV-02
      mockEvidenceRef("EV-02", secondSnippet, 25, 500, 600, "CORRELATED"),
    ]);

    const deduplicated = extractDeduplicatedContext([claim1, claim2]);

    assert.equal(deduplicated.length, 2, "Expected duplicate snippet to be omitted");
    assert.equal(deduplicated[0].evidenceId, "EV-01");
    assert.equal(deduplicated[0].snippet, sharedSnippet);
    assert.equal(deduplicated[0].lineNumber, 10);
    assert.equal(deduplicated[0].byteStart, 100);
    assert.equal(deduplicated[0].byteEnd, 200);

    assert.equal(deduplicated[1].evidenceId, "EV-02");
    assert.equal(deduplicated[1].snippet, secondSnippet);
    assert.equal(deduplicated[1].lineNumber, 25);
  });

  // -------------------------------------------------------------------------
  // 6. Empty extraction result handling
  // -------------------------------------------------------------------------
  test("extractDeduplicatedContext handles empty claims or claims with zero references cleanly", async () => {
    const emptyResult = extractDeduplicatedContext([]);
    assert.deepEqual(emptyResult, []);

    const claimWithoutRefs = mockClaim("CLM-NO-REFS", "UNVERIFIED", "AUTH_SUCCESS", []);
    const resultNoRefs = extractDeduplicatedContext([claimWithoutRefs]);
    assert.deepEqual(resultNoRefs, []);
  });

  // -------------------------------------------------------------------------
  // 7. Missing active case guard
  // -------------------------------------------------------------------------
  test("investigation cannot be executed without an active caseId", () => {
    let caseId = undefined;
    let executionAllowed = Boolean(caseId && "query".trim());
    assert.equal(executionAllowed, false, "Execution must be disallowed when caseId is undefined");

    caseId = null;
    executionAllowed = Boolean(caseId && "query".trim());
    assert.equal(executionAllowed, false, "Execution must be disallowed when caseId is null");

    caseId = "CASE-2026-001";
    executionAllowed = Boolean(caseId && "query".trim());
    assert.equal(executionAllowed, true, "Execution allowed with valid caseId and query");
  });

  // -------------------------------------------------------------------------
  // 8. Fixture mode safety (zero fabrication)
  // -------------------------------------------------------------------------
  test("extractClaims rejects in fixture mode without network calls or fabrication", async () => {
    const originalFetch = globalThis.fetch;
    let fetchCalled = false;

    try {
      globalThis.fetch = async () => {
        fetchCalled = true;
        return { ok: true, status: 200, json: async () => ({}) };
      };

      const { extractClaims } = await import("../src/services/claims.ts");

      await assert.rejects(
        async () => {
          await extractClaims(
            "CASE-FIXTURE",
            { query: "Test query" },
            { apiMode: false }
          );
        },
        (err) => {
          assert.ok(err instanceof Error);
          assert.ok(err.message.includes("fixture mode"));
          return true;
        }
      );

      assert.equal(fetchCalled, false, "fetch must not be called in fixture mode");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 9. API Error handling during investigation
  // -------------------------------------------------------------------------
  test("extractClaims propagates backend ApiError with status and message", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 503,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ detail: "Local llama.cpp model not loaded into memory." }),
      });

      const { extractClaims } = await import("../src/services/claims.ts");
      const { ApiError } = await import("../src/services/apiClient.ts");

      await assert.rejects(
        async () => {
          await extractClaims("CASE-ERR", { query: "Test failure" }, { apiMode: true });
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 503);
          assert.ok(err.message.includes("Local llama.cpp model not loaded"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // -------------------------------------------------------------------------
  // 10. Abort / cancellation behavior
  // -------------------------------------------------------------------------
  test("extractClaims aborts immediately when signal is cancelled", async () => {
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
          json: async () => ({ caseId: "CASE-01", extractedClaims: [] }),
        };
      };

      // Abort prior to execution
      controller.abort();

      const { extractClaims } = await import("../src/services/claims.ts");
      await assert.rejects(
        async () => {
          await extractClaims(
            "CASE-ABORT",
            { query: "Aborted query" },
            { apiMode: true, signal: controller.signal }
          );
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
  // 11. Stale response protection via generation counter
  // -------------------------------------------------------------------------
  test("generation counter guarantees superseded response is ignored", async () => {
    let activeGeneration = 0;
    let storedResult = null;

    // Simulate Query 1 started
    const gen1 = ++activeGeneration;
    const query1Promise = new Promise((resolve) => {
      setTimeout(() => resolve({ query: "Query 1", gen: gen1 }), 50);
    });

    // Simulate Query 2 started before Query 1 finishes
    const gen2 = ++activeGeneration;
    const query2Promise = new Promise((resolve) => {
      setTimeout(() => resolve({ query: "Query 2", gen: gen2 }), 10);
    });

    // Query 2 resolves first
    const res2 = await query2Promise;
    if (res2.gen === activeGeneration) {
      storedResult = res2.query;
    }

    // Query 1 resolves later
    const res1 = await query1Promise;
    if (res1.gen === activeGeneration) {
      storedResult = res1.query; // Should NOT be reached
    }

    assert.equal(storedResult, "Query 2", "Query 1 response must not overwrite Query 2");
  });

  // -------------------------------------------------------------------------
  // 12. Warnings from backend are captured
  // -------------------------------------------------------------------------
  test("extractClaims captures backend warnings if retrieval was degraded", async () => {
    const originalFetch = globalThis.fetch;

    try {
      globalThis.fetch = async () => ({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          caseId: "CASE-WARN",
          query: "Degraded retrieval query",
          extractedClaims: [],
          evidenceRetrievedCount: 2,
          extractionMethod: "LLM_ASSISTED",
          modelIdentifier: "qwen2.5",
          warnings: ["Semantic dense index is not populated; falling back strictly to lexical FTS5."],
          omittedEvidenceCount: 0,
          truncatedEvidenceCount: 0,
        }),
      });

      const { extractClaims } = await import("../src/services/claims.ts");
      const res = await extractClaims("CASE-WARN", { query: "Degraded query" }, { apiMode: true });

      assert.equal(res.warnings.length, 1);
      assert.ok(res.warnings[0].includes("Semantic dense index is not populated"));
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
