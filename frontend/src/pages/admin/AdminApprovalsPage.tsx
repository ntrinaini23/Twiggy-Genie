import { useCallback, useEffect, useState } from "react";
import { Check, Clock, RefreshCw, X } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { useToast } from "../../context/ToastContext";
import type { AdminRestaurantRead } from "../../types/api";

const APPROVAL_BADGE: Record<string, string> = {
  approved: "bg-forest-50 text-forest-700 border-forest-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  rejected: "bg-rose-50 text-rose-700 border-rose-200",
};

export function AdminApprovalsPage() {
  const { notify } = useToast();
  const [restaurants, setRestaurants] = useState<AdminRestaurantRead[]>([]);
  const [filter, setFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRestaurants(await adminApi.restaurants());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load restaurant approvals.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function setApproval(r: AdminRestaurantRead, status: "approved" | "pending" | "rejected") {
    setBusyId(r.id);
    try {
      const updated = await adminApi.updateRestaurant(r.id, { approval_status: status });
      setRestaurants((prev) =>
        prev.map((x) => (x.id === updated.id ? { ...x, approval_status: updated.approval_status } : x)),
      );
      notify("success", `${r.name} marked ${status}.`);
    } catch (err) {
      notify("error", err instanceof ApiError ? err.message : "Could not update approval status.");
    } finally {
      setBusyId(null);
    }
  }

  const filtered = filter
    ? restaurants.filter((r) => (r.approval_status || "approved") === filter)
    : restaurants;

  const counts = {
    all: restaurants.length,
    approved: restaurants.filter((r) => (r.approval_status || "approved") === "approved").length,
    pending: restaurants.filter((r) => r.approval_status === "pending").length,
    rejected: restaurants.filter((r) => r.approval_status === "rejected").length,
  };

  return (
    <AdminLayout
      title="Restaurant Approvals"
      subtitle="Review and approve, pause, or reject restaurants backed by SQLite"
      actions={
        <button type="button" onClick={load} className="tg-btn-secondary py-2 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="space-y-5">
        <div className="flex flex-wrap gap-2">
          {[
            { key: "", label: `All (${counts.all})` },
            { key: "pending", label: `Pending (${counts.pending})` },
            { key: "approved", label: `Approved (${counts.approved})` },
            { key: "rejected", label: `Rejected (${counts.rejected})` },
          ].map((tab) => (
            <button
              key={tab.key || "ALL"}
              type="button"
              onClick={() => setFilter(tab.key)}
              className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                filter === tab.key
                  ? "border-forest-600 bg-forest-600 text-white"
                  : "border-line bg-white text-ink-muted hover:bg-canvas"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <div className="tg-card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-12">
              <LoadingSpinner label="Loading approval queue..." />
            </div>
          ) : filtered.length === 0 ? (
            <p className="py-12 text-center text-sm text-ink-muted">
              No restaurants in this approval status.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <tr>
                    <th className="px-4 py-3">ID</th>
                    <th className="px-4 py-3">Restaurant</th>
                    <th className="px-4 py-3">City / Cuisine</th>
                    <th className="px-4 py-3">Owner</th>
                    <th className="px-4 py-3">Approval</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {filtered.map((r) => {
                    const st = r.approval_status || "approved";
                    return (
                      <tr key={r.id} className="hover:bg-canvas/60">
                        <td className="px-4 py-3 font-mono text-ink-muted">{r.id}</td>
                        <td className="px-4 py-3 font-semibold text-ink">{r.name}</td>
                        <td className="px-4 py-3 text-ink-muted">
                          {r.city} · {r.cuisine}
                        </td>
                        <td className="px-4 py-3 text-ink-muted">{r.owner_email || "Unassigned"}</td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-flex rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                              APPROVAL_BADGE[st] ?? ""
                            }`}
                          >
                            {st}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            {st !== "approved" && (
                              <button
                                type="button"
                                disabled={busyId === r.id}
                                onClick={() => setApproval(r, "approved")}
                                className="inline-flex items-center gap-1 rounded-lg border border-forest-200 bg-forest-50 px-2.5 py-1 text-[11px] font-semibold text-forest-700 hover:bg-forest-100"
                              >
                                <Check className="h-3 w-3" />
                                Approve
                              </button>
                            )}
                            {st !== "pending" && (
                              <button
                                type="button"
                                disabled={busyId === r.id}
                                onClick={() => setApproval(r, "pending")}
                                className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                              >
                                <Clock className="h-3 w-3" />
                                Pending
                              </button>
                            )}
                            {st !== "rejected" && (
                              <button
                                type="button"
                                disabled={busyId === r.id}
                                onClick={() => setApproval(r, "rejected")}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                              >
                                <X className="h-3 w-3" />
                                Reject
                              </button>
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
        </div>
      </div>
    </AdminLayout>
  );
}
