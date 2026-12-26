import { useEffect, useState } from "react";
import { CheckCircle2, KeyRound, Loader2 } from "lucide-react";
import { authApi } from "../../api/auth";
import { ApiError } from "../../api/client";

export function PasswordResetPanel({
  portal,
  initialToken = "",
  initialEmail = "",
  onBackToLogin,
  onResetSuccess,
}: {
  portal: "main" | "restaurant";
  initialToken?: string;
  initialEmail?: string;
  onBackToLogin: () => void;
  onResetSuccess?: (message: string) => void;
}) {
  const [step, setStep] = useState<"request" | "validating" | "confirm">(
    initialToken ? "validating" : "request",
  );
  const [email, setEmail] = useState(initialEmail);
  const [token, setToken] = useState(initialToken);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!initialToken) return;
    let cancelled = false;
    setStep("validating");
    setError(null);
    authApi
      .validatePasswordReset(initialToken)
      .then((res) => {
        if (cancelled) return;
        if (res.valid) {
          setToken(initialToken);
          setStep("confirm");
          setInfoMsg("Reset link verified. Choose a new password below.");
        } else {
          setStep("request");
          setError(res.reason || "This password reset link is invalid or has expired.");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStep("request");
          setError("Could not validate reset link. Request a new one below.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [initialToken]);

  async function handleRequest(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const res = await authApi.requestPasswordReset(email.trim(), portal);
      setInfoMsg(res.message);
      if (res.dev_reset_token) {
        setToken(res.dev_reset_token);
        setStep("confirm");
      } else {
        setStep("confirm");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not request password reset.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirm(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await authApi.confirmPasswordReset(token.trim(), newPassword);
      setNewPassword("");
      setConfirmPassword("");
      setToken("");
      if (onResetSuccess) {
        onResetSuccess(res.message);
      } else {
        setInfoMsg(res.message);
        onBackToLogin();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update password.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-ink">
        <KeyRound className="h-4 w-4 text-forest-600" />
        <h3 className="text-sm font-bold">
          {portal === "restaurant" ? "Reset Restaurant Manager Password" : "Reset Your Password"}
        </h3>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}
      {infoMsg && (
        <div className="flex items-start gap-2 rounded-xl border border-forest-200 bg-forest-50 px-3.5 py-2.5 text-xs font-medium text-forest-800">
          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-forest-600" />
          <span>{infoMsg}</span>
        </div>
      )}

      {step === "validating" && (
        <div className="flex items-center gap-2 py-4 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-forest-600" />
          Validating reset token...
        </div>
      )}

      {step === "request" && (
        <form onSubmit={handleRequest} className="space-y-3.5">
          <p className="text-xs text-ink-muted">
            Enter your registered email address. If an account exists, we&apos;ll send a single-use,
            time-limited reset link.
          </p>
          <div className="space-y-1.5">
            <label htmlFor="reset-email" className="block text-xs font-semibold text-ink">
              Email address
            </label>
            <input
              id="reset-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="tg-input"
            />
          </div>
          <button type="submit" disabled={submitting} className="tg-btn-primary w-full py-2.5">
            {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
            Send Reset Link
          </button>
          <button
            type="button"
            onClick={onBackToLogin}
            className="w-full text-center text-xs font-semibold text-ink-muted hover:text-ink hover:underline"
          >
            Back to Sign in
          </button>
        </form>
      )}

      {step === "confirm" && (
        <form onSubmit={handleConfirm} className="space-y-3.5">
          <div className="space-y-1.5">
            <label htmlFor="reset-token" className="block text-xs font-semibold text-ink">
              Reset Token
            </label>
            <input
              id="reset-token"
              type="text"
              required
              minLength={16}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste token from reset email"
              className="tg-input font-mono text-xs"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="reset-new-pw" className="block text-xs font-semibold text-ink">
              New Password (min 8 characters)
            </label>
            <input
              id="reset-new-pw"
              type="password"
              required
              minLength={8}
              maxLength={72}
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Enter new password"
              className="tg-input"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="reset-confirm-pw" className="block text-xs font-semibold text-ink">
              Confirm New Password
            </label>
            <input
              id="reset-confirm-pw"
              type="password"
              required
              minLength={8}
              maxLength={72}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter new password"
              className="tg-input"
            />
          </div>
          <button type="submit" disabled={submitting} className="tg-btn-primary w-full py-2.5">
            {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
            Reset Password
          </button>
          <div className="flex items-center justify-between text-xs">
            <button
              type="button"
              onClick={() => {
                setError(null);
                setInfoMsg(null);
                setStep("request");
              }}
              className="font-medium text-ink-muted hover:underline"
            >
              Request new token
            </button>
            <button
              type="button"
              onClick={onBackToLogin}
              className="font-semibold text-forest-600 hover:underline"
            >
              Back to Sign in
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
