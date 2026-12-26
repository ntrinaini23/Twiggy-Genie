import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { LoadingSpinner } from "./components/LoadingState";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AdminRoute } from "./components/ui/AdminRoute";
import { RestaurantOwnerRoute } from "./components/ui/RestaurantOwnerRoute";
import { AuthProvider } from "./context/AuthContext";
import { CartProvider } from "./context/CartContext";
import { ToastProvider } from "./context/ToastContext";

// Route-level code splitting: separate chunks for auth, customer, restaurant, and admin consoles.
const LoginPage = lazy(() => import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })));
const SignupPage = lazy(() => import("./pages/SignupPage").then((m) => ({ default: m.SignupPage })));
const OverviewPage = lazy(() => import("./pages/OverviewPage").then((m) => ({ default: m.OverviewPage })));
const RestaurantsPage = lazy(() => import("./pages/RestaurantsPage").then((m) => ({ default: m.RestaurantsPage })));
const MenuPage = lazy(() => import("./pages/MenuPage").then((m) => ({ default: m.MenuPage })));
const CategoriesPage = lazy(() => import("./pages/CategoriesPage").then((m) => ({ default: m.CategoriesPage })));
const CartPage = lazy(() => import("./pages/CartPage").then((m) => ({ default: m.CartPage })));
const OrdersPage = lazy(() => import("./pages/OrdersPage").then((m) => ({ default: m.OrdersPage })));
const GenieChatPage = lazy(() => import("./pages/GenieChatPage").then((m) => ({ default: m.GenieChatPage })));
const ProfilePage = lazy(() => import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));

const RestaurantLoginPage = lazy(() =>
  import("./pages/restaurant/RestaurantLoginPage").then((m) => ({ default: m.RestaurantLoginPage })),
);
const RestaurantDashboardPage = lazy(() =>
  import("./pages/restaurant/RestaurantDashboardPage").then((m) => ({ default: m.RestaurantDashboardPage })),
);

const AdminOverviewPage = lazy(() =>
  import("./pages/admin/AdminOverviewPage").then((m) => ({ default: m.AdminOverviewPage })),
);
const AdminOrdersPage = lazy(() =>
  import("./pages/admin/AdminOrdersPage").then((m) => ({ default: m.AdminOrdersPage })),
);
const AdminRestaurantsPage = lazy(() =>
  import("./pages/admin/AdminRestaurantsPage").then((m) => ({ default: m.AdminRestaurantsPage })),
);
const AdminApprovalsPage = lazy(() =>
  import("./pages/admin/AdminApprovalsPage").then((m) => ({ default: m.AdminApprovalsPage })),
);
const AdminOwnersPage = lazy(() =>
  import("./pages/admin/AdminOwnersPage").then((m) => ({ default: m.AdminOwnersPage })),
);
const AdminManagersPage = lazy(() =>
  import("./pages/admin/AdminManagersPage").then((m) => ({ default: m.AdminManagersPage })),
);
const AdminCategoriesPage = lazy(() =>
  import("./pages/admin/AdminCategoriesPage").then((m) => ({ default: m.AdminCategoriesPage })),
);
const AdminMenuPage = lazy(() =>
  import("./pages/admin/AdminMenuPage").then((m) => ({ default: m.AdminMenuPage })),
);
const AdminCustomersPage = lazy(() =>
  import("./pages/admin/AdminCustomersPage").then((m) => ({ default: m.AdminCustomersPage })),
);
const AdminAnalyticsPage = lazy(() =>
  import("./pages/admin/AdminAnalyticsPage").then((m) => ({ default: m.AdminAnalyticsPage })),
);
const AdminAuditLogsPage = lazy(() =>
  import("./pages/admin/AdminAuditLogsPage").then((m) => ({ default: m.AdminAuditLogsPage })),
);
const AdminAdminsPage = lazy(() =>
  import("./pages/admin/AdminAdminsPage").then((m) => ({ default: m.AdminAdminsPage })),
);
const AdminSettingsPage = lazy(() =>
  import("./pages/admin/AdminSettingsPage").then((m) => ({ default: m.AdminSettingsPage })),
);

function RouteFallback() {
  return (
    <div className="flex min-h-[55vh] items-center justify-center bg-canvas">
      <LoadingSpinner label="Loading page..." />
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <CartProvider>
            <Layout>
              <Suspense fallback={<RouteFallback />}>
                <Routes>
                  <Route path="/login" element={<LoginPage />} />
                  <Route path="/signup" element={<SignupPage />} />

                  {/* Customer routes */}
                  <Route path="/" element={<OverviewPage />} />
                  <Route path="/restaurants" element={<RestaurantsPage />} />
                  <Route path="/restaurants/:restaurantId" element={<MenuPage />} />
                  <Route path="/categories" element={<CategoriesPage />} />
                  <Route
                    path="/cart"
                    element={
                      <ProtectedRoute>
                        <CartPage />
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="/orders"
                    element={
                      <ProtectedRoute>
                        <OrdersPage />
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="/track"
                    element={
                      <ProtectedRoute>
                        <OrdersPage />
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="/genie"
                    element={
                      <ProtectedRoute>
                        <GenieChatPage />
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="/profile"
                    element={
                      <ProtectedRoute>
                        <ProfilePage />
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="/settings"
                    element={
                      <ProtectedRoute>
                        <SettingsPage />
                      </ProtectedRoute>
                    }
                  />

                  {/* Dedicated Restaurant Manager / Owner routes */}
                  <Route path="/restaurant/login" element={<RestaurantLoginPage />} />
                  <Route
                    path="/restaurant/dashboard"
                    element={
                      <RestaurantOwnerRoute>
                        <RestaurantDashboardPage />
                      </RestaurantOwnerRoute>
                    }
                  />

                  {/* Separate secure Admin Console routes */}
                  <Route path="/admin" element={<AdminRoute><AdminOverviewPage /></AdminRoute>} />
                  <Route path="/admin/orders" element={<AdminRoute><AdminOrdersPage /></AdminRoute>} />
                  <Route path="/admin/restaurants" element={<AdminRoute><AdminRestaurantsPage /></AdminRoute>} />
                  <Route path="/admin/approvals" element={<AdminRoute><AdminApprovalsPage /></AdminRoute>} />
                  <Route path="/admin/owners" element={<AdminRoute><AdminOwnersPage /></AdminRoute>} />
                  <Route path="/admin/managers" element={<AdminRoute><AdminManagersPage /></AdminRoute>} />
                  <Route path="/admin/categories" element={<AdminRoute><AdminCategoriesPage /></AdminRoute>} />
                  <Route path="/admin/menu" element={<AdminRoute><AdminMenuPage /></AdminRoute>} />
                  <Route path="/admin/customers" element={<AdminRoute><AdminCustomersPage /></AdminRoute>} />
                  <Route path="/admin/analytics" element={<AdminRoute><AdminAnalyticsPage /></AdminRoute>} />
                  <Route path="/admin/audit-logs" element={<AdminRoute><AdminAuditLogsPage /></AdminRoute>} />
                  <Route path="/admin/admins" element={<AdminRoute ownerOnly><AdminAdminsPage /></AdminRoute>} />
                  <Route path="/admin/settings" element={<AdminRoute ownerOnly><AdminSettingsPage /></AdminRoute>} />

                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Suspense>
            </Layout>
          </CartProvider>
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}

export default App;
