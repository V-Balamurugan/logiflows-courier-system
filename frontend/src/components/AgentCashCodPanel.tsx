import React, { useCallback, useEffect, useState } from 'react';
import { IndianRupee, Receipt, RefreshCw, Send } from 'lucide-react';
import { branchApi, financeApi, parcelApi } from '../api';
import { Branch, Parcel } from '../types';

export const AgentCashCodPanel: React.FC = () => {
  const [summary, setSummary] = useState<any>({ cod_collections: [], cash_collections: [], remittances: [] });
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [parcelId, setParcelId] = useState('');
  const [collectMode, setCollectMode] = useState<'COD' | 'CASH_SHIPPING'>('COD');
  const [merchantCod, setMerchantCod] = useState('0.00');
  const [shippingAmt, setShippingAmt] = useState('0.00');
  const [paymentMode, setPaymentMode] = useState<'CASH' | 'UPI_QR' | 'POS_CARD'>('CASH');
  const [branchId, setBranchId] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    try {
      const [res, plist, blist] = await Promise.all([
        financeApi.getCodSummary(),
        parcelApi.list().catch(() => []),
        branchApi.list().catch(() => []),
      ]);
      setSummary(res);
      setParcels(Array.isArray(plist) ? plist : []);
      setBranches(Array.isArray(blist) ? blist : []);
    } catch {
      // ignore if unauthorized
    }
  }, []);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const handleRecordCollection = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    try {
      const pid = parseInt(parcelId, 10);
      if (!pid) {
        setErr('Enter a valid numeric Parcel ID.');
        return;
      }
      if (collectMode === 'COD') {
        const res = await financeApi.recordCodCollection({
          parcel_id: pid,
          collected_merchant_cod_amount: Number(merchantCod || 0),
          collected_shipping_amount: Number(shippingAmt || 0),
          payment_mode: paymentMode,
        });
        setMsg(`COD recorded (${res.receipt_number}). Merchant COD kept separate from shipping revenue.`);
      } else {
        const res = await financeApi.recordCashCollection({
          parcel_id: pid,
          collected_shipping_amount: Number(shippingAmt || 0),
          collection_stage: 'DELIVERY',
        });
        setMsg(`Shipping cash receipt issued: ${res.receipt_number}`);
      }
      setParcelId('');
      loadSummary();
    } catch (error: any) {
      setErr(error?.response?.data?.detail || 'Failed to record collection.');
    }
  };

  const pendingCashIds = (summary.cash_collections || [])
    .filter((c: any) => !c.remittance_id)
    .map((c: any) => c.id);
  const pendingCodIds = (summary.cod_collections || [])
    .filter((c: any) => !c.remittance_id)
    .map((c: any) => c.id);

  const handleSubmitRemittance = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    try {
      const bid = parseInt(branchId, 10);
      if (!bid) {
        setErr('Enter your receiving Branch ID.');
        return;
      }
      const res = await financeApi.submitRemittance({
        branch_id: bid,
        cash_collection_ids: pendingCashIds,
        cod_collection_ids: pendingCodIds,
      });
      setMsg(`Remittance ${res.remittance_ref} submitted (Total INR ${res.declared_total}) awaiting manager acknowledgement.`);
      loadSummary();
    } catch (error: any) {
      setErr(error?.response?.data?.detail || 'Failed to submit cash remittance.');
    }
  };

  return (
    <div className="p-4 sm:p-5 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] shadow-card space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <IndianRupee className="w-4 h-4 text-[#1558C9]" />
          <h3 className="font-heading font-bold text-sm text-[var(--color-ink)]">
            Cash &amp; COD Collection / Branch Remittance
          </h3>
        </div>
        <button
          type="button"
          onClick={loadSummary}
          className="p-1.5 rounded-lg border border-[var(--color-line)] text-xs text-[var(--color-ink-2)] cursor-pointer"
          aria-label="Refresh cash summary"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      </div>

      {msg && <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{msg}</div>}
      {err && <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs">{err}</div>}

      <form onSubmit={handleRecordCollection} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2 text-xs">
        <select
          aria-label="Collection Type"
          value={collectMode}
          onChange={(e) => setCollectMode(e.target.value as 'COD' | 'CASH_SHIPPING')}
          className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
        >
          <option value="COD">Merchant COD Handover</option>
          <option value="CASH_SHIPPING">Shipping Cash Only</option>
        </select>
        {parcels.length > 0 ? (
          <select
            aria-label="Select Parcel"
            required
            value={parcelId}
            onChange={(e) => setParcelId(e.target.value)}
            className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
          >
            <option value="">Select Assigned / Active Parcel</option>
            {parcels.map((p) => (
              <option key={p.id} value={p.id}>
                {p.tracking_number} · {p.receiver_city} (#{p.id})
              </option>
            ))}
          </select>
        ) : (
          <input
            type="number"
            required
            placeholder="Parcel ID"
            value={parcelId}
            onChange={(e) => setParcelId(e.target.value)}
            className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
          />
        )}
        {collectMode === 'COD' && (
          <input
            type="number"
            step="0.01"
            required
            placeholder="Merchant COD INR"
            value={merchantCod}
            onChange={(e) => setMerchantCod(e.target.value)}
            className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
          />
        )}
        <input
          type="number"
          step="0.01"
          placeholder="Shipping INR (if due)"
          value={shippingAmt}
          onChange={(e) => setShippingAmt(e.target.value)}
          className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
        />
        <div className="flex gap-1.5">
          {collectMode === 'COD' && (
            <select
              value={paymentMode}
              onChange={(e) => setPaymentMode(e.target.value as any)}
              className="px-2 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)]"
            >
              <option value="CASH">CASH</option>
              <option value="UPI_QR">UPI</option>
              <option value="POS_CARD">CARD</option>
            </select>
          )}
          <button
            type="submit"
            className="flex-1 px-3 py-2 rounded-xl bg-[#030407] text-[#D4FF24] font-bold inline-flex items-center justify-center gap-1 cursor-pointer"
          >
            <Receipt className="w-3.5 h-3.5" />
            Record
          </button>
        </div>
      </form>

      {(pendingCashIds.length > 0 || pendingCodIds.length > 0) && (
        <form onSubmit={handleSubmitRemittance} className="pt-3 border-t border-[var(--color-line)] flex flex-wrap items-center gap-2 text-xs">
          <span className="font-mono text-[var(--color-ink-2)]">
            Pending Handover: {pendingCodIds.length} COD + {pendingCashIds.length} Cash receipts
          </span>
          {branches.length > 0 ? (
            <select
              aria-label="Receiving Branch"
              required
              value={branchId}
              onChange={(e) => setBranchId(e.target.value)}
              className="px-2.5 py-1.5 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)] min-w-[180px]"
            >
              <option value="">Select Receiving Hub/Branch</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_name} ({b.branch_code})
                </option>
              ))}
            </select>
          ) : (
            <input
              type="number"
              required
              placeholder="Branch ID"
              value={branchId}
              onChange={(e) => setBranchId(e.target.value)}
              className="px-2.5 py-1.5 rounded-xl border border-[var(--color-line)] w-28"
            />
          )}
          <button
            type="submit"
            className="px-3 py-1.5 rounded-xl bg-[#1558C9] text-white font-semibold inline-flex items-center gap-1 cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" />
            Submit Branch Remittance
          </button>
        </form>
      )}
    </div>
  );
};
