import { ShieldAlert } from "lucide-react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { getRoleDisplayLabel, getRoleHomeRoute } from "../utils/roleRouting";
import { LoadingSpinner } from "./LoadingState";

export function ProtectedRoute({
  children,
  customerOnly = true,
}: {
  children: React.ReactNode;
  customerOnly?: boolean;
}) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <LoadingSpinner label="Checking your session..." />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (customerOnly && user.role !== "customer") {
    const home = getRoleHomeRoute(user.role);
    const label = getRoleDisplayLabel(user.role);
    return (
      <div className="flex min-h-[60vh] items-center justify-center px-4">
        <div className="tg-card max-w-md p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-50 text-amber-700">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="mt-4 text-xl font-bold text-ink">Customer Workspace Only</h1>
          <p className="mt-2 text-sm text-ink-muted">
            You are signed in as <strong>{label}</strong>. Customer ordering, cart, and profile
            routes are separated from staff and restaurant dashboards.
          </p>
          <Link to={home} className="tg-btn-primary mt-6 inline-flex">
            Go to {label} Dashboard
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
