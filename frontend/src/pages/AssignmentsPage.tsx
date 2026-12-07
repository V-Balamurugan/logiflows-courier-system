import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Plus,
  User,
  Sparkles,
  XCircle,
  AlertTriangle,
  CheckCircle2,
  Search,
  RefreshCw,
} from 'lucide-react';
import { assignmentApi, parcelApi, employeeApi, vehicleApi, lifecycleApi } from '../api';
import { formatApiError } from '../api/client';
import {
  DeliveryAssignment,
  EligibleAgentOption,
  OperationsCenterResponse,
  Parcel,
  User as UserType,
  Vehicle,
  DispatchSuggestionsResponse,
} from '../types';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { Modal } from '../components/Modal';
import { Badge } from '../components/Badge';
import { GpfdManagerDispatchTab } from '../components/GpfdManagerDispatchTab';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { MetricCard } from '../design-system/components/MetricCard';

function inferDefaultAssignmentType(parcel?: Parcel | null): 'LAST_MILE' | 'PICKUP' | 'TRANSFER' {
  if (!parcel) return 'PICKUP';
  if (
    parcel.delivery_status === 'BOOKED' ||
    parcel.delivery_status === 'PICKUP_FAILED' ||
    parcel.delivery_status === 'PICKUP_SCHEDULED'
  ) {
    return 'PICKUP';
  }
  if (
    parcel.delivery_status === 'AT_ORIGIN_BRANCH' ||
    parcel.delivery_status === 'AT_ORIGIN_HUB' ||
    parcel.delivery_status === 'SORTED'
  ) {
    if (parcel.origin_branch_id && parcel.dest_branch_id && parcel.origin_branch_id !== parcel.dest_branch_id) {
      return 'TRANSFER';
    }
    return 'LAST_MILE';
  }
  return 'LAST_MILE';
}

