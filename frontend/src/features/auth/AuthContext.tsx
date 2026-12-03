import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { setAccessToken, getAccessToken } from "../../lib/apiClient";
import { authService } from "../../services/authService";
import type { LoginRequest, MeResponse, RegisterRequest } from "../../types/api";
import { AuthContext } from "./authContextDef";

const ACTIVE_ORG_STORAGE_KEY = "aegis_active_org_id";

interface AuthProviderProps {
  children: ReactNode;
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [user, setUser] = useState<MeResponse | null>(null);
  const [selectedOrgId, setSelectedOrgId] = useState<string | null>(() => {
    try {
      return window.localStorage.getItem(ACTIVE_ORG_STORAGE_KEY);
    } catch {
      return null;
    }
  });
  const [isLoading, setIsLoading] = useState(true);

  const setActiveOrgId = useCallback((orgId: string) => {
    setSelectedOrgId(orgId);
    try {
      window.localStorage.setItem(ACTIVE_ORG_STORAGE_KEY, orgId);
    } catch {
      // ignore storage failure in restricted environments
    }
  }, []);

  const refreshProfile = useCallback(async () => {
    const profile = await authService.getMe();
    setUser(profile);
  }, []);

  const hydrateSession = useCallback(async () => {
    try {
      // Only refresh when we have no access token yet. Combined with the
      // single-flight refresh in apiClient, this keeps StrictMode's double
      // effect from replaying a rotated refresh token.
      if (!getAccessToken()) {
        const refreshed = await authService.refresh();
        if (!refreshed) {
          setAccessToken(null);
          setUser(null);
          return;
        }
      }
      const profile = await authService.getMe();
      setUser(profile);
    } catch {
      setAccessToken(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void hydrateSession();
  }, [hydrateSession]);

  const activeOrg = useMemo(() => {
    const memberships = user?.memberships ?? [];
    if (memberships.length === 0) return null;
    return (
      memberships.find((m) => m.organization_id === selectedOrgId) ?? memberships[0]
    );
  }, [user, selectedOrgId]);

  const login = useCallback(async (payload: LoginRequest) => {
    const res = await authService.login(payload);
    setAccessToken(res.access_token);
    const profile = await authService.getMe();
    setUser(profile);
  }, []);

  const register = useCallback(
    async (payload: RegisterRequest) => {
      const res = await authService.register(payload);
      setAccessToken(res.access_token);
      setActiveOrgId(res.organization.id);
      const profile = await authService.getMe();
      setUser(profile);
    },
    [setActiveOrgId]
  );

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        activeOrg,
        setActiveOrgId,
        refreshProfile,
        isLoading,
        isAuthenticated: user !== null,
        login,
        register,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
