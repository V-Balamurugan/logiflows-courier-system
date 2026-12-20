import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Clock,
  IndianRupee,
  Package,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Truck,
  Users,
  Warehouse,
} from 'lucide-react';
import { controlTowerApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const ControlTowerPage: React.FC = () => {
  const { selectedBranchId, contextVersion } = useCompany();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const br = selectedBranchId !== 'ALL' ? Number(selectedBranchId) : undefined;
      const res = await controlTowerApi.getSummary(br);
      setData(res);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load Logistics Control Tower summary.');
    } finally {
      setLoading(false);
    }
  }, [selectedBranchId]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary, contextVersion]);

  const ships = data?.shipments || {};
  const ops = data?.operations || {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="Logistics Control Tower"
        subtitle="Unified operational visibility across pickups, warehouse inventory, linehaul manifests, NDRs, returns, incidents, SLA breaches, and fleet health."
        actions={
          <button
            type="button"
            onClick={() => loadSummary()}
            className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh Tower
          </button>
        }
      />

      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[
          { label: 'Total Shipments', val: ships.total ?? 0, icon: Package, tone: 'text-[#1558C9]' },
          { label: 'Pending Pickups', val: ships.pending_pickups ?? 0, icon: Clock, tone: 'text-amber-600' },
          { label: 'In Transit Linehaul', val: ships.in_transit ?? 0, icon: Truck, tone: 'text-blue-600' },
          { label: 'Failed Deliveries (NDR)', val: ships.failed_deliveries ?? 0, icon: AlertTriangle, tone: 'text-rose-600' },
          { label: 'Active Hub Inventory', val: ops.hub_inventory_active ?? 0, icon: Warehouse, tone: 'text-slate-900' },
          { label: 'Open Returns & RTO', val: ops.open_returns ?? 0, icon: RotateCcw, tone: 'text-indigo-600' },
          { label: 'Open SLA Breaches', val: ops.open_sla_breaches ?? 0, icon: ShieldAlert, tone: 'text-rose-600' },
          { label: 'Pending COD (INR)', val: `₹${ops.pending_cod_inr ?? 0}`, icon: IndianRupee, tone: 'text-emerald-700' },
        ].map((card) => (
          <div key={card.label} className="bg-white border border-slate-200 rounded-2xl p-4">
            <div className="flex items-center justify-between text-xs text-slate-500 font-medium">
              <span>{card.label}</span>
              <card.icon className={`w-4 h-4 ${card.tone}`} />
            </div>
            <p className="text-2xl font-bold text-slate-900 mt-2">{card.val}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Users className="w-4 h-4 text-[#1558C9]" />
            Field Workforce, Fleet &amp; Worker Status
          </h2>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <p className="text-slate-500">Available / Online Agents</p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">
                {ops.available_agents ?? 0} / {ops.online_agents ?? 0}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <p className="text-slate-500">Available / Maintenance Vehicles</p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">
                {ops.available_vehicles ?? 0} / {ops.maintenance_vehicles ?? 0}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <p className="text-slate-500">Active Linehaul Manifests</p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">{ops.active_manifests ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <p className="text-slate-500">Failed Background Jobs</p>
              <p className="text-lg font-bold text-rose-700 mt-0.5">{ops.failed_background_jobs ?? 0}</p>
            </div>
          </div>
        </div>

        <div className="bg-[#030407] text-white rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-bold flex items-center gap-2 text-[#D4FF24]">
            <Activity className="w-4 h-4" />
            Direct Operational Workspaces
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
            {[
              { label: 'Warehouse Bins & Reconciliation', to: '/warehouse' },
              { label: 'NDR Queue & Reverse Returns', to: '/returns-ndr' },
              { label: 'Incidents, Claims & Weight Audit', to: '/exceptions' },
              { label: 'Workforce Shifts, Fleet & SLA', to: '/workforce-fleet' },
              { label: 'Agent Operations & Live Map', to: '/driver' },
              { label: 'Customer Support & Feedback', to: '/support' },
            ].map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="flex items-center justify-between px-3 py-2.5 rounded-xl bg-white/10 hover:bg-white/20 text-white font-medium transition-colors"
              >
                <span>{item.label}</span>
                <ArrowRight className="w-3.5 h-3.5 text-[#D4FF24]" />
              </Link>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
