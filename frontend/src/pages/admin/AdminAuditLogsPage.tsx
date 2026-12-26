import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ScrollText } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import type { AdminAuditLogRead } from "../../types/api";

export function AdminAuditLogsPage() {
  const [logs, setLogs] = useState<AdminAuditLogRead[]>([]);
  const [actionFilter, setActionFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setLogs(
        await adminApi.auditLogs({
          action: actionFilter.trim() || undefined,
          limit: 150,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [actionFilter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <AdminLayout
      title="Audit Logs"
      subtitle="Immutable record of privileged platform and restaurant administration actions"
      actions={
        <div className="flex items-center gap-2">
          <input
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            placeholder="Filter by exact action..."
            className="tg-input w-48 py-1.5 text-xs"
          />
          <button type="button" onClick={load} className="tg-btn-secondary py-2 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      }
    >
      {error && (
        <div className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      <div className="tg-card overflow-hidden">
        {loading && logs.length === 0 ? (
          <div className="flex justify-center py-14">
            <LoadingSpinner label="Loading audit logs..." />
          </div>
        ) : logs.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-xs text-ink-muted">
            <ScrollText className="h-6 w-6 text-ink-subtle" />
            No audit events recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-canvas text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                <tr>
                  <th className="px-4 py-3">Timestamp</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Target</th>
                  <th className="px-4 py-3">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {logs.map((entry) => (
                  <tr key={entry.id} className="hover:bg-canvas/50">
                    <td className="px-4 py-3 whitespace-nowrap text-ink-muted">
                      {new Date(entry.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-semibold text-ink">{entry.actor_email || "system"}</p>
                      <p className="text-[10px] uppercase text-ink-subtle">{entry.actor_role}</p>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-full border border-forest-200 bg-forest-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-forest-700">
                        {entry.action}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-ink-muted">
                      {entry.target_type}:{entry.target_id.slice(0, 12)}
                    </td>
                    <td className="max-w-sm truncate px-4 py-3 font-mono text-[10px] text-ink-subtle">
                      {JSON.stringify(entry.details)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </AdminLayout>
  );
}
