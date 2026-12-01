import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { MapPin, Navigation, Plus, Search, Truck, UserCheck, Wrench } from 'lucide-react';
import { branchApi, employeeApi, routeApi, vehicleApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { Branch, DeliveryRoute, User, Vehicle, VehicleType } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';

const VEHICLE_TYPE_OPTIONS: { value: VehicleType; label: string }[] = [
  { value: 'MOTORCYCLE', label: 'Motorcycle' },
  { value: 'SCOOTER', label: 'Scooter' },
  { value: 'THREE_WHEELER', label: 'Three-Wheeler' },
  { value: 'BIKE', label: 'Two-Wheeler' },
  { value: 'VAN', label: 'Delivery Van' },
  { value: 'LIGHT_COMMERCIAL', label: 'Light Commercial (LCV)' },
  { value: 'MINI_TRUCK', label: 'Mini Truck' },
  { value: 'MEDIUM_TRUCK', label: 'Medium Truck' },
  { value: 'TRUCK', label: 'Standard Truck' },
  { value: 'HEAVY_TRUCK', label: 'Heavy Truck' },
  { value: 'CONTAINER_TRUCK', label: 'Container Truck' },
];

export const VehiclesPage: React.FC = () => {
  const { contextVersion, activeCompany, selectedBranchId } = useCompany();

  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [drivers, setDrivers] = useState<User[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [assignVehicle, setAssignVehicle] = useState<Vehicle | null>(null);
  const [selectedDriverId, setSelectedDriverId] = useState<string>('');
  const [actionError, setActionError] = useState<string | null>(null);

  const [formData, setFormData] = useState({
    vehicle_number: '',
    vehicle_type: 'VAN' as VehicleType,
    model: '',
    max_weight_kg: '500',
    max_volume_cbm: '6',
    status: 'AVAILABLE' as const,
    branch_id: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setVehicles([]);
    try {
      const [vData, bData, rData, empData] = await Promise.all([
        vehicleApi.list({ branch_id: selectedBranchId !== 'ALL' ? selectedBranchId : undefined }),
        branchApi.list().catch(() => []),
        routeApi.listActive().catch(() => []),
        employeeApi.list().catch(() => []),
      ]);
      setVehicles(vData);
      setBranches(bData);
      setActiveRoutes(rData);
      setDrivers(empData.filter((u) => u.role === 'DELIVERY_AGENT' || u.role === 'BRANCH_MANAGER'));
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, [contextVersion, selectedBranchId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreateVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionError(null);
    try {
      await vehicleApi.create({
        vehicle_number: formData.vehicle_number,
        vehicle_type: formData.vehicle_type,
        model: formData.model || undefined,
        max_weight_kg: parseFloat(formData.max_weight_kg),
        max_volume_cbm: formData.max_volume_cbm ? parseFloat(formData.max_volume_cbm) : undefined,
        status: formData.status,
        branch_id: formData.branch_id ? parseInt(formData.branch_id, 10) : undefined,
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
      setActionError(err.response?.data?.detail || 'Error adding vehicle. Check registration uniqueness.');
    }
  };

  const handleAssignDriverSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignVehicle) return;
    setActionError(null);
    try {
      await vehicleApi.assignDriver(
        assignVehicle.id,
        selectedDriverId ? Number(selectedDriverId) : null,
      );
      setAssignVehicle(null);
      loadData();
    } catch (err: any) {
      setActionError(err.response?.data?.detail || 'Driver assignment rejected due to availability or conflict.');
    }
  };

  const handleToggleMaintenance = async (v: Vehicle) => {
    const willBeInMaintenance = v.status !== 'MAINTENANCE';
    try {
      await vehicleApi.setMaintenance(
        v.id,
        willBeInMaintenance,
        willBeInMaintenance ? 'Scheduled inspection / routine servicing' : undefined,
      );
      loadData();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Error updating vehicle maintenance status');
    }
  };

  const filteredVehicles = vehicles.filter((v) => {
    const matchesSearch =
      v.vehicle_number.toLowerCase().includes(search.toLowerCase()) ||
      (v.model && v.model.toLowerCase().includes(search.toLowerCase())) ||
      (v.assigned_driver_name && v.assigned_driver_name.toLowerCase().includes(search.toLowerCase()));
    const matchesType = typeFilter === 'ALL' || v.vehicle_type === typeFilter;
    return matchesSearch && matchesType;
  });

  const typeTabs = [
    { id: 'ALL', label: 'All', count: vehicles.length },
    { id: 'VAN', label: 'Vans', count: vehicles.filter((v) => v.vehicle_type === 'VAN').length },
    {
      id: 'TWO_WHEELER',
      label: '2W / 3W',
      count: vehicles.filter((v) =>
        ['BIKE', 'MOTORCYCLE', 'SCOOTER', 'THREE_WHEELER'].includes(v.vehicle_type),
      ).length,
    },
    {
      id: 'TRUCKS',
      label: 'Commercial & Trucks',
      count: vehicles.filter((v) =>
        ['LIGHT_COMMERCIAL', 'MINI_TRUCK', 'MEDIUM_TRUCK', 'TRUCK', 'HEAVY_TRUCK', 'CONTAINER_TRUCK'].includes(v.vehicle_type),
      ).length,
    },
  ];

  const tabFilteredVehicles = filteredVehicles.filter((v) => {
    if (typeFilter === 'ALL') return true;
    if (typeFilter === 'TWO_WHEELER') {
      return ['BIKE', 'MOTORCYCLE', 'SCOOTER', 'THREE_WHEELER'].includes(v.vehicle_type);
    }
    if (typeFilter === 'TRUCKS') {
      return ['LIGHT_COMMERCIAL', 'MINI_TRUCK', 'MEDIUM_TRUCK', 'TRUCK', 'HEAVY_TRUCK', 'CONTAINER_TRUCK'].includes(v.vehicle_type);
    }
    return v.vehicle_type === typeFilter;
  });

  const getAvailabilityLabel = (v: Vehicle, activeRoute?: DeliveryRoute) => {
    if (v.status === 'MAINTENANCE') return 'Maintenance';
    if (activeRoute || v.status === 'IN_TRANSIT' || v.status === 'ASSIGNED') return 'On Route';
    return 'Available';
  };

  return (
    <div className="space-y-5 lf-panel-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Vehicles</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {activeCompany ? `${activeCompany.name} · ` : ''}Fleet assets, assigned drivers, payload limits, active routes, and live GPS status.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setActionError(null);
            setIsModalOpen(true);
          }}
          className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs flex items-center gap-1.5 shadow-xs self-start sm:self-auto cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>Add Vehicle</span>
        </button>
      </div>

      {/* Filter Toolbar */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 w-full sm:w-auto">
          {typeTabs.map((tab) => {
            const active = typeFilter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setTypeFilter(tab.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5 cursor-pointer ${
                  active ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                <span>{tab.label}</span>
                <span
                  className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
                    active ? 'bg-blue-500 text-white' : 'bg-white text-slate-600'
                  }`}
                >
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search reg #, model, driver..."
            className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-900 placeholder:text-slate-400 focus:outline-hidden focus:border-blue-500 focus:bg-white"
          />
        </div>
      </div>

      {/* Fleet Table */}
      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 space-y-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-12 rounded-lg lf-skeleton" />
          ))}
        </div>
      ) : tabFilteredVehicles.length === 0 ? (
        <EmptyState
          title="No Fleet Vehicles Found"
          description="No vehicles matched your selected company or filter criteria."
          icon={Truck}
          action={{
            label: 'Add Vehicle',
            onClick: () => setIsModalOpen(true),
            icon: Plus,
          }}
        />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase font-semibold">
                  <th className="px-4 py-3">Vehicle &amp; Type</th>
                  <th className="px-4 py-3">Driver</th>
                  <th className="px-4 py-3">Branch / Hub</th>
                  <th className="px-4 py-3">Capacity</th>
                  <th className="px-4 py-3">Availability &amp; GPS</th>
                  <th className="px-4 py-3">Active Route</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {tabFilteredVehicles.map((vehicle) => {
                  const activeRoute = activeRoutes.find((r) => r.vehicle_id === vehicle.id);
                  const branch = branches.find((b) => b.id === vehicle.branch_id);
                  const inMaint = vehicle.status === 'MAINTENANCE';
                  const availability = getAvailabilityLabel(vehicle, activeRoute);

                  return (
                    <tr key={vehicle.id} className="hover:bg-slate-50 transition-colors">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono font-semibold text-slate-900">{vehicle.vehicle_number}</span>
                          {vehicle.is_demo && (
                            <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                              DEMO
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {vehicle.vehicle_type.replace(/_/g, ' ')} {vehicle.model ? `· ${vehicle.model}` : ''}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        {activeRoute?.driver_name || vehicle.assigned_driver_name ? (
                          <span className="font-medium text-slate-900">
                            {activeRoute?.driver_name || vehicle.assigned_driver_name}
                          </span>
                        ) : vehicle.assigned_employee_id ? (
                          `Driver #${vehicle.assigned_employee_id}`
                        ) : (
                          <span className="text-slate-400">Unassigned</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-slate-600">
                        {vehicle.branch_name || branch?.branch_name || 'Regional Fleet'}
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        <div>{vehicle.max_weight_kg} kg</div>
                        {vehicle.max_volume_cbm && (
                          <div className="text-[11px] text-slate-500">{vehicle.max_volume_cbm} cbm</div>
                        )}
                      </td>
                      <td className="px-4 py-3 space-y-1">
                        <div>
                          <StatusBadge status={vehicle.status} size="sm" />
                        </div>
                        <div className="text-[10px] text-slate-500 inline-flex items-center gap-1">
                          <MapPin className="w-3 h-3" />
                          {vehicle.current_latitude != null
                            ? `${vehicle.current_latitude.toFixed(3)}, ${vehicle.current_longitude?.toFixed(3)}`
                            : availability}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        {activeRoute || vehicle.active_route_code ? (
                          <Link
                            to={`/live-tracking?routeId=${activeRoute?.id || vehicle.active_route_id}`}
                            className="font-mono font-semibold text-blue-600 hover:underline inline-flex items-center gap-1"
                          >
                            <Navigation className="w-3 h-3" />
                            <span>{activeRoute?.route_code || vehicle.active_route_code}</span>
                          </Link>
                        ) : (
                          <Link to="/route-planner" className="text-blue-600 hover:underline">
                            Plan Route
                          </Link>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setActionError(null);
                              setAssignVehicle(vehicle);
                              setSelectedDriverId(
                                vehicle.assigned_employee_id ? String(vehicle.assigned_employee_id) : '',
                              );
                            }}
                            className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                          >
                            <UserCheck className="w-3 h-3 text-blue-600" />
                            <span>Assign Driver</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleToggleMaintenance(vehicle)}
                            className={`px-2 py-1 rounded text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer ${
                              inMaint
                                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                : 'bg-amber-50 text-amber-700 border border-amber-200'
                            }`}
                          >
                            <Wrench className="w-3 h-3" />
                            <span>{inMaint ? 'Release' : 'Maintenance'}</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Assign Driver Modal (§11) */}
      <Modal
        isOpen={assignVehicle !== null}
        onClose={() => setAssignVehicle(null)}
        title={`Assign Driver — ${assignVehicle?.vehicle_number || ''}`}
      >
        <form onSubmit={handleAssignDriverSubmit} className="space-y-3 text-xs">
          {actionError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{actionError}</div>
          )}
          <p className="text-slate-600">
            Select an authorized driver within {activeCompany?.name || 'this company'}. Conflicting active vehicle/route assignments and off-duty drivers are blocked automatically.
          </p>
          <div>
            <label className="block text-slate-600 font-semibold mb-1">Driver</label>
            <select
              value={selectedDriverId}
              onChange={(e) => setSelectedDriverId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            >
              <option value="">Unassigned</option>
              {drivers.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.availability_status || 'AVAILABLE'})
                </option>
              ))}
            </select>
          </div>
          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAssignVehicle(null)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold"
            >
              Confirm Assignment
            </button>
          </div>
        </form>
      </Modal>

      {/* Add Vehicle Modal */}
      <Modal isOpen={isModalOpen} onClose={() => setIsModalOpen(false)} title="Add Fleet Vehicle">
        <form onSubmit={handleCreateVehicle} className="space-y-3 text-xs">
          {actionError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{actionError}</div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Registration / Demo ID *</label>
              <input
                type="text"
                required
                placeholder="e.g. TNDEMO0101"
                value={formData.vehicle_number}
                onChange={(e) => setFormData({ ...formData, vehicle_number: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono uppercase"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Vehicle Category *</label>
              <select
                value={formData.vehicle_type}
                onChange={(e) => setFormData({ ...formData, vehicle_type: e.target.value as VehicleType })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                {VEHICLE_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Model</label>
            <input
              type="text"
              placeholder="e.g. Cargo Van / Electric Scooter"
              value={formData.model}
              onChange={(e) => setFormData({ ...formData, model: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Max Payload (kg) *</label>
              <input
                type="number"
                required
                min="10"
                value={formData.max_weight_kg}
                onChange={(e) => setFormData({ ...formData, max_weight_kg: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Max Volume (cbm)</label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                value={formData.max_volume_cbm}
                onChange={(e) => setFormData({ ...formData, max_volume_cbm: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Base Branch / Hub</label>
            <select
              value={formData.branch_id}
              onChange={(e) => setFormData({ ...formData, branch_id: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            >
              <option value="">Regional / Unassigned</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.is_hub ? 'Hub: ' : ''}
                  {b.branch_name} ({b.branch_code})
                </option>
              ))}
            </select>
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
              Save Vehicle
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
