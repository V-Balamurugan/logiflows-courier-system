import React, { useState } from 'react';
import { Outlet, Link } from 'react-router-dom';
import { Truck, Search, Menu, X } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { Footer } from '../components/Footer';

export const PublicLayout: React.FC = () => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <div className="min-h-screen flex flex-col bg-[var(--color-paper)] text-[var(--color-ink)]">
      {/* Light Header */}
      <header className="bg-[var(--color-surface)]/95 backdrop-blur-md border-b border-[var(--color-line)] sticky top-0 z-40 transition-colors shadow-card">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-[var(--color-accent)] flex items-center justify-center text-[var(--color-paper)] shadow-card shrink-0">
              <Truck className="w-4 h-4" />
            </div>
            <div className="flex items-center">
              <span className="font-heading font-semibold text-lg sm:text-xl text-[var(--color-ink)] tracking-tight">LogiFlows</span>
              <span className="ml-2 hidden sm:inline-block text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] border border-[var(--color-line)]">
                COURIER
              </span>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav className="hidden md:flex items-center gap-6">
            <Link
              to="/tracking"
              className="text-xs font-mono font-semibold text-[var(--color-ink-2)] hover:text-[var(--color-accent)] flex items-center gap-1.5 transition-colors min-h-[44px]"
            >
              <Search className="w-3.5 h-3.5 text-[var(--color-accent)]" />
              <span>Track Shipment</span>
            </Link>
            <div className="h-4 w-px bg-[var(--color-line)]" />
            <Link
              to="/login"
              className="text-xs font-mono font-semibold text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors min-h-[44px] flex items-center"
            >
              Sign In
            </Link>
            <Link to="/register">
              <Button size="sm">Get Started</Button>
            </Link>
          </nav>

          {/* Mobile Navigation Controls */}
          <div className="flex items-center gap-2 md:hidden">
            <Link
              to="/tracking"
              className="p-2 rounded-full border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] min-h-[44px] min-w-[44px] flex items-center justify-center cursor-pointer"
              aria-label="Track Shipment"
            >
              <Search className="w-4 h-4 text-[var(--color-accent)]" />
            </Link>
            <button
              type="button"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              className="p-2 rounded-full border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] min-h-[44px] min-w-[44px] flex items-center justify-center cursor-pointer transition-colors"
              aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Dropdown Menu */}
        {mobileMenuOpen && (
          <div className="md:hidden border-t border-[var(--color-line)] bg-[var(--color-surface)] px-4 py-4 space-y-3 shadow-pop animate-in fade-in slide-in-from-top-2 duration-150">
            <Link
              to="/tracking"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-2.5 p-2.5 rounded-[10px] text-xs font-mono font-semibold text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] min-h-[44px]"
            >
              <Search className="w-4 h-4 text-[var(--color-accent)]" />
              <span>Track Shipment</span>
            </Link>
            <Link
              to="/login"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-2.5 p-2.5 rounded-[10px] text-xs font-mono font-semibold text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] min-h-[44px]"
            >
              <span>Sign In to Hub</span>
            </Link>
            <div className="pt-2 border-t border-[var(--color-line)]">
              <Link to="/register" onClick={() => setMobileMenuOpen(false)} className="block">
                <Button size="sm" className="w-full">Get Started</Button>
              </Link>
            </div>
          </div>
        )}
      </header>

      {/* Main Body */}
      <main className="flex-1">
        <Outlet />
      </main>

      {/* Clean Logistics Editorial Footer */}
      <Footer />
    </div>
  );
};
