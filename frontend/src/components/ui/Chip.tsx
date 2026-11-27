import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface ChipProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info';
  size?: 'sm' | 'md';
  active?: boolean;
}

export const Chip: React.FC<ChipProps> = ({
  className,
  variant = 'neutral',
  size = 'sm',
  active = false,
  children,
  ...props
}) => {
  const baseStyles =
    'inline-flex items-center gap-1.5 font-mono font-semibold uppercase tracking-wider rounded-full border transition-colors select-none';

  const variants = {
    neutral: 'bg-[var(--color-paper-2)] text-[var(--color-ink-2)] border-[var(--color-line)]',
    accent: 'bg-[var(--color-accent-50)] text-[var(--color-accent)] border-[#e6bcb8]',
    success: 'bg-[var(--color-success-50)] text-[var(--color-success)] border-[#c4dfc6]',
    warning: 'bg-[var(--color-warning-50)] text-[var(--color-warning)] border-[#ead5b0]',
    danger: 'bg-[var(--color-danger-50)] text-[var(--color-danger)] border-[#e6bcb8]',
    info: 'bg-[var(--color-info-50)] text-[var(--color-info)] border-[#c2d4e4]',
  };

  const activeStyles = active ? 'ring-2 ring-[var(--color-accent)] font-bold' : '';

  const sizes = {
    sm: 'px-2.5 py-0.5 text-[10px]',
    md: 'px-3 py-1 text-xs',
  };

  return (
    <span
      className={twMerge(clsx(baseStyles, variants[variant], sizes[size], activeStyles, className))}
      {...props}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-current opacity-80" />
      {children}
    </span>
  );
};
