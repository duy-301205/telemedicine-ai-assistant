import { useEffect, type ReactNode } from 'react';
import { IconClose } from './Icons';

export interface ModalProps {
  title: string;
  ariaLabel?: string;
  onClose: () => void;
  disabled?: boolean;
  children: ReactNode;
  footer?: ReactNode;
}

export function Modal({
  title,
  ariaLabel,
  onClose,
  disabled = false,
  children,
  footer,
}: ModalProps) {
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !disabled) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose, disabled]);

  return (
    <div className="tm-modal-backdrop" role="presentation">
      <div role="dialog" aria-modal="true" aria-label={ariaLabel ?? title} className="tm-modal">
        <header className="tm-modal__header">
          <h2 className="tm-modal__title">{title}</h2>
          <button
            type="button"
            className="tm-btn tm-btn--ghost tm-btn--sm"
            aria-label="Đóng hộp thoại"
            disabled={disabled}
            onClick={onClose}
          >
            <IconClose />
          </button>
        </header>
        <div className="tm-modal__body">{children}</div>
        {footer && <footer className="tm-modal__footer">{footer}</footer>}
      </div>
    </div>
  );
}
