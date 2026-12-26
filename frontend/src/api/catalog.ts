import { apiRequest } from "./client";
import type {
  RestaurantFilters,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
} from "../types/api";

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "" && v !== false) {
      sp.set(k, String(v));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export const catalogApi = {
  listRestaurants: (filters: RestaurantFilters = {}) => {
    const query = buildQuery({
      city: filters.city,
      cuisine: filters.cuisine,
      search: filters.search,
      vegetarian: filters.vegetarian,
      jain_friendly: filters.jain_friendly,
      min_rating: filters.min_rating,
      max_price: filters.max_price,
      max_eta: filters.max_eta,
      open_only: filters.open_only,
      lat: filters.lat,
      lng: filters.lng,
      limit: filters.limit ?? 50,
      offset: filters.offset,
    });
    return apiRequest<RestaurantSearchResponse>(`/api/restaurants${query}`, { auth: true });
  },

  getMenu: (restaurantId: string, coords?: { lat: number; lng: number }) => {
    const query = buildQuery({ lat: coords?.lat, lng: coords?.lng });
    return apiRequest<RestaurantMenuResponse>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${query}`,
      { auth: true },
    );
  },
};
