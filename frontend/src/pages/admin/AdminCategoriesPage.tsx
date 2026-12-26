import { useEffect, useState } from "react";
import { Grid2x2, RefreshCw } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import type { AdminCategoriesResponse } from "../../types/api";

export function AdminCategoriesPage() {
  const [data, setData] = useState<AdminCategoriesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setData(await adminApi.categories());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load categories.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <AdminLayout
      title="Categories Management"
      subtitle="Live restaurant cuisines and dish categories counted directly from SQLite"
      actions={
        <button type="button" onClick={load} className="tg-btn-secondary py-2 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      {error && (
        <div className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="flex justify-center py-14">
          <LoadingSpinner label="Loading categories..." />
        </div>
      ) : (
        data && (
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="tg-card p-5 space-y-4">
              <div className="flex items-center gap-2">
                <Grid2x2 className="h-4 w-4 text-forest-600" />
                <h2 className="text-sm font-bold text-ink">
                  Restaurant Cuisines ({data.cuisines.length})
                </h2>
              </div>
              <div className="divide-y divide-line">
                {data.cuisines.map((c) => (
                  <div key={c.name} className="flex items-center justify-between py-2.5 text-xs">
                    <span className="font-semibold text-ink">{c.name}</span>
                    <span className="rounded-full bg-forest-50 px-2.5 py-0.5 font-bold tabular-nums text-forest-700">
                      {c.count} restaurants
                    </span>
                  </div>
                ))}
              </div>
            </section>

            <section className="tg-card p-5 space-y-4">
              <div className="flex items-center gap-2">
                <Grid2x2 className="h-4 w-4 text-brand-600" />
                <h2 className="text-sm font-bold text-ink">
                  Dish Categories ({data.dish_categories.length})
                </h2>
              </div>
              <div className="divide-y divide-line">
                {data.dish_categories.map((c) => (
                  <div key={c.name} className="flex items-center justify-between py-2.5 text-xs">
                    <span className="font-semibold text-ink">{c.name}</span>
                    <span className="rounded-full bg-brand-50 px-2.5 py-0.5 font-bold tabular-nums text-brand-700">
                      {c.count} dishes
                    </span>
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-ink-subtle">
                Dish categories are assigned by restaurant managers inside Menu Management on{" "}
                <code className="font-mono">/restaurant/dashboard</code>.
              </p>
            </section>
          </div>
        )
      )}
    </AdminLayout>
  );
}
