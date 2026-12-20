import React, { useState } from 'react';
import {
  AlertTriangle,
  BatteryCharging,
  Clock,
  MapPin,
  Package,
  Power,
  ShieldAlert,
  Truck,
  UserCheck,
  Wrench,
} from 'lucide-react';
import { agentOpsApi, formatApiError } from '../../api';
import { Badge } from '../Badge';

interface AgentPersonalOverviewProps {
  workspace: any;
  currentCoords: { latitude: number; longitude: number; accuracy?: number } | null;
  onRefresh: () => Promise<void> | void;
}

const AVAILABILITY_OPTIONS = [
  { value: 'AVAILABLE', label: 'Available' },
  { value: 'ON_BREAK', label: 'Temporary Break' },
  { value: 'UNAVAILABLE', label: 'Unavailable' },
  { value: 'OFFLINE', label: 'Off Duty / Offline' },
];

export const AgentPersonalOverview: React.FC<AgentPersonalOverviewProps> = ({
  workspace,
  currentCoords,
  onRefresh,
}) => {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [issueModalOpen, setIssueModalOpen] = useState(false);
  const [issueNotes, setIssueNotes] = useState('');
  const [unavailableReason, setUnavailableReason] = useState('');

  const profile = workspace?.profile || {};
  const branch = workspace?.branch || null;
  const presence = workspace?.presence || {};
  const vehicle = workspace?.vehicle || null;
  const kpis = workspace?.kpis || {};
  const perf = workspace?.performance || {};
  const custodyParcels = workspace?.active_custody_parcels || [];
  const freshness = presence?.gps_freshness || { status: 'UNAVAILABLE', label: 'GPS Unavailable' };

  const handleToggleDuty = async (nextShiftActive: boolean) => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await agentOpsApi.updateDutyAndIssues({
        shift_active: nextShiftActive,
        is_online: nextShiftActive,
        availability_state: nextShiftActive ? 'AVAILABLE' : 'OFFLINE',
        unavailable_reason: !nextShiftActive && unavailableReason.trim() ? unavailableReason.trim() : undefined,
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setFeedback({
        type: 'ok',
        text: res.custody_warning || (nextShiftActive ? 'Shift started and agent set AVAILABLE.' : 'Shift paused / marked offline.'),
      });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to update duty state') });
    } finally {
      setBusy(false);
    }
  };

  const handleAvailabilityChange = async (stateVal: string) => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await agentOpsApi.updateDutyAndIssues({
        availability_state: stateVal,
        is_online: stateVal !== 'OFFLINE',
        shift_active: stateVal !== 'OFFLINE',
        unavailable_reason: unavailableReason.trim() || undefined,
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setFeedback({
        type: 'ok',
        text: res.custody_warning || `Availability updated to ${stateVal.replace(/_/g, ' ')}.`,
      });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to update availability') });
    } finally {
      setBusy(false);
    }
  };

  const handleReportVehicleIssue = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!issueNotes.trim() || issueNotes.trim().length < 5) {
      setFeedback({ type: 'err', text: 'Please describe the vehicle/operational issue (min 5 characters).' });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const res = await agentOpsApi.updateDutyAndIssues({
        vehicle_issue_notes: issueNotes.trim(),
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setIssueModalOpen(false);
      setIssueNotes('');
      setFeedback({
        type: 'ok',
        text: res.custody_warning || 'Vehicle/operational issue logged and supervisors alerted.',
      });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to submit issue report') });
    } finally {
      setBusy(false);
    }
  };

  const gpsTone =
    freshness.status === 'LIVE'
      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : freshness.status === 'RECENT'
        ? 'bg-blue-50 text-blue-700 border-blue-200'
        : freshness.status === 'STALE'
          ? 'bg-amber-50 text-amber-800 border-amber-200'
          : 'bg-slate-100 text-slate-600 border-slate-200';

  return (
    <div className="space-y-4">
      {custodyParcels.length > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-700 shrink-0" />
            <span>
              <strong>Active Physical Custody ({custodyParcels.length}):</strong>{' '}
              {custodyParcels.map((p: any) => p.tracking_number).join(', ')} — custody remains assigned to you until scanned handover or delivery completion.
            </span>
          </div>
          <Badge status="CUSTODY_LOCKED" />
        </div>
      )}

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

      {/* Identity & Shift Controls Card */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-mono font-semibold px-2.5 py-0.5 rounded-full bg-[#030407] text-[#D4FF24]">
                <UserCheck className="w-3.5 h-3.5" />
                {profile.employee_code || 'AGENT'}
              </span>
              <Badge status={presence.availability_state || 'OFFLINE'} />
              <span className={`inline-flex items-center gap-1 text-[11px] font-mono px-2.5 py-0.5 rounded-full border ${gpsTone}`}>
                <MapPin className="w-3 h-3" />
                {freshness.label}
              </span>
            </div>
            <h2 className="text-lg font-bold text-[var(--ink)]">{profile.full_name || 'Field Agent'}</h2>
            <p className="text-xs text-[var(--ink-muted)]">
              Role: {(profile.operational_role || profile.role || 'DELIVERY_AGENT').replace(/_/g, ' ')}
              {branch ? ` · Branch: ${branch.branch_name} (${branch.city})` : ''}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleToggleDuty(!presence.shift_active)}
              className={`min-h-[42px] px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer disabled:opacity-50 ${
                presence.shift_active
                  ? 'bg-[#030407] text-white hover:bg-slate-800'
                  : 'bg-[#1558C9] text-white hover:bg-[#1044A3]'
              }`}
            >
              <Power className="w-3.5 h-3.5" />
              {presence.shift_active ? 'End Shift / Go Offline' : 'Start Duty Shift'}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setIssueModalOpen(true)}
              className="min-h-[42px] px-3.5 py-2 rounded-xl border border-amber-300 bg-amber-50 text-amber-900 text-xs font-semibold flex items-center gap-1.5 hover:bg-amber-100 cursor-pointer"
            >
              <Wrench className="w-3.5 h-3.5" />
              Report Vehicle Issue
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-[var(--border)]">
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-xs font-medium text-[var(--ink-muted)]">Operational Availability:</label>
            <select
              disabled={busy}
              value={presence.availability_state || 'OFFLINE'}
              onChange={(e) => handleAvailabilityChange(e.target.value)}
              className="min-h-[38px] rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-medium text-[var(--ink)]"
            >
              {AVAILABILITY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={unavailableReason}
              onChange={(e) => setUnavailableReason(e.target.value)}
              placeholder="Optional break/unavailable note..."
              className="flex-1 min-w-[160px] min-h-[38px] rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs"
            />
          </div>

          {vehicle ? (
            <div className="rounded-xl bg-[var(--surface-2)] px-3.5 py-2.5 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <Truck className="w-4 h-4 text-[#1558C9]" />
                <div>
                  <div className="text-xs font-bold text-[var(--ink)]">
                    {vehicle.vehicle_number} · {vehicle.vehicle_type}
                  </div>
                  <div className="text-[11px] text-[var(--ink-muted)]">
                    Used {vehicle.used_weight_kg?.toFixed?.(1) ?? 0} / {vehicle.max_weight_kg} kg ·{' '}
                    Remaining <strong>{vehicle.remaining_weight_kg?.toFixed?.(1) ?? vehicle.max_weight_kg} kg</strong>
                  </div>
                </div>
              </div>
              <span className="text-[11px] font-mono font-semibold text-[#1558C9]">
                {vehicle.utilization_pct ?? 0}% full
              </span>
            </div>
          ) : (
            <div className="rounded-xl bg-[var(--surface-2)] px-3.5 py-2.5 text-xs text-[var(--ink-muted)] flex items-center gap-2">
              <Truck className="w-4 h-4" />
              No fleet vehicle currently linked to your profile.
            </div>
          )}
        </div>
      </div>

      {/* Real Authoritative KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {[
          { label: 'Active Offers', val: kpis.active_offers_count ?? 0, icon: BatteryCharging },
          { label: 'Active Custody', val: kpis.active_custody_count ?? 0, icon: Package },
          { label: 'Completed Today', val: kpis.completed_today_count ?? 0, icon: UserCheck },
          { label: 'Total Assigned', val: perf.total_assigned ?? 0, icon: Clock },
          {
            label: 'Acceptance Rate',
            val: perf.acceptance_rate_pct !== null && perf.acceptance_rate_pct !== undefined ? `${perf.acceptance_rate_pct}%` : 'N/A',
            icon: UserCheck,
          },
          {
            label: 'On-Time Rate',
            val: perf.on_time_rate_pct !== null && perf.on_time_rate_pct !== undefined ? `${perf.on_time_rate_pct}%` : 'N/A',
            icon: Clock,
          },
        ].map((card) => (
          <div key={card.label} className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3.5 shadow-xs">
            <div className="text-[11px] text-[var(--ink-muted)] flex items-center justify-between">
              <span>{card.label}</span>
              <card.icon className="w-3.5 h-3.5 text-[#1558C9]" />
            </div>
            <div className="mt-1 text-lg font-bold font-mono text-[var(--ink)]">{card.val}</div>
          </div>
        ))}
      </div>

      {/* Vehicle Issue Modal */}
      {issueModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <form
            onSubmit={handleReportVehicleIssue}
            className="w-full max-w-md rounded-2xl bg-[var(--surface)] border border-[var(--border)] p-5 shadow-xl space-y-4"
          >
            <div className="flex items-center gap-2 text-amber-800">
              <AlertTriangle className="w-5 h-5" />
              <h3 className="text-base font-bold">Report Vehicle / Operational Issue</h3>
            </div>
            <p className="text-xs text-[var(--ink-muted)]">
              Reporting an issue sets your availability to UNAVAILABLE, logs an Open Operational Exception, alerts supervisors, and preserves any parcels currently in your custody.
            </p>
            <textarea
              required
              rows={3}
              value={issueNotes}
              onChange={(e) => setIssueNotes(e.target.value)}
              placeholder="e.g., Flat rear tire near Sivakasi Bus Stand; safe custody held..."
              className="w-full rounded-xl border border-[var(--border)] p-3 text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setIssueModalOpen(false)}
                className="px-4 py-2 rounded-xl border border-[var(--border)] text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busy}
                className="px-4 py-2 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 disabled:opacity-50"
              >
                {busy ? 'Submitting...' : 'Submit Issue & Alert Supervisor'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
