import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Bell, Clock, Loader2, MapPin, RefreshCw, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { ordersApi } from "../api/orders";
import { EmptyState, LoadingSpinner } from "../components/LoadingState";
import { OrderTimeline } from "../components/OrderTimeline";
import { useToast } from "../context/ToastContext";
import type { OrderNotificationRead, OrderRead } from "../types/api";

const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED", "REJECTED"]);
const CANCELLABLE_STATUSES = new Set(["PLACED", "ACCEPTED"]);

const STATUS_BADGE: Record<string, string> = {
  PLACED: "bg-blue-50 text-blue-700 border-blue-200",
  ACCEPTED: "bg-indigo-50 text-indigo-700 border-indigo-200",
  REJECTED: "bg-rose-50 text-rose-700 border-rose-200",
  PREPARING: "bg-amber-50 text-amber-800 border-amber-200",
  READY_FOR_PICKUP: "bg-teal-50 text-teal-800 border-teal-200",
  OUT_FOR_DELIVERY: "bg-orange-50 text-orange-800 border-orange-200",
  DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CANCELLED: "bg-rose-50 text-rose-700 border-rose-200",
};

function dedupeOrdersById(list: OrderRead[]): OrderRead[] {
  const seen = new Set<string>();
  const out: OrderRead[] = [];
  for (const order of list) {
    if (!seen.has(order.id)) {
      seen.add(order.id);
      out.push(order);
    }
  }
  return out;
}

export function OrdersPage() {
  const { notify } = useToast();
  const [orders, setOrders] = useState<OrderRead[]>([]);
  const [notifications, setNotifications] = useState<OrderNotificationRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadOrders = useCallback(async (silent = false) => {
    if (!silent) setRefreshing(true);
    setError(null);
    try {
      const [list, notes] = await Promise.all([
        ordersApi.list(),
        ordersApi.notifications().catch(() => []),
      ]);
      setOrders(dedupeOrdersById(list));
      setNotifications(notes);
    } catch (err) {
      if (!silent) {
        setError(err instanceof ApiError ? err.message : "Could not load orders.");
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  const hasActiveOrder = orders.some((o) => !TERMINAL_STATUSES.has(o.status));

  // Poll every 3s only while at least one active order is progressing through the simulator.
  useEffect(() => {
    if (!hasActiveOrder) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        loadOrders(true);
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [hasActiveOrder, loadOrders]);

  async function handleCancel(orderId: string) {
    setCancellingId(orderId);
    try {
      const updated = await ordersApi.cancel(orderId);
      setOrders((prev) => prev.map((o) => (o.id === orderId ? updated : o)));
      notify("info", `Order ${orderId.slice(0, 8)} cancelled.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not cancel order.");
    } finally {
      setCancellingId(null);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <LoadingSpinner label="Loading your orders..." />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">Your Orders</h1>
          <p className="mt-0.5 text-sm text-stone-600">
            {hasActiveOrder ? (
              <span className="inline-flex items-center gap-1.5 text-emerald-700">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                Live order updates enabled (checking every 3s)
              </span>
            ) : (
              "Track past and active orders with persisted status transitions."
            )}
          </p>
        </div>

        <button
          type="button"
          disabled={refreshing}
          onClick={() => loadOrders(false)}
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {notifications.some((n) => !n.is_read) && (
        <div className="rounded-2xl border border-forest-200 bg-forest-50 p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-bold text-forest-800">
            <Bell className="h-4 w-4" />
            Order Updates
          </div>
          {notifications
            .filter((n) => !n.is_read)
            .slice(0, 5)
            .map((n) => (
              <div
                key={n.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-white px-3 py-2 text-xs text-ink"
              >
                <span>{n.message}</span>
                <button
                  type="button"
                  onClick={async () => {
                    await ordersApi.markNotificationRead(n.id).catch(() => undefined);
                    setNotifications((prev) =>
                      prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)),
                    );
                  }}
                  className="font-semibold text-forest-700 hover:underline"
                >
                  Dismiss
                </button>
              </div>
            ))}
        </div>
      )}

      {orders.length === 0 ? (
        <EmptyState
          title="No orders yet"
          description="Place your first order from a restaurant menu or through Genie AI."
          action={
            <Link
              to="/restaurants"
              className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
            >
              Browse restaurants
              <ArrowRight className="h-4 w-4" />
            </Link>
          }
        />
      ) : (
        <div className="space-y-4">
          {orders.map((order) => {
            const canCancel = CANCELLABLE_STATUSES.has(order.status);
            const badgeClass =
              STATUS_BADGE[order.status] ?? "bg-stone-100 text-stone-700 border-stone-200";
            return (
              <div
                key={order.id}
                className="space-y-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-stone-900">
                        {order.restaurant_name}
                      </h2>
                      <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[11px] text-stone-500">
                        {order.restaurant_id}
                      </span>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeClass}`}
                      >
                        {order.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-stone-400">
                      Order #{order.id}
                    </p>
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-stone-500">
                      <span>{new Date(order.created_at).toLocaleString()}</span>
                      {order.delivery_address && (
                        <span className="flex items-center gap-1">
                          <MapPin className="h-3.5 w-3.5" />
                          {order.delivery_address}
                        </span>
                      )}
                      {order.eta_minutes !== null && (
                        <span className="flex items-center gap-1 tabular-nums">
                          <Clock className="h-3.5 w-3.5" />
                          {order.eta_minutes} min ETA
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="text-right">
                    <p className="text-lg font-bold tabular-nums text-stone-900">
                      ₹{order.total_amount}
                    </p>
                    <p className="text-[11px] text-stone-500 tabular-nums">
                      Subtotal ₹{order.subtotal} + Fee ₹{order.delivery_fee}
                    </p>
                  </div>
                </div>

                <OrderTimeline status={order.status} />

                <div className="divide-y divide-stone-100 rounded-xl border border-stone-100 bg-stone-50/70">
                  {order.items.map((item) => (
                    <div
                      key={item.dish_id}
                      className="flex items-center justify-between px-3.5 py-2 text-xs"
                    >
                      <span className="text-stone-700">
                        {item.quantity} × <strong>{item.dish_name}</strong>{" "}
                        <span className="text-stone-400">(₹{item.unit_price})</span>
                      </span>
                      <span className="font-semibold tabular-nums text-stone-900">
                        ₹{item.line_total}
                      </span>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <p className="text-[11px] text-stone-500">
                    {canCancel
                      ? "Eligible for cancellation while PLACED or ACCEPTED."
                      : TERMINAL_STATUSES.has(order.status)
                        ? "Order reached a terminal state."
                        : "Cancellation locked once the restaurant starts preparing."}
                  </p>
                  {canCancel && (
                    <button
                      type="button"
                      disabled={cancellingId === order.id}
                      onClick={() => handleCancel(order.id)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-1.5 text-xs font-semibold text-rose-700 transition hover:bg-rose-100 disabled:opacity-60"
                    >
                      {cancellingId === order.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <XCircle className="h-3.5 w-3.5" />
                      )}
                      Cancel Order
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
