import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { authService } from "../services/authService";
import { healthService } from "../services/healthService";
import { organizationService } from "../services/organizationService";

describe("Organization management UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(healthService, "getLiveness").mockResolvedValue({ status: "ok" });
    vi.spyOn(authService, "refresh").mockResolvedValue({
      access_token: "token-1",
      expires_in: 900,
    });
  });

  it("shows read-only settings for viewer role and hides save button", async () => {
    vi.spyOn(authService, "getMe").mockResolvedValue({
      id: "user-1",
      email: "viewer@acme.io",
      full_name: "Vera Viewer",
      memberships: [
        {
          organization_id: "org-1",
          organization_name: "Acme Support",
          organization_slug: "acme-support",
          role: "viewer",
        },
      ],
    });
    vi.spyOn(organizationService, "get").mockResolvedValue({
      id: "org-1",
      name: "Acme Support",
      slug: "acme-support",
      status: "active",
      settings: { timezone: "UTC", support_email: "help@acme.io" },
    });

    window.history.pushState({}, "", "/organizations/org-1/settings");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Read-only view/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Save settings/i })).not.toBeInTheDocument();
  });

  it("allows admin/owner to add a member and renders member list", async () => {
    vi.spyOn(authService, "getMe").mockResolvedValue({
      id: "user-1",
      email: "owner@acme.io",
      full_name: "Owen Owner",
      memberships: [
        {
          organization_id: "org-1",
          organization_name: "Acme Support",
          organization_slug: "acme-support",
          role: "owner",
        },
      ],
    });
    vi.spyOn(organizationService, "listMembers").mockResolvedValue([
      {
        id: "mem-1",
        user_id: "user-1",
        email: "owner@acme.io",
        full_name: "Owen Owner",
        role: "owner",
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    const addSpy = vi.spyOn(organizationService, "addMember").mockResolvedValue({
      id: "mem-2",
      user_id: "user-2",
      email: "agent@acme.io",
      full_name: "Ada Agent",
      role: "agent",
      created_at: "2026-12-02T00:01:00Z",
    });

    window.history.pushState({}, "", "/organizations/org-1/members");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Owen Owner")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/User email/i), {
      target: { value: "agent@acme.io" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add member/i }));

    await waitFor(() => {
      expect(addSpy).toHaveBeenCalledWith("org-1", {
        email: "agent@acme.io",
        role: "agent",
      });
    });
  });
});
