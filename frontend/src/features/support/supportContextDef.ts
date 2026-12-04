import { createContext } from "react";
import type { CustomerMeOut } from "../../types/api";

export interface SupportAuthContextValue {
  orgSlug: string;
  token: string | null;
  customer: CustomerMeOut | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string) => Promise<void>;
  logout: () => void;
}

export const SupportAuthContext = createContext<SupportAuthContextValue | null>(null);
