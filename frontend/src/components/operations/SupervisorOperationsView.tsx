import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Building2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Truck,
  UserCheck,
  X,
} from 'lucide-react';
import { agentOpsApi, formatApiError, SupervisorOverviewFilters } from '../../api';
import { Badge } from '../Badge';

interface SupervisorOperationsViewProps {
  overview: any;
  filters: SupervisorOverviewFilters;
  onChangeFilters: (next: SupervisorOverviewFilters) => void;
  onRefresh: () => Promise<void> | void;
  selectedOrganizationId?: number;
}

export const SupervisorOperationsView: React.FC<SupervisorOperationsViewProps> = ({
  overview,
  filters,
  onChangeFilters,
  onRefresh,
  selectedOrganizationId,
}) => {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [agentDetail, setAgentDetail] = useState<any | null>(null);

  const [overrideModal, setOverrideModal] = useState<{
    parcelId: number;
    trackingNumber: string;
    defaultAction: 'ASSIGN' | 'REASSIGN' | 'REASSIGN_VEHICLE' | 'CANCEL' | 'RESCHEDULE';
    defaultAgentId?: number;
  } | null>(null);
  const [overrideAction, setOverrideAction] = useState<'ASSIGN' | 'REASSIGN' | 'REASSIGN_VEHICLE' | 'CANCEL' | 'RESCHEDULE'>('ASSIGN');
  const [overrideAgentId, setOverrideAgentId] = useState('');
  const [overrideVehicleId, setOverrideVehicleId] = useState('');
  const [overrideReason, setOverrideReason] = useState('');
  const [overrideRescheduleAt, setOverrideRescheduleAt] = useState('');
  const [overrideBusy, setOverrideBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const metrics = overview?.metrics || {};
  const agents = overview?.agents || [];
  const pagination = overview?.pagination || { page: 1, page_size: 25, total: 0 };
  const unassignedQueue = overview?.unassigned_queue || [];
  const hubWorkload = overview?.hub_workload || [];
  const platformHealth = overview?.platform_health || null;
  const totalPages = Math.max(1, Math.ceil((pagination.total || 0) / (pagination.page_size || 25)));

  const openAgentDrawer = async (agentId: number) => {
    setDrawerOpen(true);
    setDrawerLoading(true);
    try {
      const detail = await agentOpsApi.getAgentDetail(agentId, selectedOrganizationId);
      setAgentDetail(detail);
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to load agent operational profile') });
      setDrawerOpen(false);
    } finally {
      setDrawerLoading(false);
    }
  };

  const openOverride = (opts: {
    parcelId: number;
    trackingNumber: string;
    defaultAction: 'ASSIGN' | 'REASSIGN' | 'REASSIGN_VEHICLE' | 'CANCEL' | 'RESCHEDULE';
    defaultAgentId?: number;
  }) => {
    setOverrideModal(opts);
    setOverrideAction(opts.defaultAction);
    setOverrideAgentId(opts.defaultAgentId ? String(opts.defaultAgentId) : '');
    setOverrideVehicleId('');
    setOverrideReason('');
    setOverrideRescheduleAt('');
  };

  const handleOverrideSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!overrideModal) return;
    if (overrideReason.trim().length < 5) {
      setFeedback({ type: 'err', text: 'Audit reason is mandatory (minimum 5 characters).' });
      return;
    }
    setOverrideBusy(true);
    setFeedback(null);
    try {
      const res = await agentOpsApi.submitOverride({
        action: overrideAction,
        parcel_id: overrideModal.parcelId,
        employee_id: overrideAgentId ? Number(overrideAgentId) : undefined,
        vehicle_id: overrideVehicleId ? Number(overrideVehicleId) : undefined,
        reason: overrideReason.trim(),
        reschedule_at: overrideRescheduleAt ? new Date(overrideRescheduleAt).toISOString() : undefined,
        organization_id: selectedOrganizationId,
      });
      setFeedback({
        type: 'ok',
        text: `Override ${res.action} applied cleanly (Audit #${res.assignment_id || res.parcel_id}).`,
      });
      setOverrideModal(null);
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Override blocked or invalid') });
    } finally {
      setOverrideBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {feedback && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            feedback.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-red-50 border-red-200 text-red-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Supervisor Queue & Agent Summary KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {[
          { label: 'Agents Active / Total', val: `${metrics.active_agents ?? 0} / ${metrics.total_agents ?? 0}` },
          { label: 'Available Now', val: metrics.available_agents ?? 0 },
          { label: 'Pending Pickups', val: metrics.pending_pickup_requests ?? 0 },
          { label: 'Awaiting Linehaul', val: metrics.awaiting_transportation ?? 0 },
          { label: 'Active Trips', val: metrics.active_transportation_trips ?? 0 },
          { label: 'Delayed / Overdue', val: `${metrics.delayed_consignments ?? 0} / ${metrics.overdue_assignments ?? 0}` },
        ].map((k) => (
          <div key={k.label} className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3.5 shadow-xs">
            <div className="text-[11px] text-[var(--ink-muted)]">{k.label}</div>
            <div className="mt-1 text-lg font-bold font-mono text-[var(--ink)]">{k.val}</div>
          </div>
        ))}
      </div>

      {/* Filters & Server-Paginated Agent Monitoring Table */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <UserCheck className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">
              Agent & Driver Operations Roster ({pagination.total ?? agents.length})
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={filters.search || ''}
                onChange={(e) => onChangeFilters({ ...filters, search: e.target.value, page: 1 })}
                placeholder="Search agent, code, vehicle..."
                className="pl-8 pr-3 py-1.5 min-h-[38px] rounded-lg border border-[var(--border)] text-xs"
              />
            </div>
            <select
              value={filters.role_filter || ''}
              onChange={(e) => onChangeFilters({ ...filters, role_filter: e.target.value || undefined, page: 1 })}
              className="min-h-[38px] rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs"
            >
              <option value="">All Operational Roles</option>
              <option value="PICKUP_AGENT">Pickup Agent</option>
              <option value="DELIVERY_AGENT">Delivery Agent</option>
              <option value="LINEHAUL_DRIVER">Linehaul Driver</option>
              <option value="HYBRID_AGENT">Hybrid Agent</option>
            </select>
            <select
              value={filters.availability_filter || ''}
              onChange={(e) => onChangeFilters({ ...filters, availability_filter: e.target.value || undefined, page: 1 })}
              className="min-h-[38px] rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs"
            >
              <option value="">All Availability</option>
              <option value="AVAILABLE">Available</option>
              <option value="BUSY">Busy / On Trip</option>
              <option value="UNAVAILABLE">Unavailable</option>
              <option value="OFFLINE">Offline</option>
            </select>
            <select
              value={filters.sort_by || 'workload'}
              onChange={(e) => onChangeFilters({ ...filters, sort_by: e.target.value, page: 1 })}
              className="min-h-[38px] rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs"
            >
              <option value="workload">Sort: Active Workload</option>
              <option value="name">Sort: Agent Name</option>
              <option value="availability">Sort: Availability</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-[var(--border)] text-[11px] uppercase font-mono text-[var(--ink-3)]">
                <th className="py-2.5 pr-3">Agent</th>
                <th className="py-2.5 pr-3">Role / Branch</th>
                <th className="py-2.5 pr-3">Duty & Availability</th>
                <th className="py-2.5 pr-3">Vehicle & Remaining Cap</th>
                <th className="py-2.5 pr-3">Workload</th>
                <th className="py-2.5 pr-3">GPS Freshness</th>
                <th className="py-2.5 text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {agents.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-[var(--ink-muted)]">
                    No agents match current filters.
                  </td>
                </tr>
              ) : (
                agents.map((ag: any) => (
                  <tr key={ag.agent_id} className="hover:bg-[var(--surface-2)]/50">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[var(--ink)]">{ag.full_name}</div>
                      <div className="font-mono text-[11px] text-[var(--ink-3)]">{ag.employee_code}</div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <div>{(ag.agent_role || 'DELIVERY_AGENT').replace(/_/g, ' ')}</div>
                      <div className="text-[11px] text-[var(--ink-muted)]">{ag.branch_name || 'Unassigned Branch'}</div>
                    </td>
                    <td className="py-2.5 pr-3 space-y-1">
                      <Badge status={ag.availability_state || 'OFFLINE'} />
                      <div className="text-[11px] text-[var(--ink-muted)]">
                        {ag.duty_status ? 'On Shift' : 'Off Shift'}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3">
                      {ag.vehicle_number ? (
                        <div>
                          <div className="font-mono font-semibold">{ag.vehicle_number}</div>
                          <div className="text-[11px] text-[var(--ink-muted)]">
                            {ag.remaining_weight_kg != null ? `${Number(ag.remaining_weight_kg).toFixed(1)} kg free` : ag.vehicle_type}
                          </div>
                        </div>
                      ) : (
                        <span className="text-[var(--ink-3)]">No vehicle</span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 font-mono">
                      <div>{ag.active_assignment_count} active</div>
                      <div className="text-[11px] text-[var(--ink-muted)]">
                        {ag.pending_pickups}P · {ag.pending_deliveries}D
                      </div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`inline-block px-2 py-0.5 rounded-full text-[11px] font-mono ${
                          ag.gps_freshness?.status === 'LIVE'
                            ? 'bg-emerald-50 text-emerald-700'
                            : ag.gps_freshness?.status === 'RECENT'
                              ? 'bg-blue-50 text-blue-700'
                              : ag.gps_freshness?.status === 'STALE'
                                ? 'bg-amber-50 text-amber-800'
                                : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {ag.gps_freshness?.label || 'GPS Unavailable'}
                      </span>
                    </td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => openAgentDrawer(ag.agent_id)}
                        className="px-3 py-1.5 rounded-lg border border-[var(--border)] font-semibold hover:bg-[#030407] hover:text-[#D4FF24] transition cursor-pointer"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="flex items-center justify-between pt-2 border-t border-[var(--border)] text-xs">
          <span className="text-[var(--ink-muted)]">
            Page {pagination.page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={pagination.page <= 1}
              onClick={() => onChangeFilters({ ...filters, page: Math.max(1, (pagination.page || 1) - 1) })}
              className="px-2.5 py-1 rounded-lg border border-[var(--border)] disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              disabled={pagination.page >= totalPages}
              onClick={() => onChangeFilters({ ...filters, page: (pagination.page || 1) + 1 })}
              className="px-2.5 py-1 rounded-lg border border-[var(--border)] disabled:opacity-40 cursor-pointer"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Unassigned Shipment Queue + Reason Codes */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            Unassigned Consignment Escalation Queue ({unassignedQueue.length})
          </h3>
          <Link to="/assignments" className="text-xs font-semibold text-[#1558C9] hover:underline">
            Open Full Dispatch Center
          </Link>
        </div>

        {unassignedQueue.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)]">All eligible shipments in scope have active assignments.</p>
        ) : (
          <div className="divide-y divide-[var(--border)]">
            {unassignedQueue.map((item: any) => (
              <div key={item.parcel_id} className="py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <Link
                      to={`/parcels/${encodeURIComponent(item.tracking_number)}`}
                      className="font-mono font-bold text-[#1558C9] hover:underline inline-flex items-center gap-1"
                    >
                      {item.tracking_number}
                      <ExternalLink className="w-3 h-3" />
                    </Link>
                    <Badge status={item.parcel_status} />
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200">
                      {item.reason_code}
                    </span>
                  </div>
                  <div className="text-[var(--ink-muted)]">
                    {item.sender_city} → {item.receiver_city} · {item.weight_kg} kg · {item.reason_detail}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      openOverride({
                        parcelId: item.parcel_id,
                        trackingNumber: item.tracking_number,
                        defaultAction: 'ASSIGN',
                      })
                    }
                    className="px-3 py-1.5 rounded-lg bg-[#1558C9] text-white font-semibold hover:bg-[#1044A3] cursor-pointer"
                  >
                    <SlidersHorizontal className="w-3 h-3 inline mr-1" />
                    Assign / Override
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Hub & Branch Workload Distribution */}
      {hubWorkload.length > 0 && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
            <Building2 className="w-4 h-4 text-[#1558C9]" />
            Branch & Hub Workload Comparison
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {hubWorkload.map((hb: any) => (
              <div key={hb.branch_id} className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/50 p-3 text-xs space-y-1">
                <div className="flex items-center justify-between font-bold text-[var(--ink)]">
                  <span>{hb.branch_name}</span>
                  <span className="font-mono text-[11px] text-[#1558C9]">{hb.branch_code}</span>
                </div>
                <div className="text-[11px] text-[var(--ink-muted)]">
                  {hb.is_hub ? 'Sorting Hub' : 'Service Branch'} · {hb.district || 'Virudhunagar'}
                </div>
                <div className="grid grid-cols-3 gap-1 pt-1 font-mono text-[11px]">
                  <div>Inv: <strong>{hb.active_inventory}</strong></div>
                  <div>Online: <strong>{hb.active_agents}/{hb.total_agents}</strong></div>
                  <div>Ship: <strong>{hb.shipment_count}</strong></div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Super Admin Platform Health Section */}
      {platformHealth && (
        <div className="rounded-2xl border border-[#1558C9]/30 bg-[#EFF6FF]/50 p-4 sm:p-5 space-y-2 text-xs">
          <div className="flex items-center gap-2 font-bold text-[#1558C9]">
            <Activity className="w-4 h-4" />
            Platform Operations & Integration Health (Super Admin)
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 font-mono">
            <div>Companies Active: <strong>{platformHealth.organizations_count}</strong></div>
            <div>Open Exceptions: <strong>{platformHealth.open_exceptions}</strong></div>
            <div>Failed Jobs: <strong>{platformHealth.failed_background_jobs}</strong></div>
            <div>Firebase Admin: <strong>{platformHealth.firebase?.initialized ? 'READY' : 'LOCAL_FALLBACK'}</strong></div>
          </div>
        </div>
      )}

      {/* Agent Detail Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 flex justify-end">
          <div className="w-full max-w-lg bg-[var(--surface)] h-full overflow-y-auto p-5 shadow-2xl border-l border-[var(--border)] space-y-4">
            <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
              <h3 className="text-base font-bold text-[var(--ink)]">Agent Operational Profile</h3>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {drawerLoading || !agentDetail ? (
              <div className="py-8 text-center text-xs text-[var(--ink-muted)]">Loading operational profile...</div>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="rounded-xl bg-[var(--surface-2)] p-3.5 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold">{agentDetail.agent?.full_name}</span>
                    <Badge status={agentDetail.presence?.availability_state || 'OFFLINE'} />
                  </div>
                  <div className="font-mono text-[11px] text-[var(--ink-3)]">
                    {agentDetail.agent?.employee_code} · {agentDetail.agent?.branch_name || 'No branch'}
                  </div>
                  <div className="text-[11px] text-[var(--ink-muted)]">
                    GPS: {agentDetail.presence?.gps_freshness?.label || 'GPS Unavailable'}
                  </div>
                </div>

                {agentDetail.vehicle && (
                  <div className="rounded-xl border border-[var(--border)] p-3 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Truck className="w-4 h-4 text-[#1558C9]" />
                      <div>
                        <div className="font-bold">{agentDetail.vehicle.vehicle_number}</div>
                        <div className="text-[11px] text-[var(--ink-muted)]">
                          Remaining {agentDetail.vehicle.remaining_weight_kg?.toFixed?.(1)} / {agentDetail.vehicle.max_weight_kg} kg
                        </div>
                      </div>
                    </div>
                    <span className="font-mono font-bold">{agentDetail.vehicle.utilization_pct}%</span>
                  </div>
                )}

                <div>
                  <div className="font-bold mb-1.5 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-amber-700" />
                    Active Physical Custody Parcels ({agentDetail.active_custody_parcels?.length || 0})
                  </div>
                  {(agentDetail.active_custody_parcels || []).length === 0 ? (
                    <p className="text-[var(--ink-muted)]">No parcels currently held in custody.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {agentDetail.active_custody_parcels.map((p: any) => (
                        <div key={p.parcel_id} className="rounded-lg border border-amber-200 bg-amber-50 p-2 flex items-center justify-between">
                          <Link
                            to={`/parcels/${encodeURIComponent(p.tracking_number)}`}
                            className="font-mono font-bold text-[#1558C9] hover:underline"
                          >
                            {p.tracking_number}
                          </Link>
                          <Badge status={p.delivery_status} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <div className="font-bold mb-1.5">Open Assignments ({agentDetail.open_assignments?.length || 0})</div>
                  {(agentDetail.open_assignments || []).map((a: any) => (
                    <div key={a.id} className="rounded-lg border border-[var(--border)] p-2.5 mb-2 flex items-center justify-between gap-2">
                      <div>
                        <div className="font-mono font-bold">{a.tracking_number}</div>
                        <div className="text-[11px] text-[var(--ink-muted)]">
                          {a.assignment_type} · {a.workflow_stage || a.status}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          openOverride({
                            parcelId: a.parcel_id,
                            trackingNumber: a.tracking_number,
                            defaultAction: 'REASSIGN',
                            defaultAgentId: agentDetail.agent.id,
                          })
                        }
                        className="px-2.5 py-1 rounded-lg border border-[var(--border)] font-semibold hover:bg-[var(--surface-2)] cursor-pointer"
                      >
                        Override
                      </button>
                    </div>
                  ))}
                </div>

                <div>
                  <div className="font-bold mb-1.5">Performance Metrics</div>
                  <div className="grid grid-cols-3 gap-2 font-mono">
                    <div className="rounded-lg bg-[var(--surface-2)] p-2">
                      <div className="text-[10px] text-[var(--ink-muted)]">Completed</div>
                      <div className="font-bold">{agentDetail.performance?.completed ?? 0}</div>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-2)] p-2">
                      <div className="text-[10px] text-[var(--ink-muted)]">Accept Rate</div>
                      <div className="font-bold">{agentDetail.performance?.acceptance_rate_pct ?? 'N/A'}%</div>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-2)] p-2">
                      <div className="text-[10px] text-[var(--ink-muted)]">On-Time</div>
                      <div className="font-bold">{agentDetail.performance?.on_time_rate_pct ?? 'N/A'}%</div>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Supervisor Override Modal */}
      {overrideModal && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <form
            onSubmit={handleOverrideSubmit}
            className="w-full max-w-md rounded-2xl bg-[var(--surface)] border border-[var(--border)] p-5 shadow-xl space-y-4 text-xs"
          >
            <h3 className="text-base font-bold text-[var(--ink)]">
              Supervisor Override — {overrideModal.trackingNumber}
            </h3>
            <div className="space-y-3">
              <div>
                <label className="block font-semibold mb-1">Override Action</label>
                <select
                  value={overrideAction}
                  onChange={(e) => setOverrideAction(e.target.value as any)}
                  className="w-full rounded-xl border border-[var(--border)] px-3 py-2"
                >
                  <option value="ASSIGN">Manual Assign Agent</option>
                  <option value="REASSIGN">Reassign to Another Agent</option>
                  <option value="REASSIGN_VEHICLE">Swap Vehicle</option>
                  <option value="CANCEL">Cancel Active Assignment</option>
                  <option value="RESCHEDULE">Reschedule Pickup / Delivery Window</option>
                </select>
              </div>
              {['ASSIGN', 'REASSIGN'].includes(overrideAction) && (
                <div>
                  <label className="block font-semibold mb-1">Target Agent</label>
                  <select
                    required
                    value={overrideAgentId}
                    onChange={(e) => setOverrideAgentId(e.target.value)}
                    className="w-full rounded-xl border border-[var(--border)] px-3 py-2"
                  >
                    <option value="">Select agent...</option>
                    {agents.map((ag: any) => (
                      <option key={ag.agent_id} value={ag.agent_id}>
                        {ag.full_name} ({ag.employee_code}) — {ag.availability_state} ({ag.active_assignment_count} tasks)
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {['ASSIGN', 'REASSIGN', 'REASSIGN_VEHICLE'].includes(overrideAction) && (
                <div>
                  <label className="block font-semibold mb-1">Vehicle ID (optional unless swapping vehicle)</label>
                  <input
                    type="number"
                    min={1}
                    required={overrideAction === 'REASSIGN_VEHICLE'}
                    value={overrideVehicleId}
                    onChange={(e) => setOverrideVehicleId(e.target.value)}
                    placeholder="Vehicle ID"
                    className="w-full rounded-xl border border-[var(--border)] px-3 py-2"
                  />
                </div>
              )}
              {overrideAction === 'RESCHEDULE' && (
                <div>
                  <label className="block font-semibold mb-1">Rescheduled Window Timestamp</label>
                  <input
                    type="datetime-local"
                    required
                    value={overrideRescheduleAt}
                    onChange={(e) => setOverrideRescheduleAt(e.target.value)}
                    className="w-full rounded-xl border border-[var(--border)] px-3 py-2"
                  />
                </div>
              )}
              <div>
                <label className="block font-semibold mb-1">Mandatory Audit Reason (min 5 chars)</label>
                <textarea
                  required
                  minLength={5}
                  rows={3}
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Provide auditable operational reason..."
                  className="w-full rounded-xl border border-[var(--border)] p-2.5"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setOverrideModal(null)}
                className="px-4 py-2 rounded-xl border border-[var(--border)] font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={overrideBusy}
                className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold hover:bg-[#1044A3] disabled:opacity-50"
              >
                {overrideBusy ? 'Applying...' : 'Confirm Audited Override'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
