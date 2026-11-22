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
      className={`rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-10 text-center flex flex-col items-center justify-center ${className}`}
      style={{ boxShadow: 'var(--shadow-editorial)' }}
    >
      <div className="w-12 h-12 rounded-xl bg-[#F4EFE7] dark:bg-[#2D302A] border border-[#DDD3C5] dark:border-[#342F28] flex items-center justify-center text-[#B76E43] dark:text-[#D07A4F] mb-3">
        <Icon className="w-6 h-6" />
      </div>

      <h3 className="text-base font-bold font-mono text-[#25231F] dark:text-[#EFE6D6] tracking-tight">
        {title}
      </h3>
      <p className="text-xs text-[#777168] dark:text-[#A3998B] mt-1 max-w-sm leading-relaxed">
        {description}
      </p>

      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-4 px-4 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
          style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
        >
          {action.icon && <action.icon className="w-3.5 h-3.5" />}
          <span>{action.label}</span>
        </button>
      )}
    </div>
  );
};
