import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router';
import { ApplicationLayout } from './features/authentication/ApplicationLayout';
import { AuthProvider } from './features/authentication/AuthContext';
import { useAuth } from './features/authentication/useAuth';
import { LoginPage } from './features/authentication/LoginPage';
import {
  AccessDeniedPage,
  RequireFullSession,
  RequireRestrictedSession,
  RequireRole,
  SessionExpiredPage,
} from './features/authentication/ProtectedRoutes';
import { ReadinessPanel } from './features/readiness/ReadinessPanel';

function DashboardPage() {
  const { user } = useAuth();

  return (
    <section>
      <div
        style={{
          padding: '1.5rem',
          borderRadius: '0.75rem',
          border: '1px solid #cbd5e1',
          backgroundColor: '#ffffff',
          marginBottom: '1.5rem',
        }}
      >
        <h1 style={{ margin: '0 0 0.5rem', fontSize: '1.375rem' }}>Bảng điều khiển</h1>
        <p style={{ margin: '0 0 1rem', color: '#475569' }}>
          Xin chào {user?.display_name}. Vai trò hiện tại: <strong>{user?.role}</strong>.
        </p>
        <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
          <Link to="/me">Xem hồ sơ cá nhân</Link>
          <Link to="/me/password">Đổi mật khẩu</Link>
          {user?.role === 'ADMIN' && (
            <>
              <Link to="/admin/users">Quản lý tài khoản</Link>
              <Link to="/admin/audit">Nhật ký kiểm toán</Link>
            </>
          )}
        </div>
      </div>

      <ReadinessPanel />
    </section>
  );
}

function PublicLoginView() {
  return (
    <div style={{ padding: '0 1rem' }}>
      <LoginPage />
      <ReadinessPanel />
    </div>
  );
}

function PendingFeatureView({ title, taskRef }: { title: string; taskRef: string }) {
  return (
    <section
      style={{
        padding: '1.5rem',
        borderRadius: '0.75rem',
        border: '1px solid #cbd5e1',
        backgroundColor: '#ffffff',
      }}
    >
      <h1 style={{ margin: '0 0 0.5rem', fontSize: '1.25rem' }}>{title}</h1>
      <p style={{ margin: 0, color: '#475569' }}>Chức năng đang chờ triển khai ở {taskRef}.</p>
    </section>
  );
}

function RestrictedChangeRequiredPlaceholder() {
  const { logoutUser } = useAuth();
  return (
    <main
      style={{
        maxWidth: '32rem',
        margin: '4rem auto',
        padding: '2rem',
        borderRadius: '0.75rem',
        border: '1px solid #fcd34d',
        backgroundColor: '#fffbeb',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
      }}
    >
      <h1 style={{ margin: '0 0 0.5rem', fontSize: '1.25rem' }}>Bắt buộc đổi mật khẩu</h1>
      <p style={{ margin: '0 0 1rem', color: '#78350f' }}>
        Phiên giới hạn: cần đổi mật khẩu tạm thời (triển khai chi tiết tại T038).
      </p>
      <button type="button" onClick={() => void logoutUser()}>
        Đăng xuất
      </button>
    </main>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<PublicLoginView />} />
      <Route path="/session-expired" element={<SessionExpiredPage />} />
      <Route path="/access-denied" element={<AccessDeniedPage />} />

      <Route element={<RequireRestrictedSession />}>
        <Route path="/account/change-required" element={<RestrictedChangeRequiredPlaceholder />} />
      </Route>

      <Route element={<RequireFullSession />}>
        <Route element={<ApplicationLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/me" element={<PendingFeatureView title="Hồ sơ cá nhân" taskRef="T038" />} />
          <Route
            path="/me/password"
            element={<PendingFeatureView title="Đổi mật khẩu" taskRef="T038" />}
          />

          <Route element={<RequireRole allowedRoles={['ADMIN']} />}>
            <Route
              path="/admin/users"
              element={<PendingFeatureView title="Quản lý tài khoản" taskRef="T037" />}
            />
            <Route
              path="/admin/users/new"
              element={<PendingFeatureView title="Tạo tài khoản mới" taskRef="T037" />}
            />
            <Route
              path="/admin/users/:userId"
              element={<PendingFeatureView title="Chi tiết tài khoản" taskRef="T037 / T039" />}
            />
            <Route
              path="/admin/audit"
              element={<PendingFeatureView title="Nhật ký kiểm toán" taskRef="T040" />}
            />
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
