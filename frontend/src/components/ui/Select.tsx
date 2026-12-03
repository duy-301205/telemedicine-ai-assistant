import type { ReactNode, SelectHTMLAttributes } from 'react';

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  id: string;
  label: string;
  helperText?: string;
  children: ReactNode;
}

export function Select({ id, label, helperText, className = '', children, ...props }: SelectProps) {
  return (
    <div className="tm-field">
      <label htmlFor={id} className="tm-label">
        {label}
      </label>
      <select id={id} className={`tm-select ${className}`.trim()} {...props}>
        {children}
      </select>
      {helperText && <span className="tm-helper">{helperText}</span>}
    </div>
  );
}
