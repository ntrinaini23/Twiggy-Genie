import { useEffect, useState } from "react";
import {
  Activity,
  Clock,
  IndianRupee,
  Info,
  Package,
  RefreshCw,
  Store,
  Users,
} from "lucide-react";
import { Link } from "react-router-dom";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import {
  HorizontalBarList,
  StatusDonutChart,
  TrendBarChart,
} from "../../components/ui/Charts";
import type { AdminOverviewResponse } from "../../types/api";

export function AdminOverviewPage() {
  const [data, setData] = useState<AdminOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setData(await adminApi.overview());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load admin overview.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const kpis = data?.kpis;

  return (
    <AdminLayout
      title="Operations Overview"
      subtitle="Live database metrics across orders, revenue, customers, and restaurants"
      actions={
        <button type="button" onClick={load} className="tg-btn-secondary py-2 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="flex min-h-[45vh] items-center justify-center">
          <LoadingSpinner label="Loading real database metrics..." />
        </div>
      ) : data && kpis ? (
        <div className="space-y-6">
          {/* KPI Row */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <KpiCard
              label="Total Restaurants"
              value={String(kpis.total_restaurants)}
              sub={`${kpis.open_restaurants} open · ${kpis.total_dishes} dishes`}
              icon={Store}
            />
            <Link to="/admin/approvals" className="block transition hover:-translate-y-0.5">
              <KpiCard
                label="Pending Approvals"
                value={String(kpis.pending_approvals ?? 0)}
                sub="Awaiting admin review"
                icon={Clock}
                accent={(kpis.pending_approvals ?? 0) > 0}
              />
            </Link>
            <KpiCard
              label="Customers"
              value={String(kpis.total_customers)}
              sub={`${kpis.total_eval_users} eval sessions`}
              icon={Users}
            />
            <KpiCard
              label="Total Orders"
              value={String(kpis.total_orders)}
              sub={`${kpis.delivered_orders} delivered · ${kpis.cancelled_orders} cancelled`}
              icon={Package}
            />
            <KpiCard
              label="Active Orders"
              value={String(kpis.active_orders)}
              sub="Placed to On the way"
              icon={Activity}
            />
            <KpiCard
              label="Platform Revenue"
              value={`₹${kpis.total_revenue.toLocaleString("en-IN")}`}
              sub="Non-cancelled orders"
              icon={IndianRupee}
              accent
            />
          </div>

          {/* Charts Row */}
          <div className="grid gap-6 lg:grid-cols-12">
            <section className="tg-card p-5 lg:col-span-7">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-bold text-ink">Revenue Trend</h2>
                  <p className="text-xs text-ink-muted">Daily non-cancelled order totals from SQLite</p>
                </div>
                <Link to="/admin/analytics" className="text-xs font-semibold text-forest-600 hover:underline">
                  Full analytics
                </Link>
              </div>
              <TrendBarChart data={data.revenue_trends} metric="revenue" />
            </section>

            <section className="tg-card p-5 lg:col-span-5">
              <div className="mb-3">
                <h2 className="text-sm font-bold text-ink">Order Status Distribution</h2>
                <p className="text-xs text-ink-muted">Live breakdown across all recorded orders</p>
              </div>
              <StatusDonutChart data={data.status_distribution} />
            </section>
          </div>

          {/* Popular Dishes & Top Restaurants */}
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="tg-card p-5">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-bold text-ink">Popular Dishes</h2>
                <Link to="/admin/menu" className="text-xs font-semibold text-forest-600 hover:underline">
                  Manage menu
                </Link>
              </div>
              <HorizontalBarList
                items={data.popular_dishes.map((d) => ({
                  label: d.dish_name,
                  sublabel: d.restaurant_name,
                  value: d.quantity_sold,
                  valueLabel: `${d.quantity_sold} sold · ₹${d.revenue}`,
                  color: "bg-brand-500",
                }))}
                emptyLabel="No dishes have been sold in non-cancelled orders yet."
              />
            </section>

            <section className="tg-card p-5">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-bold text-ink">Top-Performing Restaurants</h2>
                <Link to="/admin/restaurants" className="text-xs font-semibold text-forest-600 hover:underline">
                  Manage restaurants
                </Link>
              </div>
              <HorizontalBarList
                items={data.top_restaurants.map((r) => ({
                  label: r.name,
                  sublabel: `${r.city} · ★ ${r.rating.toFixed(1)}`,
                  value: Math.max(r.revenue, r.order_count),
                  valueLabel: `${r.order_count} ${r.order_count === 1 ? "order" : "orders"} · ₹${r.revenue}`,
                  color: "bg-forest-600",
                }))}
                emptyLabel="No restaurant order data recorded yet."
              />
            </section>
          </div>

          {/* Recent Orders */}
          <section className="tg-card overflow-hidden">
            <div className="flex items-center justify-between border-b border-line px-5 py-4">
              <h2 className="text-sm font-bold text-ink">Recent Orders</h2>
              <Link to="/admin/orders" className="text-xs font-semibold text-forest-600 hover:underline">
                View all orders
              </Link>
            </div>
            {data.recent_orders.length === 0 ? (
              <p className="px-5 py-8 text-center text-xs text-ink-muted">No orders recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    <tr>
                      <th className="px-5 py-3">Order</th>
                      <th className="px-5 py-3">Customer</th>
                      <th className="px-5 py-3">Restaurant</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3 text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.recent_orders.map((o) => (
                      <tr key={o.id} className="hover:bg-canvas/50">
                        <td className="px-5 py-3 font-mono text-[11px] text-ink-muted">
                          #{o.id.slice(0, 8)}
                        </td>
                        <td className="px-5 py-3">
                          <p className="font-semibold text-ink">{o.customer_name}</p>
                          <p className="text-[11px] text-ink-subtle">{o.customer_email}</p>
                        </td>
                        <td className="px-5 py-3 text-ink">
                          {o.restaurant_name} <span className="text-ink-subtle">({o.restaurant_city})</span>
                        </td>
                        <td className="px-5 py-3">
                          <span className="rounded-full bg-forest-50 px-2.5 py-0.5 text-[11px] font-semibold text-forest-700">
                            {o.status}
                          </span>
                        </td>
                        <td className="px-5 py-3 text-right font-bold tabular-nums text-ink">
                          ₹{o.total_amount}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Honest Missing Backend Features Callout */}
          {data.missing_features.length > 0 && (
            <div className="flex items-start gap-3 rounded-2xl border border-line bg-surface p-4 text-xs text-ink-muted">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-forest-600" />
              <div className="space-y-1">
                <p className="font-semibold text-ink">Data Scope &amp; Unsupported Features</p>
                <ul className="list-disc pl-4 space-y-0.5">
                  {data.missing_features.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </div>
      ) : null}
    </AdminLayout>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon: Icon,
  accent,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ComponentType<{ className?: string }>;
  accent?: boolean;
}) {
  return (
    <div className="tg-card p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink-muted">{label}</span>
        <div
          className={`flex h-8 w-8 items-center justify-center rounded-xl ${
            accent ? "bg-brand-50 text-brand-600" : "bg-forest-50 text-forest-600"
          }`}
        >
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <p className="mt-2 text-2xl font-bold tabular-nums tracking-tight text-ink">{value}</p>
      <p className="mt-1 text-[11px] text-ink-subtle">{sub}</p>
    </div>
  );
}
