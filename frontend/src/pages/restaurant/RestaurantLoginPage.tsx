import { useState } from "react";
import { KeyRound, Loader2, ShieldCheck, Store } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../../api/client";
import { InvitationAcceptPanel } from "../../components/auth/InvitationAcceptPanel";
import { PasswordResetPanel } from "../../components/auth/PasswordResetPanel";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";

export function RestaurantLoginPage() {
  const { login, logout } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const urlResetToken = searchParams.get("reset_token") ?? "";
  const urlInviteToken = searchParams.get("invite_token") ?? "";

  const [mode, setMode] = useState<"login" | "reset" | "invite">(
    urlInviteToken ? "invite" : urlResetToken ? "reset" : "login",
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const me = await login({ email: email.trim(), password });
      if (me.role !== "restaurant_manager" && me.role !== "restaurant_owner") {
        logout();
        setError(
          "This portal is exclusively for assigned RESTAURANT_MANAGER / RESTAURANT_OWNER accounts.",
        );
        return;
      }
      notify("success", "Signed in to Restaurant Dashboard.");
      navigate("/restaurant/dashboard", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invalid email or password.");
    } finally {
      setSubmitting(false);
    }
  }

  function exitSpecial(msg?: string) {
    if (urlResetToken || urlInviteToken) {
      setSearchParams({}, { replace: true });
    }
    setMode("login");
    setError(null);
    if (msg) setInfoMsg(msg);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-500 text-white shadow">
            {mode === "login" ? <Store className="h-6 w-6" /> : <KeyRound className="h-6 w-6" />}
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-ink">
            {mode === "invite"
              ? "Accept Restaurant Invitation"
              : mode === "login"
                ? "Restaurant Manager Portal"
                : "Manager Account Recovery"}
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            {mode === "invite"
              ? "Set your password to activate your assigned restaurant account."
              : mode === "login"
                ? "Sign in to accept orders, update kitchen statuses, and manage your menu."
                : "Secure single-use password reset for assigned restaurant accounts."}
          </p>
        </div>

        <div className="tg-card space-y-4 p-6 sm:p-7">
          {mode === "invite" ? (
            <InvitationAcceptPanel
              inviteToken={urlInviteToken}
              onBackToLogin={() => exitSpecial()}
              onAccepted={() => {
                notify("success", "Account activated! Welcome to your Restaurant Dashboard.");
                navigate("/restaurant/dashboard", { replace: true });
              }}
            />
          ) : mode === "reset" ? (
            <PasswordResetPanel
              portal="restaurant"
              initialToken={urlResetToken}
              initialEmail={email}
              onBackToLogin={() => exitSpecial()}
              onResetSuccess={(msg) => exitSpecial(msg)}
            />
          ) : (
            <>
              {error && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
                  {error}
                </div>
              )}
              {infoMsg && (
                <div className="rounded-xl border border-forest-200 bg-forest-50 px-3.5 py-2.5 text-xs font-medium text-forest-800">
                  {infoMsg}
                </div>
              )}

              <form onSubmit={handleLogin} className="space-y-4">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink">Email</label>
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="manager@restaurant.com"
                    className="tg-input"
                  />
                </div>
                <div>
                  <div className="mb-1 flex items-center justify-between">
                    <label className="block text-xs font-semibold text-ink">Password</label>
                    <button
                      type="button"
                      onClick={() => {
                        setError(null);
                        setInfoMsg(null);
                        setMode("reset");
                      }}
                      className="text-xs font-semibold text-forest-700 hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <input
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
                  Sign in to Dashboard
                </button>
              </form>

              <div className="space-y-3 border-t border-line pt-4 text-center text-xs text-ink-muted">
                <p className="rounded-xl border border-line bg-canvas px-3 py-2 text-[11px] leading-relaxed text-ink-muted">
                  Restaurant accounts are created and invited by authorized platform administrators.
                  Public self-registration is not available.
                </p>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1.5 font-semibold text-forest-700 hover:underline"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Customer / OWNER / ADMIN Login
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
