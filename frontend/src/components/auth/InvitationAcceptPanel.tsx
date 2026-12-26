import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, Store } from "lucide-react";
import { ApiError } from "../../api/client";
import { restaurantOwnerApi } from "../../api/restaurantOwner";
import { useAuth } from "../../context/AuthContext";
import type { InvitationValidateResponse } from "../../types/api";

export function InvitationAcceptPanel({
  inviteToken,
  onBackToLogin,
  onAccepted,
}: {
  inviteToken: string;
  onBackToLogin: () => void;
  onAccepted: () => void;
}) {
  const { applyAuthSession } = useAuth();
  const [checking, setChecking] = useState(true);
  const [info, setInfo] = useState<InvitationValidateResponse | null>(null);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    async function verify() {
      setChecking(true);
      setError(null);
      try {
        const res = await restaurantOwnerApi.validateInvitation(inviteToken);
        if (!active) return;
        setInfo(res);
        if (res.full_name) setFullName(res.full_name);
      } catch (err) {
        if (!active) return;
        setInfo({
          valid: false,
          reason:
            err instanceof ApiError
              ? err.message
              : "Could not verify this invitation link right now.",
          restaurant_names: [],
        });
      } finally {
        if (active) setChecking(false);
      }
    }
    verify();
    return () => {
      active = false;
    };
  }, [inviteToken]);

  async function handleAccept(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (!/[A-Z]/.test(password) || !/[a-z]/.test(password) || !/\d/.test(password)) {
      setError("Password must include an uppercase letter, a lowercase letter, and a number.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const authRes = await restaurantOwnerApi.acceptInvitation({
        token: inviteToken,
        password,
        full_name: fullName.trim() || undefined,
      });
      applyAuthSession(authRes);
      onAccepted();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not accept this invitation. Please contact your administrator.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  if (checking) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-8 text-xs text-ink-muted">
        <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
        Verifying invitation...
      </div>
    );
  }

  if (!info?.valid) {
    return (
      <div className="space-y-4 text-center">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
          <AlertTriangle className="h-5 w-5" />
        </div>
        <div className="space-y-1">
          <p className="text-sm font-bold text-ink">Invitation Unavailable</p>
          <p className="text-xs text-ink-muted">
            {info?.reason || "This invitation link is invalid or no longer active."}
          </p>
        </div>
        <button type="button" onClick={onBackToLogin} className="tg-btn-secondary w-full py-2.5 text-xs">
          Back to Restaurant Login
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={handleAccept} className="space-y-4">
      <div className="rounded-xl border border-forest-200 bg-forest-50 p-3.5 text-xs text-forest-950">
        <div className="flex items-center gap-2 font-bold">
          <CheckCircle2 className="h-4 w-4 text-forest-700" />
          Invited as {info.role_label || info.role}
        </div>
        <div className="mt-2 space-y-1 text-[11px] text-forest-900">
          <p>
            Email: <strong>{info.email}</strong>
          </p>
          <p className="flex flex-wrap items-center gap-1">
            <Store className="h-3.5 w-3.5 text-brand-600" />
            Assigned restaurant(s): <strong>{info.restaurant_names.join(", ")}</strong>
          </p>
          {info.expires_at && (
            <p className="text-forest-800">
              Expires: {new Date(info.expires_at).toLocaleString()}
            </p>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      <div>
        <label className="mb-1 block text-xs font-semibold text-ink">Full Name</label>
        <input
          type="text"
          required
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          className="tg-input"
        />
      </div>

      <div>
        <label className="mb-1 block text-xs font-semibold text-ink">New Password</label>
        <input
          type="password"
          required
          minLength={8}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Min 8 chars, A-Z, a-z, 0-9"
          className="tg-input"
        />
      </div>

      <div>
        <label className="mb-1 block text-xs font-semibold text-ink">Confirm Password</label>
        <input
          type="password"
          required
          minLength={8}
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          placeholder="Re-enter password"
          className="tg-input"
        />
      </div>

      <button type="submit" disabled={submitting} className="tg-btn-primary w-full py-3">
        {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
        Activate Account &amp; Open Dashboard
      </button>

      <button
        type="button"
        onClick={onBackToLogin}
        className="w-full text-center text-xs font-semibold text-ink-muted hover:text-ink"
      >
        Cancel and return to sign in
      </button>
    </form>
  );
}
