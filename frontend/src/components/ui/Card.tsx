import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  interactive?: boolean;
}

export const Card: React.FC<CardProps> = ({ className, interactive = false, children, ...props }) => {
  return (
    <div
      className={twMerge(
        clsx(
          'bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[16px] shadow-card p-6 text-[var(--color-ink)] transition-all duration-200',
          interactive && 'hover:-translate-y-0.5 hover:border-[var(--color-line-strong)] hover:shadow-pop cursor-pointer',
          className
        )
      )}
      {...props}
    >
      {children}
    </div>
  );
};

export const CardHeader: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={twMerge('flex flex-col space-y-1.5 pb-4 border-b border-[var(--color-line)]', className)} {...props} />
);

export const CardTitle: React.FC<React.HTMLAttributes<HTMLHeadingElement>> = ({ className, ...props }) => (
  <h3 className={twMerge('font-heading font-semibold text-lg tracking-tight text-[var(--color-ink)]', className)} {...props} />
);

export const CardDescription: React.FC<React.HTMLAttributes<HTMLParagraphElement>> = ({ className, ...props }) => (
  <p className={twMerge('text-xs text-[var(--color-ink-2)] leading-relaxed', className)} {...props} />
);

export const CardContent: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={twMerge('pt-4', className)} {...props} />
);

export const CardFooter: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={twMerge('flex items-center justify-end gap-3 pt-4 border-t border-[var(--color-line)] mt-4', className)} {...props} />
);
