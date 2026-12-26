import { useCallback, useEffect, useState } from "react";
import { Loader2, Plus, Power, Shield, ShieldCheck, UserMinus, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type { AdminAccountRead } from "../../types/api";

export function AdminAdminsPage() {
  const { user } = useAuth();
  const { notify } = useToast();

  const [accounts, setAccounts] = useState<AdminAccountRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    city: "Bengaluru",
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAccounts(await adminApi.admins());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load admin accounts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await adminApi.createAdmin({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        city: form.city.trim(),
      });
      setAccounts((prev) => [...prev, created]);
      setForm({ full_name: "", email: "", password: "", city: "Bengaluru" });
      setModalOpen(false);
      notify("success", `Created ADMIN account for ${created.email}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not create admin account.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDemote(acc: AdminAccountRead) {
    setBusyId(acc.id);
    try {
      await adminApi.updateAdminRole(acc.id, "customer");
      setAccounts((prev) => prev.filter((x) => x.id !== acc.id));
      notify("info", `Demoted ${acc.email} back to customer.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update role.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggleStatus(acc: AdminAccountRead) {
    const nextActive = !(acc.is_active ?? true);
    setBusyId(acc.id);
    try {
      const updated = await adminApi.toggleAdminStatus(acc.id, nextActive);
      setAccounts((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify("info", `${acc.email} ${nextActive ? "activated" : "deactivated"}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update admin status.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AdminLayout
      title="Admin Management"
      subtitle="OWNER-only control over operational administrator accounts"
      actions={
        <button type="button" onClick={() => setModalOpen(true)} className="tg-btn-primary py-2 text-xs">
          <Plus className="h-3.5 w-3.5" />
          Add Admin
        </button>
      }
    >
      <div className="space-y-5">
        <div className="flex items-start gap-2.5 rounded-2xl border border-forest-200 bg-forest-50 px-4 py-3 text-xs text-forest-900">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-forest-700" />
          <span>
            This page and all <code className="font-mono">/api/admin/admins</code> endpoints are strictly locked to <strong>OWNER</strong>. Admin accounts can manage operations, but cannot create or remove other admins or modify the Owner account.
          </span>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading privileged accounts..." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-5 py-3">Name</th>
                    <th className="px-5 py-3">Email</th>
                    <th className="px-5 py-3">City</th>
                    <th className="px-5 py-3">Role</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Created</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {accounts.map((acc) => {
                    const isOwnerRow = acc.role === "owner";
                    const isSelf = acc.id === user?.id;
                    return (
                      <tr key={acc.id} className="hover:bg-canvas/60">
                        <td className="px-5 py-3 font-semibold text-ink">{acc.full_name}</td>
                        <td className="px-5 py-3 text-ink-muted">{acc.email}</td>
                        <td className="px-5 py-3 text-ink-muted">{acc.city}</td>
                        <td className="px-5 py-3">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                              isOwnerRow
                                ? "border-brand-200 bg-brand-50 text-brand-700"
                                : "border-forest-200 bg-forest-50 text-forest-700"
                            }`}
                          >
                            <Shield className="h-3 w-3" />
                            {acc.role}
                          </span>
                        </td>
                        <td className="px-5 py-3">
                          <span
                            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                              (acc.is_active ?? true)
                                ? "bg-forest-50 text-forest-700"
                                : "bg-rose-50 text-rose-700"
                            }`}
                          >
                            {(acc.is_active ?? true) ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="px-5 py-3 whitespace-nowrap text-ink-muted">
                          {new Date(acc.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-5 py-3 text-right">
                          {isOwnerRow || isSelf ? (
                            <span className="text-[11px] text-ink-subtle">Protected</span>
                          ) : (
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                type="button"
                                disabled={busyId === acc.id}
                                onClick={() => handleToggleStatus(acc)}
                                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold disabled:opacity-50 ${
                                  (acc.is_active ?? true)
                                    ? "border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100"
                                    : "border-forest-200 bg-forest-50 text-forest-700 hover:bg-forest-100"
                                }`}
                              >
                                <Power className="h-3 w-3" />
                                {(acc.is_active ?? true) ? "Deactivate" : "Activate"}
                              </button>
                              <button
                                type="button"
                                disabled={busyId === acc.id}
                                onClick={() => handleDemote(acc)}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                              >
                                {busyId === acc.id ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <UserMinus className="h-3 w-3" />
                                )}
                                Revoke
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form onSubmit={handleCreate} className="tg-card w-full max-w-md space-y-4 p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-ink">Create Operational Admin</h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name</label>
                <input
                  required
                  value={form.full_name}
                  onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                  placeholder="Ops Manager"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Email</label>
                <input
                  type="email"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  placeholder="ops@example.com"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Temporary Password (min 8 chars)
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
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
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button type="submit" disabled={saving} className="tg-btn-primary py-2 text-xs">
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Create Admin
              </button>
            </div>
          </form>
        </div>
      )}
    </AdminLayout>
  );
}
