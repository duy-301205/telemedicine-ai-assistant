import { BrowserRouter, Navigate, Route, Routes } from 'react-router';
import { AuditLogsPage } from './features/audit/AuditLogsPage';
import { AccountSettingsPage } from './features/authentication/AccountSettingsPage';
import { ApplicationLayout } from './features/authentication/ApplicationLayout';
import { AuthProvider } from './features/authentication/AuthContext';
import { ChangePasswordPage } from './features/authentication/ChangePasswordPage';
import { LoginPage } from './features/authentication/LoginPage';
import {
  AccessDeniedPage,
  RequireFullSession,
  RequireRestrictedSession,
  RequireRole,
  SessionExpiredPage,
} from './features/authentication/ProtectedRoutes';
import { DashboardPage } from './features/dashboard/DashboardPage';
import { CaseDetailPage } from './features/medical-record/CaseDetailPage';
import { CaseListPage } from './features/medical-record/CaseListPage';
import { ReadinessPanel } from './features/readiness/ReadinessPanel';
import { SystemHealthPage } from './features/readiness/SystemHealthPage';
import { CreateUserPage } from './features/users/CreateUserPage';
import { UserDetailPage } from './features/users/UserDetailPage';
import { UsersListPage } from './features/users/UsersListPage';

function PublicLoginView() {
  return (
    <div className="tm-auth-layout">
      <LoginPage />
      <div style={{ width: '100%', maxWidth: '30rem' }}>
        <ReadinessPanel compact />
      </div>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<PublicLoginView />} />
      <Route path="/session-expired" element={<SessionExpiredPage />} />
      <Route path="/access-denied" element={<AccessDeniedPage />} />

      <Route element={<RequireRestrictedSession />}>
        <Route path="/account/change-required" element={<ChangePasswordPage mandatory />} />
      </Route>

      <Route element={<RequireFullSession />}>
        <Route element={<ApplicationLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/me" element={<AccountSettingsPage activeTab="profile" />} />
          <Route path="/me/password" element={<AccountSettingsPage activeTab="security" />} />

          <Route element={<RequireRole allowedRoles={['DOCTOR', 'STAFF']} />}>
            <Route path="/medical-record/cases" element={<CaseListPage />} />
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Route>

          <Route element={<RequireRole allowedRoles={['ADMIN']} />}>
            <Route path="/admin/users" element={<UsersListPage />} />
            <Route path="/admin/users/new" element={<CreateUserPage />} />
            <Route path="/admin/users/:userId" element={<UserDetailPage />} />
            <Route path="/admin/audit" element={<AuditLogsPage />} />
            <Route path="/admin/system-health" element={<SystemHealthPage />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
