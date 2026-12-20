import { useEffect, useRef, type ReactNode } from 'react';
import { IconClose } from './Icons';

export interface DrawerProps {
  open: boolean;
  title: string;
  subtitle?: string;
  ariaLabel?: string;
  onClose: () => void;
  disabled?: boolean;
  size?: 'md' | 'lg';
  children: ReactNode;
}

export function Drawer({
  open,
  title,
  subtitle,
  ariaLabel,
  onClose,
  disabled = false,
  size = 'md',
  children,
}: DrawerProps) {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    const previousHtmlOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    panelRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !disabled) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.documentElement.style.overflow = previousHtmlOverflow;
      previousFocusRef.current?.focus?.();
    };
  }, [open, onClose, disabled]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="tm-drawer-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !disabled) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel ?? title}
        className={`tm-drawer ${size === 'lg' ? 'tm-drawer--lg' : ''}`}
      >
        <header className="tm-drawer__header">
          <div className="tm-drawer__title-group">
            <h2 className="tm-drawer__title">{title}</h2>
            {subtitle && <p className="tm-drawer__subtitle">{subtitle}</p>}
          </div>
          <button
            type="button"
            className="tm-btn tm-btn--ghost tm-btn--sm"
            aria-label="Đóng ngăn kéo"
            disabled={disabled}
            onClick={onClose}
          >
            <IconClose />
          </button>
        </header>
        <div className="tm-drawer__body">{children}</div>
      </div>
    </div>
  );
}
