import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Edit2, Loader2, Plus, Search, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { useToast } from "../../context/ToastContext";
import type { AdminDishRead, VegType } from "../../types/api";

export function AdminMenuPage() {
  const { notify } = useToast();
  const [dishes, setDishes] = useState<AdminDishRead[]>([]);
  const [restaurantId, setRestaurantId] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AdminDishRead | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    id: "",
    restaurant_id: "R001",
    name: "",
    veg_type: "veg" as VegType,
    jain_friendly: false,
    spice_level: "2",
    allergens: "",
    price: "200",
    prep_minutes: "20",
    rating: "4.2",
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setDishes(
        await adminApi.dishes({
          restaurantId: restaurantId.trim() || undefined,
          search: search.trim() || undefined,
          limit: 120,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load dishes.");
    } finally {
      setLoading(false);
    }
  }, [restaurantId, search]);

  useEffect(() => {
    const t = window.setTimeout(() => load(), 200);
    return () => window.clearTimeout(t);
  }, [load]);

  function openCreate() {
    setEditing(null);
    setForm({
      id: "",
      restaurant_id: restaurantId.trim() || "R001",
      name: "",
      veg_type: "veg",
      jain_friendly: false,
      spice_level: "2",
      allergens: "",
      price: "200",
      prep_minutes: "20",
      rating: "4.2",
    });
    setModalOpen(true);
  }

  function openEdit(d: AdminDishRead) {
    setEditing(d);
    setForm({
      id: d.id,
      restaurant_id: d.restaurant_id,
      name: d.name,
      veg_type: d.veg_type,
      jain_friendly: d.jain_friendly,
      spice_level: String(d.spice_level),
      allergens: d.allergens.join(", "),
      price: String(d.price),
      prep_minutes: String(d.prep_minutes),
      rating: String(d.rating),
    });
    setModalOpen(true);
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    const allergensList = form.allergens
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean);
    try {
      if (editing) {
        await adminApi.updateDish(editing.id, {
          name: form.name,
          veg_type: form.veg_type,
          jain_friendly: form.veg_type === "veg" ? form.jain_friendly : false,
          spice_level: Number(form.spice_level),
          allergens: allergensList,
          price: Number(form.price),
          prep_minutes: Number(form.prep_minutes),
          rating: Number(form.rating),
        });
        notify("success", `Updated ${form.name}.`);
      } else {
        await adminApi.createDish({
          id: form.id,
          restaurant_id: form.restaurant_id,
          name: form.name,
          veg_type: form.veg_type,
          jain_friendly: form.veg_type === "veg" ? form.jain_friendly : false,
          spice_level: Number(form.spice_level),
          allergens: allergensList,
          price: Number(form.price),
          prep_minutes: Number(form.prep_minutes),
          rating: Number(form.rating),
        });
        notify("success", `Added dish ${form.name}.`);
      }
      setModalOpen(false);
      load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not save dish.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AdminLayout
      title="Menu Management"
      subtitle="Manage dish pricing, dietary flags, spice levels, and listed allergen tags"
      actions={
        <button type="button" onClick={openCreate} className="tg-btn-primary py-2 text-xs">
          <Plus className="h-3.5 w-3.5" />
          Add Dish
        </button>
      }
    >
      <div className="space-y-4">
        <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <span>
            Full ingredient lists and cross-contamination certifications are not stored in the dataset. Empty allergen tags never mean a dish is guaranteed allergen-free.
          </span>
        </div>

        <div className="tg-card flex flex-wrap items-center gap-3 p-4">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search dish name or ID..."
              className="tg-input py-2 pl-9"
            />
          </div>
          <input
            type="text"
            value={restaurantId}
            onChange={(e) => setRestaurantId(e.target.value)}
            placeholder="Filter Restaurant ID (e.g. R042)"
            className="w-56 rounded-xl border border-line-strong bg-white px-3 py-2 text-sm text-ink outline-none focus:border-forest-500"
          />
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading dishes..." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-4 py-3">Dish</th>
                    <th className="px-4 py-3">Restaurant</th>
                    <th className="px-4 py-3">Dietary</th>
                    <th className="px-4 py-3">Allergens</th>
                    <th className="px-4 py-3 text-center">Spice</th>
                    <th className="px-4 py-3 text-right">Price</th>
                    <th className="px-4 py-3 text-right">Edit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {dishes.map((d) => (
                    <tr key={d.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-ink">{d.name}</p>
                        <p className="font-mono text-[10px] text-ink-subtle">
                          {d.id} · {d.prep_minutes}m prep
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <p className="text-ink">{d.restaurant_name}</p>
                        <p className="text-[10px] text-ink-subtle">
                          {d.restaurant_id} · {d.restaurant_is_open ? "Open" : "Closed"}
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <span className="rounded-full bg-forest-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-forest-700">
                          {d.veg_type}
                        </span>
                        {d.jain_friendly && (
                          <span className="ml-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                            Jain
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {d.allergens.length > 0 ? d.allergens.join(", ") : <span className="text-ink-subtle">Unverified / none listed</span>}
                      </td>
                      <td className="px-4 py-3 text-center tabular-nums">{d.spice_level}/5</td>
                      <td className="px-4 py-3 text-right font-bold tabular-nums text-ink">₹{d.price}</td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => openEdit(d)}
                          className="rounded-lg border border-line-strong bg-white p-1.5 text-ink hover:bg-canvas"
                        >
                          <Edit2 className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form onSubmit={handleSave} className="tg-card max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-ink">{editing ? `Edit ${editing.id}` : "Add Dish"}</h2>
              <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg p-1 text-ink-muted hover:bg-canvas">
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              {!editing && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink">Dish ID</label>
                    <input required value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} placeholder="e.g. D3001" className="tg-input py-2" />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink">Restaurant ID</label>
                    <input required value={form.restaurant_id} onChange={(e) => setForm({ ...form, restaurant_id: e.target.value })} className="tg-input py-2" />
                  </div>
                </>
              )}
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-semibold text-ink">Dish Name</label>
                <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="tg-input py-2" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Price (₹)</label>
                <input type="number" min="1" required value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} className="tg-input py-2" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Diet Type</label>
                <select value={form.veg_type} onChange={(e) => setForm({ ...form, veg_type: e.target.value as VegType })} className="tg-input py-2">
                  <option value="veg">Veg</option>
                  <option value="egg">Egg</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Spice Level (0–5)</label>
                <input type="number" min="0" max="5" value={form.spice_level} onChange={(e) => setForm({ ...form, spice_level: e.target.value })} className="tg-input py-2" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Prep Minutes</label>
                <input type="number" min="1" value={form.prep_minutes} onChange={(e) => setForm({ ...form, prep_minutes: e.target.value })} className="tg-input py-2" />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-semibold text-ink">Listed Allergens (comma-separated)</label>
                <input value={form.allergens} onChange={(e) => setForm({ ...form, allergens: e.target.value })} placeholder="dairy, gluten, peanut" className="tg-input py-2" />
              </div>
              {form.veg_type === "veg" && (
                <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-ink sm:col-span-2">
                  <input type="checkbox" checked={form.jain_friendly} onChange={(e) => setForm({ ...form, jain_friendly: e.target.checked })} />
                  Verified Jain-friendly
                </label>
              )}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setModalOpen(false)} className="tg-btn-secondary py-2 text-xs">Cancel</button>
              <button type="submit" disabled={saving} className="tg-btn-primary py-2 text-xs">
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {editing ? "Save dish" : "Create dish"}
              </button>
            </div>
          </form>
        </div>
      )}
    </AdminLayout>
  );
}
