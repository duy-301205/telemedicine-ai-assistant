import { useState } from 'react';
import { NavLink, Outlet } from 'react-router';
import { useAuth } from './useAuth';

export function ApplicationLayout() {
  const { user, logoutUser } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);

  const handleLogout = async () => {
    if (loggingOut) {
      return;
    }
    setLoggingOut(true);
    try {
      await logoutUser();
    } finally {
      setLoggingOut(false);
    }
  };

  const linkStyle = ({ isActive }: { isActive: boolean }) => ({
    padding: '0.45rem 0.75rem',
    borderRadius: '0.4rem',
    textDecoration: 'none',
    fontWeight: 600,
    fontSize: '0.9rem',
    color: isActive ? '#ffffff' : '#0f172a',
    backgroundColor: isActive ? '#0f172a' : 'transparent',
  });

  return (
    <div
      style={{
        minHeight: '100vh',
        backgroundColor: '#f8fafc',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        color: '#0f172a',
      }}
    >
      <header
        style={{
          backgroundColor: '#ffffff',
          borderBottom: '1px solid #e2e8f0',
          padding: '0.85rem 1.5rem',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '1rem',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', flexWrap: 'wrap' }}>
          <span style={{ fontWeight: 700, fontSize: '1.05rem', color: '#0f172a' }}>
            Telemedicine AI
          </span>
          <nav
            aria-label="Điều hướng chính"
            style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}
          >
            <NavLink to="/" end style={linkStyle}>
              Tổng quan
            </NavLink>
            <NavLink to="/me" style={linkStyle}>
              Hồ sơ cá nhân
            </NavLink>
            <NavLink to="/me/password" style={linkStyle}>
              Đổi mật khẩu
            </NavLink>
            {user?.role === 'ADMIN' && (
              <>
                <NavLink to="/admin/users" style={linkStyle}>
                  Quản lý tài khoản
                </NavLink>
                <NavLink to="/admin/audit" style={linkStyle}>
                  Nhật ký kiểm toán
                </NavLink>
              </>
            )}
          </nav>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
          {user && (
            <span
              data-testid="current-user-badge"
              style={{
                fontSize: '0.875rem',
                color: '#334155',
                backgroundColor: '#f1f5f9',
                padding: '0.35rem 0.7rem',
                borderRadius: '9999px',
                border: '1px solid #cbd5e1',
              }}
            >
              {user.display_name} ({user.role})
            </span>
          )}
          <button
            type="button"
            onClick={handleLogout}
            disabled={loggingOut}
            style={{
              padding: '0.45rem 0.9rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
              backgroundColor: loggingOut ? '#e2e8f0' : '#ffffff',
              color: '#0f172a',
              fontWeight: 600,
              fontSize: '0.875rem',
              cursor: loggingOut ? 'not-allowed' : 'pointer',
            }}
          >
            {loggingOut ? 'Đang đăng xuất...' : 'Đăng xuất'}
          </button>
        </div>
      </header>

      <main style={{ maxWidth: '68rem', margin: '0 auto', padding: '1.5rem 1rem' }}>
        <Outlet />
      </main>
    </div>
  );
}
