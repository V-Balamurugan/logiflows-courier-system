import React from 'react';
import { LucideIcon } from 'lucide-react';
import { MetricCard } from '../design-system/components/MetricCard';

interface StatCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon: LucideIcon;
  trend?: string;
  trendPositive?: boolean;
  color?: 'blue' | 'emerald' | 'amber' | 'purple' | 'rose' | 'indigo';
}

export const StatCard: React.FC<StatCardProps> = ({
  title,
  value,
  subtitle,
  icon,
  trend,
  trendPositive,
  color = 'blue',
}) => {
  return (
    <MetricCard
      title={title}
      value={value}
      subtitle={subtitle}
      icon={icon}
      trend={trend}
      trendPositive={trendPositive}
      color={color}
    />
  );
};
