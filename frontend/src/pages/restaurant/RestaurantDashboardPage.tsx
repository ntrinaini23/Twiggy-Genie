import { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  BellRing,
  ChefHat,
  Download,
  History,
  LayoutDashboard,
  Loader2,
  LogOut,
  MailPlus,
  Menu,
  Plus,
  Power,
  RefreshCw,
  Store,
  Trash2,
  Upload,
  Users,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError } from "../../api/client";
import { restaurantOwnerApi } from "../../api/restaurantOwner";
import { LoadingSpinner } from "../../components/LoadingState";
import { OrderTimeline } from "../../components/OrderTimeline";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type {
  AdminDishRead,
  AssignedRestaurantSummary,
  OrderStatus,
  RestaurantAnalyticsRead,
  RestaurantOrderRead,
  RestaurantProfileRead,
  VegType,
} from "../../types/api";

const ACTIVE_REST_KEY = "twiggy_genie_active_restaurant_id";

type RestaurantSection =
  | "overview"
  | "incoming"
  | "kitchen"
  | "history"
  | "menu"
  | "staff"
  | "analytics"
  | "profile";

const STATUS_STYLE: Record<string, string> = {
  PLACED: "bg-blue-50 text-blue-700 border-blue-200",
  ACCEPTED: "bg-indigo-50 text-indigo-700 border-indigo-200",
  REJECTED: "bg-rose-50 text-rose-700 border-rose-200",
  PREPARING: "bg-brand-50 text-brand-700 border-brand-200",
  READY_FOR_PICKUP: "bg-teal-50 text-teal-800 border-teal-200",
  OUT_FOR_DELIVERY: "bg-amber-50 text-amber-800 border-amber-200",
  DELIVERED: "bg-forest-50 text-forest-700 border-forest-200",
  CANCELLED: "bg-stone-100 text-stone-700 border-stone-200",
};

const KITCHEN_STATUSES = new Set<OrderStatus>([
  "ACCEPTED",
  "PREPARING",
  "READY_FOR_PICKUP",
  "OUT_FOR_DELIVERY",
]);
const HISTORY_STATUSES = new Set<OrderStatus>(["DELIVERED", "REJECTED", "CANCELLED"]);

function getActionLabel(current: OrderStatus, target: OrderStatus): string {
  if (current === "PLACED" && target === "ACCEPTED") return "Accept Order";
  if (current === "PLACED" && target === "REJECTED") return "Reject Order";
  if (target === "PREPARING") return "Start Preparing";
  if (target === "READY_FOR_PICKUP") return "Mark Ready for Pickup";
  if (target === "OUT_FOR_DELIVERY") return "Mark Out for Delivery";
  if (target === "DELIVERED") return "Mark Delivered";
  return `Move to ${target}`;
}

