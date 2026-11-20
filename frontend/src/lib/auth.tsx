"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, clearSession, getStoredUser, getToken, storeSession } from "./api";
import type { AuthUser } from "./types";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (fullName: string, email: string, password: string, orgName: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = getToken();
    const stored = getStoredUser();
    if (token && stored) {
      try {
        setUser(JSON.parse(stored));
      } catch {
        clearSession();
      }
    }
    setLoading(false);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post<{ access_token: string; refresh_token: string; user: AuthUser }>(
      "/api/v1/auth/login",
      { email, password }
    );
    storeSession(res.access_token, res.refresh_token, res.user);
    setUser(res.user);
  }, []);

  const register = useCallback(async (fullName: string, email: string, password: string, orgName: string) => {
    const res = await api.post<{ access_token: string; refresh_token: string; user: AuthUser }>(
      "/api/v1/auth/register",
      { full_name: fullName, email, password, organization_name: orgName }
    );
    storeSession(res.access_token, res.refresh_token, res.user);
    setUser(res.user);
  }, []);

  const logout = useCallback(() => {
    api.post("/api/v1/auth/logout").catch(() => undefined);
    clearSession();
    setUser(null);
    window.location.href = "/login";
  }, []);

  const refreshUser = useCallback(async () => {
    const res = await api.get<AuthUser>("/api/v1/auth/me");
    setUser(res);
    window.localStorage.setItem("tradeloom.user", JSON.stringify(res));
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, refreshUser }),
    [user, loading, login, register, logout, refreshUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
