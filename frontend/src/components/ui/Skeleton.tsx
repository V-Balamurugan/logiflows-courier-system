import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export const Skeleton: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => {
  return (
    <div
      className={twMerge(
        'animate-pulse rounded-[10px] bg-[var(--color-paper-2)] border border-[var(--color-line)]',
        className
      )}
      {...props}
    />
  );
};
