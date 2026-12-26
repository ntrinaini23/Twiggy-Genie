import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  Grid2x2,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Store,
  Truck,
  User,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useCart } from "../context/CartContext";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  exact?: boolean;
  badge?: number;
  highlight?: boolean;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const DIET_BADGE: Record<string, { text: string; className: string }> = {
  veg: { text: "Veg", className: "bg-forest-50 text-forest-700 border-forest-200" },
  jain: { text: "Jain", className: "bg-amber-50 text-amber-800 border-amber-200" },
  egg: { text: "Eggetarian", className: "bg-yellow-50 text-yellow-800 border-yellow-200" },
  nonveg: { text: "Non-Veg", className: "bg-rose-50 text-rose-700 border-rose-200" },
};

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const { cart } = useCart();
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Auth pages, Admin console, Restaurant dashboard, and Genie AI workspace use dedicated full-screen shells.
  if (
    location.pathname.startsWith("/admin") ||
    location.pathname.startsWith("/restaurant") ||
    location.pathname.startsWith("/genie") ||
    location.pathname === "/login" ||
    location.pathname === "/signup"
  ) {
    return <>{children}</>;
  }

  const navGroups: NavGroup[] = [
    {
      label: "Discover",
      items: [
        { to: "/", label: "Overview", icon: LayoutDashboard, exact: true },
        { to: "/restaurants", label: "Explore Restaurants", icon: Store },
        { to: "/categories", label: "Food Categories", icon: Grid2x2 },
      ],
    },
    {
      label: "Ordering",
      items: [
        { to: "/cart", label: "My Cart", icon: ShoppingCart, badge: cart.item_count },
        { to: "/orders", label: "My Orders", icon: Package },
        { to: "/track", label: "Track Order", icon: Truck },
        { to: "/genie", label: "Genie AI Assistant", icon: Sparkles, highlight: true },
      ],
    },
    {
      label: "Account",
      items: [
        { to: "/profile", label: "My Profile", icon: User },
        { to: "/settings", label: "Settings", icon: Settings },
      ],
    },
  ];

  const isActive = (path: string, exact?: boolean) =>
    exact
      ? location.pathname === path
      : location.pathname === path || location.pathname.startsWith(`${path}/`);

  const dietBadge = user
    ? DIET_BADGE[user.diet] ?? { text: user.diet, className: "bg-canvas text-ink-muted border-line" }
    : null;

  const sidebarContent = (
    <div className="flex h-full flex-col bg-surface">
      {/* Brand */}
      <div className="flex h-16 items-center justify-between border-b border-line px-5">
        <Link to="/" className="flex items-center gap-2.5" onClick={() => setDrawerOpen(false)}>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest-600 text-white shadow-sm">
            <Sparkles className="h-5 w-5" />
          </div>
          <div className="leading-tight">
            <span className="block text-[15px] font-bold tracking-tight text-ink">
              Twiggy Genie
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-ink-subtle">
              AI Food Ordering
            </span>
          </div>
        </Link>
        <button
          type="button"
          className="rounded-lg p-1.5 text-ink-muted hover:bg-canvas lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Navigation groups */}
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-5">
        {navGroups.map((group) => (
          <div key={group.label}>
            <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-subtle">
              {group.label}
            </p>
            <div className="space-y-0.5">
              {group.items.map(({ to, label, icon: Icon, exact, badge, highlight }) => {
                const active = isActive(to, exact);
                return (
                  <Link
                    key={to}
                    to={to}
                    onClick={() => setDrawerOpen(false)}
                    className={`flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                      active
                        ? "bg-forest-600 text-white shadow-sm"
                        : highlight
                          ? "bg-brand-50 text-brand-700 hover:bg-brand-100"
                          : "text-ink-muted hover:bg-canvas hover:text-ink"
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <Icon className="h-4 w-4 shrink-0" />
                      <span className="truncate">{label}</span>
                    </span>
                    {typeof badge === "number" && badge > 0 && (
                      <span
                        className={`inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[11px] font-bold tabular-nums ${
                          active ? "bg-brand-400 text-white" : "bg-brand-500 text-white"
                        }`}
                      >
                        {badge}
                      </span>
                    )}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}

        {(user?.role === "restaurant_owner" || user?.role === "restaurant_manager") && (
          <div className="border-t border-line pt-4">
            <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-subtle">
              Restaurant
            </p>
            <Link
              to="/restaurant/dashboard"
              onClick={() => setDrawerOpen(false)}
              className="flex items-center gap-2.5 rounded-xl bg-brand-50 px-3 py-2.5 text-sm font-semibold text-brand-700 transition hover:bg-brand-100"
            >
              <Store className="h-4 w-4 shrink-0" />
              Restaurant Dashboard
            </Link>
          </div>
        )}
        {(user?.role === "admin" || user?.role === "owner") && (
          <div className="border-t border-line pt-4">
            <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-subtle">
              Administration
            </p>
            <Link
              to="/admin"
              onClick={() => setDrawerOpen(false)}
              className="flex items-center gap-2.5 rounded-xl bg-forest-50 px-3 py-2.5 text-sm font-semibold text-forest-700 transition hover:bg-forest-100"
            >
              <ShieldCheck className="h-4 w-4 shrink-0" />
              {user.role === "owner" ? "Owner Console" : "Admin Console"}
            </Link>
          </div>
        )}
      </nav>

      {/* Bottom account block */}
      <div className="border-t border-line p-3">
        {user ? (
          <div className="space-y-2">
            <div className="flex items-center gap-2.5 rounded-xl bg-canvas px-3 py-2.5">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-forest-600 text-xs font-bold text-white">
                {(user.full_name || user.email || "U").slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-semibold text-ink">
                  {user.full_name || "Twiggy Member"}
                </p>
                <p className="truncate text-[10px] text-ink-subtle">{user.city}</p>
              </div>
              {dietBadge && (
                <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${dietBadge.className}`}>
                  {dietBadge.text}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => {
                setDrawerOpen(false);
                logout();
              }}
              className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-ink-muted transition hover:bg-rose-50 hover:text-rose-700"
            >
              <LogOut className="h-4 w-4" />
              Logout
            </button>
          </div>
        ) : (
          <div className="space-y-2">
            <Link to="/login" className="tg-btn-primary w-full py-2 text-xs">
              Sign in
            </Link>
            <Link to="/signup" className="tg-btn-secondary w-full py-2 text-xs">
              Create account
            </Link>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Desktop persistent sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-line lg:fixed lg:inset-y-0 lg:flex lg:flex-col">
        {sidebarContent}
      </aside>

      {/* Mobile slide-over drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-forest-900/40 backdrop-blur-[1px]"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="relative flex w-72 max-w-[85vw] flex-col border-r border-line bg-surface shadow-elevated">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        {/* Compact top bar */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-line bg-surface/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="rounded-xl border border-line p-2 text-ink-muted hover:bg-canvas lg:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <Link to="/" className="flex items-center gap-2 lg:hidden">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-forest-600 text-white">
                <Sparkles className="h-3.5 w-3.5" />
              </div>
              <span className="text-sm font-bold text-ink">Twiggy Genie</span>
            </Link>
            <div className="hidden items-center gap-2 text-xs text-ink-muted lg:flex">
              <span className="inline-flex h-2 w-2 rounded-full bg-forest-500" />
              <span>Authoritative backend safety · Live MCP tools</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {(user?.role === "restaurant_owner" || user?.role === "restaurant_manager") && (
              <Link
                to="/restaurant/dashboard"
                className="inline-flex items-center gap-1.5 rounded-xl border border-brand-200 bg-brand-50 px-3 py-2 text-xs font-semibold text-brand-700 transition hover:bg-brand-100"
              >
                <Store className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Restaurant Dashboard</span>
              </Link>
            )}
            {(user?.role === "admin" || user?.role === "owner") && (
              <Link
                to="/admin"
                className="inline-flex items-center gap-1.5 rounded-xl border border-forest-200 bg-forest-50 px-3 py-2 text-xs font-semibold text-forest-700 transition hover:bg-forest-100"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">
                  {user.role === "owner" ? "Owner Console" : "Admin Console"}
                </span>
              </Link>
            )}
            {user && dietBadge && (
              <Link
                to="/profile"
                className={`hidden rounded-full border px-2.5 py-1 text-xs font-semibold sm:inline-flex ${dietBadge.className}`}
                title="Active dietary profile (backend source of truth)"
              >
                Diet: {dietBadge.text}
              </Link>
            )}
            <Link
              to="/genie"
              className="inline-flex items-center gap-1.5 rounded-xl bg-brand-50 px-3 py-2 text-xs font-semibold text-brand-700 transition hover:bg-brand-100"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Ask Genie</span>
            </Link>
            {user && (
              <Link
                to="/cart"
                className="relative inline-flex items-center gap-1.5 rounded-xl bg-forest-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-forest-700"
              >
                <ShoppingCart className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Cart</span>
                {cart.item_count > 0 && (
                  <span className="inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-brand-500 px-1 text-[10px] font-bold tabular-nums text-white">
                    {cart.item_count}
                  </span>
                )}
              </Link>
            )}
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>

        <footer className="border-t border-line bg-surface/70 px-4 py-4 text-center text-xs text-ink-subtle sm:px-6">
          Twiggy Genie — Deterministic dietary &amp; allergen safety · Official MCP server · Real catalog data
        </footer>
      </div>
    </div>
  );
}
