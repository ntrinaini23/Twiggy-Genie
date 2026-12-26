import { apiRequest } from "./client";
import type {
  AuthTokenResponse,
  EvalTokenRequest,
  EvalTokenResponse,
  LoginRequest,
  SignupRequest,
  UserRead,
} from "../types/api";

export const authApi = {
  signup: (payload: SignupRequest) =>
    apiRequest<AuthTokenResponse>("/api/auth/signup", {
      method: "POST",
      body: payload,
      auth: false,
    }),

  login: (payload: LoginRequest) =>
    apiRequest<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      body: payload,
      auth: false,
    }),

  me: () => apiRequest<UserRead>("/api/auth/me", { method: "GET", auth: true }),

  createEvalToken: (payload: EvalTokenRequest) =>
    apiRequest<EvalTokenResponse>("/api/eval/token", {
      method: "POST",
      body: payload,
      auth: false,
    }),

  requestPasswordReset: (email: string, portal: "main" | "restaurant" = "main") =>
    apiRequest<{ message: string; email_sent?: boolean; dev_reset_token?: string | null }>(
      "/api/auth/password-reset/request",
      { method: "POST", body: { email, portal }, auth: false },
    ),

  validatePasswordReset: (token: string) =>
    apiRequest<{ valid: boolean; reason?: string | null }>(
      `/api/auth/password-reset/validate?token=${encodeURIComponent(token)}`,
      { method: "GET", auth: false },
    ),

  confirmPasswordReset: (token: string, new_password: string) =>
    apiRequest<{ message: string }>("/api/auth/password-reset/confirm", {
      method: "POST",
      body: { token, new_password },
      auth: false,
    }),
};
