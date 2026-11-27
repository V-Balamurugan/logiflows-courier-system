import React from 'react';
import { Link } from 'react-router-dom';
import { Search, Menu, User as UserIcon, Compass } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';

interface NavbarProps {
  onMenuClick?: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({ onMenuClick }) => {
  const { user } = useAuth();

  return (
    <header className="h-16 bg-[var(--color-surface)]/95 backdrop-blur-md border-b border-[var(--color-line)] px-4 sm:px-8 flex items-center justify-between gap-4 sticky top-0 z-30 transition-colors shadow-card">
      <div className="flex items-center gap-3 flex-1 max-w-md">
        {onMenuClick && (
          <button
            type="button"
            aria-label="Open navigation menu"
            onClick={onMenuClick}
            className="lg:hidden p-2 rounded-full border border-[var(--color-line)] text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)] hover:text-[var(--color-ink)] shrink-0 min-w-[44px] min-h-[44px] flex items-center justify-center transition-colors cursor-pointer"
          >
            <Menu className="w-5 h-5" />
          </button>
        )}
        <div className="relative w-full min-w-0">
          <Search className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search tracking #, branch, manifest..."
            className="w-full pl-10 pr-12 py-2 bg-[var(--color-paper)] border border-[var(--color-line)] rounded-[10px] text-xs font-mono text-[var(--color-ink)] placeholder:text-[var(--color-ink-3)] focus:outline-hidden focus:border-[var(--color-accent)] focus:ring-2 focus:ring-[var(--color-accent)] transition-all min-h-[40px]"
          />
          <span className="hidden sm:inline-flex items-center absolute right-2.5 top-1/2 -translate-y-1/2 px-1.5 py-0.5 rounded text-[10px] font-mono bg-[var(--color-paper-2)] text-[var(--color-ink-2)] border border-[var(--color-line)]">
            ⌘K
          </span>
        </div>
      </div>

      <div className="flex items-center gap-3 shrink-0">
        {/* Public Tracker Shortcut Pill */}
        <Link
          to="/tracking"
          className="text-xs font-mono font-semibold px-3.5 py-2 rounded-full border border-[var(--color-line)] bg-[var(--color-paper-2)] text-[var(--color-accent)] hover:bg-[var(--color-accent-50)] transition-colors flex items-center gap-1.5 whitespace-nowrap min-h-[40px]"
        >
          <Compass className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">Public Tracker</span>
        </Link>

        <div className="h-4 w-px bg-[var(--color-line)]" />

        {/* Profile Link */}
        <Link
          to="/profile"
          className="flex items-center gap-2.5 p-1 rounded-full hover:bg-[var(--color-paper-2)] transition-colors min-h-[44px]"
        >
          <div className="w-8 h-8 rounded-full bg-[var(--color-paper-2)] border border-[var(--color-line)] flex items-center justify-center text-[var(--color-accent)] font-mono font-bold text-xs">
            {user?.full_name?.charAt(0) || <UserIcon className="w-4 h-4" />}
          </div>
          <div className="text-left hidden sm:block pr-2">
            <p className="text-xs font-bold text-[var(--color-ink)] leading-tight truncate max-w-[120px]">
              {user?.full_name}
            </p>
            <p className="text-[10px] font-mono text-[var(--color-ink-2)] truncate max-w-[120px]">
              {user?.email}
            </p>
          </div>
        </Link>
      </div>
    </header>
  );
};
