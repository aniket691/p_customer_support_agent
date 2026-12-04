import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { supportService } from "../../services/supportService";
import type { CustomerAuthResponse, CustomerMeOut } from "../../types/api";
import { SupportAuthContext, type SupportAuthContextValue } from "./supportContextDef";

const TOKEN_STORAGE_PREFIX = "aegis_support_token:";

function readToken(orgSlug: string): string | null {
  try {
    return window.localStorage.getItem(`${TOKEN_STORAGE_PREFIX}${orgSlug}`);
  } catch {
    return null;
  }
}

function writeToken(orgSlug: string, token: string | null): void {
  try {
    const key = `${TOKEN_STORAGE_PREFIX}${orgSlug}`;
    if (token) {
      window.localStorage.setItem(key, token);
    } else {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Storage may be unavailable (private mode); the in-memory session still works.
  }
}

interface SupportAuthProviderProps {
  orgSlug: string;
  children: ReactNode;
}

export function SupportAuthProvider({ orgSlug, children }: SupportAuthProviderProps) {
  const [token, setToken] = useState<string | null>(() => readToken(orgSlug));
  const [customer, setCustomer] = useState<CustomerMeOut | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(readToken(orgSlug)));

  useEffect(() => {
    const stored = readToken(orgSlug);
    setToken(stored);
    setCustomer(null);

    if (!stored) {
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    setIsLoading(true);
    supportService
      .me(orgSlug, stored)
      .then((me) => {
        if (!cancelled) {
          setCustomer(me);
        }
      })
      .catch(() => {
        if (!cancelled) {
          writeToken(orgSlug, null);
          setToken(null);
          setCustomer(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [orgSlug]);

  const applySession = useCallback(
    (response: CustomerAuthResponse) => {
      writeToken(orgSlug, response.access_token);
      setToken(response.access_token);
      setCustomer({ ...response.customer, organization_slug: orgSlug });
    },
    [orgSlug]
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const response = await supportService.login(orgSlug, { email, password });
      applySession(response);
    },
    [applySession, orgSlug]
  );

  const register = useCallback(
    async (name: string, email: string, password: string) => {
      const response = await supportService.register(orgSlug, { name, email, password });
      applySession(response);
    },
    [applySession, orgSlug]
  );

  const logout = useCallback(() => {
    writeToken(orgSlug, null);
    setToken(null);
    setCustomer(null);
  }, [orgSlug]);

  const value = useMemo<SupportAuthContextValue>(
    () => ({
      orgSlug,
      token,
      customer,
      isLoading,
      isAuthenticated: Boolean(token && customer),
      login,
      register,
      logout,
    }),
    [orgSlug, token, customer, isLoading, login, register, logout]
  );

  return <SupportAuthContext.Provider value={value}>{children}</SupportAuthContext.Provider>;
}
