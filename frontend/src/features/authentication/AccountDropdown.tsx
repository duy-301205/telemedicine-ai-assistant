import { useEffect, useId, useRef, useState } from 'react';
import { Link } from 'react-router';
import { IconChevronDown, IconKey, IconLogOut, IconUser } from '../../components/ui';
import { useAuth } from './useAuth';
import { getInitials } from './userDisplay';

export function AccountDropdown() {
  const { user, logoutUser } = useAuth();
  const [open, setOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  if (!user) {
    return null;
  }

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

  const initials = getInitials(user.display_name, user.email);

  return (
    <div className="tm-account-menu" ref={containerRef}>
      <button
        ref={triggerRef}
        type="button"
        className="tm-account-trigger"
        data-testid="current-user-badge"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="tm-avatar" aria-hidden="true">
          {initials}
        </span>
        <span className="tm-account-trigger__meta">
          <span className="tm-account-trigger__name">{user.display_name}</span>
          <span className="tm-account-trigger__role">{user.role}</span>
        </span>
        <IconChevronDown className={`tm-account-trigger__chevron ${open ? 'is-open' : ''}`} />
      </button>

      {open && (
        <div id={menuId} className="tm-account-dropdown" role="menu" aria-label="Tài khoản">
          <div className="tm-account-dropdown__header">
            <div className="tm-account-dropdown__name">{user.display_name}</div>
            <div className="tm-account-dropdown__email">{user.email}</div>
          </div>

          <Link
            to="/me"
            role="menuitem"
            className="tm-account-dropdown__item"
            onClick={() => setOpen(false)}
          >
            <IconUser />
            <span>Hồ sơ cá nhân</span>
          </Link>

          <Link
            to="/me/password"
            role="menuitem"
            className="tm-account-dropdown__item"
            onClick={() => setOpen(false)}
          >
            <IconKey />
            <span>Bảo mật tài khoản</span>
          </Link>

          <div className="tm-account-dropdown__divider" role="separator" />

          <button
            type="button"
            role="menuitem"
            className="tm-account-dropdown__item tm-account-dropdown__item--danger"
            disabled={loggingOut}
            onClick={() => void handleLogout()}
          >
            <IconLogOut />
            <span>{loggingOut ? 'Đang đăng xuất...' : 'Đăng xuất'}</span>
          </button>
        </div>
      )}
    </div>
  );
}
