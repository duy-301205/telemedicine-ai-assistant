import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router';
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  IconClipboard,
  IconKey,
  IconUser,
  IconUsers,
} from './components/ui';
import { AuditLogsPage } from './features/audit/AuditLogsPage';
import { ApplicationLayout } from './features/authentication/ApplicationLayout';
import { AuthProvider } from './features/authentication/AuthContext';
import { ChangePasswordPage } from './features/authentication/ChangePasswordPage';
import { LoginPage } from './features/authentication/LoginPage';
import { ProfilePage } from './features/authentication/ProfilePage';
import {
  AccessDeniedPage,
  RequireFullSession,
  RequireRestrictedSession,
  RequireRole,
  SessionExpiredPage,
} from './features/authentication/ProtectedRoutes';
import { useAuth } from './features/authentication/useAuth';
import { CaseDetailPage } from './features/medical-record/CaseDetailPage';
import { CaseListPage } from './features/medical-record/CaseListPage';
import { ReadinessPanel } from './features/readiness/ReadinessPanel';
import { CreateUserPage } from './features/users/CreateUserPage';
import { UserDetailPage } from './features/users/UserDetailPage';
import { UsersListPage } from './features/users/UsersListPage';

function DashboardPage() {
  const { user } = useAuth();

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <Card>
        <CardHeader
          title="Bảng điều khiển"
          subtitle={`Xin chào ${user?.display_name ?? ''}. Không gian làm việc theo vai trò được cấp phép.`}
          actions={user && <Badge variant="primary">Vai trò: {user.role}</Badge>}
        />
        <CardBody>
          <div className="tm-grid-cards" style={{ marginBottom: 0 }}>
            <Link to="/me" className="tm-action-card">
              <span style={{ color: 'var(--color-primary)' }}>
                <IconUser />
              </span>
              <span className="tm-action-card__title">Xem hồ sơ cá nhân</span>
              <p className="tm-action-card__desc">
                Kiểm tra email, tên hiển thị, vai trò và trạng thái tài khoản hiện tại.
              </p>
            </Link>

            <Link to="/me/password" className="tm-action-card">
              <span style={{ color: 'var(--color-primary)' }}>
                <IconKey />
              </span>
              <span className="tm-action-card__title">Đổi mật khẩu</span>
              <p className="tm-action-card__desc">
                Cập nhật mật khẩu cá nhân và thu hồi các phiên đăng nhập cũ.
              </p>
            </Link>

            {(user?.role === 'DOCTOR' || user?.role === 'STAFF') && (
              <Link to="/medical-record/cases" className="tm-action-card">
                <span style={{ color: 'var(--color-primary)' }}>
                  <IconClipboard />
                </span>
                <span className="tm-action-card__title">Hồ sơ bệnh án PDF</span>
                <p className="tm-action-card__desc">
                  Tạo ca bệnh, tải lên hồ sơ PDF và đối chiếu kết quả Mock AI theo nguồn.
                </p>
              </Link>
            )}

            {user?.role === 'ADMIN' && (
              <>
                <Link to="/admin/users" className="tm-action-card">
                  <span style={{ color: 'var(--color-primary)' }}>
                    <IconUsers />
                  </span>
                  <span className="tm-action-card__title">Quản lý tài khoản</span>
                  <p className="tm-action-card__desc">
                    Tạo mới, cập nhật vai trò, khóa/mở khóa và đặt lại mật khẩu nội bộ.
                  </p>
                </Link>

                <Link to="/admin/audit" className="tm-action-card">
                  <span style={{ color: 'var(--color-primary)' }}>
                    <IconClipboard />
                  </span>
                  <span className="tm-action-card__title">Nhật ký kiểm toán</span>
                  <p className="tm-action-card__desc">
                    Theo dõi các sự kiện xác thực, phân quyền và quản trị trong 90 ngày.
                  </p>
                </Link>
              </>
            )}
          </div>
        </CardBody>
      </Card>

      <ReadinessPanel />
    </div>
  );
}

function PublicLoginView() {
  return (
    <div className="tm-auth-layout">
      <LoginPage />
      <div style={{ width: '100%', maxWidth: '28rem' }}>
        <ReadinessPanel />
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
          <Route path="/me" element={<ProfilePage />} />
          <Route path="/me/password" element={<ChangePasswordPage />} />

          <Route element={<RequireRole allowedRoles={['DOCTOR', 'STAFF']} />}>
            <Route path="/medical-record/cases" element={<CaseListPage />} />
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Route>

          <Route element={<RequireRole allowedRoles={['ADMIN']} />}>
            <Route path="/admin/users" element={<UsersListPage />} />
            <Route path="/admin/users/new" element={<CreateUserPage />} />
            <Route path="/admin/users/:userId" element={<UserDetailPage />} />
            <Route path="/admin/audit" element={<AuditLogsPage />} />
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
