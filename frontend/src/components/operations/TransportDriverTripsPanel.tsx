import React, { useState } from 'react';
import {
  AlertOctagon,
  ArrowRight,
  CheckCircle2,
  MapPin,
  Package,
  Truck,
} from 'lucide-react';
import { agentOpsApi, formatApiError, linehaulApi } from '../../api';
import { Badge } from '../Badge';

interface TransportDriverTripsPanelProps {
  workspace: any;
  currentCoords: { latitude: number; longitude: number } | null;
  onRefresh: () => Promise<void> | void;
}

export const TransportDriverTripsPanel: React.FC<TransportDriverTripsPanelProps> = ({
  workspace,
  currentCoords,
  onRefresh,
}) => {
  const trips = workspace?.transport_trips || [];
  const batches = workspace?.dispatch_batches || [];
  const [busyId, setBusyId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [breakdownTrip, setBreakdownTrip] = useState<any | null>(null);
  const [breakdownReason, setBreakdownReason] = useState('');

  const runTripAction = async (manifestId: number, fn: () => Promise<any>, okText: string) => {
    setBusyId(manifestId);
    setFeedback(null);
    try {
      await fn();
      setFeedback({ type: 'ok', text: okText });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Trip operation failed') });
    } finally {
      setBusyId(null);
    }
  };

  const handleBreakdownSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!breakdownTrip || breakdownReason.trim().length < 5) return;
    setBusyId(breakdownTrip.id);
    setFeedback(null);
    try {
      await agentOpsApi.reportTripBreakdown(breakdownTrip.id, {
        description: breakdownReason.trim(),
        severity: 'CRITICAL',
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setBreakdownTrip(null);
      setBreakdownReason('');
      setFeedback({ type: 'ok', text: 'Trip breakdown logged and supervisors notified immediately.' });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to report breakdown') });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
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

      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Truck className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">Linehaul Transport Manifests & Stops ({trips.length})</h3>
          </div>
          <span className="text-[11px] font-mono text-[var(--ink-muted)]">
            {batches.length} Assigned Batch(es)
          </span>
        </div>

        {trips.length === 0 && batches.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)] py-3">
            No linehaul trips or dispatch batches currently assigned to you.
          </p>
        ) : (
          <div className="space-y-3">
            {trips.map((trip: any) => (
              <div key={trip.id} className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/60 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-[#1558C9]">{trip.manifest_number}</span>
                    <Badge status={trip.status} />
                    {trip.vehicle_number && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-white border border-[var(--border)]">
                        {trip.vehicle_number}
                      </span>
                    )}
                  </div>
                  <span className="text-xs font-mono font-semibold text-[var(--ink-2)]">
                    {trip.total_weight_kg ?? 0} kg
                  </span>
                </div>

                {/* Corridor Stops */}
                <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--ink)]">
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <MapPin className="w-3.5 h-3.5 text-[#1558C9]" />
                    Origin: {trip.origin_branch_name || `Branch #${trip.origin_branch_id}`}
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <MapPin className="w-3.5 h-3.5 text-emerald-700" />
                    Destination: {trip.dest_branch_name || `Branch #${trip.dest_branch_id}`}
                  </span>
                </div>

                {/* Parcel Count Breakdown */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  <div className="rounded-lg bg-white border border-[var(--border)] px-3 py-2">
                    <div className="text-[11px] text-[var(--ink-muted)]">Expected</div>
                    <div className="font-mono font-bold">{trip.expected_parcel_count ?? 0}</div>
                  </div>
                  <div className="rounded-lg bg-white border border-[var(--border)] px-3 py-2">
                    <div className="text-[11px] text-[var(--ink-muted)]">Loaded Verified</div>
                    <div className="font-mono font-bold text-blue-700">{trip.loaded_count ?? 0}</div>
                  </div>
                  <div className="rounded-lg bg-white border border-[var(--border)] px-3 py-2">
                    <div className="text-[11px] text-[var(--ink-muted)]">Currently Onboard</div>
                    <div className="font-mono font-bold text-[#1558C9]">{trip.onboard_count ?? 0}</div>
                  </div>
                  <div className="rounded-lg bg-white border border-[var(--border)] px-3 py-2">
                    <div className="text-[11px] text-[var(--ink-muted)]">Unloaded / Reconciled</div>
                    <div className="font-mono font-bold text-emerald-700">{trip.unloaded_count ?? 0}</div>
                  </div>
                </div>

                {/* Driver Controls */}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {!trip.driver_accepted_at && ['DRAFT', 'SEALED'].includes(trip.status) && (
                    <button
                      type="button"
                      disabled={busyId === trip.id}
                      onClick={() =>
                        runTripAction(
                          trip.id,
                          () => linehaulApi.acceptManifest(trip.id),
                          `Trip ${trip.manifest_number} accepted.`,
                        )
                      }
                      className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-[#1558C9] text-white text-xs font-semibold hover:bg-[#1044A3] disabled:opacity-50 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5 inline mr-1" />
                      Accept Trip Assignment
                    </button>
                  )}
                  {trip.status === 'SEALED' && (
                    <button
                      type="button"
                      disabled={busyId === trip.id}
                      onClick={() =>
                        runTripAction(
                          trip.id,
                          () =>
                            linehaulApi.dispatchManifest(trip.id, {
                              vehicle_id: trip.vehicle_id || undefined,
                              seal_number: trip.seal_number || undefined,
                            }),
                          `Trip ${trip.manifest_number} departed & parcels IN_TRANSIT.`,
                        )
                      }
                      className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-[#030407] text-[#D4FF24] text-xs font-semibold hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                    >
                      Depart Origin Hub
                    </button>
                  )}
                  {trip.status === 'IN_TRANSIT' && (
                    <button
                      type="button"
                      disabled={busyId === trip.id}
                      onClick={() =>
                        runTripAction(
                          trip.id,
                          () =>
                            linehaulApi.arriveManifest(trip.id, {
                              seal_intact: true,
                              notes: 'Driver marked physical arrival at hub bay (inward scan pending)',
                            }),
                          `Arrival recorded for ${trip.manifest_number}. Hub inward scan still required for custody transfer.`,
                        )
                      }
                      className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
                    >
                      Arrive at Destination Hub
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busyId === trip.id}
                    onClick={() => setBreakdownTrip(trip)}
                    className="min-h-[38px] px-3 py-1.5 rounded-xl border border-red-300 bg-red-50 text-red-800 text-xs font-semibold hover:bg-red-100 cursor-pointer"
                  >
                    <AlertOctagon className="w-3.5 h-3.5 inline mr-1" />
                    Report Breakdown
                  </button>
                </div>
              </div>
            ))}

            {batches.length > 0 && (
              <div className="pt-2 space-y-2">
                <div className="text-xs font-semibold text-[var(--ink-muted)] flex items-center gap-1.5">
                  <Package className="w-3.5 h-3.5" />
                  Allocated Hub Consolidation Batches
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {batches.map((b: any) => (
                    <div key={b.id} className="rounded-xl border border-[var(--border)] p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-[#1558C9]">{b.batch_code}</span>
                        <Badge status={b.status} />
                      </div>
                      <div className="text-[var(--ink-muted)]">
                        {b.total_parcel_count} parcels · {b.total_weight_kg} kg ({b.capacity_utilization_pct}% cap)
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {breakdownTrip && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <form
            onSubmit={handleBreakdownSubmit}
            className="w-full max-w-md rounded-2xl bg-[var(--surface)] border border-[var(--border)] p-5 shadow-xl space-y-4"
          >
            <h3 className="text-base font-bold text-red-800 flex items-center gap-2">
              <AlertOctagon className="w-5 h-5" />
              Report Breakdown — {breakdownTrip.manifest_number}
            </h3>
            <p className="text-xs text-[var(--ink-muted)]">
              Alerts branch & organization supervisors immediately and logs a CRITICAL Operational Exception for vehicle recovery.
            </p>
            <textarea
              required
              minLength={5}
              rows={3}
              value={breakdownReason}
              onChange={(e) => setBreakdownReason(e.target.value)}
              placeholder="Describe breakdown location, vehicle condition, and seal safety..."
              className="w-full rounded-xl border border-[var(--border)] p-3 text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setBreakdownTrip(null)}
                className="px-4 py-2 rounded-xl border border-[var(--border)] text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyId === breakdownTrip.id}
                className="px-4 py-2 rounded-xl bg-red-700 text-white text-xs font-semibold hover:bg-red-800 disabled:opacity-50"
              >
                {busyId === breakdownTrip.id ? 'Reporting...' : 'Report Critical Breakdown'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
