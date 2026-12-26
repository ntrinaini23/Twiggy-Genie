import type { StatusBreakdownItem, TrendPoint } from "../../types/api";

const STATUS_COLORS: Record<string, string> = {
  PLACED: "#3B82F6",
  ACCEPTED: "#6366F1",
  REJECTED: "#F43F5E",
  PREPARING: "#D96B27",
  READY_FOR_PICKUP: "#0D9488",
  OUT_FOR_DELIVERY: "#EAB308",
  DELIVERED: "#1B4D3E",
  CANCELLED: "#DC2626",
};

const STATUS_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  REJECTED: "Rejected",
  PREPARING: "Preparing",
  READY_FOR_PICKUP: "Ready",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export function TrendBarChart({
  data,
  metric = "revenue",
  emptyLabel = "No recorded orders in this period yet.",
}: {
  data: TrendPoint[];
  metric?: "revenue" | "orders";
  emptyLabel?: string;
}) {
  if (!data.length) {
    return (
      <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-line-strong bg-canvas/60 text-xs text-ink-muted">
        {emptyLabel}
      </div>
    );
  }

  const values = data.map((d) => (metric === "revenue" ? d.revenue : d.orders));
  const maxVal = Math.max(1, ...values);

  return (
    <div className="space-y-3">
      <div className="flex h-48 items-end gap-2 border-b border-line pb-2 pt-4">
        {data.map((point) => {
          const val = metric === "revenue" ? point.revenue : point.orders;
          const heightPct = Math.max(4, Math.round((val / maxVal) * 100));
          const label = metric === "revenue" ? `₹${val.toLocaleString("en-IN")}` : `${val} orders`;
          return (
            <div key={point.date} className="group flex flex-1 flex-col items-center justify-end gap-1.5 h-full">
              <div className="relative flex w-full flex-1 items-end justify-center">
                <div
                  className="pointer-events-none absolute -top-7 hidden whitespace-nowrap rounded-lg bg-forest-800 px-2 py-0.5 text-[10px] font-semibold text-white shadow group-hover:block"
                >
                  {label}
                </div>
                <div
                  className={`w-full max-w-[36px] rounded-t-lg transition-all duration-300 ${
                    metric === "revenue"
                      ? "bg-forest-600 group-hover:bg-forest-500"
                      : "bg-brand-500 group-hover:bg-brand-400"
                  }`}
                  style={{ height: `${heightPct}%` }}
                  title={`${point.date}: ${label}`}
                />
              </div>
            </div>
          );
        })}
      </div>
      <div className="flex items-center justify-between gap-2 text-[10px] font-medium text-ink-subtle tabular-nums">
        <span>{data[0]?.date}</span>
        {data.length > 2 && <span>{data[Math.floor(data.length / 2)]?.date}</span>}
        <span>{data[data.length - 1]?.date}</span>
      </div>
    </div>
  );
}

export function StatusDonutChart({ data }: { data: StatusBreakdownItem[] }) {
  const nonZero = data.filter((d) => d.count > 0);
  const total = nonZero.reduce((sum, d) => sum + d.count, 0);

  if (total === 0) {
    return (
      <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-line-strong bg-canvas/60 text-xs text-ink-muted">
        No order status data recorded yet.
      </div>
    );
  }

  const radius = 56;
  const strokeWidth = 18;
  const circumference = 2 * Math.PI * radius;
  let cumulativeOffset = 0;

  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="relative flex h-40 w-40 shrink-0 items-center justify-center">
        <svg viewBox="0 0 150 150" className="h-full w-full -rotate-90">
          <circle
            cx="75"
            cy="75"
            r={radius}
            fill="none"
            stroke="#ECEAE2"
            strokeWidth={strokeWidth}
          />
          {nonZero.map((item) => {
            const frac = item.count / total;
            const dash = frac * circumference;
            const seg = (
              <circle
                key={item.status}
                cx="75"
                cy="75"
                r={radius}
                fill="none"
                stroke={STATUS_COLORS[item.status] ?? "#64748B"}
                strokeWidth={strokeWidth}
                strokeDasharray={`${dash} ${circumference - dash}`}
                strokeDashoffset={-cumulativeOffset}
                strokeLinecap="butt"
              >
                <title>
                  {STATUS_LABELS[item.status] ?? item.status}: {item.count}
                </title>
              </circle>
            );
            cumulativeOffset += dash;
            return seg;
          })}
        </svg>
        <div className="absolute text-center">
          <span className="block text-2xl font-bold tabular-nums text-ink">{total}</span>
          <span className="text-[10px] font-medium uppercase tracking-wider text-ink-subtle">
            Orders
          </span>
        </div>
      </div>

      <div className="grid w-full grid-cols-1 gap-1.5 text-xs sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
        {data.map((item) => (
          <div key={item.status} className="flex items-center justify-between gap-2 rounded-lg bg-canvas px-2.5 py-1.5">
            <span className="flex items-center gap-1.5 whitespace-nowrap text-ink-muted">
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: STATUS_COLORS[item.status] ?? "#64748B" }}
              />
              {STATUS_LABELS[item.status] ?? item.status}
            </span>
            <span className="font-bold tabular-nums text-ink">{item.count}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function HorizontalBarList({
  items,
  emptyLabel = "No data yet.",
}: {
  items: Array<{ label: string; sublabel?: string; value: number; valueLabel: string; color?: string }>;
  emptyLabel?: string;
}) {
  if (!items.length) {
    return (
      <div className="flex h-36 items-center justify-center rounded-xl border border-dashed border-line-strong bg-canvas/60 text-xs text-ink-muted">
        {emptyLabel}
      </div>
    );
  }
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="space-y-3">
      {items.map((item, idx) => (
        <div key={`${item.label}-${idx}`} className="space-y-1">
          <div className="flex items-baseline justify-between gap-3 text-xs">
            <div className="min-w-0">
              <span className="font-semibold text-ink">{item.label}</span>
              {item.sublabel && <span className="ml-1.5 text-ink-subtle">{item.sublabel}</span>}
            </div>
            <span className="shrink-0 font-semibold tabular-nums text-ink">{item.valueLabel}</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-canvas">
            <div
              className={`h-full rounded-full transition-all duration-300 ${item.color ?? "bg-forest-600"}`}
              style={{ width: `${Math.max(4, Math.round((item.value / max) * 100))}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
