import { useEffect, useState } from "react";
import { RotateCcw, Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { catalogApi } from "../api/catalog";
import { ApiError } from "../api/client";
import { CardSkeletonGrid, EmptyState } from "../components/LoadingState";
import { RestaurantCard } from "../components/RestaurantCard";
import { useAuth } from "../context/AuthContext";
import type { RestaurantListItem } from "../types/api";

export function RestaurantsPage() {
  const { user, loading: authLoading } = useAuth();
  const [searchParams] = useSearchParams();

  const [restaurants, setRestaurants] = useState<RestaurantListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Derived strictly from real backend data (never hardcoded fake options)
  const [cities, setCities] = useState<string[]>([]);
  const [cuisines, setCuisines] = useState<string[]>([]);

  const [search, setSearch] = useState(() => searchParams.get("search") ?? "");
  const [city, setCity] = useState(() => searchParams.get("city") ?? "");
  const [cuisine, setCuisine] = useState(() => searchParams.get("cuisine") ?? "");

  useEffect(() => {
    const qpSearch = searchParams.get("search");
    const qpCuisine = searchParams.get("cuisine");
    const qpCity = searchParams.get("city");
    if (qpSearch !== null) setSearch(qpSearch);
    if (qpCuisine !== null) setCuisine(qpCuisine);
    if (qpCity !== null) setCity(qpCity);
  }, [searchParams]);
  const [vegetarian, setVegetarian] = useState(false);
  const [jainFriendly, setJainFriendly] = useState(false);
  const [openOnly, setOpenOnly] = useState(false);
  const [minRating, setMinRating] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [showFilters, setShowFilters] = useState(true);

  useEffect(() => {
    if (authLoading) return;
    let active = true;
    catalogApi
      .listRestaurants({ limit: 200 })
      .then((res) => {
        if (!active) return;
        const cSet = Array.from(new Set(res.restaurants.map((r) => r.city))).sort();
        const cuSet = Array.from(new Set(res.restaurants.map((r) => r.cuisine))).sort();
        setCities(cSet);
        setCuisines(cuSet);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [authLoading]);

  useEffect(() => {
    if (authLoading) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await catalogApi.listRestaurants({
          city: city.trim() || undefined,
          cuisine: cuisine || undefined,
          search: search.trim() || undefined,
          vegetarian: vegetarian || undefined,
          jain_friendly: jainFriendly || undefined,
          open_only: openOnly || undefined,
          min_rating: minRating ? Number(minRating) : undefined,
          max_price: maxPrice ? Number(maxPrice) : undefined,
          max_eta: maxEta ? Number(maxEta) : undefined,
          limit: 120,
        });
        if (!active) return;
        setRestaurants(res.restaurants);
        setTotal(res.total);
        setNote(res.note);
      } catch (err) {
        if (!active) return;
        setError(err instanceof ApiError ? err.message : "Failed to load restaurants.");
        setRestaurants([]);
        setTotal(0);
      } finally {
        if (active) setLoading(false);
      }
    }, 180);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [authLoading, city, cuisine, search, vegetarian, jainFriendly, openOnly, minRating, maxPrice, maxEta]);

  function resetFilters() {
    setSearch("");
    setCity("");
    setCuisine("");
    setVegetarian(false);
    setJainFriendly(false);
    setOpenOnly(false);
    setMinRating("");
    setMaxPrice("");
    setMaxEta("");
  }

  const hasCoords = Boolean(user && user.lat !== null && user.lng !== null);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">
            Discover Restaurants
          </h1>
          <p className="mt-1 text-sm text-stone-600">
            Live catalog of seeded restaurants with server-enforced diet, price, and distance-based
            ETA filters.
          </p>
        </div>
        <Link
          to="/genie"
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-stone-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-stone-800"
        >
          <Sparkles className="h-4 w-4 text-brand-400" />
          Ask Genie AI
        </Link>
      </div>

      {/* Search + filter bar */}
      <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search restaurant name or cuisine..."
              className="w-full rounded-xl border border-stone-300 py-2.5 pl-10 pr-4 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setShowFilters((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              <SlidersHorizontal className="h-4 w-4" />
              Filters
            </button>
            <button
              type="button"
              onClick={resetFilters}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm font-medium text-stone-600 hover:bg-stone-50"
            >
              <RotateCcw className="h-4 w-4" />
              Reset
            </button>
          </div>
        </div>

        {showFilters && (
          <div className="mt-4 grid grid-cols-2 gap-3 border-t border-stone-100 pt-4 sm:grid-cols-3 lg:grid-cols-5">
            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-stone-500">
                City
              </label>
              <input
                list="city-options"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="All cities"
                className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm outline-none focus:border-brand-500"
              />
              <datalist id="city-options">
                {cities.map((c) => (
                  <option key={c} value={c} />
                ))}
              </datalist>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-stone-500">
                Cuisine
              </label>
              <select
                value={cuisine}
                onChange={(e) => setCuisine(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand-500"
              >
                <option value="">All cuisines</option>
                {cuisines.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-stone-500">
                Min Rating
              </label>
              <select
                value={minRating}
                onChange={(e) => setMinRating(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand-500"
              >
                <option value="">Any rating</option>
                <option value="3.5">3.5+</option>
                <option value="4.0">4.0+</option>
                <option value="4.5">4.5+</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-stone-500">
                Max Dish Price (₹)
              </label>
              <input
                type="number"
                min={1}
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="e.g. 300"
                className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm outline-none focus:border-brand-500"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-stone-500">
                Max ETA (min)
              </label>
              <input
                type="number"
                min={1}
                value={maxEta}
                onChange={(e) => setMaxEta(e.target.value)}
                placeholder={hasCoords ? "e.g. 30" : "Set coords in Profile"}
                className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm outline-none focus:border-brand-500"
              />
            </div>

            <div className="col-span-2 flex flex-wrap items-center gap-2 pt-1 sm:col-span-3 lg:col-span-5">
              <button
                type="button"
                onClick={() => setOpenOnly((v) => !v)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                  openOnly
                    ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                    : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100"
                }`}
              >
                Open now only
              </button>
              <button
                type="button"
                onClick={() => setVegetarian((v) => !v)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                  vegetarian
                    ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                    : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100"
                }`}
              >
                Vegetarian options
              </button>
              <button
                type="button"
                onClick={() => setJainFriendly((v) => !v)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                  jainFriendly
                    ? "border-amber-500 bg-amber-50 text-amber-800"
                    : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100"
                }`}
              >
                Jain-friendly
              </button>

              {!hasCoords && (
                <Link
                  to="/profile"
                  className="ml-auto text-xs font-medium text-brand-700 hover:underline"
                >
                  Add coordinates in Profile to enable live ETA
                </Link>
              )}
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {!loading && !error && (
        <div className="flex items-center justify-between text-xs text-stone-500">
          <span>
            Showing <strong className="text-stone-900">{restaurants.length}</strong> of{" "}
            <strong className="text-stone-900">{total}</strong> restaurants
          </span>
        </div>
      )}

      {loading ? (
        <CardSkeletonGrid count={6} />
      ) : error ? null : restaurants.length === 0 ? (
        <EmptyState
          title="No matching restaurants found"
          description={note || "Try clearing or relaxing one of your filters."}
          action={
            <button
              type="button"
              onClick={resetFilters}
              className="rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700"
            >
              Reset filters
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {restaurants.map((r) => (
            <RestaurantCard key={r.id} restaurant={r} />
          ))}
        </div>
      )}
    </div>
  );
}
