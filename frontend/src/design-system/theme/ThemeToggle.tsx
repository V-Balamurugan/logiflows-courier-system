import React from 'react';
import { Sun, Moon } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

interface ThemeToggleProps {
  className?: string;
}

export const ThemeToggle: React.FC<ThemeToggleProps> = ({ className = '' }) => {
  const { theme, toggleTheme } = useTheme();

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
      title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
      className={`p-2 rounded-lg border transition-all flex items-center justify-center cursor-pointer ${
        theme === 'dark'
          ? 'bg-[#2D302A] border-[#4F473D] text-[#EFE6D6] hover:bg-[#383C34]'
          : 'bg-[#FBF8F2] border-[#DDD3C5] text-[#25231F] hover:bg-[#F4EFE7]'
      } ${className}`}
      style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
    >
      {theme === 'dark' ? (
        <Sun className="w-4 h-4 text-amber-400 transition-transform hover:rotate-45" />
      ) : (
        <Moon className="w-4 h-4 text-[#777168] transition-transform hover:-rotate-12" />
      )}
    </button>
  );
};
