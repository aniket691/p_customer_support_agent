import { apiRequest, refreshSession } from "../lib/apiClient";
import type {
  LoginRequest,
  LoginResponse,
  MeResponse,
  RegisterRequest,
  RegisterResponse,
} from "../types/api";

export const authService = {
  register: (payload: RegisterRequest) =>
    apiRequest<RegisterResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: LoginRequest) =>
    apiRequest<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  refresh: () => refreshSession(),

  logout: () =>
    apiRequest<void>("/auth/logout", { method: "POST" }, false),

  getMe: () => apiRequest<MeResponse>("/auth/me"),
};
