import React, { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from '../components/Sidebar';
import { Navbar } from '../components/Navbar';

export const DashboardLayout: React.FC = () => {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="flex min-h-screen bg-[var(--bg)] text-[var(--ink)] transition-colors">
      {/* Sticky / Drawer Sidebar */}
      <Sidebar mobileOpen={mobileNavOpen} onClose={() => setMobileNavOpen(false)} />

      {/* Main Content Area: max-width 1100px on desktop with safe area support */}
      <div className="flex-1 flex flex-col min-w-0">
        <Navbar onMenuClick={() => setMobileNavOpen(true)} />
        <main className="flex-1 w-full max-w-[1100px] mx-auto p-4 sm:p-6 lg:p-8 pb-[calc(2rem+env(safe-area-inset-bottom,0px))] overflow-y-auto overflow-x-hidden">
          <Outlet />
        </main>

        {/* Compact Internal Dashboard Footer */}
        <footer className="w-full max-w-[1100px] mx-auto px-4 sm:px-6 lg:px-8 py-3 border-t border-[var(--color-line)] text-xs font-mono text-[var(--color-ink-3)] flex flex-col sm:flex-row items-center justify-between gap-2">
          <span>&copy; 2026 LogiFlows Courier Systems Inc. · Internal Operations Desk</span>
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5 text-[#2f6f6a]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#2f6f6a] animate-pulse" />
              <span>Telemetry Connected</span>
            </span>
            <span>Support: +91 (022) 2850-LOGI</span>
          </div>
        </footer>
      </div>
    </div>
  );
};
