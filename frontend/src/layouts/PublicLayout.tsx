import React from 'react';
import { Outlet, Link } from 'react-router-dom';
import { Truck, Search } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { Footer } from '../components/Footer';

export const PublicLayout: React.FC = () => {
  return (
    <div className="min-h-screen flex flex-col bg-[var(--color-paper)] text-[var(--color-ink)]">
      {/* Light Header */}
      <header className="bg-[var(--color-surface)]/95 backdrop-blur-md border-b border-[var(--color-line)] sticky top-0 z-40 transition-colors shadow-card">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-[var(--color-accent)] flex items-center justify-center text-[var(--color-paper)] shadow-card">
              <Truck className="w-5 h-5" />
            </div>
            <div>
              <span className="font-heading font-semibold text-xl text-[var(--color-ink)] tracking-tight">LogiFlows</span>
              <span className="ml-2 text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] border border-[var(--color-line)]">
                ENTERPRISE
              </span>
            </div>
          </Link>

          <nav className="flex items-center gap-4 sm:gap-6">
            <Link
              to="/tracking"
              className="text-sm font-semibold text-[var(--color-ink-2)] hover:text-[var(--color-accent)] flex items-center gap-1.5 transition-colors min-h-[44px] flex items-center"
            >
              <Search className="w-4 h-4" />
              <span>Track Shipment</span>
            </Link>
            <div className="h-4 w-px bg-[var(--color-line)]" />
            <Link
              to="/login"
              className="text-sm font-semibold text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors min-h-[44px] flex items-center"
            >
              Sign In
            </Link>
            <Link to="/register">
              <Button size="sm">Get Started</Button>
            </Link>
          </nav>
        </div>
      </header>

      {/* Main Body */}
      <main className="flex-1">
        <Outlet />
      </main>

      {/* Rich Logistics Editorial Footer */}
      <Footer />
    </div>
  );
};
