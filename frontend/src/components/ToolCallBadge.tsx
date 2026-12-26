import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, ShieldX, Wrench } from "lucide-react";
import type { ToolCallTrace } from "../types/api";

export function ToolCallBadge({ traces }: { traces: ToolCallTrace[] }) {
  const [open, setOpen] = useState(false);

  if (traces.length === 0) return null;

  return (
    <div className="mt-2 rounded-xl border border-stone-200 bg-stone-50/90 text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-2 text-left font-medium text-stone-600 hover:text-stone-900"
      >
        <span className="flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5" />
          MCP tools invoked ({traces.length})
        </span>
        {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
      </button>
      {open && (
        <div className="space-y-1.5 border-t border-stone-200 px-3 py-2">
          {traces.map((t, i) => (
            <div key={i} className="rounded-lg border border-stone-200 bg-white p-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-stone-800">{t.name}</span>
                {t.ok ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    OK
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-rose-700">
                    <ShieldX className="h-3.5 w-3.5" />
                    {t.blocked_reason || `HTTP ${t.status_code ?? 400}`}
                  </span>
                )}
              </div>
              <pre className="mt-1 overflow-x-auto text-[10px] text-stone-500">
                {JSON.stringify(t.arguments)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
