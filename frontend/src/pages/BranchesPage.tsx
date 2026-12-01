import React, { useCallback, useEffect, useState } from 'react';
import {
  Building2,
  GitBranch,
  Mail,
  MapPin,
  Package,
  Phone,
  Plus,
  Search,
  Trash2,
  Truck,
  Users,
  Warehouse,
} from 'lucide-react';
import { branchApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { Branch, BranchDetailResponse } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';

type BranchDetailTab = 'overview' | 'employees' | 'vehicles' | 'shipments' | 'hub';

export const BranchesPage: React.FC = () => {
  const { user } = useAuth();
  const { contextVersion, activeCompany } = useCompany();
  const canManage = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const [branches, setBranches] = useState<Branch[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailData, setDetailData] = useState<BranchDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<BranchDetailTab>('overview');

  const [formData, setFormData] = useState({
    branch_code: '',
    branch_name: '',
    parent_hub_id: '',
    address: '',
    pincode: '',
    city: '',
    district: '',
    state: 'Tamil Nadu',
    country: 'India',
    contact_email: '',
    contact_phone: '',
    latitude: '',
    longitude: '',
    operating_status: 'ACTIVE' as const,
  });

  const loadBranches = useCallback(async () => {
    setLoading(true);
    setBranches([]);
    try {
      const data = await branchApi.list({ search: search || undefined });
      setBranches(data);
    } catch (err) {
      console.error('Failed to load branches', err);
    } finally {
      setLoading(false);
    }
  }, [search, contextVersion]);

  useEffect(() => {
    loadBranches();
  }, [loadBranches]);

  const hubs = branches.filter((b) => b.is_hub);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    try {
      await branchApi.create({
        branch_code: formData.branch_code,
        branch_name: formData.branch_name,
        is_hub: false,
        parent_hub_id: formData.parent_hub_id ? Number(formData.parent_hub_id) : undefined,
        address: formData.address,
        pincode: formData.pincode,
        city: formData.city,
        district: formData.district || undefined,
        state: formData.state,
        country: formData.country,
        contact_email: formData.contact_email,
        contact_phone: formData.contact_phone,
        latitude: formData.latitude ? parseFloat(formData.latitude) : undefined,
        longitude: formData.longitude ? parseFloat(formData.longitude) : undefined,
        operating_status: formData.operating_status,
      });
      setIsModalOpen(false);
      setFormData({
        branch_code: '',
        branch_name: '',
        parent_hub_id: '',
        address: '',
        pincode: '',
        city: '',
        district: '',
        state: 'Tamil Nadu',
        country: 'India',
        contact_email: '',
        contact_phone: '',
        latitude: '',
        longitude: '',
        operating_status: 'ACTIVE',
      });
      loadBranches();
    } catch (err: any) {
      setFormError(err.response?.data?.detail || 'Failed to create branch. Ensure unique code & valid Tamil Nadu coordinates.');
    }
  };

  const handleDeactivate = async (id: number) => {
    if (!confirm('Deactivate this branch facility?')) return;
    try {
      await branchApi.delete(id);
      loadBranches();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Cannot deactivate branch while active shipments or routes exist.');
    }
  };

  const handleOpenDetails = async (branchId: number) => {
    setDetailOpen(true);
    setDetailLoading(true);
    setActiveTab('overview');
    setDetailData(null);
    try {
      const det = await branchApi.getDetails(branchId);
      setDetailData(det);
    } catch {
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-5 lf-panel-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Branches</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {activeCompany ? `${activeCompany.name} · ` : ''}Authorized operational branches, regional hub links, and facility metrics.
          </p>
        </div>

        {canManage && (
          <button
            type="button"
            onClick={() => {
              setFormError(null);
              setIsModalOpen(true);
            }}
            className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs inline-flex items-center gap-1.5 shadow-xs self-start sm:self-auto cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Add Branch</span>
          </button>
        )}
      </div>

      {/* Search */}
      <div className="rounded-xl border border-slate-200 bg-white p-3.5">
        <div className="relative max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search branch name, code, city, or district..."
            className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-900 focus:outline-none focus:bg-white focus:border-blue-500"
          />
        </div>
      </div>

      {/* Facility Cards */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-44 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : branches.length === 0 ? (
        <EmptyState
          title="No Branches Registered"
          description="No branches match the selected company context or search filter."
          icon={GitBranch}
          action={
            canManage
              ? {
                  label: 'Add Branch',
                  onClick: () => setIsModalOpen(true),
                  icon: Plus,
                }
              : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {branches.map((branch) => (
            <div
              key={branch.id}
              className="rounded-xl border border-slate-200 bg-white p-5 flex flex-col justify-between transition-shadow hover:shadow-sm"
            >
              <div>
                <div className="flex items-start justify-between gap-2 pb-3 border-b border-slate-100">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-sm font-semibold text-slate-900 truncate">{branch.branch_name}</span>
                      {branch.is_hub && (
                        <span className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-semibold">
                          HUB
                        </span>
                      )}
                      {branch.is_demo && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                          DEMO
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] font-mono text-slate-500 mt-0.5">
                      {branch.branch_code} · {branch.city}
                      {branch.district ? ` (${branch.district})` : ''}
                    </p>
                  </div>
                  <StatusBadge status={branch.operating_status} size="sm" />
                </div>

                <div className="mt-3 space-y-1.5 text-xs text-slate-600">
                  <div className="flex items-start gap-2">
                    <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0 mt-0.5" />
                    <span className="line-clamp-2">
                      {branch.address}, {branch.state} - {branch.pincode}
                    </span>
                  </div>
                  {branch.parent_hub_name && (
                    <div className="flex items-center gap-2 text-blue-700">
                      <Warehouse className="w-3.5 h-3.5 shrink-0" />
                      <span className="truncate">Hub: {branch.parent_hub_name}</span>
                    </div>
                  )}
                  <div className="flex items-center gap-2">
                    <Phone className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span>{branch.contact_phone}</span>
                  </div>
                </div>

                {/* Live Resource Counters */}
                <div className="grid grid-cols-3 gap-2 mt-3 pt-3 border-t border-slate-100 text-[11px]">
                  <div className="p-2 rounded-lg bg-slate-50">
                    <span className="text-slate-500 block">Staff</span>
                    <span className="font-semibold text-slate-900">{branch.employee_count ?? 0}</span>
                  </div>
                  <div className="p-2 rounded-lg bg-slate-50">
                    <span className="text-slate-500 block">Vehicles</span>
                    <span className="font-semibold text-slate-900">{branch.vehicle_count ?? 0}</span>
                  </div>
                  <div className="p-2 rounded-lg bg-slate-50">
                    <span className="text-slate-500 block">Active</span>
                    <span className="font-semibold text-blue-600">{branch.active_shipment_count ?? 0}</span>
                  </div>
                </div>
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => handleOpenDetails(branch.id)}
                  className="text-xs font-semibold text-blue-600 hover:underline cursor-pointer"
                >
                  Inspect Branch Details
                </button>
                {canManage && branch.is_active && (
                  <button
                    type="button"
                    onClick={() => handleDeactivate(branch.id)}
                    aria-label={`Deactivate ${branch.branch_name}`}
                    className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 5-Tab Branch Details Drawer (§9) */}
      <DetailDrawer
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={detailData?.branch.branch_name || 'Branch Details'}
        subtitle={
          detailData
            ? `${detailData.branch.branch_code} · ${detailData.branch.city}, ${detailData.branch.state}`
            : ''
        }
        badge={
          detailData ? <StatusBadge status={detailData.branch.operating_status} size="sm" /> : undefined
        }
      >
        {detailLoading || !detailData ? (
          <div className="space-y-3">
            <div className="h-10 rounded-lg lf-skeleton" />
            <div className="h-32 rounded-lg lf-skeleton" />
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap gap-1 border-b border-slate-200 pb-2">
              {(
                [
                  { id: 'overview', label: 'Overview', icon: Building2 },
                  { id: 'employees', label: `Employees (${detailData.employees.length})`, icon: Users },
                  { id: 'vehicles', label: `Vehicles (${detailData.vehicles.length})`, icon: Truck },
                  { id: 'shipments', label: `Shipments (${detailData.shipments.length})`, icon: Package },
                  { id: 'hub', label: 'Connected Hub', icon: Warehouse },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
                    className={`px-2.5 py-1.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer transition-colors ${
                      active ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    <Icon className="w-3 h-3" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </div>

            {activeTab === 'overview' && (
              <div className="space-y-3">
                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
                  <p className="font-semibold text-slate-900">Address &amp; Verification</p>
                  <p className="text-slate-600">{detailData.branch.address}</p>
                  <p className="text-slate-600">
                    {detailData.branch.city}, {detailData.branch.state} - {detailData.branch.pincode}
                  </p>
                  <p className="font-mono text-[11px] text-slate-500">
                    Coords:{' '}
                    {detailData.branch.latitude != null
                      ? `${detailData.branch.latitude}, ${detailData.branch.longitude}`
                      : 'Not set'}{' '}
                    · {detailData.branch.verification_status || 'VERIFIED'}
                    {detailData.branch.is_demo ? ' (Demonstration Facility)' : ''}
                  </p>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                  <p className="font-semibold text-slate-900">Contact</p>
                  <p className="text-slate-600 inline-flex items-center gap-1.5">
                    <Mail className="w-3.5 h-3.5" /> {detailData.branch.contact_email}
                  </p>
                  <p className="text-slate-600 inline-flex items-center gap-1.5 block">
                    <Phone className="w-3.5 h-3.5" /> {detailData.branch.contact_phone}
                  </p>
                </div>
              </div>
            )}

            {activeTab === 'employees' && (
              <div className="space-y-2">
                {detailData.employees.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No staff assigned to this branch.</p>
                ) : (
                  detailData.employees.map((e) => (
                    <div key={e.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-semibold text-slate-900">{e.full_name}</p>
                        <p className="text-slate-500">{e.designation} · {e.employee_code || e.role}</p>
                      </div>
                      <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] self-center">
                        {e.availability_status}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'vehicles' && (
              <div className="space-y-2">
                {detailData.vehicles.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No vehicles stationed here.</p>
                ) : (
                  detailData.vehicles.map((v) => (
                    <div key={v.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-mono font-semibold text-slate-900">{v.vehicle_number}</p>
                        <p className="text-slate-500">{v.vehicle_type} · {v.max_weight_kg} kg</p>
                      </div>
                      <StatusBadge status={v.status} size="sm" />
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'shipments' && (
              <div className="space-y-2">
                {detailData.shipments.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No active or recent shipments at branch.</p>
                ) : (
                  detailData.shipments.map((s) => (
                    <div key={s.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-mono font-semibold text-blue-600">{s.tracking_number}</p>
                        <p className="text-slate-500">
                          {s.direction} · {s.receiver_city} · {s.weight_kg} kg
                        </p>
                      </div>
                      <StatusBadge status={s.delivery_status} size="sm" />
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'hub' && (
              <div>
                {detailData.connected_hub ? (
                  <div className="p-4 rounded-xl bg-blue-50/70 border border-blue-200 space-y-1.5">
                    <p className="font-semibold text-slate-900">{detailData.connected_hub.branch_name}</p>
                    <p className="font-mono text-slate-600">
                      {detailData.connected_hub.branch_code} · {detailData.connected_hub.city}
                    </p>
                    <p className="text-slate-600">
                      Capacity: {detailData.connected_hub.handling_capacity_kg || 5000} kg
                    </p>
                  </div>
                ) : (
                  <p className="text-slate-500 py-4 text-center">
                    Direct branch operations (not linked to an intermediate regional hub).
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </DetailDrawer>

      {/* Add Branch Modal */}
      <Modal isOpen={isModalOpen} onClose={() => setIsModalOpen(false)} title="Add Operational Branch">
        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          {formError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Branch Code *</label>
              <input
                type="text"
                required
                placeholder="e.g. TNBR-CHN-05"
                value={formData.branch_code}
                onChange={(e) => setFormData({ ...formData, branch_code: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono uppercase"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Branch Name *</label>
              <input
                type="text"
                required
                placeholder="e.g. Velachery Local Depot"
                value={formData.branch_name}
                onChange={(e) => setFormData({ ...formData, branch_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          {hubs.length > 0 && (
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Assigned Regional Hub</label>
              <select
                value={formData.parent_hub_id}
                onChange={(e) => setFormData({ ...formData, parent_hub_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">None (Direct Dispatch Branch)</option>
                {hubs.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.branch_name} ({h.city})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Address *</label>
            <input
              type="text"
              required
              value={formData.address}
              onChange={(e) => setFormData({ ...formData, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">City *</label>
              <input
                type="text"
                required
                value={formData.city}
                onChange={(e) => setFormData({ ...formData, city: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">District</label>
              <input
                type="text"
                value={formData.district}
                onChange={(e) => setFormData({ ...formData, district: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">PIN Code *</label>
              <input
                type="text"
                required
                value={formData.pincode}
                onChange={(e) => setFormData({ ...formData, pincode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Contact Email *</label>
              <input
                type="email"
                required
                value={formData.contact_email}
                onChange={(e) => setFormData({ ...formData, contact_email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Contact Phone *</label>
              <input
                type="text"
                required
                value={formData.contact_phone}
                onChange={(e) => setFormData({ ...formData, contact_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Latitude (TN)</label>
              <input
                type="number"
                step="0.0001"
                placeholder="13.0068"
                value={formData.latitude}
                onChange={(e) => setFormData({ ...formData, latitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Longitude (TN)</label>
              <input
                type="number"
                step="0.0001"
                placeholder="80.2206"
                value={formData.longitude}
                onChange={(e) => setFormData({ ...formData, longitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
          </div>

          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold"
            >
              Save Branch
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
