import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Search, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { OrderTimeline } from "../../components/OrderTimeline";
import type { AdminOrderRead } from "../../types/api";

const STATUS_OPTIONS = ["", "PLACED", "ACCEPTED", "REJECTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"];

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

export function AdminOrdersPage() {
  const [orders, setOrders] = useState<AdminOrderRead[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<AdminOrderRead | null>(null);

  const loadOrders = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const list = await adminApi.orders({
        status: statusFilter || undefined,
        search: search.trim() || undefined,
      });
      setOrders(list);
      setSelected((prev) => (prev ? list.find((o) => o.id === prev.id) ?? prev : null));
    } catch (err) {
      if (!silent) {
        setError(err instanceof ApiError ? err.message : "Could not load orders.");
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, [statusFilter, search]);

  useEffect(() => {
    const t = window.setTimeout(() => loadOrders(false), 180);
    return () => window.clearTimeout(t);
  }, [loadOrders]);

  // Poll every 5s so newly placed customer orders appear automatically in the admin queue.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        loadOrders(true);
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [loadOrders]);

  return (
    <AdminLayout
      title="Order Management"
      subtitle="Search orders, inspect details, and apply valid status transitions"
      actions={
        <button type="button" onClick={() => loadOrders(false)} className="tg-btn-secondary py-2 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="space-y-5">
        <div className="tg-card flex flex-wrap items-center gap-3 p-4">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by order ID, customer, email, or restaurant..."
              className="tg-input pl-9 py-2"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-line-strong bg-white px-3 py-2 text-sm text-ink outline-none focus:border-forest-500"
          >
            {STATUS_OPTIONS.map((s) => (
              <option key={s || "ALL"} value={s}>
                {s ? s : "All statuses"}
              </option>
            ))}
          </select>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading orders..." />
            </div>
          ) : orders.length === 0 ? (
            <p className="py-12 text-center text-sm text-ink-muted">No orders match the current filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-4 py-3">Order ID</th>
                    <th className="px-4 py-3">Customer</th>
                    <th className="px-4 py-3">Restaurant</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Amount</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {orders.map((o) => (
                    <tr key={o.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-3 font-mono text-[11px] text-ink-muted">#{o.id.slice(0, 8)}</td>
                      <td className="px-4 py-3">
                        <p className="font-semibold text-ink">{o.customer_name}</p>
                        <p className="text-[11px] text-ink-subtle">{o.customer_email}</p>
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-ink">{o.restaurant_name}</p>
                        <p className="text-[11px] text-ink-subtle">{o.restaurant_city}</p>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-ink-muted">
                        {new Date(o.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${STATUS_STYLE[o.status] ?? ""}`}>
                          {o.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right font-bold tabular-nums text-ink">₹{o.total_amount}</td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => setSelected(o)}
                          className="rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink hover:bg-canvas"
                        >
                          Manage
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Order detail modal */}
      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4 backdrop-blur-[1px]">
          <div className="tg-card max-h-[90vh] w-full max-w-2xl overflow-y-auto p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-ink">Order #{selected.id.slice(0, 8)}</h2>
                <p className="font-mono text-[11px] text-ink-subtle">{selected.id}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-lg p-1.5 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4">
              <OrderTimeline status={selected.status} />
            </div>

            <div className="mt-5 grid gap-3 text-xs sm:grid-cols-2">
              <div className="rounded-xl bg-canvas p-3">
                <p className="text-ink-subtle">Customer</p>
                <p className="mt-0.5 font-semibold text-ink">{selected.customer_name}</p>
                <p className="text-ink-muted">{selected.customer_email}</p>
              </div>
              <div className="rounded-xl bg-canvas p-3">
                <p className="text-ink-subtle">Restaurant &amp; Address</p>
                <p className="mt-0.5 font-semibold text-ink">
                  {selected.restaurant_name} ({selected.restaurant_city})
                </p>
                <p className="text-ink-muted">{selected.delivery_address || "No delivery address"}</p>
              </div>
            </div>

            <div className="mt-4 divide-y divide-line rounded-xl border border-line">
              {selected.items.map((item) => (
                <div key={item.dish_id} className="flex items-center justify-between px-4 py-2.5 text-xs">
                  <span className="text-ink">
                    {item.quantity} × <strong>{item.dish_name}</strong>{" "}
                    <span className="font-mono text-ink-subtle">({item.dish_id})</span>
                  </span>
                  <span className="font-semibold tabular-nums">₹{item.line_total}</span>
                </div>
              ))}
              <div className="space-y-1 bg-canvas px-4 py-3 text-xs">
                <div className="flex justify-between text-ink-muted">
                  <span>Subtotal</span>
                  <span className="tabular-nums">₹{selected.subtotal}</span>
                </div>
                <div className="flex justify-between text-ink-muted">
                  <span>Delivery fee</span>
                  <span className="tabular-nums">₹{selected.delivery_fee}</span>
                </div>
                <div className="flex justify-between border-t border-line pt-1.5 font-bold text-ink">
                  <span>Total</span>
                  <span className="tabular-nums">₹{selected.total_amount}</span>
                </div>
              </div>
            </div>

            <div className="mt-5 border-t border-line pt-4">
              <p className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-900">
                Read-only monitoring view: orders are accepted, rejected, and progressed exclusively
                by the assigned <strong>RESTAURANT_MANAGER / RESTAURANT_OWNER</strong> in their
                Restaurant Dashboard (<code>/restaurant/dashboard</code>). Platform admins cannot
                impersonate restaurant ownership.
              </p>
            </div>
          </div>
        </div>
      )}
    </AdminLayout>
  );
}
