import { apiRequest } from "./client";
import type {
  AdminAccountCreate,
  AdminAccountRead,
  AdminAnalyticsResponse,
  AdminAuditLogRead,
  AdminCategoriesResponse,
  AdminCustomerDetail,
  AdminCustomerRead,
  AdminDishCreate,
  AdminDishRead,
  AdminDishUpdate,
  AdminOrderRead,
  AdminOverviewResponse,
  AdminRestaurantCreate,
  AdminRestaurantRead,
  AdminRestaurantUpdate,
  AssignRestaurantOwnerRequest,
  InvitationRead,
  OrderStatus,
  RestaurantOwnerSummary,
  SystemHealthResponse,
} from "../types/api";

export const adminApi = {
  overview: () => apiRequest<AdminOverviewResponse>("/api/admin/overview", { auth: true }),

  analytics: (opts?: { days?: number; allTime?: boolean }) => {
    const params = new URLSearchParams();
    if (opts?.allTime) params.set("all_time", "true");
    else if (opts?.days) params.set("days", String(opts.days));
    const qs = params.toString();
    return apiRequest<AdminAnalyticsResponse>(`/api/admin/analytics${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },

  orders: (opts?: { status?: string; search?: string; limit?: number }) => {
    const params = new URLSearchParams();
    if (opts?.status) params.set("status", opts.status);
    if (opts?.search) params.set("search", opts.search);
    if (opts?.limit) params.set("limit", String(opts.limit));
    const qs = params.toString();
    return apiRequest<AdminOrderRead[]>(`/api/admin/orders${qs ? `?${qs}` : ""}`, { auth: true });
  },

  updateOrderStatus: (orderId: string, status: OrderStatus) =>
    apiRequest<AdminOrderRead>(`/api/admin/orders/${encodeURIComponent(orderId)}/status`, {
      method: "PATCH",
      body: { status },
      auth: true,
    }),

  restaurants: (opts?: { search?: string; city?: string; openOnly?: boolean }) => {
    const params = new URLSearchParams();
    if (opts?.search) params.set("search", opts.search);
    if (opts?.city) params.set("city", opts.city);
    if (typeof opts?.openOnly === "boolean") params.set("open_only", String(opts.openOnly));
    const qs = params.toString();
    return apiRequest<AdminRestaurantRead[]>(`/api/admin/restaurants${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },

  createRestaurant: (payload: AdminRestaurantCreate) =>
    apiRequest<AdminRestaurantRead>("/api/admin/restaurants", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  updateRestaurant: (restaurantId: string, payload: AdminRestaurantUpdate) =>
    apiRequest<AdminRestaurantRead>(`/api/admin/restaurants/${encodeURIComponent(restaurantId)}`, {
      method: "PATCH",
      body: payload,
      auth: true,
    }),

  restaurantOwners: (role?: "restaurant_owner" | "restaurant_manager") => {
    const qs = role ? `?role=${encodeURIComponent(role)}` : "";
    return apiRequest<RestaurantOwnerSummary[]>(`/api/admin/restaurant-owners${qs}`, { auth: true });
  },

  replaceAssignments: (userId: string, restaurant_ids: string[]) =>
    apiRequest<RestaurantOwnerSummary>(
      `/api/admin/restaurant-owners/${encodeURIComponent(userId)}/assignments`,
      {
        method: "PUT",
        body: { restaurant_ids },
        auth: true,
      },
    ),

  assignRestaurantOwner: (restaurantId: string, payload: AssignRestaurantOwnerRequest) =>
    apiRequest<AdminRestaurantRead>(
      `/api/admin/restaurants/${encodeURIComponent(restaurantId)}/assign-owner`,
      {
        method: "POST",
        body: payload,
        auth: true,
      },
    ),

  unassignRestaurantOwner: (restaurantId: string) =>
    apiRequest<AdminRestaurantRead>(
      `/api/admin/restaurants/${encodeURIComponent(restaurantId)}/unassign-owner`,
      {
        method: "POST",
        auth: true,
      },
    ),

  toggleManagerStatus: (userId: string, is_active: boolean) =>
    apiRequest<RestaurantOwnerSummary>(
      `/api/admin/restaurant-owners/${encodeURIComponent(userId)}/status`,
      {
        method: "PATCH",
        body: { is_active },
        auth: true,
      },
    ),

  categories: () =>
    apiRequest<AdminCategoriesResponse>("/api/admin/categories", { auth: true }),

  dishes: (opts?: { restaurantId?: string; search?: string; limit?: number }) => {
    const params = new URLSearchParams();
    if (opts?.restaurantId) params.set("restaurant_id", opts.restaurantId);
    if (opts?.search) params.set("search", opts.search);
    if (opts?.limit) params.set("limit", String(opts.limit));
    const qs = params.toString();
    return apiRequest<AdminDishRead[]>(`/api/admin/dishes${qs ? `?${qs}` : ""}`, { auth: true });
  },

  createDish: (payload: AdminDishCreate) =>
    apiRequest<AdminDishRead>("/api/admin/dishes", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  updateDish: (dishId: string, payload: AdminDishUpdate) =>
    apiRequest<AdminDishRead>(`/api/admin/dishes/${encodeURIComponent(dishId)}`, {
      method: "PATCH",
      body: payload,
      auth: true,
    }),

  customers: (opts?: { includeEval?: boolean; search?: string }) => {
    const params = new URLSearchParams();
    if (opts?.includeEval) params.set("include_eval", "true");
    if (opts?.search) params.set("search", opts.search);
    const qs = params.toString();
    return apiRequest<AdminCustomerRead[]>(`/api/admin/customers${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },

  customerDetail: (customerId: string) =>
    apiRequest<AdminCustomerDetail>(`/api/admin/customers/${encodeURIComponent(customerId)}`, {
      auth: true,
    }),

  admins: () => apiRequest<AdminAccountRead[]>("/api/admin/admins", { auth: true }),

  createAdmin: (payload: AdminAccountCreate) =>
    apiRequest<AdminAccountRead>("/api/admin/admins", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  updateAdminRole: (userId: string, role: "admin" | "customer") =>
    apiRequest<AdminAccountRead>(`/api/admin/admins/${encodeURIComponent(userId)}/role`, {
      method: "PATCH",
      body: { role },
      auth: true,
    }),

  toggleAdminStatus: (userId: string, is_active: boolean) =>
    apiRequest<AdminAccountRead>(`/api/admin/admins/${encodeURIComponent(userId)}/status`, {
      method: "PATCH",
      body: { is_active },
      auth: true,
    }),

  auditLogs: (opts?: { action?: string; limit?: number }) => {
    const params = new URLSearchParams();
    if (opts?.action) params.set("action", opts.action);
    if (opts?.limit) params.set("limit", String(opts.limit));
    const qs = params.toString();
    return apiRequest<AdminAuditLogRead[]>(`/api/admin/audit-logs${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },

  invitations: (opts?: { role?: "restaurant_owner" | "restaurant_manager"; status?: string }) => {
    const params = new URLSearchParams();
    if (opts?.role) params.set("role", opts.role);
    if (opts?.status) params.set("status", opts.status);
    const qs = params.toString();
    return apiRequest<InvitationRead[]>(`/api/admin/invitations${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },

  createInvitation: (payload: {
    email: string;
    full_name: string;
    role: "restaurant_owner" | "restaurant_manager";
    restaurant_ids: string[];
  }) =>
    apiRequest<InvitationRead>("/api/admin/invitations", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  resendInvitation: (invitationId: string) =>
    apiRequest<InvitationRead>(
      `/api/admin/invitations/${encodeURIComponent(invitationId)}/resend`,
      { method: "POST", auth: true },
    ),

  revokeInvitation: (invitationId: string) =>
    apiRequest<InvitationRead>(
      `/api/admin/invitations/${encodeURIComponent(invitationId)}/revoke`,
      { method: "POST", auth: true },
    ),

  systemHealth: () =>
    apiRequest<SystemHealthResponse>("/api/admin/system-health", { auth: true }),
};
