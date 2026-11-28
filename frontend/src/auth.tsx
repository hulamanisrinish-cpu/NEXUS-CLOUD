import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, getOrgId, getTokens, setOrgId, setTokens, TOKENS_CHANGED, UNAUTHORIZED } from "./api";
import type { Me, Organization } from "./types";

interface AuthState {
  me: Me | null;
  organizations: Organization[];
  loading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (input: {
    email: string;
    password: string;
    full_name: string;
    organization_name: string;
    organization_slug: string;
  }) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  selectOrganization: (id: number) => void;
  can: (permission: string) => boolean;
  activeOrganization: Organization | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadIdentity = useCallback(async () => {
    if (!getTokens()) {
      setMe(null);
      setOrganizations([]);
      setLoading(false);
      return;
    }
    try {
      const [identity, orgs] = await Promise.all([
        api<Me>("/auth/me"),
        api<Organization[]>("/organizations", { skipOrg: true }),
      ]);
      setMe(identity);
      setOrganizations(orgs);
      const stored = getOrgId();
      const valid = orgs.some((org) => org.id === stored);
      if (!valid && orgs.length > 0) setOrgId(orgs[0].id);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load session");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadIdentity();
  }, [loadIdentity]);

  useEffect(() => {
    const onUnauthorized = () => {
      setMe(null);
      setOrganizations([]);
      setOrgId(null);
    };
    const onTokens = () => {
      if (!getTokens()) onUnauthorized();
    };
    window.addEventListener(UNAUTHORIZED, onUnauthorized);
    window.addEventListener(TOKENS_CHANGED, onTokens);
    return () => {
      window.removeEventListener(UNAUTHORIZED, onUnauthorized);
      window.removeEventListener(TOKENS_CHANGED, onTokens);
    };
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      setLoading(true);
      setError(null);
      try {
        const tokens = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
          method: "POST",
          body: { email, password },
          skipAuth: true,
          skipOrg: true,
        });
        setTokens(tokens);
        await loadIdentity();
      } catch (err) {
        const message = err instanceof Error ? err.message : "Login failed";
        setError(message);
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [loadIdentity],
  );

  const register = useCallback(
    async (input: {
      email: string;
      password: string;
      full_name: string;
      organization_name: string;
      organization_slug: string;
    }) => {
      setLoading(true);
      setError(null);
      try {
        await api("/auth/register", {
          method: "POST",
          body: { ...input, organization_name: input.organization_name || undefined, organization_slug: input.organization_slug || undefined },
          skipAuth: true,
          skipOrg: true,
        });
        const tokens = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
          method: "POST",
          body: { email: input.email, password: input.password },
          skipAuth: true,
          skipOrg: true,
        });
        setTokens(tokens);
        await loadIdentity();
      } catch (err) {
        const message = err instanceof Error ? err.message : "Registration failed";
        setError(message);
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [loadIdentity],
  );

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      /* the local session is cleared regardless */
    }
    setTokens(null);
    setMe(null);
    setOrganizations([]);
    setOrgId(null);
  }, []);

  const selectOrganization = useCallback(
    (id: number) => {
      setOrgId(id);
      window.location.reload();
    },
    [],
  );

  const can = useCallback(
    (permission: string) => {
      if (!me) return false;
      if (me.is_superuser) return true;
      return me.permissions.includes(permission);
    },
    [me],
  );

  const activeId = getOrgId();
  const activeOrganization = useMemo(
    () => organizations.find((org) => org.id === activeId) ?? organizations[0] ?? null,
    [organizations, activeId],
  );

  const value: AuthState = {
    me,
    organizations,
    loading,
    error,
    login,
    register,
    logout,
    refresh: loadIdentity,
    selectOrganization,
    can,
    activeOrganization,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
