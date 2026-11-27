import React from 'react';
import { LucideIcon, PackageOpen } from 'lucide-react';

interface EmptyStateProps {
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
      className={`rounded-[14px] border border-[var(--border)] bg-[var(--surface)] p-10 text-center flex flex-col items-center justify-center shadow-[var(--shadow)] ${className}`}
    >
      <div className="w-14 h-14 rounded-full bg-[var(--accent-subtle)] border border-[var(--border)] flex items-center justify-center text-[var(--accent)] mb-4 shadow-[var(--shadow-sm)]">
        <Icon className="w-7 h-7" />
      </div>

      <h3 className="text-lg font-heading font-semibold text-[var(--ink)] tracking-tight">
        {title}
      </h3>
      <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1.5 max-w-sm leading-relaxed">
        {description}
      </p>

      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-5 btn-pill btn-pill-primary"
        >
          {action.icon && <action.icon className="w-4 h-4" />}
          <span>{action.label}</span>
        </button>
      )}
    </div>
  );
};
