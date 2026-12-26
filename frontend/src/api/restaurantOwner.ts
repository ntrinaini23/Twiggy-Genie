import { authApi } from "./auth";
import { apiRequest, getStoredToken } from "./client";
import type {
  AdminDishRead,
  AssignedRestaurantSummary,
  AuthTokenResponse,
  InvitationValidateResponse,
  OrderStatus,
  RestaurantAnalyticsRead,
  RestaurantOrderRead,
  RestaurantProfileRead,
  VegType,
} from "../types/api";

function withRestId(path: string, restaurantId?: string, extraParams?: Record<string, string | undefined>): string {
  const params = new URLSearchParams();
  if (restaurantId) params.set("restaurant_id", restaurantId);
  if (extraParams) {
    for (const [k, v] of Object.entries(extraParams)) {
      if (v) params.set(k, v);
    }
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export const restaurantOwnerApi = {
  myRestaurants: () =>
    apiRequest<AssignedRestaurantSummary[]>("/api/restaurant/my-restaurants", { auth: true }),

  me: (restaurantId?: string) =>
    apiRequest<RestaurantProfileRead>(withRestId("/api/restaurant/me", restaurantId), { auth: true }),

  analytics: (restaurantId?: string) =>
    apiRequest<RestaurantAnalyticsRead>(withRestId("/api/restaurant/analytics", restaurantId), {
      auth: true,
    }),

  updateMe: (
    payload: {
      name?: string;
      description?: string;
      open_hours?: string;
      is_open?: boolean;
    },
    restaurantId?: string,
  ) =>
    apiRequest<RestaurantProfileRead>(withRestId("/api/restaurant/me", restaurantId), {
      method: "PATCH",
      body: payload,
      auth: true,
    }),

  orders: (status?: string, restaurantId?: string) =>
    apiRequest<RestaurantOrderRead[]>(
      withRestId("/api/restaurant/orders", restaurantId, { status }),
      { auth: true },
    ),

  updateOrderStatus: (orderId: string, status: OrderStatus) =>
    apiRequest<RestaurantOrderRead>(
      `/api/restaurant/orders/${encodeURIComponent(orderId)}/status`,
      {
        method: "PATCH",
        body: { status },
        auth: true,
      },
    ),

  menu: (restaurantId?: string) =>
    apiRequest<AdminDishRead[]>(withRestId("/api/restaurant/menu", restaurantId), { auth: true }),

  createDish: (
    payload: {
      id: string;
      name: string;
      veg_type: VegType;
      jain_friendly: boolean;
      spice_level: number;
      allergens: string[];
      price: number;
      prep_minutes: number;
      rating: number;
      category?: string;
      description?: string | null;
      is_available?: boolean;
    },
    restaurantId?: string,
  ) =>
    apiRequest<AdminDishRead>(withRestId("/api/restaurant/menu", restaurantId), {
      method: "POST",
      body: payload,
      auth: true,
    }),

  updateDish: (
    dishId: string,
    payload: {
      name?: string;
      veg_type?: VegType;
      jain_friendly?: boolean;
      spice_level?: number;
      allergens?: string[];
      price?: number;
      prep_minutes?: number;
      rating?: number;
      category?: string;
      description?: string | null;
      is_available?: boolean;
    },
  ) =>
    apiRequest<AdminDishRead>(`/api/restaurant/menu/${encodeURIComponent(dishId)}`, {
      method: "PATCH",
      body: payload,
      auth: true,
    }),

  deleteDish: (dishId: string) =>
    apiRequest<{ status: string; dish_id: string }>(
      `/api/restaurant/menu/${encodeURIComponent(dishId)}`,
      { method: "DELETE", auth: true },
    ),

  uploadDishImage: async (dishId: string, file: File): Promise<AdminDishRead> => {
    const token = getStoredToken();
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`/api/restaurant/menu/${encodeURIComponent(dishId)}/image`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.detail || "Image upload failed.");
    }
    return data as AdminDishRead;
  },

  requestPasswordReset: (email: string) => authApi.requestPasswordReset(email, "restaurant"),

  validatePasswordReset: (token: string) => authApi.validatePasswordReset(token),

  confirmPasswordReset: (token: string, new_password: string) =>
    authApi.confirmPasswordReset(token, new_password),

  validateInvitation: (token: string) =>
    apiRequest<InvitationValidateResponse>(
      `/api/invitations/validate?token=${encodeURIComponent(token)}`,
    ),

  acceptInvitation: (payload: { token: string; password: string; full_name?: string }) =>
    apiRequest<AuthTokenResponse>("/api/invitations/accept", {
      method: "POST",
      body: payload,
    }),

  staff: (restaurantId?: string) =>
    apiRequest<{
      restaurant_id: string;
      restaurant_name: string;
      managers: {
        id: string;
        full_name: string;
        email: string | null;
        role: string;
        is_active: boolean;
        created_at: string;
      }[];
      invitations: {
        id: string;
        email: string;
        full_name: string;
        status: string;
        expires_at: string;
        created_at: string;
      }[];
    }>(withRestId("/api/restaurant/staff", restaurantId), { auth: true }),

  inviteManager: (payload: { email: string; full_name: string }, restaurantId?: string) =>
    apiRequest<{
      id: string;
      email: string;
      full_name: string;
      status: string;
      restaurant_id: string;
      expires_at: string;
      email_sent: boolean;
      dev_invite_token?: string | null;
    }>(withRestId("/api/restaurant/staff/invite", restaurantId), {
      method: "POST",
      body: payload,
      auth: true,
    }),

  toggleManagerStatus: (userId: string, is_active: boolean, restaurantId?: string) =>
    apiRequest<{
      id: string;
      full_name: string;
      email: string | null;
      role: string;
      is_active: boolean;
      created_at: string;
    }>(withRestId(`/api/restaurant/staff/${encodeURIComponent(userId)}/status`, restaurantId), {
      method: "PATCH",
      body: { is_active },
      auth: true,
    }),
};
