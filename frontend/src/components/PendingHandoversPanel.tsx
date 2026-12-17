import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert, ShieldCheck } from 'lucide-react';
import { lifecycleApi } from '../api';
import { formatApiError } from '../api/client';

interface PendingHandoversPanelProps {
  onConfirmed?: () => void;
}

export const PendingHandoversPanel: React.FC<PendingHandoversPanelProps> = ({ onConfirmed }) => {
  const [handovers, setHandovers] = useState<any[]>([]);
  const [qrMap, setQrMap] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadHandovers = useCallback(async () => {
    try {
      const res = await lifecycleApi.listPendingHandovers();
      setHandovers(res.handovers || []);
    } catch {
      // ignore if user has no handovers
    }
  }, []);

  useEffect(() => {
    loadHandovers();
  }, [loadHandovers]);

  const handleConfirm = async (h: any) => {
    setBusyId(h.id);
    setMsg(null);
    try {
      const res = await lifecycleApi.confirmHandover(h.id, {
        qr_payload: qrMap[h.id]?.trim() || h.tracking_number,
      });
      setMsg({
        type: 'ok',
        text: `Two-party handover ${res.handover_code} confirmed for ${res.tracking_number} -> ${res.new_parcel_status}`,
      });
      await loadHandovers();
      onConfirmed?.();
    } catch (err: any) {
      setMsg({ type: 'err', text: formatApiError(err, 'Handover acknowledgment failed.') });
    } finally {
      setBusyId(null);
    }
  };

  if (handovers.length === 0 && !msg) return null;

  return (
    <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-[#1558C9]" />
          <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--ink)]">
            Pending Two-Party Custody Handovers ({handovers.length})
          </h3>
        </div>
        <button
          type="button"
          onClick={loadHandovers}
          className="text-[11px] font-medium text-[#1558C9] hover:underline cursor-pointer"
        >
          Refresh
        </button>
      </div>

      {msg && (
        <div
          className={`p-2.5 rounded-lg text-xs border ${
            msg.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          {msg.text}
        </div>
      )}

      <div className="space-y-2.5">
        {handovers.map((h) => (
          <div
            key={h.id}
            className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-3 text-xs"
          >
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono font-bold text-[#1558C9]">{h.tracking_number}</span>
                <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 font-mono text-[10px] font-semibold">
                  {h.handover_type}
                </span>
              </div>
              <p className="text-[11px] text-slate-600 mt-0.5">
                Initiated by <strong>{h.initiated_by_name}</strong> · Handover #{h.handover_code}
              </p>
            </div>
            {h.can_confirm ? (
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={qrMap[h.id] ?? ''}
                  onChange={(e) => setQrMap((p) => ({ ...p, [h.id]: e.target.value }))}
                  placeholder={`Scan QR (${h.tracking_number})`}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-mono w-44"
                />
                <button
                  type="button"
                  disabled={busyId === h.id}
                  onClick={() => handleConfirm(h)}
                  className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center gap-1 cursor-pointer"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {busyId === h.id ? 'Verifying...' : 'Confirm Receipt'}
                </button>
              </div>
            ) : (
              <span className="inline-flex items-center gap-1 text-[11px] text-amber-700 font-medium">
                <ShieldAlert className="w-3.5 h-3.5" />
                Waiting for second-party QR confirmation
              </span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
