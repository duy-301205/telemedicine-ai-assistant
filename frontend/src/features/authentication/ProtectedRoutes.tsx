import { Link, Navigate, Outlet, useLocation } from 'react-router';
import type { Role } from './apiClient';
import { useAuth } from './useAuth';

export function RestoringSessionScreen() {
  return (
    <main
      style={{
        maxWidth: '32rem',
        margin: '4rem auto',
        padding: '1.5rem',
        borderRadius: '0.75rem',
        border: '1px solid #cbd5e1',
        backgroundColor: '#f8fafc',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        color: '#0f172a',
      }}
    >
      <p role="status" style={{ margin: 0, fontWeight: 600 }}>
        Đang khôi phục phiên đăng nhập...
      </p>
    </main>
  );
}

export function SessionExpiredPage() {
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
        color: '#0f172a',
      }}
    >
      <h1 style={{ margin: '0 0 0.75rem', fontSize: '1.375rem' }}>Phiên làm việc đã hết hạn</h1>
      <p style={{ margin: '0 0 1.25rem', color: '#78350f', lineHeight: 1.5 }}>
        Phiên của bạn đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại để tiếp tục.
      </p>
      <Link
        to="/login"
        style={{
          display: 'inline-block',
          padding: '0.6rem 1.1rem',
          borderRadius: '0.5rem',
          backgroundColor: '#0f172a',
          color: '#ffffff',
          textDecoration: 'none',
          fontWeight: 600,
        }}
      >
        Quay lại đăng nhập
      </Link>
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
    <main
      style={{
        maxWidth: '32rem',
        margin: '4rem auto',
        padding: '2rem',
        borderRadius: '0.75rem',
        border: '1px solid #fca5a5',
        backgroundColor: '#fef2f2',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        color: '#0f172a',
      }}
    >
      <h1 style={{ margin: '0 0 0.75rem', fontSize: '1.375rem', color: '#991b1b' }}>
        Không có quyền truy cập
      </h1>
      <p style={{ margin: '0 0 1.25rem', color: '#7f1d1d', lineHeight: 1.5 }}>
        Tài khoản hiện tại không được phép truy cập chức năng này.
      </p>
      <Link
        to={backPath}
        style={{
          display: 'inline-block',
          padding: '0.6rem 1.1rem',
          borderRadius: '0.5rem',
          backgroundColor: '#0f172a',
          color: '#ffffff',
          textDecoration: 'none',
          fontWeight: 600,
        }}
      >
        {backLabel}
      </Link>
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
