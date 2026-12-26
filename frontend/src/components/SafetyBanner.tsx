import { ShieldAlert } from "lucide-react";
import type { SafetyViolation } from "../types/api";

export function SafetyBanner({
  title,
  message,
  violations = [],
  onDismiss,
}: {
  title?: string;
  message: string;
  violations?: SafetyViolation[];
  onDismiss?: () => void;
}) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div>
            <p className="font-semibold">{title ?? "Action blocked by backend safety check"}</p>
            <p className="mt-0.5 text-rose-800">{message}</p>
            {violations.length > 0 && (
              <ul className="mt-2 space-y-1 text-xs text-rose-800">
                {violations.map((v, idx) => (
                  <li key={idx} className="rounded-md bg-rose-100/70 px-2 py-1">
                    <span className="font-mono font-semibold">{v.code}</span>
                    {v.dish_name ? ` — ${v.dish_name}` : ""}: {v.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            className="text-xs font-medium text-rose-700 underline hover:text-rose-900"
          >
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}
