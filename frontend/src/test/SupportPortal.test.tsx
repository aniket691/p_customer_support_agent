import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { authService } from "../services/authService";
import { supportService } from "../services/supportService";

const ORG = { name: "Acme Support", slug: "acme-support" };

describe("Consumer support portal", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.history.pushState({}, "", "/support/acme-support");
    vi.spyOn(authService, "refresh").mockRejectedValue(new Error("No cookie"));
    vi.spyOn(supportService, "getOrganization").mockResolvedValue(ORG);
  });

  it("signs a customer in and shows their ticket list", async () => {
    vi.spyOn(supportService, "login").mockResolvedValue({
      access_token: "customer-token",
      token_type: "bearer",
      expires_in: 3600,
      customer: {
        id: "cust-1",
        organization_id: "org-1",
        email: "cara@example.com",
        name: "Cara Customer",
      },
    });
    vi.spyOn(supportService, "listTickets").mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Sign in to get support/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "cara@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: "CustomerPassword123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Your tickets/i)).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(screen.getByText(/You have no tickets yet/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/cara@example.com/i)).toBeInTheDocument();
  });

  it("validates the customer login form before calling the API", async () => {
    const loginSpy = vi.spyOn(supportService, "login");

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText(/Sign in to get support/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Enter a valid email address/i)).toBeInTheDocument();
    });
    expect(loginSpy).not.toHaveBeenCalled();
  });
});
