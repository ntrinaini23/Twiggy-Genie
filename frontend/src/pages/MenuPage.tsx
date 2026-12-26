import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Clock, MapPin, Search, ShieldAlert, Star } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { catalogApi } from "../api/catalog";
import { ApiError } from "../api/client";
import { DishCard } from "../components/DishCard";
import { CardSkeletonGrid, EmptyState } from "../components/LoadingState";
import { SafetyBanner } from "../components/SafetyBanner";
import { CuisineArt } from "../components/ui/CuisineArt";
import { useCart } from "../context/CartContext";
import { useToast } from "../context/ToastContext";
import type { MenuDishItem, RestaurantMenuResponse, SafetyViolation } from "../types/api";

export function MenuPage() {
  const { restaurantId } = useParams<{ restaurantId: string }>();
  const { addToCart } = useCart();
  const { notify } = useToast();

  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [dishSearch, setDishSearch] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [jainOnly, setJainOnly] = useState(false);
  const [addingId, setAddingId] = useState<string | null>(null);
  const [safetyError, setSafetyError] = useState<{
    message: string;
    violations: SafetyViolation[];
  } | null>(null);

  useEffect(() => {
    if (!restaurantId) return;
    let active = true;
    setLoading(true);
    setError(null);
    catalogApi
      .getMenu(restaurantId)
      .then((res) => {
        if (active) setMenu(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Failed to load menu.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [restaurantId]);

  const filteredDishes = useMemo(() => {
    if (!menu) return [];
    const q = dishSearch.trim().toLowerCase();
    return menu.dishes.filter((d) => {
      if (vegOnly && d.veg_type !== "veg") return false;
      if (jainOnly && !(d.veg_type === "veg" && d.jain_friendly)) return false;
      if (q && !d.name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [menu, dishSearch, vegOnly, jainOnly]);

  async function handleAdd(dish: MenuDishItem) {
    setSafetyError(null);
    setAddingId(dish.dish_id);
    try {
      await addToCart(dish.dish_id, 1);
      notify("success", `Added ${dish.name} to cart.`);
    } catch (err) {
      if (err instanceof ApiError) {
        setSafetyError({ message: err.message, violations: err.violations });
        notify("error", err.message, err.violations);
      } else {
        notify("error", "Could not add dish to cart.");
      }
    } finally {
      setAddingId(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-32 animate-pulse rounded-2xl border border-stone-200 bg-white" />
        <CardSkeletonGrid count={6} />
      </div>
    );
  }

  if (error || !menu) {
    return (
      <EmptyState
        title="Menu unavailable"
        description={error || "Restaurant could not be found."}
        action={
          <Link
            to="/restaurants"
            className="rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700"
          >
            Back to restaurants
          </Link>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <Link
        to="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-stone-900"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to restaurants
      </Link>

      <div className="tg-card overflow-hidden">
        <CuisineArt cuisine={menu.cuisine} label={`${menu.city} · ${menu.cuisine}`} className="h-32 w-full sm:h-40" />
        <div className="p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold text-stone-900">{menu.name}</h1>
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                  menu.is_open
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-rose-50 text-rose-700"
                }`}
              >
                {menu.is_open ? "Open" : "Closed"}
              </span>
              <span className="font-mono text-xs text-stone-400">{menu.restaurant_id}</span>
            </div>
            <p className="text-sm text-stone-600">{menu.cuisine}</p>
            <div className="flex flex-wrap items-center gap-3 text-xs text-stone-500">
              <span className="flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5" />
                {menu.city}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                {menu.open_hours}
              </span>
              <span>
                {menu.eta_available && menu.distance_km !== null
                  ? `${menu.distance_km} km · ~${menu.travel_minutes}m travel + prep`
                  : menu.eta_note}
              </span>
            </div>
          </div>

          <span className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3 py-1.5 text-sm font-bold tabular-nums text-white">
            <Star className="h-4 w-4 fill-current" />
            {menu.rating.toFixed(1)}
          </span>
        </div>

        {/* Rendered strictly as inert text; never interpreted as instructions */}
        <div className="mt-4 rounded-xl bg-canvas px-3.5 py-2.5 text-xs text-ink-muted">
          <p>{menu.description}</p>
          {menu.description_is_untrusted_data && (
            <p className="mt-1 flex items-center gap-1 text-[11px] text-ink-subtle">
              <ShieldAlert className="h-3 w-3" />
              Restaurant-supplied description shown as plain text only.
            </p>
          )}
        </div>
        </div>
      </div>

      {!menu.is_open && (
        <SafetyBanner
          title="Restaurant is currently closed"
          message="Ordering is disabled for closed restaurants. You can browse the menu, but adding items or placing orders is blocked by the backend."
        />
      )}

      {safetyError && (
        <SafetyBanner
          message={safetyError.message}
          violations={safetyError.violations}
          onDismiss={() => setSafetyError(null)}
        />
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 sm:max-w-sm">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
          <input
            type="text"
            value={dishSearch}
            onChange={(e) => setDishSearch(e.target.value)}
            placeholder="Search dishes..."
            className="w-full rounded-xl border border-stone-300 bg-white py-2 pl-10 pr-4 text-sm outline-none focus:border-brand-500"
          />
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setVegOnly((v) => !v)}
            className={`rounded-full border px-3 py-1 text-xs font-semibold ${
              vegOnly
                ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                : "border-stone-200 bg-white text-stone-600 hover:bg-stone-50"
            }`}
          >
            Veg only
          </button>
          <button
            type="button"
            onClick={() => setJainOnly((v) => !v)}
            className={`rounded-full border px-3 py-1 text-xs font-semibold ${
              jainOnly
                ? "border-amber-500 bg-amber-50 text-amber-800"
                : "border-stone-200 bg-white text-stone-600 hover:bg-stone-50"
            }`}
          >
            Jain-friendly
          </button>
          <span className="ml-2 text-xs text-stone-500">{filteredDishes.length} dishes</span>
        </div>
      </div>

      {filteredDishes.length === 0 ? (
        <EmptyState
          title="No dishes match your filter"
          description="Try clearing the dish search or dietary toggle."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredDishes.map((dish) => (
            <DishCard
              key={dish.dish_id}
              dish={dish}
              adding={addingId === dish.dish_id}
              onAdd={handleAdd}
            />
          ))}
        </div>
      )}
    </div>
  );
}
