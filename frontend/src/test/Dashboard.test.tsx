import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { analyticsService } from "../services/analyticsService";
import { authService } from "../services/authService";
import { healthService } from "../services/healthService";

const OVERVIEW = {
  total_conversations: 12,
  ai_resolved_count: 9,
  ai_resolution_rate: 75,
  escalation_count: 2,
  escalation_rate: 16.67,
  avg_agent_latency_ms: 1450,
  avg_csat_rating: 4.5,
  pending_approvals: 1,
};

const PERFORMANCE = {
  runs_by_status: { completed: 10, escalated: 2 },
  top_intents: [{ intent: "order_status", count: 10 }],
  avg_confidence: 0.87,
  tool_success_rate: 92.5,
  daily_volume: [
    { date: "2026-12-09", count: 3 },
    { date: "2026-12-10", count: 0 },
    { date: "2026-12-11", count: 9 },
  ],
};

const AUDIT = {
  items: [
    {
      id: "log-1",
      actor_type: "user",
      actor_id: "user-1",
      action: "conversation.updated",
      resource_type: "conversation",
      resource_id: "12345678-aaaa-bbbb-cccc-ddddeeeeffff",
      details: {},
      ip_address: null,
      created_at: "2026-12-11T10:00:00Z",
    },
  ],
  total: 1,
  limit: 10,
  offset: 0,
};

describe("Operations console", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(healthService, "getLiveness").mockResolvedValue({ status: "ok" });
    vi.spyOn(authService, "refresh").mockResolvedValue({
      access_token: "token-1",
      expires_in: 900,
    });
    vi.spyOn(authService, "getMe").mockResolvedValue({
      id: "user-1",
      email: "owner@acme.io",
      full_name: "Owen Owner",
      memberships: [
        {
          organization_id: "org-1",
          organization_name: "Acme Support",
          organization_slug: "acme-support",
          role: "viewer",
        },
      ],
    });
    vi.spyOn(analyticsService, "overview").mockResolvedValue(OVERVIEW);
    vi.spyOn(analyticsService, "agentPerformance").mockResolvedValue(PERFORMANCE);
    vi.spyOn(analyticsService, "auditLogs").mockResolvedValue(AUDIT);
  });

  it("renders KPI cards, agent quality, and audit events for a viewer", async () => {
    window.history.pushState({}, "", "/dashboard");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Operations console")).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(screen.getByText("AI resolution rate")).toBeInTheDocument();
    });

    expect(screen.getByText("75.0%")).toBeInTheDocument();
    expect(screen.getByText("1450 ms")).toBeInTheDocument();
    expect(screen.getByText("4.5 / 5")).toBeInTheDocument();
    expect(screen.getByText("92.5%")).toBeInTheDocument();
    expect(screen.getByText("conversation.updated")).toBeInTheDocument();
    expect(screen.getAllByText(/Acme Support \(viewer\)/).length).toBeGreaterThan(0);
  });

  it("sends audit filters to the API and refuses to page past the end", async () => {
    window.history.pushState({}, "", "/dashboard");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("conversation.updated")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Filter by action/i), {
      target: { value: "conversation.updated" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Apply/i }));

    await waitFor(() => {
      expect(analyticsService.auditLogs).toHaveBeenLastCalledWith(
        "org-1",
        expect.objectContaining({ action: "conversation.updated", offset: 0 })
      );
    });

    expect(screen.getByRole("button", { name: /Next/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Previous/i })).toBeDisabled();
  });
});
