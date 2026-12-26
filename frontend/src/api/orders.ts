import { apiRequest } from "./client";
import type {
  OrderNotificationRead,
  OrderPlaceRequest,
  OrderPreviewRequest,
  OrderPreviewResponse,
  OrderRead,
} from "../types/api";

export const ordersApi = {
  preview: (payload: OrderPreviewRequest = {}) =>
    apiRequest<OrderPreviewResponse>("/api/orders/preview", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  place: (payload: OrderPlaceRequest) =>
    apiRequest<OrderRead>("/api/orders", {
      method: "POST",
      body: payload,
      auth: true,
    }),

  list: () => apiRequest<OrderRead[]>("/api/orders", { method: "GET", auth: true }),

  get: (orderId: string) =>
    apiRequest<OrderRead>(`/api/orders/${encodeURIComponent(orderId)}`, {
      method: "GET",
      auth: true,
    }),

  cancel: (orderId: string) =>
    apiRequest<OrderRead>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: "POST",
      auth: true,
    }),

  notifications: () =>
    apiRequest<OrderNotificationRead[]>("/api/orders/notifications", {
      method: "GET",
      auth: true,
    }),

  markNotificationRead: (notificationId: number) =>
    apiRequest<OrderNotificationRead>(
      `/api/orders/notifications/${encodeURIComponent(String(notificationId))}/read`,
      { method: "POST", auth: true },
    ),
};
