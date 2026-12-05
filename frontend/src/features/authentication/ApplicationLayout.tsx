import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router';
import {
  Badge,
  Button,
  IconActivity,
  IconChevronRight,
  IconClipboard,
  IconClose,
  IconDashboard,
  IconKey,
  IconLogOut,
  IconMenu,
  IconUser,
  IconUsers,
} from '../../components/ui';
import { useAuth } from './useAuth';

function getBreadcrumbLabel(pathname: string): string {
  if (pathname === '/') {
    return 'Tổng quan';
  }
  if (pathname === '/me') {
    return 'Hồ sơ cá nhân';
  }
  if (pathname === '/me/password') {
    return 'Đổi mật khẩu';
  }
  if (pathname === '/admin/users') {
    return 'Quản lý tài khoản';
  }
  if (pathname === '/admin/users/new') {
    return 'Tạo tài khoản mới';
  }
  if (pathname.startsWith('/admin/users/')) {
    return 'Chi tiết tài khoản';
  }
  if (pathname === '/admin/audit') {
    return 'Nhật ký kiểm toán';
  }
  if (pathname === '/medical-record/cases') {
    return 'Hồ sơ bệnh án';
  }
  if (pathname.startsWith('/medical-record/cases/')) {
    return 'Chi tiết ca bệnh';
  }
  return 'Hệ thống';
}

export function ApplicationLayout() {
  const { user, logoutUser } = useAuth();
  const location = useLocation();
  const [loggingOut, setLoggingOut] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'tm-nav-link tm-nav-link--active' : 'tm-nav-link';

  const closeMobileMenu = () => setMobileMenuOpen(false);
  const currentBreadcrumb = getBreadcrumbLabel(location.pathname);

  return (
    <div className="tm-shell">
      {mobileMenuOpen && (
        <div className="tm-sidebar-backdrop" aria-hidden="true" onClick={closeMobileMenu} />
      )}

      <aside className={`tm-sidebar ${mobileMenuOpen ? 'tm-sidebar--open' : ''}`}>
        <div className="tm-sidebar__brand">
          <span className="tm-sidebar__logo">
            <IconActivity />
          </span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <p className="tm-sidebar__title">Telemedicine AI</p>
            <p className="tm-sidebar__subtitle">Clinical Prototype</p>
          </div>
          {mobileMenuOpen && (
            <button
              type="button"
              className="tm-btn tm-btn--ghost tm-btn--sm"
              style={{ color: '#ffffff' }}
              aria-label="Đóng menu"
              onClick={closeMobileMenu}
            >
              <IconClose />
            </button>
          )}
        </div>

        <nav aria-label="Điều hướng chính" className="tm-sidebar__nav">
          <span className="tm-sidebar__section">Không gian làm việc</span>
          <NavLink to="/" end className={navLinkClass} onClick={closeMobileMenu}>
            <IconDashboard />
            <span>Tổng quan</span>
          </NavLink>
          <NavLink to="/me" className={navLinkClass} onClick={closeMobileMenu}>
            <IconUser />
            <span>Hồ sơ cá nhân</span>
          </NavLink>
          <NavLink to="/me/password" className={navLinkClass} onClick={closeMobileMenu}>
            <IconKey />
            <span>Đổi mật khẩu</span>
          </NavLink>

          {(user?.role === 'DOCTOR' || user?.role === 'STAFF') && (
            <>
              <span className="tm-sidebar__section">Lâm sàng</span>
              <NavLink
                to="/medical-record/cases"
                className={navLinkClass}
                onClick={closeMobileMenu}
              >
                <IconClipboard />
                <span>Hồ sơ bệnh án</span>
              </NavLink>
            </>
          )}

          {user?.role === 'ADMIN' && (
            <>
              <span className="tm-sidebar__section">Quản trị hệ thống</span>
              <NavLink to="/admin/users" className={navLinkClass} onClick={closeMobileMenu}>
                <IconUsers />
                <span>Quản lý tài khoản</span>
              </NavLink>
              <NavLink to="/admin/audit" className={navLinkClass} onClick={closeMobileMenu}>
                <IconClipboard />
                <span>Nhật ký kiểm toán</span>
              </NavLink>
            </>
          )}
        </nav>

        <div className="tm-sidebar__footer">
          <div>Feature 002 · Auth &amp; RBAC</div>
          <div style={{ color: '#64748b', marginTop: '0.2rem' }}>
            AI chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn
          </div>
        </div>
      </aside>

      <div className="tm-shell__main">
        <header className="tm-topbar">
          <div className="tm-topbar__left">
            <Button
              variant="secondary"
              size="sm"
              className="tm-mobile-menu-btn"
              aria-label="Mở menu điều hướng"
              onClick={() => setMobileMenuOpen(true)}
            >
              <IconMenu />
            </Button>

            <div className="tm-breadcrumb" aria-label="Đường dẫn trang">
              <Link to="/">Telemedicine AI</Link>
              <IconChevronRight />
              {location.pathname.startsWith('/admin/users/') && (
                <>
                  <Link to="/admin/users">Quản lý tài khoản</Link>
                  <IconChevronRight />
                </>
              )}
              <span className="tm-breadcrumb__current">{currentBreadcrumb}</span>
            </div>
          </div>

          <div className="tm-topbar__right">
            {user && (
              <Badge variant="primary" data-testid="current-user-badge">
                <span className="tm-user-badge-text">{user.display_name}</span>
                <span>({user.role})</span>
              </Badge>
            )}
            <Button variant="secondary" size="sm" onClick={handleLogout} disabled={loggingOut}>
              <IconLogOut />
              <span>{loggingOut ? 'Đang đăng xuất...' : 'Đăng xuất'}</span>
            </Button>
          </div>
        </header>

        <main className="tm-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
