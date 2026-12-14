import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { ApiClientError } from "../lib/apiClient";
import { authService } from "../services/authService";
import { healthService } from "../services/healthService";

describe("Auth flows and protected routing", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(healthService, "getLiveness").mockResolvedValue({ status: "ok" });
  });

  it("redirects unauthenticated user from /dashboard to /login", async () => {
    window.history.pushState({}, "", "/dashboard");
    vi.spyOn(authService, "refresh").mockRejectedValue(new Error("No cookie"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Sign in to AegisSupport/i)).toBeInTheDocument();
    });
  });

  it("validates login form and surfaces server error on invalid credentials", async () => {
    window.history.pushState({}, "", "/login");
    vi.spyOn(authService, "refresh").mockRejectedValue(new Error("No cookie"));
    vi.spyOn(authService, "login").mockRejectedValue(
      new ApiClientError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText(/Work email/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Sign in/i }));
    await waitFor(() => {
      expect(screen.getByText(/Enter a valid email address/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Work email/i), {
      target: { value: "owner@acme.io" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "WrongPassword123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign in/i }));

    await waitFor(() => {
      expect(screen.getByText(/Invalid email or password/i)).toBeInTheDocument();
    });
  });

  it("registers a new organization and navigates to dashboard", async () => {
    window.history.pushState({}, "", "/register");
    vi.spyOn(authService, "refresh").mockRejectedValue(new Error("No cookie"));
    vi.spyOn(authService, "register").mockResolvedValue({
      user: {
        id: "user-1",
        email: "alex@acme.io",
        full_name: "Alex Rivera",
        is_active: true,
      },
      organization: {
        id: "org-1",
        name: "Acme Support",
        slug: "acme-support",
        status: "active",
        role: "owner",
      },
      access_token: "jwt-token-123",
    });
    vi.spyOn(authService, "getMe").mockResolvedValue({
      id: "user-1",
      email: "alex@acme.io",
      full_name: "Alex Rivera",
      memberships: [
        {
          organization_id: "org-1",
          organization_name: "Acme Support",
          organization_slug: "acme-support",
          role: "owner",
        },
      ],
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText(/Full name/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Full name/i), {
      target: { value: "Alex Rivera" },
    });
    fireEvent.change(screen.getByLabelText(/Organization name/i), {
      target: { value: "Acme Support" },
    });
    fireEvent.change(screen.getByLabelText(/Work email/i), {
      target: { value: "alex@acme.io" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "StrongPassword123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Create organization/i }));

    await waitFor(() => {
      expect(screen.getByText(/Alex Rivera/)).toBeInTheDocument();
      expect(screen.getByLabelText(/Active organization/i)).toBeInTheDocument();
      expect(
        screen.getByRole("option", { name: /Acme Support \(owner\)/ })
      ).toBeInTheDocument();
    });
  });
});
