import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  ArrowLeft,
  BarChart3,
  Briefcase,
  ClipboardCheck,
  Grid2x2,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  ScrollText,
  Settings,
  Shield,
  ShieldCheck,
  Store,
  UserCog,
  Users,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";

const BASE_NAV_ITEMS = [
  { to: "/admin", label: "Overview", icon: LayoutDashboard, exact: true, ownerOnly: false },
  { to: "/admin/orders", label: "Orders", icon: Package, ownerOnly: false },
  { to: "/admin/restaurants", label: "Restaurants", icon: Store, ownerOnly: false },
  { to: "/admin/approvals", label: "Restaurant Approvals", icon: ClipboardCheck, ownerOnly: false },
  { to: "/admin/owners", label: "Restaurant Owners", icon: Briefcase, ownerOnly: false },
  { to: "/admin/managers", label: "Restaurant Managers", icon: UserCog, ownerOnly: false },
  { to: "/admin/categories", label: "Food Categories", icon: Grid2x2, ownerOnly: false },
  { to: "/admin/menu", label: "Menu Management", icon: UtensilsCrossed, ownerOnly: false },
  { to: "/admin/customers", label: "Customers", icon: Users, ownerOnly: false },
  { to: "/admin/analytics", label: "Analytics & Reports", icon: BarChart3, ownerOnly: false },
  { to: "/admin/audit-logs", label: "Audit Logs", icon: ScrollText, ownerOnly: false },
  { to: "/admin/admins", label: "Admin Management", icon: Shield, ownerOnly: true },
  { to: "/admin/settings", label: "System Health", icon: Settings, ownerOnly: true },
];

export function AdminLayout({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const isOwner = user?.role === "owner";
  const roleLabel = isOwner ? "Owner" : "Admin";
  const navItems = BASE_NAV_ITEMS.filter((item) => !item.ownerOnly || isOwner);

  const isActive = (path: string, exact?: boolean) =>
    exact
      ? location.pathname === path
      : location.pathname === path || location.pathname.startsWith(`${path}/`);

  const sidebar = (
    <div className="flex h-full flex-col bg-forest-900 text-forest-100">
      <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
        <Link to="/admin" className="flex items-center gap-2.5" onClick={() => setDrawerOpen(false)}>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-500 text-white shadow-sm">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div className="leading-tight">
            <span className="block text-[15px] font-bold tracking-tight text-white">
              {isOwner ? "Twiggy Owner" : "Twiggy Admin"}
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-forest-300">
              {isOwner ? "Full Control Console" : "Operations Console"}
            </span>
          </div>
        </Link>
        <button
          type="button"
          className="rounded-lg p-1.5 text-forest-300 hover:bg-white/10 lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close admin menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-5">
        {navItems.map(({ to, label, icon: Icon, exact }) => {
          const active = isActive(to, exact);
          return (
            <Link
              key={to}
              to={to}
              onClick={() => setDrawerOpen(false)}
              className={`flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                active
                  ? "bg-white text-forest-900 shadow-sm"
                  : "text-forest-200 hover:bg-white/10 hover:text-white"
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="space-y-2 border-t border-white/10 p-3">
        <Link
          to="/"
          className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-forest-200 transition hover:bg-white/10 hover:text-white"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Customer Store
        </Link>
        <div className="flex items-center gap-2.5 rounded-xl bg-white/5 px-3 py-2">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-500 text-xs font-bold text-white">
            {(user?.full_name || "A").slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-white">
              {user?.full_name || "Administrator"}
            </p>
            <p className="truncate text-[10px] text-forest-300">{user?.email}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={logout}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/20"
        >
          <LogOut className="h-4 w-4" />
          Logout
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-canvas">
      <aside className="hidden w-64 shrink-0 lg:fixed lg:inset-y-0 lg:flex lg:flex-col">
        {sidebar}
      </aside>

      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-forest-900/50" onClick={() => setDrawerOpen(false)} />
          <aside className="relative flex w-72 max-w-[85vw] flex-col shadow-elevated">
            {sidebar}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex min-h-[4rem] flex-wrap items-center justify-between gap-3 border-b border-line bg-surface/95 px-4 py-3 backdrop-blur sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="rounded-xl border border-line p-2 text-ink-muted hover:bg-canvas lg:hidden"
              aria-label="Open admin menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-ink sm:text-xl">{title}</h1>
              {subtitle && <p className="text-xs text-ink-muted">{subtitle}</p>}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {actions}
            <span
              className={`hidden items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold sm:inline-flex ${
                isOwner
                  ? "border-brand-200 bg-brand-50 text-brand-700"
                  : "border-forest-200 bg-forest-50 text-forest-700"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Role: {roleLabel}
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
