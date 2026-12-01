import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Search, Truck, Wrench } from 'lucide-react';
import { branchApi, routeApi, vehicleApi } from '../api';
import { Branch, DeliveryRoute, Vehicle } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';

export const VehiclesPage: React.FC = () => {
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const [formData, setFormData] = useState({
    vehicle_number: '',
    vehicle_type: 'VAN' as 'VAN' | 'BIKE' | 'TRUCK',
    model: '',
    max_weight_kg: '500',
    max_volume_cbm: '6',
    status: 'AVAILABLE' as const,
    branch_id: '',
  });

  const loadData = async () => {
    setLoading(true);
    try {
      const [vData, bData, rData] = await Promise.all([
        vehicleApi.list(),
        branchApi.list(),
        routeApi.listActive().catch(() => []),
      ]);
      setVehicles(vData);
      setBranches(bData);
      setActiveRoutes(rData);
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
      alert(err.response?.data?.detail || 'Error adding vehicle. Check vehicle number uniqueness.');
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
      (v.model && v.model.toLowerCase().includes(search.toLowerCase()));
    const matchesType = typeFilter === 'ALL' || v.vehicle_type === typeFilter;
    return matchesSearch && matchesType;
  });

  const typeTabs = [
    { id: 'ALL', label: 'All', count: vehicles.length },
    { id: 'VAN', label: 'Vans', count: vehicles.filter((v) => v.vehicle_type === 'VAN').length },
    { id: 'BIKE', label: 'Two-Wheelers', count: vehicles.filter((v) => v.vehicle_type === 'BIKE').length },
    { id: 'TRUCK', label: 'Trucks', count: vehicles.filter((v) => v.vehicle_type === 'TRUCK').length },
  ];

  const getAvailabilityLabel = (v: Vehicle, activeRoute?: DeliveryRoute) => {
    if (v.status === 'MAINTENANCE') return 'Maintenance';
    if (activeRoute || v.status === 'IN_TRANSIT' || v.status === 'ASSIGNED') return 'On Route';
    return 'Available';
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Vehicles</h1>
          <p className="text-sm text-slate-500 mt-1">
            Fleet registrations, assigned drivers, payload capacity, availability, and active routes.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setIsModalOpen(true)}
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
            placeholder="Search registration # or model..."
            className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-900 placeholder:text-slate-400 focus:outline-hidden focus:border-blue-500 focus:bg-white"
          />
        </div>
      </div>

      {/* Fleet Table */}
      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-12 flex items-center justify-center">
          <div className="w-6 h-6 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
        </div>
      ) : filteredVehicles.length === 0 ? (
        <EmptyState
          title="No Fleet Vehicles Found"
          description="No vehicles match your filter criteria. Add a delivery vehicle to get started."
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
                  <th className="px-4 py-3">Vehicle Registration</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Assigned Driver</th>
                  <th className="px-4 py-3">Capacity</th>
                  <th className="px-4 py-3">Availability</th>
                  <th className="px-4 py-3">Active Route</th>
                  <th className="px-4 py-3">Operational Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredVehicles.map((vehicle) => {
                  const activeRoute = activeRoutes.find((r) => r.vehicle_id === vehicle.id);
                  const branch = branches.find((b) => b.id === vehicle.branch_id);
                  const inMaint = vehicle.status === 'MAINTENANCE';
                  const availability = getAvailabilityLabel(vehicle, activeRoute);

                  return (
                    <tr key={vehicle.id} className="hover:bg-slate-50 transition-colors">
                      <td className="px-4 py-3">
                        <div className="font-mono font-semibold text-slate-900">{vehicle.vehicle_number}</div>
                        <div className="text-[11px] text-slate-500">
                          {vehicle.model || (branch ? branch.branch_name : 'Regional Hub')}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold text-[11px]">
                          {vehicle.vehicle_type}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        {activeRoute?.driver_name
                          ? activeRoute.driver_name
                          : vehicle.assigned_employee_id
                            ? `Driver #${vehicle.assigned_employee_id}`
                            : 'Unassigned'}
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        <div>{vehicle.max_weight_kg} kg</div>
                        {vehicle.max_volume_cbm && (
                          <div className="text-[11px] text-slate-500">{vehicle.max_volume_cbm} cbm</div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium ${
                            availability === 'Available'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : availability === 'On Route'
                                ? 'bg-blue-50 text-blue-700 border border-blue-200'
                                : 'bg-amber-50 text-amber-700 border border-amber-200'
                          }`}
                        >
                          {availability}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {activeRoute ? (
                          <Link
                            to={`/live-tracking?routeId=${activeRoute.id}`}
                            className="font-mono font-semibold text-blue-600 hover:underline"
                          >
                            {activeRoute.route_code}
                          </Link>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={vehicle.status} size="sm" />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleToggleMaintenance(vehicle)}
                          className={`px-2.5 py-1 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer ${
                            inMaint
                              ? 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200'
                              : 'bg-amber-50 text-amber-700 hover:bg-amber-100 border border-amber-200'
                          }`}
                        >
                          <Wrench className="w-3 h-3" />
                          <span>{inMaint ? 'Release' : 'Maintenance'}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Modal: Register Vehicle */}
      <Modal isOpen={isModalOpen} onClose={() => setIsModalOpen(false)} title="Add Fleet Vehicle">
        <form onSubmit={handleCreateVehicle} className="space-y-4 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 uppercase font-semibold mb-1">
                Registration Number *
              </label>
              <input
                type="text"
                required
                placeholder="e.g. TN-01-AB-1234"
                value={formData.vehicle_number}
                onChange={(e) => setFormData({ ...formData, vehicle_number: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900 uppercase font-mono"
              />
            </div>
            <div>
              <label className="block text-slate-600 uppercase font-semibold mb-1">
                Vehicle Type *
              </label>
              <select
                value={formData.vehicle_type}
                onChange={(e) => setFormData({ ...formData, vehicle_type: e.target.value as 'VAN' | 'BIKE' | 'TRUCK' })}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
              >
                <option value="VAN">Cargo Van</option>
                <option value="BIKE">Two-Wheeler</option>
                <option value="TRUCK">Freight Truck</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-slate-600 uppercase font-semibold mb-1">Model</label>
            <input
              type="text"
              placeholder="e.g. Tata Ace EV / Ashok Leyland Dost"
              value={formData.model}
              onChange={(e) => setFormData({ ...formData, model: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 uppercase font-semibold mb-1">
                Max Payload (kg) *
              </label>
              <input
                type="number"
                required
                min="10"
                value={formData.max_weight_kg}
                onChange={(e) => setFormData({ ...formData, max_weight_kg: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
              />
            </div>
            <div>
              <label className="block text-slate-600 uppercase font-semibold mb-1">
                Max Volume (cbm)
              </label>
              <input
                type="number"
                step="0.1"
                min="0.5"
                value={formData.max_volume_cbm}
                onChange={(e) => setFormData({ ...formData, max_volume_cbm: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
              />
            </div>
          </div>

          <div>
            <label className="block text-slate-600 uppercase font-semibold mb-1">Base Branch</label>
            <select
              value={formData.branch_id}
              onChange={(e) => setFormData({ ...formData, branch_id: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
            >
              <option value="">Regional / Unassigned</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_name} ({b.branch_code})
                </option>
              ))}
            </select>
          </div>

          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50"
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
