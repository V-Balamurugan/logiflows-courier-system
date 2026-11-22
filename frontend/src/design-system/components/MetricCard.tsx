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
  accent,
  badge,
  onClick,
  className = '',
}) => {
  const displayTitle = title || label || '';
  const displaySubtitle = subtitle || subtext;
  const colorMap = {
    rust: 'bg-[#F6EDE6] dark:bg-[#31251E] text-[#B76E43] dark:text-[#D07A4F] border-[#E5C9BA] dark:border-[#523A2B]',
    blue: 'bg-[#EEF3F8] dark:bg-[#1C242C] text-[#6686A3] dark:text-[#7899B8] border-[#C2D4E4] dark:border-[#2F4050]',
    emerald: 'bg-[#EDF5EE] dark:bg-[#1A261B] text-[#558A59] dark:text-[#6CA570] border-[#C4DFC6] dark:border-[#2C402E]',
    amber: 'bg-[#FAF3E6] dark:bg-[#2B2317] text-[#C18A36] dark:text-[#D49D4A] border-[#EAD5B0] dark:border-[#4B3B24]',
    purple: 'bg-[#F4EFE7] dark:bg-[#24201C] text-[#687C6B] dark:text-[#7F9E83] border-[#DDD3C5] dark:border-[#38463A]',
    rose: 'bg-[#F9ECEB] dark:bg-[#2B1D1C] text-[#B65349] dark:text-[#C9665B] border-[#E6BCB8] dark:border-[#4B2E2C]',
    indigo: 'bg-[#F6EDE6] dark:bg-[#31251E] text-[#B76E43] dark:text-[#D07A4F] border-[#E5C9BA] dark:border-[#523A2B]',
  };

  return (
    <div
      onClick={onClick}
      className={`rounded-xl border transition-all p-5 text-left bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] ${
        onClick ? 'cursor-pointer hover:-translate-y-0.5' : ''
      } ${className}`}
      style={{ boxShadow: 'var(--shadow-editorial)' }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] truncate">
              {displayTitle}
            </p>
            {badge && (
              <span className="px-1.5 py-0.2 rounded font-mono text-[9px] font-bold bg-[#EAE2D6] dark:bg-[#2D302A] text-[#777168] dark:text-[#A3998B]">
                {badge}
              </span>
            )}
          </div>

          <h3 className="text-2xl font-bold font-mono tracking-tight text-[#25231F] dark:text-[#EFE6D6] mt-1.5">
            {value}
          </h3>

          {displaySubtitle && (
            <p className="text-xs text-[#777168] dark:text-[#A3998B] mt-1 leading-snug truncate">
              {displaySubtitle}
            </p>
          )}

          {trend && (
            <div className="flex items-center gap-1 mt-2 text-xs font-mono font-semibold">
              <span className={trendPositive ? 'text-[#558A59] dark:text-[#6CA570]' : 'text-[#B65349] dark:text-[#C9665B]'}>
                {trendPositive ? '▲' : '▼'} {trend}
              </span>
              <span className="text-[10px] text-[#A29B90] font-sans">vs last cycle</span>
            </div>
          )}
        </div>

        {Icon && (
          <div className={`p-2.5 rounded-lg border shrink-0 ${colorMap[color]}`}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>
    </div>
  );
};
