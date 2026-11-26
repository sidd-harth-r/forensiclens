/**
 * LIVE-SERVER INTEGRATION TEST
 *
 * This file contains end-to-end contract tests for the workflow service API.
 * It requires a running ForensicLens backend on http://127.0.0.1:8000.
 *
 * The workflow IDs, case IDs, and report IDs used in assertions below are
 * identifiers from a specific sample acceptance run performed during
 * implementation validation. They will NOT exist in a fresh installation.
 *
 * Known test gaps (tracked for a follow-up PR):
 *   - No mocked unit tests for startWorkflow, retryWorkflow, getCaseWorkflow
 *     (non-API-mode paths).
 *   - retryWorkflow is not exercised by any test in this file.
 *   - Assertions are tied to historical runtime data; a re-run on a fresh
 *     environment will require new acceptance identifiers.
 *
 * To run against a live server:
 *   node --test frontend/tests/workflowService.test.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";

process.env.VITE_API_BASE_URL = "http://127.0.0.1:8000";

const {
  startWorkflow,
  getWorkflowStatus,
  retryWorkflow,
  getCaseWorkflow,
} = await import("../src/services/workflow.ts");

test("Workflow Service - Contracts and Operations", async (t) => {
  await t.test("getWorkflowStatus fetches workflow status from backend", async () => {
    const res = await getWorkflowStatus("WF_BE94D299DA79");
    assert.equal(res.workflow.workflowId, "WF_BE94D299DA79");
    assert.equal(res.workflow.caseId, "CASE-4A82E06F");
    assert.equal(res.workflow.status, "COMPLETED");
    assert.equal(res.workflow.stages.length, 10);
    assert.equal(res.isFinished, true);
  });

  await t.test("getCaseWorkflow retrieves workflow by case ID", async () => {
    const wf = await getCaseWorkflow("CASE-4A82E06F");
    assert.ok(wf);
    assert.equal(wf.caseId, "CASE-4A82E06F");
    assert.equal(wf.status, "COMPLETED");
    assert.equal(wf.stages.length, 10);
  });

  await t.test("workflow stages contain verified metrics and duration", async () => {
    const res = await getWorkflowStatus("WF_BE94D299DA79");
    const stages = res.workflow.stages;

    // Check specific stages
    const caseStage = stages.find(s => s.stage === "CASE_CREATION");
    assert.equal(caseStage.status, "COMPLETED");
    assert.equal(caseStage.metrics.caseId, "CASE-4A82E06F");

    const evidenceStage = stages.find(s => s.stage === "EVIDENCE_INGESTION");
    assert.equal(evidenceStage.status, "COMPLETED");
    assert.ok(evidenceStage.metrics.sha256);

    const claimStage = stages.find(s => s.stage === "CLAIM_EXTRACTION");
    assert.equal(claimStage.status, "COMPLETED");
    assert.equal(claimStage.metrics.extractedClaimsCount, 3);

    const reportStage = stages.find(s => s.stage === "REPORT_READY");
    assert.equal(reportStage.status, "COMPLETED");
    assert.equal(reportStage.metrics.reportId, "RPT_030657F5D177");
    assert.ok(reportStage.metrics.contentHash);
  });
});
