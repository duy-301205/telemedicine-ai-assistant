import { useState, type InputHTMLAttributes } from 'react';
import { IconEye, IconEyeOff } from './Icons';

export interface PasswordInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {
  id: string;
  label: string;
  helperText?: string;
}

/**
 * Password input with visibility toggle. Preserves the exact raw string value
 * without trimming or normalizing characters.
 */
export function PasswordInput({
  id,
  label,
  helperText,
  disabled,
  className = '',
  ...props
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="tm-field">
      <label htmlFor={id} className="tm-label">
        {label}
      </label>
      <div className="tm-input-wrap">
        <input
          id={id}
          type={visible ? 'text' : 'password'}
          disabled={disabled}
          className={`tm-input tm-input--with-toggle ${className}`.trim()}
          {...props}
        />
        <button
          type="button"
          className="tm-password-toggle"
          disabled={disabled}
          aria-label={visible ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
          onClick={() => setVisible((prev) => !prev)}
        >
          {visible ? <IconEyeOff /> : <IconEye />}
        </button>
      </div>
      {helperText && <span className="tm-helper">{helperText}</span>}
    </div>
  );
}
