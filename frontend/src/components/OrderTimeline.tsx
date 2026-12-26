import { Check, ChefHat, ClipboardCheck, PackageCheck, Truck, XCircle } from "lucide-react";
import type { OrderStatus } from "../types/api";

const STEPS: { status: OrderStatus; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { status: "PLACED", label: "Placed", icon: ClipboardCheck },
  { status: "ACCEPTED", label: "Accepted", icon: Check },
  { status: "PREPARING", label: "Preparing", icon: ChefHat },
  { status: "READY_FOR_PICKUP", label: "Ready", icon: PackageCheck },
  { status: "OUT_FOR_DELIVERY", label: "On the way", icon: Truck },
  { status: "DELIVERED", label: "Delivered", icon: PackageCheck },
];

export function OrderTimeline({ status }: { status: OrderStatus }) {
  if (status === "CANCELLED" || status === "REJECTED") {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm font-medium text-rose-800">
        <XCircle className="h-4 w-4 shrink-0 text-rose-600" />
        {status === "REJECTED" ? "Order was rejected by the restaurant." : "Order was cancelled."}
      </div>
    );
  }

  const activeIdx = STEPS.findIndex((s) => s.status === status);

  return (
    <div className="overflow-x-auto pb-1">
      <div className="flex min-w-[420px] items-center justify-between gap-2">
        {STEPS.map((step, idx) => {
          const Icon = step.icon;
          const completed = idx < activeIdx;
          const current = idx === activeIdx;
          return (
            <div key={step.status} className="flex flex-1 items-center last:flex-none">
              <div className="flex flex-col items-center gap-1.5">
                <div
                  className={`flex h-9 w-9 items-center justify-center rounded-full border-2 transition ${
                    completed
                      ? "border-forest-600 bg-forest-600 text-white"
                      : current
                        ? "border-brand-500 bg-brand-50 text-brand-700 ring-4 ring-brand-100"
                        : "border-line-strong bg-white text-ink-subtle"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </div>
                <span
                  className={`whitespace-nowrap text-[11px] font-semibold ${
                    completed
                      ? "text-forest-700"
                      : current
                        ? "text-brand-700"
                        : "text-ink-subtle"
                  }`}
                >
                  {step.label}
                </span>
              </div>
              {idx < STEPS.length - 1 && (
                <div
                  className={`mx-2 mb-5 h-0.5 flex-1 rounded ${
                    idx < activeIdx ? "bg-forest-600" : "bg-line"
                  }`}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
