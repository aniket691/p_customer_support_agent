import { createContext } from "react";
import type {
  LoginRequest,
  MembershipSummaryOut,
  MeResponse,
  RegisterRequest,
} from "../../types/api";

export interface AuthContextValue {
  user: MeResponse | null;
  activeOrg: MembershipSummaryOut | null;
  setActiveOrgId: (orgId: string) => void;
  refreshProfile: () => Promise<void>;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (payload: LoginRequest) => Promise<void>;
  register: (payload: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
