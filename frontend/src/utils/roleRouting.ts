import type { UserRole } from "../types/api";

export function isStaffRole(role: UserRole | undefined | null): boolean {
  return role === "owner" || role === "admin";
}

export function isRestaurantRole(role: UserRole | undefined | null): boolean {
  return role === "restaurant_owner" || role === "restaurant_manager";
}

export function getRoleHomeRoute(role: UserRole | undefined | null): string {
  if (isStaffRole(role)) return "/admin";
  if (isRestaurantRole(role)) return "/restaurant/dashboard";
  return "/";
}

export function getRoleDisplayLabel(role: UserRole | undefined | null): string {
  switch (role) {
    case "owner":
      return "Platform Owner";
    case "admin":
      return "Platform Admin";
    case "restaurant_owner":
      return "Restaurant Owner";
    case "restaurant_manager":
      return "Restaurant Manager";
    default:
      return "Customer";
  }
}

export function isRouteAllowedForRole(role: UserRole, pathname: string): boolean {
  if (!pathname || !pathname.startsWith("/")) return false;
  if (pathname.startsWith("/admin/admins") || pathname.startsWith("/admin/settings")) {
    return role === "owner";
  }
  if (pathname.startsWith("/admin")) {
    return isStaffRole(role);
  }
  if (pathname.startsWith("/restaurant/dashboard")) {
    return isRestaurantRole(role);
  }
  // Customer ordering/profile routes
  if (
    pathname.startsWith("/cart") ||
    pathname.startsWith("/orders") ||
    pathname.startsWith("/track") ||
    pathname.startsWith("/genie") ||
    pathname.startsWith("/profile") ||
    pathname.startsWith("/settings")
  ) {
    return role === "customer";
  }
  return role === "customer";
}

export function resolvePostLoginRoute(role: UserRole, requestedFrom?: string | null): string {
  const home = getRoleHomeRoute(role);
  if (!requestedFrom || requestedFrom === "/" || requestedFrom === "/login" || requestedFrom === "/signup") {
    return home;
  }
  return isRouteAllowedForRole(role, requestedFrom) ? requestedFrom : home;
}
