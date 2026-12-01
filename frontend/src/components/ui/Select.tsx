import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { ChevronDown } from 'lucide-react';

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  error?: boolean;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, error, children, ...props }, ref) => {
    return (
      <div className="relative w-full">
        <select
          ref={ref}
          className={twMerge(
            clsx(
              'w-full appearance-none px-3.5 py-2.5 pr-10 rounded-[10px] border bg-[var(--color-surface)] text-[var(--color-ink)] text-base sm:text-sm font-sans transition-all duration-180 min-h-[44px] cursor-pointer',
              'focus:outline-none focus:border-[var(--color-accent)] focus:ring-2 focus:ring-[var(--color-accent)]',
              error
                ? 'border-[var(--color-danger)] focus:border-[var(--color-danger)] focus:ring-[var(--color-danger)]'
                : 'border-[var(--color-line)]',
              className
            )
          )}
          {...props}
        >
          {children}
        </select>
        <ChevronDown className="w-4 h-4 text-[var(--color-ink-3)] absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
      </div>
    );
  }
);

Select.displayName = 'Select';
