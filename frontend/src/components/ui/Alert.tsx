import type { ReactNode } from 'react';
import { IconCheckCircle, IconInfo, IconShieldAlert } from './Icons';

export type AlertVariant = 'info' | 'success' | 'warning' | 'danger';

export interface AlertProps {
  variant?: AlertVariant;
  role?: 'alert' | 'status';
  children: ReactNode;
}

export function Alert({ variant = 'info', role, children }: AlertProps) {
  const effectiveRole = role ?? (variant === 'danger' ? 'alert' : 'status');
  const Icon =
    variant === 'success'
      ? IconCheckCircle
      : variant === 'danger' || variant === 'warning'
        ? IconShieldAlert
        : IconInfo;

  return (
    <div role={effectiveRole} className={`tm-alert tm-alert--${variant}`}>
      <span className="tm-alert__icon">
        <Icon />
      </span>
      <div className="tm-alert__content">{children}</div>
    </div>
  );
}
