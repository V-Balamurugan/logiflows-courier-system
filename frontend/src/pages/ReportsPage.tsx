import React, { useState, useEffect } from 'react';
import { FileSpreadsheet, Download, Filter, Search, Calendar } from 'lucide-react';
import { analyticsApi, parcelApi, branchApi } from '../api';
import { Parcel, Branch } from '../types';
import { Badge } from '../components/Badge';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { MetricCard } from '../design-system/components/MetricCard';

export const ReportsPage: React.FC = () => {
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [branchFilter, setBranchFilter] = useState('');
  const [loading, setLoading] = useState(true);

  const loadData = async () => {
    setLoading(true);
    try {
      const [pData, bData] = await Promise.all([
        parcelApi.list({
          status: statusFilter || undefined,
          branch_id: branchFilter ? parseInt(branchFilter) : undefined,
        }),
        branchApi.list(),
      ]);
      setParcels(pData);
      setBranches(bData);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [statusFilter, branchFilter]);

  const handleExportCsv = async () => {
    try {
      await analyticsApi.exportCsv({
        status: statusFilter || undefined,
        branch_id: branchFilter ? parseInt(branchFilter) : undefined,
      });
    } catch (err) {
      alert('Error exporting CSV');
    }
  };

  const totalRevenue = parcels.reduce((sum, p) => sum + p.total_charge, 0);
  const totalWeight = parcels.reduce((sum, p) => sum + p.weight_kg, 0);

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Reports & Operational Analytics"
        badge="AUDIT EXPORT"
        subtitle="Generate audit logs, review branch billing metrics, and download CSV spreadsheets."
        actions={
          <button
            onClick={handleExportCsv}
            className="px-4 py-2.5 rounded-xl bg-[#B76E43] hover:bg-[#A35D35] text-white font-bold text-xs shadow-[1.5px_2px_0_#7C3E1D] flex items-center gap-2 transition-transform active:translate-y-0.5"
          >
            <Download className="w-4 h-4" />
            <span>Export Filtered CSV</span>
          </button>
        }
      />

      {/* Summary KPI Pills */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MetricCard
          label="Filtered Volume"
          value={`${parcels.length} Consignments`}
          subtext="Matching current filters"
        />
        <MetricCard
          label="Total Revenue Generated"
          value={`₹${totalRevenue.toFixed(2)}`}
          subtext="Gross freight invoicing"
          accent="primary"
        />
        <MetricCard
          label="Total Freight Tonnage"
          value={`${totalWeight.toFixed(1)} kg`}
          subtext="Aggregate chargeable mass"
          accent="emerald"
        />
      </div>

      {/* Filter toolbar */}
      <div className="flex flex-col sm:flex-row gap-4 bg-[var(--surface)] p-4 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
        <div className="flex items-center gap-2 sm:w-64">
          <Filter className="w-4 h-4 text-[var(--ink-muted)]" />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full px-3 py-2 bg-[var(--bg)]/50 border border-[var(--border)] rounded-xl text-xs font-mono text-[var(--ink)]"
          >
            <option value="">All Delivery Statuses</option>
            <option value="BOOKED">Booked</option>
            <option value="PICKED_UP">Picked Up</option>
            <option value="AT_ORIGIN_BRANCH">At Origin Branch</option>
            <option value="IN_TRANSIT">In Transit</option>
            <option value="AT_DESTINATION_BRANCH">At Destination Hub</option>
            <option value="OUT_FOR_DELIVERY">Out for Delivery</option>
            <option value="DELIVERED">Delivered</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        </div>

        <div className="flex items-center gap-2 sm:w-64">
          <select
            value={branchFilter}
            onChange={(e) => setBranchFilter(e.target.value)}
            className="w-full px-3 py-2 bg-[var(--bg)]/50 border border-[var(--border)] rounded-xl text-xs font-mono text-[var(--ink)]"
          >
            <option value="">All Branch Hubs</option>
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.branch_name} ({b.branch_code})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Table */}
      <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] uppercase font-mono font-bold tracking-wider">
                <th className="py-3.5 px-6">Tracking #</th>
                <th className="py-3.5 px-4">Booking Date</th>
                <th className="py-3.5 px-4">Sender City</th>
                <th className="py-3.5 px-4">Destination City</th>
                <th className="py-3.5 px-4">Service</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-6 text-right">Revenue (INR)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DDD3C5]/50 font-medium">
              {parcels.map((p) => (
                <tr key={p.id} className="hover:bg-[var(--bg)]/40 transition-colors">
                  <td className="py-3.5 px-6 font-mono font-bold text-[var(--ink)]">{p.tracking_number}</td>
                  <td className="py-3.5 px-4 text-stone-500 font-mono">{p.booking_date.slice(0, 10)}</td>
                  <td className="py-3.5 px-4 text-[var(--ink)]">{p.sender_city}</td>
                  <td className="py-3.5 px-4 text-[var(--ink)]">{p.receiver_city}</td>
                  <td className="py-3.5 px-4 text-stone-600 font-mono">{p.service_type}</td>
                  <td className="py-3.5 px-4">
                    <Badge status={p.delivery_status} />
                  </td>
                  <td className="py-3.5 px-6 text-right font-mono font-bold text-[var(--accent)]">₹{p.total_charge}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

