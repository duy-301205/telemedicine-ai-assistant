import type { ReactNode } from 'react';

export type BadgeVariant = 'neutral' | 'primary' | 'success' | 'warning' | 'danger' | 'info';

export interface BadgeProps {
  variant?: BadgeVariant;
  children: ReactNode;
  'data-testid'?: string;
}

export function Badge({ variant = 'neutral', children, 'data-testid': testId }: BadgeProps) {
  return (
    <span className={`tm-badge tm-badge--${variant}`} data-testid={testId}>
      {children}
    </span>
  );
}
