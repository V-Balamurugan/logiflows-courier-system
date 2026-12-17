import React, { useCallback, useEffect, useState } from 'react';
import { Bell, Cpu, IndianRupee, Link2, Receipt, RefreshCw, Wallet } from 'lucide-react';
import { ecosystemApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { FinanceWorkspacePage } from './FinanceWorkspacePage';

export const BillingAndIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const isOrgAdmin = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';
  const isManager = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(user?.role || '');

  const [tab, setTab] = useState<'FINANCE' | 'INVOICES' | 'SETTLEMENTS' | 'AI' | 'INTEGRATIONS'>('FINANCE');
  const [invoices, setInvoices] = useState<any[]>([]);
  const [settlements, setSettlements] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [util, setUtil] = useState<any>(null);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [providerName, setProviderName] = useState('');
  const [providerUrl, setProviderUrl] = useState('https://api.partner-courier.example/v1');

  const loadAll = useCallback(async () => {
    try {
      const [invRes, modRes, utRes, notRes] = await Promise.all([
        ecosystemApi.listInvoices().catch(() => ({ invoices: [] })),
        ecosystemApi.listAiModels().catch(() => ({ models: [] })),
        ecosystemApi.getUtilization().catch(() => null),
        ecosystemApi.listNotifications().catch(() => ({ notifications: [] })),
      ]);
      setInvoices(invRes.invoices || []);
      setModels(modRes.models || []);
      setUtil(utRes);
      setNotifications(notRes.notifications || []);
      if (isOrgAdmin) {
        const [stlRes, intRes] = await Promise.all([
          ecosystemApi.listSettlements().catch(() => ({ settlements: [] })),
          ecosystemApi.listIntegrations().catch(() => ({ integrations: [] })),
        ]);
        setSettlements(stlRes.settlements || []);
        setIntegrations(intRes.integrations || []);
      }
    } catch {
      // ignore
    }
  }, [isOrgAdmin]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleTrainAi = async () => {
    const res = await ecosystemApi.trainAiModel();
    setMsg(`Trained ${res.algorithm_name} (${res.version}) across ${res.training_records_count} completed shipments.`);
    await loadAll();
  };

  const handleSettlementAction = async (id: number, action: 'APPROVE' | 'SETTLE') => {
    await ecosystemApi.actionSettlement(id, action);
    setMsg(`Settlement #${id} updated (${action}).`);
    await loadAll();
  };

  const handleCreateIntegration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!providerName.trim()) return;
    const res = await ecosystemApi.createIntegration({ provider_name: providerName, base_url: providerUrl });
    setMsg(`Registered integration '${res.provider_name}' cleanly (Webhook secret generated).`);
    setProviderName('');
    await loadAll();
  };

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Billing, Partner Settlements, AI Intelligence & Integrations"
        badge="PHASE 18 • FINANCE • GST • COD • LEDGER"
        subtitle="Dynamic company tariffs, server-authoritative quotations, digital/COD collections, GST PDF invoices, maker-checker refunds, reconciliation & double-entry ledger."
      />

      <div className="flex flex-wrap gap-2">
        {[
          { k: 'FINANCE', label: 'Financial Operations', Icon: Wallet },
          ...(isManager ? [{ k: 'INVOICES', label: `Partner Invoices (${invoices.length})`, Icon: Receipt }] : []),
          ...(isOrgAdmin ? [{ k: 'SETTLEMENTS', label: `Partner Transfers (${settlements.length})`, Icon: IndianRupee }] : []),
          ...(isManager ? [{ k: 'AI', label: `AI & Utilization`, Icon: Cpu }] : []),
          ...(isManager ? [{ k: 'INTEGRATIONS', label: `B2B API & Alerts`, Icon: Link2 }] : []),
        ].map((t) => {
          const Icon = t.Icon;
          return (
            <button
              key={t.k}
              type="button"
              onClick={() => setTab(t.k as any)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 ${
                tab === t.k ? 'bg-blue-600 text-white border-blue-700' : 'bg-white text-slate-700 border-slate-200'
              }`}
            >
              <Icon className="w-4 h-4" />
              {t.label}
            </button>
          );
        })}
      </div>

      {msg && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{msg}</div>}

      {tab === 'FINANCE' && <FinanceWorkspacePage />}

      {tab === 'INVOICES' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Shipment GST Invoices (INR)</h3>
          {invoices.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No invoices issued yet.</p>
          ) : (
            <div className="space-y-2">
              {invoices.map((inv) => (
                <div key={inv.id} className="p-3 rounded-xl border border-slate-200 flex justify-between items-center text-xs">
                  <div>
                    <strong className="font-mono">{inv.invoice_number}</strong> • Parcel #{inv.parcel_id}
                    <div className="text-[11px] text-slate-500">
                      Subtotal ₹{inv.subtotal_inr} + Tax ₹{inv.tax_inr}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono font-bold text-blue-700">₹{inv.total_inr}</div>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-100">{inv.status}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'SETTLEMENTS' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Inter-Company Partner Settlement Ledger</h3>
          {settlements.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No partner settlements pending.</p>
          ) : (
            <div className="space-y-2.5">
              {settlements.map((s) => (
                <div key={s.id} className="p-3 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-3 text-xs">
                  <div>
                    <strong className="font-mono">{s.settlement_ref}</strong> • Org #{s.source_org_id} → Partner #{s.partner_org_id}
                    <div className="text-[11px] font-mono text-slate-600">
                      Gross ₹{s.gross_amount_inr} • Commission ₹{s.commission_inr} • Net Payable ₹{s.net_payable_inr}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 font-mono text-[10px] font-bold">{s.status}</span>
                    {s.status === 'PENDING_APPROVAL' && (
                      <button
                        type="button"
                        onClick={() => handleSettlementAction(s.id, 'APPROVE')}
                        className="px-2.5 py-1 rounded-lg bg-blue-600 text-white font-semibold cursor-pointer"
                      >
                        Approve
                      </button>
                    )}
                    {s.status === 'APPROVED' && (
                      <button
                        type="button"
                        onClick={() => handleSettlementAction(s.id, 'SETTLE')}
                        className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold cursor-pointer"
                      >
                        Mark Settled
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'AI' && (
        <div className="space-y-5">
          {util && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="p-4 rounded-2xl bg-[#030407] text-white">
                <div className="text-[11px] font-mono text-slate-400">FLEET UTILIZATION</div>
                <div className="text-2xl font-bold text-[#D4FF24] mt-1">{util.fleet_utilization_pct}%</div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500">ACTIVE VEHICLES</div>
                <div className="text-2xl font-bold text-slate-900 mt-1">{util.total_active_vehicles}</div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500">DELIVERY SUCCESS</div>
                <div className="text-2xl font-bold text-emerald-600 mt-1">{util.delivery_success_rate_pct}%</div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500">EXCEPTIONS</div>
                <div className="text-2xl font-bold text-rose-600 mt-1">{util.exception_count}</div>
              </div>
            </div>
          )}

          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-mono font-bold uppercase text-slate-800">AI ETA & Risk Model Registry</h3>
              {isOrgAdmin && (
                <button
                  type="button"
                  onClick={handleTrainAi}
                  className="px-3 py-1.5 rounded-xl bg-blue-600 text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Train on Actual History
                </button>
              )}
            </div>
            {models.length === 0 ? (
              <p className="text-xs text-slate-500 font-mono">No models trained yet; deterministic corridor fallback active.</p>
            ) : (
              <div className="space-y-2">
                {models.map((m) => (
                  <div key={m.id} className="p-3 rounded-xl border border-slate-200 flex justify-between items-center text-xs">
                    <div>
                      <strong className="font-mono">{m.version}</strong> • {m.algorithm_name}
                      <div className="text-[11px] font-mono text-slate-500">
                        Records: {m.training_records_count} • MAE: {m.mae_metric ?? 'Fallback'} hr •{' '}
                        {m.is_synthetic_data ? 'Includes Demo Data' : 'Production History'}
                      </div>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold ${m.is_active ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'}`}>
                      {m.is_active ? 'ACTIVE' : 'ARCHIVED'}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'INTEGRATIONS' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">External Courier B2B Adapters</h3>
            {isOrgAdmin && (
              <form onSubmit={handleCreateIntegration} className="space-y-2">
                <input
                  type="text"
                  required
                  placeholder="External Courier Provider (e.g. PartnerERP)"
                  value={providerName}
                  onChange={(e) => setProviderName(e.target.value)}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
                <input
                  type="url"
                  required
                  value={providerUrl}
                  onChange={(e) => setProviderUrl(e.target.value)}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
                <button type="submit" className="px-4 py-2 rounded-xl bg-blue-600 text-white text-xs font-bold cursor-pointer">
                  Register API Adapter
                </button>
              </form>
            )}
            <div className="space-y-2 pt-2">
              {integrations.map((i) => (
                <div key={i.id} className="p-2.5 rounded-xl border text-xs">
                  <strong>{i.provider_name}</strong> ({i.sync_direction})
                  <div className="text-[11px] font-mono text-slate-500 truncate">{i.base_url}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800 flex items-center gap-1.5">
              <Bell className="w-4 h-4 text-blue-600" />
              Operational Notification Outbox ({notifications.length})
            </h3>
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {notifications.map((n) => (
                <div key={n.id} className="p-2.5 rounded-xl border text-xs">
                  <div className="flex justify-between text-[10px] font-mono text-slate-500">
                    <span>{n.channel} • {n.provider}</span>
                    <span>{n.status}</span>
                  </div>
                  <p className="text-slate-800 mt-0.5">{n.message_body}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