export const AssignmentsPage: React.FC = () => {
  const { user } = useAuth();
  const { selectedOrganizationId, contextVersion, branches } = useCompany();
  const [assignments, setAssignments] = useState<DeliveryAssignment[]>([]);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [employees, setEmployees] = useState<UserType[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(true);

  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [pageNotice, setPageNotice] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [parcelSearch, setParcelSearch] = useState('');
  const [suggestions, setSuggestions] = useState<DispatchSuggestionsResponse | null>(null);
  const [suggestionsLoading, setSuggestionsLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [cancelModalOpen, setCancelModalOpen] = useState(false);
  const [assignmentToCancel, setAssignmentToCancel] = useState<number | null>(null);
  const [cancelReason, setCancelReason] = useState('');
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [activeDispatchTab, setActiveDispatchTab] = useState<'MANUAL' | 'AUTO_DISPATCH'>('MANUAL');
  const [openExceptions, setOpenExceptions] = useState<any[]>([]);
  const [opsCenter, setOpsCenter] = useState<OperationsCenterResponse | null>(null);
  const [isManualMode, setIsManualMode] = useState<boolean>(true);
  const [eligibleAgents, setEligibleAgents] = useState<EligibleAgentOption[]>([]);
  const [agentSearch, setAgentSearch] = useState('');
  const [agentAvailabilityFilter, setAgentAvailabilityFilter] = useState('');

  const [formData, setFormData] = useState({
    parcel_id: '',
    employee_id: '',
    vehicle_id: '',
    assignment_type: 'PICKUP',
    notes: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setPageError(null);
    try {
      const results = await Promise.allSettled([
        assignmentApi.list(),
        parcelApi.list(),
        employeeApi.list(),
        vehicleApi.list(),
      ]);
      const [assignRes, parcelRes, empRes, vehRes] = results;

      if (assignRes.status === 'fulfilled') setAssignments(assignRes.value);
      else setPageError(formatApiError(assignRes.reason, 'Failed to load assignments.'));

      if (parcelRes.status === 'fulfilled') setParcels(parcelRes.value);
      if (empRes.status === 'fulfilled') {
        setEmployees(
          empRes.value.filter(
            (e) => e.is_active !== false && (e.role === 'DELIVERY_AGENT' || e.role === 'BRANCH_MANAGER'),
          ),
        );
      }
      if (vehRes.status === 'fulfilled') setVehicles(vehRes.value);
      lifecycleApi
        .listExceptions?.('OPEN')
        .then((res) => setOpenExceptions(res?.exceptions || []))
        .catch(() => setOpenExceptions([]));
      lifecycleApi
        .getWorkflowMode?.()
        .then((res) => setIsManualMode(Boolean(res?.is_manual_mode ?? true)))
        .catch(() => setIsManualMode(true));
      if (user?.role !== 'DELIVERY_AGENT' && user?.role !== 'CUSTOMER') {
        lifecycleApi
          .getOperationsCenter?.(selectedOrganizationId ? { company_id: selectedOrganizationId } : undefined)
          .then((res) => setOpsCenter(res || null))
          .catch(() => setOpsCenter(null));
      }
      assignmentApi
        .listEligibleAgents?.({
          company_id: selectedOrganizationId || undefined,
        })
        .then((res) => setEligibleAgents(res?.agents || []))
        .catch(() => setEligibleAgents([]));
    } catch (err) {
      setPageError(formatApiError(err, 'Failed to load delivery assignment workspace.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData, selectedOrganizationId, contextVersion]);

  useEffect(() => {
    if (!isModalOpen) return;
    assignmentApi
      .listEligibleAgents?.({
        parcel_id: formData.parcel_id ? parseInt(formData.parcel_id, 10) : undefined,
        company_id: selectedOrganizationId || undefined,
        availability: agentAvailabilityFilter || undefined,
        search: agentSearch.trim() || undefined,
      })
      .then((res) => setEligibleAgents(res?.agents || []))
      .catch(() => {});
  }, [isModalOpen, formData.parcel_id, selectedOrganizationId, agentAvailabilityFilter, agentSearch]);

  const activeAssignedParcelIds = useMemo(
    () =>
      new Set(
        assignments
          .filter((a) => a.status === 'ASSIGNED' || a.status === 'IN_PROGRESS')
          .map((a) => a.parcel_id),
      ),
    [assignments],
  );

  const assignableParcels = useMemo(() => {
    const q = parcelSearch.trim().toLowerCase();
    return parcels.filter((p) => {
      if (
        p.delivery_status === 'DELIVERED' ||
        p.delivery_status === 'CANCELLED' ||
        p.delivery_status === 'RETURNED_TO_SENDER'
      ) {
        return false;
      }
      if (activeAssignedParcelIds.has(p.id)) {
        return false;
      }
      if (!q) return true;
      return (
        (p.tracking_number || '').toLowerCase().includes(q) ||
        (p.sender_city || '').toLowerCase().includes(q) ||
        (p.receiver_city || '').toLowerCase().includes(q) ||
        (p.receiver_name || '').toLowerCase().includes(q)
      );
    });
  }, [parcels, activeAssignedParcelIds, parcelSearch]);

  const selectedParcel = useMemo(
    () => parcels.find((p) => p.id === Number(formData.parcel_id)) || null,
    [parcels, formData.parcel_id],
  );

  const parcelBranchId = useMemo(() => {
    if (!selectedParcel) return null;
    return (
      suggestions?.branch_id ||
      (selectedParcel.delivery_status === 'AT_DESTINATION_BRANCH' ||
      selectedParcel.delivery_status === 'AT_DESTINATION_HUB' ||
      selectedParcel.delivery_status === 'DELIVERY_FAILED'
        ? selectedParcel.dest_branch_id
        : selectedParcel.origin_branch_id)
    );
  }, [selectedParcel, suggestions?.branch_id]);

  const parcelOrgId = useMemo(() => {
    if (!parcelBranchId) return selectedOrganizationId || null;
    return branches.find((b) => b.id === parcelBranchId)?.organization_id || selectedOrganizationId || null;
  }, [branches, parcelBranchId, selectedOrganizationId]);

  const scopedVehicles = useMemo(() => {
    const avail = vehicles.filter((v) => v.status === 'AVAILABLE' && v.is_active !== false);
    if (!selectedParcel) return avail;
    const sameOrg = parcelOrgId ? avail.filter((v) => v.organization_id === parcelOrgId) : avail;
    const base = sameOrg.length > 0 ? sameOrg : avail;
    return [...base].sort((a, b) => {
      const aBranch = a.branch_id === parcelBranchId ? 0 : 1;
      const bBranch = b.branch_id === parcelBranchId ? 0 : 1;
      return aBranch - bBranch;
    });
  }, [vehicles, selectedParcel, parcelOrgId, parcelBranchId]);

  const scopedEmployees = useMemo(() => {
    if (!selectedParcel) return employees;
    const sameOrg = parcelOrgId ? employees.filter((emp) => emp.organization_id === parcelOrgId) : employees;
    const base = sameOrg.length > 0 ? sameOrg : employees;
    return [...base].sort((a, b) => {
      const aBranch = a.branch_id === parcelBranchId ? 0 : 1;
      const bBranch = b.branch_id === parcelBranchId ? 0 : 1;
      return aBranch - bBranch;
    });
  }, [employees, selectedParcel, parcelOrgId, parcelBranchId]);

  const handleParcelSelect = async (parcelIdStr: string) => {
    const parcelObj = parcels.find((p) => p.id === Number(parcelIdStr)) || null;
    const defaultType = inferDefaultAssignmentType(parcelObj);
    setFormError(null);
    setFormData((prev) => ({
      ...prev,
      parcel_id: parcelIdStr,
      employee_id: '',
      vehicle_id: '',
      assignment_type: defaultType,
    }));
    if (!parcelIdStr) {
      setSuggestions(null);
      return;
    }
    const pid = parseInt(parcelIdStr, 10);
    setSuggestionsLoading(true);
    try {
      const res = await assignmentApi.getSuggestions(pid);
      setSuggestions(res);
      const topEmp = res.suggested_employees.find((emp) => emp.is_available);
      const topVeh = res.suggested_vehicles.find((veh) => veh.fits_capacity);
      setFormData((prev) => ({
        ...prev,
        assignment_type: (res.recommended_assignment_type as string) || prev.assignment_type,
        employee_id: topEmp ? topEmp.employee_id.toString() : '',
        vehicle_id: topVeh ? topVeh.vehicle_id.toString() : '',
      }));
    } catch (err) {
      console.error('Failed to load dispatch suggestions', err);
      setSuggestions(null);
    } finally {
      setSuggestionsLoading(false);
    }
  };

  const resetCreateModal = () => {
    setIsModalOpen(false);
    setSuggestions(null);
    setFormError(null);
    setParcelSearch('');
    setFormData({
      parcel_id: '',
      employee_id: '',
      vehicle_id: '',
      assignment_type: 'PICKUP',
      notes: '',
    });
  };

  const handleCreateAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!formData.parcel_id || !formData.employee_id) {
      setFormError('Please select both an unassigned parcel and a delivery agent.');
      return;
    }
    setSubmitting(true);
    try {
      const created = await assignmentApi.create({
        parcel_id: parseInt(formData.parcel_id, 10),
        employee_id: parseInt(formData.employee_id, 10),
        vehicle_id: formData.vehicle_id ? parseInt(formData.vehicle_id, 10) : undefined,
        assignment_type: formData.assignment_type,
        notes: formData.notes.trim() || undefined,
      });
      setPageNotice(
        `Assigned ${created.tracking_number || `Parcel #${created.parcel_id}`} to ${created.employee_name || `Agent #${created.employee_id}`} (${created.assignment_type}).`,
      );
      resetCreateModal();
      loadData();
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to create delivery assignment.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdateStatus = async (id: number, status: string) => {
    setPageError(null);
    setPageNotice(null);
    try {
      const updated = await assignmentApi.updateStatus(id, status);
      setPageNotice(
        `Updated Assignment ASN-${updated.id.toString().padStart(4, '0')} to ${updated.status}.`,
      );
      loadData();
    } catch (err: any) {
      setPageError(formatApiError(err, 'Failed to update assignment status.'));
    }
  };

  const handleOpenCancelModal = (id: number) => {
    setAssignmentToCancel(id);
    setCancelReason('');
    setCancelError(null);
    setCancelModalOpen(true);
  };

  const handleConfirmCancel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignmentToCancel || !cancelReason.trim()) return;
    setCancelling(true);
    setCancelError(null);
    try {
      await assignmentApi.cancel(assignmentToCancel, cancelReason.trim());
      setPageNotice(`Cancelled Assignment ASN-${assignmentToCancel.toString().padStart(4, '0')} and restored resources.`);
      setCancelModalOpen(false);
      setAssignmentToCancel(null);
      setCancelReason('');
      loadData();
    } catch (err: any) {
      setCancelError(formatApiError(err, 'Failed to cancel assignment.'));
    } finally {
      setCancelling(false);
    }
  };

  const isStaff = user?.role !== 'DELIVERY_AGENT' && user?.role !== 'CUSTOMER';

  const filteredAssignments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return assignments.filter((a) => {
      if (statusFilter && a.status !== statusFilter) return false;
      if (!q) return true;
      return (
        (a.tracking_number || '').toLowerCase().includes(q) ||
        (a.employee_name || '').toLowerCase().includes(q) ||
        (a.vehicle_number || '').toLowerCase().includes(q) ||
        `asn-${a.id.toString().padStart(4, '0')}`.includes(q)
      );
    });
  }, [assignments, searchQuery, statusFilter]);

  const inProgressCount = assignments.filter((a) => a.status === 'IN_PROGRESS').length;
  const assignedCount = assignments.filter((a) => a.status === 'ASSIGNED').length;
  const completedCount = assignments.filter((a) => a.status === 'COMPLETED').length;

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Delivery Assignments"
        badge="LAST-MILE & PICKUP"
        subtitle="Dispatch consignments to delivery agents, pair with fleet vehicles, and monitor live route execution."
        actions={
          isStaff ? (
            <button
              onClick={() => setIsModalOpen(true)}
              className="px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs shadow-xs flex items-center gap-2 transition-transform active:translate-y-0.5"
            >
              <Plus className="w-4 h-4" />
              <span>Create Assignment</span>
            </button>
          ) : undefined
        }
      />

      {/* Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Total Runs"
          value={assignments.length}
          subtext="Lifetime dispatches"
        />
        <MetricCard
          label="Pending Dispatch"
          value={assignedCount}
          subtext="Awaiting courier pickup"
          accent="primary"
        />
        <MetricCard
          label="Active En-Route"
          value={inProgressCount}
          subtext="In transit to consignee"
          accent="amber"
        />
        <MetricCard
          label="Delivered Today"
          value={completedCount}
          subtext="Completed consignments"
          accent="emerald"
        />
      </div>

      {isStaff && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 gap-1">
              <button
                type="button"
                onClick={() => setActiveDispatchTab('MANUAL')}
                className={`px-3.5 py-2 rounded-lg text-xs font-semibold cursor-pointer ${
                  activeDispatchTab === 'MANUAL' ? 'bg-[#1558C9] text-white' : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                Manual Assignments
              </button>
              <button
                type="button"
                onClick={() => setActiveDispatchTab('AUTO_DISPATCH')}
                className={`px-3.5 py-2 rounded-lg text-xs font-semibold cursor-pointer ${
                  activeDispatchTab === 'AUTO_DISPATCH' ? 'bg-[#1558C9] text-white' : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                Auto Dispatch (GPFD)
              </button>
            </div>
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-mono font-bold bg-[#030407] text-[#D4FF24] border border-slate-800">
              {isManualMode ? 'MANUAL WORKFLOW MODE (DEFAULT)' : 'AUTO DISPATCH ENABLED'}
            </span>
          </div>

          {activeDispatchTab === 'MANUAL' && opsCenter && (
            <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-3.5 space-y-2">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-mono font-bold uppercase text-[var(--accent)]">
                  Manual Operations Center — Live Stage Queues
                </span>
                <span className="text-[var(--ink-muted)] font-mono">
                  Click any parcel in table or use Create Assignment
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {[
                  ['Pending Review', opsCenter.counts.pending_review],
                  ['Pickup Unassigned', opsCenter.counts.awaiting_pickup_assignment],
                  ['Pickup Declined', opsCenter.counts.pickup_declined],
                  ['Origin Receiving', opsCenter.counts.awaiting_origin_receiving],
                  ['Sorting Queue', opsCenter.counts.awaiting_sorting],
                  ['Vehicle / Manifest', opsCenter.counts.awaiting_vehicle_allocation],
                  ['Loading Scan', opsCenter.counts.awaiting_loading],
                  ['In-Transit', opsCenter.counts.in_transit_manifests],
                  ['Dest Receiving', opsCenter.counts.awaiting_dest_receiving],
                  ['Last-Mile Queue', opsCenter.counts.awaiting_last_mile_assignment],
                  ['Receiver POD', opsCenter.counts.awaiting_receiver_confirmation],
                  ['Exceptions', opsCenter.counts.open_exceptions],
                ].map(([label, count]) => (
                  <span
                    key={String(label)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
                      Number(count) > 0
                        ? 'bg-blue-50/70 border-blue-200 text-slate-900'
                        : 'bg-slate-50 border-slate-200 text-slate-500'
                    }`}
                  >
                    <span>{label}</span>
                    <span className="font-mono font-bold px-1.5 py-0.2 rounded bg-white border border-slate-200 text-[10px]">
                      {count}
                    </span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {pageNotice && (
        <div role="status" className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
            <span>{pageNotice}</span>
          </div>
          <button type="button" onClick={() => setPageNotice(null)} className="underline text-[11px] cursor-pointer">
            Dismiss
          </button>
        </div>
      )}
      {pageError && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{pageError}</span>
        </div>
      )}

      {isStaff && openExceptions.length > 0 && (
        <div className="p-4 rounded-2xl bg-amber-50/80 border border-amber-300 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
              <AlertTriangle className="w-4 h-4 text-amber-700" />
              <span>Operational Dispatch Exceptions ({openExceptions.length})</span>
            </div>
          </div>
          <div className="space-y-1.5">
            {openExceptions.slice(0, 5).map((exc) => (
              <div
                key={exc.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-white border border-amber-200 text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-900">{exc.title}</span>
                  <span className="ml-2 text-slate-600">{exc.description}</span>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const note = window.prompt('Resolution notes:', 'Resolved via manual assignment');
                    if (!note) return;
                    try {
                      await lifecycleApi.resolveException(exc.id, note);
                      await loadData();
                    } catch (err: any) {
                      setPageError(formatApiError(err, 'Failed to resolve exception.'));
                    }
                  }}
                  className="px-2.5 py-1 rounded bg-slate-900 text-white text-[11px] font-semibold cursor-pointer"
                >
                  Resolve
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {isStaff && activeDispatchTab === 'AUTO_DISPATCH' ? (
        <GpfdManagerDispatchTab
          employees={employees}
          vehicles={vehicles}
          parcels={parcels}
          onRefreshParent={loadData}
        />
      ) : (
      <div className="space-y-3">
        <div className="bg-[var(--surface)] p-3.5 rounded-2xl border border-[var(--border)] flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2.5 flex-1">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-3.5 h-3.5 text-stone-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search assignment #, tracking #, agent, or vehicle..."
                className="w-full pl-8 pr-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--bg)] text-xs"
              />
            </div>
            <select
              aria-label="Filter assignment status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--bg)] text-xs"
            >
              <option value="">All Statuses</option>
              <option value="ASSIGNED">Assigned</option>
              <option value="IN_PROGRESS">In Progress</option>
              <option value="COMPLETED">Completed</option>
              <option value="CANCELLED">Cancelled</option>
              <option value="FAILED">Failed</option>
            </select>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="px-3 py-2 rounded-xl border border-[var(--border)] hover:bg-[var(--bg)] text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

      <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] uppercase font-mono font-bold tracking-wider">
                <th className="py-3.5 px-6">Assignment #</th>
                <th className="py-3.5 px-4">Tracking Number</th>
                <th className="py-3.5 px-4">Assigned Agent</th>
                <th className="py-3.5 px-4">Vehicle Used</th>
                <th className="py-3.5 px-4">Type &amp; Source</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-6 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DDD3C5]/50 font-medium">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-stone-400 font-mono">
                    Loading assignments...
                  </td>
                </tr>
              ) : filteredAssignments.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-stone-500 font-medium">
                    No active assignments match your filter.
                  </td>
                </tr>
              ) : (
                filteredAssignments.map((a) => (
                  <tr key={a.id} className="hover:bg-[var(--bg)]/40 transition-colors">
                    <td className="py-4 px-6 font-mono font-bold text-[var(--ink)]">
                      ASN-{a.id.toString().padStart(4, '0')}
                    </td>
                    <td className="py-4 px-4 font-mono font-bold text-[var(--accent)]">
                      <div>{a.tracking_number || `Parcel #${a.parcel_id}`}</div>
                      <div className="text-[10px] text-stone-500 font-normal font-sans">
                        {[a.company_name, a.branch_name || a.branch_code, a.parcel_status].filter(Boolean).join(' · ')}
                      </div>
                    </td>
                    <td className="py-4 px-4 text-[var(--ink)] font-semibold">
                      <div className="flex items-center gap-1.5">
                        <User className="w-3.5 h-3.5 text-stone-400" />
                        <span>
                          {a.employee_name || `Agent #${a.employee_id}`}
                          {a.employee_code ? ` (${a.employee_code})` : ''}
                        </span>
                      </div>
                      {a.assigned_by_name && (
                        <div className="text-[10px] text-stone-500 font-normal mt-0.5">
                          Assigned by: {a.assigned_by_name}
                        </div>
                      )}
                    </td>
                    <td className="py-4 px-4 text-stone-600">
                      {a.vehicle_number ? (
                        <span className="font-mono bg-blue-50 text-[var(--ink)] px-2 py-0.5 rounded text-[11px] border border-[var(--border)]">
                          {a.vehicle_number}
                        </span>
                      ) : (
                        <span className="text-stone-400">Self / Standard</span>
                      )}
                    </td>
                    <td className="py-4 px-4 text-stone-600 font-mono">
                      <div>{a.assignment_type}</div>
                      <span
                        className={`inline-block mt-0.5 px-1.5 py-0.5 rounded text-[9px] font-bold ${
                          a.assignment_source === 'AUTO_DISPATCH'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {a.assignment_source === 'AUTO_DISPATCH' ? 'AUTO GPFD' : 'MANUAL'}
                      </span>
                    </td>
                    <td className="py-4 px-4">
                      <Badge status={a.status} />
                    </td>
                    <td className="py-4 px-6 text-right space-x-2 whitespace-nowrap">
                      {a.status === 'ASSIGNED' && user?.id === a.employee_id && (
                        <>
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await lifecycleApi.acceptAssignment(a.id);
                                setPageNotice(`Accepted Assignment ASN-${a.id.toString().padStart(4, '0')}.`);
                                loadData();
                              } catch (err: any) {
                                setPageError(formatApiError(err, 'Failed to accept assignment.'));
                              }
                            }}
                            className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-[11px] cursor-pointer"
                          >
                            Accept
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              const reason = window.prompt('Reason for declining assignment:');
                              if (!reason) return;
                              try {
                                await lifecycleApi.declineAssignment(a.id, reason);
                                setPageNotice(`Declined Assignment ASN-${a.id.toString().padStart(4, '0')}. Manager notified.`);
                                loadData();
                              } catch (err: any) {
                                setPageError(formatApiError(err, 'Failed to decline assignment.'));
                              }
                            }}
                            className="px-2.5 py-1 rounded-lg bg-rose-50 text-rose-700 border border-rose-300 hover:bg-rose-100 font-semibold text-[11px] cursor-pointer"
                          >
                            Decline
                          </button>
                        </>
                      )}
                      {a.status === 'ASSIGNED' && (
                        <button
                          onClick={() => handleUpdateStatus(a.id, 'IN_PROGRESS')}
                          className="px-2.5 py-1 rounded-lg bg-blue-50 hover:border-[var(--accent)] border border-[var(--border)] text-[var(--ink)] font-semibold text-[11px] transition-colors cursor-pointer"
                        >
                          Start Run
                        </button>
                      )}
                      {a.status === 'IN_PROGRESS' && (
                        <button
                          onClick={() => handleUpdateStatus(a.id, 'COMPLETED')}
                          className="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-300 hover:bg-emerald-100 font-semibold text-[11px] transition-colors cursor-pointer"
                        >
                          {a.assignment_type === 'PICKUP' ? 'Mark Picked Up' : 'Mark Delivered'}
                        </button>
                      )}
                      {(a.status === 'ASSIGNED' || a.status === 'IN_PROGRESS') && isStaff && (
                        <button
                          onClick={() => handleOpenCancelModal(a.id)}
                          className="px-2.5 py-1 rounded-lg bg-rose-50 text-rose-700 border border-rose-300 hover:bg-rose-100 font-semibold text-[11px] transition-colors inline-flex items-center gap-1 cursor-pointer"
                        >
                          <XCircle className="w-3 h-3" />
                          <span>Cancel Run</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
      </div>
      )}

      {/* Create Assignment Modal */}
      <Modal isOpen={isModalOpen} onClose={resetCreateModal} title="Assign Parcel to Delivery Agent">
        <form onSubmit={handleCreateAssignment} className="space-y-4">
          {formError && (
            <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{formError}</span>
            </div>
          )}

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)]">
                Select Consignment *
              </label>
              <span className="text-[10px] font-mono text-stone-500">
                {assignableParcels.length} ready for dispatch
              </span>
            </div>
            <input
              type="text"
              value={parcelSearch}
              onChange={(e) => setParcelSearch(e.target.value)}
              placeholder="Filter tracking #, receiver, or city..."
              className="w-full px-3 py-1.5 mb-2 border rounded-xl text-xs bg-[var(--bg)]"
            />
            <select
              required
              aria-label="Select Consignment"
              value={formData.parcel_id}
              onChange={(e) => handleParcelSelect(e.target.value)}
              className="w-full px-3 py-2 border rounded-xl text-xs"
            >
              <option value="">Select parcel tracking number...</option>
              {assignableParcels.map((p) => (
                <option key={p.id} value={p.id}>
                  [{p.delivery_status}] {p.tracking_number} — {p.sender_city} → {p.receiver_city} ({p.weight_kg} kg)
                </option>
              ))}
            </select>
            {assignableParcels.length === 0 && (
              <p className="text-[11px] text-amber-700 mt-1">
                No unassigned active consignments found in the current scope.
              </p>
            )}
          </div>

          {suggestionsLoading && (
            <div className="p-3 bg-[var(--color-accent-50)]/50 rounded-xl text-xs text-[var(--color-accent)] flex items-center gap-2 animate-pulse">
              <Sparkles className="w-4 h-4 animate-spin" />
              <span>Analyzing dispatch workload and capacity recommendations...</span>
            </div>
          )}

          {suggestions && (
            <div className="bg-[var(--color-accent-50)] border border-[var(--color-line)]/80 rounded-xl p-3.5 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-indigo-950 flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                  Dispatch Intelligence: {suggestions.branch_name}
                </span>
                <span className="text-[11px] font-semibold text-[var(--color-accent)]">
                  Parcel: {suggestions.parcel_weight_kg} kg
                </span>
              </div>
              <p className="text-[11px] text-[var(--color-ink-2)] font-medium">
                {suggestions.summary_recommendation}
              </p>
              {suggestions.active_dispatch_status &&
                suggestions.active_dispatch_status !== 'ASSIGNED' &&
                suggestions.active_dispatch_status !== 'CANCELLED' && (
                <div className="p-2 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-[11px]">
                  Parallel GPFD Auto-Dispatch is currently <strong>{suggestions.active_dispatch_status}</strong>. Manual assignment will override and close open GPFD offers cleanly.
                </div>
              )}

              {suggestions.suggested_employees.length > 0 && (
                <div className="space-y-1 pt-1">
                  <p className="text-[10px] uppercase font-bold text-[var(--color-ink-3)] tracking-wider">Recommended Delivery Agents</p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {suggestions.suggested_employees.slice(0, 2).map((emp) => (
                      <button
                        type="button"
                        key={emp.employee_id}
                        onClick={() => setFormData((prev) => ({ ...prev, employee_id: emp.employee_id.toString() }))}
                        className={`p-2 rounded-lg text-left border transition-all cursor-pointer ${
                          formData.employee_id === emp.employee_id.toString()
                            ? 'bg-indigo-100 border-indigo-400 font-bold text-[var(--color-ink)] shadow-2xs'
                            : 'bg-[var(--color-surface)] border-[var(--color-line)] text-[var(--color-ink)]'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-xs">{emp.full_name}</span>
                          <span className="text-[10px] text-[var(--color-accent)] font-mono">Score {emp.score}</span>
                        </div>
                        <p className="text-[10px] text-[var(--color-ink-3)] mt-0.5">{emp.explanation}</p>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {suggestions.suggested_vehicles.length > 0 && (
                <div className="space-y-1 pt-1">
                  <p className="text-[10px] uppercase font-bold text-[var(--color-ink-3)] tracking-wider">Fleet Payload Capacity Fit</p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {suggestions.suggested_vehicles.slice(0, 2).map((v) => (
                      <button
                        type="button"
                        key={v.vehicle_id}
                        disabled={!v.fits_capacity}
                        onClick={() => setFormData((prev) => ({ ...prev, vehicle_id: v.vehicle_id.toString() }))}
                        className={`p-2 rounded-lg text-left border transition-all cursor-pointer disabled:opacity-50 ${
                          formData.vehicle_id === v.vehicle_id.toString()
                            ? 'bg-indigo-100 border-indigo-400 font-bold text-[var(--color-ink)] shadow-2xs'
                            : 'bg-[var(--color-surface)] border-[var(--color-line)] text-[var(--color-ink)]'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-xs font-mono">{v.vehicle_number}</span>
                          <span className="text-[10px] text-emerald-600 font-semibold">{v.weight_utilization_pct}% load</span>
                        </div>
                        <p className="text-[10px] text-[var(--color-ink-3)] mt-0.5">{v.explanation}</p>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)]">Select Delivery Agent *</label>
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={agentSearch}
                  onChange={(e) => setAgentSearch(e.target.value)}
                  placeholder="Filter name / ID / city..."
                  className="px-2 py-1 border rounded-lg text-[11px] w-36"
                />
                <select
                  aria-label="Filter agent availability"
                  value={agentAvailabilityFilter}
                  onChange={(e) => setAgentAvailabilityFilter(e.target.value)}
                  className="px-2 py-1 border rounded-lg text-[11px]"
                >
                  <option value="">All Status</option>
                  <option value="AVAILABLE">Available Only</option>
                </select>
              </div>
            </div>
            <select
              required
              aria-label="Select Delivery Agent"
              value={formData.employee_id}
              onChange={(e) => setFormData({ ...formData, employee_id: e.target.value })}
              className="w-full px-3 py-2 border rounded-xl text-xs"
            >
              <option value="">Select delivery agent...</option>
              {(eligibleAgents.length > 0 ? eligibleAgents : scopedEmployees).map((item: any) => {
                const empId = item.employee_id ?? item.id;
                const label = item.display_label
                  ? `${item.display_label} · ${item.branch_name || item.city || ''} · ${item.availability_status || 'AVAILABLE'} · ${item.active_workload ?? 0} active${
                      item.distance_to_sender_km != null ? ` · ${item.distance_to_sender_km}km` : ''
                    }${item.ml_predicted_pickup_eta_min != null ? ` · ~${Math.round(item.ml_predicted_pickup_eta_min)}m ETA` : ''}${
                      item.ml_recommendation_score != null ? ` · Match ${Math.round(item.ml_recommendation_score)}` : ''
                    }`
                  : `${item.full_name} (${item.availability_status || 'AVAILABLE'}) — ${item.email}`;
                return (
                  <option key={empId} value={empId}>
                    {label}
                  </option>
                );
              })}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Fleet Vehicle (Optional)</label>
              <select
                aria-label="Select Fleet Vehicle"
                value={formData.vehicle_id}
                onChange={(e) => setFormData({ ...formData, vehicle_id: e.target.value })}
                className="w-full px-3 py-2 border rounded-xl text-xs"
              >
                <option value="">No vehicle / Agent default</option>
                {scopedVehicles.map((v) => {
                  const overweight = selectedParcel ? v.max_weight_kg < selectedParcel.weight_kg : false;
                  return (
                    <option key={v.id} value={v.id} disabled={overweight}>
                      {v.vehicle_number} ({v.vehicle_type} · {v.max_weight_kg}kg){overweight ? ' [Overweight]' : ''}
                    </option>
                  );
                })}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Assignment Type *</label>
              <select
                aria-label="Assignment Type"
                value={formData.assignment_type}
                onChange={(e) => setFormData({ ...formData, assignment_type: e.target.value })}
                className="w-full px-3 py-2 border rounded-xl text-xs"
              >
                <option value="PICKUP">Doorstep Pickup</option>
                <option value="LAST_MILE">Last Mile Delivery</option>
                <option value="TRANSFER">Inter-Branch Trunk Transfer</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Dispatcher Instructions</label>
            <textarea
              rows={2}
              value={formData.notes}
              onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
              placeholder="e.g. Call customer 10 mins prior to pickup or delivery"
              className="w-full px-3 py-2 border rounded-xl text-xs"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-[var(--color-accent)] hover:bg-[var(--color-accent-600)] text-white font-bold text-xs shadow-md mt-4 cursor-pointer disabled:opacity-50"
          >
            {submitting ? 'Assigning Consignment...' : 'Confirm Assignment & Dispatch'}
          </button>
        </form>
      </Modal>

      {/* Cancel Assignment Modal */}
      <Modal
        isOpen={cancelModalOpen}
        onClose={() => { setCancelModalOpen(false); setAssignmentToCancel(null); setCancelError(null); }}
        title="Cancel Delivery Assignment"
      >
        <form onSubmit={handleConfirmCancel} className="space-y-4">
          {cancelError && (
            <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{cancelError}</span>
            </div>
          )}
          <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800 flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Cancelling will release assigned fleet resources</p>
              <p className="text-[11px] text-amber-700 mt-0.5">
                The parcel will revert to the branch queue, and the fleet vehicle status will be restored to Available.
              </p>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">
              Cancellation Reason *
            </label>
            <textarea
              required
              rows={3}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Provide a clear operational reason (e.g., Delivery vehicle breakdown, Route rescheduling requested)..."
              className="w-full px-3 py-2 border rounded-xl text-xs"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => { setCancelModalOpen(false); setAssignmentToCancel(null); setCancelError(null); }}
              className="px-4 py-2 border border-[var(--color-line)] rounded-xl text-xs font-medium text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] cursor-pointer"
            >
              Dismiss
            </button>
            <button
              type="submit"
              disabled={cancelling || !cancelReason.trim()}
              className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs shadow-sm disabled:opacity-50 cursor-pointer"
            >
              {cancelling ? 'Cancelling...' : 'Confirm Cancellation'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

