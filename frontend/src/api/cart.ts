import { apiRequest } from "./client";
import type { CartRead } from "../types/api";

export const cartApi = {
  get: () => apiRequest<CartRead>("/api/cart", { method: "GET", auth: true }),

  addItem: (dishId: string, quantity = 1) =>
    apiRequest<CartRead>("/api/cart/items", {
      method: "POST",
      body: { dish_id: dishId, quantity },
      auth: true,
    }),

  updateItem: (itemId: number, quantity: number) =>
    apiRequest<CartRead>(`/api/cart/items/${itemId}`, {
      method: "PUT",
      body: { quantity },
      auth: true,
    }),

  removeItem: (itemId: number) =>
    apiRequest<CartRead>(`/api/cart/items/${itemId}`, {
      method: "DELETE",
      auth: true,
    }),
};
