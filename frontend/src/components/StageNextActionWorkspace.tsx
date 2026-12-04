import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  MapPin,
  Navigation,
  PackageCheck,
  QrCode,
  Send,
  ShieldCheck,
  Truck,
} from 'lucide-react';
import { deliveryConfirmationApi, lifecycleApi } from '../api';
import { formatApiError } from '../api/client';
import { Badge } from './Badge';

interface StageNextActionWorkspaceProps {
  currentCoords?: { latitude: number; longitude: number } | null;
  onTaskUpdated?: () => void;
}

export const StageNextActionWorkspace: React.FC<StageNextActionWorkspaceProps> = ({
  currentCoords,
  onTaskUpdated,
}) => {
  const [tasks, setTasks] = useState<any[]>([]);
  const [linehaulTasks, setLinehaulTasks] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [qrInputMap, setQrInputMap] = useState<Record<string, string>>({});
  const [confirmSessionMap, setConfirmSessionMap] = useState<Record<string, any>>({});
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadTasks = useCallback(async () => {
    try {
      setLoading(true);
      const data = await lifecycleApi.getMyTasks();
      setTasks(data.parcel_tasks || []);
      setLinehaulTasks(data.linehaul_tasks || []);
    } catch {
      // ignore if user has no tasks endpoint access
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTasks();
  }, [loadTasks]);

  const handleConfirmPickup = async (tn: string) => {
    setActionBusy(tn);
    setFeedback(null);
    try {
      const res = await lifecycleApi.confirmPickup(tn, {
        qr_payload: qrInputMap[tn]?.trim() || tn,
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setFeedback({
        type: 'ok',
        text: `Pickup verified for ${tn}. Next step: Deliver parcel to ${res.origin_branch?.branch_name || 'Origin Branch'}.`,
      });
      await loadTasks();
      onTaskUpdated?.();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Pickup QR confirmation failed.') });
    } finally {
      setActionBusy(null);
    }
  };

  const handleInitiateBranchHandover = async (tn: string) => {
    setActionBusy(tn);
    setFeedback(null);
    try {
      const res = await lifecycleApi.initiateHandover({
        tracking_number: tn,
        handover_type: 'PICKUP_TO_ORIGIN_BRANCH',
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setFeedback({
        type: 'ok',
        text: `Origin branch handover #${res.handover_code} sent! Waiting for branch employee QR acknowledgment.`,
      });
      await loadTasks();
      onTaskUpdated?.();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to initiate branch handover.') });
    } finally {
      setActionBusy(null);
    }
  };

  const handleConfirmLastMileCollect = async (tn: string, handoverId: number) => {
    setActionBusy(tn);
    setFeedback(null);
    try {
      await lifecycleApi.confirmHandover(handoverId, {
        qr_payload: qrInputMap[tn]?.trim() || tn,
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setFeedback({
        type: 'ok',
        text: `Parcel ${tn} collected from branch! Status is now OUT_FOR_DELIVERY. Navigate to receiver.`,
      });
      await loadTasks();
      onTaskUpdated?.();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Collection confirmation failed.') });
    } finally {
      setActionBusy(null);
    }
  };

  const handleInitiateDeliveryOtp = async (tn: string) => {
    setActionBusy(tn);
    setFeedback(null);
    try {
      const res = await deliveryConfirmationApi.initiate(tn);
      setConfirmSessionMap((prev) => ({ ...prev, [tn]: res }));
      setFeedback({
        type: 'ok',
        text: `Secure confirmation link created & 6-digit OTP sent to ${res.sent_to}. Ask receiver to open link & sign.`,
      });
      await loadTasks();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Failed to initiate receiver OTP confirmation.') });
    } finally {
      setActionBusy(null);
    }
  };

  if (loading && tasks.length === 0 && linehaulTasks.length === 0) {
    return null;
  }

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-[10px] font-mono uppercase tracking-wider font-bold text-[#1558C9]">
            STAGE-AWARE WORKFLOW GUIDANCE
          </span>
          <h3 className="text-base font-bold text-slate-900">Your Next Required Actions</h3>
        </div>
        <button
          type="button"
          onClick={loadTasks}
          className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50 cursor-pointer"
        >
          Refresh Tasks
        </button>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-xl text-xs border ${
            feedback.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {tasks.length === 0 && linehaulTasks.length === 0 ? (
        <p className="text-xs text-slate-500">No active pickup, handover, or delivery tasks assigned right now.</p>
      ) : (
        <div className="space-y-3">
          {tasks.map((task) => {
            const tn = task.tracking_number;
            const session = confirmSessionMap[tn];
            const confirmFullUrl =
              session && typeof window !== 'undefined'
                ? `${window.location.origin}${session.confirmation_url}`
                : session?.confirmation_url;

            return (
              <div
                key={tn}
                className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-xs text-[#1558C9]">{tn}</span>
                      <Badge status={task.parcel_status} />
                    </div>
                    <h4 className="text-sm font-bold text-slate-900 mt-1">{task.title}</h4>
                    <p className="text-xs text-slate-600">{task.subtitle}</p>
                  </div>
                  {task.navigation_target?.latitude && task.navigation_target?.longitude && (
                    <a
                      href={`https://www.google.com/maps/dir/?api=1&destination=${task.navigation_target.latitude},${task.navigation_target.longitude}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-semibold hover:opacity-90"
                    >
                      <Navigation className="w-3.5 h-3.5" />
                      Navigate: {task.navigation_target.label}
                    </a>
                  )}
                </div>

                {/* Contextual stage-only action controls */}
                {(task.action_code === 'CONFIRM_PICKUP_FROM_SENDER' ||
                  task.action_code === 'COLLECT_AT_DESTINATION_BRANCH') && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200">
                    <div className="relative flex-1 min-w-[200px]">
                      <QrCode className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={qrInputMap[tn] ?? ''}
                        onChange={(e) => setQrInputMap((p) => ({ ...p, [tn]: e.target.value }))}
                        placeholder={`Scan or confirm parcel QR (${tn})`}
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-mono"
                      />
                    </div>
                    {task.action_code === 'CONFIRM_PICKUP_FROM_SENDER' ? (
                      <button
                        type="button"
                        disabled={actionBusy === tn}
                        onClick={() => handleConfirmPickup(tn)}
                        className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <PackageCheck className="w-3.5 h-3.5" />
                        {actionBusy === tn ? 'Confirming...' : 'Confirm Pickup from Sender'}
                      </button>
                    ) : task.pending_handover ? (
                      <button
                        type="button"
                        disabled={actionBusy === tn || !task.pending_handover.can_confirm}
                        onClick={() => handleConfirmLastMileCollect(tn, task.pending_handover.id)}
                        className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        {actionBusy === tn ? 'Verifying...' : 'Confirm Collection from Branch'}
                      </button>
                    ) : null}
                  </div>
                )}

                {task.action_code === 'DELIVER_TO_ORIGIN_BRANCH' && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200">
                    <span className="text-xs text-slate-600 flex items-center gap-1.5">
                      <MapPin className="w-3.5 h-3.5 text-[#1558C9]" />
                      Initiate physical handover once you reach the Origin Branch counter.
                    </span>
                    <button
                      type="button"
                      disabled={actionBusy === tn}
                      onClick={() => handleInitiateBranchHandover(tn)}
                      className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <ArrowRight className="w-3.5 h-3.5" />
                      {actionBusy === tn ? 'Submitting...' : 'Handover to Origin Branch'}
                    </button>
                  </div>
                )}

                {task.action_code === 'AWAITING_BRANCH_HANDOVER_ACK' && (
                  <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    Two-party custody active: Origin branch staff must scan parcel QR to acknowledge receipt.
                  </div>
                )}

                {task.action_code === 'VERIFY_RECEIVER_AND_DELIVER' && (
                  <div className="pt-2 border-t border-slate-200 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs text-slate-600">
                        Receiver verifies 6-digit OTP &amp; signs directly on their device:
                      </span>
                      <button
                        type="button"
                        disabled={actionBusy === tn}
                        onClick={() => handleInitiateDeliveryOtp(tn)}
                        className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <Send className="w-3.5 h-3.5" />
                        {actionBusy === tn ? 'Sending OTP...' : 'Send Receiver OTP & Confirmation Link'}
                      </button>
                    </div>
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
                <div className="flex items-center gap-2">
                  <Truck className="w-4 h-4 text-[#1558C9]" />
                  <span className="font-mono font-bold text-xs text-slate-900">{m.manifest_number}</span>
                  <Badge status={m.status} />
                </div>
                <p className="text-xs text-slate-600 mt-1">
                  {m.origin_branch_name || 'Origin'} → {m.dest_branch_name || 'Destination'} · Verified{' '}
                  {m.loaded_verified_count}/{m.expected_parcel_count} items
                </p>
              </div>
              <span className="text-[11px] font-mono font-semibold text-[#1558C9]">{m.action}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
