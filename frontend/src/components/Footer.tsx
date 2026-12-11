import React from 'react';
import { Link } from 'react-router-dom';
import { Truck, ShieldCheck, Compass, Phone, Mail, MapPin } from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-[var(--color-paper-2)] text-[var(--color-ink-2)] border-t border-[var(--color-line)] transition-colors">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-10 sm:py-12">
        {/* Main Grid: Responsive 1 col (mobile) -> 2 col (tablet) -> 4 col (desktop) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-8 lg:gap-10">
          {/* Brand & Purpose */}
          <div className="sm:col-span-2 lg:col-span-5 space-y-3.5">
            <Link to="/" className="flex items-center gap-2.5 w-fit group">
              <div className="w-8 h-8 rounded-full bg-[var(--color-accent)] text-[var(--color-paper)] flex items-center justify-center shadow-sm group-hover:scale-105 transition-transform">
                <Truck className="w-4 h-4" />
              </div>
              <span className="font-heading font-bold text-lg tracking-tight text-[var(--color-ink)]">
                LogiFlows
              </span>
            </Link>

            <p className="text-xs sm:text-sm text-[var(--color-ink-2)] leading-relaxed max-w-sm">
              Intelligent courier management platform with real-time consignment tracking,
              cryptographic custody audits, and constraint-aware route optimization.
            </p>

            <div className="flex items-center gap-3 pt-1">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono font-bold bg-[#1558C9]/10 text-[#1558C9] border border-[#1558C9]/25">
                <span className="w-1.5 h-1.5 rounded-full bg-[#1558C9] animate-pulse" />
                <span>Virudhunagar District Operations Active</span>
              </span>
              <span className="text-[11px] font-mono text-[var(--color-ink-3)] hidden sm:inline">
                11 Verified Service Locations
              </span>
            </div>
          </div>

          {/* Core Solutions */}
          <div className="lg:col-span-2 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)]">
              Solutions
            </h4>
            <ul className="space-y-2 text-xs">
              <li>
                <Link
                  to="/tracking"
                  className="hover:text-[var(--color-accent)] transition-colors flex items-center gap-1.5 py-1 min-h-[36px]"
                >
                  <Compass className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                  <span>Track Shipment</span>
                </Link>
              </li>
              <li>
                <Link to="/book-parcel" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Book Consignment
                </Link>
              </li>
              <li>
                <Link to="/routes" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Route Optimization
                </Link>
              </li>
              <li>
                <Link to="/qr-scanner" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Custody QR Scanner
                </Link>
              </li>
            </ul>
          </div>

          {/* Operations & Access */}
          <div className="lg:col-span-2 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)]">
              Operations
            </h4>
            <ul className="space-y-2 text-xs">
              <li>
                <Link to="/dashboard" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Operations Desk
                </Link>
              </li>
              <li>
                <Link to="/branches" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Branch Network
                </Link>
              </li>
              <li>
                <Link to="/assignments" className="hover:text-[var(--color-accent)] transition-colors block py-1">
                  Dispatch Board
                </Link>
              </li>
              <li>
                <Link to="/login" className="text-[var(--color-accent)] font-semibold hover:underline block py-1">
                  Sign In →
                </Link>
              </li>
            </ul>
          </div>

          {/* Contact & Support */}
          <div className="sm:col-span-2 lg:col-span-3 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)]">
              Operations Desk
            </h4>
            <div className="space-y-2 text-xs">
              <div className="flex items-start gap-2 text-[var(--color-ink-2)]">
                <MapPin className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0 mt-0.5" />
                <span className="leading-tight">Logiflows courier system, Virudhunagar, Tamil Nadu</span>
              </div>
              <div className="flex items-center gap-2 text-[var(--color-ink-2)]">
                <Phone className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0" />
                <span className="font-mono">+91 9500334590 </span>
              </div>
              <div className="flex items-center gap-2 text-[var(--color-ink-2)]">
                <Mail className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0" />
                <a href="mailto:support@logiflows.example" className="hover:text-[var(--color-accent)] hover:underline font-mono">
                  support@logiflows.example
                </a>
              </div>
            </div>
          </div>
        </div>

        {/* Bottom Bar: Clean, Minimal & Responsible */}
        <div className="mt-8 pt-6 border-t border-[var(--color-line)] flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-[var(--color-ink-3)]">
          <p className="text-center sm:text-left">
            &copy; 2026 LogiFlows Courier Systems Inc. All rights reserved.
          </p>

          <div className="flex items-center gap-2 text-[11px] font-mono text-[var(--color-ink-2)]">
            <ShieldCheck className="w-3.5 h-3.5 text-[#1558C9] shrink-0" />
            <span>QR Chain of Custody &amp; OTP Delivery Verification</span>
          </div>
        </div>
      </div>
    </footer>
  );
};
