import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import {
  HorizontalBarList,
  StatusDonutChart,
  TrendBarChart,
} from "../../components/ui/Charts";
import type { AdminAnalyticsResponse } from "../../types/api";

const RANGES = [
  { label: "7 days", days: 7, allTime: false },
  { label: "30 days", days: 30, allTime: false },
  { label: "90 days", days: 90, allTime: false },
  { label: "All time", days: undefined, allTime: true },
];

export function AdminAnalyticsPage() {
  const [rangeIdx, setRangeIdx] = useState(1);
  const [data, setData] = useState<AdminAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const r = RANGES[rangeIdx];
    let active = true;
    setLoading(true);
    setError(null);
    adminApi
      .analytics({ days: r.days, allTime: r.allTime })
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Could not load analytics.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [rangeIdx]);

  function exportCsvReport() {
    if (!data) return;
    const rows: string[] = ["section,label,orders_or_qty,revenue_inr"];
    for (const t of data.trends) {
      rows.push(`daily_trend,${t.date},${t.orders},${t.revenue}`);
    }
    for (const r of data.restaurant_performance) {
      rows.push(`restaurant,"${r.name.replace(/"/g, '""')}",${r.order_count},${r.revenue}`);
    }
    for (const d of data.popular_dishes) {
      rows.push(`popular_dish,"${d.dish_name.replace(/"/g, '""')}",${d.quantity_sold},${d.revenue}`);
    }
    const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `twiggy-platform-report-${RANGES[rangeIdx].label.replace(/\s+/g, "-")}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <AdminLayout
      title="Analytics & Reports"
      subtitle="Revenue, order volume, status breakdown, and customer growth from live SQLite records"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-line-strong bg-white p-1 text-xs">
            {RANGES.map((r, idx) => (
              <button
                key={r.label}
                type="button"
                onClick={() => setRangeIdx(idx)}
                className={`rounded-lg px-2.5 py-1 font-medium transition ${
                  idx === rangeIdx ? "bg-forest-600 text-white" : "text-ink-muted hover:text-ink"
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={!data}
            onClick={exportCsvReport}
            className="tg-btn-secondary py-2 text-xs disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </button>
        </div>
      }
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="flex min-h-[45vh] items-center justify-center">
          <LoadingSpinner label="Calculating analytics..." />
        </div>
      ) : data ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="tg-card p-5">
              <p className="text-xs font-medium text-ink-muted">Period Revenue</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-ink">
                ₹{data.total_revenue.toLocaleString("en-IN")}
              </p>
            </div>
            <div className="tg-card p-5">
              <p className="text-xs font-medium text-ink-muted">Period Orders</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-ink">{data.total_orders}</p>
            </div>
            <div className="tg-card p-5">
              <p className="text-xs font-medium text-ink-muted">Average Order Value</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-ink">
                {data.average_order_value !== null
                  ? `₹${data.average_order_value.toLocaleString("en-IN")}`
                  : "N/A"}
              </p>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="tg-card p-5">
              <h2 className="mb-3 text-sm font-bold text-ink">Revenue Over Time</h2>
              <TrendBarChart data={data.trends} metric="revenue" />
            </section>
            <section className="tg-card p-5">
              <h2 className="mb-3 text-sm font-bold text-ink">Order Volume Over Time</h2>
              <TrendBarChart data={data.trends} metric="orders" />
            </section>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="tg-card p-5">
              <h2 className="mb-3 text-sm font-bold text-ink">Orders by Status</h2>
              <StatusDonutChart data={data.status_distribution} />
            </section>
            <section className="tg-card p-5">
              <h2 className="mb-3 text-sm font-bold text-ink">Customer Signups</h2>
              <TrendBarChart
                data={data.customer_signups}
                metric="orders"
                emptyLabel="No non-eval customer signups in this period."
              />
            </section>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="tg-card p-5">
              <h2 className="mb-4 text-sm font-bold text-ink">Popular Dishes</h2>
              <HorizontalBarList
                items={data.popular_dishes.map((d) => ({
                  label: d.dish_name,
                  sublabel: d.restaurant_name,
                  value: d.quantity_sold,
                  valueLabel: `${d.quantity_sold} sold · ₹${d.revenue}`,
                  color: "bg-brand-500",
                }))}
                emptyLabel="No dishes sold in this period."
              />
            </section>
            <section className="tg-card p-5">
              <h2 className="mb-4 text-sm font-bold text-ink">Restaurant Performance</h2>
              <HorizontalBarList
                items={data.restaurant_performance.map((r) => ({
                  label: r.name,
                  sublabel: `${r.city} · ${r.cuisine}`,
                  value: Math.max(r.revenue, r.order_count),
                  valueLabel: `${r.order_count} ${r.order_count === 1 ? "order" : "orders"} · ₹${r.revenue}`,
                  color: "bg-forest-600",
                }))}
                emptyLabel="No restaurant orders in this period."
              />
            </section>
          </div>
        </div>
      ) : null}
    </AdminLayout>
  );
}
