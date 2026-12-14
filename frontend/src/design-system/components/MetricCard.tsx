import React from 'react';
import { LucideIcon } from 'lucide-react';

interface MetricCardProps {
  title?: string;
  label?: string;
  value: string | number;
  subtitle?: string;
  subtext?: string;
  icon?: LucideIcon;
  trend?: string;
  trendPositive?: boolean;
  color?: 'blue' | 'emerald' | 'amber' | 'purple' | 'rose' | 'indigo' | 'rust';
  accent?: string;
  badge?: string;
  onClick?: () => void;
  className?: string;
}

export const MetricCard: React.FC<MetricCardProps> = ({
  title,
  label,
  value,
  subtitle,
  subtext,
  icon: Icon,
  trend,
  trendPositive,
  color = 'rust',
  accent: _accent,
  badge,
  onClick,
  className = '',
}) => {
  const displayTitle = title || label || '';
  const displaySubtitle = subtitle || subtext;

  // Pure light warm paper status tints
  const colorMap = {
    rust: 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]',
    blue: 'bg-[#eef3f8] text-[var(--status-info)] border-[#c2d4e4]',
    emerald: 'bg-[var(--accent-2-subtle)] text-[var(--accent-2)] border-[#c4dfc6]',
    amber: 'bg-[var(--status-warning-subtle)] text-[var(--status-warning)] border-[#ead5b0]',
    purple: 'bg-[var(--surface-2)] text-[var(--ink-muted)] border-[var(--border)]',
    rose: 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]',
    indigo: 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]',
  };

  return (
    <div
      onClick={onClick}
      className={`rounded-[14px] border border-[var(--border)] bg-[var(--surface)] p-6 text-left transition-all duration-200 shadow-[var(--shadow)] ${
        onClick ? 'cursor-pointer hover:-translate-y-0.5 hover:shadow-[0_12px_28px_rgba(43,33,24,0.12)]' : ''
      } ${className}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[var(--ink-muted)] truncate">
              {displayTitle}
            </p>
            {badge && (
              <span className="px-2 py-0.5 rounded-full font-mono text-[9px] font-bold bg-[var(--surface-2)] text-[var(--ink-muted)] border border-[var(--border)]">
                {badge}
              </span>
            )}
          </div>

          <h3 className="text-2xl sm:text-3xl font-heading font-semibold tracking-tight text-[var(--ink)] mt-2">
            {value}
          </h3>

          {displaySubtitle && (
            <p className="text-xs text-[var(--ink-muted)] mt-1.5 leading-relaxed truncate">
              {displaySubtitle}
            </p>
          )}

          {trend && (
            <div className="flex items-center gap-1.5 mt-2.5 text-xs font-mono font-semibold">
              <span className={trendPositive ? 'text-[var(--accent-2)]' : 'text-[var(--accent)]'}>
                {trendPositive ? '▲' : '▼'} {trend}
              </span>
              <span className="text-[10px] text-[var(--ink-subtle)] font-sans">vs last cycle</span>
            </div>
          )}
        </div>

        {Icon && (
          <div className={`p-3 rounded-full border shrink-0 ${colorMap[color]}`}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>
    </div>
  );
};
