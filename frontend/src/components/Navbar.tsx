import React from 'react';
import { Link } from 'react-router-dom';
import { Search, Menu, User as UserIcon, Compass } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { ThemeToggle } from '../design-system/theme/ThemeToggle';

interface NavbarProps {
  onMenuClick?: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({ onMenuClick }) => {
  const { user } = useAuth();

  return (
    <header className="h-16 bg-[#FBF8F2]/90 dark:bg-[#1E201C]/90 backdrop-blur-md border-b border-[#DDD3C5] dark:border-[#342F28] px-4 sm:px-8 flex items-center justify-between gap-4 sticky top-0 z-30 transition-colors">
      <div className="flex items-center gap-3 flex-1 max-w-md">
        {onMenuClick && (
          <button
            type="button"
            aria-label="Open navigation menu"
            onClick={onMenuClick}
            className="md:hidden p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] text-[#777168] dark:text-[#A3998B] hover:bg-[#F4EFE7] dark:hover:bg-[#2D302A] shrink-0"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="relative w-full min-w-0">
          <Search className="w-4 h-4 text-[#A29B90] dark:text-[#71685C] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search tracking #, branch, manifest..."
            className="w-full pl-9 pr-12 py-1.5 bg-[#F4EFE7] dark:bg-[#252823] border border-[#DDD3C5] dark:border-[#342F28] rounded-xl text-xs font-mono text-[#25231F] dark:text-[#EFE6D6] placeholder:text-[#A29B90] focus:outline-hidden focus:border-[#B76E43] dark:focus:border-[#D07A4F] transition-all"
          />
          <span className="hidden sm:inline-flex items-center absolute right-2.5 top-1/2 -translate-y-1/2 px-1.5 py-0.5 rounded text-[10px] font-mono bg-[#EAE2D6] dark:bg-[#191A18] text-[#777168] dark:text-[#A3998B] border border-[#DDD3C5] dark:border-[#342F28]">
            ⌘K
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        {/* Public Tracker Shortcut */}
        <Link
          to="/tracking"
          className="text-xs font-mono font-semibold px-2.5 py-1.5 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#252823] text-[#B76E43] dark:text-[#D07A4F] hover:bg-[#EAE2D6] transition-colors flex items-center gap-1.5 whitespace-nowrap"
          style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
        >
          <Compass className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">Public Tracker</span>
        </Link>

        {/* Theme switcher */}
        <ThemeToggle />

        <div className="h-4 w-px bg-[#DDD3C5] dark:bg-[#342F28]"></div>

        {/* Profile Link */}
        <Link
          to="/profile"
          className="flex items-center gap-2.5 p-1 rounded-xl hover:bg-[#F4EFE7] dark:hover:bg-[#2D302A] transition-colors"
        >
          <div className="w-7 h-7 rounded-lg bg-[#EAE2D6] dark:bg-[#2D302A] border border-[#DDD3C5] dark:border-[#342F28] flex items-center justify-center text-[#B76E43] dark:text-[#D07A4F] font-mono font-bold text-xs">
            {user?.full_name?.charAt(0) || <UserIcon className="w-3.5 h-3.5" />}
          </div>
          <div className="text-left hidden sm:block">
            <p className="text-xs font-bold text-[#25231F] dark:text-[#EFE6D6] leading-tight truncate max-w-[120px]">
              {user?.full_name}
            </p>
            <p className="text-[10px] font-mono text-[#777168] dark:text-[#A3998B] truncate max-w-[120px]">
              {user?.email}
            </p>
          </div>
        </Link>
      </div>
    </header>
  );
};
