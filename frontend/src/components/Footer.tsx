import React from 'react';
import { Link } from 'react-router-dom';
import {
  Truck,
  ShieldCheck,
  Package,
  GitBranch,
  Compass,
  QrCode,
  MapPin,
  Phone,
  Mail,
  Activity,
  ArrowUpRight,
  Clock,
  Layers,
  CheckCircle2,
  Lock,
} from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-[var(--color-paper-2)] text-[var(--color-ink-2)] border-t border-[var(--color-line)] transition-colors">
      {/* Top Telemetry & Live Status Strip */}
      <div className="border-b border-[var(--color-line)] bg-[var(--color-paper-2)]/60 py-4 px-4 sm:px-6">
        <div className="max-w-7xl mx-auto flex flex-col md:flex-row items-center justify-between gap-4 text-xs font-mono">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#edf5ee] text-[#2f6f6a] border border-[#c4dfc6]">
              <span className="w-2 h-2 rounded-full bg-[#2f6f6a] animate-pulse" />
              <span>ALL HUB SYSTEMS OPERATIONAL</span>
            </span>
            <span className="hidden sm:inline text-[var(--color-line-strong)]">|</span>
            <span className="text-[var(--color-ink-2)] flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5 text-[var(--color-accent)]" />
              <span>Real-Time Telemetry: Mumbai (BOM) · Delhi (DEL) · Bangalore (BLR) Active</span>
            </span>
          </div>

          <div className="flex items-center gap-4 text-[11px]">
            <Link
              to="/tracking"
              className="text-[var(--color-accent)] hover:text-[var(--color-accent-600)] font-semibold flex items-center gap-1 hover:underline min-h-[36px]"
            >
              <Compass className="w-3.5 h-3.5" />
              <span>Consignment Live Tracker</span>
              <ArrowUpRight className="w-3 h-3" />
            </Link>
          </div>
        </div>
      </div>

      {/* Main Footer Information Grid */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-12 lg:py-16">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-8 lg:gap-10">
          {/* Brand & Overview Column */}
          <div className="sm:col-span-2 lg:col-span-4 space-y-4">
            <Link to="/" className="flex items-center gap-2.5 group w-fit">
              <div className="w-9 h-9 rounded-full bg-[var(--color-accent)] text-[var(--color-paper)] flex items-center justify-center shadow-sm group-hover:scale-105 transition-transform">
                <Truck className="w-5 h-5" />
              </div>
              <div className="flex flex-col">
                <span className="font-heading font-bold text-xl tracking-tight text-[var(--color-ink)] leading-none">
                  LogiFlows
                </span>
                <span className="text-[9px] font-mono font-semibold tracking-wider text-[var(--color-ink-3)] uppercase mt-0.5">
                  Courier Management Platform
                </span>
              </div>
            </Link>

            <p className="text-xs sm:text-sm text-[var(--color-ink-2)] leading-relaxed max-w-sm">
              Enterprise logistics infrastructure combining constraint-aware 2-Opt route optimization,
              cryptographic SHA-256 custody verification, inter-hub linehaul consolidation, and real-time dispatch telemetry.
            </p>

            <div className="pt-2 space-y-2">
              <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-[10px] bg-[var(--color-surface)] border border-[var(--color-line)] text-xs text-[var(--color-ink)] shadow-card">
                <ShieldCheck className="w-4 h-4 text-[#2f6f6a] shrink-0" />
                <span className="font-mono text-[11px] font-medium">ISO 9001:2015 & SOC2 Type II Certified</span>
              </div>
              <p className="text-[11px] text-[var(--color-ink-3)] font-mono">
                Cryptographically audited custody chains with SHA-256 tamper detection.
              </p>
            </div>
          </div>

          {/* Solutions & Workbenches */}
          <div className="lg:col-span-3 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)] flex items-center gap-1.5">
              <Package className="w-3.5 h-3.5 text-[var(--color-accent)]" />
              <span>Logistics Solutions</span>
            </h4>
            <ul className="space-y-2 text-xs">
              <li>
                <Link
                  to="/tracking"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>Public Consignment Tracking</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">Live SSE</span>
                </Link>
              </li>
              <li>
                <Link
                  to="/routes"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>Dynamic Route Optimizer</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">2-Opt TSP</span>
                </Link>
              </li>
              <li>
                <Link
                  to="/book-parcel"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>Consignment Booking</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">Tariff Engine</span>
                </Link>
              </li>
              <li>
                <Link
                  to="/linehaul"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>Linehaul Transfers & Bags</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">Corridor</span>
                </Link>
              </li>
              <li>
                <Link
                  to="/qr-scanner"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>QR Custody Scanner Portal</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">6-Stage</span>
                </Link>
              </li>
              <li>
                <Link
                  to="/vehicles"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors flex items-center justify-between group py-1"
                >
                  <span>Fleet & Vehicle Telemetry</span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-3)] group-hover:text-[var(--color-accent)]">Payload</span>
                </Link>
              </li>
            </ul>
          </div>

          {/* Operations & Network */}
          <div className="lg:col-span-2 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)] flex items-center gap-1.5">
              <GitBranch className="w-3.5 h-3.5 text-[var(--color-accent)]" />
              <span>Operations Hub</span>
            </h4>
            <ul className="space-y-2 text-xs">
              <li>
                <Link
                  to="/branches"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors block py-1"
                >
                  Branch Hub Network
                </Link>
              </li>
              <li>
                <Link
                  to="/assignments"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors block py-1"
                >
                  Delivery Assignments
                </Link>
              </li>
              <li>
                <Link
                  to="/employees"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors block py-1"
                >
                  Staff & Courier Roster
                </Link>
              </li>
              <li>
                <Link
                  to="/parcels"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors block py-1"
                >
                  Consignment Ledger
                </Link>
              </li>
              <li>
                <Link
                  to="/reports"
                  className="text-[var(--color-ink-2)] hover:text-[var(--color-accent)] transition-colors block py-1"
                >
                  Performance Analytics
                </Link>
              </li>
              <li>
                <Link
                  to="/login"
                  className="text-[var(--color-accent)] font-semibold hover:underline block py-1"
                >
                  Personnel Sign In →
                </Link>
              </li>
            </ul>
          </div>

          {/* Hub Network & Operations Desk Support */}
          <div className="sm:col-span-2 lg:col-span-3 space-y-3">
            <h4 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--color-ink)] flex items-center gap-1.5">
              <MapPin className="w-3.5 h-3.5 text-[var(--color-accent)]" />
              <span>Operations Desk & Support</span>
            </h4>

            <div className="space-y-2.5 text-xs">
              <div className="p-3 rounded-[12px] bg-[var(--color-surface)] border border-[var(--color-line)] space-y-1.5 shadow-card">
                <span className="text-[10px] font-mono font-bold uppercase text-[var(--color-accent)]">
                  Gateway Sortation Terminal
                </span>
                <p className="text-[var(--color-ink)] font-medium leading-snug">
                  LogiFlows Central Cargo Hub, Unit 4B, Air Cargo Complex, Sahar Road, Andheri East, Mumbai 400069
                </p>
                <p className="text-[11px] text-[var(--color-ink-3)] font-mono">Hub Code: BOM-01 · Zone: West</p>
              </div>

              <div className="space-y-1.5 pt-1">
                <div className="flex items-center gap-2 text-[var(--color-ink-2)]">
                  <Phone className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0" />
                  <span className="font-mono text-xs">+91 (022) 2850-LOGI (5644)</span>
                </div>
                <div className="flex items-center gap-2 text-[var(--color-ink-2)]">
                  <Mail className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0" />
                  <a href="mailto:support@logiflows.com" className="hover:text-[var(--color-accent)] hover:underline font-mono text-xs">
                    support@logiflows.com
                  </a>
                </div>
                <div className="flex items-center gap-2 text-[var(--color-ink-3)] text-[11px]">
                  <Clock className="w-3.5 h-3.5 text-[#2f6f6a] shrink-0" />
                  <span>24/7/365 Continuous Logistics Dispatch Control</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Feature Badges Strip */}
        <div className="mt-12 pt-8 border-t border-[var(--color-line)] grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs font-mono">
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] flex items-center justify-center shrink-0">
              <Lock className="w-3.5 h-3.5" />
            </div>
            <div>
              <p className="font-bold text-[var(--color-ink)]">Zero-PII Sanitization</p>
              <p className="text-[10px] text-[var(--color-ink-3)]">Audit-safe public tracking</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] flex items-center justify-center shrink-0">
              <CheckCircle2 className="w-3.5 h-3.5" />
            </div>
            <div>
              <p className="font-bold text-[var(--color-ink)]">99.98% Handover Uptime</p>
              <p className="text-[10px] text-[var(--color-ink-3)]">High-availability cluster</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] flex items-center justify-center shrink-0">
              <QrCode className="w-3.5 h-3.5" />
            </div>
            <div>
              <p className="font-bold text-[var(--color-ink)]">Digital Custody Chain</p>
              <p className="text-[10px] text-[var(--color-ink-3)]">SHA-256 cryptographic proof</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] flex items-center justify-center shrink-0">
              <Layers className="w-3.5 h-3.5" />
            </div>
            <div>
              <p className="font-bold text-[var(--color-ink)]">Multi-Tenant Isolation</p>
              <p className="text-[10px] text-[var(--color-ink-3)]">Row-level security enforcement</p>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Sub-Footer Bar */}
      <div className="border-t border-[var(--color-line)] bg-[var(--color-paper-2)]/90 py-6 px-4 sm:px-6">
        <div className="max-w-7xl mx-auto flex flex-col md:flex-row items-center justify-between gap-4 text-xs">
          <div className="flex flex-wrap items-center gap-3 text-[var(--color-ink-2)] text-center md:text-left">
            <span className="font-medium">
              &copy; 2026 LogiFlows Courier Systems Inc. All rights reserved.
            </span>
            <span className="hidden sm:inline text-[var(--color-line-strong)]">·</span>
            <span className="text-[11px] font-mono text-[var(--color-ink-3)]">
              Powered by FastAPI 2.x & React 19 Engine
            </span>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-6 text-[11px] font-mono text-[var(--color-ink-3)]">
            <span className="hover:text-[var(--color-ink)] transition-colors cursor-pointer">
              Privacy Policy
            </span>
            <span className="hover:text-[var(--color-ink)] transition-colors cursor-pointer">
              Terms of Carriage
            </span>
            <span className="hover:text-[var(--color-ink)] transition-colors cursor-pointer">
              Security Protocol
            </span>
            <span className="hover:text-[var(--color-ink)] transition-colors cursor-pointer">
              Platform Status
            </span>
          </div>
        </div>
      </div>
    </footer>
  );
};
