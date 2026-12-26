import { useCallback, useEffect, useState } from "react";
import { Edit2, Loader2, MailPlus, Plus, Power, Search, UserPlus, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { useToast } from "../../context/ToastContext";
import type { AdminRestaurantRead } from "../../types/api";

export function AdminRestaurantsPage() {
  const { notify } = useToast();
  const [restaurants, setRestaurants] = useState<AdminRestaurantRead[]>([]);
  const [search, setSearch] = useState("");
  const [city, setCity] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AdminRestaurantRead | null>(null);
  const [saving, setSaving] = useState(false);
  const [ownerModalRest, setOwnerModalRest] = useState<AdminRestaurantRead | null>(null);
  const [ownerForm, setOwnerForm] = useState<{
    email: string;
    full_name: string;
    password: string;
    role: "restaurant_manager" | "restaurant_owner";
  }>({ email: "", full_name: "", password: "", role: "restaurant_manager" });
  const [assigningOwner, setAssigningOwner] = useState(false);
  const [inviteRest, setInviteRest] = useState<AdminRestaurantRead | null>(null);
  const [inviteForm, setInviteForm] = useState<{
    email: string;
    full_name: string;
    role: "restaurant_owner" | "restaurant_manager";
  }>({ email: "", full_name: "", role: "restaurant_manager" });
  const [sendingInvite, setSendingInvite] = useState(false);
  const [form, setForm] = useState({
    id: "",
    name: "",
    city: "Bengaluru",
    cuisine: "South Indian",
    description: "",
    lat: "12.9716",
    lng: "77.5946",
    rating: "4.2",
    open_hours: "09:00-22:00",
    price_band: "2",
    is_open: true,
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRestaurants(
        await adminApi.restaurants({
          search: search.trim() || undefined,
          city: city || undefined,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load restaurants.");
    } finally {
      setLoading(false);
    }
  }, [search, city]);

  useEffect(() => {
    const t = window.setTimeout(() => load(), 180);
    return () => window.clearTimeout(t);
  }, [load]);

  function openCreate() {
    setEditing(null);
    setForm({
      id: "",
      name: "",
      city: "Bengaluru",
      cuisine: "South Indian",
      description: "",
      lat: "12.9716",
      lng: "77.5946",
      rating: "4.2",
      open_hours: "09:00-22:00",
      price_band: "2",
      is_open: true,
    });
    setModalOpen(true);
  }

  function openEdit(r: AdminRestaurantRead) {
    setEditing(r);
    setForm({
      id: r.id,
      name: r.name,
      city: r.city,
      cuisine: r.cuisine,
      description: r.description,
      lat: String(r.lat),
      lng: String(r.lng),
      rating: String(r.rating),
      open_hours: r.open_hours,
      price_band: String(r.price_band),
      is_open: r.is_open,
    });
    setModalOpen(true);
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await adminApi.updateRestaurant(editing.id, {
          name: form.name,
          city: form.city,
          cuisine: form.cuisine,
          description: form.description,
          rating: Number(form.rating),
          open_hours: form.open_hours,
          price_band: Number(form.price_band),
          is_open: form.is_open,
        });
        notify("success", `Updated ${form.name}.`);
      } else {
        await adminApi.createRestaurant({
          id: form.id,
          name: form.name,
          city: form.city,
          cuisine: form.cuisine,
          description: form.description,
          lat: Number(form.lat),
          lng: Number(form.lng),
          rating: Number(form.rating),
          open_hours: form.open_hours,
          price_band: Number(form.price_band),
          is_open: form.is_open,
        });
        notify("success", `Created restaurant ${form.name}.`);
      }
      setModalOpen(false);
      load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not save restaurant.");
    } finally {
      setSaving(false);
    }
  }

  async function toggleOpen(r: AdminRestaurantRead) {
    setTogglingId(r.id);
    try {
      const updated = await adminApi.updateRestaurant(r.id, { is_open: !r.is_open });
      setRestaurants((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify("info", `${updated.name} marked ${updated.is_open ? "Open" : "Closed"}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update status.");
    } finally {
      setTogglingId(null);
    }
  }

  async function handleAssignOwner(e: React.FormEvent) {
    e.preventDefault();
    if (!ownerModalRest) return;
    setAssigningOwner(true);
    try {
      const updated = await adminApi.assignRestaurantOwner(ownerModalRest.id, {
        email: ownerForm.email.trim(),
        full_name: ownerForm.full_name.trim() || "Restaurant Manager",
        password: ownerForm.password.trim() || undefined,
        role: ownerForm.role,
      });
      setRestaurants((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify("success", `Assigned ${updated.owner_email} to ${updated.name}.`);
      setOwnerModalRest(null);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not assign owner.");
    } finally {
      setAssigningOwner(false);
    }
  }

  const cities = ["", "Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];

  return (
    <AdminLayout
      title="Restaurant Management"
      subtitle="Add, edit, or pause restaurants directly in the database"
      actions={
        <button type="button" onClick={openCreate} className="tg-btn-primary py-2 text-xs">
          <Plus className="h-3.5 w-3.5" />
          Add Restaurant
        </button>
      }
    >
      <div className="space-y-5">
        <div className="tg-card flex flex-wrap items-center gap-3 p-4">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search restaurant ID, name, or cuisine..."
              className="tg-input py-2 pl-9"
            />
          </div>
          <select
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="rounded-xl border border-line-strong bg-white px-3 py-2 text-sm text-ink outline-none focus:border-forest-500"
          >
            {cities.map((c) => (
              <option key={c || "ALL"} value={c}>
                {c || "All cities"}
              </option>
            ))}
          </select>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading restaurants..." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-4 py-3">ID</th>
                    <th className="px-4 py-3">Restaurant</th>
                    <th className="px-4 py-3">City / Cuisine</th>
                    <th className="px-4 py-3">Restaurant Owner</th>
                    <th className="px-4 py-3 text-center">Dishes</th>
                    <th className="px-4 py-3 text-right">Orders / Revenue</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {restaurants.map((r) => (
                    <tr key={r.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-3 font-mono text-[11px] text-ink-muted">{r.id}</td>
                      <td className="px-4 py-3">
                        <p className="font-semibold text-ink">{r.name}</p>
                        <p className="text-[11px] text-ink-subtle">★ {r.rating.toFixed(1)} · {r.open_hours}</p>
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {r.city} · {r.cuisine}
                      </td>
                      <td className="px-4 py-3">
                        {r.owner_email ? (
                          <div>
                            <p className="font-semibold text-ink">{r.owner_name || "Owner"}</p>
                            <p className="text-[11px] text-ink-subtle">{r.owner_email}</p>
                          </div>
                        ) : (
                          <span className="inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                            Unassigned
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-center tabular-nums font-medium">{r.dish_count}</td>
                      <td className="px-4 py-3 text-right tabular-nums">
                        <span className="font-semibold text-ink">₹{r.revenue}</span>
                        <span className="ml-1 text-ink-subtle">({r.order_count})</span>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                            r.is_open ? "bg-forest-50 text-forest-700" : "bg-rose-50 text-rose-700"
                          }`}
                        >
                          {r.is_open ? "Open" : "Closed"}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setInviteRest(r);
                              setInviteForm({
                                email: "",
                                full_name: "",
                                role: "restaurant_manager",
                              });
                            }}
                            className="rounded-lg border border-forest-200 bg-forest-50 p-1.5 text-forest-700 hover:bg-forest-100"
                            title="Invite Owner or Manager by Email"
                          >
                            <MailPlus className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setOwnerModalRest(r);
                              setOwnerForm({
                                email: r.owner_email ?? "",
                                full_name: r.owner_name ?? "",
                                password: "",
                                role: "restaurant_manager",
                              });
                            }}
                            className="rounded-lg border border-brand-200 bg-brand-50 p-1.5 text-brand-700 hover:bg-brand-100"
                            title="Assign Restaurant Owner"
                          >
                            <UserPlus className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => openEdit(r)}
                            className="rounded-lg border border-line-strong bg-white p-1.5 text-ink hover:bg-canvas"
                            title="Edit restaurant"
                          >
                            <Edit2 className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            disabled={togglingId === r.id}
                            onClick={() => toggleOpen(r)}
                            className={`rounded-lg border p-1.5 transition ${
                              r.is_open
                                ? "border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"
                                : "border-forest-200 bg-forest-50 text-forest-700 hover:bg-forest-100"
                            }`}
                            title={r.is_open ? "Mark Closed" : "Mark Open"}
                          >
                            <Power className="h-3.5 w-3.5" />
                          </button>
                        </div>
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
              <h2 className="text-lg font-bold text-ink">
                {editing ? `Edit ${editing.id}` : "Add Restaurant"}
              </h2>
              <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg p-1 text-ink-muted hover:bg-canvas">
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              {!editing && (
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink">Restaurant ID</label>
                  <input
                    required
                    value={form.id}
                    onChange={(e) => setForm({ ...form, id: e.target.value })}
                    placeholder="e.g. R121"
                    className="tg-input py-2"
                  />
                </div>
              )}
              <div className={editing ? "sm:col-span-2" : ""}>
                <label className="mb-1 block text-xs font-semibold text-ink">Name</label>
                <input
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">City</label>
                <input
                  required
                  value={form.city}
                  onChange={(e) => setForm({ ...form, city: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Cuisine</label>
                <input
                  required
                  value={form.cuisine}
                  onChange={(e) => setForm({ ...form, cuisine: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Hours</label>
                <input
                  required
                  value={form.open_hours}
                  onChange={(e) => setForm({ ...form, open_hours: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Rating (0–5)</label>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="5"
                  value={form.rating}
                  onChange={(e) => setForm({ ...form, rating: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              {!editing && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink">Latitude</label>
                    <input
                      type="number"
                      step="any"
                      required
                      value={form.lat}
                      onChange={(e) => setForm({ ...form, lat: e.target.value })}
                      className="tg-input py-2"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink">Longitude</label>
                    <input
                      type="number"
                      step="any"
                      required
                      value={form.lng}
                      onChange={(e) => setForm({ ...form, lng: e.target.value })}
                      className="tg-input py-2"
                    />
                  </div>
                </>
              )}
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Price band (1–4)</label>
                <input
                  type="number"
                  min="1"
                  max="4"
                  value={form.price_band}
                  onChange={(e) => setForm({ ...form, price_band: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div className="flex items-end pb-2">
                <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={form.is_open}
                    onChange={(e) => setForm({ ...form, is_open: e.target.checked })}
                  />
                  Currently open for orders
                </label>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-semibold text-ink">Description</label>
                <textarea
                  rows={2}
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setModalOpen(false)} className="tg-btn-secondary py-2 text-xs">
                Cancel
              </button>
              <button type="submit" disabled={saving} className="tg-btn-primary py-2 text-xs">
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {editing ? "Save changes" : "Create restaurant"}
              </button>
            </div>
          </form>
        </div>
      )}

      {ownerModalRest && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form onSubmit={handleAssignOwner} className="tg-card w-full max-w-md space-y-4 p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-ink">
                Assign Owner — {ownerModalRest.name}
              </h2>
              <button
                type="button"
                onClick={() => setOwnerModalRest(null)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-ink-muted">
              Enter an existing <code>restaurant_owner</code> email, or provide a password (min 8
              chars) to create a dedicated account for <strong>{ownerModalRest.id}</strong>.
            </p>
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Owner Email</label>
                <input
                  type="email"
                  required
                  value={ownerForm.email}
                  onChange={(e) => setOwnerForm({ ...ownerForm, email: e.target.value })}
                  placeholder="owner@restaurant.com"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name</label>
                <input
                  value={ownerForm.full_name}
                  onChange={(e) => setOwnerForm({ ...ownerForm, full_name: e.target.value })}
                  placeholder="Restaurant Manager"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Role</label>
                <select
                  value={ownerForm.role}
                  onChange={(e) =>
                    setOwnerForm({
                      ...ownerForm,
                      role: e.target.value as "restaurant_manager" | "restaurant_owner",
                    })
                  }
                  className="tg-input bg-white py-2"
                >
                  <option value="restaurant_manager">Restaurant Manager</option>
                  <option value="restaurant_owner">Restaurant Owner</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Password (required if creating new account)
                </label>
                <input
                  type="password"
                  minLength={8}
                  value={ownerForm.password}
                  onChange={(e) => setOwnerForm({ ...ownerForm, password: e.target.value })}
                  placeholder="Leave blank if account already exists"
                  className="tg-input py-2"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setOwnerModalRest(null)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button type="submit" disabled={assigningOwner} className="tg-btn-primary py-2 text-xs">
                {assigningOwner && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Assign Owner
              </button>
            </div>
          </form>
        </div>
      )}

      {inviteRest && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setSendingInvite(true);
              try {
                const res = await adminApi.createInvitation({
                  email: inviteForm.email.trim(),
                  full_name: inviteForm.full_name.trim(),
                  role: inviteForm.role,
                  restaurant_ids: [inviteRest.id],
                });
                notify(
                  res.email_sent ? "success" : "info",
                  res.email_sent
                    ? `Invitation email sent to ${res.email} for ${inviteRest.name}.`
                    : `Invitation created for ${res.email} (${inviteRest.name}). SMTP not configured — view status in Owners/Managers.`,
                );
                setInviteRest(null);
              } catch (err) {
                notify("error", err instanceof ApiError ? err.message : "Could not send invitation.");
              } finally {
                setSendingInvite(false);
              }
            }}
            className="tg-card w-full max-w-md space-y-4 p-6"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-ink">
                Invite Staff for {inviteRest.id}
              </h2>
              <button
                type="button"
                onClick={() => setInviteRest(null)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-ink-muted">
              Send a secure single-use password setup link for <strong>{inviteRest.name}</strong>. No
              plaintext password is emailed.
            </p>
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name *</label>
                <input
                  required
                  value={inviteForm.full_name}
                  onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Email *</label>
                <input
                  type="email"
                  required
                  value={inviteForm.email}
                  onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Role *</label>
                <select
                  value={inviteForm.role}
                  onChange={(e) =>
                    setInviteForm({
                      ...inviteForm,
                      role: e.target.value as "restaurant_owner" | "restaurant_manager",
                    })
                  }
                  className="tg-input bg-white py-2"
                >
                  <option value="restaurant_manager">Restaurant Manager</option>
                  <option value="restaurant_owner">Restaurant Owner</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setInviteRest(null)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button type="submit" disabled={sendingInvite} className="tg-btn-primary py-2 text-xs">
                {sendingInvite && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Send Invitation
              </button>
            </div>
          </form>
        </div>
      )}
    </AdminLayout>
  );
}
