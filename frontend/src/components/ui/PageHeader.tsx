import type { ReactNode } from 'react';

export interface PageHeaderProps {
  title: string;
  subtitle?: string;
  badges?: ReactNode;
  actions?: ReactNode;
}

export function PageHeader({ title, subtitle, badges, actions }: PageHeaderProps) {
  return (
    <header className="tm-page-header">
      <div className="tm-page-header__main">
        <div className="tm-page-header__title-row">
          <h1 className="tm-page-header__title">{title}</h1>
          {badges}
        </div>
        {subtitle && <p className="tm-page-header__subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="tm-page-header__actions">{actions}</div>}
    </header>
  );
}
