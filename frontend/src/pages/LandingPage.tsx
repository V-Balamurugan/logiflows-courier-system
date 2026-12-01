import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Calculator, ArrowRight, CheckCircle2 } from 'lucide-react';
import { parcelApi } from '../api';
import { IsometricHeroScene, IsometricNodeIcon } from '../design-system/components/IsometricIllustrations';
import { StepDiagram } from '../design-system/diagrams/StepDiagram';

export const LandingPage: React.FC = () => {
  const [trackingNumber, setTrackingNumber] = useState('');
  const [quoteWeight, setQuoteWeight] = useState('2.0');
  const [quoteLength, setQuoteLength] = useState('20');
  const [quoteWidth, setQuoteWidth] = useState('15');
  const [quoteHeight, setQuoteHeight] = useState('10');
  const [quoteService, setQuoteService] = useState('STANDARD');
  const [quoteResult, setQuoteResult] = useState<any>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);

  const navigate = useNavigate();

  const handleTrackSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (trackingNumber.trim()) {
      navigate(`/tracking?number=${encodeURIComponent(trackingNumber.trim())}`);
    }
  };

  const handleCalculateQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    setQuoteLoading(true);
    try {
      const data = await parcelApi.quote({
        weight_kg: parseFloat(quoteWeight) || 1.0,
        length_cm: parseFloat(quoteLength) || 10.0,
        width_cm: parseFloat(quoteWidth) || 10.0,
        height_cm: parseFloat(quoteHeight) || 10.0,
        service_type: quoteService,
      });
      setQuoteResult(data);
    } catch (err) {
      console.error(err);
    } finally {
      setQuoteLoading(false);
    }
  };

  return (
    <div className="space-y-20 pb-20">
      {/* Hero Section: Warm Paper + Isometric Scene */}
      <section className="relative overflow-hidden pt-8 pb-16 lg:pt-14 bg-[var(--bg)] border-b border-[var(--border)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6">
          <div className="text-center max-w-3xl mx-auto space-y-6">
            <span className="tag-pill">
              <span className="w-2 h-2 rounded-full bg-[var(--accent)] animate-pulse" />
              INTELLIGENT COURIER OPERATIONS & ROUTE ENGINE
            </span>

            <h1 className="text-fluid-h1 font-heading font-semibold text-[var(--ink)] tracking-tight">
              Smarter Logistics, <br />
              <span className="text-[var(--accent)]">
                Faster Deliveries.
              </span>
            </h1>

            <p className="text-base sm:text-lg text-[var(--ink-muted)] leading-relaxed mx-auto max-w-2xl">
              LogiFlows empowers courier networks, regional branch hubs, and delivery agents with automated 2-opt route optimization, multi-branch linehaul tracking, and tamper-evident QR custody transfers.
            </p>

            {/* Quick Track Input Bar */}
            <div className="pt-2 max-w-2xl mx-auto">
              <form
                onSubmit={handleTrackSubmit}
                className="flex items-center p-2 rounded-full bg-[var(--surface)] border border-[var(--border)] shadow-[var(--shadow)] focus-within:border-[var(--accent)] focus-within:ring-2 focus-within:ring-[var(--accent)] transition-all"
              >
                <div className="pl-3.5 text-[var(--ink-muted)]">
                  <Search className="w-5 h-5" />
                </div>
                <input
                  type="text"
                  value={trackingNumber}
                  onChange={(e) => setTrackingNumber(e.target.value)}
                  placeholder="Enter Tracking Number (e.g. LF-2026-948102)"
                  className="w-full px-3 py-3 text-sm sm:text-base bg-transparent border-none focus:outline-none text-[var(--ink)] font-mono font-medium placeholder:text-[var(--ink-subtle)]"
                />
                <button
                  type="submit"
                  className="btn-pill btn-pill-primary shrink-0"
                >
                  Track Shipment
                </button>
              </form>
            </div>
          </div>

          {/* Isometric Hero SVG Illustration */}
          <div className="mt-10 pt-4">
            <IsometricHeroScene />
          </div>
        </div>
      </section>

      {/* Interactive Step-Through State Machine Section */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="text-center max-w-2xl mx-auto mb-8">
          <span className="tag-pill mb-2">
            HOW IT WORKS
          </span>
          <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)]">
            Step-by-Step Logistics State Machine
          </h2>
          <p className="text-sm text-[var(--ink-muted)] mt-2">
            Use the controls or arrow keys to step through each phase of parcel booking, sorting, linehaul corridor transit, and last-mile delivery.
          </p>
        </div>

        <StepDiagram />
      </section>

      {/* Instant Shipping Rate Calculator & Feature Grid */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
          {/* Rate Calculator */}
          <div className="lg:col-span-5 card-warm">
            <div className="flex items-center gap-3 mb-6 pb-4 border-b border-[var(--border)]">
              <div className="p-3 rounded-full bg-[var(--accent-subtle)] text-[var(--accent)] border border-[var(--border)]">
                <Calculator className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-xl font-heading font-semibold text-[var(--ink)]">Live Rate Calculator</h3>
                <p className="text-xs text-[var(--ink-muted)]">Calculate charges by weight and volumetric dimensions</p>
              </div>
            </div>

            <form onSubmit={handleCalculateQuote} className="space-y-4">
              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1.5">
                  Weight (kg)
                </label>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  value={quoteWeight}
                  onChange={(e) => setQuoteWeight(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)] focus:ring-2 focus:ring-[var(--accent)]"
                />
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Length (cm)</label>
                  <input
                    type="number"
                    value={quoteLength}
                    onChange={(e) => setQuoteLength(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Width (cm)</label>
                  <input
                    type="number"
                    value={quoteWidth}
                    onChange={(e) => setQuoteWidth(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Height (cm)</label>
                  <input
                    type="number"
                    value={quoteHeight}
                    onChange={(e) => setQuoteHeight(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1.5">
                  Service Tier
                </label>
                <select
                  value={quoteService}
                  onChange={(e) => setQuoteService(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                >
                  <option value="STANDARD">Standard Delivery (3-5 Days)</option>
                  <option value="EXPRESS">Express Priority (2 Days)</option>
                  <option value="OVERNIGHT">Overnight Cargo (1 Day)</option>
                  <option value="SAME_DAY">Same Day Courier (Immediate)</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={quoteLoading}
                className="w-full btn-pill btn-pill-primary mt-2"
              >
                {quoteLoading ? 'Calculating...' : 'Calculate Estimate'}
              </button>
            </form>

            {quoteResult && (
              <div className="mt-6 p-4 rounded-[10px] bg-[var(--surface-2)]/80 border border-[var(--border)] space-y-2 text-sm">
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>Chargeable Weight:</span>
                  <span className="font-semibold text-[var(--ink)]">{quoteResult.chargeable_weight_kg} kg</span>
                </div>
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>Base & Distance Rate:</span>
                  <span>₹{quoteResult.base_charge + quoteResult.weight_charge}</span>
                </div>
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>GST (18%):</span>
                  <span>₹{quoteResult.tax_amount}</span>
                </div>
                <div className="pt-2 border-t border-[var(--border)] flex justify-between items-center text-[var(--ink)] font-bold text-base">
                  <span>Total Estimated Charge:</span>
                  <span className="text-xl font-heading font-semibold text-[var(--accent)]">₹{quoteResult.total_charge}</span>
                </div>
                <p className="text-[11px] text-[var(--ink-subtle)] text-center pt-1 font-mono">
                  Estimated transit window: {quoteResult.estimated_delivery_days} business days
                </p>
              </div>
            )}
          </div>

          {/* Platform Capabilities */}
          <div className="lg:col-span-7 space-y-6">
            <div>
              <span className="tag-pill mb-2">
                CORE CAPABILITIES
              </span>
              <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)] tracking-tight">
                Logistics Architecture Built for End-to-End Reliability
              </h2>
              <p className="text-[var(--ink-muted)] mt-2">
                Designed to handle complex multi-branch routing, last-mile deliveries, and physical chain-of-custody validation.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="hub" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Branch Geolocation Hubs</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Map-integrated physical hubs tracking inward/outward freight flow with coordinate-accurate spatial visualization.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="lock" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">QR Chain-of-Custody</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Every handoff is verified with secure QR scans, recording agent timestamp, branch coordinates, and state validation.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="truck" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Fleet & Vehicle Dispatch</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Manage trucks, vans, and bikes with payload capacity checks, driver assignments, and maintenance logs.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="route" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Route Optimization</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Constraint-aware TSP algorithms sequencing deliveries to minimize transit hours and vehicle fuel burn.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Role Demonstration Quick Access Card */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="card-warm bg-[var(--surface-2)]/60 border border-[var(--border)] p-8 sm:p-10 space-y-6">
          <div className="max-w-2xl">
            <h3 className="text-2xl font-heading font-semibold text-[var(--ink)]">Try LogiFlows Across Any Role</h3>
            <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1.5 leading-relaxed">
              LogiFlows comes pre-seeded with realistic operational data. Use our 1-click login buttons on the Sign In page to explore the system from any persona:
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 pt-2">
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent)]">System Admin</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Super Admin</p>
              <p className="text-xs text-[var(--ink-muted)]">Global control & orgs</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent)]">HQ Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Org Admin</p>
              <p className="text-xs text-[var(--ink-muted)]">Branches & employees</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent-2)]">Hub Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Branch Manager</p>
              <p className="text-xs text-[var(--ink-muted)]">Dispatches & local hub</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent-2)]">Field Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Delivery Agent</p>
              <p className="text-xs text-[var(--ink-muted)]">QR scans & deliveries</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--ink-muted)]">Customer</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Retail User</p>
              <p className="text-xs text-[var(--ink-muted)]">Bookings & tracking</p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};
