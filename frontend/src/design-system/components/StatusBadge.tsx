import React from 'react';

interface StatusBadgeProps {
  status: string;
  variant?: 'status' | 'role' | 'priority' | 'type' | 'vehicle' | 'assignment';
  size?: 'sm' | 'md';
  className?: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  status,
  size = 'sm',
  className = '',
}) => {
  const safeStatus = status || 'UNKNOWN';
  const getStyle = () => {
    switch (safeStatus) {
      // Delivered / Verified / Healthy / Available
      case 'DELIVERED':
      case 'COMPLETED':
      case 'PAID':
      case 'AVAILABLE':
      case 'RECONCILED':
      case 'RECEIVED':
      case 'RESOLVED':
        return 'bg-[var(--accent-2-subtle)] text-[var(--accent-2)] border-[#c4dfc6]';

      // Dispatched / In-Transit / Linehaul / Active
      case 'IN_TRANSIT':
      case 'IN_PROGRESS':
      case 'OUT_FOR_DELIVERY':
      case 'DISPATCHED':
      case 'EN_ROUTE':
      case 'SEALED':
      case 'ARRIVED':
      case 'RETURN_IN_TRANSIT':
        return 'bg-[#eef3f8] text-[var(--status-info)] border-[#c2d4e4]';

      // Pending / Booked / Inbound / Sorting
      case 'BOOKED':
      case 'PICKUP_SCHEDULED':
      case 'PICKED_UP':
      case 'AT_ORIGIN_BRANCH':
      case 'SORTED':
      case 'AT_ORIGIN_HUB':
      case 'AT_DESTINATION_HUB':
      case 'AT_DESTINATION_BRANCH':
      case 'PENDING':
      case 'ON_HOLD':
      case 'MAINTENANCE':
      case 'RETURN_TO_ORIGIN':
      case 'RETURNED_TO_SENDER':
        return 'bg-[var(--status-warning-subtle)] text-[var(--status-warning)] border-[#ead5b0]';

      // Failed / Missing / Damaged / High severity
      case 'DELIVERY_FAILED':
      case 'PICKUP_FAILED':
      case 'CANCELLED':
      case 'RETIRED':
      case 'MISSING':
      case 'DAMAGED':
      case 'SEAL_BROKEN':
      case 'CRITICAL':
      case 'FAILED':
        return 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]';

      // Roles
      case 'SUPER_ADMIN':
        return 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]';
      case 'ORG_ADMIN':
        return 'bg-[var(--accent-subtle)] text-[var(--accent)] border-[#e6bcb8]';
      case 'BRANCH_MANAGER':
        return 'bg-[var(--accent-2-subtle)] text-[var(--accent-2)] border-[#c4dfc6]';
      case 'DELIVERY_AGENT':
        return 'bg-[#eef3f8] text-[var(--status-info)] border-[#c2d4e4]';
      case 'CUSTOMER':
        return 'bg-[var(--surface-2)] text-[var(--ink-muted)] border-[var(--border)]';

      default:
        return 'bg-[var(--surface-2)] text-[var(--ink-muted)] border-[var(--border)]';
    }
  };

  const formattedText = safeStatus.replace(/_/g, ' ');

  return (
    <span
      className={`inline-flex items-center font-mono font-semibold uppercase tracking-wider rounded-full border transition-colors ${
        size === 'sm' ? 'px-2.5 py-0.5 text-[10px]' : 'px-3 py-1 text-xs'
      } ${getStyle()} ${className}`}
      style={{ boxShadow: 'var(--shadow-sm)' }}
    >
      <span className="w-1.5 h-1.5 mr-1.5 rounded-full bg-current opacity-80" />
      {formattedText}
    </span>
  );
};
