import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CalendarClock, CheckCircle2, RefreshCw, RotateCcw } from 'lucide-react';
import { ndrApi, returnsApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { StatusBadge } from '../design-system/components/StatusBadge';

export const ReturnsAndNdrPage: React.FC = () => {
  const { user } = useAuth();
  const isManager = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(user?.role || '');
  const isStaff = user?.role !== 'CUSTOMER';

  const [tab, setTab] = useState<'ndr' | 'reschedule' | 'returns'>(isManager ? 'ndr' : 'returns');
  const [ndrQueue, setNdrQueue] = useState<any[]>([]);
  const [reschedules, setReschedules] = useState<any[]>([]);
  const [returns, setReturns] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [reschedForm, setReschedForm] = useState({
    tracking_number: '',
    request_type: 'DELIVERY' as 'PICKUP' | 'DELIVERY',
    requested_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
    time_window: 'AFTERNOON_12_16' as 'MORNING_09_12' | 'AFTERNOON_12_16' | 'EVENING_16_20',
    reason: '',
    updated_address: '',
  });

  const [returnForm, setReturnForm] = useState({
    tracking_number: '',
    return_type: 'CUSTOMER_RETURN' as 'CUSTOMER_RETURN' | 'RTO_FAILED_DELIVERY' | 'OPERATIONAL_EXCEPTION',
    reason_code: 'DAMAGED_ITEM',
    reason_notes: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ndrRes, rschRes, retRes] = await Promise.all([
        isStaff ? ndrApi.getQueue().catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
        ndrApi.listReschedules().catch(() => []),
        returnsApi.list().catch(() => []),
      ]);
      setNdrQueue(ndrRes?.items || []);
      setReschedules(rschRes || []);
      setReturns(retRes || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load NDR & reverse logistics records.');
    } finally {
      setLoading(false);
    }
  }, [isStaff]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleNdrAction = async (trackingNumber: string, action: 'SCHEDULE_REATTEMPT' | 'INITIATE_RTO' | 'HOLD_PARCEL') => {
    setBanner(null);
    setError(null);
    try {
      const res = await ndrApi.actionParcel(trackingNumber, { action });
      setBanner(`NDR action ${action} applied on ${trackingNumber} (${res.parcel_status || res.status}).`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'NDR action failed.');
    }
  };

  const handleCreateReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);
    try {
      await ndrApi.createReschedule({
        tracking_number: reschedForm.tracking_number,
        request_type: reschedForm.request_type,
        requested_date: reschedForm.requested_date,
        time_window: reschedForm.time_window,
        reason: reschedForm.reason,
        updated_address: reschedForm.updated_address || undefined,
      });
      setBanner(`Reschedule request submitted for ${reschedForm.tracking_number}.`);
      setReschedForm((f) => ({ ...f, tracking_number: '', reason: '', updated_address: '' }));
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit reschedule request.');
    }
  };

  const handleCreateReturn = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);
    try {
      const created = await returnsApi.create(returnForm);
      setBanner(`Return request ${created.return_code} created cleanly.`);
      setReturnForm((f) => ({ ...f, tracking_number: '', reason_notes: '' }));
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit return request.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Failed Deliveries (NDR), Rescheduling & Returns"
        subtitle="Manage non-delivery reports, time-window rescheduling, Return-to-Origin (RTO), and post-delivery customer returns while preserving POD history."
        actions={
          <button
            type="button"
            onClick={() => loadData()}
            className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      {banner && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{banner}</div>}
      {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>}

      <div className="flex flex-wrap gap-2">
        {isStaff && (
          <button
            type="button"
            onClick={() => setTab('ndr')}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer ${
              tab === 'ndr' ? 'bg-[#030407] text-[#D4FF24]' : 'bg-white border border-slate-200 text-slate-700'
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5 inline mr-1.5" />
            NDR Queue ({ndrQueue.length})
          </button>
        )}
        <button
          type="button"
          onClick={() => setTab('reschedule')}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer ${
            tab === 'reschedule' ? 'bg-[#030407] text-[#D4FF24]' : 'bg-white border border-slate-200 text-slate-700'
          }`}
        >
          <CalendarClock className="w-3.5 h-3.5 inline mr-1.5" />
          Rescheduling ({reschedules.length})
        </button>
        <button
          type="button"
          onClick={() => setTab('returns')}
          className={`px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer ${
            tab === 'returns' ? 'bg-[#030407] text-[#D4FF24]' : 'bg-white border border-slate-200 text-slate-700'
          }`}
        >
          <RotateCcw className="w-3.5 h-3.5 inline mr-1.5" />
          Returns &amp; Reverse Logistics ({returns.length})
        </button>
      </div>

      {tab === 'ndr' && isStaff && (
        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
          {ndrQueue.length === 0 ? (
            <p className="text-xs text-slate-500">No pending NDR failed-delivery shipments.</p>
          ) : (
            ndrQueue.map((item) => (
              <div key={item.parcel_id} className="p-3.5 rounded-xl border border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
                <div>
                  <div className="flex items-center gap-2 font-mono font-bold text-slate-900">
                    <span>{item.tracking_number}</span>
                    <StatusBadge status={item.delivery_status} size="sm" />
                    <span className="text-slate-500">Attempts: {item.attempt_count}/{item.max_attempts}</span>
                  </div>
                  <p className="text-slate-600 mt-1">
                    {item.receiver_name} · {item.receiver_city} · Reason: {item.latest_failure_reason || 'Recorded NDR failure'}
                  </p>
                </div>
                {isManager && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={item.rto_recommended}
                      onClick={() => handleNdrAction(item.tracking_number, 'SCHEDULE_REATTEMPT')}
                      className="px-3 py-1.5 rounded-lg bg-[#1558C9] text-white font-semibold disabled:opacity-40 cursor-pointer"
                    >
                      Schedule Reattempt
                    </button>
                    <button
                      type="button"
                      onClick={() => handleNdrAction(item.tracking_number, 'INITIATE_RTO')}
                      className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold cursor-pointer"
                    >
                      Initiate RTO
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === 'reschedule' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <form onSubmit={handleCreateReschedule} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-slate-900">Request Pickup / Delivery Reschedule</h2>
            <input
              required
              value={reschedForm.tracking_number}
              onChange={(e) => setReschedForm({ ...reschedForm, tracking_number: e.target.value })}
              placeholder="Tracking number (e.g. LF-VNR-2026-01001)"
              className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
            />
            <div className="grid grid-cols-3 gap-2">
              <select
                value={reschedForm.request_type}
                onChange={(e) => setReschedForm({ ...reschedForm, request_type: e.target.value as any })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              >
                <option value="DELIVERY">Delivery</option>
                <option value="PICKUP">Pickup</option>
              </select>
              <input
                type="date"
                required
                value={reschedForm.requested_date}
                onChange={(e) => setReschedForm({ ...reschedForm, requested_date: e.target.value })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              />
              <select
                value={reschedForm.time_window}
                onChange={(e) => setReschedForm({ ...reschedForm, time_window: e.target.value as any })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              >
                <option value="MORNING_09_12">09:00 - 12:00</option>
                <option value="AFTERNOON_12_16">12:00 - 16:00</option>
                <option value="EVENING_16_20">16:00 - 20:00</option>
              </select>
            </div>
            <input
              value={reschedForm.updated_address}
              onChange={(e) => setReschedForm({ ...reschedForm, updated_address: e.target.value })}
              placeholder="Optional updated street address"
              className="w-full px-3 py-2 rounded-xl border border-slate-200"
            />
            <textarea
              required
              minLength={3}
              value={reschedForm.reason}
              onChange={(e) => setReschedForm({ ...reschedForm, reason: e.target.value })}
              placeholder="Reschedule reason"
              rows={2}
              className="w-full px-3 py-2 rounded-xl border border-slate-200"
            />
            <button type="submit" className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold cursor-pointer">
              Submit Reschedule Request
            </button>
          </form>

          <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5 text-xs">
            <h2 className="text-sm font-bold text-slate-900">Reschedule Requests</h2>
            {reschedules.map((r) => (
              <div key={r.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50 flex items-center justify-between gap-2">
                <div>
                  <p className="font-mono font-bold text-slate-900">
                    {r.tracking_number} · {r.request_type} ({r.requested_date} {r.time_window})
                  </p>
                  <p className="text-slate-600">{r.reason} · Status: <strong>{r.status}</strong></p>
                </div>
                {isManager && r.status === 'REQUESTED' && (
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => ndrApi.reviewReschedule(r.id, { decision: 'APPROVE' }).then(loadData)}
                      className="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold cursor-pointer"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => ndrApi.reviewReschedule(r.id, { decision: 'REJECT' }).then(loadData)}
                      className="px-2.5 py-1 rounded bg-rose-600 text-white font-semibold cursor-pointer"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'returns' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <form onSubmit={handleCreateReturn} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-slate-900">Initiate Return / Reverse Pickup</h2>
            <input
              required
              value={returnForm.tracking_number}
              onChange={(e) => setReturnForm({ ...returnForm, tracking_number: e.target.value })}
              placeholder="Tracking number"
              className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={returnForm.return_type}
                onChange={(e) => setReturnForm({ ...returnForm, return_type: e.target.value as any })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              >
                <option value="CUSTOMER_RETURN">Post-Delivery Customer Return</option>
                {isStaff && <option value="RTO_FAILED_DELIVERY">RTO Failed Delivery</option>}
                {isStaff && <option value="OPERATIONAL_EXCEPTION">Operational Return</option>}
              </select>
              <select
                value={returnForm.reason_code}
                onChange={(e) => setReturnForm({ ...returnForm, reason_code: e.target.value })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              >
                <option value="DAMAGED_ITEM">Damaged Item</option>
                <option value="WRONG_ITEM">Wrong Item Delivered</option>
                <option value="RECEIVER_REFUSED">Receiver Refused</option>
                <option value="MAX_ATTEMPTS_EXCEEDED">Max Attempts Exceeded</option>
              </select>
            </div>
            <textarea
              rows={2}
              value={returnForm.reason_notes}
              onChange={(e) => setReturnForm({ ...returnForm, reason_notes: e.target.value })}
              placeholder="Detailed return explanation"
              className="w-full px-3 py-2 rounded-xl border border-slate-200"
            />
            <button type="submit" className="px-4 py-2 rounded-xl bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer">
              Submit Return Request
            </button>
          </form>

          <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5 text-xs">
            <h2 className="text-sm font-bold text-slate-900">Return Requests &amp; RTO Lifecycle</h2>
            {returns.map((ret) => (
              <div key={ret.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-slate-900">
                    {ret.return_code} · {ret.tracking_number}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-blue-50 text-[#1558C9] font-semibold">{ret.status}</span>
                </div>
                <p className="text-slate-600">{ret.return_type} · {ret.reason_code}</p>
                {isManager && ret.status !== 'COMPLETED' && ret.status !== 'REJECTED' && (
                  <div className="flex flex-wrap gap-1.5">
                    {ret.status === 'REQUESTED' && (
                      <button
                        type="button"
                        onClick={() => returnsApi.action(ret.return_code, { action: 'APPROVE' }).then(loadData)}
                        className="px-2.5 py-1 rounded bg-[#1558C9] text-white font-semibold cursor-pointer"
                      >
                        Approve
                      </button>
                    )}
                    {ret.status !== 'IN_TRANSIT' && ret.status !== 'RECEIVED_AT_ORIGIN' && (
                      <button
                        type="button"
                        onClick={() => returnsApi.action(ret.return_code, { action: 'MARK_IN_TRANSIT' }).then(loadData)}
                        className="px-2.5 py-1 rounded bg-slate-800 text-white font-semibold cursor-pointer"
                      >
                        Mark In Transit
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => returnsApi.action(ret.return_code, { action: 'RECEIVE_ORIGIN' }).then(loadData)}
                      className="px-2.5 py-1 rounded bg-indigo-600 text-white font-semibold cursor-pointer"
                    >
                      Receive at Origin
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        returnsApi
                          .action(ret.return_code, { action: 'COMPLETE_HANDOVER', issue_refund: true })
                          .then(loadData)
                      }
                      className="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold inline-flex items-center gap-1 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      Complete Return Handover
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
