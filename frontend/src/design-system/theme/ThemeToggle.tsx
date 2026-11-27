import React from 'react';
import { Sun } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

interface ThemeToggleProps {
  className?: string;
}

export const ThemeToggle: React.FC<ThemeToggleProps> = ({ className = '' }) => {
  const { theme } = useTheme();

  return (
    <div
      title="Warm paper light theme active"
      className={`p-2 rounded-full border border-[var(--border)] bg-[var(--surface-2)] text-[var(--accent)] flex items-center justify-center select-none ${className}`}
      style={{ boxShadow: 'var(--shadow-sm)' }}
    >
      <Sun className="w-4 h-4 text-[var(--accent)]" />
    </div>
  );
};
