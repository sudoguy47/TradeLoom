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
import { api, clearSession, getRefreshToken, getStoredUser, getToken, storeSession } from "./api";
import type { AuthUser } from "./types";

export type LoginOutcome =
  | { mfa_required: true; mfa_token: string }
  | { mfa_required?: false; access_token: string; refresh_token: string; user: AuthUser };

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<LoginOutcome>;
  completeMfa: (mfaToken: string, code: string) => Promise<void>;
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

  const login = useCallback(async (email: string, password: string): Promise<LoginOutcome> => {
    const res = await api.post<LoginOutcome>("/api/v1/auth/login", { email, password });
    if (res.mfa_required) {
      // No tokens issued yet — the caller drives the second-factor step.
      return res;
    }
    storeSession(res.access_token, res.refresh_token, res.user);
    setUser(res.user);
    return res;
  }, []);

  const completeMfa = useCallback(async (mfaToken: string, code: string) => {
    const res = await api.post<{ access_token: string; refresh_token: string; user: AuthUser }>(
      "/api/v1/auth/mfa/verify",
      { mfa_token: mfaToken, code }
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
    const refreshToken = getRefreshToken();
    api.post("/api/v1/auth/logout", refreshToken ? { refresh_token: refreshToken } : undefined).catch(() => undefined);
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
    () => ({ user, loading, login, completeMfa, register, logout, refreshUser }),
    [user, loading, login, completeMfa, register, logout, refreshUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
