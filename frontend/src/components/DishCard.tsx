import { AlertTriangle, Clock, Flame, Loader2, Plus, Star } from "lucide-react";
import type { MenuDishItem } from "../types/api";

function DietDot({ vegType }: { vegType: MenuDishItem["veg_type"] }) {
  const color =
    vegType === "veg"
      ? "border-forest-600 text-forest-600"
      : vegType === "egg"
        ? "border-amber-500 text-amber-500"
        : "border-rose-600 text-rose-600";
  const label =
    vegType === "veg" ? "Vegetarian" : vegType === "egg" ? "Contains egg" : "Non-vegetarian";
  return (
    <span
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border-2 ${color}`}
      title={label}
      aria-label={label}
    >
      <span className="h-2 w-2 rounded-full bg-current" />
    </span>
  );
}

export function DishCard({
  dish,
  adding,
  onAdd,
}: {
  dish: MenuDishItem;
  adding: boolean;
  onAdd: (dish: MenuDishItem) => void;
}) {
  const spice = Math.max(0, Math.min(5, dish.spice_level));

  return (
    <div className="tg-card flex flex-col justify-between overflow-hidden p-4 transition hover:border-forest-200 hover:shadow-elevated">
      <div>
        {dish.image_url && (
          <img
            src={dish.image_url}
            alt={dish.name}
            loading="lazy"
            className="mb-3 h-36 w-full rounded-xl border border-line object-cover"
          />
        )}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <div className="mt-1">
              <DietDot vegType={dish.veg_type} />
            </div>
            <div className="min-w-0">
              <h4 className="text-sm font-bold text-ink">{dish.name}</h4>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                {dish.category && (
                  <span className="rounded-full border border-line bg-canvas px-2 py-0.5 font-medium text-ink-muted">
                    {dish.category}
                  </span>
                )}
                {dish.jain_friendly && (
                  <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-semibold text-amber-800">
                    Jain-friendly
                  </span>
                )}
                <span className="inline-flex items-center gap-0.5 text-ink-muted">
                  <Star className="h-3 w-3 fill-brand-400 text-brand-400" />
                  <span className="font-semibold tabular-nums text-ink">{dish.rating.toFixed(1)}</span>
                </span>
                <span className="inline-flex items-center gap-0.5 text-ink-subtle">
                  <Clock className="h-3 w-3" />
                  <span className="tabular-nums">{dish.prep_minutes}m</span>
                </span>
              </div>
            </div>
          </div>

          <span className="shrink-0 text-base font-bold tabular-nums text-ink">
            ₹{dish.price}
          </span>
        </div>

        {dish.description && (
          <p className="mt-2.5 line-clamp-2 text-xs leading-relaxed text-ink-muted">
            {dish.description}
          </p>
        )}

        {/* Spice level meter (0–5 from dataset) */}
        <div className="mt-3 flex items-center gap-2 text-xs text-ink-muted">
          <span>Spice</span>
          <div className="flex items-center gap-0.5" title={`Spice level ${spice} of 5`}>
            {Array.from({ length: 5 }).map((_, i) => (
              <Flame
                key={i}
                className={`h-3.5 w-3.5 ${
                  i < spice ? "fill-brand-500 text-brand-500" : "text-line-strong"
                }`}
              />
            ))}
          </div>
          <span className="text-[11px] tabular-nums text-ink-subtle">{spice}/5</span>
        </div>

        {/* Allergen tags — always truthful about unverified ingredients */}
        {dish.allergens.length > 0 ? (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
            {dish.allergens.map((a) => (
              <span
                key={a}
                className="rounded-md bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-800"
              >
                {a}
              </span>
            ))}
          </div>
        ) : (
          <p className="mt-3 text-[11px] leading-snug text-ink-subtle">
            No listed allergens · full ingredients/cross-contamination unverified
          </p>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between gap-2 border-t border-line pt-3">
        <span className="font-mono text-[11px] text-ink-subtle">{dish.dish_id}</span>
        <button
          type="button"
          disabled={!dish.is_available || adding}
          onClick={() => onAdd(dish)}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold transition ${
            dish.is_available
              ? "bg-forest-600 text-white hover:bg-forest-700 disabled:opacity-60"
              : "cursor-not-allowed bg-canvas text-ink-subtle"
          }`}
        >
          {adding ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Plus className="h-3.5 w-3.5" />
          )}
          {dish.is_available ? "Add to Cart" : "Closed"}
        </button>
      </div>
    </div>
  );
}
