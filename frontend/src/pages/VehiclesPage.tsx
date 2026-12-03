import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Edit3, MapPin, Navigation, Plus, Trash2, Truck, UserCheck, Wrench } from 'lucide-react';
import { branchApi, centralizedApi, employeeApi, routeApi, vehicleApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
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
  const { contextVersion, activeCompany } = useCompany();
  const [searchParams, setSearchParams] = useSearchParams();

  const [vehicles, setVehicles] = useState<any[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [drivers, setDrivers] = useState<User[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [typeFilter, setTypeFilter] = useState(searchParams.get('vehicle_type') || 'ALL');
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
    branch_id: searchParams.get('branch_id') || '',
    hub_id: searchParams.get('hub_id') || '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingVehicle, setEditingVehicle] = useState<any | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<any | null>(null);
  const [assignVehicle, setAssignVehicle] = useState<Vehicle | null>(null);
  const [selectedDriverId, setSelectedDriverId] = useState<string>('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [formData, setFormData] = useState({
    vehicle_number: '',
    vehicle_type: 'VAN' as VehicleType,
    model: '',
    max_weight_kg: '500',
    max_volume_cbm: '6',
    status: 'AVAILABLE' as const,
    branch_id: '',
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadData = useCallback(async () => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (filters.district) nextParams.set('district', filters.district);
    if (filters.city) nextParams.set('city', filters.city);
    if (filters.branch_id) nextParams.set('branch_id', filters.branch_id);
    if (filters.hub_id) nextParams.set('hub_id', filters.hub_id);
    if (typeFilter !== 'ALL') nextParams.set('vehicle_type', typeFilter);
    if (statusFilter) nextParams.set('status', statusFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const [bData, rData, empData] = await Promise.all([
        branchApi.list().catch(() => []),
        routeApi.listActive().catch(() => []),
        employeeApi.list().catch(() => []),
      ]);
      setBranches(bData);
      setActiveRoutes(rData);
      setDrivers(empData.filter((u) => u.role === 'DELIVERY_AGENT' || u.role === 'BRANCH_MANAGER'));

      try {
        const vehPage = await centralizedApi.listVehicles({
          company_id: filters.company_id ? Number(filters.company_id) : undefined,
          district: filters.district || undefined,
          city: filters.city || undefined,
          branch_id: filters.branch_id ? Number(filters.branch_id) : undefined,
          hub_id: filters.hub_id ? Number(filters.hub_id) : undefined,
          vehicle_type:
            typeFilter !== 'ALL' && typeFilter !== 'TWO_WHEELER' && typeFilter !== 'TRUCKS'
              ? typeFilter
              : undefined,
          status_filter: statusFilter || undefined,
          search: debouncedSearch || undefined,
          page,
          page_size: pageSize,
        });
        setVehicles(vehPage.items || []);
        setTotal(vehPage.total || 0);
      } catch {
        const vData = await vehicleApi.list({
          branch_id: filters.branch_id ? Number(filters.branch_id) : undefined,
        });
        setVehicles(vData);
        setTotal(vData.length);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, [
    contextVersion,
    debouncedSearch,
    filters.company_id,
    filters.district,
    filters.city,
    filters.branch_id,
    filters.hub_id,
    typeFilter,
    statusFilter,
    page,
    pageSize,
    setSearchParams,
  ]);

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
    setActionError(null);
    try {
      await vehicleApi.setMaintenance(
        v.id,
        willBeInMaintenance,
        willBeInMaintenance ? 'Scheduled inspection / routine servicing' : undefined,
      );
      loadData();
    } catch (err: any) {
      setActionError(err.response?.data?.detail || 'Error updating vehicle maintenance status');
    }
  };

  const handleSaveEditVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingVehicle) return;
    setActionError(null);
    try {
      await vehicleApi.update(editingVehicle.id, {
        vehicle_type: editingVehicle.vehicle_type,
        model: editingVehicle.model || undefined,
        max_weight_kg: parseFloat(editingVehicle.max_weight_kg),
        max_volume_cbm: editingVehicle.max_volume_cbm ? parseFloat(editingVehicle.max_volume_cbm) : undefined,
        branch_id: editingVehicle.branch_id ? Number(editingVehicle.branch_id) : undefined,
      });
      setActionMsg(`Updated vehicle ${editingVehicle.vehicle_number}.`);
      setEditingVehicle(null);
      loadData();
    } catch (err: any) {
      setActionError(err.response?.data?.detail || 'Failed to update vehicle details.');
    }
  };

  const handleDeleteOrDeactivateVehicle = async (mode: 'delete' | 'deactivate') => {
    if (!deleteTarget) return;
    setActionError(null);
    try {
      if (mode === 'deactivate') {
        await vehicleApi.deactivate(deleteTarget.id);
        setActionMsg(`Deactivated vehicle ${deleteTarget.vehicle_number} cleanly.`);
      } else {
        const res = await vehicleApi.delete(deleteTarget.id);
        setActionMsg(res.message || `Deleted vehicle ${deleteTarget.vehicle_number}.`);
      }
      setDeleteTarget(null);
      loadData();
    } catch (err: any) {
      setActionError(err.response?.data?.detail || 'Cannot remove vehicle with active or historical trip links.');
      setDeleteTarget(null);
    }
  };

  const filteredVehicles = vehicles.filter((v) => {
    const matchesSearch =
      !filters.search ||
      v.vehicle_number.toLowerCase().includes(filters.search.toLowerCase()) ||
      (v.model && v.model.toLowerCase().includes(filters.search.toLowerCase())) ||
      (v.assigned_driver_name && v.assigned_driver_name.toLowerCase().includes(filters.search.toLowerCase()));
    return matchesSearch;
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
            LogiFlows Global Limited · Centralized fleet vehicles across all authorized companies, branches, hubs, and live routes.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setActionError(null);
            setIsModalOpen(true);
          }}
          className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-semibold text-xs flex items-center gap-1.5 shadow-xs self-start sm:self-auto cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>Add Vehicle</span>
        </button>
      </div>

      {actionMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between">
          <span>{actionMsg}</span>
          <button type="button" onClick={() => setActionMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}
      {actionError && !isModalOpen && !assignVehicle && !editingVehicle && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs">
          {actionError}
        </div>
      )}

      {/* Cascading Centralized Filters + Type Tabs */}
      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={total}
        showBranch
        showHub
        searchPlaceholder="Search reg #, model, company, branch, or driver..."
        onClearExtra={() => {
          setTypeFilter('ALL');
          setStatusFilter('');
        }}
        extraFilters={
          <select
            aria-label="Filter by vehicle status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
          >
            <option value="">All Statuses</option>
            <option value="AVAILABLE">Available</option>
            <option value="ASSIGNED">Assigned</option>
            <option value="IN_TRANSIT">In Transit</option>
            <option value="MAINTENANCE">Maintenance</option>
          </select>
        }
      />

      <div className="flex flex-wrap items-center gap-1.5">
        {typeTabs.map((tab) => {
          const active = typeFilter === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setTypeFilter(tab.id);
                setPage(1);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5 cursor-pointer ${
                active ? 'bg-[#1558C9] text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-100'
              }`}
            >
              <span>{tab.label}</span>
              <span
                className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
                  active ? 'bg-blue-500 text-white' : 'bg-slate-100 text-slate-600'
                }`}
              >
                {tab.count}
              </span>
            </button>
          );
        })}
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
                        <div>{vehicle.branch_name || branch?.branch_name || 'Regional Fleet'}</div>
                        {vehicle.company_name && (
                          <div className="text-[10px] text-slate-500 truncate max-w-[170px]">{vehicle.company_name}</div>
                        )}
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
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setActionError(null);
                              setEditingVehicle({
                                id: vehicle.id,
                                vehicle_number: vehicle.vehicle_number,
                                vehicle_type: vehicle.vehicle_type,
                                model: vehicle.model || '',
                                max_weight_kg: String(vehicle.max_weight_kg || 500),
                                max_volume_cbm: String(vehicle.max_volume_cbm || 5),
                                branch_id: vehicle.branch_id ? String(vehicle.branch_id) : '',
                              });
                            }}
                            aria-label={`Edit vehicle ${vehicle.vehicle_number}`}
                            className="p-1.5 rounded border border-slate-200 hover:bg-slate-100 text-slate-700 cursor-pointer"
                          >
                            <Edit3 className="w-3 h-3 text-[#1558C9]" />
                          </button>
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
                          <button
                            type="button"
                            onClick={() => {
                              setActionError(null);
                              setDeleteTarget(vehicle);
                            }}
                            aria-label={`Remove or deactivate ${vehicle.vehicle_number}`}
                            className="p-1.5 rounded border border-rose-200 text-rose-600 hover:bg-rose-50 cursor-pointer"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="p-3 border-t border-slate-200">
            <PaginationBar
              page={page}
              pageSize={pageSize}
              total={total}
              onPageChange={setPage}
              onPageSizeChange={(n) => {
                setPageSize(n);
                setPage(1);
              }}
            />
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

      <Modal isOpen={Boolean(editingVehicle)} onClose={() => setEditingVehicle(null)} title={`Edit Vehicle — ${editingVehicle?.vehicle_number || ''}`}>
        {editingVehicle && (
          <form onSubmit={handleSaveEditVehicle} className="space-y-3 text-xs">
            {actionError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{actionError}</div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Vehicle Category *</label>
                <select
                  value={editingVehicle.vehicle_type}
                  onChange={(e) => setEditingVehicle({ ...editingVehicle, vehicle_type: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                >
                  {VEHICLE_TYPE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Model</label>
                <input
                  type="text"
                  value={editingVehicle.model}
                  onChange={(e) => setEditingVehicle({ ...editingVehicle, model: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Max Payload (kg) *</label>
                <input
                  type="number"
                  required
                  min="10"
                  value={editingVehicle.max_weight_kg}
                  onChange={(e) => setEditingVehicle({ ...editingVehicle, max_weight_kg: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Max Volume (cbm)</label>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  value={editingVehicle.max_volume_cbm}
                  onChange={(e) => setEditingVehicle({ ...editingVehicle, max_volume_cbm: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Assigned Branch / Hub</label>
              <select
                value={editingVehicle.branch_id}
                onChange={(e) => setEditingVehicle({ ...editingVehicle, branch_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">Regional / Unassigned</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>{b.branch_name} ({b.branch_code})</option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setEditingVehicle(null)} className="px-4 py-2 rounded-lg border border-slate-200">
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold">
                Save Changes
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal isOpen={Boolean(deleteTarget)} onClose={() => setDeleteTarget(null)} title="Deactivate or Delete Vehicle">
        <div className="space-y-3 text-xs text-slate-700">
          <p>
            Choose an action for <strong>{deleteTarget?.vehicle_number}</strong> ({deleteTarget?.vehicle_type}):
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Vehicles with active routes, manifests, or historical trips cannot be hard-deleted; deactivate/retire them instead to preserve audit and route history.
          </p>
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeleteTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="button" onClick={() => handleDeleteOrDeactivateVehicle('deactivate')} className="px-3 py-2 rounded-lg bg-amber-600 text-white font-semibold">
              Deactivate / Retire
            </button>
            <button type="button" onClick={() => handleDeleteOrDeactivateVehicle('delete')} className="px-3 py-2 rounded-lg bg-rose-600 text-white font-semibold">
              Delete Unused
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
