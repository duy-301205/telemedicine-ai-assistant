import type { HTMLAttributes, ReactNode } from 'react';

export interface CardProps extends HTMLAttributes<HTMLElement> {
  children: ReactNode;
}

export function Card({ children, className = '', ...props }: CardProps) {
  return (
    <section className={`tm-card ${className}`.trim()} {...props}>
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="tm-card__header">
      <div>
        <h1 className="tm-card__title">{title}</h1>
        {subtitle && <p className="tm-card__subtitle">{subtitle}</p>}
      </div>
      {actions && <div>{actions}</div>}
    </header>
  );
}

export function CardBody({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={`tm-card__body ${className}`.trim()}>{children}</div>;
}

export function CardFooter({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return <footer className={`tm-card__footer ${className}`.trim()}>{children}</footer>;
}
