import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  Eye,
  RefreshCw,
  Search,
  Sparkles,
  UserPlus,
} from 'lucide-react';
import { gpfdDispatchApi } from '../api';
import { formatApiError } from '../api/client';
import { Modal } from './Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { Parcel, User as UserType, Vehicle } from '../types';

interface GpfdManagerDispatchTabProps {
  employees: UserType[];
  vehicles: Vehicle[];
  parcels: Parcel[];
  onRefreshParent: () => void;
}

export const GpfdManagerDispatchTab: React.FC<GpfdManagerDispatchTabProps> = ({
  employees,
  vehicles,
  onRefreshParent,
}) => {
  const [requests, setRequests] = useState<any[]>([]);
  const [metrics, setMetrics] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [detailTarget, setDetailTarget] = useState<any | null>(null);
  const [manualTarget, setManualTarget] = useState<any | null>(null);
  const [manualAgentId, setManualAgentId] = useState('');
  const [manualVehicleId, setManualVehicleId] = useState('');
  const [manualReason, setManualReason] = useState('Manual dispatcher escalation assignment');

  const loadDispatchQueue = useCallback(async () => {
    setLoading(true);
    try {
      const [reqRes, metRes] = await Promise.all([
        gpfdDispatchApi.listRequests({
          dispatch_status: statusFilter || undefined,
          search: search.trim() || undefined,
          page: 1,
          page_size: 50,
        }),
        gpfdDispatchApi.getMetrics(),
      ]);
      setRequests(reqRes.items || []);
      setMetrics(metRes);
    } catch (err) {
      setActionError(formatApiError(err, 'Failed to load auto-dispatch queue.'));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search]);

  useEffect(() => {
    loadDispatchQueue();
  }, [loadDispatchQueue]);

  const handleRetry = async (requestId: number) => {
    setActionError(null);
    try {
      await gpfdDispatchApi.retryRequest(requestId);
      setActionMsg(`Retried GPFD dispatch wave for request #${requestId}.`);
      loadDispatchQueue();
      onRefreshParent();
    } catch (err) {
      setActionError(formatApiError(err, 'Failed to retry dispatch request.'));
    }
  };

  const handleCancel = async (requestId: number) => {
    setActionError(null);
    try {
      await gpfdDispatchApi.cancelRequest(requestId, 'Cancelled by dispatcher from queue');
      setActionMsg(`Cancelled dispatch request #${requestId}.`);
      loadDispatchQueue();
      onRefreshParent();
    } catch (err) {
      setActionError(formatApiError(err, 'Failed to cancel dispatch request.'));
    }
  };

  const handleManualAssignSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualTarget || !manualAgentId) return;
    setActionError(null);
    try {
      await gpfdDispatchApi.manualAssignRequest(manualTarget.id, {
        agent_id: Number(manualAgentId),
        vehicle_id: manualVehicleId ? Number(manualVehicleId) : undefined,
        reason: manualReason,
      });
      setActionMsg(`Manually assigned parcel ${manualTarget.tracking_number} via shared dispatch lock.`);
      setManualTarget(null);
      loadDispatchQueue();
      onRefreshParent();
    } catch (err) {
      setActionError(formatApiError(err, 'Manual assignment rejected.'));
    }
  };

  const availableAgents = employees.filter((e) => e.role === 'DELIVERY_AGENT');
  const availableVehicles = vehicles.filter((v) => v.status === 'AVAILABLE');

  return (
    <div className="space-y-4">
      {actionMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between">
          <span>{actionMsg}</span>
          <button type="button" onClick={() => setActionMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}
      {actionError && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {actionError}
        </div>
      )}

      {/* Compact Operational Metrics Strip */}
      {metrics && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Active Queue</span>
            <span className="text-lg font-bold text-[#1558C9]">{metrics.active_queue_count}</span>
          </div>
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Auto-Assigned</span>
            <span className="text-lg font-bold text-emerald-700">{metrics.assigned_count}</span>
          </div>
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Manual Required</span>
            <span className="text-lg font-bold text-amber-700">{metrics.manual_fallback_count}</span>
          </div>
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Auto Rate</span>
            <span className="text-lg font-bold text-slate-900">{metrics.auto_assignment_rate_pct}%</span>
          </div>
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Agents Available</span>
            <span className="text-lg font-bold text-emerald-700">{metrics.available_agents_count}</span>
          </div>
          <div className="p-3 rounded-xl bg-white border border-slate-200">
            <span className="text-[10px] font-mono uppercase text-slate-500 block">Agents Offline</span>
            <span className="text-lg font-bold text-slate-600">{metrics.offline_agents_count}</span>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="bg-white p-3.5 rounded-2xl border border-slate-200 flex flex-wrap gap-2.5 items-center justify-between">
        <div className="flex flex-wrap gap-2.5 items-center flex-1">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search tracking # or sender city..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-8 pr-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs"
            />
          </div>
          <select
            aria-label="Filter dispatch status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs"
          >
            <option value="">All Dispatch States</option>
            <option value="PENDING">Pending</option>
            <option value="OFFERING">Offering</option>
            <option value="COLLECTING_RESPONSES">Collecting Responses</option>
            <option value="ASSIGNED">Assigned</option>
            <option value="MANUAL_ASSIGNMENT_REQUIRED">Manual Assignment Required</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        </div>

        <button
          type="button"
          onClick={loadDispatchQueue}
          className="px-3 py-2 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh Queue
        </button>
      </div>

      {/* Dispatch Requests Table */}
      <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
        {loading ? (
          <div className="p-8 text-center text-xs text-slate-500">Loading GPFD dispatch requests...</div>
        ) : requests.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No automatic dispatch requests match your active filter.
          </div>
        ) : (
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-mono uppercase text-slate-500">
                <th className="py-3 px-4">Parcel / Origin</th>
                <th className="py-3 px-4">Wave &amp; Radius</th>
                <th className="py-3 px-4">Dispatch Status</th>
                <th className="py-3 px-4">Outcome / Reason</th>
                <th className="py-3 px-4 text-right">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {requests.map((req) => (
                <tr key={req.id} className="hover:bg-slate-50/70">
                  <td className="py-3 px-4">
                    <div className="font-mono font-bold text-[#1558C9]">{req.tracking_number || `Parcel #${req.parcel_id}`}</div>
                    <div className="text-[11px] text-slate-500">
                      {req.sender_city} · {req.weight_kg} kg · {req.organization_name}
                    </div>
                  </td>
                  <td className="py-3 px-4 font-mono">
                    <div>Wave #{req.current_wave_number} · {req.current_search_radius_m} m</div>
                    <div className="text-[11px] text-slate-500">{req.offers?.length || 0} offer(s) issued</div>
                  </td>
                  <td className="py-3 px-4">
                    <StatusBadge status={req.dispatch_status} size="sm" />
                  </td>
                  <td className="py-3 px-4 max-w-[280px]">
                    {req.winning_agent_name ? (
                      <div className="font-medium text-emerald-800">{req.winning_agent_name}</div>
                    ) : req.failure_reason ? (
                      <div className="text-amber-800 flex items-start gap-1">
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>{req.failure_reason}</span>
                      </div>
                    ) : (
                      <span className="text-slate-400">Processing wave responses</span>
                    )}
                  </td>
                  <td className="py-3 px-4 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setDetailTarget(req)}
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 inline-flex items-center gap-1 cursor-pointer"
                      >
                        <Eye className="w-3 h-3" /> Scores
                      </button>
                      {req.dispatch_status !== 'ASSIGNED' && req.dispatch_status !== 'CANCELLED' && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleRetry(req.id)}
                            className="px-2 py-1 rounded border border-blue-200 text-[#1558C9] hover:bg-blue-50 inline-flex items-center gap-1 cursor-pointer"
                          >
                            <RefreshCw className="w-3 h-3" /> Retry
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setManualTarget(req);
                              setManualAgentId(availableAgents[0]?.id ? String(availableAgents[0].id) : '');
                              setManualVehicleId(availableVehicles[0]?.id ? String(availableVehicles[0].id) : '');
                            }}
                            className="px-2 py-1 rounded bg-[#1558C9] text-white inline-flex items-center gap-1 cursor-pointer"
                          >
                            <UserPlus className="w-3 h-3" /> Manual Assign
                          </button>
                          <button
                            type="button"
                            onClick={() => handleCancel(req.id)}
                            className="px-2 py-1 rounded border border-rose-200 text-rose-700 hover:bg-rose-50 inline-flex items-center gap-1 cursor-pointer"
                          >
                            <Ban className="w-3 h-3" />
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Explainable GPFD Decision Modal (§43) */}
      <Modal
        isOpen={Boolean(detailTarget)}
        onClose={() => setDetailTarget(null)}
        title={`GPFD Decision Audit — ${detailTarget?.tracking_number || ''}`}
      >
        {detailTarget && (
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
              <p className="font-semibold text-slate-900">Summary</p>
              <p className="text-slate-700 mt-1">
                {detailTarget.decision_summary || detailTarget.failure_reason || 'Wave in progress'}
              </p>
              <p className="font-mono text-[11px] text-slate-500 mt-1">
                Policy v{detailTarget.policy_version} · Radius {detailTarget.current_search_radius_m} m
              </p>
            </div>
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {(detailTarget.offers || []).map((o: any) => (
                <div key={o.offer_id} className="p-2.5 rounded-lg border border-slate-200 flex justify-between items-center">
                  <div>
                    <p className="font-semibold text-slate-900">
                      {o.agent_name} (Wave #{o.wave_number})
                    </p>
                    <p className="font-mono text-[10px] text-slate-500">
                      ETA {o.eta_score?.toFixed(1)} · Work {o.workload_score?.toFixed(1)} · Idle {o.idle_score?.toFixed(1)} · Fair{' '}
                      {o.fairness_score?.toFixed(1)} ({o.eta_source})
                    </p>
                  </div>
                  <div className="text-right">
                    <span className="font-mono font-bold text-[#1558C9] block">{o.decision_score?.toFixed(2)}</span>
                    <span className="text-[10px] font-mono text-slate-500">{o.offer_status}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </Modal>

      {/* Manual Override Modal (§33) */}
      <Modal
        isOpen={Boolean(manualTarget)}
        onClose={() => setManualTarget(null)}
        title={`Manual Override — ${manualTarget?.tracking_number || ''}`}
      >
        {manualTarget && (
          <form onSubmit={handleManualAssignSubmit} className="space-y-3 text-xs">
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Delivery Agent *</label>
              <select
                required
                value={manualAgentId}
                onChange={(e) => setManualAgentId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">Select agent...</option>
                {availableAgents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.full_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Fleet Vehicle</label>
              <select
                value={manualVehicleId}
                onChange={(e) => setManualVehicleId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">Optional...</option>
                {availableVehicles.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_number} ({v.vehicle_type} · {v.max_weight_kg} kg)
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Override Reason *</label>
              <input
                type="text"
                required
                minLength={3}
                value={manualReason}
                onChange={(e) => setManualReason(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setManualTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold inline-flex items-center gap-1">
                <Sparkles className="w-3.5 h-3.5" /> Confirm Manual Assignment
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
};
