import { apiRequest } from "../lib/apiClient";
import type { HealthResponse, ReadinessResponse } from "../types/api";

export const healthService = {
  getLiveness: () => apiRequest<HealthResponse>("/health"),
  getReadiness: () => apiRequest<ReadinessResponse>("/health/ready"),
};