export function RestaurantDashboardPage() {
  const { user, logout } = useAuth();
  const { notify } = useToast();
  const isRestaurantOwner = user?.role === "restaurant_owner";

  const [section, setSection] = useState<RestaurantSection>("overview");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [salesRange, setSalesRange] = useState<"daily" | "weekly" | "monthly">("daily");
  const [assignedRestaurants, setAssignedRestaurants] = useState<AssignedRestaurantSummary[]>([]);
  const [selectedRestaurantId, setSelectedRestaurantId] = useState<string>("");
  const [profile, setProfile] = useState<RestaurantProfileRead | null>(null);
  const [analytics, setAnalytics] = useState<RestaurantAnalyticsRead | null>(null);
  const [staffData, setStaffData] = useState<{
    managers: { id: string; full_name: string; email: string | null; is_active: boolean; created_at: string }[];
    invitations: { id: string; email: string; full_name: string; status: string; expires_at: string }[];
  } | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteForm, setInviteForm] = useState({ full_name: "", email: "" });
  const [invitingStaff, setInvitingStaff] = useState(false);
  const [busyStaffId, setBusyStaffId] = useState<string | null>(null);
  const [orders, setOrders] = useState<RestaurantOrderRead[]>([]);
  const [menu, setMenu] = useState<AdminDishRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [pendingAction, setPendingAction] = useState<{
    order: RestaurantOrderRead;
    target: OrderStatus;
  } | null>(null);
  const [updatingOrder, setUpdatingOrder] = useState(false);

  const [dishToDelete, setDishToDelete] = useState<AdminDishRead | null>(null);
  const [deletingDish, setDeletingDish] = useState(false);

  const [togglingOpen, setTogglingOpen] = useState(false);
  const [profileForm, setProfileForm] = useState({ name: "", description: "", open_hours: "" });
  const [savingProfile, setSavingProfile] = useState(false);

  const [dishModalOpen, setDishModalOpen] = useState(false);
  const [editingDish, setEditingDish] = useState<AdminDishRead | null>(null);
  const [savingDish, setSavingDish] = useState(false);
  const [uploadingDishId, setUploadingDishId] = useState<string | null>(null);
  const [dishForm, setDishForm] = useState({
    id: "",
    name: "",
    category: "",
    description: "",
    veg_type: "veg" as VegType,
    jain_friendly: false,
    spice_level: "1",
    allergens: "",
    price: "200",
    prep_minutes: "20",
    rating: "4.0",
    is_available: true,
  });

  const loadAll = useCallback(
    async (silent = false, explicitRestId?: string) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        // Always fetch authoritative assignments from backend; never trust stored ID alone.
        const assigned = await restaurantOwnerApi.myRestaurants();
        setAssignedRestaurants(assigned);
        if (assigned.length === 0) {
          setProfile(null);
          setOrders([]);
          setMenu([]);
          setAnalytics(null);
          setError(
            "No restaurant is currently assigned to your account. Ask a platform admin or owner to assign one.",
          );
          return;
        }

        let storedId = "";
        try {
          storedId = window.localStorage.getItem(ACTIVE_REST_KEY) || "";
        } catch {
          storedId = "";
        }
        const preferred = explicitRestId || selectedRestaurantId || storedId;
        const valid = assigned.find((r) => r.id === preferred) ?? assigned[0];
        const activeId = valid.id;
        setSelectedRestaurantId(activeId);
        try {
          window.localStorage.setItem(ACTIVE_REST_KEY, activeId);
        } catch {
          // ignore storage errors
        }

        const [me, orderList, dishList, analyticsData, staffResp] = await Promise.all([
          restaurantOwnerApi.me(activeId),
          restaurantOwnerApi.orders(undefined, activeId),
          restaurantOwnerApi.menu(activeId),
          isRestaurantOwner ? restaurantOwnerApi.analytics(activeId) : Promise.resolve(null),
          isRestaurantOwner ? restaurantOwnerApi.staff(activeId) : Promise.resolve(null),
        ]);
        setProfile(me);
        setProfileForm((prev) =>
          silent && !explicitRestId
            ? prev
            : { name: me.name, description: me.description, open_hours: me.open_hours },
        );
        setOrders(orderList);
        setMenu(dishList);
        setAnalytics(analyticsData);
        setStaffData(staffResp);
      } catch (err) {
        if (!silent) {
          setError(err instanceof ApiError ? err.message : "Could not load restaurant dashboard.");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [selectedRestaurantId, isRestaurantOwner],
  );

  function handleSwitchRestaurant(nextId: string) {
    if (!assignedRestaurants.some((r) => r.id === nextId)) return;
    setSelectedRestaurantId(nextId);
    try {
      window.localStorage.setItem(ACTIVE_REST_KEY, nextId);
    } catch {
      // ignore storage errors
    }
    loadAll(false, nextId);
  }

  useEffect(() => {
    loadAll(false);
  }, [loadAll]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        loadAll(true);
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [loadAll]);

  async function toggleAvailability() {
    if (!profile) return;
    setTogglingOpen(true);
    try {
      const updated = await restaurantOwnerApi.updateMe(
        { is_open: !profile.is_open },
        selectedRestaurantId || profile.id,
      );
      setProfile(updated);
      notify("info", `Restaurant marked ${updated.is_open ? "Open" : "Closed"}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Failed to update availability.");
    } finally {
      setTogglingOpen(false);
    }
  }

  async function toggleDishAvailability(d: AdminDishRead) {
    try {
      const nextAvail = !(d.is_available ?? true);
      const updated = await restaurantOwnerApi.updateDish(d.id, { is_available: nextAvail });
      setMenu((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify("info", `${updated.name} marked ${nextAvail ? "Available" : "Unavailable"}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update dish availability.");
    }
  }

  async function handleImageUpload(dishId: string, file: File | undefined) {
    if (!file) return;
    setUploadingDishId(dishId);
    try {
      const updated = await restaurantOwnerApi.uploadDishImage(dishId, file);
      setMenu((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify("success", `Image uploaded for ${updated.name}.`);
    } catch (err) {
      notify("error", err instanceof Error ? err.message : "Image upload failed.");
    } finally {
      setUploadingDishId(null);
    }
  }

  async function confirmOrderAction() {
    if (!pendingAction || updatingOrder) return;
    setUpdatingOrder(true);
    try {
      await restaurantOwnerApi.updateOrderStatus(pendingAction.order.id, pendingAction.target);
      notify(
        "success",
        `Order #${pendingAction.order.id.slice(0, 8)} marked ${pendingAction.target}. Customer notified.`,
      );
      setPendingAction(null);
      await loadAll(false);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update order status.");
    } finally {
      setUpdatingOrder(false);
    }
  }

  async function confirmDeleteDish() {
    if (!dishToDelete || deletingDish) return;
    setDeletingDish(true);
    try {
      await restaurantOwnerApi.deleteDish(dishToDelete.id);
      setMenu((prev) => prev.filter((x) => x.id !== dishToDelete.id));
      notify("success", `Deleted dish ${dishToDelete.name}.`);
      setDishToDelete(null);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not delete dish.");
    } finally {
      setDeletingDish(false);
    }
  }

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await restaurantOwnerApi.updateMe(
        {
          name: profileForm.name,
          description: profileForm.description,
          open_hours: profileForm.open_hours,
        },
        selectedRestaurantId || profile?.id,
      );
      setProfile(updated);
      notify("success", "Restaurant profile updated.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not save profile.");
    } finally {
      setSavingProfile(false);
    }
  }

  function openNewDish() {
    setEditingDish(null);
    setDishForm({
      id: "",
      name: "",
      category: "",
      description: "",
      veg_type: "veg",
      jain_friendly: false,
      spice_level: "1",
      allergens: "",
      price: "200",
      prep_minutes: "20",
      rating: "4.0",
      is_available: true,
    });
    setDishModalOpen(true);
  }

  function openEditDish(d: AdminDishRead) {
    setEditingDish(d);
    setDishForm({
      id: d.id,
      name: d.name,
      category: d.category ?? "",
      description: d.description ?? "",
      veg_type: d.veg_type,
      jain_friendly: d.jain_friendly,
      spice_level: String(d.spice_level),
      allergens: d.allergens.join(", "),
      price: String(d.price),
      prep_minutes: String(d.prep_minutes),
      rating: String(d.rating),
      is_available: d.is_available ?? true,
    });
    setDishModalOpen(true);
  }

  async function saveDish(e: React.FormEvent) {
    e.preventDefault();
    setSavingDish(true);
    try {
      const allergens = dishForm.allergens
        .split(",")
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      const description = dishForm.description.trim() || null;
      if (editingDish) {
        await restaurantOwnerApi.updateDish(editingDish.id, {
          name: dishForm.name,
          category: dishForm.category.trim(),
          description,
          veg_type: dishForm.veg_type,
          jain_friendly: dishForm.veg_type === "veg" ? dishForm.jain_friendly : false,
          spice_level: Number(dishForm.spice_level),
          allergens,
          price: Number(dishForm.price),
          prep_minutes: Number(dishForm.prep_minutes),
          rating: Number(dishForm.rating),
          is_available: dishForm.is_available,
        });
        notify("success", `Updated dish ${dishForm.name}.`);
      } else {
        await restaurantOwnerApi.createDish(
          {
            id: dishForm.id,
            name: dishForm.name,
            category: dishForm.category.trim(),
            description,
            veg_type: dishForm.veg_type,
            jain_friendly: dishForm.veg_type === "veg" ? dishForm.jain_friendly : false,
            spice_level: Number(dishForm.spice_level),
            allergens,
            price: Number(dishForm.price),
            prep_minutes: Number(dishForm.prep_minutes),
            rating: Number(dishForm.rating),
            is_available: dishForm.is_available,
          },
          selectedRestaurantId || profile?.id,
        );
        notify("success", `Added dish ${dishForm.name}.`);
      }
      setDishModalOpen(false);
      await loadAll(false);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not save dish.");
    } finally {
      setSavingDish(false);
    }
  }

  const incomingOrders = orders.filter((o) => o.status === "PLACED");
  const kitchenOrders = orders.filter((o) => KITCHEN_STATUSES.has(o.status));
  const historyOrders = orders.filter((o) => HISTORY_STATUSES.has(o.status));

  const activeBuckets = analytics
    ? salesRange === "daily"
      ? analytics.daily_sales
      : salesRange === "weekly"
        ? analytics.weekly_sales
        : analytics.monthly_sales
    : [];
  const maxRevenue = Math.max(1, ...activeBuckets.map((b) => b.revenue));

  const roleBadge = isRestaurantOwner ? "Restaurant Owner" : "Restaurant Manager";

  const navItems: {
    id: RestaurantSection;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge?: number;
  }[] = isRestaurantOwner
    ? [
        { id: "overview", label: "Restaurant Overview", icon: LayoutDashboard },
        { id: "incoming", label: "Incoming Orders", icon: BellRing, badge: incomingOrders.length },
        { id: "kitchen", label: "Kitchen Status", icon: ChefHat, badge: kitchenOrders.length },
        { id: "history", label: "Order History", icon: History },
        { id: "menu", label: "Menu Management", icon: UtensilsCrossed },
        { id: "staff", label: "Staff", icon: Users },
        { id: "analytics", label: "Revenue & Reports", icon: BarChart3 },
        { id: "profile", label: "Restaurant Profile", icon: Store },
      ]
    : [
        { id: "overview", label: "Overview", icon: LayoutDashboard },
        { id: "incoming", label: "Incoming Orders", icon: BellRing, badge: incomingOrders.length },
        { id: "kitchen", label: "Kitchen Status", icon: ChefHat, badge: kitchenOrders.length },
        { id: "history", label: "Order History", icon: History },
        { id: "menu", label: "Menu Availability", icon: UtensilsCrossed },
      ];

  const sectionMeta: Record<RestaurantSection, { title: string; subtitle: string }> = {
    overview: {
      title: isRestaurantOwner ? "Restaurant Overview" : "Manager Shift Overview",
      subtitle: profile ? `${profile.id} · ${profile.city} · ${profile.cuisine}` : "Live kitchen snapshot",
    },
    incoming: {
      title: "Incoming Orders",
      subtitle: "Accept or reject newly placed orders for your assigned restaurant",
    },
    kitchen: {
      title: "Kitchen Status",
      subtitle: "Advance accepted orders through preparing, ready, out for delivery, and delivered",
    },
    history: {
      title: "Order History",
      subtitle: "Completed, rejected, and cancelled orders",
    },
    menu: {
      title: isRestaurantOwner ? "Menu Management" : "Menu Availability",
      subtitle: isRestaurantOwner
        ? `${menu.length} dish${menu.length === 1 ? "" : "es"} on your restaurant menu`
        : "Toggle dish availability for your assigned restaurant",
    },
    staff: {
      title: "Restaurant Staff",
      subtitle: "Invite and manage Restaurant Managers for this restaurant",
    },
    analytics: {
      title: "Revenue & Reports",
      subtitle: "Daily, weekly, and monthly sales from real database orders",
    },
    profile: {
      title: "Restaurant Profile",
      subtitle: "Manage opening hours, description, and view delivery configuration",
    },
  };

  function exportRestaurantCsv() {
    if (!analytics || !profile) return;
    const rows = ["section,label,orders_or_qty,revenue_inr"];
    for (const b of activeBuckets) {
      rows.push(`${salesRange}_sales,${b.label},${b.orders},${b.revenue}`);
    }
    for (const pd of analytics.popular_dishes) {
      rows.push(`popular_dish,"${pd.dish_name.replace(/"/g, '""')}",${pd.quantity_sold},${pd.revenue}`);
    }
    const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${profile.id}-${salesRange}-report.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleInviteManager(e: React.FormEvent) {
    e.preventDefault();
    if (!profile) return;
    setInvitingStaff(true);
    try {
      const res = await restaurantOwnerApi.inviteManager(
        { full_name: inviteForm.full_name.trim(), email: inviteForm.email.trim() },
        selectedRestaurantId || profile.id,
      );
      notify(
        res.email_sent ? "success" : "info",
        res.email_sent
          ? `Invitation sent to ${res.email}.`
          : `Invitation created for ${res.email}. SMTP not configured — no email sent.`,
      );
      setInviteForm({ full_name: "", email: "" });
      setInviteOpen(false);
      await loadAll(false);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not send manager invitation.");
    } finally {
      setInvitingStaff(false);
    }
  }

  async function handleToggleStaffStatus(userId: string, nextActive: boolean) {
    if (!profile) return;
    setBusyStaffId(userId);
    try {
      await restaurantOwnerApi.toggleManagerStatus(
        userId,
        nextActive,
        selectedRestaurantId || profile.id,
      );
      notify("info", `Manager account ${nextActive ? "activated" : "deactivated"}.`);
      await loadAll(false);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update manager status.");
    } finally {
      setBusyStaffId(null);
    }
  }

  function renderOrderCards(list: RestaurantOrderRead[], emptyMsg: string) {
    if (list.length === 0) {
      return (
        <div className="tg-card p-10 text-center text-sm text-ink-muted">{emptyMsg}</div>
      );
    }
    return (
      <div className="space-y-4">
        {list.map((order) => (
          <div key={order.id} className="tg-card space-y-4 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-bold text-ink">
                    #{order.id.slice(0, 8)}
                  </span>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                      STATUS_STYLE[order.status] ?? ""
                    }`}
                  >
                    {order.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-ink-muted">
                  Customer: <strong className="text-ink">{order.customer_name}</strong> ·{" "}
                  {order.delivery_address || "No address provided"}
                </p>
                <p className="text-[11px] text-ink-subtle">
                  {new Date(order.created_at).toLocaleString()}
                </p>
              </div>
              <div className="text-right">
                <p className="text-lg font-bold tabular-nums text-ink">₹{order.total_amount}</p>
                <p className="text-[11px] tabular-nums text-ink-subtle">
                  Subtotal ₹{order.subtotal} + Delivery ₹{order.delivery_fee}
                </p>
              </div>
            </div>

            <OrderTimeline status={order.status} />

            <div className="divide-y divide-line rounded-xl border border-line bg-canvas/60">
              {order.items.map((item) => (
                <div key={item.dish_id} className="flex justify-between px-3.5 py-2 text-xs">
                  <span>
                    {item.quantity} × <strong>{item.dish_name}</strong>{" "}
                    <span className="font-mono text-ink-subtle">({item.dish_id})</span>
                  </span>
                  <span className="font-semibold tabular-nums">₹{item.line_total}</span>
                </div>
              ))}
            </div>

            {order.allowed_next_statuses.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {order.allowed_next_statuses.map((nxt) => (
                  <button
                    key={nxt}
                    type="button"
                    onClick={() => setPendingAction({ order, target: nxt })}
                    className={
                      nxt === "REJECTED"
                        ? "rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                        : "rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
                    }
                  >
                    {getActionLabel(order.status, nxt)}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    );
  }

  // Distinct deep charcoal/slate kitchen shell (separate from Customer white & Admin forest-green sidebars)
  const sidebar = (
    <div className="flex h-full flex-col bg-stone-900 text-stone-200">
      <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-500 text-white shadow-sm">
            <Store className="h-5 w-5" />
          </div>
          <div className="min-w-0 leading-tight">
            <span className="block truncate text-[15px] font-bold tracking-tight text-white">
              {profile?.name ?? "Kitchen Portal"}
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-brand-300">
              {roleBadge}
            </span>
          </div>
        </div>
        <button
          type="button"
          className="rounded-lg p-1.5 text-stone-400 hover:bg-white/10 lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close restaurant menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {assignedRestaurants.length > 1 && (
        <div className="border-b border-white/10 px-3 py-3">
          <label
            htmlFor="restaurant-switcher"
            className="mb-1 block px-1 text-[10px] font-semibold uppercase tracking-wider text-stone-400"
          >
            Active Restaurant ({assignedRestaurants.length})
          </label>
          <select
            id="restaurant-switcher"
            value={selectedRestaurantId}
            onChange={(e) => handleSwitchRestaurant(e.target.value)}
            className="w-full rounded-xl border border-white/15 bg-stone-800 px-2.5 py-2 text-xs font-semibold text-white focus:border-brand-400 focus:outline-none"
          >
            {assignedRestaurants.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} ({r.id}) — {r.city}
              </option>
            ))}
          </select>
        </div>
      )}

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-5">
        {navItems.map(({ id, label, icon: Icon, badge }) => {
          const active = section === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => {
                setSection(id);
                setDrawerOpen(false);
              }}
              className={`flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left text-sm font-medium transition ${
                active
                  ? "bg-brand-500 text-white shadow-sm"
                  : "text-stone-300 hover:bg-white/10 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-2.5 truncate">
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{label}</span>
              </span>
              {typeof badge === "number" && badge > 0 && (
                <span
                  className={`inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[11px] font-bold tabular-nums ${
                    active ? "bg-white text-brand-700" : "bg-brand-500/90 text-white"
                  }`}
                >
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="space-y-2 border-t border-white/10 p-3">
        <div className="flex items-center gap-2.5 rounded-xl bg-white/5 px-3 py-2">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-500 text-xs font-bold text-white">
            {(user?.full_name || "R").slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-white">
              {user?.full_name || roleBadge}
            </p>
            <p className="truncate text-[10px] text-stone-400">{user?.email}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={logout}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-rose-300 transition hover:bg-rose-500/20"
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
          <div className="fixed inset-0 bg-stone-950/60" onClick={() => setDrawerOpen(false)} />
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
              aria-label="Open restaurant menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-ink sm:text-xl">
                {sectionMeta[section].title}
              </h1>
              <p className="text-xs text-ink-muted">{sectionMeta[section].subtitle}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {profile && isRestaurantOwner && (
              <button
                type="button"
                disabled={togglingOpen}
                onClick={toggleAvailability}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                  profile.is_open
                    ? "border-forest-200 bg-forest-50 text-forest-700 hover:bg-forest-100"
                    : "border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"
                }`}
              >
                <Power className="h-3.5 w-3.5" />
                {profile.is_open ? "Open for Orders" : "Closed"}
              </button>
            )}
            <button
              type="button"
              onClick={() => loadAll(false)}
              className="tg-btn-secondary py-2 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <span className="hidden items-center gap-1.5 rounded-full border border-brand-200 bg-brand-50 px-3 py-1 text-[11px] font-semibold text-brand-800 sm:inline-flex">
              <Store className="h-3.5 w-3.5" />
              Role: {roleBadge}
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 px-4 py-6 sm:px-6 lg:px-8">
          {error && (
            <div className="tg-card border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
              <p className="font-semibold">Unable to load assigned restaurant</p>
              <p className="mt-1">{error}</p>
              <Link to="/restaurant/login" className="mt-3 inline-block font-semibold underline">
                Back to Manager Login
              </Link>
            </div>
          )}

          {loading && !profile ? (
            <div className="flex min-h-[40vh] items-center justify-center">
              <LoadingSpinner label="Loading restaurant dashboard..." />
            </div>
          ) : (
            profile && (
              <>
                {section === "overview" && (
                  <div className="space-y-6">
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
                      {[
                        { label: "Total Orders", value: profile.order_counts.total, tone: "text-ink" },
                        { label: "Pending", value: profile.order_counts.pending, tone: "text-blue-700" },
                        { label: "Accepted", value: profile.order_counts.accepted, tone: "text-indigo-700" },
                        { label: "Preparing", value: profile.order_counts.preparing, tone: "text-brand-700" },
                        { label: "Ready", value: profile.order_counts.ready_for_pickup, tone: "text-teal-700" },
                        { label: "On the Way", value: profile.order_counts.out_for_delivery, tone: "text-amber-700" },
                        { label: "Completed", value: profile.order_counts.delivered, tone: "text-forest-700" },
                        ...(isRestaurantOwner
                          ? [{ label: "Today's Rev", value: `₹${profile.today_revenue}`, tone: "text-forest-800" }]
                          : []),
                      ].map((kpi) => (
                        <div key={kpi.label} className="tg-card p-3.5">
                          <p className="text-[10px] font-medium uppercase tracking-wide text-ink-subtle">
                            {kpi.label}
                          </p>
                          <p className={`mt-1 text-xl font-bold tabular-nums ${kpi.tone}`}>{kpi.value}</p>
                        </div>
                      ))}
                    </div>

                    <div className="grid gap-4 lg:grid-cols-2">
                      <div className="tg-card space-y-3 p-5">
                        <div className="flex items-center justify-between">
                          <h2 className="text-sm font-bold text-ink">
                            Incoming Orders ({incomingOrders.length})
                          </h2>
                          <button
                            type="button"
                            onClick={() => setSection("incoming")}
                            className="text-xs font-semibold text-brand-700 hover:underline"
                          >
                            View all →
                          </button>
                        </div>
                        {incomingOrders.length === 0 ? (
                          <p className="text-xs text-ink-muted">No orders waiting for acceptance.</p>
                        ) : (
                          <div className="divide-y divide-line">
                            {incomingOrders.slice(0, 4).map((o) => (
                              <div key={o.id} className="flex items-center justify-between py-2.5 text-xs">
                                <div>
                                  <span className="font-mono font-bold text-ink">#{o.id.slice(0, 8)}</span>
                                  <span className="ml-2 text-ink-muted">{o.customer_name}</span>
                                </div>
                                <span className="font-semibold tabular-nums text-ink">₹{o.total_amount}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="tg-card space-y-3 p-5">
                        <div className="flex items-center justify-between">
                          <h2 className="text-sm font-bold text-ink">
                            Active Kitchen Orders ({kitchenOrders.length})
                          </h2>
                          <button
                            type="button"
                            onClick={() => setSection("kitchen")}
                            className="text-xs font-semibold text-brand-700 hover:underline"
                          >
                            Open kitchen →
                          </button>
                        </div>
                        {kitchenOrders.length === 0 ? (
                          <p className="text-xs text-ink-muted">No active orders in kitchen right now.</p>
                        ) : (
                          <div className="divide-y divide-line">
                            {kitchenOrders.slice(0, 4).map((o) => (
                              <div key={o.id} className="flex items-center justify-between py-2.5 text-xs">
                                <span className="font-mono font-bold text-ink">#{o.id.slice(0, 8)}</span>
                                <span
                                  className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                                    STATUS_STYLE[o.status] ?? ""
                                  }`}
                                >
                                  {o.status}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {section === "incoming" &&
                  renderOrderCards(
                    incomingOrders,
                    "No incoming orders right now. Checking every 5s for new orders.",
                  )}

                {section === "kitchen" &&
                  renderOrderCards(
                    kitchenOrders,
                    "No active accepted/preparing/dispatch orders in the kitchen queue.",
                  )}

                {section === "history" &&
                  renderOrderCards(
                    historyOrders,
                    "No completed, rejected, or cancelled orders yet.",
                  )}

                {section === "menu" && (
                  <div className="space-y-4">
                    {isRestaurantOwner && (
                      <div className="flex justify-end">
                        <button
                          type="button"
                          onClick={openNewDish}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          Add Dish
                        </button>
                      </div>
                    )}
                    <div className="tg-card overflow-hidden">
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                            <tr>
                              <th className="px-4 py-3">Dish</th>
                              <th className="px-4 py-3">Category</th>
                              <th className="px-4 py-3">Diet</th>
                              <th className="px-4 py-3">Availability</th>
                              <th className="px-4 py-3 text-right">Price</th>
                              {isRestaurantOwner && <th className="px-4 py-3 text-right">Actions</th>}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {menu.map((d) => {
                              const available = d.is_available ?? true;
                              return (
                                <tr key={d.id} className="hover:bg-canvas/60">
                                  <td className="px-4 py-3">
                                    <div className="flex items-center gap-2.5">
                                      {d.image_url ? (
                                        <img
                                          src={d.image_url}
                                          alt={d.name}
                                          className="h-9 w-9 rounded-lg border border-line object-cover"
                                        />
                                      ) : (
                                        <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-canvas font-mono text-[10px] text-ink-subtle">
                                          IMG
                                        </div>
                                      )}
                                      <div className="min-w-0">
                                        <p className="font-semibold text-ink">{d.name}</p>
                                        {d.description && (
                                          <p className="max-w-xs truncate text-[11px] text-ink-muted">
                                            {d.description}
                                          </p>
                                        )}
                                        <p className="font-mono text-[10px] text-ink-subtle">{d.id}</p>
                                      </div>
                                    </div>
                                  </td>
                                  <td className="px-4 py-3 text-ink-muted">{d.category || "—"}</td>
                                  <td className="px-4 py-3 text-ink-muted">
                                    {d.veg_type}
                                    {d.jain_friendly ? " · Jain" : ""}
                                  </td>
                                  <td className="px-4 py-3">
                                    <button
                                      type="button"
                                      onClick={() => toggleDishAvailability(d)}
                                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                                        available
                                          ? "bg-forest-50 text-forest-700"
                                          : "bg-rose-50 text-rose-700"
                                      }`}
                                    >
                                      {available ? "Available" : "Unavailable"}
                                    </button>
                                  </td>
                                  <td className="px-4 py-3 text-right font-bold tabular-nums">
                                    ₹{d.price}
                                  </td>
                                  {isRestaurantOwner && (
                                    <td className="px-4 py-3 text-right">
                                      <div className="inline-flex items-center gap-1.5">
                                        <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-white px-2 py-1 text-[11px] font-semibold hover:bg-canvas">
                                          <Upload className="h-3 w-3" />
                                          {uploadingDishId === d.id ? "..." : "Photo"}
                                          <input
                                            type="file"
                                            accept=".jpg,.jpeg,.png,.webp"
                                            className="hidden"
                                            onChange={(e) => handleImageUpload(d.id, e.target.files?.[0])}
                                          />
                                        </label>
                                        <button
                                          type="button"
                                          onClick={() => openEditDish(d)}
                                          className="rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold hover:bg-canvas"
                                        >
                                          Edit
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() => setDishToDelete(d)}
                                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                                          title={`Delete ${d.name}`}
                                        >
                                          <Trash2 className="h-3 w-3" />
                                          Delete
                                        </button>
                                      </div>
                                    </td>
                                  )}
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                )}

                {section === "staff" && isRestaurantOwner && (
                  <div className="space-y-5">
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={() => setInviteOpen(true)}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
                      >
                        <MailPlus className="h-3.5 w-3.5" />
                        Invite Manager
                      </button>
                    </div>

                    <div className="tg-card overflow-hidden">
                      <div className="border-b border-line px-5 py-3.5">
                        <h2 className="text-sm font-bold text-ink">
                          Assigned Managers ({staffData?.managers.length ?? 0})
                        </h2>
                      </div>
                      {!staffData || staffData.managers.length === 0 ? (
                        <p className="p-6 text-center text-xs text-ink-muted">
                          No managers assigned to this restaurant yet.
                        </p>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs">
                            <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                              <tr>
                                <th className="px-5 py-3">Name</th>
                                <th className="px-5 py-3">Email</th>
                                <th className="px-5 py-3">Status</th>
                                <th className="px-5 py-3 text-right">Actions</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-line">
                              {staffData.managers.map((m) => (
                                <tr key={m.id}>
                                  <td className="px-5 py-3 font-semibold text-ink">{m.full_name}</td>
                                  <td className="px-5 py-3 text-ink-muted">{m.email}</td>
                                  <td className="px-5 py-3">
                                    <span
                                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                                        m.is_active
                                          ? "bg-forest-50 text-forest-700"
                                          : "bg-rose-50 text-rose-700"
                                      }`}
                                    >
                                      {m.is_active ? "Active" : "Inactive"}
                                    </span>
                                  </td>
                                  <td className="px-5 py-3 text-right">
                                    <button
                                      type="button"
                                      disabled={busyStaffId === m.id}
                                      onClick={() => handleToggleStaffStatus(m.id, !m.is_active)}
                                      className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold hover:bg-canvas disabled:opacity-50"
                                    >
                                      <Power className="h-3 w-3" />
                                      {m.is_active ? "Deactivate" : "Activate"}
                                    </button>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    <div className="tg-card overflow-hidden">
                      <div className="border-b border-line px-5 py-3.5">
                        <h2 className="text-sm font-bold text-ink">
                          Manager Invitations ({staffData?.invitations.length ?? 0})
                        </h2>
                      </div>
                      {!staffData || staffData.invitations.length === 0 ? (
                        <p className="p-6 text-center text-xs text-ink-muted">
                          No invitations sent for this restaurant yet.
                        </p>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs">
                            <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                              <tr>
                                <th className="px-5 py-3">Invitee</th>
                                <th className="px-5 py-3">Status</th>
                                <th className="px-5 py-3">Expires</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-line">
                              {staffData.invitations.map((inv) => (
                                <tr key={inv.id}>
                                  <td className="px-5 py-3">
                                    <p className="font-semibold text-ink">{inv.full_name}</p>
                                    <p className="text-[11px] text-ink-muted">{inv.email}</p>
                                  </td>
                                  <td className="px-5 py-3 uppercase text-[10px] font-bold text-ink-muted">
                                    {inv.status}
                                  </td>
                                  <td className="px-5 py-3 text-ink-muted">
                                    {new Date(inv.expires_at).toLocaleString()}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {section === "analytics" && isRestaurantOwner && analytics && (
                  <div className="space-y-5">
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={exportRestaurantCsv}
                        className="tg-btn-secondary py-2 text-xs"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Export CSV Report
                      </button>
                    </div>
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                      <div className="tg-card p-4">
                        <p className="text-xs text-ink-subtle">Today's Revenue</p>
                        <p className="mt-1 text-2xl font-bold tabular-nums text-forest-700">
                          ₹{analytics.today_revenue}
                        </p>
                      </div>
                      <div className="tg-card p-4">
                        <p className="text-xs text-ink-subtle">Today's Orders</p>
                        <p className="mt-1 text-2xl font-bold tabular-nums text-ink">
                          {analytics.today_orders}
                        </p>
                      </div>
                      <div className="tg-card p-4">
                        <p className="text-xs text-ink-subtle">Total Revenue</p>
                        <p className="mt-1 text-2xl font-bold tabular-nums text-ink">
                          ₹{analytics.total_revenue}
                        </p>
                      </div>
                      <div className="tg-card p-4">
                        <p className="text-xs text-ink-subtle">Total Orders</p>
                        <p className="mt-1 text-2xl font-bold tabular-nums text-ink">
                          {analytics.total_orders}
                        </p>
                      </div>
                    </div>

                    <div className="tg-card space-y-4 p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-sm font-bold text-ink">Sales Trends (Real DB Data)</h2>
                        <div className="flex gap-1.5">
                          {(["daily", "weekly", "monthly"] as const).map((r) => (
                            <button
                              key={r}
                              type="button"
                              onClick={() => setSalesRange(r)}
                              className={`rounded-lg px-3 py-1 text-xs font-semibold capitalize ${
                                salesRange === r
                                  ? "bg-brand-600 text-white"
                                  : "bg-canvas text-ink-muted hover:text-ink"
                              }`}
                            >
                              {r}
                            </button>
                          ))}
                        </div>
                      </div>
                      <div className="space-y-2.5">
                        {activeBuckets.map((b) => (
                          <div key={b.label} className="flex items-center gap-3 text-xs">
                            <span className="w-24 shrink-0 font-mono text-ink-subtle">{b.label}</span>
                            <div className="h-5 flex-1 overflow-hidden rounded-full bg-canvas">
                              <div
                                className="h-full rounded-full bg-brand-500 transition-all"
                                style={{ width: `${Math.round((b.revenue / maxRevenue) * 100)}%` }}
                              />
                            </div>
                            <span className="w-28 shrink-0 text-right tabular-nums text-ink">
                              ₹{b.revenue} ({b.orders})
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="tg-card p-5">
                      <h2 className="mb-3 text-sm font-bold text-ink">Popular Dishes</h2>
                      {analytics.popular_dishes.length === 0 ? (
                        <p className="text-xs text-ink-muted">No completed sales yet.</p>
                      ) : (
                        <div className="divide-y divide-line">
                          {analytics.popular_dishes.map((pd) => (
                            <div key={pd.dish_id} className="flex justify-between py-2 text-xs">
                              <span>
                                <strong>{pd.dish_name}</strong>{" "}
                                <span className="font-mono text-ink-subtle">({pd.dish_id})</span>
                              </span>
                              <span className="tabular-nums text-ink-muted">
                                {pd.quantity_sold} sold · <strong className="text-ink">₹{pd.revenue}</strong>
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {section === "profile" && isRestaurantOwner && (
                  <div className="grid gap-5 lg:grid-cols-2">
                    <form onSubmit={saveProfile} className="tg-card space-y-4 p-6">
                      <h2 className="text-base font-bold text-ink">Restaurant Profile</h2>
                      <div>
                        <label className="mb-1 block text-xs font-semibold text-ink">Name</label>
                        <input
                          required
                          value={profileForm.name}
                          onChange={(e) => setProfileForm({ ...profileForm, name: e.target.value })}
                          className="tg-input py-2"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold text-ink">Open Hours</label>
                        <input
                          required
                          value={profileForm.open_hours}
                          onChange={(e) =>
                            setProfileForm({ ...profileForm, open_hours: e.target.value })
                          }
                          className="tg-input py-2"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold text-ink">Description</label>
                        <textarea
                          rows={3}
                          value={profileForm.description}
                          onChange={(e) =>
                            setProfileForm({ ...profileForm, description: e.target.value })
                          }
                          className="tg-input py-2"
                        />
                      </div>
                      <p className="text-[11px] text-ink-subtle">
                        Assignment ({profile.owner_email}) is controlled exclusively by platform
                        OWNER/ADMIN and cannot be changed here.
                      </p>
                      <button
                        type="submit"
                        disabled={savingProfile}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
                      >
                        {savingProfile && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                        Save Profile
                      </button>
                    </form>

                    <div className="tg-card space-y-3 p-6 text-xs">
                      <h2 className="text-base font-bold text-ink">Delivery Information</h2>
                      <div className="flex justify-between border-b border-line pb-2">
                        <span className="text-ink-muted">City</span>
                        <span className="font-semibold text-ink">{profile.city}</span>
                      </div>
                      <div className="flex justify-between border-b border-line pb-2">
                        <span className="text-ink-muted">Base delivery fee</span>
                        <span className="font-semibold text-ink">₹{profile.delivery_base_fee}</span>
                      </div>
                      <div className="flex justify-between border-b border-line pb-2">
                        <span className="text-ink-muted">Per-km delivery fee</span>
                        <span className="font-semibold text-ink">
                          ₹{profile.delivery_fee_per_km} / km
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-ink-muted">ETA travel speed assumption</span>
                        <span className="font-semibold text-ink">
                          {profile.avg_delivery_speed_kmh} km/h
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </>
            )
          )}
        </main>
      </div>

      {/* Invite manager modal (Restaurant Owner only) */}
      {inviteOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4">
          <form onSubmit={handleInviteManager} className="tg-card w-full max-w-md space-y-4 p-6">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-ink">Invite Restaurant Manager</h3>
              <button
                type="button"
                onClick={() => setInviteOpen(false)}
                className="rounded-lg p-1 hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-ink-muted">
              Send a single-use password setup link for <strong>{profile?.name}</strong>. No
              plaintext password is emailed.
            </p>
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name *</label>
                <input
                  required
                  value={inviteForm.full_name}
                  onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Email *</label>
                <input
                  type="email"
                  required
                  value={inviteForm.email}
                  onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setInviteOpen(false)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={invitingStaff}
                className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
              >
                {invitingStaff && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Send Invite
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Confirm order transition */}
      {pendingAction && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4">
          <div className="tg-card w-full max-w-md space-y-4 p-6">
            <h3 className="text-base font-bold text-ink">Confirm Order Update</h3>
            <p className="text-sm text-ink-muted">
              Update order <strong className="font-mono">#{pendingAction.order.id.slice(0, 8)}</strong>{" "}
              to <strong>{pendingAction.target}</strong>? The customer will be notified immediately.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={updatingOrder}
                onClick={() => setPendingAction(null)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={updatingOrder}
                onClick={confirmOrderAction}
                className={
                  pendingAction.target === "REJECTED"
                    ? "rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
                    : "rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
                }
              >
                {updatingOrder && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Confirm dish delete */}
      {dishToDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4">
          <div className="tg-card w-full max-w-md space-y-4 p-6">
            <h3 className="text-base font-bold text-ink">Delete Menu Item</h3>
            <p className="text-sm text-ink-muted">
              Permanently delete <strong>{dishToDelete.name}</strong>{" "}
              (<span className="font-mono">{dishToDelete.id}</span>) from your menu? Items
              referenced by historical orders cannot be deleted (mark them Unavailable instead).
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={deletingDish}
                onClick={() => setDishToDelete(null)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingDish}
                onClick={confirmDeleteDish}
                className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-60"
              >
                {deletingDish && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Delete Dish
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Dish modal */}
      {dishModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/50 p-4">
          <form
            onSubmit={saveDish}
            className="tg-card max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto p-6"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-ink">
                {editingDish ? `Edit Dish ${editingDish.id}` : "Add Dish"}
              </h3>
              <button
                type="button"
                onClick={() => setDishModalOpen(false)}
                className="rounded-lg p-1 hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {!editingDish && (
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink">Dish ID</label>
                  <input
                    required
                    value={dishForm.id}
                    onChange={(e) => setDishForm({ ...dishForm, id: e.target.value })}
                    placeholder="e.g. D9010"
                    className="tg-input py-2"
                  />
                </div>
              )}
              <div className={editingDish ? "sm:col-span-2" : ""}>
                <label className="mb-1 block text-xs font-semibold text-ink">Name</label>
                <input
                  required
                  value={dishForm.name}
                  onChange={(e) => setDishForm({ ...dishForm, name: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Category</label>
                <input
                  value={dishForm.category}
                  onChange={(e) => setDishForm({ ...dishForm, category: e.target.value })}
                  placeholder="e.g. Starters, Tiffin"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Price (₹)</label>
                <input
                  type="number"
                  min={1}
                  required
                  value={dishForm.price}
                  onChange={(e) => setDishForm({ ...dishForm, price: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Diet type</label>
                <select
                  value={dishForm.veg_type}
                  onChange={(e) => setDishForm({ ...dishForm, veg_type: e.target.value as VegType })}
                  className="tg-input bg-white py-2"
                >
                  <option value="veg">Veg</option>
                  <option value="egg">Egg</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Prep minutes</label>
                <input
                  type="number"
                  min={1}
                  value={dishForm.prep_minutes}
                  onChange={(e) => setDishForm({ ...dishForm, prep_minutes: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2 text-xs font-semibold text-ink">
                  <input
                    type="checkbox"
                    disabled={dishForm.veg_type !== "veg"}
                    checked={dishForm.veg_type === "veg" && dishForm.jain_friendly}
                    onChange={(e) => setDishForm({ ...dishForm, jain_friendly: e.target.checked })}
                  />
                  Jain-friendly
                </label>
                <label className="flex items-center gap-2 text-xs font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={dishForm.is_available}
                    onChange={(e) => setDishForm({ ...dishForm, is_available: e.target.checked })}
                  />
                  Available
                </label>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Description (optional)
                </label>
                <textarea
                  rows={2}
                  value={dishForm.description}
                  onChange={(e) => setDishForm({ ...dishForm, description: e.target.value })}
                  placeholder="Short description shown on your customer menu"
                  className="tg-input py-2"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Listed allergens (optional, comma-separated)
                </label>
                <input
                  value={dishForm.allergens}
                  onChange={(e) => setDishForm({ ...dishForm, allergens: e.target.value })}
                  placeholder="e.g. dairy, peanut"
                  className="tg-input py-2"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDishModalOpen(false)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingDish}
                className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
              >
                {savingDish && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Save Dish
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
