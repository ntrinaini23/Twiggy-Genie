import { ShieldAlert } from "lucide-react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { LoadingSpinner } from "../LoadingState";

export function AdminRoute({
  children,
  ownerOnly = false,
}: {
  children: React.ReactNode;
  ownerOnly?: boolean;
}) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <LoadingSpinner label="Verifying administrator session..." />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  const isStaff = user.role === "admin" || user.role === "owner";
  const allowed = ownerOnly ? user.role === "owner" : isStaff;

  if (!allowed) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <div className="tg-card max-w-md p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="mt-4 text-xl font-bold text-ink">
            {ownerOnly ? "Owner Access Required" : "Administrator Access Required"}
          </h1>
          <p className="mt-2 text-sm text-ink-muted">
            {ownerOnly
              ? "Only the platform OWNER account can manage admin accounts and system settings. This restriction is enforced on the backend."
              : "Your account does not have permission to view the Twiggy Genie Admin Console. All admin endpoints are also enforced on the backend."}
          </p>
          <Link to={isStaff ? "/admin" : "/"} className="tg-btn-primary mt-6">
            {isStaff ? "Return to Admin Dashboard" : "Return to Customer Dashboard"}
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
