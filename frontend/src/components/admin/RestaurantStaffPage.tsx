import { useCallback, useEffect, useState } from "react";
import {
  Ban,
  Copy,
  KeyRound,
  Loader2,
  MailPlus,
  Pencil,
  Plus,
  Power,
  RefreshCw,
  Search,
  ShieldCheck,
  Store,
  X,
} from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "./AdminLayout";
import { LoadingSpinner } from "../LoadingState";
import { useToast } from "../../context/ToastContext";
import type { AdminRestaurantRead, InvitationRead, RestaurantOwnerSummary } from "../../types/api";

const INVITE_STATUS_BADGE: Record<string, string> = {
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  accepted: "bg-forest-50 text-forest-700 border-forest-200",
  expired: "bg-stone-100 text-stone-700 border-stone-200",
  revoked: "bg-rose-50 text-rose-700 border-rose-200",
};

function generateTempPassword(length = 14): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%";
  const bytes = new Uint8Array(length);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
}

export function RestaurantStaffPage({
  mode,
}: {
  mode: "restaurant_owner" | "restaurant_manager";
}) {
  const { notify } = useToast();
  const isOwnerMode = mode === "restaurant_owner";
  const pageTitle = isOwnerMode ? "Restaurant Owners" : "Restaurant Managers";
  const pageSubtitle = isOwnerMode
    ? "Create RESTAURANT_OWNER accounts and assign one or multiple restaurants"
    : "Create RESTAURANT_MANAGER accounts and manage explicit multi-restaurant assignments";
  const singular = isOwnerMode ? "Owner" : "Manager";

  const [accounts, setAccounts] = useState<RestaurantOwnerSummary[]>([]);
  const [invitations, setInvitations] = useState<InvitationRead[]>([]);
  const [restaurants, setRestaurants] = useState<AdminRestaurantRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [inviteSearch, setInviteSearch] = useState("");
  const [inviteForm, setInviteForm] = useState<{
    full_name: string;
    email: string;
    restaurant_ids: string[];
  }>({ full_name: "", email: "", restaurant_ids: [] });
  const [devInviteLink, setDevInviteLink] = useState<{ email: string; url: string } | null>(null);
  const [busyInviteId, setBusyInviteId] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [busyStatusId, setBusyStatusId] = useState<string | null>(null);
  const [createdCreds, setCreatedCreds] = useState<{
    email: string;
    password: string;
    restaurants: string;
  } | null>(null);
  const [form, setForm] = useState<{
    full_name: string;
    email: string;
    password: string;
    restaurant_ids: string[];
  }>({
    full_name: "",
    email: "",
    password: "",
    restaurant_ids: [],
  });
  const [createRestSearch, setCreateRestSearch] = useState("");

  // Edit multi-restaurant assignments modal
  const [editingAccount, setEditingAccount] = useState<RestaurantOwnerSummary | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [editRestSearch, setEditRestSearch] = useState("");
  const [savingAssign, setSavingAssign] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, inviteList, restList] = await Promise.all([
        adminApi.restaurantOwners(mode),
        adminApi.invitations({ role: mode }),
        adminApi.restaurants(),
      ]);
      setAccounts(list);
      setInvitations(inviteList);
      setRestaurants(restList);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Could not load ${pageTitle.toLowerCase()}.`);
    } finally {
      setLoading(false);
    }
  }, [mode, pageTitle]);

  useEffect(() => {
    load();
  }, [load]);

  function toggleId(current: string[], rid: string): string[] {
    return current.includes(rid) ? current.filter((x) => x !== rid) : [...current, rid];
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (form.restaurant_ids.length === 0) {
      setFormError("Select at least one restaurant to assign.");
      return;
    }
    const tempPw = form.password.trim();
    if (!tempPw || tempPw.length < 8) {
      setFormError("Provide or generate a temporary password (min 8 characters).");
      return;
    }
    setSaving(true);
    try {
      const [primaryId, ...restIds] = form.restaurant_ids;
      const primary = await adminApi.assignRestaurantOwner(primaryId, {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        role: mode,
        password: tempPw,
      });
      // If multiple restaurants selected, replace assignments on the newly created/matched user.
      if (restIds.length > 0 && primary.owner_user_id) {
        await adminApi.replaceAssignments(primary.owner_user_id, form.restaurant_ids);
      }
      setCreatedCreds({
        email: primary.owner_email || form.email.trim(),
        password: tempPw,
        restaurants: form.restaurant_ids.join(", "),
      });
      notify("success", `Assigned ${primary.owner_email} to ${form.restaurant_ids.length} restaurant(s).`);
      setForm({ full_name: "", email: "", password: "", restaurant_ids: [] });
      setCreateRestSearch("");
      setCreateOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : `Could not create ${singular.toLowerCase()} account.`);
    } finally {
      setSaving(false);
    }
  }

  function openEditAssignments(acc: RestaurantOwnerSummary) {
    const ids =
      acc.assigned_restaurants && acc.assigned_restaurants.length > 0
        ? acc.assigned_restaurants.map((r) => r.id)
        : acc.restaurant_id
          ? [acc.restaurant_id]
          : [];
    setEditingAccount(acc);
    setSelectedIds(ids);
    setEditRestSearch("");
  }

  async function saveAssignments(e: React.FormEvent) {
    e.preventDefault();
    if (!editingAccount) return;
    setSavingAssign(true);
    try {
      await adminApi.replaceAssignments(editingAccount.id, selectedIds);
      notify(
        "success",
        `Updated ${editingAccount.email} assignments (${selectedIds.length} restaurant(s)).`,
      );
      setEditingAccount(null);
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update assignments.");
    } finally {
      setSavingAssign(false);
    }
  }

  async function handleToggleStatus(acc: RestaurantOwnerSummary) {
    const nextActive = !(acc.is_active ?? true);
    setBusyStatusId(acc.id);
    try {
      await adminApi.toggleManagerStatus(acc.id, nextActive);
      notify("info", `${acc.email} ${nextActive ? "activated" : "deactivated"}.`);
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update account status.");
    } finally {
      setBusyStatusId(null);
    }
  }

  async function handleSendInvitation(e: React.FormEvent) {
    e.preventDefault();
    setInviteError(null);
    if (inviteForm.restaurant_ids.length === 0) {
      setInviteError("Select at least one restaurant to assign.");
      return;
    }
    setInviting(true);
    try {
      const created = await adminApi.createInvitation({
        full_name: inviteForm.full_name.trim(),
        email: inviteForm.email.trim(),
        role: mode,
        restaurant_ids: inviteForm.restaurant_ids,
      });
      if (created.dev_invite_token) {
        setDevInviteLink({
          email: created.email,
          url: `${window.location.origin}/restaurant/login?invite_token=${created.dev_invite_token}`,
        });
      } else {
        setDevInviteLink(null);
      }
      if (created.email_sent) {
        notify("success", `Invitation email sent to ${created.email}.`);
      } else {
        notify(
          "info",
          `Invitation created for ${created.email}. SMTP is not configured or delivery failed — no email was sent.`,
        );
      }
      setInviteForm({ full_name: "", email: "", restaurant_ids: [] });
      setInviteSearch("");
      setInviteOpen(false);
      await load();
    } catch (err) {
      setInviteError(err instanceof ApiError ? err.message : "Could not create invitation.");
    } finally {
      setInviting(false);
    }
  }

  async function handleResendInvitation(inv: InvitationRead) {
    setBusyInviteId(inv.id);
    try {
      const updated = await adminApi.resendInvitation(inv.id);
      if (updated.dev_invite_token) {
        setDevInviteLink({
          email: updated.email,
          url: `${window.location.origin}/restaurant/login?invite_token=${updated.dev_invite_token}`,
        });
      }
      notify(
        updated.email_sent ? "success" : "info",
        updated.email_sent
          ? `Invitation resent to ${inv.email}. Previous link invalidated.`
          : `New invitation token issued for ${inv.email} (previous invalidated). SMTP not configured.`,
      );
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not resend invitation.");
    } finally {
      setBusyInviteId(null);
    }
  }

  async function handleRevokeInvitation(inv: InvitationRead) {
    setBusyInviteId(inv.id);
    try {
      await adminApi.revokeInvitation(inv.id);
      notify("info", `Invitation revoked for ${inv.email}.`);
      await load();
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not revoke invitation.");
    } finally {
      setBusyInviteId(null);
    }
  }

  const filterRestaurants = (q: string) => {
    const term = q.trim().toLowerCase();
    if (!term) return restaurants;
    return restaurants.filter(
      (r) =>
        r.id.toLowerCase().includes(term) ||
        r.name.toLowerCase().includes(term) ||
        r.city.toLowerCase().includes(term),
    );
  };

  return (
    <AdminLayout
      title={pageTitle}
      subtitle={pageSubtitle}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setInviteError(null);
              setInviteOpen(true);
            }}
            className="tg-btn-secondary py-2 text-xs"
          >
            <MailPlus className="h-3.5 w-3.5" />
            Invite {singular}
          </button>
          <button
            type="button"
            onClick={() => {
              setFormError(null);
              setCreateOpen(true);
            }}
            className="tg-btn-primary py-2 text-xs"
          >
            <Plus className="h-3.5 w-3.5" />
            Add {singular}
          </button>
        </div>
      }
    >
      <div className="space-y-5">
        <div className="flex items-start gap-2.5 rounded-2xl border border-forest-200 bg-forest-50 px-4 py-3 text-xs text-forest-900">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-forest-700" />
          <span>
            No public registration exists. Authorized <strong>OWNER</strong> and{" "}
            <strong>ADMIN</strong> users manage <strong>{mode.toUpperCase()}</strong> accounts here
            and explicitly assign one or multiple restaurants via{" "}
            <code className="font-mono">restaurant_assignments</code>. All staff sign in at{" "}
            <code className="font-mono">/restaurant/login</code>.
          </span>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        {createdCreds && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-950">
            <div className="space-y-0.5">
              <p className="font-bold">Temporary credentials created (shown once):</p>
              <p>
                Email: <code className="font-mono font-semibold">{createdCreds.email}</code> ·
                Password: <code className="font-mono font-semibold">{createdCreds.password}</code> ·
                Restaurants: <span className="font-semibold">{createdCreds.restaurants}</span>
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(
                    `Email: ${createdCreds.email}\nPassword: ${createdCreds.password}\nPortal: ${window.location.origin}/restaurant/login`,
                  );
                  notify("info", "Credentials copied to clipboard.");
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold hover:bg-amber-100"
              >
                <Copy className="h-3 w-3" />
                Copy
              </button>
              <button
                type="button"
                onClick={() => setCreatedCreds(null)}
                className="rounded-lg px-2 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {devInviteLink && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-blue-200 bg-blue-50 px-4 py-3 text-xs text-blue-950">
            <div className="space-y-0.5 min-w-0">
              <p className="font-bold">Development-only invitation link for {devInviteLink.email}:</p>
              <p className="break-all font-mono text-[11px]">{devInviteLink.url}</p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(devInviteLink.url);
                  notify("info", "Development invite link copied.");
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-blue-300 bg-white px-2.5 py-1 text-[11px] font-semibold hover:bg-blue-100"
              >
                <Copy className="h-3 w-3" />
                Copy Link
              </button>
              <button
                type="button"
                onClick={() => setDevInviteLink(null)}
                className="rounded-lg px-2 py-1 text-[11px] font-semibold text-blue-800 hover:bg-blue-100"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label={`Loading ${pageTitle.toLowerCase()}...`} />
            </div>
          ) : accounts.length === 0 ? (
            <div className="px-5 py-12 text-center text-sm text-ink-muted">
              No {pageTitle.toLowerCase()} created yet. Click <strong>Add {singular}</strong> to
              create an account and assign restaurants.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-5 py-3">Name</th>
                    <th className="px-5 py-3">Email</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Assigned Restaurants</th>
                    <th className="px-5 py-3">Created</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {accounts.map((acc) => {
                    const assigned = acc.assigned_restaurants ?? [];
                    const active = acc.is_active ?? true;
                    return (
                      <tr key={acc.id} className="hover:bg-canvas/60">
                        <td className="px-5 py-3 font-semibold text-ink">{acc.full_name}</td>
                        <td className="px-5 py-3 text-ink-muted">{acc.email}</td>
                        <td className="px-5 py-3">
                          <span
                            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                              active
                                ? "bg-forest-50 text-forest-700"
                                : "bg-rose-50 text-rose-700"
                            }`}
                          >
                            {active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="px-5 py-3">
                          {assigned.length > 0 ? (
                            <div className="flex flex-wrap gap-1.5">
                              {assigned.map((r) => (
                                <span
                                  key={r.id}
                                  className="inline-flex items-center gap-1 rounded-full border border-line bg-canvas px-2 py-0.5 text-[10px] font-semibold text-ink"
                                >
                                  <Store className="h-3 w-3 text-brand-600" />
                                  {r.name} ({r.id})
                                </span>
                              ))}
                            </div>
                          ) : (
                            <span className="text-ink-subtle">Unassigned</span>
                          )}
                        </td>
                        <td className="px-5 py-3 whitespace-nowrap text-ink-muted">
                          {new Date(acc.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-5 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => openEditAssignments(acc)}
                              className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink hover:bg-canvas"
                            >
                              <Pencil className="h-3 w-3" />
                              Assignments
                            </button>
                            <button
                              type="button"
                              disabled={busyStatusId === acc.id}
                              onClick={() => handleToggleStatus(acc)}
                              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold disabled:opacity-50 ${
                                active
                                  ? "border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100"
                                  : "border-forest-200 bg-forest-50 text-forest-700 hover:bg-forest-100"
                              }`}
                            >
                              <Power className="h-3 w-3" />
                              {active ? "Deactivate" : "Activate"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Invitations Table */}
        <section className="tg-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <div>
              <h2 className="text-sm font-bold text-ink">
                {singular} Invitations ({invitations.length})
              </h2>
              <p className="text-[11px] text-ink-muted">
                Single-use expiring invitations — plaintext passwords are never emailed
              </p>
            </div>
          </div>
          {invitations.length === 0 ? (
            <p className="px-5 py-8 text-center text-xs text-ink-muted">
              No {singular.toLowerCase()} invitations sent yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-5 py-3">Invitee</th>
                    <th className="px-5 py-3">Assigned Restaurants</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Expires</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {invitations.map((inv) => {
                    const canResend = inv.status === "pending" || inv.status === "expired";
                    const canRevoke = inv.status === "pending";
                    return (
                      <tr key={inv.id} className="hover:bg-canvas/60">
                        <td className="px-5 py-3">
                          <p className="font-semibold text-ink">{inv.full_name}</p>
                          <p className="text-[11px] text-ink-muted">{inv.email}</p>
                        </td>
                        <td className="px-5 py-3 text-ink-muted">
                          {inv.restaurant_names.join(", ")}
                        </td>
                        <td className="px-5 py-3">
                          <span
                            className={`inline-flex rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                              INVITE_STATUS_BADGE[inv.status] ?? "border-line bg-canvas text-ink-muted"
                            }`}
                          >
                            {inv.status}
                          </span>
                        </td>
                        <td className="px-5 py-3 whitespace-nowrap text-ink-muted">
                          {new Date(inv.expires_at).toLocaleString()}
                        </td>
                        <td className="px-5 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            {canResend && (
                              <button
                                type="button"
                                disabled={busyInviteId === inv.id}
                                onClick={() => handleResendInvitation(inv)}
                                className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink hover:bg-canvas disabled:opacity-50"
                              >
                                <RefreshCw className="h-3 w-3" />
                                Resend
                              </button>
                            )}
                            {canRevoke && (
                              <button
                                type="button"
                                disabled={busyInviteId === inv.id}
                                onClick={() => handleRevokeInvitation(inv)}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                              >
                                <Ban className="h-3 w-3" />
                                Revoke
                              </button>
                            )}
                            {!canResend && !canRevoke && (
                              <span className="text-[11px] text-ink-subtle">—</span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Invite Modal */}
      {inviteOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form
            onSubmit={handleSendInvitation}
            className="tg-card max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto p-6"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-ink">Invite {singular} by Email</h2>
              <button
                type="button"
                onClick={() => setInviteOpen(false)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {inviteError && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                {inviteError}
              </div>
            )}
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name *</label>
                <input
                  required
                  value={inviteForm.full_name}
                  onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
                  placeholder={isOwnerMode ? "Restaurant Owner Name" : "Manager Name"}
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
                  placeholder="partner@restaurant.com"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Assign Restaurants * ({inviteForm.restaurant_ids.length} selected)
                </label>
                <div className="relative mb-2">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-subtle" />
                  <input
                    value={inviteSearch}
                    onChange={(e) => setInviteSearch(e.target.value)}
                    placeholder="Filter restaurants by ID, name, or city..."
                    className="tg-input py-1.5 pl-8 text-xs"
                  />
                </div>
                <div className="max-h-48 space-y-1 overflow-y-auto rounded-xl border border-line bg-canvas/40 p-2">
                  {filterRestaurants(inviteSearch).map((r) => (
                    <label
                      key={r.id}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-white"
                    >
                      <input
                        type="checkbox"
                        checked={inviteForm.restaurant_ids.includes(r.id)}
                        onChange={() =>
                          setInviteForm({
                            ...inviteForm,
                            restaurant_ids: toggleId(inviteForm.restaurant_ids, r.id),
                          })
                        }
                      />
                      <span className="font-mono text-[10px] font-bold text-ink-subtle">{r.id}</span>
                      <span className="font-medium text-ink">{r.name}</span>
                      <span className="ml-auto text-[10px] text-ink-subtle">{r.city}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setInviteOpen(false)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button type="submit" disabled={inviting} className="tg-btn-primary py-2 text-xs">
                {inviting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Send Invitation
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Create Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form
            onSubmit={handleCreate}
            className="tg-card max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto p-6"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-ink">Create {singular} Account</h2>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {formError && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                {formError}
              </div>
            )}

            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Full Name *</label>
                <input
                  required
                  value={form.full_name}
                  onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                  placeholder={isOwnerMode ? "Restaurant Owner Name" : "Manager Name"}
                  className="tg-input py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">Email *</label>
                <input
                  type="email"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  placeholder="staff@restaurant.com"
                  className="tg-input py-2"
                />
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="block text-xs font-semibold text-ink">
                    Temporary Password (min 8 chars) *
                  </label>
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, password: generateTempPassword() })}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-forest-700 hover:underline"
                  >
                    <KeyRound className="h-3 w-3" />
                    Generate
                  </button>
                </div>
                <input
                  type="text"
                  required
                  minLength={8}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="Click Generate or enter temporary password"
                  className="tg-input py-2 font-mono text-xs"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-ink">
                  Assign Restaurants * ({form.restaurant_ids.length} selected)
                </label>
                <div className="relative mb-2">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-subtle" />
                  <input
                    value={createRestSearch}
                    onChange={(e) => setCreateRestSearch(e.target.value)}
                    placeholder="Filter restaurants by ID, name, or city..."
                    className="tg-input py-1.5 pl-8 text-xs"
                  />
                </div>
                <div className="max-h-48 space-y-1 overflow-y-auto rounded-xl border border-line bg-canvas/40 p-2">
                  {filterRestaurants(createRestSearch).map((r) => (
                    <label
                      key={r.id}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-white"
                    >
                      <input
                        type="checkbox"
                        checked={form.restaurant_ids.includes(r.id)}
                        onChange={() =>
                          setForm({ ...form, restaurant_ids: toggleId(form.restaurant_ids, r.id) })
                        }
                      />
                      <span className="font-mono text-[10px] font-bold text-ink-subtle">{r.id}</span>
                      <span className="font-medium text-ink">{r.name}</span>
                      <span className="ml-auto text-[10px] text-ink-subtle">{r.city}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="tg-btn-secondary py-2 text-xs"
              >
                Cancel
              </button>
              <button type="submit" disabled={saving} className="tg-btn-primary py-2 text-xs">
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Save &amp; Assign
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Edit Multi-Restaurant Assignments Modal */}
      {editingAccount && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-forest-900/45 p-4">
          <form
            onSubmit={saveAssignments}
            className="tg-card max-h-[90vh] w-full max-w-lg space-y-4 overflow-y-auto p-6"
          >
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-bold text-ink">Edit Restaurant Assignments</h2>
                <p className="text-xs text-ink-muted">
                  {editingAccount.full_name} ({editingAccount.email})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingAccount(null)}
                className="rounded-lg p-1 text-ink-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-subtle" />
              <input
                value={editRestSearch}
                onChange={(e) => setEditRestSearch(e.target.value)}
                placeholder="Search restaurants by ID, name, or city..."
                className="tg-input py-1.5 pl-8 text-xs"
              />
            </div>

            <div className="max-h-64 space-y-1 overflow-y-auto rounded-xl border border-line bg-canvas/40 p-2">
              {filterRestaurants(editRestSearch).map((r) => (
                <label
                  key={r.id}
                  className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-white"
                >
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(r.id)}
                    onChange={() => setSelectedIds(toggleId(selectedIds, r.id))}
                  />
                  <span className="font-mono text-[10px] font-bold text-ink-subtle">{r.id}</span>
                  <span className="font-medium text-ink">{r.name}</span>
                  <span className="ml-auto text-[10px] text-ink-subtle">{r.city}</span>
                </label>
              ))}
            </div>

            <div className="flex items-center justify-between pt-2">
              <span className="text-xs text-ink-muted">{selectedIds.length} restaurant(s) selected</span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setEditingAccount(null)}
                  className="tg-btn-secondary py-2 text-xs"
                >
                  Cancel
                </button>
                <button type="submit" disabled={savingAssign} className="tg-btn-primary py-2 text-xs">
                  {savingAssign && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Save Assignments
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </AdminLayout>
  );
}
