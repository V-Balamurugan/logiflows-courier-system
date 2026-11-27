import React from 'react';
import { twMerge } from 'tailwind-merge';

interface FieldProps {
  label?: string;
  htmlFor?: string;
  hint?: string;
  error?: string;
  required?: boolean;
  className?: string;
  children: React.ReactNode;
}

export const Field: React.FC<FieldProps> = ({
  label,
  htmlFor,
  hint,
  error,
  required,
  className = '',
  children,
}) => {
  return (
    <div className={twMerge('space-y-1.5 text-left', className)}>
      {label && (
        <label
          htmlFor={htmlFor}
          className="block text-xs font-mono font-semibold uppercase tracking-wider text-[var(--color-ink-2)]"
        >
          {label} {required && <span className="text-[var(--color-accent)]">*</span>}
        </label>
      )}
      {children}
      {hint && !error && (
        <p className="text-[11px] text-[var(--color-ink-3)] leading-tight">{hint}</p>
      )}
      {error && (
        <p className="text-[11px] font-medium text-[var(--color-danger)] leading-tight">{error}</p>
      )}
    </div>
  );
};
