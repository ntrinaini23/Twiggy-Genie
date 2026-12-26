import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, MapPin, ShieldCheck } from "lucide-react";
import { ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type { DietValue, ProfileUpdateRequest } from "../types/api";

const COMMON_ALLERGENS = ["peanut", "dairy", "gluten", "soy", "tree_nut", "egg", "shellfish"];
const INVALID_ALLERGEN_PLACEHOLDERS = new Set([
  "string", "str", "null", "none", "nil", "undefined", "nan", "n/a", "na",
  "test", "example", "placeholder", "sample", "default", "true", "false", "unknown", "other", "[]", "{}",
]);
const VALID_ALLERGEN_RE = /^[a-z][a-z\s_-]{1,48}$/;

function findInvalidAllergens(values: string[]): string[] {
  return values.filter((v) => INVALID_ALLERGEN_PLACEHOLDERS.has(v) || !VALID_ALLERGEN_RE.test(v));
}

export function ProfilePage() {
  const { user, updateProfile, refreshProfile } = useAuth();
  const { notify } = useToast();

  const [fullName, setFullName] = useState("");
  const [city, setCity] = useState("");
  const [address, setAddress] = useState("");
  const [diet, setDiet] = useState<DietValue>("veg");
  const [selectedAllergens, setSelectedAllergens] = useState<string[]>([]);
  const [customAllergens, setCustomAllergens] = useState("");
  const [budget, setBudget] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  useEffect(() => {
    refreshProfile().catch(() => undefined);
  }, [refreshProfile]);

  useEffect(() => {
    if (!user) return;
    setFullName(user.full_name);
    setCity(user.city);
    setAddress(user.address ?? "");
    setDiet(user.diet);
    const known = user.allergens.filter((a) => COMMON_ALLERGENS.includes(a));
    const extras = user.allergens.filter((a) => !COMMON_ALLERGENS.includes(a));
    setSelectedAllergens(known);
    setCustomAllergens(extras.join(", "));
    setBudget(user.default_budget !== null ? String(user.default_budget) : "");
    setLat(user.lat !== null ? String(user.lat) : "");
    setLng(user.lng !== null ? String(user.lng) : "");
  }, [user]);

  function toggleAllergen(name: string) {
    setSelectedAllergens((prev) =>
      prev.includes(name) ? prev.filter((a) => a !== name) : [...prev, name],
    );
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSavedAt(null);
    setSaving(true);
    try {
      const extras = customAllergens
        .split(",")
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      const allergens = Array.from(new Set([...selectedAllergens, ...extras]));
      const invalidAllergens = findInvalidAllergens(allergens);
      if (invalidAllergens.length > 0) {
        setError(
          `Invalid allergen identifier(s): ${invalidAllergens.join(", ")}. Remove schema placeholders like "string" and enter real allergens only.`,
        );
        setSaving(false);
        return;
      }

      // Strictly send only allowlisted ProfileUpdateRequest fields (backend uses extra="forbid").
      const payload: ProfileUpdateRequest = {
        full_name: fullName.trim(),
        city: city.trim(),
        address: address.trim() || null,
        diet,
        allergens,
        default_budget: budget.trim() ? Math.round(Number(budget)) : null,
        lat: lat.trim() ? Number(lat) : null,
        lng: lng.trim() ? Number(lng) : null,
      };
      await updateProfile(payload);
      setSavedAt(new Date().toLocaleTimeString());
      notify("success", "Dietary profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save profile.");
    } finally {
      setSaving(false);
    }
  }

  if (!user) return null;

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-stone-900">Dietary Profile</h1>
        <p className="mt-1 text-sm text-stone-600">
          Your diet, allergens, budget, and coordinates are enforced deterministically by the
          backend safety engine and ETA calculator.
        </p>
      </div>

      <div className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-4 text-xs text-stone-600">
          <div>
            <span className="font-semibold text-stone-900">{user.email ?? "Evaluation user"}</span>
            <span className="ml-2 font-mono text-[11px] text-stone-400">id: {user.id}</span>
          </div>
          {user.is_eval_user && (
            <span className="rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800 border border-amber-200">
              Eval Session
            </span>
          )}
        </div>

        {error && (
          <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800">
            {error}
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">Full name</label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">City *</label>
              <input
                type="text"
                required
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Dietary preference
              </label>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietValue)}
                className="w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              >
                <option value="veg">Vegetarian (veg)</option>
                <option value="jain">Jain</option>
                <option value="egg">Eggetarian</option>
                <option value="nonveg">Non-Vegetarian</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Default budget (₹)
              </label>
              <input
                type="number"
                min={1}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="No budget limit"
                className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              />
            </div>
          </div>

          <div>
            <span className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-stone-700">
              <ShieldCheck className="h-3.5 w-3.5 text-brand-600" />
              Allergens (aliases like &quot;peanuts&quot;, &quot;milk&quot;, &quot;eggs&quot; are matched conservatively)
            </span>
            <div className="flex flex-wrap gap-2">
              {COMMON_ALLERGENS.map((a) => {
                const active = selectedAllergens.includes(a);
                return (
                  <button
                    key={a}
                    type="button"
                    onClick={() => toggleAllergen(a)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                      active
                        ? "border-rose-500 bg-rose-50 text-rose-800"
                        : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100"
                    }`}
                  >
                    {a}
                  </button>
                );
              })}
            </div>
            <input
              type="text"
              value={customAllergens}
              onChange={(e) => setCustomAllergens(e.target.value)}
              placeholder="Other allergens (comma-separated, e.g. peanuts, sesame)"
              className="mt-2.5 w-full rounded-xl border border-stone-300 px-3.5 py-2 text-xs outline-none focus:border-brand-500"
            />
            {customAllergens
              .split(",")
              .map((s) => s.trim().toLowerCase())
              .filter(Boolean).length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {Array.from(
                  new Set(
                    customAllergens
                      .split(",")
                      .map((s) => s.trim().toLowerCase())
                      .filter(Boolean),
                  ),
                ).map((item) => {
                  const bad = findInvalidAllergens([item]).length > 0;
                  return (
                    <span
                      key={item}
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                        bad
                          ? "border-amber-400 bg-amber-100 text-amber-900"
                          : "border-stone-300 bg-stone-100 text-stone-700"
                      }`}
                    >
                      {item}
                      <button
                        type="button"
                        onClick={() => {
                          const remaining = customAllergens
                            .split(",")
                            .map((s) => s.trim())
                            .filter((s) => s && s.toLowerCase() !== item);
                          setCustomAllergens(remaining.join(", "));
                        }}
                        aria-label={`Remove ${item}`}
                        className="ml-0.5 font-bold hover:text-rose-700"
                      >
                        ×
                      </button>
                    </span>
                  );
                })}
              </div>
            )}
            {findInvalidAllergens(user.allergens).length > 0 && (
              <p className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-[11px] font-medium text-amber-900">
                Your saved profile currently contains suspicious placeholder allergen value(s):{" "}
                <strong>{findInvalidAllergens(user.allergens).join(", ")}</strong>. It has NOT been
                auto-deleted — click <strong>×</strong> on the chip above to remove it, then click
                Save Profile.
              </p>
            )}
          </div>

          <div>
            <label className="mb-1 flex items-center gap-1 text-xs font-semibold text-stone-700">
              <MapPin className="h-3.5 w-3.5 text-stone-500" />
              Delivery address
            </label>
            <input
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="12 MG Road, Bengaluru"
              className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Latitude (optional, for ETA)
              </label>
              <input
                type="number"
                step="any"
                value={lat}
                onChange={(e) => setLat(e.target.value)}
                placeholder="12.9716"
                className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-stone-700">
                Longitude (optional, for ETA)
              </label>
              <input
                type="number"
                step="any"
                value={lng}
                onChange={(e) => setLng(e.target.value)}
                placeholder="77.5946"
                className="w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm outline-none focus:border-brand-500"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stone-100 pt-4">
            {savedAt ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
                <CheckCircle2 className="h-4 w-4" />
                Saved at {savedAt}
              </span>
            ) : (
              <span />
            )}
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:opacity-60"
            >
              {saving && <Loader2 className="h-4 w-4 animate-spin" />}
              Save Profile
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
