import { useCallback, useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import type { AdminCustomerDetail, AdminCustomerRead } from "../../types/api";

export function AdminCustomersPage() {
  const [customers, setCustomers] = useState<AdminCustomerRead[]>([]);
  const [search, setSearch] = useState("");
  const [includeEval, setIncludeEval] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminCustomerDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setCustomers(
        await adminApi.customers({
          includeEval,
          search: search.trim() || undefined,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load customers.");
    } finally {
      setLoading(false);
    }
  }, [includeEval, search]);

  useEffect(() => {
    const t = window.setTimeout(() => load(), 180);
    return () => window.clearTimeout(t);
  }, [load]);

  async function openDetail(id: string) {
    setDetailLoading(true);
    try {
      setDetail(await adminApi.customerDetail(id));
    } catch {
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }

  return (
    <AdminLayout
      title="Customer Management"
      subtitle="Restricted view of registered accounts, dietary profiles, and order history"
    >
      <div className="space-y-5">
        <div className="tg-card flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name, email, or city..."
              className="tg-input py-2 pl-9"
            />
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink-muted">
            <input
              type="checkbox"
              checked={includeEval}
              onChange={(e) => setIncludeEval(e.target.checked)}
            />
            Include evaluation users
          </label>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading customers..." />
            </div>
          ) : customers.length === 0 ? (
            <p className="py-12 text-center text-sm text-ink-muted">No matching customers found.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-4 py-3">Customer</th>
                    <th className="px-4 py-3">City</th>
                    <th className="px-4 py-3">Diet / Role</th>
                    <th className="px-4 py-3">Allergens</th>
                    <th className="px-4 py-3 text-center">Orders</th>
                    <th className="px-4 py-3 text-right">Total Spent</th>
                    <th className="px-4 py-3 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {customers.map((c) => (
                    <tr key={c.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-ink">{c.full_name}</p>
                        <p className="text-[11px] text-ink-subtle">{c.email}</p>
                      </td>
                      <td className="px-4 py-3 text-ink-muted">{c.city}</td>
                      <td className="px-4 py-3">
                        <span className="rounded-full bg-forest-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-forest-700">
                          {c.diet}
                        </span>
                        {c.role === "admin" && (
                          <span className="ml-1 rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-brand-700">
                            Admin
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {c.allergens.length > 0 ? c.allergens.join(", ") : "None"}
                      </td>
                      <td className="px-4 py-3 text-center tabular-nums font-medium">{c.order_count}</td>
                      <td className="px-4 py-3 text-right font-bold tabular-nums text-ink">₹{c.total_spent}</td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => openDetail(c.id)}
                          className="rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink hover:bg-canvas"
                        >
                          View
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

      {(detail || detailLoading) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <div className="tg-card max-h-[90vh] w-full max-w-2xl overflow-y-auto p-6">
            {detailLoading && !detail ? (
              <div className="flex justify-center py-10">
                <LoadingSpinner label="Loading customer details..." />
              </div>
            ) : detail ? (
              <>
                <div className="flex items-start justify-between">
                  <div>
                    <h2 className="text-lg font-bold text-ink">{detail.full_name}</h2>
                    <p className="text-xs text-ink-muted">{detail.email} · Registered {new Date(detail.created_at).toLocaleDateString()}</p>
                  </div>
                  <button type="button" onClick={() => setDetail(null)} className="rounded-lg p-1 text-ink-muted hover:bg-canvas">
                    <X className="h-5 w-5" />
                  </button>
                </div>

                <div className="mt-4 grid gap-3 text-xs sm:grid-cols-3">
                  <div className="rounded-xl bg-canvas p-3">
                    <span className="text-ink-subtle">Diet</span>
                    <p className="mt-0.5 font-bold uppercase text-ink">{detail.diet}</p>
                  </div>
                  <div className="rounded-xl bg-canvas p-3">
                    <span className="text-ink-subtle">Orders</span>
                    <p className="mt-0.5 font-bold tabular-nums text-ink">{detail.order_count}</p>
                  </div>
                  <div className="rounded-xl bg-canvas p-3">
                    <span className="text-ink-subtle">Lifetime Spend</span>
                    <p className="mt-0.5 font-bold tabular-nums text-ink">₹{detail.total_spent}</p>
                  </div>
                </div>

                <div className="mt-3 rounded-xl bg-canvas p-3 text-xs">
                  <span className="text-ink-subtle">Saved Address</span>
                  <p className="mt-0.5 text-ink">{detail.address || "No delivery address saved"}</p>
                </div>

                <h3 className="mt-5 mb-2 text-xs font-bold uppercase tracking-wider text-ink-subtle">
                  Order History
                </h3>
                {detail.orders.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-line-strong py-6 text-center text-xs text-ink-muted">
                    No orders placed by this customer yet.
                  </p>
                ) : (
                  <div className="divide-y divide-line rounded-xl border border-line text-xs">
                    {detail.orders.map((o) => (
                      <div key={o.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                        <div>
                          <p className="font-semibold text-ink">
                            {o.restaurant_name} <span className="font-mono text-[10px] text-ink-subtle">#{o.id.slice(0, 8)}</span>
                          </p>
                          <p className="text-[11px] text-ink-muted">
                            {new Date(o.created_at).toLocaleString()} · {o.status}
                          </p>
                        </div>
                        <span className="font-bold tabular-nums text-ink">₹{o.total_amount}</span>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : null}
          </div>
        </div>
      )}
    </AdminLayout>
  );
}
