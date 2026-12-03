import { Link, Navigate, Outlet, useLocation } from 'react-router';
import { Alert, Card, CardBody, LoadingState } from '../../components/ui';
import type { Role } from './apiClient';
import { useAuth } from './useAuth';

export function RestoringSessionScreen() {
  return (
    <main className="tm-auth-layout">
      <div className="tm-auth-card">
        <Card>
          <CardBody>
            <LoadingState message="Đang khôi phục phiên đăng nhập..." />
          </CardBody>
        </Card>
      </div>
    </main>
  );
}

export function SessionExpiredPage() {
  return (
    <main className="tm-auth-layout">
      <div className="tm-auth-card">
        <Card>
          <CardBody>
            <h1 style={{ margin: '0 0 0.75rem', fontSize: 'var(--text-xl)' }}>
              Phiên làm việc đã hết hạn
            </h1>
            <Alert variant="warning" role="status">
              Phiên của bạn đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại để tiếp tục.
            </Alert>
            <Link to="/login" className="tm-btn tm-btn--primary tm-btn--md">
              Quay lại đăng nhập
            </Link>
          </CardBody>
        </Card>
      </div>
    </main>
  );
}

export function AccessDeniedPage() {
  const { status } = useAuth();
  const backPath =
    status === 'authenticated'
      ? '/'
      : status === 'password_change_required'
        ? '/account/change-required'
        : '/login';
  const backLabel = status === 'authenticated' ? 'Về trang tổng quan' : 'Quay lại đăng nhập';

  return (
    <main className="tm-auth-layout">
      <div className="tm-auth-card">
        <Card>
          <CardBody>
            <h1
              style={{
                margin: '0 0 0.75rem',
                fontSize: 'var(--text-xl)',
                color: 'var(--color-danger)',
              }}
            >
              Không có quyền truy cập
            </h1>
            <Alert variant="danger" role="alert">
              Tài khoản hiện tại không được phép truy cập chức năng này.
            </Alert>
            <Link to={backPath} className="tm-btn tm-btn--primary tm-btn--md">
              {backLabel}
            </Link>
          </CardBody>
        </Card>
      </div>
    </main>
  );
}

export function RequireFullSession() {
  const { status, sessionExpired } = useAuth();
  const location = useLocation();

  if (status === 'restoring') {
    return <RestoringSessionScreen />;
  }

  if (status === 'unauthenticated') {
    return (
      <Navigate
        to={sessionExpired ? '/session-expired' : '/login'}
        state={{ from: location }}
        replace
      />
    );
  }

  if (status === 'password_change_required') {
    return <Navigate to="/account/change-required" replace />;
  }

  return <Outlet />;
}

export function RequireRestrictedSession() {
  const { status, sessionExpired } = useAuth();
  const location = useLocation();

  if (status === 'restoring') {
    return <RestoringSessionScreen />;
  }

  if (status === 'unauthenticated') {
    return (
      <Navigate
        to={sessionExpired ? '/session-expired' : '/login'}
        state={{ from: location }}
        replace
      />
    );
  }

  if (status === 'authenticated') {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}

export interface RequireRoleProps {
  allowedRoles: readonly Role[];
}

export function RequireRole({ allowedRoles }: RequireRoleProps) {
  const { status, user } = useAuth();

  if (status === 'restoring') {
    return <RestoringSessionScreen />;
  }

  if (status !== 'authenticated' || !user) {
    return <Navigate to="/login" replace />;
  }

  if (!allowedRoles.includes(user.role)) {
    return <Navigate to="/access-denied" replace />;
  }

  return <Outlet />;
}

export const ProtectedRoutes = RequireFullSession;
