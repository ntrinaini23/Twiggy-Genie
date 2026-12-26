import { ShieldAlert } from "lucide-react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { LoadingSpinner } from "../LoadingState";

export function RestaurantOwnerRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <LoadingSpinner label="Verifying restaurant owner session..." />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/restaurant/login" state={{ from: location.pathname }} replace />;
  }

  const isRestaurantStaff =
    user.role === "restaurant_manager" || user.role === "restaurant_owner";
  if (!isRestaurantStaff) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <div className="tg-card max-w-md p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="mt-4 text-xl font-bold text-ink">Restaurant Manager Access Required</h1>
          <p className="mt-2 text-sm text-ink-muted">
            Orders can only be accepted, rejected, and progressed by the assigned{" "}
            <strong>RESTAURANT_MANAGER</strong> or <strong>RESTAURANT_OWNER</strong> account.
            Platform admins and customers cannot impersonate restaurant management.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-2">
            <Link to="/restaurant/login" className="tg-btn-secondary">
              Manager Login
            </Link>
            <Link
              to={user.role === "admin" || user.role === "owner" ? "/admin" : "/"}
              className="tg-btn-primary"
            >
              {user.role === "admin" || user.role === "owner"
                ? "Return to Admin Console"
                : "Return to Customer Store"}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
