import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { Loader2 } from 'lucide-react';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  icon?: React.ReactNode;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant = 'primary',
      size = 'md',
      loading = false,
      disabled,
      icon,
      children,
      ...props
    },
    ref
  ) => {
    const baseStyles =
      'inline-flex items-center justify-center gap-2 rounded-full font-semibold transition-all duration-200 cursor-pointer select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-accent)] disabled:opacity-50 disabled:cursor-not-allowed disabled:transform-none disabled:shadow-none min-h-[44px]';

    const variants = {
      primary:
        'bg-[var(--color-accent)] text-[var(--color-paper)] hover:bg-[var(--color-accent-600)] hover:-translate-y-0.5 shadow-card active:translate-y-0',
      secondary:
        'bg-transparent text-[var(--color-ink)] border-[1.5px] border-[var(--color-ink)] hover:bg-[var(--color-paper-2)] hover:-translate-y-0.5 active:translate-y-0',
      ghost:
        'bg-transparent text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] active:bg-[var(--color-line)]',
      danger:
        'bg-[var(--color-danger)] text-[var(--color-paper)] hover:bg-[#962e25] hover:-translate-y-0.5 shadow-card active:translate-y-0',
    };

    const sizes = {
      sm: 'px-3.5 py-1.5 text-xs min-h-[38px]',
      md: 'px-5 py-2.5 text-sm min-h-[44px]',
      lg: 'px-7 py-3 text-base min-h-[48px]',
    };

    return (
      <button
        ref={ref}
        disabled={disabled || loading}
        className={twMerge(clsx(baseStyles, variants[variant], sizes[size], className))}
        {...props}
      >
        {loading ? (
          <Loader2 className="w-4 h-4 animate-spin shrink-0" />
        ) : icon ? (
          <span className="shrink-0">{icon}</span>
        ) : null}
        <span>{children}</span>
      </button>
    );
  }
);

Button.displayName = 'Button';
