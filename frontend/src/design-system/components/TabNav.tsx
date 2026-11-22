import React from 'react';

export interface TabItem {
  id: string;
  label: string;
  count?: number;
  icon?: React.ComponentType<{ className?: string }>;
}

interface TabNavProps {
  tabs: TabItem[];
  activeTabId: string;
  onTabChange: (tabId: string) => void;
  className?: string;
}

export const TabNav: React.FC<TabNavProps> = ({
  tabs,
  activeTabId,
  onTabChange,
  className = '',
}) => {
  return (
    <div className={`flex items-center gap-1.5 p-1 bg-[#EAE2D6] dark:bg-[#1E201C] rounded-xl border border-[#DDD3C5] dark:border-[#342F28] overflow-x-auto ${className}`}>
      {tabs.map((tab) => {
        const isActive = activeTabId === tab.id;
        const Icon = tab.icon;

        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onTabChange(tab.id)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-2 cursor-pointer shrink-0 select-none ${
              isActive
                ? 'bg-[#FBF8F2] dark:bg-[#2D302A] text-[#25231F] dark:text-[#EFE6D6] border border-[#DDD3C5] dark:border-[#4F473D] shadow-xs'
                : 'text-[#777168] dark:text-[#A3998B] hover:text-[#25231F] dark:hover:text-[#EFE6D6] hover:bg-[#F4EFE7]/60 dark:hover:bg-[#252823]'
            }`}
          >
            {Icon && <Icon className="w-3.5 h-3.5" />}
            <span>{tab.label}</span>
            {tab.count !== undefined && (
              <span
                className={`font-mono text-[10px] px-1.5 py-0.2 rounded ${
                  isActive
                    ? 'bg-[#B76E43] dark:bg-[#D07A4F] text-white font-bold'
                    : 'bg-[#DDD3C5] dark:bg-[#342F28] text-[#777168] dark:text-[#A3998B]'
                }`}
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
