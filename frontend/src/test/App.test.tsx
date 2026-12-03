import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";
import { authService } from "../services/authService";
import { healthService } from "../services/healthService";

describe("App baseline", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.pushState({}, "", "/");
  });

  it("renders platform heading and displays API status from health endpoint", async () => {
    vi.spyOn(authService, "refresh").mockRejectedValue(new Error("No session"));
    vi.spyOn(healthService, "getLiveness").mockResolvedValue({ status: "ok" });

    render(<App />);

    expect(
      screen.getByText(/Autonomous AI Customer Support Platform/i)
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/API Status: ok/i)).toBeInTheDocument();
    });
  });
});
