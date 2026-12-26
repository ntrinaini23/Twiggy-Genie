import { useState } from "react";
import { Info, LogOut, ShieldCheck, User, Volume2, VolumeX } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";

const MUTE_STORAGE_KEY = "twiggy_genie_tts_muted";

export function SettingsPage() {
  const { user, logout } = useAuth();
  const { notify } = useToast();

  const [ttsMuted, setTtsMuted] = useState<boolean>(() => {
    try {
      return localStorage.getItem(MUTE_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });

  function toggleVoiceAutoSpeak() {
    const next = !ttsMuted;
    setTtsMuted(next);
    try {
      localStorage.setItem(MUTE_STORAGE_KEY, String(next));
      notify("info", next ? "Genie voice playback muted by default." : "Genie voice playback enabled.");
    } catch {
      // ignore
    }
  }

  function clearChatHistory() {
    if (!user) return;
    try {
      sessionStorage.removeItem(`twiggy_genie_chat_${user.id}`);
      sessionStorage.removeItem(`twiggy_genie_chat_${user.id}_profile_sig`);
      notify("success", "Saved Genie chat history cleared for this session.");
    } catch {
      notify("error", "Could not clear session history.");
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-ink">Settings</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Manage voice playback, session storage, and account preferences.
        </p>
      </div>

      {/* Voice & Assistant Settings */}
      <section className="tg-card p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest-50 text-forest-600">
            {ttsMuted ? <VolumeX className="h-5 w-5" /> : <Volume2 className="h-5 w-5" />}
          </div>
          <div>
            <h2 className="text-base font-bold text-ink">Voice Assistant</h2>
            <p className="text-xs text-ink-muted">Browser Text-to-Speech preference for Genie AI</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-canvas px-4 py-3">
          <div>
            <p className="text-sm font-semibold text-ink">Auto-speak Genie responses</p>
            <p className="text-xs text-ink-muted">
              Read assistant replies and order previews aloud using your browser&apos;s SpeechSynthesis API.
            </p>
          </div>
          <button
            type="button"
            onClick={toggleVoiceAutoSpeak}
            className={`rounded-xl px-4 py-2 text-xs font-semibold transition ${
              !ttsMuted
                ? "bg-forest-600 text-white hover:bg-forest-700"
                : "border border-line-strong bg-white text-ink hover:bg-surface"
            }`}
          >
            {!ttsMuted ? "Enabled" : "Muted"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-canvas px-4 py-3">
          <div>
            <p className="text-sm font-semibold text-ink">Clear local chat transcript</p>
            <p className="text-xs text-ink-muted">
              Removes cached conversation messages from this browser tab. Orders and profile are never affected.
            </p>
          </div>
          <button type="button" onClick={clearChatHistory} className="tg-btn-secondary py-2 text-xs">
            Clear transcript
          </button>
        </div>
      </section>

      {/* Dietary Profile Shortcut */}
      <section className="tg-card p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-ink">Dietary &amp; Delivery Profile</h2>
            <p className="text-xs text-ink-muted">
              Authoritative backend state used for cart and checkout safety enforcement.
            </p>
          </div>
        </div>

        <div className="grid gap-3 text-xs sm:grid-cols-3">
          <div className="rounded-xl bg-canvas p-3">
            <span className="text-ink-subtle">Active Diet</span>
            <p className="mt-1 font-bold uppercase text-ink">{user?.diet ?? "—"}</p>
          </div>
          <div className="rounded-xl bg-canvas p-3">
            <span className="text-ink-subtle">Profile City</span>
            <p className="mt-1 font-bold text-ink">{user?.city ?? "—"}</p>
          </div>
          <div className="rounded-xl bg-canvas p-3">
            <span className="text-ink-subtle">Default Budget</span>
            <p className="mt-1 font-bold tabular-nums text-ink">
              {user?.default_budget ? `₹${user.default_budget}` : "Not set"}
            </p>
          </div>
        </div>

        <div className="flex items-start gap-2 rounded-xl border border-line bg-canvas/70 px-3.5 py-2.5 text-xs text-ink-muted">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-forest-600" />
          <span>
            Phone numbers are not yet stored on the backend <code className="font-mono">User</code> model, so no placeholder phone field is shown here.
          </span>
        </div>

        <div className="flex flex-wrap gap-2">
          <Link to="/profile" className="tg-btn-primary py-2 text-xs">
            <User className="h-3.5 w-3.5" />
            Edit Dietary Profile
          </Link>
          <button
            type="button"
            onClick={logout}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </section>
    </div>
  );
}
