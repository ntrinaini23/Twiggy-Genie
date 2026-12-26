import { apiRequest } from "./client";
import type { ProfileUpdateRequest, UserRead } from "../types/api";

export const profileApi = {
  get: () => apiRequest<UserRead>("/api/profile", { method: "GET", auth: true }),

  update: (payload: ProfileUpdateRequest) =>
    apiRequest<UserRead>("/api/profile", {
      method: "PUT",
      body: payload,
      auth: true,
    }),
};
