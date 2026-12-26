import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Clock,
  MapPin,
  Mic,
  Search,
  ShieldCheck,
  Sparkles,
  Store,
  Truck,
  Utensils,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { catalogApi } from "../api/catalog";
import { ApiError } from "../api/client";
import { ordersApi } from "../api/orders";
import { LoadingSpinner } from "../components/LoadingState";
import { OrderTimeline } from "../components/OrderTimeline";
import { RestaurantCard } from "../components/RestaurantCard";
import { CuisineArt } from "../components/ui/CuisineArt";
import { useAuth } from "../context/AuthContext";
import type { OrderRead, RestaurantListItem } from "../types/api";

const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

export function OverviewPage() {
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();

  const [query, setQuery] = useState("");
  const [restaurants, setRestaurants] = useState<RestaurantListItem[]>([]);
  const [orders, setOrders] = useState<OrderRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading) return;
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const restPromise = catalogApi.listRestaurants({ limit: 200 });
        const orderPromise = user ? ordersApi.list().catch(() => [] as OrderRead[]) : Promise.resolve([] as OrderRead[]);
        const [restRes, orderList] = await Promise.all([restPromise, orderPromise]);
        if (!active) return;
        setRestaurants(restRes.restaurants);
        setOrders(orderList);
      } catch (err) {
        if (active) {
          setRestaurants([]);
          setError(
            err instanceof ApiError
              ? err.message
              : "Could not load catalog overview right now.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [authLoading, user]);

  const categories = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of restaurants) {
      counts.set(r.cuisine, (counts.get(r.cuisine) ?? 0) + 1);
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);
  }, [restaurants]);

  const recommended = useMemo(() => {
    const open = restaurants.filter((r) => r.is_open);
    const cityMatches = user?.city
      ? open.filter((r) => r.city.toLowerCase() === user.city.toLowerCase())
      : [];
    const pool = cityMatches.length >= 3 ? cityMatches : open;
    return [...pool].sort((a, b) => b.rating - a.rating).slice(0, 6);
  }, [restaurants, user]);

  const activeOrder = useMemo(
    () => orders.find((o) => !TERMINAL_STATUSES.has(o.status)) ?? null,
    [orders],
  );

  const recentItems = useMemo(() => {
    const seen = new Set<string>();
    const out: Array<{ dish_id: string; dish_name: string; unit_price: number; restaurant_id: string; restaurant_name: string }> = [];
    for (const o of orders) {
      for (const i of o.items) {
        if (seen.has(i.dish_id)) continue;
        seen.add(i.dish_id);
        out.push({
          dish_id: i.dish_id,
          dish_name: i.dish_name,
          unit_price: i.unit_price,
          restaurant_id: o.restaurant_id,
          restaurant_name: o.restaurant_name,
        });
        if (out.length >= 4) return out;
      }
    }
    return out;
  }, [orders]);

  const recommendationLabel = useMemo(() => {
    if (user?.city && restaurants.some((r) => r.is_open && r.city.toLowerCase() === user.city.toLowerCase())) {
      return `Top-rated open in ${user.city}`;
    }
    return "Top-rated open restaurants";
  }, [restaurants, user]);

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    navigate(trimmed ? `/restaurants?search=${encodeURIComponent(trimmed)}` : "/restaurants");
  }

  return (
    <div className="space-y-8">
      {/* Hero / Personalized Welcome */}
      <section className="relative overflow-hidden rounded-3xl bg-forest-700 px-6 py-8 text-white shadow-elevated sm:px-8 sm:py-10">
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full opacity-15"
          viewBox="0 0 800 320"
          preserveAspectRatio="xMidYMid slice"
          aria-hidden="true"
        >
          <circle cx="710" cy="50" r="160" fill="none" stroke="#ECA06C" strokeWidth="2" />
          <circle cx="710" cy="50" r="105" fill="none" stroke="#FFFFFF" strokeWidth="1.5" />
          <circle cx="80" cy="290" r="110" fill="#286B57" />
        </svg>

        <div className="relative grid gap-6 lg:grid-cols-12 lg:items-center">
          <div className="space-y-4 lg:col-span-8">
            <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-forest-100">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1">
                <MapPin className="h-3.5 w-3.5 text-brand-300" />
                {user?.address
                  ? user.address
                  : user?.city
                    ? `City: ${user.city} (no delivery address saved)`
                    : "Explore 6 supported cities"}
              </span>
              {user && (
                <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-3 py-1">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-300" />
                  Profile: {user.diet.toUpperCase()}
                </span>
              )}
            </div>

            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl lg:text-4xl">
              {user
                ? `Welcome back, ${(user.full_name || "there").split(" ")[0]}.`
                : "Smart, safety-checked food ordering."}
            </h1>
            <p className="max-w-2xl text-sm leading-relaxed text-forest-100/90 sm:text-base">
              Discover real local menus filtered by your dietary profile, allergens, and budget — or talk directly to Genie AI using text or voice.
            </p>

            <form onSubmit={handleSearch} className="flex flex-col gap-2.5 pt-1 sm:flex-row">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search restaurants or dishes (e.g. Dosa, Biryani, Idli)..."
                  className="w-full rounded-xl border-0 bg-white py-3 pl-10 pr-4 text-sm text-ink shadow-sm placeholder:text-ink-subtle outline-none focus:ring-2 focus:ring-brand-400"
                />
              </div>
              <button type="submit" className="tg-btn-accent shrink-0 px-6 py-3">
                Explore
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>
          </div>

          {/* Genie AI Quick Card */}
          <div className="lg:col-span-4">
            <div className="rounded-2xl border border-white/15 bg-white/10 p-5 backdrop-blur-[2px]">
              <div className="flex items-center gap-2.5">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-500 text-white shadow-sm">
                  <Sparkles className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-sm font-bold text-white">Genie AI Assistant</h2>
                  <p className="text-[11px] text-forest-100">Gemini + MCP · Voice &amp; Text</p>
                </div>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-forest-100/90">
                “Find South Indian dosa under ₹200 in Chennai” or speak naturally in English / Telugu. Every order requires explicit confirmation.
              </p>
              <div className="mt-4 flex gap-2">
                <Link
                  to="/genie"
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-white px-3.5 py-2 text-xs font-semibold text-forest-800 transition hover:bg-forest-50"
                >
                  <Sparkles className="h-3.5 w-3.5 text-brand-500" />
                  Open Chat
                </Link>
                <Link
                  to="/genie"
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/25 px-3 py-2 text-xs font-semibold text-white transition hover:bg-white/10"
                  title="Use voice inside Genie AI"
                >
                  <Mic className="h-3.5 w-3.5" />
                  Voice
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Active Order Tracking Card */}
      {activeOrder && (
        <section className="tg-card p-5 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <Truck className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-base font-bold text-ink">Active Order</h2>
                <p className="text-xs text-ink-muted">
                  {activeOrder.restaurant_name} · #{activeOrder.id.slice(0, 8)} · ₹{activeOrder.total_amount}
                </p>
              </div>
            </div>
            <Link to="/track" className="tg-btn-secondary py-2 text-xs">
              Track Live
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <OrderTimeline status={activeOrder.status} />
        </section>
      )}

      {/* Food Category Shortcuts */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold tracking-tight text-ink">Browse by Cuisine</h2>
            <p className="text-xs text-ink-muted">Real categories counted from the live restaurant catalog</p>
          </div>
          <Link to="/categories" className="text-xs font-semibold text-forest-600 hover:underline">
            View all
          </Link>
        </div>

        {loading ? (
          <div className="flex justify-center py-8">
            <LoadingSpinner label="Loading categories..." />
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {categories.map(([cuisine, count]) => (
              <Link
                key={cuisine}
                to={`/restaurants?cuisine=${encodeURIComponent(cuisine)}`}
                className="tg-card-hover overflow-hidden text-left"
              >
                <CuisineArt cuisine={cuisine} compact className="h-16 w-full" />
                <div className="p-3">
                  <p className="truncate text-xs font-bold text-ink">{cuisine}</p>
                  <p className="mt-0.5 text-[11px] text-ink-subtle tabular-nums">
                    {count} {count === 1 ? "place" : "places"}
                  </p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* Recommended Restaurants */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold tracking-tight text-ink">{recommendationLabel}</h2>
            <p className="text-xs text-ink-muted">Ranked by actual dataset ratings among open restaurants</p>
          </div>
          <Link to="/restaurants" className="inline-flex items-center gap-1 text-xs font-semibold text-forest-600 hover:underline">
            All restaurants
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {loading ? (
          <div className="flex justify-center py-10">
            <LoadingSpinner label="Loading restaurants..." />
          </div>
        ) : error ? (
          <div className="tg-card p-8 text-center text-sm text-rose-700">
            {error}
          </div>
        ) : recommended.length === 0 ? (
          <div className="tg-card p-8 text-center text-sm text-ink-muted">
            <Store className="mx-auto mb-2 h-6 w-6 text-ink-subtle" />
            No open restaurants matched right now.
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {recommended.map((rest) => (
              <RestaurantCard key={rest.id} restaurant={rest} />
            ))}
          </div>
        )}
      </section>

      {/* Recently Ordered Items (only if user has real order history) */}
      {user && recentItems.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-ink">Recently Ordered</h2>
              <p className="text-xs text-ink-muted">Items from your actual order history</p>
            </div>
            <Link to="/orders" className="text-xs font-semibold text-forest-600 hover:underline">
              Order history
            </Link>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {recentItems.map((item) => (
              <Link
                key={item.dish_id}
                to={`/restaurants/${item.restaurant_id}`}
                className="tg-card-hover flex flex-col justify-between p-4"
              >
                <div className="flex items-start gap-2.5">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-forest-50 text-forest-600">
                    <Utensils className="h-4 w-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-bold text-ink">{item.dish_name}</p>
                    <p className="truncate text-xs text-ink-muted">{item.restaurant_name}</p>
                  </div>
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-line pt-2.5 text-xs">
                  <span className="font-bold tabular-nums text-ink">₹{item.unit_price}</span>
                  <span className="inline-flex items-center gap-1 font-medium text-forest-600">
                    <Clock className="h-3 w-3" />
                    View menu
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
