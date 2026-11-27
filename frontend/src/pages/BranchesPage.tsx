import React, { useState, useEffect } from 'react';
import { 
  GitBranch, 
  Plus, 
  Search, 
  MapPin, 
  Phone, 
  Mail, 
  Trash2, 
  BarChart2, 
  Package, 
  Users, 
  Truck,
  Activity,
  ArrowRight,
  Compass
} from 'lucide-react';
import { branchApi } from '../api';
import { Branch, BranchDashboard } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { MetricCard } from '../design-system/components/MetricCard';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { EmptyState } from '../design-system/components/EmptyState';

export const BranchesPage: React.FC = () => {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const [statsModalOpen, setStatsModalOpen] = useState(false);
  const [selectedStats, setSelectedStats] = useState<BranchDashboard | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);

  const [formData, setFormData] = useState({
    branch_code: '',
    branch_name: '',
    address: '',
    pincode: '',
    city: '',
    state: '',
    country: 'India',
    contact_email: '',
    contact_phone: '',
    latitude: '',
    longitude: '',
    operating_status: 'ACTIVE' as const,
  });

  const loadBranches = async () => {
    setLoading(true);
    try {
      const data = await branchApi.list({ search });
      setBranches(data);
    } catch (err) {
      console.error('Failed to load branches', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBranches();
  }, [search]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await branchApi.create({
        ...formData,
        latitude: formData.latitude ? parseFloat(formData.latitude) : undefined,
        longitude: formData.longitude ? parseFloat(formData.longitude) : undefined,
      });
      setIsModalOpen(false);
      setFormData({
        branch_code: '',
        branch_name: '',
        address: '',
        pincode: '',
        city: '',
        state: '',
        country: 'India',
        contact_email: '',
        contact_phone: '',
        latitude: '',
        longitude: '',
        operating_status: 'ACTIVE',
      });
      loadBranches();
    } catch (err) {
      alert('Error creating branch. Ensure branch code is unique.');
    }
  };

  const handleDeactivate = async (id: number) => {
    if (confirm('Are you sure you want to deactivate this branch?')) {
      try {
        await branchApi.delete(id);
        loadBranches();
      } catch (err: any) {
        alert(err.response?.data?.detail || 'Cannot deactivate branch. Check for active assignments or parcels.');
      }
    }
  };

  const handleViewStats = async (branchId: number) => {
    setStatsLoading(true);
    setStatsModalOpen(true);
    try {
      const data = await branchApi.getDashboard(branchId);
      setSelectedStats(data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to load branch hub metrics');
      setStatsModalOpen(false);
    } finally {
      setStatsLoading(false);
    }
  };

  const activeBranchCount = branches.filter((b) => b.is_active).length;

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title="Branch Hubs & Network Grid"
        subtitle="Manage distribution centers, sorting facilities, and geographical intake depots across operating zones."
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Branch Network' },
        ]}
        actions={
          <button
            type="button"
            onClick={() => setIsModalOpen(true)}
            className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            <Plus className="w-4 h-4" />
            <span>Add Operating Branch</span>
          </button>
        }
      />

      {/* Network Overview Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MetricCard
          title="Total Operating Hubs"
          value={branches.length}
          subtitle="Physical sortation facilities"
          icon={GitBranch}
          color="rust"
        />
        <MetricCard
          title="Active Hub Network"
          value={activeBranchCount}
          subtitle="Operational intake ready"
          icon={Activity}
          color="emerald"
        />
        <MetricCard
          title="Geographic Coverage"
          value={new Set(branches.map((b) => b.city)).size}
          subtitle="Cities with direct hub presence"
          icon={Compass}
          color="blue"
        />
      </div>

      {/* Search Toolbar */}
      <div
        className="rounded-xl border bg-[var(--surface)] border-[var(--border)] p-4 flex flex-col sm:flex-row items-center justify-between gap-3"
        style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
      >
        <div className="relative w-full sm:max-w-md">
          <Search className="w-4 h-4 text-[var(--ink-subtle)] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by branch name, code, or city..."
            className="w-full pl-9 pr-4 py-1.5 bg-[var(--bg)] border border-[var(--border)] rounded-lg text-xs font-mono text-[var(--ink)] placeholder:text-[var(--ink-subtle)] focus:outline-hidden focus:border-[var(--accent)]"
          />
        </div>
        <p className="text-xs font-mono text-[var(--ink-muted)] shrink-0">
          Showing {branches.length} facilities
        </p>
      </div>

      {/* Branch Grid */}
      {loading ? (
        <div className="flex items-center justify-center h-48">
          <div className="w-6 h-6 border-2 border-[var(--accent)] border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : branches.length === 0 ? (
        <EmptyState
          title="No Branch Facilities Found"
          description="No branches matched your search query. Add your first operational branch hub."
          action={{
            label: 'Register First Branch',
            onClick: () => setIsModalOpen(true),
            icon: Plus,
          }}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {branches.map((branch) => (
            <div
              key={branch.id}
              className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-5 flex flex-col justify-between transition-all hover:-translate-y-0.5 text-left"
              style={{ boxShadow: 'var(--shadow-editorial)' }}
            >
              <div>
                {/* Header */}
                <div className="flex items-start justify-between gap-2 pb-3 border-b border-[var(--border)]/80">
                  <div>
                    <span className="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-muted)] uppercase">
                      {branch.branch_code}
                    </span>
                    <h3 className="text-base font-bold font-mono tracking-tight text-[var(--ink)] mt-1.5">
                      {branch.branch_name}
                    </h3>
                  </div>

                  <StatusBadge
                    status={branch.is_active ? 'AVAILABLE' : 'RETIRED'}
                    size="sm"
                  />
                </div>

                {/* Details */}
                <div className="mt-4 space-y-2 text-xs font-mono text-[var(--ink-muted)]">
                  <div className="flex items-start gap-2">
                    <MapPin className="w-3.5 h-3.5 text-[var(--accent)] shrink-0 mt-0.5" />
                    <span className="text-[var(--ink)] leading-snug">
                      {branch.address}, {branch.city}, {branch.pincode}
                    </span>
                  </div>
                  {branch.contact_phone && (
                    <div className="flex items-center gap-2">
                      <Phone className="w-3.5 h-3.5 text-[var(--ink-subtle)] shrink-0" />
                      <span>{branch.contact_phone}</span>
                    </div>
                  )}
                  {branch.contact_email && (
                    <div className="flex items-center gap-2">
                      <Mail className="w-3.5 h-3.5 text-[var(--ink-subtle)] shrink-0" />
                      <span className="truncate">{branch.contact_email}</span>
                    </div>
                  )}
                  {branch.latitude && branch.longitude && (
                    <div className="p-2 rounded-lg bg-[var(--bg)] border border-[var(--border)]/60 text-[10px] flex items-center justify-between">
                      <span className="text-[var(--ink-subtle)]">GPS Coordinates:</span>
                      <span className="font-bold text-[var(--ink)]">
                        {branch.latitude.toFixed(4)}, {branch.longitude.toFixed(4)}
                      </span>
                    </div>
                  )}
                </div>
              </div>

              {/* Actions Footer */}
              <div className="mt-5 pt-3.5 border-t border-[var(--border)]/80 flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => handleViewStats(branch.id)}
                  className="px-3 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] hover:bg-[var(--surface-2)] text-xs font-mono font-semibold text-[var(--ink)] flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  <BarChart2 className="w-3.5 h-3.5 text-[var(--accent)]" />
                  <span>Telemetry</span>
                </button>

                <button
                  type="button"
                  onClick={() => handleDeactivate(branch.id)}
                  className="p-1.5 rounded-lg text-[var(--accent)] hover:bg-[#F9ECEB] transition-colors"
                  title="Deactivate Branch"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Modal: Create Branch */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Register New Operating Branch"
      >
        <form onSubmit={handleSubmit} className="space-y-4 text-xs font-mono">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">
                Branch Code *
              </label>
              <input
                type="text"
                required
                placeholder="e.g. BLR-HUB"
                value={formData.branch_code}
                onChange={(e) => setFormData({ ...formData, branch_code: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)] uppercase"
              />
            </div>
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">
                Branch Name *
              </label>
              <input
                type="text"
                required
                placeholder="e.g. Bangalore Central Hub"
                value={formData.branch_name}
                onChange={(e) => setFormData({ ...formData, branch_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">
              Address *
            </label>
            <textarea
              required
              rows={2}
              value={formData.address}
              onChange={(e) => setFormData({ ...formData, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
            />
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">City *</label>
              <input
                type="text"
                required
                value={formData.city}
                onChange={(e) => setFormData({ ...formData, city: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">State *</label>
              <input
                type="text"
                required
                value={formData.state}
                onChange={(e) => setFormData({ ...formData, state: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">Pincode *</label>
              <input
                type="text"
                required
                value={formData.pincode}
                onChange={(e) => setFormData({ ...formData, pincode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">Latitude</label>
              <input
                type="number"
                step="any"
                placeholder="12.9716"
                value={formData.latitude}
                onChange={(e) => setFormData({ ...formData, latitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
            <div>
              <label className="block text-[var(--ink-muted)] uppercase font-semibold mb-1">Longitude</label>
              <input
                type="number"
                step="any"
                placeholder="77.5946"
                value={formData.longitude}
                onChange={(e) => setFormData({ ...formData, longitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-[var(--ink)]"
              />
            </div>
          </div>

          <div className="pt-4 border-t border-[var(--border)] flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-[var(--border)] text-[var(--ink-muted)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[#B76E43] hover:bg-[#9E5B33] text-white font-semibold"
            >
              Save Branch
            </button>
          </div>
        </form>
      </Modal>

      {/* Modal: Branch Telemetry Dashboard */}
      <Modal
        isOpen={statsModalOpen}
        onClose={() => setStatsModalOpen(false)}
        title="Branch Hub Live Telemetry"
      >
        {statsLoading ? (
          <div className="flex items-center justify-center h-40">
            <div className="w-6 h-6 border-2 border-[var(--accent)] border-t-transparent rounded-full animate-spin"></div>
          </div>
        ) : selectedStats ? (
          (() => {
            const currentBranch = branches.find((b) => b.id === selectedStats.branch_id);
            return (
              <div className="space-y-6 text-xs font-mono">
                <div className="p-4 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                  <span className="font-bold text-sm text-[var(--ink)]">
                    {selectedStats.branch_name} ({selectedStats.branch_code})
                  </span>
                  <p className="text-[var(--ink-muted)] mt-0.5">
                    {currentBranch ? `${currentBranch.city}, ${currentBranch.state}` : 'Active Operating Depot'}
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)] text-center">
                    <Users className="w-4 h-4 mx-auto text-[var(--accent)] mb-1" />
                    <p className="text-[10px] uppercase text-[var(--ink-muted)]">Assigned Personnel</p>
                    <p className="text-lg font-bold text-[var(--ink)]">{selectedStats.assigned_employees}</p>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)] text-center">
                    <Truck className="w-4 h-4 mx-auto text-[var(--status-info)] mb-1" />
                    <p className="text-[10px] uppercase text-[var(--ink-muted)]">Assigned Vehicles</p>
                    <p className="text-lg font-bold text-[var(--ink)]">{selectedStats.assigned_vehicles}</p>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)] text-center">
                    <Package className="w-4 h-4 mx-auto text-[var(--accent-2)] mb-1" />
                    <p className="text-[10px] uppercase text-[var(--ink-muted)]">Active Parcels</p>
                    <p className="text-lg font-bold text-[var(--ink)]">{selectedStats.total_active_parcels}</p>
                  </div>
                </div>

                {/* Inbound vs Outbound */}
                <div className="grid grid-cols-2 gap-3">
                  <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                    <p className="text-[10px] uppercase text-[var(--ink-muted)]">Origin Parcels</p>
                    <p className="text-base font-bold text-[var(--ink)] mt-0.5">{selectedStats.active_parcels_origin}</p>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                    <p className="text-[10px] uppercase text-[var(--ink-muted)]">Destination Inbound</p>
                    <p className="text-base font-bold text-[var(--ink)] mt-0.5">{selectedStats.active_parcels_dest}</p>
                  </div>
                </div>
              </div>
            );
          })()
        ) : (
          <p className="text-xs text-[var(--ink-muted)] text-center py-6">Telemetry unavailable.</p>
        )}
      </Modal>
    </div>
  );
};
