import React from 'react';
import { LucideIcon, PackageOpen } from 'lucide-react';
import { Button } from './Button';
import { twMerge } from 'tailwind-merge';

export interface EmptyStateProps {
  title: string;
  description: string;
  icon?: LucideIcon;
  action?: {
    label: string;
    onClick: () => void;
    icon?: LucideIcon;
  };
  className?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  icon: Icon = PackageOpen,
  action,
  className = '',
}) => {
  return (
    <div
      className={twMerge(
        'rounded-[16px] border border-[var(--color-line)] bg-[var(--color-surface)] p-10 text-center flex flex-col items-center justify-center shadow-card',
        className
      )}
    >
      <div className="w-14 h-14 rounded-full bg-[var(--color-accent-50)] border border-[var(--color-line)] flex items-center justify-center text-[var(--color-accent)] mb-4">
        <Icon className="w-7 h-7" />
      </div>

      <h3 className="text-lg font-heading font-semibold text-[var(--color-ink)] tracking-tight">
        {title}
      </h3>
      <p className="text-xs sm:text-sm text-[var(--color-ink-2)] mt-1.5 max-w-sm leading-relaxed">
        {description}
      </p>

      {action && (
        <Button
          onClick={action.onClick}
          className="mt-5"
          icon={action.icon ? <action.icon className="w-4 h-4" /> : undefined}
        >
          {action.label}
        </Button>
      )}
    </div>
  );
};
