import { Navigate, Outlet, type RouteObject } from "react-router-dom";
import { useAuth } from "./auth/AuthProvider";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { AppShell } from "./components/AppShell";
import { ApiKeysPage } from "./pages/ApiKeysPage";
import { DocsPage } from "./pages/DocsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { PaymentDetailPage } from "./pages/PaymentDetailPage";
import { PaymentsPage } from "./pages/PaymentsPage";
import { RegisterPage } from "./pages/RegisterPage";
import { AccountAccessPage } from "./pages/AccountAccessPage";
import { SendPage } from "./pages/SendPage";
import { RecurringPage } from "./pages/RecurringPage";
import { AliasTransferPage } from "./pages/AliasTransferPage";
import { SettingsPage } from "./pages/SettingsPage";
import { CardsPage } from "./pages/CardsPage";
import { PhraseRecoveryPage } from "./pages/PhraseRecoveryPage";
import { TransactionsPage } from "./pages/TransactionsPage";
import { RouteErrorPage } from "./components/RouteErrorPage";

function PublicOnlyRoute() {
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? <Navigate to="/dashboard" replace /> : <Outlet />;
}

export const appRoutes: RouteObject[] = [
  { errorElement: <RouteErrorPage />, children: [
  { path: "/", element: <Navigate to="/dashboard" replace /> },
  {
    element: <PublicOnlyRoute />,
    children: [
      { path: "/login", element: <LoginPage /> },
      { path: "/register", element: <RegisterPage /> },
      { path: "/migrate", element: <AccountAccessPage mode="migrate" /> },
    ],
  },
  { path: "/recover", element: <AccountAccessPage mode="recover" /> },
  { path: "/recover-phrase", element: <PhraseRecoveryPage /> },
  { path: "/verify-email", element: <AccountAccessPage mode="verify" /> },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: "/dashboard", element: <DashboardPage /> },
          { path: "/payments", element: <PaymentsPage /> },
          { path: "/payments/:id", element: <PaymentDetailPage /> },
          { path: "/transactions", element: <TransactionsPage /> },
          { path: "/send", element: <SendPage /> },
          { path: "/recurring", element: <RecurringPage /> },
          { path: "/send-alias", element: <AliasTransferPage /> },
          { path: "/api-keys", element: <ApiKeysPage /> },
          { path: "/recovery-settings", element: <SettingsPage /> },
          { path: "/cards", element: <CardsPage /> },
          { path: "/docs", element: <DocsPage /> },
        ],
      },
    ],
  },
  { path: "*", element: <Navigate to="/dashboard" replace /> },
  ] },
];
