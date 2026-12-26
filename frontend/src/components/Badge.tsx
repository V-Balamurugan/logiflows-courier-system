import React from 'react';
import { StatusBadge } from '../design-system/components/StatusBadge';

interface BadgeProps {
  status: string;
  variant?: 'status' | 'role' | 'vehicle' | 'assignment';
}

export const Badge: React.FC<BadgeProps> = ({ status, variant }) => {
  return <StatusBadge status={status} variant={variant} />;
};
