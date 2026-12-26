import { Link } from "react-router-dom";
import { Clock, MapPin, Star, Utensils } from "lucide-react";
import type { RestaurantListItem } from "../types/api";
import { CuisineArt } from "./ui/CuisineArt";

export function RestaurantCard({ restaurant }: { restaurant: RestaurantListItem }) {
  const priceBand = "₹".repeat(Math.max(1, Math.min(4, restaurant.price_band)));

  return (
    <Link to={`/restaurants/${restaurant.id}`} className="tg-card-hover group flex flex-col overflow-hidden">
      <div className="relative">
        <CuisineArt cuisine={restaurant.cuisine} className="h-32 w-full" />
        <div className="absolute left-3 top-3 flex items-center gap-1.5">
          <span
            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold shadow-sm ${
              restaurant.is_open
                ? "bg-white/95 text-forest-700"
                : "bg-rose-600/95 text-white"
            }`}
          >
            {restaurant.is_open ? "Open now" : "Closed"}
          </span>
        </div>
        <span className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-lg bg-forest-900/90 px-2 py-1 text-xs font-bold tabular-nums text-white shadow-sm">
          <Star className="h-3 w-3 fill-brand-400 text-brand-400" />
          {restaurant.rating.toFixed(1)}
        </span>
      </div>

      <div className="flex flex-1 flex-col justify-between p-4">
        <div>
          <h3 className="truncate text-[15px] font-bold text-ink transition group-hover:text-forest-600">
            {restaurant.name}
          </h3>
          <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-muted">
            <Utensils className="h-3.5 w-3.5 shrink-0 text-ink-subtle" />
            <span className="truncate">{restaurant.cuisine}</span>
            <span>·</span>
            <span className="font-semibold text-ink">{priceBand}</span>
          </p>
          <p className="mt-2.5 line-clamp-2 text-xs leading-relaxed text-ink-muted">
            {restaurant.description}
          </p>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs">
          <span className="flex items-center gap-1 text-ink-muted">
            <MapPin className="h-3.5 w-3.5 text-forest-500" />
            {restaurant.city}
          </span>

          <div className="flex items-center gap-3 tabular-nums text-ink-muted">
            {restaurant.min_dish_price !== null && (
              <span className="font-semibold text-ink">from ₹{restaurant.min_dish_price}</span>
            )}
            <span className="flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-ink-subtle" />
              {restaurant.eta_available && restaurant.eta_minutes !== null
                ? `${restaurant.eta_minutes} min`
                : restaurant.min_prep_minutes !== null
                  ? `${restaurant.min_prep_minutes}m prep`
                  : "ETA n/a"}
            </span>
          </div>
        </div>
      </div>
    </Link>
  );
}
