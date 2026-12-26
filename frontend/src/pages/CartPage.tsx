import { useEffect, useState } from "react";
import { ArrowRight, Clock, Loader2, MapPin, Minus, Plus, Trash2 } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { ordersApi } from "../api/orders";
import { ConfirmOrderModal } from "../components/ConfirmOrderModal";
import { EmptyState, LoadingSpinner } from "../components/LoadingState";
import { SafetyBanner } from "../components/SafetyBanner";
import { useAuth } from "../context/AuthContext";
import { useCart } from "../context/CartContext";
import { useToast } from "../context/ToastContext";
import type { OrderPreviewResponse, SafetyViolation } from "../types/api";

export function CartPage() {
  const { user } = useAuth();
  const { cart, loading, updateQuantity, removeItem, clearCart, refreshCart } = useCart();
  const { notify } = useToast();
  const navigate = useNavigate();

  const [busyItemId, setBusyItemId] = useState<number | null>(null);
  const [clearing, setClearing] = useState(false);
  const [addressOverride, setAddressOverride] = useState(user?.address ?? "");
  const [addressDirty, setAddressDirty] = useState(false);

  useEffect(() => {
    if (!addressDirty && user?.address) {
      setAddressOverride(user.address);
    }
  }, [user?.address, addressDirty]);
  const [previewing, setPreviewing] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [error, setError] = useState<{ message: string; violations: SafetyViolation[] } | null>(null);

  async function handleQty(itemId: number, qty: number) {
    if (qty < 1 || qty > 50) return;
    setError(null);
    setBusyItemId(itemId);
    try {
      await updateQuantity(itemId, qty);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ message: err.message, violations: err.violations });
      } else {
        notify("error", "Could not update quantity.");
      }
    } finally {
      setBusyItemId(null);
    }
  }

  async function handleRemove(itemId: number) {
    setError(null);
    setBusyItemId(itemId);
    try {
      await removeItem(itemId);
      notify("info", "Item removed from cart.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not remove item.");
    } finally {
      setBusyItemId(null);
    }
  }

  async function handleClear() {
    setClearing(true);
    try {
      await clearCart();
      notify("info", "Cart cleared.");
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not clear cart.");
    } finally {
      setClearing(false);
    }
  }

  async function handlePreview() {
    setError(null);
    setPreviewing(true);
    try {
      const res = await ordersApi.preview({
        delivery_address: addressOverride.trim() || undefined,
      });
      setPreview(res);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ message: err.message, violations: err.violations });
      } else {
        notify("error", "Failed to preview order.");
      }
    } finally {
      setPreviewing(false);
    }
  }

  async function handleConfirmPlace() {
    if (!preview) return;
    setPlacing(true);
    setError(null);
    try {
      const placed = await ordersApi.place({
        confirmation_id: preview.confirmation_id,
        confirmed: true,
      });
      setPreview(null);
      await refreshCart();
      notify("success", `Order placed! Status: ${placed.status}`);
      navigate("/orders");
    } catch (err) {
      setPreview(null);
      if (err instanceof ApiError) {
        setError({ message: err.message, violations: err.violations });
      } else {
        notify("error", "Failed to place order.");
      }
    } finally {
      setPlacing(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <LoadingSpinner label="Loading your cart..." />
      </div>
    );
  }

  if (cart.items.length === 0) {
    return (
      <EmptyState
        title="Your cart is empty"
        description="Browse restaurants or ask Genie AI to discover safe dishes matching your dietary profile."
        action={
          <Link
            to="/restaurants"
            className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
          >
            Browse restaurants
            <ArrowRight className="h-4 w-4" />
          </Link>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">Your Cart</h1>
          <p className="mt-0.5 text-sm text-stone-600">
            From{" "}
            <Link
              to={`/restaurants/${cart.restaurant_id}`}
              className="font-semibold text-brand-700 hover:underline"
            >
              {cart.restaurant_name}
            </Link>
          </p>
        </div>
        <button
          type="button"
          disabled={clearing}
          onClick={handleClear}
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
        >
          {clearing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
          Clear cart
        </button>
      </div>

      {error && (
        <SafetyBanner
          message={error.message}
          violations={error.violations}
          onDismiss={() => setError(null)}
        />
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-3 lg:col-span-2">
          {cart.items.map((item) => (
            <div
              key={item.id}
              className="flex flex-col justify-between gap-4 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm sm:flex-row sm:items-center"
            >
              <div className="min-w-0">
                <h3 className="font-semibold text-stone-900">{item.dish_name}</h3>
                <p className="mt-0.5 text-xs text-stone-500 tabular-nums">
                  ₹{item.unit_price} each · {item.prep_minutes}m prep
                  {item.jain_friendly ? " · Jain" : ""}
                </p>
                {item.allergens.length > 0 && (
                  <p className="mt-1 text-[11px] text-amber-700">
                    Allergens: {item.allergens.join(", ")}
                  </p>
                )}
              </div>

              <div className="flex items-center justify-between gap-4 sm:justify-end">
                <div className="flex items-center rounded-xl border border-stone-200 bg-stone-50">
                  <button
                    type="button"
                    disabled={busyItemId === item.id || item.quantity <= 1}
                    onClick={() => handleQty(item.id, item.quantity - 1)}
                    className="p-2 text-stone-600 hover:text-stone-900 disabled:opacity-40"
                    aria-label="Decrease quantity"
                  >
                    <Minus className="h-3.5 w-3.5" />
                  </button>
                  <span className="min-w-[2rem] text-center text-sm font-bold tabular-nums">
                    {item.quantity}
                  </span>
                  <button
                    type="button"
                    disabled={busyItemId === item.id || item.quantity >= 50}
                    onClick={() => handleQty(item.id, item.quantity + 1)}
                    className="p-2 text-stone-600 hover:text-stone-900 disabled:opacity-40"
                    aria-label="Increase quantity"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                </div>

                <span className="min-w-[4.5rem] text-right text-sm font-bold tabular-nums text-stone-900">
                  ₹{item.line_total}
                </span>

                <button
                  type="button"
                  disabled={busyItemId === item.id}
                  onClick={() => handleRemove(item.id)}
                  className="rounded-lg p-2 text-stone-400 hover:bg-rose-50 hover:text-rose-700"
                  aria-label="Remove item"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="h-fit space-y-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-bold text-stone-900">Order Summary</h2>

          <div>
            <label className="mb-1 flex items-center gap-1 text-xs font-semibold text-stone-700">
              <MapPin className="h-3.5 w-3.5" />
              Delivery address
            </label>
            <input
              type="text"
              value={addressOverride}
              onChange={(e) => {
                setAddressDirty(true);
                setAddressOverride(e.target.value);
              }}
              placeholder={user?.address || "Enter delivery address"}
              className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm outline-none focus:border-brand-500"
            />
          </div>

          <div className="space-y-2 border-t border-stone-100 pt-3 text-sm">
            <div className="flex justify-between text-stone-600">
              <span>Subtotal ({cart.item_count} items)</span>
              <span className="tabular-nums">₹{cart.subtotal}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Delivery fee</span>
              <span className="tabular-nums">₹{cart.delivery_fee}</span>
            </div>
            <div className="flex items-start justify-between gap-2 text-stone-600">
              <span className="flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                ETA
              </span>
              <span className="text-right text-xs tabular-nums">
                {cart.eta_available && cart.eta_minutes !== null
                  ? `${cart.eta_minutes} min (${cart.distance_km} km)`
                  : "Set coords in Profile"}
              </span>
            </div>
            <div className="flex justify-between border-t border-stone-200 pt-2.5 text-base font-bold text-stone-900">
              <span>Total</span>
              <span className="tabular-nums">₹{cart.total_amount}</span>
            </div>
          </div>

          <button
            type="button"
            disabled={previewing}
            onClick={handlePreview}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:opacity-60"
          >
            {previewing && <Loader2 className="h-4 w-4 animate-spin" />}
            Preview & Confirm Order
          </button>

          <p className="text-center text-[11px] text-stone-500">
            Two-phase checkout: preview generates an expiring confirmation ID before anything is
            placed.
          </p>
        </div>
      </div>

      {preview && (
        <ConfirmOrderModal
          preview={preview}
          placing={placing}
          onConfirm={handleConfirmPlace}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}
