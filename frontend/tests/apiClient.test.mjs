import { test, describe } from "node:test";
import assert from "node:assert/strict";

describe("API Client & Services Tests", () => {
  test("ApiError class sets status, message, and details correctly", async () => {
    const { ApiError } = await import("../src/services/apiClient.ts");
    const error = new ApiError(404, "Case not found", { caseId: "CASE-999" });
    assert.equal(error.status, 404);
    assert.equal(error.message, "Case not found");
    assert.deepEqual(error.details, { caseId: "CASE-999" });
    assert.equal(error.name, "ApiError");
  });

  test("apiClient.get parses successful JSON responses", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async (url) => {
        assert.ok(String(url).includes("/api/cases"));
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => [{ caseId: "CASE-MOCK", name: "Mock Test Case" }],
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases");
      assert.equal(Array.isArray(res), true);
      assert.equal(res[0].caseId, "CASE-MOCK");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get handles 404 with structured ApiError detail", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => {
        return {
          ok: false,
          status: 404,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ detail: "Forensic case not found in repository." }),
        };
      };

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");
      await assert.rejects(
        async () => {
          await apiClient.get("/api/cases/CASE-MISSING");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 404);
          assert.equal(err.message, "Forensic case not found in repository.");
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get handles query parameter serialization", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    try {
      globalThis.fetch = async (url) => {
        requestedUrl = String(url);
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ items: [], total: 0 }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      await apiClient.get("/api/cases/CASE-1/events", {
        page: 2,
        page_size: 25,
        search: "root",
        empty_val: undefined,
      });

      assert.ok(requestedUrl.includes("page=2"));
      assert.ok(requestedUrl.includes("page_size=25"));
      assert.ok(requestedUrl.includes("search=root"));
      assert.ok(!requestedUrl.includes("empty_val"));
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.post sends JSON payload and parses response", async () => {
    const originalFetch = globalThis.fetch;
    let sentMethod = "";
    let sentBody = "";
    try {
      globalThis.fetch = async (_url, options) => {
        sentMethod = options?.method;
        sentBody = options?.body;
        return {
          ok: true,
          status: 201,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ caseId: "CASE-NEW", name: "Created Case" }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.post("/api/cases", { name: "Created Case" });
      assert.equal(sentMethod, "POST");
      assert.ok(sentBody.includes("Created Case"));
      assert.equal(res.caseId, "CASE-NEW");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.postFormData sends FormData payload", async () => {
    const originalFetch = globalThis.fetch;
    let sentMethod = "";
    let sentBody = null;
    try {
      globalThis.fetch = async (_url, options) => {
        sentMethod = options?.method;
        sentBody = options?.body;
        return {
          ok: true,
          status: 201,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ evidenceId: "EV_NEW", originalName: "test.log" }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const fd = new FormData();
      fd.append("filename", "test.log");
      const res = await apiClient.postFormData("/api/cases/CASE-1/evidence", fd);
      assert.equal(sentMethod, "POST");
      assert.ok(sentBody instanceof FormData);
      assert.equal(res.evidenceId, "EV_NEW");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.post handles evidence process endpoint correctly", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let requestedMethod = "";
    let requestedBody = null;
    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        requestedMethod = options?.method;
        requestedBody = options?.body ? JSON.parse(options.body) : null;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            caseId: "CASE-2026-001",
            evidenceId: "EV_TEST_01",
            parserName: "openssh",
            parserVersion: "1.0.0",
            rawRecordsCount: 42,
            eventsCount: 38,
            unparsedRecordsCount: 4,
            status: "PARSED",
            errorSummary: null,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.post(
        "/api/cases/CASE-2026-001/evidence/EV_TEST_01/process",
        { parserName: "OPENSSH" }
      );

      assert.ok(requestedUrl.includes("/api/cases/CASE-2026-001/evidence/EV_TEST_01/process"));
      assert.equal(requestedMethod, "POST");
      assert.deepEqual(requestedBody, { parserName: "OPENSSH" });
      assert.equal(res.status, "PARSED");
      assert.equal(res.eventsCount, 38);
      assert.equal(res.rawRecordsCount, 42);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.post handles 409 conflict when evidence is already processed", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => {
        return {
          ok: false,
          status: 409,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            detail: "Evidence EV_ALREADY_PROCESSED has already been parsed and persisted into case CASE-1.",
          }),
        };
      };

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");

      await assert.rejects(
        async () => {
          await apiClient.post("/api/cases/CASE-1/evidence/EV_ALREADY_PROCESSED/process");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 409);
          assert.ok(err.message.includes("already been parsed and persisted"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get queries events with comprehensive filters and search", async () => {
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
            items: [
              {
                eventId: "EVT-001",
                eventType: "AUTH_FAILURE",
                severity: "WARNING",
                userValue: "root",
                srcIp: "192.168.1.100",
                message: "Failed password for root",
              },
            ],
            total: 1,
            page: 1,
            pageSize: 20,
            totalPages: 1,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases/CASE-ALPHA/events", {
        page: 1,
        page_size: 20,
        search: "root",
        event_type: "AUTH_FAILURE",
        severity: "WARNING",
        user: "root",
        src_ip: "192.168.1.100",
        from: "2026-01-15T10:00:00",
        to: "2026-01-15T11:00:00",
      });

      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/events"));
      assert.ok(requestedUrl.includes("search=root"));
      assert.ok(requestedUrl.includes("event_type=AUTH_FAILURE"));
      assert.ok(requestedUrl.includes("severity=WARNING"));
      assert.ok(requestedUrl.includes("user=root"));
      assert.ok(requestedUrl.includes("src_ip=192.168.1.100"));
      assert.ok(requestedUrl.includes("from=2026-01-15T10%3A00%3A00"));
      assert.ok(requestedUrl.includes("to=2026-01-15T11%3A00%3A00"));
      assert.equal(res.total, 1);
      assert.equal(res.items[0].eventId, "EVT-001");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get retrieves single event detail with raw evidence text and provenance", async () => {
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
            eventId: "EVT-001",
            caseId: "CASE-ALPHA",
            evidenceId: "EV_ALPHA_1",
            rawRecordId: "RAW_ALPHA_1",
            eventType: "AUTH_FAILURE",
            severity: "WARNING",
            userValue: "root",
            srcIp: "192.168.1.100",
            message: "Failed password for root",
            lineNumber: 42,
            byteStart: 1024,
            byteEnd: 1100,
            eventHash: "a1b2c3d4e5f6...",
            rawText: "Jan 15 10:20:30 server sshd[1234]: Failed password for root",
            evidenceOriginalName: "auth.log",
            evidenceFormat: "OPENSSH",
            recordNo: 42,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases/CASE-ALPHA/events/EVT-001");

      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/events/EVT-001"));
      assert.equal(res.eventId, "EVT-001");
      assert.equal(res.rawText, "Jan 15 10:20:30 server sshd[1234]: Failed password for root");
      assert.equal(res.evidenceOriginalName, "auth.log");
      assert.equal(res.evidenceFormat, "OPENSSH");
      assert.equal(res.lineNumber, 42);
      assert.equal(res.byteStart, 1024);
      assert.equal(res.byteEnd, 1100);
      assert.ok(res.eventHash);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get handles 404 for nonexistent event ID", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => {
        return {
          ok: false,
          status: 404,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            detail: "Forensic event 'EVT_MISSING' not found in case 'CASE-ALPHA'.",
          }),
        };
      };

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");

      await assert.rejects(
        async () => {
          await apiClient.get("/api/cases/CASE-ALPHA/events/EVT_MISSING");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 404);
          assert.ok(err.message.includes("not found in case 'CASE-ALPHA'"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get queries timeline with chronological ordering and filters", async () => {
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
            items: [
              {
                eventId: "EVT-001",
                timestamp: "2024-01-15T10:00:00Z",
                timestampOriginal: "Jan 15 10:00:00",
                eventType: "AUTH_SUCCESS",
                severity: "INFO",
                user: "admin",
                srcIp: "192.168.1.100",
                message: "Accepted password for admin",
                evidenceId: "EVD-001",
                recordNo: 1,
              },
            ],
            total: 1,
            page: 1,
            pageSize: 50,
            totalPages: 1,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases/CASE-ALPHA/timeline", {
        event_type: "AUTH_SUCCESS",
        user: "admin",
        src_ip: "192.168.1.100",
        page: 1,
        page_size: 50,
      });

      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/timeline"));
      assert.ok(requestedUrl.includes("event_type=AUTH_SUCCESS"));
      assert.ok(requestedUrl.includes("user=admin"));
      assert.ok(requestedUrl.includes("src_ip=192.168.1.100"));
      assert.equal(res.items.length, 1);
      assert.equal(res.items[0].eventType, "AUTH_SUCCESS");
      assert.equal(res.items[0].user, "admin");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get queries reconstructed sessions with filters", async () => {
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
            items: [
              {
                sessionId: "SES_CASE-ALPHA_001",
                user: "admin",
                srcIp: "192.168.1.100",
                status: "CLOSED",
                startTime: "2024-01-15T10:00:00Z",
                endTime: "2024-01-15T10:05:00Z",
                durationSeconds: 300,
                eventCount: 4,
                correlationBasis: ["MATCHING_USER", "MATCHING_SRC_IP", "TEMPORAL_PROXIMITY_300S"],
                events: [],
              },
            ],
            total: 1,
            page: 1,
            pageSize: 20,
            totalPages: 1,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases/CASE-ALPHA/sessions", {
        status: "CLOSED",
        gap_seconds: 300,
        page: 1,
        page_size: 20,
      });

      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/sessions"));
      assert.ok(requestedUrl.includes("status=CLOSED"));
      assert.ok(requestedUrl.includes("gap_seconds=300"));
      assert.equal(res.items.length, 1);
      assert.equal(res.items[0].sessionId, "SES_CASE-ALPHA_001");
      assert.equal(res.items[0].status, "CLOSED");
      assert.deepEqual(res.items[0].correlationBasis, ["MATCHING_USER", "MATCHING_SRC_IP", "TEMPORAL_PROXIMITY_300S"]);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get retrieves single session detail with event sequence", async () => {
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
            sessionId: "SES_CASE-ALPHA_001",
            user: "admin",
            srcIp: "192.168.1.100",
            status: "CLOSED",
            startTime: "2024-01-15T10:00:00Z",
            endTime: "2024-01-15T10:05:00Z",
            durationSeconds: 300,
            eventCount: 2,
            correlationBasis: ["MATCHING_USER", "MATCHING_SRC_IP"],
            events: [
              {
                eventId: "EVT-001",
                timestamp: "2024-01-15T10:00:00Z",
                eventType: "AUTH_SUCCESS",
                severity: "INFO",
                user: "admin",
                srcIp: "192.168.1.100",
                message: "Accepted password for admin",
                evidenceId: "EVD-001",
                recordNo: 1,
              },
              {
                eventId: "EVT-002",
                timestamp: "2024-01-15T10:05:00Z",
                eventType: "SESSION_CLOSED",
                severity: "INFO",
                user: "admin",
                srcIp: "192.168.1.100",
                message: "session closed for user admin",
                evidenceId: "EVD-001",
                recordNo: 2,
              },
            ],
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.get("/api/cases/CASE-ALPHA/sessions/SES_CASE-ALPHA_001");

      assert.ok(requestedUrl.includes("/api/cases/CASE-ALPHA/sessions/SES_CASE-ALPHA_001"));
      assert.equal(res.sessionId, "SES_CASE-ALPHA_001");
      assert.equal(res.events.length, 2);
      assert.equal(res.events[0].eventType, "AUTH_SUCCESS");
      assert.equal(res.events[1].eventType, "SESSION_CLOSED");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get immediately aborts when caller signal is already aborted", async () => {
    const originalFetch = globalThis.fetch;
    let fetchCalled = false;
    try {
      globalThis.fetch = async (_url, init) => {
        fetchCalled = true;
        if (init?.signal?.aborted) {
          throw new DOMException("The operation was aborted.", "AbortError");
        }
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ items: [] }),
        };
      };

      const controller = new AbortController();
      controller.abort();

      const { apiClient } = await import("../src/services/apiClient.ts");
      await assert.rejects(
        async () => {
          await apiClient.get("/api/cases", undefined, controller.signal);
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

  // =========================================================================
  // Milestone B4.3.5.4 Phase 2 Step 1: PUT, DELETE, Query & Header Tests
  // =========================================================================

  test("apiClient.put sends JSON payload, custom headers, and parses response", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let sentMethod = "";
    let sentHeaders = null;
    let sentBody = null;
    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        sentMethod = options?.method;
        sentHeaders = options?.headers;
        sentBody = options?.body ? JSON.parse(options.body) : null;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({
            elementId: "CLE_001",
            elementKey: "BSA-65B-4-A",
            assessmentStatus: "SUPPORTED",
            notes: "Verified against syslog",
            covered: true,
          }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.put(
        "/api/cases/CASE-1/legal/provisions/CLM-1/elements/BSA-65B-4-A",
        { assessmentStatus: "SUPPORTED", assessmentNotes: "Verified against syslog" },
        undefined,
        undefined,
        15000,
        { "X-Examiner-Id": "EXAMINER-42" }
      );

      assert.equal(sentMethod, "PUT");
      assert.ok(requestedUrl.includes("/api/cases/CASE-1/legal/provisions/CLM-1/elements/BSA-65B-4-A"));
      assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-42");
      assert.equal(sentHeaders["Content-Type"], "application/json");
      assert.equal(sentHeaders["Accept"], "application/json");
      assert.deepEqual(sentBody, { assessmentStatus: "SUPPORTED", assessmentNotes: "Verified against syslog" });
      assert.equal(res.elementId, "CLE_001");
      assert.equal(res.assessmentStatus, "SUPPORTED");
      assert.equal(res.covered, true);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.delete sends DELETE request with query parameters and custom headers", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let sentMethod = "";
    let sentHeaders = null;
    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        sentMethod = options?.method;
        sentHeaders = options?.headers;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ deleted: true, mappingId: "CLM-123" }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.delete(
        "/api/cases/CASE-1/legal/provisions/CLM-123",
        { archive_only: true },
        undefined,
        15000,
        { "X-Examiner-Id": "EXAMINER-1" }
      );

      assert.equal(sentMethod, "DELETE");
      assert.ok(requestedUrl.includes("/api/cases/CASE-1/legal/provisions/CLM-123"));
      assert.ok(requestedUrl.includes("archive_only=true"));
      assert.equal(sentHeaders["X-Examiner-Id"], "EXAMINER-1");
      assert.equal(res.deleted, true);
      assert.equal(res.mappingId, "CLM-123");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.post handles query parameters in addition to request body", async () => {
    const originalFetch = globalThis.fetch;
    let requestedUrl = "";
    let sentMethod = "";
    let sentBody = null;
    try {
      globalThis.fetch = async (url, options) => {
        requestedUrl = String(url);
        sentMethod = options?.method;
        sentBody = options?.body ? JSON.parse(options.body) : null;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ caseId: "CASE-1", suggestions: [], totalCount: 0 }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.post(
        "/api/cases/CASE-1/legal/suggest",
        undefined,
        { limit: 25 }
      );

      assert.equal(sentMethod, "POST");
      assert.ok(requestedUrl.includes("/api/cases/CASE-1/legal/suggest"));
      assert.ok(requestedUrl.includes("limit=25"));
      assert.equal(sentBody, null);
      assert.equal(res.caseId, "CASE-1");
      assert.equal(res.totalCount, 0);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.get propagates custom headers", async () => {
    const originalFetch = globalThis.fetch;
    let sentHeaders = null;
    try {
      globalThis.fetch = async (_url, options) => {
        sentHeaders = options?.headers;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ status: "ok" }),
        };
      };

      const { apiClient } = await import("../src/services/apiClient.ts");
      await apiClient.get("/api/health", undefined, undefined, 15000, {
        "X-Custom-Client": "ForensicLens-Test",
      });

      assert.equal(sentHeaders["X-Custom-Client"], "ForensicLens-Test");
      assert.equal(sentHeaders["Accept"], "application/json");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient handles 204 No Content with empty object response", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => ({
        ok: true,
        status: 204,
        headers: new Headers(),
        text: async () => "",
      });

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.delete("/api/cases/CASE-1/legal/provisions/CLM-1");
      assert.deepEqual(res, {});
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient handles 200 OK with empty body gracefully", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => ({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => {
          throw new SyntaxError("Unexpected end of JSON input");
        },
      });

      const { apiClient } = await import("../src/services/apiClient.ts");
      const res = await apiClient.post("/api/cases/CASE-1/empty-action");
      assert.deepEqual(res, {});
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient handles non-JSON plain text error response", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 500,
        headers: new Headers({ "content-type": "text/plain" }),
        text: async () => "Internal server failure in upstream database.",
      });

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");
      await assert.rejects(
        async () => {
          await apiClient.get("/api/failing-endpoint");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 500);
          assert.equal(err.message, "Internal server failure in upstream database.");
          assert.equal(err.details, "Internal server failure in upstream database.");
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient handles non-JSON HTML error response (e.g. 502 Bad Gateway)", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 502,
        headers: new Headers({ "content-type": "text/html" }),
        text: async () => "<html><body>502 Bad Gateway</body></html>",
      });

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");
      await assert.rejects(
        async () => {
          await apiClient.get("/api/gateway-down");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 502);
          assert.equal(err.message, "<html><body>502 Bad Gateway</body></html>");
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  test("apiClient.delete handles 404 ApiError when mapping does not exist", async () => {
    const originalFetch = globalThis.fetch;
    try {
      globalThis.fetch = async () => ({
        ok: false,
        status: 404,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ detail: "Mapping 'CLM-MISSING' not found in case 'CASE-1'." }),
      });

      const { apiClient, ApiError } = await import("../src/services/apiClient.ts");
      await assert.rejects(
        async () => {
          await apiClient.delete("/api/cases/CASE-1/legal/provisions/CLM-MISSING");
        },
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.status, 404);
          assert.ok(err.message.includes("Mapping 'CLM-MISSING' not found"));
          return true;
        }
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // =========================================================================
  // Examiner Identity Utility Tests
  // =========================================================================

  test("examiner identity utility: getExaminerId returns default EXAMINER-1 when storage is empty", async () => {
    const { getExaminerId, DEFAULT_EXAMINER_ID } = await import("../src/services/examiner.ts");
    assert.equal(getExaminerId(), DEFAULT_EXAMINER_ID);
    assert.equal(DEFAULT_EXAMINER_ID, "EXAMINER-1");
  });

  test("examiner identity utility: setExaminerId, getExaminerId, and clearExaminerId manage persisted identity", async () => {
    const storageMap = {};
    const originalLocalStorage = globalThis.localStorage;
    globalThis.localStorage = {
      getItem: (key) => storageMap[key] || null,
      setItem: (key, val) => { storageMap[key] = String(val); },
      removeItem: (key) => { delete storageMap[key]; },
    };

    try {
      const {
        getExaminerId,
        setExaminerId,
        clearExaminerId,
        EXAMINER_ID_STORAGE_KEY,
        DEFAULT_EXAMINER_ID,
      } = await import("../src/services/examiner.ts");

      assert.equal(getExaminerId(), DEFAULT_EXAMINER_ID);

      setExaminerId("EXAMINER-SPECIALIST-99");
      assert.equal(storageMap[EXAMINER_ID_STORAGE_KEY], "EXAMINER-SPECIALIST-99");
      assert.equal(getExaminerId(), "EXAMINER-SPECIALIST-99");

      clearExaminerId();
      assert.equal(storageMap[EXAMINER_ID_STORAGE_KEY], undefined);
      assert.equal(getExaminerId(), DEFAULT_EXAMINER_ID);
    } finally {
      globalThis.localStorage = originalLocalStorage;
    }
  });

  test("examiner identity utility: getExaminerHeaders attaches X-Examiner-Id header", async () => {
    const { getExaminerHeaders, EXAMINER_HEADER_NAME } = await import("../src/services/examiner.ts");
    const headers = getExaminerHeaders("EXAMINER-AUDIT-1");
    assert.equal(headers[EXAMINER_HEADER_NAME], "EXAMINER-AUDIT-1");
    assert.equal(EXAMINER_HEADER_NAME, "X-Examiner-Id");
  });

  test("examiner identity utility: withExaminerHeaders merges examiner header with existing headers", async () => {
    const { withExaminerHeaders } = await import("../src/services/examiner.ts");
    const merged = withExaminerHeaders({ "X-Custom": "test-val" }, "EXAMINER-CUSTOM");
    assert.equal(merged["X-Examiner-Id"], "EXAMINER-CUSTOM");
    assert.equal(merged["X-Custom"], "test-val");
  });

  test("examiner identity utility: isProductionAuthError detects production fail-closed 403", async () => {
    const { isProductionAuthError } = await import("../src/services/examiner.ts");
    const prodError = {
      status: 403,
      message: "Header-based examiner authentication is disabled in production environments. An authenticated identity provider is required.",
    };
    const genericForbidden = {
      status: 403,
      message: "Access forbidden.",
    };
    const notFound = {
      status: 404,
      message: "Not found.",
    };

    assert.equal(isProductionAuthError(prodError), true);
    assert.equal(isProductionAuthError(genericForbidden), false);
    assert.equal(isProductionAuthError(notFound), false);
    assert.equal(isProductionAuthError(null), false);
  });

  test("examiner identity utility: formatExaminerError formats production 403 and 401 with appropriate messages", async () => {
    const { formatExaminerError, PRODUCTION_AUTH_NOTICE } = await import("../src/services/examiner.ts");
    const prodError = {
      status: 403,
      message: "Header-based examiner authentication is disabled in production environments. An authenticated identity provider is required.",
    };
    const authError = {
      status: 401,
      message: "Authentication required: Examiner identity must be provided.",
    };

    assert.equal(formatExaminerError(prodError), PRODUCTION_AUTH_NOTICE);
    assert.equal(formatExaminerError(authError), "Authentication required: Please specify an examiner identifier.");
  });

  test("mutation workflow: attaches X-Examiner-Id on POST, PUT, DELETE mutation requests", async () => {
    const originalFetch = globalThis.fetch;
    const capturedRequests = [];
    try {
      globalThis.fetch = async (url, options) => {
        capturedRequests.push({
          url: String(url),
          method: options?.method,
          headers: options?.headers,
        });
        return {
          ok: true,
          status: 200,
          headers: new Headers({ "content-type": "application/json" }),
          json: async () => ({ success: true }),
        };
      };

      const { apiClient, withExaminerHeaders } = await import("../src/services/apiClient.ts");

      // 1. Create mapping (POST)
      await apiClient.post(
        "/api/cases/CASE-1/legal/provisions",
        { legalId: "LEG-BSA-SEC-63" },
        undefined,
        undefined,
        15000,
        withExaminerHeaders(undefined, "EXAMINER-AUTO")
      );

      // 2. Update evaluation (PUT)
      await apiClient.put(
        "/api/cases/CASE-1/legal/provisions/CLM-1/elements/BSA-65B-4-A",
        { assessmentStatus: "SUPPORTED" },
        undefined,
        undefined,
        15000,
        withExaminerHeaders(undefined, "EXAMINER-AUTO")
      );

      // 3. Link evidence (POST)
      await apiClient.post(
        "/api/cases/CASE-1/legal/provisions/CLM-1/elements/BSA-65B-4-A/evidence",
        { evidenceId: "EV_1" },
        undefined,
        undefined,
        15000,
        withExaminerHeaders(undefined, "EXAMINER-AUTO")
      );

      // 4. Unlink evidence (DELETE)
      await apiClient.delete(
        "/api/cases/CASE-1/legal/provisions/CLM-1/elements/BSA-65B-4-A/evidence/LNK-1",
        undefined,
        undefined,
        15000,
        withExaminerHeaders(undefined, "EXAMINER-AUTO")
      );

      // 5. Delete mapping (DELETE)
      await apiClient.delete(
        "/api/cases/CASE-1/legal/provisions/CLM-1",
        { archive_only: false },
        undefined,
        15000,
        withExaminerHeaders(undefined, "EXAMINER-AUTO")
      );

      assert.equal(capturedRequests.length, 5);
      for (const req of capturedRequests) {
        assert.equal(
          req.headers["X-Examiner-Id"],
          "EXAMINER-AUTO",
          `Expected X-Examiner-Id on ${req.method} ${req.url}`
        );
      }
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
