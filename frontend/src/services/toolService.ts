import { apiRequest } from "../lib/apiClient";
import type {
  ApprovalRequestOut,
  ToolCreateRequest,
  ToolOut,
  ToolTestResult,
  ToolUpdateRequest,
} from "../types/api";

export const toolService = {
  list: (orgId: string) => apiRequest<ToolOut[]>(`/organizations/${orgId}/tools`),

  create: (orgId: string, payload: ToolCreateRequest) =>
    apiRequest<ToolOut>(`/organizations/${orgId}/tools`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  update: (orgId: string, toolId: string, payload: ToolUpdateRequest) =>
    apiRequest<ToolOut>(`/organizations/${orgId}/tools/${toolId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  remove: (orgId: string, toolId: string) =>
    apiRequest<void>(`/organizations/${orgId}/tools/${toolId}`, {
      method: "DELETE",
    }),

  test: (orgId: string, toolId: string, inputPayload: Record<string, unknown>) =>
    apiRequest<ToolTestResult>(`/organizations/${orgId}/tools/${toolId}/test`, {
      method: "POST",
      body: JSON.stringify({ input_payload: inputPayload }),
    }),

  listApprovals: (orgId: string, status = "pending") =>
    apiRequest<ApprovalRequestOut[]>(
      `/organizations/${orgId}/approvals?status=${encodeURIComponent(status)}`
    ),

  approve: (orgId: string, approvalId: string, note?: string) =>
    apiRequest<ApprovalRequestOut>(
      `/organizations/${orgId}/approvals/${approvalId}/approve`,
      {
        method: "POST",
        body: JSON.stringify({ note: note?.trim() || null }),
      }
    ),

  reject: (orgId: string, approvalId: string, note: string) =>
    apiRequest<ApprovalRequestOut>(
      `/organizations/${orgId}/approvals/${approvalId}/reject`,
      {
        method: "POST",
        body: JSON.stringify({ note }),
      }
    ),
};
