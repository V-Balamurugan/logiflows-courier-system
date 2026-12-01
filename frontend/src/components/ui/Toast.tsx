import React from 'react';
import { CheckCircle2, AlertTriangle, AlertCircle, Info, X } from 'lucide-react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface ToastProps {
  variant?: 'success' | 'warning' | 'danger' | 'info';
  title?: string;
  message: string;
  onClose?: () => void;
  className?: string;
}

export const Toast: React.FC<ToastProps> = ({
  variant = 'info',
  title,
  message,
  onClose,
  className,
}) => {
  const icons = {
    success: CheckCircle2,
    warning: AlertTriangle,
    danger: AlertCircle,
    info: Info,
  };

  const Icon = icons[variant];

  const variants = {
    success: 'bg-[var(--color-success-50)] text-[var(--color-success)] border-[#c4dfc6]',
    warning: 'bg-[var(--color-warning-50)] text-[var(--color-warning)] border-[#ead5b0]',
    danger: 'bg-[var(--color-danger-50)] text-[var(--color-danger)] border-[#e6bcb8]',
    info: 'bg-[var(--color-info-50)] text-[var(--color-info)] border-[#c2d4e4]',
  };

  return (
    <div
      className={twMerge(
        clsx(
          'p-4 rounded-[12px] border flex items-start gap-3 shadow-card',
          variants[variant],
          className
        )
      )}
      role="alert"
    >
      <Icon className="w-5 h-5 shrink-0 mt-0.5" />
      <div className="flex-1 min-w-0">
        {title && <h5 className="font-heading font-semibold text-sm">{title}</h5>}
        <p className="text-xs leading-relaxed opacity-90">{message}</p>
      </div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Dismiss alert"
          className="p-1 rounded-full hover:bg-black/5 cursor-pointer shrink-0"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
};
