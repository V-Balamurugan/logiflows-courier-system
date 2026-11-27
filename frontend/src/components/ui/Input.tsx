import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  error?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, error, ...props }, ref) => {
    return (
      <input
        ref={ref}
        className={twMerge(
          clsx(
            'w-full px-3.5 py-2.5 rounded-[10px] border bg-[var(--color-surface)] text-[var(--color-ink)] text-base sm:text-sm font-sans placeholder:text-[var(--color-ink-3)] transition-all duration-180 min-h-[44px]',
            'focus:outline-none focus:border-[var(--color-accent)] focus:ring-2 focus:ring-[var(--color-accent)]',
            error
              ? 'border-[var(--color-danger)] focus:border-[var(--color-danger)] focus:ring-[var(--color-danger)]'
              : 'border-[var(--color-line)]',
            className
          )
        )}
        {...props}
      />
    );
  }
);

Input.displayName = 'Input';
