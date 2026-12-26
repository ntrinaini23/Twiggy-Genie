import { useState } from "react";
import { Loader2, ShieldCheck, Sparkles, Store } from "lucide-react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { PasswordResetPanel } from "../components/auth/PasswordResetPanel";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { resolvePostLoginRoute } from "../utils/roleRouting";

export function LoginPage() {
  const { login } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const urlResetToken = searchParams.get("reset_token") ?? "";
  const redirectTo = (location.state as { from?: string } | null)?.from ?? null;

  const [mode, setMode] = useState<"login" | "reset">(urlResetToken ? "reset" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setSubmitting(true);
    try {
      const me = await login({ email: email.trim(), password });
      notify("success", "Signed in to Twiggy Genie.");
      // Destination is derived strictly from the backend-verified user role.
      navigate(resolvePostLoginRoute(me.role, redirectTo), { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  function exitReset(msg?: string) {
    if (urlResetToken) {
      setSearchParams({}, { replace: true });
    }
    setMode("login");
    setError(null);
    if (msg) setSuccessMsg(msg);
  }

  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Left brand panel */}
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-forest-700 p-10 text-white lg:flex">
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full opacity-15"
          viewBox="0 0 500 800"
          preserveAspectRatio="xMidYMid slice"
          aria-hidden="true"
        >
          <circle cx="420" cy="120" r="200" fill="none" stroke="#ECA06C" strokeWidth="2" />
          <circle cx="60" cy="700" r="180" fill="#286B57" />
        </svg>

        <Link to="/" className="relative flex items-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-500 text-white shadow">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <span className="block text-lg font-bold tracking-tight">Twiggy Genie</span>
            <span className="block text-[10px] uppercase tracking-widest text-forest-200">
              AI Food Ordering Platform
            </span>
          </div>
        </Link>

        <div className="relative space-y-4">
          <h1 className="text-3xl font-bold leading-tight tracking-tight">
            Thoughtful food ordering, protected by deterministic safety checks.
          </h1>
          <p className="text-sm leading-relaxed text-forest-100/90">
            Browse real menus across 6 cities, order by text or voice via Genie AI, and track every
            order live with transparent confirmation steps.
          </p>
          <div className="grid grid-cols-2 gap-3 pt-2 text-xs">
            <div className="rounded-2xl border border-white/15 bg-white/10 p-3.5">
              <ShieldCheck className="mb-1.5 h-4 w-4 text-emerald-300" />
              <p className="font-semibold">Diet &amp; Allergen Guard</p>
              <p className="mt-0.5 text-forest-100/80">Enforced on backend &amp; MCP</p>
            </div>
            <div className="rounded-2xl border border-white/15 bg-white/10 p-3.5">
              <Sparkles className="mb-1.5 h-4 w-4 text-brand-300" />
              <p className="font-semibold">Genie Voice &amp; Chat</p>
              <p className="mt-0.5 text-forest-100/80">Powered by Gemini + MCP</p>
            </div>
          </div>
        </div>

        <p className="relative text-xs text-forest-200/80">
          Twiggy Genie · JWT &amp; Bearer Authentication
        </p>
      </div>

      {/* Right form panel */}
      <div className="flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md space-y-5">
          <div className="text-center lg:text-left">
            <Link to="/" className="mb-5 inline-flex items-center gap-2 lg:hidden">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest-600 text-white">
                <Sparkles className="h-5 w-5" />
              </div>
              <span className="text-lg font-bold text-ink">Twiggy Genie</span>
            </Link>
            <h2 className="text-2xl font-bold tracking-tight text-ink">
              {mode === "reset" ? "Account Recovery" : "Sign in to Twiggy Genie"}
            </h2>
            <p className="mt-1 text-sm text-ink-muted">
              {mode === "reset"
                ? "Secure single-use password reset for Customer, Admin, and Owner accounts."
                : "Your workspace is selected automatically from your verified account role."}
            </p>
          </div>

          <div className="tg-card space-y-4 p-6 sm:p-7">
            {mode === "reset" ? (
              <PasswordResetPanel
                portal="main"
                initialToken={urlResetToken}
                initialEmail={email}
                onBackToLogin={() => exitReset()}
                onResetSuccess={(msg) => exitReset(msg)}
              />
            ) : (
              <>
                {error && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
                    {error}
                  </div>
                )}
                {successMsg && (
                  <div className="rounded-xl border border-forest-200 bg-forest-50 px-3.5 py-2.5 text-xs font-medium text-forest-800">
                    {successMsg}
                  </div>
                )}

                <form onSubmit={handleSubmit} className="space-y-4">
                  <div className="space-y-1.5">
                    <label htmlFor="email" className="block text-xs font-semibold text-ink">
                      Email address
                    </label>
                    <input
                      id="email"
                      type="email"
                      required
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="tg-input"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <label htmlFor="password" className="block text-xs font-semibold text-ink">
                        Password
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setError(null);
                          setSuccessMsg(null);
                          setMode("reset");
                        }}
                        className="text-xs font-semibold text-forest-600 hover:underline"
                      >
                        Forgot password?
                      </button>
                    </div>
                    <input
                      id="password"
                      type="password"
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="tg-input"
                    />
                  </div>

                  <button type="submit" disabled={submitting} className="tg-btn-primary w-full py-3">
                    {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                    Sign in
                  </button>
                </form>

                <p className="text-center text-xs text-ink-muted">
                  New customer?{" "}
                  <Link to="/signup" className="font-semibold text-forest-600 hover:underline">
                    Create an account
                  </Link>
                </p>

                <div className="space-y-2 border-t border-line pt-4 text-center text-[11px] text-ink-subtle">
                  <p className="rounded-xl border border-forest-100 bg-forest-50/70 px-3 py-2 text-forest-900">
                    <strong>Platform OWNER / ADMIN:</strong> Sign in above with your administrator
                    credentials — the backend automatically routes you to{" "}
                    <code className="font-mono font-semibold">/admin</code>.
                  </p>
                  <Link
                    to="/restaurant/login"
                    className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-brand-200 bg-brand-50 px-3 py-2 text-xs font-semibold text-brand-700 transition hover:bg-brand-100"
                  >
                    <Store className="h-3.5 w-3.5" />
                    Restaurant Manager Portal
                  </Link>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
