import { useEffect, useState } from "react";
import { AlertTriangle, Clock, Loader2, MapPin, ShieldCheck, X } from "lucide-react";
import type { OrderPreviewResponse } from "../types/api";

export function ConfirmOrderModal({
  preview,
  placing,
  onConfirm,
  onClose,
}: {
  preview: OrderPreviewResponse;
  placing: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const [explicitChecked, setExplicitChecked] = useState(false);
  const [highValueChecked, setHighValueChecked] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(() =>
    Math.max(0, Math.floor((new Date(preview.expires_at).getTime() - Date.now()) / 1000)),
  );

  useEffect(() => {
    const timer = window.setInterval(() => {
      setSecondsLeft(
        Math.max(0, Math.floor((new Date(preview.expires_at).getTime() - Date.now()) / 1000)),
      );
    }, 1000);
    return () => window.clearInterval(timer);
  }, [preview.expires_at]);

  const expired = secondsLeft <= 0;
  const canPlace =
    !expired &&
    !placing &&
    explicitChecked &&
    (!preview.high_value_order || highValueChecked);

  const mins = Math.floor(secondsLeft / 60);
  const secs = String(secondsLeft % 60).padStart(2, "0");

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/50 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-brand-600" />
            <h2 className="text-lg font-bold text-stone-900">Confirm Your Order</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
            aria-label="Close confirmation modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-stone-50 px-3.5 py-2.5">
            <div>
              <p className="font-semibold text-stone-900">{preview.restaurant_name}</p>
              <p className="flex items-center gap-1 text-xs text-stone-600">
                <MapPin className="h-3.5 w-3.5" />
                {preview.delivery_address || "No delivery address saved"}
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold tabular-nums ${
                expired
                  ? "bg-rose-100 text-rose-800"
                  : "bg-amber-50 text-amber-800 border border-amber-200"
              }`}
            >
              <Clock className="h-3.5 w-3.5" />
              {expired ? "Preview expired" : `Expires in ${mins}:${secs}`}
            </span>
          </div>

          <div className="divide-y divide-stone-100 rounded-xl border border-stone-200">
            {preview.items.map((item) => (
              <div key={item.dish_id} className="flex items-center justify-between px-3.5 py-2.5">
                <div>
                  <p className="font-medium text-stone-900">{item.dish_name}</p>
                  <p className="text-xs text-stone-500 tabular-nums">
                    ₹{item.unit_price} × {item.quantity}
                  </p>
                </div>
                <span className="font-semibold tabular-nums text-stone-900">
                  ₹{item.line_total}
                </span>
              </div>
            ))}
          </div>

          <div className="space-y-1.5 rounded-xl bg-stone-50 p-3.5 text-sm">
            <div className="flex justify-between text-stone-600">
              <span>Subtotal</span>
              <span className="tabular-nums">₹{preview.subtotal}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Delivery fee</span>
              <span className="tabular-nums">₹{preview.delivery_fee}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Estimated delivery</span>
              <span className="tabular-nums">
                {preview.eta_available && preview.eta_minutes !== null
                  ? `${preview.eta_minutes} min`
                  : "Location unavailable"}
              </span>
            </div>
            <div className="flex justify-between border-t border-stone-200 pt-2 text-base font-bold text-stone-900">
              <span>Total</span>
              <span className="tabular-nums">₹{preview.total_amount}</span>
            </div>
          </div>

          {preview.warnings.length > 0 && (
            <div className="space-y-1.5 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              {preview.warnings.map((w, idx) => (
                <p key={idx} className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                  <span>{w}</span>
                </p>
              ))}
            </div>
          )}

          <div className="space-y-2.5">
            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-stone-200 p-3 hover:bg-stone-50">
              <input
                type="checkbox"
                checked={explicitChecked}
                onChange={(e) => setExplicitChecked(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-stone-300 text-brand-600 focus:ring-brand-500"
              />
              <span className="text-xs leading-snug text-stone-700">
                I have reviewed the items, delivery address, and final total of{" "}
                <strong>₹{preview.total_amount}</strong> and explicitly confirm placing this order.
              </span>
            </label>

            {preview.high_value_order && (
              <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 p-3">
                <input
                  type="checkbox"
                  checked={highValueChecked}
                  onChange={(e) => setHighValueChecked(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-amber-400 text-amber-600 focus:ring-amber-500"
                />
                <span className="text-xs font-medium leading-snug text-amber-900">
                  High-value order reconfirmation: This order exceeds ₹2,000. I explicitly
                  reconfirm that I want to place this ₹{preview.total_amount} order.
                </span>
              </label>
            )}
          </div>

          <p className="font-mono text-[10px] text-stone-400">
            Confirmation ID: {preview.confirmation_id}
          </p>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-stone-200 px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-stone-200 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!canPlace}
            onClick={onConfirm}
            className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {placing && <Loader2 className="h-4 w-4 animate-spin" />}
            Place Order · ₹{preview.total_amount}
          </button>
        </div>
      </div>
    </div>
  );
}
