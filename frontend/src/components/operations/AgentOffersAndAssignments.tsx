import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  Clock,
  ExternalLink,
  Search,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { formatApiError, gpfdDispatchApi } from '../../api';
import { Badge } from '../Badge';
import { StageNextActionWorkspace } from '../StageNextActionWorkspace';

interface AgentOffersAndAssignmentsProps {
  workspace: any;
  currentCoords: { latitude: number; longitude: number; accuracy?: number } | null;
  gpsWarning?: string | null;
  isOffline?: boolean;
  onRefresh: () => Promise<void> | void;
}

const BUCKET_TABS = [
  { key: 'all', label: 'All Tasks' },
  { key: 'pending_acceptance', label: 'Pending Acceptance' },
  { key: 'pickup_in_progress', label: 'Pickup In Progress' },
  { key: 'returning_to_origin_hub', label: 'Returning to Hub' },
  { key: 'out_for_delivery', label: 'Out For Delivery' },
  { key: 'completed', label: 'Completed' },
  { key: 'failed', label: 'Failed' },
];

export const AgentOffersAndAssignments: React.FC<AgentOffersAndAssignmentsProps> = ({
  workspace,
  currentCoords,
  gpsWarning,
  isOffline,
  onRefresh,
}) => {
  const [offers, setOffers] = useState<any[]>(workspace?.offers || []);
  const [activeBucket, setActiveBucket] = useState<string>('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [typeFilter, setTypeFilter] = useState<string>('ALL');
  const [busyOfferId, setBusyOfferId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Sync server offers alongside server clock offset to keep countdown accurate
  useEffect(() => {
    const serverNowMs = workspace?.server_now ? new Date(workspace.server_now).getTime() : Date.now();
    const clientOffsetMs = serverNowMs - Date.now();
    const mapped = (workspace?.offers || []).map((o: any) => {
      if (o.offer_status === 'PENDING' && o.expires_at) {
        const expMs = new Date(o.expires_at).getTime();
        const rem = Math.max(0, Math.floor((expMs - (Date.now() + clientOffsetMs)) / 1000));
        return { ...o, seconds_remaining: rem };
      }
      return o;
    });
    setOffers(mapped);
  }, [workspace?.offers, workspace?.server_now]);

  useEffect(() => {
    const hasPending = offers.some((o) => o.offer_status === 'PENDING' && Number(o.seconds_remaining || 0) > 0);
    if (!hasPending) return;
    const timer = setInterval(() => {
      setOffers((prev) =>
        prev.map((o) =>
          o.offer_status === 'PENDING' && Number(o.seconds_remaining || 0) > 0
            ? { ...o, seconds_remaining: Number(o.seconds_remaining) - 1 }
            : o,
        ),
      );
    }, 1000);
    return () => clearInterval(timer);
  }, [offers]);

  const handleOfferAction = async (offerId: number, action: 'accept' | 'decline') => {
    if (busyOfferId !== null) return;
    setBusyOfferId(offerId);
    setFeedback(null);
    try {
      const res =
        action === 'accept'
          ? await gpfdDispatchApi.acceptOffer(offerId)
          : await gpfdDispatchApi.declineOffer(offerId, 'Agent declined from workspace');
      setFeedback({ type: 'ok', text: res?.message || `Offer ${action}ed successfully.` });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, `Failed to ${action} offer`) });
    } finally {
      setBusyOfferId(null);
    }
  };

  const assignments = workspace?.assignments || [];
  const filteredAssignments = useMemo(() => {
    return assignments.filter((a: any) => {
      if (activeBucket !== 'all' && a.bucket !== activeBucket) return false;
      if (typeFilter !== 'ALL' && a.assignment_type !== typeFilter) return false;
      if (searchTerm.trim()) {
        const q = searchTerm.trim().toLowerCase();
        const hay = `${a.tracking_number || ''} ${a.sender_name || ''} ${a.sender_city || ''} ${a.receiver_name || ''} ${a.receiver_city || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [assignments, activeBucket, typeFilter, searchTerm]);

  const pendingOffers = offers.filter((o) => o.offer_status === 'PENDING');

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

      {/* Real-Time Pickup / Delivery Offers */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">Incoming GPFD Dispatch Offers</h3>
          </div>
          <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-[#EFF6FF] text-[#1558C9] font-semibold">
            {pendingOffers.length} Pending
          </span>
        </div>

        {pendingOffers.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)] py-2">
            No pending auto-dispatch offers right now. Keep shift active and status AVAILABLE to receive real-time offers.
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {pendingOffers.map((offer) => {
              const expired = Number(offer.seconds_remaining ?? 0) <= 0;
              return (
                <div
                  key={offer.id}
                  className="rounded-xl border border-blue-200 bg-blue-50/40 p-3.5 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-[#1558C9]">
                      {offer.tracking_number || `Parcel #${offer.parcel_id}`}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 text-[11px] font-mono font-bold px-2 py-0.5 rounded-full ${
                        expired ? 'bg-red-100 text-red-700' : 'bg-[#030407] text-[#D4FF24]'
                      }`}
                    >
                      <Clock className="w-3 h-3" />
                      {expired ? 'EXPIRED' : `${offer.seconds_remaining}s`}
                    </span>
                  </div>
                  <div className="text-xs text-[var(--ink-2)] space-y-0.5">
                    <div>
                      <strong>Pickup:</strong> {offer.sender_city || 'Sender'} · Distance{' '}
                      {offer.distance_km != null ? `${Number(offer.distance_km).toFixed(2)} km` : 'N/A'} · ETA{' '}
                      {offer.pickup_eta_min != null ? `${Math.round(offer.pickup_eta_min)} min` : 'N/A'}
                    </div>
                    <div>
                      <strong>Score:</strong> {offer.decision_score != null ? Number(offer.decision_score).toFixed(3) : 'Fair'}
                      {offer.next_destination_label ? ` · Next: ${offer.next_destination_label}` : ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={expired || busyOfferId === offer.id}
                      onClick={() => handleOfferAction(offer.id, 'accept')}
                      className="flex-1 min-h-[40px] rounded-xl bg-[#1558C9] text-white text-xs font-semibold flex items-center justify-center gap-1.5 hover:bg-[#1044A3] disabled:opacity-50 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      {busyOfferId === offer.id ? 'Processing...' : expired ? 'Offer Expired' : 'Accept Offer'}
                    </button>
                    <button
                      type="button"
                      disabled={busyOfferId === offer.id}
                      onClick={() => handleOfferAction(offer.id, 'decline')}
                      className="min-h-[40px] px-3 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50 cursor-pointer"
                    >
                      <XCircle className="w-3.5 h-3.5 inline mr-1" />
                      Decline
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Stage Next Action Execution Engine (Arrival, QR Scan, OTP, POD) */}
      <StageNextActionWorkspace
        currentCoords={currentCoords}
        gpsWarning={gpsWarning}
        isOffline={isOffline}
        onTaskUpdated={() => {
          void onRefresh();
        }}
      />

      {/* Categorized Assignments Browser */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-bold text-[var(--ink)]">All My Assigned Parcels ({filteredAssignments.length})</h3>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search tracking or city..."
                className="pl-8 pr-3 py-1.5 min-h-[38px] rounded-lg border border-[var(--border)] text-xs"
              />
            </div>
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="min-h-[38px] rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs"
            >
              <option value="ALL">All Types</option>
              <option value="PICKUP">Pickup</option>
              <option value="LAST_MILE">Last-Mile Delivery</option>
            </select>
          </div>
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
          {BUCKET_TABS.map((t) => {
            const count =
              t.key === 'all' ? assignments.length : Number(workspace?.bucket_counts?.[t.key] || 0);
            const active = activeBucket === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setActiveBucket(t.key)}
                className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-semibold border transition cursor-pointer ${
                  active
                    ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
                    : 'bg-[var(--surface-2)] text-[var(--ink-2)] border-[var(--border)] hover:bg-slate-200/70'
                }`}
              >
                {t.label} ({count})
              </button>
            );
          })}
        </div>

        {filteredAssignments.length === 0 ? (
          <div className="py-6 text-center text-xs text-[var(--ink-muted)]">
            No assignments match the selected filter.
          </div>
        ) : (
          <div className="divide-y divide-[var(--border)]">
            {filteredAssignments.map((a: any) => (
              <div key={a.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1 min-w-[200px]">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/parcels/${encodeURIComponent(a.tracking_number)}`}
                      className="font-mono text-xs font-bold text-[#1558C9] hover:underline inline-flex items-center gap-1"
                    >
                      {a.tracking_number}
                      <ExternalLink className="w-3 h-3" />
                    </Link>
                    <Badge status={a.parcel_status || a.status} />
                    <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">
                      {a.assignment_type} · {(a.workflow_stage || 'ASSIGNED').replace(/_/g, ' ')}
                    </span>
                  </div>
                  <div className="text-xs text-[var(--ink-muted)]">
                    {a.sender_city} → {a.receiver_city} · Weight: {a.weight_kg ?? 0} kg
                    {a.next_destination_label ? ` · Next: ${a.next_destination_label}` : ''}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-mono text-[var(--ink-3)]">
                    Bucket: {a.bucket?.replace(/_/g, ' ')}
                  </span>
                  <Link
                    to={`/parcels/${encodeURIComponent(a.tracking_number)}`}
                    className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold text-[var(--ink)] hover:bg-[var(--surface-2)]"
                  >
                    Consignment Detail
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
