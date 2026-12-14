import React, { useCallback, useEffect, useState } from 'react';
import {
  BadgeIndianRupee,
  Building2,
  CheckCircle2,
  CreditCard,
  Download,
  FileSpreadsheet,
  Fuel,
  Landmark,
  Receipt,
  RefreshCw,
  Scale,
  Wallet,
} from 'lucide-react';
import { financeApi } from '../api';
import { useAuth } from '../contexts/AuthContext';

type FinanceTab =
  | 'OVERVIEW'
  | 'TARIFFS'
  | 'PAYMENTS'
  | 'INVOICES'
  | 'REFUNDS'
  | 'COD'
  | 'EXPENSES'
  | 'SETTLEMENTS'
  | 'RECONCILIATION'
  | 'LEDGER';

export const FinanceWorkspacePage: React.FC = () => {
  const { user } = useAuth();
  const role = user?.role || 'CUSTOMER';
  const isCustomer = role === 'CUSTOMER';
  const isStaff = !isCustomer;
  const isManagerOrHigher = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(role);
  const isOrgAdmin = ['SUPER_ADMIN', 'ORG_ADMIN'].includes(role);

  const [tab, setTab] = useState<FinanceTab>(isCustomer ? 'PAYMENTS' : 'OVERVIEW');
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const [overview, setOverview] = useState<any>(null);
  const [tariffs, setTariffs] = useState<any[]>([]);
  const [payments, setPayments] = useState<any[]>([]);
  const [invoices, setInvoices] = useState<any[]>([]);
  const [refunds, setRefunds] = useState<any[]>([]);
  const [codSummary, setCodSummary] = useState<any>({
    cod_collections: [],
    cash_collections: [],
    remittances: [],
  });
  const [expenses, setExpenses] = useState<any[]>([]);
  const [settlements, setSettlements] = useState<any[]>([]);
  const [reconciliations, setReconciliations] = useState<any[]>([]);
  const [ledgerAccounts, setLedgerAccounts] = useState<any[]>([]);
  const [ledgerEntries, setLedgerEntries] = useState<any[]>([]);
  const [transportEst, setTransportEst] = useState<any>(null);

  // Forms
  const [tariffForm, setTariffForm] = useState({
    code: 'TN-STD-01',
    name: 'Tamil Nadu Standard Courier',
    service_type: 'STANDARD',
    base_charge: '55.00',
    per_km_rate: '1.60',
    per_kg_rate: '26.00',
    cod_fee_flat: '25.00',
    estimated_sla_days: '3',
  });
  const [expenseForm, setExpenseForm] = useState({
    category: 'FUEL',
    amount: '450.00',
    tax_amount: '0.00',
    description: 'Diesel refill for interdistrict trunk trip',
    receipt_reference: 'RCPT-TN-8801',
  });
  const [costForm, setCostForm] = useState({ distance_km: '215', parcel_count: '18' });

  const loadFinanceData = useCallback(async () => {
    setLoading(true);
    try {
      const calls: Promise<any>[] = [
        financeApi.listTariffs().then(setTariffs).catch(() => []),
        financeApi.listPayments().then(setPayments).catch(() => []),
        financeApi.listInvoices().then(setInvoices).catch(() => []),
        financeApi.listRefunds().then(setRefunds).catch(() => []),
      ];
      if (isStaff) {
        calls.push(
          financeApi.getOverview().then(setOverview).catch(() => null),
          financeApi.getCodSummary().then(setCodSummary).catch(() => ({})),
          financeApi.listExpenses().then(setExpenses).catch(() => []),
          financeApi.getLedgerAccounts().then(setLedgerAccounts).catch(() => []),
          financeApi.listLedgerEntries().then(setLedgerEntries).catch(() => []),
        );
      }
      if (isManagerOrHigher) {
        calls.push(
          financeApi.listSettlements().then(setSettlements).catch(() => []),
          financeApi.listReconciliations().then(setReconciliations).catch(() => []),
        );
      }
      await Promise.all(calls);
    } finally {
      setLoading(false);
    }
  }, [isManagerOrHigher, isStaff]);

  useEffect(() => {
    loadFinanceData();
  }, [loadFinanceData]);

  const showMsg = (text: string, type: 'ok' | 'err' = 'ok') => setBanner({ type, text });

  const availableTabs: Array<{ id: FinanceTab; label: string; Icon: any }> = [
    ...(isStaff ? [{ id: 'OVERVIEW' as FinanceTab, label: 'Overview', Icon: BadgeIndianRupee }] : []),
    { id: 'PAYMENTS', label: `Payments (${payments.length})`, Icon: CreditCard },
    { id: 'INVOICES', label: `Invoices (${invoices.length})`, Icon: Receipt },
    { id: 'REFUNDS', label: `Refunds (${refunds.length})`, Icon: RefreshCw },
    ...(isStaff ? [{ id: 'COD' as FinanceTab, label: 'Cash & COD', Icon: Wallet }] : []),
    { id: 'TARIFFS', label: 'Tariffs & Pricing', Icon: FileSpreadsheet },
    ...(isStaff ? [{ id: 'EXPENSES' as FinanceTab, label: 'Expenses & Cost', Icon: Fuel }] : []),
    ...(isManagerOrHigher ? [{ id: 'SETTLEMENTS' as FinanceTab, label: 'Settlements', Icon: Building2 }] : []),
    ...(isManagerOrHigher ? [{ id: 'RECONCILIATION' as FinanceTab, label: 'Reconciliation', Icon: Scale }] : []),
    ...(isStaff ? [{ id: 'LEDGER' as FinanceTab, label: 'Ledger', Icon: Landmark }] : []),
  ];

  const handleCreateTariff = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await financeApi.createTariff({
        code: tariffForm.code,
        name: tariffForm.name,
        service_type: tariffForm.service_type,
        base_charge: Number(tariffForm.base_charge),
        minimum_charge: Number(tariffForm.base_charge),
        per_km_rate: Number(tariffForm.per_km_rate),
        per_kg_rate: Number(tariffForm.per_kg_rate),
        cod_fee_flat: Number(tariffForm.cod_fee_flat),
        estimated_sla_days: Number(tariffForm.estimated_sla_days),
      });
      showMsg(`Saved new version of tariff ${tariffForm.code}. Existing quotations remain locked.`);
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Failed to save tariff.', 'err');
    }
  };

  const handleVerifySandboxPayment = async (paymentId: number, outcome: 'CAPTURED' | 'FAILED') => {
    try {
      await financeApi.verifyPayment(paymentId, { simulate_outcome: outcome });
      showMsg(`Payment #${paymentId} updated to ${outcome}.`);
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Payment verification failed.', 'err');
    }
  };

  const handleRefundAction = async (refundId: number, action: 'APPROVE' | 'REJECT' | 'EXECUTE') => {
    try {
      await financeApi.actOnRefund(refundId, { action });
      showMsg(`Refund #${refundId} action ${action} completed.`);
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Refund action failed.', 'err');
    }
  };

  const handleRecordExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await financeApi.recordExpense({
        category: expenseForm.category,
        amount: Number(expenseForm.amount),
        tax_amount: Number(expenseForm.tax_amount),
        description: expenseForm.description,
        receipt_reference: expenseForm.receipt_reference || undefined,
      });
      showMsg('Operational expense recorded.');
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Failed to record expense.', 'err');
    }
  };

  const handleEstimateCost = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await financeApi.estimateTransportCost({
        distance_km: Number(costForm.distance_km),
        parcel_count: Number(costForm.parcel_count),
      });
      setTransportEst(res);
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Cost estimation failed.', 'err');
    }
  };

  const handlePrepareSettlement = async () => {
    try {
      const stl = await financeApi.prepareSettlement({ platform_commission_pct: 5, gateway_fee_pct: 2 });
      showMsg(`Prepared settlement batch ${stl.settlement_number} (Net payout INR ${stl.net_payout_amount}).`);
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Failed to prepare settlement.', 'err');
    }
  };

  const handleRunReconciliation = async (reconciliationType: string) => {
    try {
      const rec = await financeApi.runReconciliation({ reconciliation_type: reconciliationType });
      showMsg(`Reconciliation ${rec.reconciliation_ref}: ${rec.status} (Variance INR ${rec.variance_amount}).`);
      loadFinanceData();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail || 'Reconciliation failed.', 'err');
    }
  };

  return (
    <div className="space-y-5">
      {/* Navigation strip responsive on mobile & desktop */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 max-w-full">
          {availableTabs.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`px-3 py-2 rounded-xl text-xs font-semibold border whitespace-nowrap inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                tab === id
                  ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
                  : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={loadFinanceData}
          disabled={loading}
          className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {banner && (
        <div
          className={`p-3 rounded-xl border text-xs flex justify-between items-center ${
            banner.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-rose-50 border-rose-200 text-rose-900'
          }`}
        >
          <span>{banner.text}</span>
          <button type="button" onClick={() => setBanner(null)} className="underline ml-3 cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* OVERVIEW */}
      {tab === 'OVERVIEW' && overview && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            <div className="p-4 rounded-2xl bg-[#030407] text-white">
              <div className="text-[10px] font-mono uppercase text-slate-400">Captured Shipping Revenue</div>
              <div className="text-2xl font-mono font-black text-[#D4FF24] mt-1">
                ₹{overview.captured_payments_inr}
              </div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                Pending: ₹{overview.pending_payments_inr}
              </div>
            </div>
            <div className="p-4 rounded-2xl bg-white border border-slate-200">
              <div className="text-[10px] font-mono uppercase text-slate-500">Merchant COD Liability</div>
              <div className="text-2xl font-mono font-bold text-[#1558C9] mt-1">
                ₹{overview.cod_collected_liability_inr}
              </div>
              <div className="text-[11px] font-mono text-slate-500 mt-1">
                Unremitted COD: ₹{overview.cod_pending_remittance_inr}
              </div>
            </div>
            <div className="p-4 rounded-2xl bg-white border border-slate-200">
              <div className="text-[10px] font-mono uppercase text-slate-500">Refunds &amp; Approved Expenses</div>
              <div className="text-xl font-mono font-bold text-slate-900 mt-1">
                ₹{overview.refunded_inr} / ₹{overview.approved_expenses_inr}
              </div>
              <div className="text-[11px] font-mono text-slate-500 mt-1">
                Pending Refunds: {overview.pending_refunds_count}
              </div>
            </div>
            <div className="p-4 rounded-2xl bg-white border border-slate-200">
              <div className="text-[10px] font-mono uppercase text-slate-500">Net Shipping Margin (INR)</div>
              <div className="text-2xl font-mono font-bold text-emerald-700 mt-1">
                ₹{overview.net_shipping_margin_inr}
              </div>
              <div className="text-[11px] font-mono text-slate-500 mt-1">
                Open Discrepancies: {overview.open_reconciliation_discrepancies}
              </div>
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-blue-50/70 border border-blue-200 text-xs text-slate-700">
            <strong>Accounting Integrity Policy:</strong> Merchant COD collections are isolated in Liability Account{' '}
            <code className="font-mono">2300 MERCHANT_COD_LIABILITIES</code> and excluded from courier shipping revenue{' '}
            (<code className="font-mono">4010</code>).
          </div>
        </div>
      )}

      {/* PAYMENTS */}
      {tab === 'PAYMENTS' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Payment Transactions (INR)</h3>
          {payments.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No digital payment orders created yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] text-slate-500 uppercase">
                    <th className="py-2 pr-3">Payment Ref</th>
                    <th className="py-2 pr-3">Parcel</th>
                    <th className="py-2 pr-3">Method / Provider</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {payments.map((p) => (
                    <tr key={p.id} className="border-b border-slate-100">
                      <td className="py-2.5 pr-3 font-bold text-slate-900">{p.payment_ref}</td>
                      <td className="py-2.5 pr-3">#{p.parcel_id}</td>
                      <td className="py-2.5 pr-3">
                        {p.payment_method} ({p.provider})
                      </td>
                      <td className="py-2.5 pr-3">
                        ₹{p.expected_amount}
                        {Number(p.refunded_amount) > 0 ? ` (Ref ₹${p.refunded_amount})` : ''}
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className="px-2 py-0.5 rounded-full bg-slate-100 text-[10px] font-bold">{p.status}</span>
                      </td>
                      <td className="py-2.5 flex flex-wrap gap-1.5">
                        {['CREATED', 'PENDING', 'AUTHORIZED'].includes(p.status) && p.provider === 'DEMO' && (
                          <>
                            <button
                              type="button"
                              onClick={() => handleVerifySandboxPayment(p.id, 'CAPTURED')}
                              className="px-2 py-1 rounded-lg bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                            >
                              Sandbox Capture
                            </button>
                            <button
                              type="button"
                              onClick={() => handleVerifySandboxPayment(p.id, 'FAILED')}
                              className="px-2 py-1 rounded-lg border border-rose-300 text-rose-700 text-[11px] font-semibold cursor-pointer"
                            >
                              Simulate Fail
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* INVOICES */}
      {tab === 'INVOICES' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">GST Tax Invoices &amp; Bills of Supply</h3>
          {invoices.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No invoices generated yet.</p>
          ) : (
            <div className="space-y-2.5">
              {invoices.map((inv) => (
                <div
                  key={inv.id}
                  className="p-3.5 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-3 text-xs font-mono"
                >
                  <div>
                    <div className="font-bold text-slate-900">
                      {inv.invoice_number} • <span className="text-[#1558C9]">{inv.invoice_type}</span>
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      Subtotal ₹{Number(inv.subtotal_inr).toFixed(2)} | CGST ₹{inv.cgst_amount} | SGST ₹{inv.sgst_amount} | IGST ₹{inv.igst_amount}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-right">
                      <div className="font-bold text-slate-900">₹{Number(inv.total_inr).toFixed(2)}</div>
                      <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 text-[10px] font-bold">
                        {inv.status}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => financeApi.downloadInvoicePdf(inv.id, inv.invoice_number)}
                      className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] text-[11px] font-bold inline-flex items-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" />
                      PDF
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* REFUNDS */}
      {tab === 'REFUNDS' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Refund Requests &amp; Maker-Checker Approvals</h3>
          {refunds.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No refund requests on record.</p>
          ) : (
            <div className="space-y-2.5">
              {refunds.map((r) => (
                <div
                  key={r.id}
                  className="p-3.5 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-3 text-xs font-mono"
                >
                  <div>
                    <strong className="text-slate-900">{r.refund_ref}</strong> • Parcel #{r.parcel_id} ({r.trigger_type})
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      Requested: ₹{r.requested_amount} • {r.reason}
                      {r.requires_maker_checker ? ' • Maker-Checker Required' : ''}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-[10px] font-bold">{r.status}</span>
                    {isManagerOrHigher && ['REQUESTED', 'UNDER_REVIEW'].includes(r.status) && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleRefundAction(r.id, 'APPROVE')}
                          className="px-2.5 py-1 rounded-lg bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRefundAction(r.id, 'REJECT')}
                          className="px-2.5 py-1 rounded-lg border border-rose-300 text-rose-700 text-[11px] font-semibold cursor-pointer"
                        >
                          Reject
                        </button>
                      </>
                    )}
                    {isManagerOrHigher && r.status === 'APPROVED' && (
                      <button
                        type="button"
                        onClick={() => handleRefundAction(r.id, 'EXECUTE')}
                        className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold cursor-pointer"
                      >
                        Execute Payout &amp; Credit Note
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* CASH & COD */}
      {tab === 'COD' && isStaff && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-2.5">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
              Merchant COD Collections ({(codSummary.cod_collections || []).length})
            </h3>
            {(codSummary.cod_collections || []).length === 0 ? (
              <p className="text-xs text-slate-500">No COD collections recorded.</p>
            ) : (
              (codSummary.cod_collections || []).map((c: any) => (
                <div key={c.id} className="p-3 rounded-xl border border-slate-200 text-xs font-mono flex justify-between">
                  <div>
                    <strong>{c.cod_ref}</strong> • {c.receipt_number}
                    <div className="text-[11px] text-slate-500">
                      Merchant COD ₹{c.collected_merchant_cod_amount} | Shipping ₹{c.collected_shipping_amount}
                    </div>
                  </div>
                  <span className="px-2 py-0.5 h-fit rounded-full bg-amber-50 text-amber-800 text-[10px] font-bold">
                    {c.status}
                  </span>
                </div>
              ))
            )}
          </div>
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-2.5">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
              Branch Cash Remittances ({(codSummary.remittances || []).length})
            </h3>
            {(codSummary.remittances || []).length === 0 ? (
              <p className="text-xs text-slate-500">No branch remittances submitted yet.</p>
            ) : (
              (codSummary.remittances || []).map((rem: any) => (
                <div
                  key={rem.id}
                  className="p-3 rounded-xl border border-slate-200 text-xs font-mono flex flex-wrap justify-between items-center gap-2"
                >
                  <div>
                    <strong>{rem.remittance_ref}</strong> • Branch #{rem.branch_id}
                    <div className="text-[11px] text-slate-500">
                      Declared ₹{rem.declared_total} • Variance ₹{rem.variance_amount}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-[10px] font-bold">{rem.status}</span>
                    {isManagerOrHigher && rem.status === 'SUBMITTED' && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await financeApi.acknowledgeRemittance(rem.id, {
                              verified_total: Number(rem.declared_total),
                            });
                            showMsg(`Remittance ${rem.remittance_ref} acknowledged.`);
                            loadFinanceData();
                          } catch (err: any) {
                            showMsg(err?.response?.data?.detail || 'Acknowledgement failed.', 'err');
                          }
                        }}
                        className="px-2.5 py-1 rounded-lg bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                      >
                        Acknowledge Exact Cash
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TARIFFS */}
      {tab === 'TARIFFS' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {isOrgAdmin && (
            <form
              onSubmit={handleCreateTariff}
              className="lg:col-span-5 bg-white p-5 rounded-2xl border border-slate-200 space-y-3 text-xs"
            >
              <h3 className="font-mono font-bold uppercase text-slate-800">Configure Company Tariff Version</h3>
              <div className="grid grid-cols-2 gap-2.5">
                <input
                  type="text"
                  required
                  value={tariffForm.code}
                  onChange={(e) => setTariffForm({ ...tariffForm, code: e.target.value })}
                  placeholder="Tariff Code"
                  className="px-3 py-2 border rounded-xl"
                />
                <select
                  value={tariffForm.service_type}
                  onChange={(e) => setTariffForm({ ...tariffForm, service_type: e.target.value })}
                  className="px-3 py-2 border rounded-xl"
                >
                  <option value="STANDARD">STANDARD</option>
                  <option value="EXPRESS">EXPRESS</option>
                  <option value="SAME_DAY">SAME_DAY</option>
                  <option value="OVERNIGHT">OVERNIGHT</option>
                </select>
                <input
                  type="text"
                  required
                  value={tariffForm.name}
                  onChange={(e) => setTariffForm({ ...tariffForm, name: e.target.value })}
                  placeholder="Tariff Name"
                  className="col-span-2 px-3 py-2 border rounded-xl"
                />
                <label className="block">
                  <span className="text-[10px] font-mono text-slate-500">Base INR</span>
                  <input
                    type="number"
                    step="0.01"
                    value={tariffForm.base_charge}
                    onChange={(e) => setTariffForm({ ...tariffForm, base_charge: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl"
                  />
                </label>
                <label className="block">
                  <span className="text-[10px] font-mono text-slate-500">Per km INR</span>
                  <input
                    type="number"
                    step="0.01"
                    value={tariffForm.per_km_rate}
                    onChange={(e) => setTariffForm({ ...tariffForm, per_km_rate: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl"
                  />
                </label>
                <label className="block">
                  <span className="text-[10px] font-mono text-slate-500">Per kg INR</span>
                  <input
                    type="number"
                    step="0.01"
                    value={tariffForm.per_kg_rate}
                    onChange={(e) => setTariffForm({ ...tariffForm, per_kg_rate: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl"
                  />
                </label>
                <label className="block">
                  <span className="text-[10px] font-mono text-slate-500">COD Flat Fee</span>
                  <input
                    type="number"
                    step="0.01"
                    value={tariffForm.cod_fee_flat}
                    onChange={(e) => setTariffForm({ ...tariffForm, cod_fee_flat: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl"
                  />
                </label>
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-xl bg-[#1558C9] text-white font-bold cursor-pointer"
              >
                Publish New Tariff Version
              </button>
            </form>
          )}
          <div className={`${isOrgAdmin ? 'lg:col-span-7' : 'lg:col-span-12'} bg-white p-5 rounded-2xl border border-slate-200 space-y-2.5`}>
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Active Company Tariffs ({tariffs.length})</h3>
            {tariffs.map((t) => (
              <div key={t.id} className="p-3 rounded-xl border border-slate-200 text-xs font-mono flex justify-between flex-wrap gap-2">
                <div>
                  <strong>{t.code}</strong> — {t.name} ({t.service_type})
                  {t.active_version && (
                    <div className="text-[11px] text-slate-500">
                      v{t.active_version.version_number} • Base ₹{t.active_version.base_charge} • ₹{t.active_version.per_km_rate}/km • ₹{t.active_version.per_kg_rate}/kg
                    </div>
                  )}
                </div>
                <span className="px-2 py-0.5 h-fit rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-bold">
                  {t.is_demo ? 'DEMO' : 'ACTIVE'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* EXPENSES & TRANSPORT COST */}
      {tab === 'EXPENSES' && isStaff && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3 text-xs">
            <h3 className="font-mono font-bold uppercase text-slate-800">Record Logistics Expense</h3>
            <form onSubmit={handleRecordExpense} className="space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={expenseForm.category}
                  onChange={(e) => setExpenseForm({ ...expenseForm, category: e.target.value })}
                  className="px-3 py-2 border rounded-xl"
                >
                  <option value="FUEL">FUEL</option>
                  <option value="TOLL">TOLL</option>
                  <option value="VEHICLE_MAINTENANCE">VEHICLE_MAINTENANCE</option>
                  <option value="AGENT_ALLOWANCE">AGENT_ALLOWANCE</option>
                  <option value="BRANCH_HANDLING">BRANCH_HANDLING</option>
                </select>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={expenseForm.amount}
                  onChange={(e) => setExpenseForm({ ...expenseForm, amount: e.target.value })}
                  placeholder="Amount INR"
                  className="px-3 py-2 border rounded-xl"
                />
              </div>
              <input
                type="text"
                required
                value={expenseForm.description}
                onChange={(e) => setExpenseForm({ ...expenseForm, description: e.target.value })}
                placeholder="Description"
                className="w-full px-3 py-2 border rounded-xl"
              />
              <button type="submit" className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-bold cursor-pointer">
                Record Expense
              </button>
            </form>
            <div className="space-y-2 pt-2">
              {expenses.map((ex) => (
                <div key={ex.id} className="p-2.5 rounded-xl border border-slate-200 flex justify-between items-center font-mono">
                  <div>
                    <strong>{ex.expense_ref}</strong> ({ex.category}) — ₹{ex.total_amount}
                    <div className="text-[11px] text-slate-500">{ex.description}</div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-[10px]">{ex.status}</span>
                    {isManagerOrHigher && ex.status === 'RECORDED' && (
                      <button
                        type="button"
                        onClick={async () => {
                          await financeApi.actOnExpense(ex.id, 'APPROVE');
                          loadFinanceData();
                        }}
                        className="px-2 py-1 rounded bg-emerald-600 text-white text-[10px] cursor-pointer"
                      >
                        Approve &amp; Post
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3 text-xs">
            <h3 className="font-mono font-bold uppercase text-slate-800">Estimated Transport Cost Calculator</h3>
            <form onSubmit={handleEstimateCost} className="grid grid-cols-3 gap-2">
              <input
                type="number"
                step="1"
                value={costForm.distance_km}
                onChange={(e) => setCostForm({ ...costForm, distance_km: e.target.value })}
                placeholder="Distance km"
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="number"
                step="1"
                value={costForm.parcel_count}
                onChange={(e) => setCostForm({ ...costForm, parcel_count: e.target.value })}
                placeholder="Parcel count"
                className="px-3 py-2 border rounded-xl"
              />
              <button type="submit" className="px-3 py-2 rounded-xl bg-[#030407] text-[#D4FF24] font-bold cursor-pointer">
                Estimate
              </button>
            </form>
            {transportEst && (
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 font-mono space-y-1">
                <div className="text-[10px] uppercase text-amber-700 font-bold">
                  Non-Authoritative Operational Estimate ({transportEst.fuel_type})
                </div>
                <div>Fuel / Energy: ₹{transportEst.estimated_fuel_or_energy_cost_inr}</div>
                <div>Toll &amp; Allowance: ₹{transportEst.estimated_toll_inr} + ₹{transportEst.estimated_driver_allowance_inr}</div>
                <div className="font-bold text-slate-900">
                  Total Est. Cost: ₹{transportEst.estimated_total_transport_cost_inr} (₹{transportEst.estimated_cost_per_parcel_inr}/parcel)
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* SETTLEMENTS */}
      {tab === 'SETTLEMENTS' && isManagerOrHigher && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <div className="flex justify-between items-center flex-wrap gap-2">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Multi-Company Periodic Settlements</h3>
            {isOrgAdmin && (
              <button
                type="button"
                onClick={handlePrepareSettlement}
                className="px-3.5 py-2 rounded-xl bg-[#1558C9] text-white text-xs font-bold cursor-pointer"
              >
                Prepare 30-Day Settlement Batch
              </button>
            )}
          </div>
          {settlements.map((s) => (
            <div key={s.id} className="p-3.5 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-3 text-xs font-mono">
              <div>
                <strong>{s.settlement_number}</strong> • Gross ₹{s.gross_shipping_revenue} • Refunds -₹{s.refunds_deducted} • Net Payout ₹{s.net_payout_amount}
                <div className="text-[11px] text-slate-500">
                  Merchant COD Liability Pass-Through: ₹{s.cod_payable_to_merchants}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 rounded-full bg-slate-100 text-[10px] font-bold">{s.status}</span>
                {isOrgAdmin && s.status === 'PENDING_APPROVAL' && (
                  <button
                    type="button"
                    onClick={async () => {
                      await financeApi.actOnSettlement(s.id, { action: 'APPROVE' });
                      loadFinanceData();
                    }}
                    className="px-2.5 py-1 rounded-lg bg-[#1558C9] text-white text-[11px] cursor-pointer"
                  >
                    Approve
                  </button>
                )}
                {isOrgAdmin && s.status === 'APPROVED' && (
                  <button
                    type="button"
                    onClick={async () => {
                      await financeApi.actOnSettlement(s.id, { action: 'MARK_PAID' });
                      loadFinanceData();
                    }}
                    className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] cursor-pointer inline-flex items-center gap-1"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Mark Paid
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* RECONCILIATION */}
      {tab === 'RECONCILIATION' && isManagerOrHigher && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <div className="flex flex-wrap justify-between items-center gap-2">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Financial Reconciliation Controls</h3>
            <div className="flex flex-wrap gap-2">
              {['CASH_REMITTANCE', 'COD_SETTLEMENT', 'GATEWAY_BATCH', 'INVOICE_LEDGER'].map((rt) => (
                <button
                  key={rt}
                  type="button"
                  onClick={() => handleRunReconciliation(rt)}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-[11px] font-mono font-semibold hover:bg-slate-50 cursor-pointer"
                >
                  Run {rt}
                </button>
              ))}
            </div>
          </div>
          {reconciliations.map((rec) => (
            <div key={rec.id} className="p-3 rounded-xl border border-slate-200 text-xs font-mono flex flex-wrap justify-between items-center gap-2">
              <div>
                <strong>{rec.reconciliation_ref}</strong> ({rec.reconciliation_type})
                <div className="text-[11px] text-slate-500">
                  Expected ₹{rec.expected_amount} vs Actual ₹{rec.actual_amount} • Variance ₹{rec.variance_amount}
                </div>
              </div>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                  rec.status === 'DISCREPANCY' ? 'bg-rose-100 text-rose-800' : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                {rec.status}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* LEDGER */}
      {tab === 'LEDGER' && isStaff && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-2">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Chart of Accounts &amp; Balances</h3>
            {ledgerAccounts.map((a, idx) => (
              <div key={`${a.organization_id}-${a.account_code}-${idx}`} className="p-2.5 rounded-xl border border-slate-100 text-xs font-mono flex justify-between">
                <div>
                  <strong>{a.account_code}</strong> — {a.account_name}{' '}
                  <span className="text-[10px] text-slate-400">({a.account_type})</span>
                </div>
                <span className="font-bold">₹{a.balance}</span>
              </div>
            ))}
          </div>
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-2">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Append-Only Journal Entries</h3>
            {ledgerEntries.map((je) => (
              <div key={je.id} className="p-2.5 rounded-xl border border-slate-200 text-xs font-mono space-y-1">
                <div className="flex justify-between font-bold">
                  <span>{je.entry_number} ({je.reference_type})</span>
                  <span>{je.entry_status}</span>
                </div>
                <div className="text-[11px] text-slate-600">{je.description}</div>
                <div className="space-y-0.5 pt-1">
                  {(je.lines || []).map((ln: any, lIdx: number) => (
                    <div key={lIdx} className="text-[10px] flex justify-between text-slate-500">
                      <span>{ln.line_type} {ln.account_code} ({ln.account_name})</span>
                      <span>₹{ln.amount}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
