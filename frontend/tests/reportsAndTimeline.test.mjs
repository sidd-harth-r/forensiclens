import test from "node:test";
import assert from "node:assert/strict";

import {
  generateReport,
  listReports,
  getReportMetadata,
  getReportContent,
  getReportDownloadUrl,
} from "../src/services/reports.ts";

test("Reports Service - API Contracts and URL Construction", async (t) => {
  await t.test("getReportDownloadUrl formats path with proper encoding", () => {
    const url = getReportDownloadUrl("CASE-DEMO", "RPT_123456");
    assert.ok(url.includes("/api/cases/CASE-DEMO/reports/RPT_123456/download"));
  });

  await t.test("listReports returns empty list when caseId is empty", async () => {
    const res = await listReports("", { apiMode: false });
    assert.deepEqual(res, { items: [], total: 0 });
  });

  await t.test("generateReport produces expected record structure in fixture mode", async () => {
    const res = await generateReport(
      "CASE-DEMO",
      {
        format: "HTML",
        title: "Test Report",
      },
      { apiMode: false }
    );

    assert.ok(res.reportId.startsWith("RPT_"));
    assert.equal(res.caseId, "CASE-DEMO");
    assert.ok(res.reportPath.endsWith(".html"));
    assert.equal(res.contentHash, "FIXTURE_MODE_CONTENT_HASH");
  });
});
