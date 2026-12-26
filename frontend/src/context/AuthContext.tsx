import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi } from "../api/auth";
import { getStoredToken, setStoredToken, setUnauthorizedHandler } from "../api/client";
import { profileApi } from "../api/profile";
import type {
  AuthTokenResponse,
  EvalTokenRequest,
  LoginRequest,
  ProfileUpdateRequest,
  SignupRequest,
  UserRead,
} from "../types/api";

interface AuthContextValue {
  user: UserRead | null;
  token: string | null;
  loading: boolean;
  login: (payload: LoginRequest) => Promise<UserRead>;
  signup: (payload: SignupRequest) => Promise<UserRead>;
  applyAuthSession: (res: AuthTokenResponse) => UserRead;
  startEvalSession: (payload: EvalTokenRequest) => Promise<UserRead>;
  refreshProfile: () => Promise<UserRead>;
  updateProfile: (payload: ProfileUpdateRequest) => Promise<UserRead>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [user, setUser] = useState<UserRead | null>(null);
  const [loading, setLoading] = useState<boolean>(() => Boolean(getStoredToken()));

  const logout = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      const stored = getStoredToken();
      if (!stored) {
        if (active) setLoading(false);
        return;
      }
      try {
        const me = await authApi.me();
        if (active) {
          setToken(stored);
          setUser(me);
        }
      } catch {
        if (active) {
          setStoredToken(null);
          setToken(null);
          setUser(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    bootstrap();
    return () => {
      active = false;
    };
  }, []);

  const applyAuthSession = useCallback((res: AuthTokenResponse) => {
    setStoredToken(res.access_token);
    setToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const login = useCallback(async (payload: LoginRequest) => {
    const res = await authApi.login(payload);
    return applyAuthSession(res);
  }, [applyAuthSession]);

  const signup = useCallback(async (payload: SignupRequest) => {
    const res = await authApi.signup(payload);
    return applyAuthSession(res);
  }, [applyAuthSession]);

  const startEvalSession = useCallback(async (payload: EvalTokenRequest) => {
    const res = await authApi.createEvalToken(payload);
    setStoredToken(res.token);
    setToken(res.token);
    const me = await authApi.me();
    setUser(me);
    return me;
  }, []);

  const refreshProfile = useCallback(async () => {
    const me = await profileApi.get();
    setUser(me);
    return me;
  }, []);

  const updateProfile = useCallback(async (payload: ProfileUpdateRequest) => {
    const updated = await profileApi.update(payload);
    setUser(updated);
    return updated;
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        login,
        signup,
        applyAuthSession,
        startEvalSession,
        refreshProfile,
        updateProfile,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
