import { useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { adminApi } from "../../api/admin";
import { ApiError } from "../../api/client";
import { AdminLayout } from "../../components/admin/AdminLayout";
import { LoadingSpinner } from "../../components/LoadingState";
import { useAuth } from "../../context/AuthContext";
import type { SystemHealthResponse } from "../../types/api";

export function AdminSettingsPage() {
  const { user } = useAuth();
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadHealth() {
    setLoading(true);
    setError(null);
    try {
      setHealth(await adminApi.systemHealth());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load system health.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadHealth();
  }, []);

  return (
    <AdminLayout
      title="System Health & Settings"
      subtitle="OWNER-only live runtime status, authorization model, and platform data scope"
      actions={
        <button type="button" onClick={loadHealth} className="tg-btn-secondary py-2 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="max-w-4xl space-y-5">
        {/* Live System Health */}
        <section className="tg-card p-6 space-y-4">
          <div className="flex items-center gap-2.5">
            <Activity className="h-5 w-5 text-forest-600" />
            <h2 className="text-base font-bold text-ink">Live System Health</h2>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
              {error}
            </div>
          )}

          {loading && !health ? (
            <div className="flex justify-center py-8">
              <LoadingSpinner label="Probing backend health..." />
            </div>
          ) : health ? (
            <div className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
              <HealthStat label="API Status" value={health.status.toUpperCase()} ok={health.status === "ok"} />
              <HealthStat label="Database" value={health.database_connected ? `SQLite ${health.sqlite_version}` : "Down"} ok={health.database_connected} />
              <HealthStat label="Gemini API Key" value={health.gemini_api_key_configured ? `Configured (${health.gemini_model})` : "Missing"} ok={health.gemini_api_key_configured} />
              <HealthStat label="Order Simulator" value={health.order_simulator_enabled ? `On (${health.order_simulator_interval_seconds}s)` : "Off"} ok={health.order_simulator_enabled} />
              <HealthStat label="Owners / Admins" value={`${health.owners_count} / ${health.admins_count}`} ok />
              <HealthStat label="Customers" value={String(health.customers_count)} ok />
              <HealthStat label="Restaurants / Dishes" value={`${health.restaurants_count} / ${health.dishes_count}`} ok />
              <HealthStat label="Total Orders" value={String(health.orders_count)} ok />
            </div>
          ) : null}

          {health && (
            <p className="text-[11px] text-ink-subtle">
              Environment: <strong>{health.environment}</strong> · Python {health.python_version} · MCP endpoint:{" "}
              <code className="font-mono">{health.mcp_endpoint}</code> · Checked at{" "}
              {new Date(health.server_time_utc).toLocaleString()}
            </p>
          )}
        </section>

        {/* Authorization Model */}
        <section className="tg-card p-6 space-y-3">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-forest-600" />
            <h2 className="text-base font-bold text-ink">Role-Based Access Model</h2>
          </div>
          <p className="text-sm leading-relaxed text-ink-muted">
            Every privileged endpoint verifies the user&apos;s <strong>live database role</strong>:
            <code className="ml-1 font-mono text-xs">OWNER</code> has full access including Admin Management &amp; System Health;{" "}
            <code className="font-mono text-xs">ADMIN</code> accesses operational orders, restaurants, menus, customers, and analytics;{" "}
            <code className="font-mono text-xs">CUSTOMER</code> is strictly restricted to customer features. Public signup and eval tokens are hardcoded to{" "}
            <code className="font-mono text-xs">role=&quot;customer&quot;</code>.
          </p>
          <div className="rounded-xl bg-canvas px-4 py-3 text-xs text-ink-muted">
            Signed in as <strong className="text-ink">{user?.email}</strong> · Role:{" "}
            <strong className="uppercase text-brand-700">{user?.role}</strong>
          </div>
        </section>

        {/* Provisioning Reference */}
        <section className="tg-card p-6 space-y-3">
          <div className="flex items-center gap-2.5">
            <Lock className="h-5 w-5 text-brand-600" />
            <h2 className="text-base font-bold text-ink">Initial Owner Provisioning</h2>
          </div>
          <p className="text-xs leading-relaxed text-ink-muted">
            Create the initial OWNER account locally via environment variables (never exposed via HTTP and never hardcoded):
          </p>
          <pre className="overflow-x-auto rounded-xl bg-forest-900 p-4 text-[11px] text-forest-100">
{`$env:OWNER_EMAIL="owner@example.com"
$env:OWNER_PASSWORD="YourStrongOwnerPassword1!"
python -m app.init_owner`}
          </pre>
        </section>

        <section className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div className="space-y-1">
            <p className="font-bold">Known Dataset Scope</p>
            <p>
              Inventory stock levels, per-user phone numbers, verified ingredient lists, and hosted dish images are not present in the supplied dataset and are intentionally not mocked.
            </p>
          </div>
        </section>
      </div>
    </AdminLayout>
  );
}

function HealthStat({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-canvas p-3">
      <div className="flex items-center justify-between gap-1">
        <span className="text-[11px] text-ink-subtle">{label}</span>
        <CheckCircle2 className={`h-3.5 w-3.5 ${ok ? "text-forest-600" : "text-amber-500"}`} />
      </div>
      <p className="mt-1 font-bold text-ink truncate" title={value}>
        {value}
      </p>
    </div>
  );
}
