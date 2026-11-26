import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("C2.1 Live Audit & Investigation Service Integration", () => {
  test("getAuditRecords fetches GET /api/cases/{caseId}/audit with limit", async () => {
    const originalFetch = globalThis.fetch;
    let calledUrl = "";
    try {
      globalThis.fetch = async (url) => {
        calledUrl = String(url);
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-4A82E06F",
            total: 1,
            items: [
              {
                auditId: "AUD_001",
                caseId: "CASE-4A82E06F",
                sequenceNo: 1,
                eventType: "CASE_CREATED",
                actorId: "EXAMINER-1",
                objectType: "CASE",
                objectId: "CASE-4A82E06F",
                recordHash: "abc123",
                prevHash: "0".repeat(64),
                createdAt: "2026-11-23T02:16:15Z",
                metadata: {},
              },
            ],
          }),
        };
      };

      const { getAuditRecords } = await import("../src/services/audit.ts");
      const res = await getAuditRecords("CASE-4A82E06F", 100, { apiMode: true });
      assert.ok(calledUrl.includes("/api/cases/CASE-4A82E06F/audit"));
      assert.ok(calledUrl.includes("limit=100"));
      assert.equal(res.total, 1);
      assert.equal(res.items[0].auditId, "AUD_001");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("verifyAuditChain invokes POST /api/cases/{caseId}/audit/verify", async () => {
    const originalFetch = globalThis.fetch;
    let calledUrl = "";
    let method = "";
    try {
      globalThis.fetch = async (url, init) => {
        calledUrl = String(url);
        method = init?.method || "GET";
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-4A82E06F",
            valid: true,
            recordCount: 3,
            headHash: "deadbeef",
            anomalies: [],
          }),
        };
      };

      const { verifyAuditChain } = await import("../src/services/audit.ts");
      const res = await verifyAuditChain("CASE-4A82E06F", { apiMode: true });
      assert.equal(method, "POST");
      assert.ok(calledUrl.includes("/api/cases/CASE-4A82E06F/audit/verify"));
      assert.equal(res.valid, true);
      assert.equal(res.recordCount, 3);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("runCaseInvestigation calls POST /api/cases/{caseId}/investigate and fails closed in fixture mode", async () => {
    const originalFetch = globalThis.fetch;
    let calledUrl = "";
    let body = null;
    try {
      globalThis.fetch = async (url, init) => {
        calledUrl = String(url);
        body = init?.body ? JSON.parse(init.body) : null;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-4A82E06F",
            investigationId: "INV_001",
            status: "COMPLETED",
          }),
        };
      };

      const { runCaseInvestigation } = await import("../src/services/investigations.ts");
      const res = await runCaseInvestigation(
        "CASE-4A82E06F",
        { query: "Find failed SSH logins", retrievalMode: "HYBRID", privacyLevel: "L2" },
        { apiMode: true }
      );
      assert.ok(calledUrl.includes("/api/cases/CASE-4A82E06F/investigate"));
      assert.equal(body?.query, "Find failed SSH logins");
      assert.equal(body?.privacyLevel, "L2");
      assert.equal(res.status, "COMPLETED");

      await assert.rejects(
        () => runCaseInvestigation("CASE-4A82E06F", { query: "test" }, { apiMode: false }),
        /disabled in fixture mode/
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
