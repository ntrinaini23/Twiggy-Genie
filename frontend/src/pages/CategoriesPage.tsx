import { useEffect, useMemo, useState } from "react";
import { ArrowRight, MapPin } from "lucide-react";
import { Link } from "react-router-dom";
import { catalogApi } from "../api/catalog";
import { ApiError } from "../api/client";
import { EmptyState, LoadingSpinner } from "../components/LoadingState";
import { CuisineArt } from "../components/ui/CuisineArt";
import { useAuth } from "../context/AuthContext";
import type { RestaurantListItem } from "../types/api";

export function CategoriesPage() {
  const { loading: authLoading } = useAuth();
  const [restaurants, setRestaurants] = useState<RestaurantListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading) return;
    let active = true;
    setLoading(true);
    setError(null);
    catalogApi
      .listRestaurants({ limit: 200 })
      .then((res) => {
        if (active) setRestaurants(res.restaurants);
      })
      .catch((err) => {
        if (active) {
          setRestaurants([]);
          setError(err instanceof ApiError ? err.message : "Could not load food categories.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [authLoading]);

  const categories = useMemo(() => {
    const map = new Map<
      string,
      { cuisine: string; total: number; open: number; cities: Set<string>; minPrice: number | null }
    >();
    for (const r of restaurants) {
      let entry = map.get(r.cuisine);
      if (!entry) {
        entry = { cuisine: r.cuisine, total: 0, open: 0, cities: new Set(), minPrice: null };
        map.set(r.cuisine, entry);
      }
      entry.total += 1;
      if (r.is_open) entry.open += 1;
      entry.cities.add(r.city);
      if (r.min_dish_price !== null) {
        entry.minPrice = entry.minPrice === null ? r.min_dish_price : Math.min(entry.minPrice, r.min_dish_price);
      }
    }
    return Array.from(map.values()).sort((a, b) => b.total - a.total);
  }, [restaurants]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-ink">Food Categories</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Explore all cuisines available across our real restaurant catalog.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex min-h-[35vh] items-center justify-center">
          <LoadingSpinner label="Loading cuisine categories..." />
        </div>
      ) : error ? null : categories.length === 0 ? (
        <EmptyState title="No categories found" description="No restaurants were returned by the catalog API." />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {categories.map((cat) => (
            <Link
              key={cat.cuisine}
              to={`/restaurants?cuisine=${encodeURIComponent(cat.cuisine)}`}
              className="tg-card-hover group overflow-hidden"
            >
              <CuisineArt cuisine={cat.cuisine} className="h-28 w-full" />
              <div className="p-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold text-ink group-hover:text-forest-600">
                      {cat.cuisine}
                    </h2>
                    <p className="mt-0.5 text-xs text-ink-muted tabular-nums">
                      {cat.open} open · {cat.total} total restaurants
                    </p>
                  </div>
                  <ArrowRight className="h-4 w-4 shrink-0 text-ink-subtle transition group-hover:translate-x-0.5 group-hover:text-forest-600" />
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-line pt-3 text-xs text-ink-muted">
                  <span className="flex items-center gap-1">
                    <MapPin className="h-3.5 w-3.5 text-forest-500" />
                    {cat.cities.size} {cat.cities.size === 1 ? "city" : "cities"}
                  </span>
                  {cat.minPrice !== null && (
                    <span className="font-semibold tabular-nums text-ink">
                      from ₹{cat.minPrice}
                    </span>
                  )}
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
