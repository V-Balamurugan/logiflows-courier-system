import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface TabItem {
  id: string;
  label: string;
  count?: number;
  icon?: React.ComponentType<{ className?: string }>;
}

export interface TabsProps {
  tabs: TabItem[];
  activeTabId: string;
  onChange: (tabId: string) => void;
  className?: string;
}

export const Tabs: React.FC<TabsProps> = ({ tabs, activeTabId, onChange, className }) => {
  return (
    <div
      className={twMerge(
        'flex items-center gap-1.5 p-1.5 bg-[var(--color-paper-2)] rounded-full border border-[var(--color-line)] overflow-x-auto select-none',
        className
      )}
    >
      {tabs.map((tab) => {
        const isActive = activeTabId === tab.id;
        const Icon = tab.icon;

        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onChange(tab.id)}
            className={clsx(
              'px-4 py-2 rounded-full text-xs font-semibold transition-all flex items-center gap-2 cursor-pointer shrink-0 min-h-[36px]',
              isActive
                ? 'bg-[var(--color-surface)] text-[var(--color-ink)] border border-[var(--color-line)] shadow-card'
                : 'text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-surface)]/60'
            )}
          >
            {Icon && <Icon className="w-3.5 h-3.5" />}
            <span>{tab.label}</span>
            {tab.count !== undefined && (
              <span
                className={clsx(
                  'font-mono text-[10px] px-2 py-0.5 rounded-full',
                  isActive
                    ? 'bg-[var(--color-accent)] text-[var(--color-paper)] font-bold'
                    : 'bg-[var(--color-line)] text-[var(--color-ink-2)]'
                )}
              >
                {tab.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
};
