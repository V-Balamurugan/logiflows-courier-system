import React, { useState, useEffect } from 'react';
import { Truck, Plus, Search, CheckCircle2, Wrench, ShieldAlert, GitBranch, Gauge, Box } from 'lucide-react';
import { vehicleApi, branchApi } from '../api';
import { Vehicle, Branch } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { MetricCard } from '../design-system/components/MetricCard';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { EmptyState } from '../design-system/components/EmptyState';
import { TabNav } from '../design-system/components/TabNav';

export const VehiclesPage: React.FC = () => {
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const [formData, setFormData] = useState({
    vehicle_number: '',
    vehicle_type: 'VAN' as const,
    model: '',
    max_weight_kg: '500',
    max_volume_cbm: '6',
    status: 'AVAILABLE' as const,
    branch_id: '',
  });

  const loadData = async () => {
    setLoading(true);
    try {
      const [vData, bData] = await Promise.all([
        vehicleApi.list(),
        branchApi.list(),
      ]);
      setVehicles(vData);
      setBranches(bData);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleCreateVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await vehicleApi.create({
        vehicle_number: formData.vehicle_number,
        vehicle_type: formData.vehicle_type,
        model: formData.model || undefined,
        max_weight_kg: parseFloat(formData.max_weight_kg),
        max_volume_cbm: formData.max_volume_cbm ? parseFloat(formData.max_volume_cbm) : undefined,
        status: formData.status,
        branch_id: formData.branch_id ? parseInt(formData.branch_id) : undefined,
      });
      setIsModalOpen(false);
      setFormData({
        vehicle_number: '',
        vehicle_type: 'VAN',
        model: '',
        max_weight_kg: '500',
        max_volume_cbm: '6',
        status: 'AVAILABLE',
        branch_id: '',
      });
      loadData();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Error adding vehicle. Check vehicle number uniqueness.');
    }
  };

  const handleToggleMaintenance = async (v: Vehicle) => {
    const willBeInMaintenance = v.status !== 'MAINTENANCE';
    try {
      await vehicleApi.setMaintenance(
        v.id,
        willBeInMaintenance,
        willBeInMaintenance ? 'Scheduled inspection / routine servicing' : undefined
      );
      loadData();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Error updating vehicle maintenance status');
    }
  };

  const filteredVehicles = vehicles.filter((v) => {
    const matchesSearch =
      v.vehicle_number.toLowerCase().includes(search.toLowerCase()) ||
      (v.model && v.model.toLowerCase().includes(search.toLowerCase()));
    const matchesType = typeFilter === 'ALL' || v.vehicle_type === typeFilter;
    return matchesSearch && matchesType;
  });

  const availableVehiclesCount = vehicles.filter((v) => v.status === 'AVAILABLE').length;
  const inMaintenanceCount = vehicles.filter((v) => v.status === 'MAINTENANCE').length;
  const inUseCount = vehicles.filter((v) => v.status === 'ASSIGNED' || v.status === 'IN_TRANSIT').length;

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title="Fleet & Vehicle Asset Registry"
        subtitle="Manage transport fleet, vehicle weight/volume payload limits, hub allocations, and maintenance schedules."
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Fleet Management' },
        ]}
        actions={
          <button
            type="button"
            onClick={() => setIsModalOpen(true)}
            className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            <Plus className="w-4 h-4" />
            <span>Register Fleet Vehicle</span>
          </button>
        }
      />

      {/* Fleet Utilization Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <MetricCard
          title="Total Fleet Assets"
          value={vehicles.length}
          subtitle="Registered delivery vehicles"
          icon={Truck}
          color="rust"
        />
        <MetricCard
          title="Ready For Dispatch"
          value={availableVehiclesCount}
          subtitle="Standby at branch hubs"
          icon={CheckCircle2}
          color="emerald"
        />
        <MetricCard
          title="In Transit / Active"
          value={inUseCount}
          subtitle="Executing active routes"
          icon={Gauge}
          color="blue"
        />
        <MetricCard
          title="Maintenance Bay"
          value={inMaintenanceCount}
          subtitle="Scheduled service / repair"
          icon={Wrench}
          color="amber"
        />
      </div>

      {/* Filter and Search Bar */}
      <div
        className="rounded-xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-4 flex flex-col sm:flex-row items-center justify-between gap-3"
        style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
      >
        <div className="relative w-full sm:max-w-xs">
          <Search className="w-4 h-4 text-[#A29B90] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search plate #, model..."
            className="w-full pl-9 pr-4 py-1.5 bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] rounded-lg text-xs font-mono text-[#25231F] dark:text-[#EFE6D6] placeholder:text-[#A29B90] focus:outline-hidden focus:border-[#B76E43]"
          />
        </div>

        <TabNav
          tabs={[
            { id: 'ALL', label: 'All Fleet', count: vehicles.length },
            { id: 'VAN', label: 'Cargo Vans', count: vehicles.filter((v) => v.vehicle_type === 'VAN').length },
            { id: 'BIKE', label: 'Two-Wheelers', count: vehicles.filter((v) => v.vehicle_type === 'BIKE').length },
            { id: 'TRUCK', label: 'Heavy Trucks', count: vehicles.filter((v) => v.vehicle_type === 'TRUCK').length },
          ]}
          activeTabId={typeFilter}
          onTabChange={setTypeFilter}
        />
      </div>

      {/* Vehicles Grid / Table */}
      {loading ? (
        <div className="flex items-center justify-center h-48">
          <div className="w-6 h-6 border-2 border-[#B76E43] border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : filteredVehicles.length === 0 ? (
        <EmptyState
          title="No Fleet Vehicles Found"
          description="No vehicles match the selected criteria. Register your first delivery vehicle."
          action={{
            label: 'Register Vehicle',
            onClick: () => setIsModalOpen(true),
            icon: Plus,
          }}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredVehicles.map((vehicle) => {
            const branch = branches.find((b) => b.id === vehicle.branch_id);
            const inMaint = vehicle.status === 'MAINTENANCE';

            return (
              <div
                key={vehicle.id}
                className="rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 flex flex-col justify-between transition-all hover:-translate-y-0.5 text-left"
                style={{ boxShadow: 'var(--shadow-editorial)' }}
              >
                <div>
                  {/* Card Header */}
                  <div className="flex items-start justify-between gap-2 pb-3 border-b border-[#DDD3C5]/80 dark:border-[#342F28]/80">
                    <div>
                      <span className="font-mono text-base font-bold tracking-tight text-[#25231F] dark:text-[#EFE6D6]">
                        {vehicle.vehicle_number}
                      </span>
                      <p className="text-[11px] font-mono text-[#777168] dark:text-[#A3998B] mt-0.5">
                        {vehicle.model || `${vehicle.vehicle_type} Fleet`}
                      </p>
                    </div>

                    <StatusBadge status={vehicle.status} size="sm" />
                  </div>

                  {/* Technical Capacity Specs */}
                  <div className="grid grid-cols-2 gap-2 mt-4 text-xs font-mono">
                    <div className="p-2.5 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5]/60 dark:border-[#342F28]/60">
                      <span className="text-[10px] uppercase text-[#777168] dark:text-[#A3998B]">Payload Limit</span>
                      <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{vehicle.max_weight_kg} kg</p>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5]/60 dark:border-[#342F28]/60">
                      <span className="text-[10px] uppercase text-[#777168] dark:text-[#A3998B]">Cubic Capacity</span>
                      <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">
                        {vehicle.max_volume_cbm ? `${vehicle.max_volume_cbm} cbm` : 'Standard'}
                      </p>
                    </div>
                  </div>

                  {/* Home Branch */}
                  <div className="mt-3 text-xs font-mono flex items-center gap-2 text-[#777168] dark:text-[#A3998B]">
                    <GitBranch className="w-3.5 h-3.5 text-[#B76E43] dark:text-[#D07A4F] shrink-0" />
                    <span className="truncate">
                      {branch ? `${branch.branch_name} (${branch.branch_code})` : 'Unassigned / Regional'}
                    </span>
                  </div>
                </div>

                {/* Card Action Footer */}
                <div className="mt-5 pt-3.5 border-t border-[#DDD3C5]/80 dark:border-[#342F28]/80 flex items-center justify-between">
                  <span className="text-[10px] font-mono uppercase text-[#A29B90]">
                    Type: <strong className="text-[#25231F] dark:text-[#EFE6D6]">{vehicle.vehicle_type}</strong>
                  </span>

                  <button
                    type="button"
                    onClick={() => handleToggleMaintenance(vehicle)}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-mono font-semibold transition-colors flex items-center gap-1 cursor-pointer ${
                      inMaint
                        ? 'bg-[#EDF5EE] text-[#558A59] border border-[#C4DFC6]'
                        : 'bg-[#FAF3E6] text-[#C18A36] border border-[#EAD5B0]'
                    }`}
                  >
                    <Wrench className="w-3 h-3" />
                    <span>{inMaint ? 'Release to Active' : 'Mark Maintenance'}</span>
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Modal: Create Vehicle */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Register Fleet Asset"
      >
        <form onSubmit={handleCreateVehicle} className="space-y-4 text-xs font-mono">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                License Plate / Reg # *
              </label>
              <input
                type="text"
                required
                placeholder="e.g. KA-01-AB-1234"
                value={formData.vehicle_number}
                onChange={(e) => setFormData({ ...formData, vehicle_number: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6] uppercase"
              />
            </div>
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Vehicle Type *
              </label>
              <select
                value={formData.vehicle_type}
                onChange={(e) => setFormData({ ...formData, vehicle_type: e.target.value as any })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              >
                <option value="VAN">Cargo Van</option>
                <option value="BIKE">Motorcycle / Scooter</option>
                <option value="TRUCK">Heavy Freight Truck</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
              Make & Model
            </label>
            <input
              type="text"
              placeholder="e.g. Tata Ace EV / Mahindra Bolero Maxi"
              value={formData.model}
              onChange={(e) => setFormData({ ...formData, model: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Max Payload (kg) *
              </label>
              <input
                type="number"
                required
                min="10"
                value={formData.max_weight_kg}
                onChange={(e) => setFormData({ ...formData, max_weight_kg: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              />
            </div>
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Max Volume (cbm)
              </label>
              <input
                type="number"
                step="0.1"
                min="0.5"
                value={formData.max_volume_cbm}
                onChange={(e) => setFormData({ ...formData, max_volume_cbm: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
              Base Branch Allocation
            </label>
            <select
              value={formData.branch_id}
              onChange={(e) => setFormData({ ...formData, branch_id: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
            >
              <option value="">None (Floating Regional Fleet)</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_name} ({b.branch_code})
                </option>
              ))}
            </select>
          </div>

          <div className="pt-4 border-t border-[#DDD3C5] dark:border-[#342F28] flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] text-[#777168] dark:text-[#A3998B]"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[#B76E43] hover:bg-[#9E5B33] text-white font-semibold"
            >
              Save Vehicle
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
