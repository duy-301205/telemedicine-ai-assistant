import { useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router';
import {
  Button,
  IconActivity,
  IconChevronRight,
  IconClipboard,
  IconClose,
  IconDashboard,
  IconMenu,
  IconPanelLeftClose,
  IconPanelLeftOpen,
  IconServer,
  IconUsers,
} from '../../components/ui';
import type { Role } from './apiClient';
import { AccountDropdown } from './AccountDropdown';
import { useAuth } from './useAuth';

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  end?: boolean;
}

interface NavSection {
  title: string;
  items: NavItem[];
}

function getNavSections(role: Role | undefined): NavSection[] {
  const sections: NavSection[] = [
    {
      title: 'Không gian làm việc',
      items: [{ to: '/', label: 'Tổng quan', icon: <IconDashboard />, end: true }],
    },
  ];

  if (role === 'DOCTOR') {
    sections.push({
      title: 'Lâm sàng',
      items: [{ to: '/medical-record/cases', label: 'Quản lý ca bệnh', icon: <IconClipboard /> }],
    });
  } else if (role === 'STAFF') {
    sections.push({
      title: 'Tiếp nhận',
      items: [{ to: '/medical-record/cases', label: 'Quản lý ca bệnh', icon: <IconClipboard /> }],
    });
  } else if (role === 'ADMIN') {
    sections.push({
      title: 'Quản trị hệ thống',
      items: [
        { to: '/admin/users', label: 'Quản lý tài khoản', icon: <IconUsers /> },
        { to: '/admin/audit', label: 'Nhật ký kiểm toán', icon: <IconClipboard /> },
        { to: '/admin/system-health', label: 'Trạng thái hệ thống', icon: <IconServer /> },
      ],
    });
  }

  return sections;
}

function getBreadcrumbLabel(pathname: string): string {
  if (pathname === '/') {
    return 'Tổng quan';
  }
  if (pathname === '/me' || pathname === '/me/password') {
    return 'Cài đặt tài khoản';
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
  if (pathname === '/admin/system-health') {
    return 'Trạng thái hệ thống';
  }
  if (pathname === '/medical-record/cases') {
    return 'Quản lý ca bệnh';
  }
  if (pathname.startsWith('/medical-record/cases/')) {
    return 'Chi tiết ca bệnh';
  }
  return 'Hệ thống';
}

export function ApplicationLayout() {
  const { user } = useAuth();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'tm-nav-link tm-nav-link--active' : 'tm-nav-link';

  const closeMobileMenu = () => setMobileMenuOpen(false);
  const currentBreadcrumb = getBreadcrumbLabel(location.pathname);
  const navSections = getNavSections(user?.role);

  return (
    <div className={`tm-shell ${sidebarCollapsed ? 'tm-shell--collapsed' : ''}`}>
      {mobileMenuOpen && (
        <div className="tm-sidebar-backdrop" aria-hidden="true" onClick={closeMobileMenu} />
      )}

      <aside
        className={`tm-sidebar ${mobileMenuOpen ? 'tm-sidebar--open' : ''} ${sidebarCollapsed ? 'tm-sidebar--collapsed' : ''}`}
      >
        <div className="tm-sidebar__brand">
          <span className="tm-sidebar__logo">
            <IconActivity />
          </span>
          {!sidebarCollapsed && (
            <div style={{ flex: 1, minWidth: 0 }}>
              <p className="tm-sidebar__title">Telemedicine AI</p>
              <p className="tm-sidebar__subtitle">Clinical Workspace</p>
            </div>
          )}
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
          {navSections.map((section) => (
            <div key={section.title} className="tm-sidebar__group">
              {!sidebarCollapsed && <span className="tm-sidebar__section">{section.title}</span>}
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={navLinkClass}
                  title={sidebarCollapsed ? item.label : undefined}
                  aria-label={sidebarCollapsed ? item.label : undefined}
                  onClick={closeMobileMenu}
                >
                  {item.icon}
                  {!sidebarCollapsed && <span>{item.label}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="tm-sidebar__footer">
          {sidebarCollapsed ? (
            <span title="Telemedicine AI · Research Prototype">AI</span>
          ) : (
            <>
              <div>Telemedicine AI · Research Prototype</div>
              <div style={{ color: '#64748b', marginTop: '0.2rem' }}>
                AI chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn
              </div>
            </>
          )}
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

            <Button
              variant="ghost"
              size="sm"
              className="tm-desktop-collapse-btn"
              aria-label={
                sidebarCollapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'
              }
              title={sidebarCollapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}
              onClick={() => setSidebarCollapsed((prev) => !prev)}
            >
              {sidebarCollapsed ? <IconPanelLeftOpen /> : <IconPanelLeftClose />}
            </Button>

            <nav className="tm-breadcrumb" aria-label="Đường dẫn trang">
              <Link to="/">Telemedicine AI</Link>
              <IconChevronRight />
              {location.pathname.startsWith('/admin/users/') && (
                <>
                  <Link to="/admin/users">Quản lý tài khoản</Link>
                  <IconChevronRight />
                </>
              )}
              {location.pathname.startsWith('/medical-record/cases/') && (
                <>
                  <Link to="/medical-record/cases">Quản lý ca bệnh</Link>
                  <IconChevronRight />
                </>
              )}
              <span className="tm-breadcrumb__current">{currentBreadcrumb}</span>
            </nav>
          </div>

          <div className="tm-topbar__right">
            <AccountDropdown />
          </div>
        </header>

        <main className="tm-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
