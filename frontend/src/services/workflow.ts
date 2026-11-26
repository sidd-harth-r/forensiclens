import { apiClient, isApiMode } from "./apiClient.ts";
import type {
  StartWorkflowResponse,
  WorkflowRun,
  WorkflowStatusResponse,
} from "../types/workflow.ts";

export async function startWorkflow(formData: FormData): Promise<StartWorkflowResponse> {
  if (isApiMode) {
    return await apiClient.postFormData<StartWorkflowResponse>(
      "/api/workflow/start",
      formData
    );
  }
  return {
    workflowId: `WF_FIXTURE_${Date.now()}`,
    caseId: "CASE-DEMO",
    caseName: "Demo Investigation",
    status: "COMPLETED",
    message: "Workflow started in client offline mode.",
  };
}

export async function getWorkflowStatus(
  workflowId: string,
  signal?: AbortSignal
): Promise<WorkflowStatusResponse> {
  if (isApiMode) {
    return await apiClient.get<WorkflowStatusResponse>(
      `/api/workflow/${encodeURIComponent(workflowId)}/status`,
      undefined,
      signal
    );
  }
  throw new Error("Live polling only supported in API mode.");
}

export async function retryWorkflow(workflowId: string): Promise<StartWorkflowResponse> {
  if (isApiMode) {
    return await apiClient.post<StartWorkflowResponse>(
      `/api/workflow/${encodeURIComponent(workflowId)}/retry`
    );
  }
  return {
    workflowId,
    caseId: "CASE-DEMO",
    caseName: "Demo Investigation",
    status: "RUNNING",
    message: "Retried in client offline mode.",
  };
}

export async function getCaseWorkflow(caseId: string): Promise<WorkflowRun | null> {
  if (isApiMode) {
    try {
      const res = await apiClient.get<WorkflowRun | null>(
        `/api/workflow/cases/${encodeURIComponent(caseId)}`
      );
      if (!res || !res.workflowId || !Array.isArray(res.stages)) {
        return null;
      }
      return res;
    } catch {
      return null;
    }
  }
  return null;
}
