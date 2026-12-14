import { apiRequest } from "../lib/apiClient";
import type { AgentPerformance, AnalyticsOverview, AuditLogList } from "../types/api";

function windowQuery(fromDate?: string, toDate?: string): string {
  const params = new URLSearchParams();
  if (fromDate) {
    params.set("from_date", fromDate);
  }
  if (toDate) {
    params.set("to_date", toDate);
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

export const analyticsService = {
  overview: (orgId: string, fromDate?: string, toDate?: string) =>
    apiRequest<AnalyticsOverview>(
      `/organizations/${orgId}/analytics/overview${windowQuery(fromDate, toDate)}`
    ),

  agentPerformance: (orgId: string, fromDate?: string, toDate?: string) =>
    apiRequest<AgentPerformance>(
      `/organizations/${orgId}/analytics/agent-performance${windowQuery(fromDate, toDate)}`
    ),

  auditLogs: (
    orgId: string,
    params: { action?: string; actorType?: string; limit?: number; offset?: number } = {}
  ) => {
    const search = new URLSearchParams();
    if (params.action) {
      search.set("action", params.action);
    }
    if (params.actorType) {
      search.set("actor_type", params.actorType);
    }
    search.set("limit", String(params.limit ?? 100));
    search.set("offset", String(params.offset ?? 0));
    return apiRequest<AuditLogList>(
      `/organizations/${orgId}/audit-logs?${search.toString()}`
    );
  },
};
