import type { InputHTMLAttributes } from 'react';

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  id: string;
  label: string;
  helperText?: string;
}

export function Input({ id, label, helperText, className = '', ...props }: InputProps) {
  return (
    <div className="tm-field">
      <label htmlFor={id} className="tm-label">
        {label}
      </label>
      <input id={id} className={`tm-input ${className}`.trim()} {...props} />
      {helperText && <span className="tm-helper">{helperText}</span>}
    </div>
  );
}
