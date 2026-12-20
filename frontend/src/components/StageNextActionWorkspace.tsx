import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Navigation,
  PackageCheck,
  QrCode,
  Send,
  ShieldCheck,
  Truck,
} from 'lucide-react';
import { deliveryConfirmationApi, lifecycleApi, linehaulApi } from '../api';
import { formatApiError } from '../api/client';
import { Badge } from './Badge';
import { LiveNavigationPanel } from './LiveNavigationPanel';

interface StageNextActionWorkspaceProps {
  currentCoords?: {
    latitude: number;
    longitude: number;
    accuracy?: number;
    lastPing?: string;
  } | null;
  gpsWarning?: string | null;
  isOffline?: boolean;
  onTaskUpdated?: () => void;
}

export const StageNextActionWorkspace: React.FC<StageNextActionWorkspaceProps> = ({
  currentCoords,
  gpsWarning,
  isOffline,
  onTaskUpdated,
}) => {
  const [tasks, setTasks] = useState<any[]>([]);
  const [linehaulTasks, setLinehaulTasks] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [qrInputMap, setQrInputMap] = useState<Record<string, string>>({});
  const [pickupOtpMap, setPickupOtpMap] = useState<Record<string, string>>({});
  const [pickupWeightMap, setPickupWeightMap] = useState<Record<string, string>>({});
  const [verifiedSummaryMap, setVerifiedSummaryMap] = useState<Record<string, any>>({});
  const [deliveryQrVerifiedMap, setDeliveryQrVerifiedMap] = useState<Record<string, boolean>>({});
  const [confirmSessionMap, setConfirmSessionMap] = useState<Record<string, any>>({});
  const [pickupPlan, setPickupPlan] = useState<any>(null);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [verifiedFlashTn, setVerifiedFlashTn] = useState<string | null>(null);

  const loadTasks = useCallback(async () => {
    try {
      setLoading(true);
      const data = await lifecycleApi.getMyTasks();
      setTasks(data.parcel_tasks || []);
      setLinehaulTasks(data.linehaul_tasks || []);
    } catch {
      // ignore if user role has no tasks endpoint access
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTasks();
  }, [loadTasks]);

  const triggerFlash = (tn: string) => {
    setVerifiedFlashTn(tn);
    setTimeout(() => setVerifiedFlashTn((cur) => (cur === tn ? null : cur)), 1800);
  };

  const runStageAction = async (
    tn: string,
    fn: () => Promise<any>,
    onSuccess: (res: any) => string,
    errFallback: string,
  ) => {
    setActionBusy(tn);
    setFeedback(null);
    try {
      const res = await fn();
      triggerFlash(tn);
      setFeedback({ type: 'ok', text: onSuccess(res) });
      await loadTasks();
      onTaskUpdated?.();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, errFallback) });
    } finally {
      setActionBusy(null);
    }
  };

  const handleOptimizePickups = async () => {
    setActionBusy('MULTI_OPT');
    setFeedback(null);
    try {
      const plan = await lifecycleApi.optimizeMyPickups({
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setPickupPlan(plan);
      setFeedback({
        type: 'ok',
        text: `Multi-parcel pickup order optimized (${plan.pending_pickup_count} stops, ~${plan.estimated_total_km} km total before branch drop-off).`,
      });
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Could not optimize multi-parcel pickup order.') });
    } finally {
      setActionBusy(null);
    }
  };

  if (loading && tasks.length === 0 && linehaulTasks.length === 0) {
    return null;
  }

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-[10px] font-mono uppercase tracking-wider font-bold text-[#1558C9]">
            STAGE-AWARE WORKFLOW GUIDANCE
          </span>
          <h3 className="text-base font-bold text-slate-900">Your Next Required Actions</h3>
        </div>
        <div className="flex items-center gap-2">
          {tasks.length > 1 && (
            <button
              type="button"
              disabled={actionBusy === 'MULTI_OPT'}
              onClick={handleOptimizePickups}
              className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-semibold hover:opacity-90 cursor-pointer"
            >
              Optimize Pickups ({tasks.length})
            </button>
          )}
          <button
            type="button"
            onClick={loadTasks}
            className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50 cursor-pointer"
          >
            Refresh Tasks
          </button>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-xl text-xs border transition-all motion-reduce:transition-none ${
            feedback.type === 'ok'
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950 font-medium'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {pickupPlan && pickupPlan.ordered_stops?.length > 0 && (
        <div className="p-3 rounded-xl bg-slate-950 text-white text-xs space-y-2">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#D4FF24]">
            Optimized Consolidated Pickup Sequence (~{pickupPlan.estimated_total_km} km)
          </div>
          <div className="space-y-1">
            {pickupPlan.ordered_stops.map((st: any) => (
              <div key={st.tracking_number} className="flex items-center justify-between text-slate-200">
                <span>
                  #{st.sequence_order} · <strong className="text-white">{st.tracking_number}</strong> ({st.sender_name})
                </span>
                <span className="text-slate-400">{st.sender_city}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tasks.length === 0 && linehaulTasks.length === 0 ? (
        <p className="text-xs text-slate-500">No active pickup, handover, or delivery tasks assigned right now.</p>
      ) : (
        <div className="space-y-4">
          {tasks.map((task) => {
            const tn = task.tracking_number;
            const info = task.parcel_info || {};
            const nextDest = task.next_destination || null;
            const activeRoute = task.active_route || null;
            const summary = verifiedSummaryMap[tn];
            const session = confirmSessionMap[tn];
            const confirmFullUrl =
              session && typeof window !== 'undefined'
                ? `${window.location.origin}${session.confirmation_url}`
                : session?.confirmation_url;

            const showLiveNav =
              activeRoute &&
              [
                'CONFIRM_PICKUP_ARRIVAL',
                'CONFIRM_BRANCH_ARRIVAL',
                'CONFIRM_RECEIVER_ARRIVAL',
              ].includes(task.action_code);

            const isNextDestCardVisible = [
              'START_DELIVERY_TO_BRANCH',
              'START_DELIVERY_TO_RECEIVER',
              'NAVIGATE_TO_NEXT_PICKUP',
            ].includes(task.action_code);

            return (
              <div
                key={tn}
                className={`p-4 rounded-2xl border space-y-3 transition-all motion-reduce:transition-none ${
                  verifiedFlashTn === tn
                    ? 'border-emerald-500 bg-emerald-50/40 ring-2 ring-[#D4FF24]/60'
                    : 'border-slate-200 bg-slate-50/70'
                }`}
              >
                {/* Task Header & Parcel Snapshot */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-bold text-xs text-[#1558C9]">{tn}</span>
                      <Badge status={task.parcel_status} />
                      {task.workflow_stage && (
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-200 text-slate-800">
                          {task.workflow_stage}
                        </span>
                      )}
                    </div>
                    <h4 className="text-sm font-bold text-slate-900 mt-1">{task.title}</h4>
                    <p className="text-xs text-slate-600">{task.subtitle}</p>
                    <p className="text-[11px] text-slate-500 mt-1">
                      Parcel: {info.parcel_type || 'GENERAL'} · {info.weight_kg ?? '--'} kg · {info.service_type || 'STANDARD'}
                      {info.company_name ? ` · ${info.company_name}` : ''}
                      {info.assigned_agent_name ? ` · ${info.assigned_agent_name}${info.assigned_agent_employee_code ? ` (${info.assigned_agent_employee_code})` : ''}` : ''}
                      {info.vehicle_number ? ` · Vehicle: ${info.vehicle_number}` : ''}
                      {nextDest?.label ? ` · Next Stage: ${nextDest.label}` : ''}
                    </p>
                  </div>
                </div>

                {/* Live Embedded Google Maps-style Navigation View */}
                {showLiveNav && (
                  <LiveNavigationPanel
                    trackingNumber={tn}
                    activeRoute={activeRoute}
                    destinationLabel={
                      task.navigation_target?.label || nextDest?.label || 'Assigned Destination'
                    }
                    destinationAddress={nextDest?.address || info.sender_address}
                    destinationLat={task.navigation_target?.latitude ?? nextDest?.latitude}
                    destinationLng={task.navigation_target?.longitude ?? nextDest?.longitude}
                    currentCoords={currentCoords}
                    gpsWarning={gpsWarning}
                    isOffline={isOffline}
                    arrivalCtaLabel={task.primary_cta}
                    arrivalBusy={actionBusy === tn}
                    onRouteRefreshed={loadTasks}
                    onArrivalConfirm={() => {
                      if (task.action_code === 'CONFIRM_PICKUP_ARRIVAL') {
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.confirmPickupArrival(tn, {
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                              accuracy_m: currentCoords?.accuracy,
                            }),
                          () => `Pickup arrival confirmed for ${tn}. Scan the parcel QR to verify collection.`,
                          'Failed to record sender arrival.',
                        );
                      } else if (task.action_code === 'CONFIRM_BRANCH_ARRIVAL') {
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.confirmBranchArrival(tn, {
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                            }),
                          () => `Arrived at Origin Branch. Scan parcel QR to hand over to receiving branch staff.`,
                          'Failed to record branch arrival.',
                        );
                      } else if (task.action_code === 'CONFIRM_RECEIVER_ARRIVAL') {
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.confirmReceiverArrival(tn, {
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                            }),
                          () => `Arrived at receiver location. Scan parcel QR then request receiver confirmation.`,
                          'Failed to record receiver arrival.',
                        );
                      }
                    }}
                  />
                )}

                {/* Stage 1: ASSIGNED / ACCEPTED -> Accept / Decline / Start Navigation to Sender */}
                {task.action_code === 'START_NAVIGATION_TO_SENDER' && (
                  <div className="pt-2 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs text-slate-600">
                      Sender: <strong>{info.sender_name}</strong> · {info.sender_address}, {info.sender_city}
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {task.active_assignment_id && !task.assignment_accepted && (
                        <>
                          <button
                            type="button"
                            disabled={actionBusy === tn}
                            onClick={() =>
                              runStageAction(
                                tn,
                                () => lifecycleApi.acceptAssignment(task.active_assignment_id),
                                () => `Accepted pickup assignment for ${tn}.`,
                                'Failed to accept assignment.',
                              )
                            }
                            className="px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer"
                          >
                            Accept Assignment
                          </button>
                          <button
                            type="button"
                            disabled={actionBusy === tn}
                            onClick={() => {
                              const reason =
                                (typeof window !== 'undefined' &&
                                  window.prompt('Enter reason for declining this assignment:', 'Unable to reach sender within window')) ||
                                '';
                              if (!reason.trim()) return;
                              runStageAction(
                                tn,
                                () => lifecycleApi.declineAssignment(task.active_assignment_id, reason.trim()),
                                () => `Declined assignment for ${tn}. Returned to manual manager queue.`,
                                'Failed to decline assignment.',
                              );
                            }}
                            className="px-3 py-2 rounded-xl border border-rose-300 text-rose-700 hover:bg-rose-50 text-xs font-semibold cursor-pointer"
                          >
                            Decline Assignment
                          </button>
                        </>
                      )}
                      {task.assignment_accepted && (
                        <span className="px-2 py-1 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-mono font-bold">
                          Accepted
                        </span>
                      )}
                      <button
                        type="button"
                        disabled={actionBusy === tn}
                        onClick={() =>
                          runStageAction(
                            tn,
                            () =>
                              lifecycleApi.startPickupNavigation(tn, {
                                latitude: currentCoords?.latitude,
                                longitude: currentCoords?.longitude,
                              }),
                            () => `Navigation started to sender for ${tn}.`,
                            'Could not start pickup navigation.',
                          )
                        }
                        className="px-4 py-2 rounded-xl bg-[#030407] hover:bg-slate-900 text-[#D4FF24] text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <Navigation className="w-3.5 h-3.5" />
                        {actionBusy === tn ? 'Starting Route...' : 'Start Navigation to Sender'}
                      </button>
                    </div>
                  </div>
                )}

                {/* Stage 3: ARRIVED_AT_PICKUP -> Scan Parcel QR */}
                {task.action_code === 'SCAN_PICKUP_QR' && (
                  <div className="pt-2 border-t border-slate-200 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="relative flex-1 min-w-[200px]">
                        <QrCode className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                        <input
                          type="text"
                          value={qrInputMap[tn] ?? ''}
                          onChange={(e) => setQrInputMap((p) => ({ ...p, [tn]: e.target.value }))}
                          placeholder={`Scan or enter parcel QR (${tn})`}
                          className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                        />
                      </div>
                      <button
                        type="button"
                        disabled={actionBusy === tn}
                        onClick={() =>
                          runStageAction(
                            tn,
                            async () => {
                              const res = await lifecycleApi.verifyPickupQr(tn, {
                                qr_payload: qrInputMap[tn]?.trim() || tn,
                                latitude: currentCoords?.latitude,
                                longitude: currentCoords?.longitude,
                              });
                              setVerifiedSummaryMap((prev) => ({ ...prev, [tn]: res.parcel_summary }));
                              return res;
                            },
                            () => `Parcel QR verified for ${tn}! Review collection details and confirm pickup.`,
                            'Parcel QR verification failed.',
                          )
                        }
                        className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <QrCode className="w-3.5 h-3.5" />
                        {actionBusy === tn ? 'Verifying QR...' : 'Scan Parcel QR'}
                      </button>
                    </div>
                  </div>
                )}

                {/* Stage 4: PICKUP_VERIFIED -> Explicit Parcel Pickup Confirmation */}
                {task.action_code === 'CONFIRM_PICKUP_FROM_SENDER' && (
                  <div className="p-3.5 rounded-xl bg-white border border-emerald-300 space-y-2.5">
                    <div className="flex items-center gap-2 text-emerald-800 font-bold text-xs">
                      <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                      QR Verified — Ready for Physical Collection Confirmation
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-xs text-slate-700">
                      <div>Tracking: <strong className="font-mono">{summary?.tracking_number || tn}</strong></div>
                      <div>Sender: <strong>{summary?.sender_name || info.sender_name}</strong></div>
                      <div>Parcel Type: <strong>{summary?.parcel_type || info.parcel_type || 'GENERAL'}</strong></div>
                      <div>Pickup Location: <strong>{summary?.pickup_location || `${info.sender_address}, ${info.sender_city}`}</strong></div>
                      <div>Assigned Agent: <strong>{summary?.assigned_delivery_agent || info.assigned_agent_name || 'You'}</strong></div>
                      <div>Expected Next Destination: <strong>{summary?.expected_next_destination || nextDest?.label || 'Origin Branch'}</strong></div>
                    </div>
                    <p className="p-2.5 rounded-lg bg-slate-100 text-slate-800 text-xs italic border border-slate-200">
                      "{task.confirmation_statement || 'I confirm that I have physically collected this parcel from the sender and accept responsibility for its transportation.'}"
                    </p>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <input
                        type="text"
                        maxLength={6}
                        value={pickupOtpMap[tn] ?? ''}
                        onChange={(e) => setPickupOtpMap((p) => ({ ...p, [tn]: e.target.value.replace(/\D/g, '') }))}
                        placeholder="Sender Pickup OTP (6-digit if issued)"
                        className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                      />
                      <input
                        type="number"
                        step="0.1"
                        min="0.1"
                        value={pickupWeightMap[tn] ?? ''}
                        onChange={(e) => setPickupWeightMap((p) => ({ ...p, [tn]: e.target.value }))}
                        placeholder={`Verified Weight kg (Booked: ${info.weight_kg ?? '--'} kg)`}
                        className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={actionBusy === tn}
                      onClick={() =>
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.confirmPickup(tn, {
                              qr_payload: qrInputMap[tn]?.trim() || tn,
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                              confirmed_acknowledgment: true,
                              pickup_otp_code: pickupOtpMap[tn]?.trim() || undefined,
                              verified_weight_kg: pickupWeightMap[tn] ? Number(pickupWeightMap[tn]) : undefined,
                            }),
                          (res) =>
                            `Pickup confirmed for ${tn}! Next Destination: ${res.next_destination?.label || res.origin_branch?.branch_name || 'Origin Branch'}.`,
                          'Pickup confirmation failed.',
                        )
                      }
                      className="w-full sm:w-auto px-4 py-2.5 rounded-xl bg-[#D4FF24] hover:bg-lime-300 text-[#030407] text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer shadow-xs"
                    >
                      <PackageCheck className="w-4 h-4" />
                      {actionBusy === tn ? 'Confirming Pickup...' : 'I Have Picked Up the Parcel'}
                    </button>
                  </div>
                )}

                {/* Stage 5: Automatic Next Destination Card + Separate Start Transportation Confirmation */}
                {isNextDestCardVisible && nextDest && (
                  <div className="p-3.5 rounded-xl bg-white border border-blue-200 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-[#1558C9] flex items-center gap-1.5">
                        <Building2 className="w-3.5 h-3.5" />
                        {nextDest.heading || (nextDest.next_destination_type === 'RECEIVER' ? 'Next Destination: Receiver Location' : 'Next Destination: Origin Branch')}
                      </span>
                      {nextDest.branch_receiving_available !== null && (
                        <span
                          className={`text-[10px] font-mono px-2 py-0.5 rounded-full ${
                            nextDest.branch_receiving_available
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-rose-100 text-rose-800'
                          }`}
                        >
                          {nextDest.branch_receiving_available ? 'Branch Receiving Open' : 'Branch Receiving Paused'}
                        </span>
                      )}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-xs text-slate-700">
                      <div>Destination: <strong>{nextDest.branch_name || nextDest.label}</strong></div>
                      {nextDest.company_name && <div>Courier Company: <strong>{nextDest.company_name}</strong></div>}
                      <div>Address: <strong>{nextDest.address || '--'}</strong></div>
                      <div>City &amp; District: <strong>{nextDest.city || '--'}{nextDest.district ? `, ${nextDest.district}` : ''}</strong></div>
                      {nextDest.latitude != null && nextDest.longitude != null && (
                        <div>Verified Coords: <span className="font-mono">{Number(nextDest.latitude).toFixed(4)}, {Number(nextDest.longitude).toFixed(4)}</span></div>
                      )}
                      {(nextDest.estimated_distance_km != null || nextDest.estimated_duration_min != null) && (
                        <div>
                          Est. Road Route: <strong>{nextDest.estimated_distance_km ?? '--'} km · ~{Math.round(nextDest.estimated_duration_min ?? 0)} min</strong>
                        </div>
                      )}
                    </div>

                    {task.action_code === 'NAVIGATE_TO_NEXT_PICKUP' ? (
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <span className="text-xs text-amber-800 font-medium">
                          Pending next pickup: {task.multi_parcel_pickup?.next_pickup_tracking_number}
                        </span>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={handleOptimizePickups}
                            className="px-3 py-2 rounded-xl bg-[#030407] text-[#D4FF24] text-xs font-semibold cursor-pointer"
                          >
                            Navigate to Next Pickup
                          </button>
                          <button
                            type="button"
                            disabled={actionBusy === tn}
                            onClick={() =>
                              runStageAction(
                                tn,
                                () =>
                                  lifecycleApi.startTransportation(tn, {
                                    latitude: currentCoords?.latitude,
                                    longitude: currentCoords?.longitude,
                                    confirmed_acknowledgment: true,
                                  }),
                                () => `Started delivery toward Origin Branch for ${tn}.`,
                                'Could not start transportation.',
                              )
                            }
                            className="px-3.5 py-2 rounded-xl bg-[#1558C9] text-white text-xs font-semibold cursor-pointer"
                          >
                            Start Delivery to Branch
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-2 pt-1">
                        <p className="p-2 rounded-lg bg-slate-100 text-slate-700 text-xs italic border border-slate-200">
                          "{task.confirmation_statement || 'I confirm that I am transporting the parcel to the authorized destination.'}"
                        </p>
                        <button
                          type="button"
                          disabled={actionBusy === tn}
                          onClick={() =>
                            runStageAction(
                              tn,
                              () =>
                                lifecycleApi.startTransportation(tn, {
                                  latitude: currentCoords?.latitude,
                                  longitude: currentCoords?.longitude,
                                  confirmed_acknowledgment: true,
                                }),
                              () => `Transportation started for ${tn}. Live road navigation is now active.`,
                              'Could not start transportation.',
                            )
                          }
                          className="px-4 py-2.5 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Navigation className="w-3.5 h-3.5" />
                          {actionBusy === tn
                            ? 'Starting Navigation...'
                            : task.primary_cta || (task.action_code === 'START_DELIVERY_TO_RECEIVER' ? 'Start Delivery to Receiver' : 'Start Delivery to Branch')}
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {/* Stage 7: ARRIVED_AT_BRANCH / DELIVER_TO_ORIGIN_BRANCH -> Scan QR & Hand Over Parcel to Branch */}
                {(task.action_code === 'SCAN_BRANCH_HANDOVER_QR' ||
                  task.action_code === 'DELIVER_TO_ORIGIN_BRANCH') && (
                  <div className="pt-2 border-t border-slate-200 flex flex-wrap items-center gap-2">
                    <div className="relative flex-1 min-w-[200px]">
                      <QrCode className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={qrInputMap[tn] ?? ''}
                        onChange={(e) => setQrInputMap((p) => ({ ...p, [tn]: e.target.value }))}
                        placeholder={`Scan parcel QR for branch handover (${tn})`}
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={actionBusy === tn}
                      onClick={() =>
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.initiateHandover({
                              tracking_number: tn,
                              handover_type: 'PICKUP_TO_ORIGIN_BRANCH',
                              qr_payload: qrInputMap[tn]?.trim() || tn,
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                            }),
                          (res) =>
                            `Branch handover #${res.handover_code} requested! Receiving staff must scan QR to confirm.`,
                          'Failed to initiate branch handover.',
                        )
                      }
                      className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <ArrowRight className="w-3.5 h-3.5" />
                      {actionBusy === tn ? 'Submitting...' : 'Hand Over Parcel to Branch'}
                    </button>
                  </div>
                )}

                {/* Two-Party Branch Handover Pending */}
                {task.action_code === 'AWAITING_BRANCH_HANDOVER_ACK' && (
                  <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    Waiting for Branch Receipt Confirmation: receiving branch staff must scan parcel QR independently.
                  </div>
                )}

                {/* Destination Branch Collection (Scenario C Last Mile) */}
                {task.action_code === 'COLLECT_AT_DESTINATION_BRANCH' && task.pending_handover && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200">
                    <div className="relative flex-1 min-w-[200px]">
                      <QrCode className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={qrInputMap[tn] ?? ''}
                        onChange={(e) => setQrInputMap((p) => ({ ...p, [tn]: e.target.value }))}
                        placeholder={`Scan parcel QR at branch desk (${tn})`}
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={actionBusy === tn || !task.pending_handover.can_confirm}
                      onClick={() =>
                        runStageAction(
                          tn,
                          () =>
                            lifecycleApi.confirmHandover(task.pending_handover.id, {
                              qr_payload: qrInputMap[tn]?.trim() || tn,
                              latitude: currentCoords?.latitude,
                              longitude: currentCoords?.longitude,
                            }),
                          () => `Collected ${tn} from Destination Branch! Click Start Delivery to Receiver when departing.`,
                          'Collection confirmation failed.',
                        )
                      }
                      className="px-4 py-2 rounded-xl bg-[#D4FF24] hover:bg-lime-300 text-[#030407] text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      {actionBusy === tn ? 'Verifying...' : 'Confirm Collection from Branch'}
                    </button>
                  </div>
                )}

                {/* Receiver Reached -> Scan Parcel QR for Delivery -> Request Receiver Confirmation */}
                {(task.action_code === 'VERIFY_RECEIVER_AND_DELIVER' ||
                  task.action_code === 'WAITING_RECEIVER_VERIFICATION') && (
                  <div className="pt-2 border-t border-slate-200 space-y-2.5">
                    {!deliveryQrVerifiedMap[tn] && task.action_code === 'VERIFY_RECEIVER_AND_DELIVER' && (
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="relative flex-1 min-w-[200px]">
                          <QrCode className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                          <input
                            type="text"
                            value={qrInputMap[tn] ?? ''}
                            onChange={(e) => setQrInputMap((p) => ({ ...p, [tn]: e.target.value }))}
                            placeholder={`Scan parcel QR for delivery (${tn})`}
                            className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                          />
                        </div>
                        <button
                          type="button"
                          disabled={actionBusy === tn}
                          onClick={() =>
                            runStageAction(
                              tn,
                              async () => {
                                const res = await lifecycleApi.verifyDeliveryQr(tn, {
                                  qr_payload: qrInputMap[tn]?.trim() || tn,
                                });
                                setDeliveryQrVerifiedMap((p) => ({ ...p, [tn]: true }));
                                return res;
                              },
                              () => `Parcel QR verified at receiver doorstep! Now request receiver confirmation.`,
                              'Delivery QR verification failed.',
                            )
                          }
                          className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <QrCode className="w-3.5 h-3.5" />
                          Scan Parcel QR for Delivery
                        </button>
                      </div>
                    )}

                    {(deliveryQrVerifiedMap[tn] || task.action_code === 'WAITING_RECEIVER_VERIFICATION') && (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs text-slate-600">
                          {task.action_code === 'WAITING_RECEIVER_VERIFICATION'
                            ? 'Waiting for QR, OTP and Signature from receiver.'
                            : 'QR verified. Send 6-digit OTP & confirmation portal link to receiver:'}
                        </span>
                        <button
                          type="button"
                          disabled={actionBusy === tn}
                          onClick={() =>
                            runStageAction(
                              tn,
                              async () => {
                                const res = await deliveryConfirmationApi.initiate(tn);
                                setConfirmSessionMap((prev) => ({ ...prev, [tn]: res }));
                                return res;
                              },
                              (res) => `Secure confirmation link & 6-digit OTP sent to ${res.sent_to}.`,
                              'Failed to initiate receiver confirmation.',
                            )
                          }
                          className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Send className="w-3.5 h-3.5" />
                          {actionBusy === tn ? 'Sending OTP...' : 'Request Receiver Confirmation'}
                        </button>
                      </div>
                    )}

                    {session && (
                      <div className="p-3 rounded-lg bg-white border border-emerald-200 text-xs space-y-1">
                        <div className="font-semibold text-emerald-800">
                          OTP dispatched to {session.sent_to} (Never shown on agent screen)
                        </div>
                        <div className="text-slate-600 break-all font-mono text-[11px]">
                          Receiver Portal:{' '}
                          <a
                            href={session.confirmation_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[#1558C9] underline"
                          >
                            {confirmFullUrl}
                          </a>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {linehaulTasks.map((m) => (
            <div key={m.manifest_id} className="p-4 rounded-xl border border-blue-200 bg-blue-50/40 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <Truck className="w-4 h-4 text-[#1558C9]" />
                  <span className="font-mono font-bold text-xs text-slate-900">{m.manifest_number}</span>
                  <Badge status={m.status} />
                  {m.company_name && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700">
                      {m.company_name}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-700 mt-1">
                  {m.origin_branch_name || 'Origin'} → {m.dest_branch_name || 'Destination'} · Verified{' '}
                  {m.loaded_verified_count}/{m.expected_parcel_count} items
                  {m.vehicle_number ? ` · Vehicle: ${m.vehicle_number}` : ''}
                  {m.driver_name ? ` · Driver: ${m.driver_name}${m.driver_employee_code ? ` (${m.driver_employee_code})` : ''}` : ''}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {!m.driver_accepted_at && m.status !== 'IN_TRANSIT' && m.status !== 'ARRIVED' && (
                  <button
                    type="button"
                    disabled={actionBusy === m.manifest_number}
                    onClick={() =>
                      runStageAction(
                        m.manifest_number,
                        () => linehaulApi.acceptManifest(m.manifest_id),
                        () => `Transport manifest ${m.manifest_number} accepted.`,
                        'Failed to accept manifest.',
                      )
                    }
                    className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer"
                  >
                    Accept Transport Assignment
                  </button>
                )}
                {m.driver_accepted_at && (m.status === 'DRAFT' || m.status === 'SEALED') && (
                  <button
                    type="button"
                    disabled={actionBusy === m.manifest_number}
                    onClick={() =>
                      runStageAction(
                        m.manifest_number,
                        () => linehaulApi.dispatchManifest(m.manifest_id, {}),
                        () => `Intercity transportation started for ${m.manifest_number}.`,
                        'Failed to start intercity transportation.',
                      )
                    }
                    className="px-3 py-1.5 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold cursor-pointer"
                  >
                    Start Transportation to Destination Branch
                  </button>
                )}
                {m.status === 'IN_TRANSIT' && (
                  <button
                    type="button"
                    disabled={actionBusy === m.manifest_number}
                    onClick={() =>
                      runStageAction(
                        m.manifest_number,
                        () => linehaulApi.arriveManifest(m.manifest_id, { seal_intact: true }),
                        () => `Marked arrived at destination branch for ${m.manifest_number}.`,
                        'Failed to confirm branch arrival.',
                      )
                    }
                    className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-bold cursor-pointer"
                  >
                    I Have Reached the Destination Branch
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
