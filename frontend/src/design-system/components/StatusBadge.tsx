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
  const getStyle = () => {
    switch (status) {
      // Delivered / Verified / Healthy / Available
      case 'DELIVERED':
      case 'COMPLETED':
      case 'PAID':
      case 'AVAILABLE':
      case 'RECONCILED':
      case 'RECEIVED':
      case 'RESOLVED':
        return 'bg-[#EDF5EE] dark:bg-[#1A261B] text-[#558A59] dark:text-[#6CA570] border-[#C4DFC6] dark:border-[#2C402E]';

      // Dispatched / In-Transit / Linehaul / Active
      case 'IN_TRANSIT':
      case 'IN_PROGRESS':
      case 'OUT_FOR_DELIVERY':
      case 'DISPATCHED':
      case 'EN_ROUTE':
      case 'SEALED':
      case 'ARRIVED':
        return 'bg-[#EEF3F8] dark:bg-[#1C242C] text-[#6686A3] dark:text-[#7899B8] border-[#C2D4E4] dark:border-[#2F4050]';

      // Pending / Booked / Inbound
      case 'BOOKED':
      case 'PICKUP_SCHEDULED':
      case 'PICKED_UP':
      case 'AT_ORIGIN_BRANCH':
      case 'AT_DESTINATION_BRANCH':
      case 'PENDING':
      case 'ON_HOLD':
      case 'MAINTENANCE':
        return 'bg-[#FAF3E6] dark:bg-[#2B2317] text-[#C18A36] dark:text-[#D49D4A] border-[#EAD5B0] dark:border-[#4B3B24]';

      // Failed / Missing / Damaged / High severity
      case 'DELIVERY_FAILED':
      case 'CANCELLED':
      case 'RETIRED':
      case 'MISSING':
      case 'DAMAGED':
      case 'SEAL_BROKEN':
      case 'CRITICAL':
      case 'FAILED':
        return 'bg-[#F9ECEB] dark:bg-[#2B1D1C] text-[#B65349] dark:text-[#C9665B] border-[#E6BCB8] dark:border-[#4B2E2C]';

      // Roles
      case 'SUPER_ADMIN':
        return 'bg-[#F9ECEB] dark:bg-[#2B1D1C] text-[#B65349] dark:text-[#C9665B] border-[#E6BCB8] dark:border-[#4B2E2C]';
      case 'ORG_ADMIN':
        return 'bg-[#F6EDE6] dark:bg-[#31251E] text-[#B76E43] dark:text-[#D07A4F] border-[#E5C9BA] dark:border-[#523A2B]';
      case 'BRANCH_MANAGER':
        return 'bg-[#EDF2ED] dark:bg-[#222923] text-[#687C6B] dark:text-[#7F9E83] border-[#C5D4C7] dark:border-[#38463A]';
      case 'DELIVERY_AGENT':
        return 'bg-[#EEF3F8] dark:bg-[#1C242C] text-[#6686A3] dark:text-[#7899B8] border-[#C2D4E4] dark:border-[#2F4050]';
      case 'CUSTOMER':
        return 'bg-[#F4EFE7] dark:bg-[#232521] text-[#777168] dark:text-[#A3998B] border-[#DDD3C5] dark:border-[#342F28]';

      default:
        return 'bg-[#F4EFE7] dark:bg-[#232521] text-[#777168] dark:text-[#A3998B] border-[#DDD3C5] dark:border-[#342F28]';
    }
  };

  const formattedText = status.replace(/_/g, ' ');

  return (
    <span
      className={`inline-flex items-center font-mono font-semibold uppercase tracking-wider rounded-md border transition-colors ${
        size === 'sm' ? 'px-2 py-0.5 text-[10px]' : 'px-2.5 py-1 text-xs'
      } ${getStyle()} ${className}`}
      style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
    >
      <span className="w-1.5 h-1.5 mr-1.5 rounded-full bg-current opacity-80" />
      {formattedText}
    </span>
  );
};
