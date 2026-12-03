import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRightLeft,
  Building2,
  CheckCircle2,
  Handshake,
  Plus,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { ecosystemApi, organizationApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { Organization } from '../types';

export const PartnerNetworkPage: React.FC = () => {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';

  const [tab, setTab] = useState<'AGREEMENTS' | 'TRANSFERS' | 'PLATFORM'>('AGREEMENTS');
  const [agreements, setAgreements] = useState<any[]>([]);
  const [transfers, setTransfers] = useState<any[]>([]);
  const [platformOverview, setPlatformOverview] = useState<any>(null);
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Create partner agreement form
  const [partnerOrgId, setPartnerOrgId] = useState('');
  const [commissionPct, setCommissionPct] = useState('15');
  const [districts, setDistricts] = useState('Chennai,Madurai,Coimbatore');

  // Platform onboarding form (Super Admin)
  const [onboardForm, setOnboardForm] = useState({
    cin: '',
    representative_name: '',
    admin_email: '',
    admin_full_name: '',
    admin_password: '',
    serviceable_districts: 'Madurai,Chennai',
    activate_immediately: true,
  });

  const loadAll = useCallback(async () => {
    try {
      const [agRes, trRes, orgRes] = await Promise.all([
        ecosystemApi.listPartnerAgreements(),
        ecosystemApi.listTransfers(),
        organizationApi.listAuthorized().catch(() => []),
      ]);
      setAgreements(agRes.agreements || []);
      setTransfers(trRes.transfers || []);
      setOrgs(orgRes || []);
      if (isSuperAdmin) {
        const ov = await ecosystemApi.getPlatformOverview().catch(() => null);
        setPlatformOverview(ov);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load partner network data.');
    }
  }, [isSuperAdmin]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateAgreement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!partnerOrgId) return;
    setError(null);
    try {
      await ecosystemApi.createPartnerAgreement({
        partner_org_id: Number(partnerOrgId),
        commission_pct: Number(commissionPct) || 15,
        permitted_districts: districts,
        allow_hub_sharing: true,
        allow_last_mile_transfer: true,
      });
      setBanner('Partnership agreement request submitted cleanly.');
      setPartnerOrgId('');
      await loadAll();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Could not create partner agreement.');
    }
  };

  const handleRespondAgreement = async (id: number, action: 'APPROVE' | 'REJECT' | 'SUSPEND') => {
    setError(null);
    try {
      await ecosystemApi.respondPartnerAgreement(id, action);
      setBanner(`Agreement #${id} updated (${action}).`);
      await loadAll();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Agreement response failed.');
    }
  };

  const handleTransferAction = async (id: number, action: 'ACCEPT' | 'DISPATCH' | 'RECEIVE_HANDOVER') => {
    setError(null);
    try {
      await ecosystemApi.actionTransfer(id, action);
      setBanner(`Inter-company transfer #${id} advanced via ${action}.`);
      await loadAll();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Transfer step failed.');
    }
  };

  const handleOnboard = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await ecosystemApi.onboardCompany({
        cin: onboardForm.cin,
        representative_name: onboardForm.representative_name,
        admin_email: onboardForm.admin_email,
        admin_full_name: onboardForm.admin_full_name,
        admin_password: onboardForm.admin_password,
        serviceable_districts: onboardForm.serviceable_districts.split(',').map((s) => s.trim()).filter(Boolean),
        supported_service_types: ['STANDARD', 'EXPRESS'],
        activate_immediately: onboardForm.activate_immediately,
      });
      setBanner(`Onboarded ${res.name} (${res.onboarding_status}).`);
      await loadAll();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Company onboarding failed.');
    }
  };

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Partner Network & Multi-Company Transfers"
        badge="CENTRALIZED ECOSYSTEM"
        subtitle="Manage authorized inter-company collaboration contracts, parcel custody handovers, and Tamil Nadu company onboarding."
      />

      {/* Tabs */}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setTab('AGREEMENTS')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 ${
            tab === 'AGREEMENTS' ? 'bg-blue-600 text-white border-blue-700' : 'bg-white text-slate-700 border-slate-200'
          }`}
        >
          <Handshake className="w-4 h-4" />
          Partner Agreements ({agreements.length})
        </button>
        <button
          type="button"
          onClick={() => setTab('TRANSFERS')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 ${
            tab === 'TRANSFERS' ? 'bg-blue-600 text-white border-blue-700' : 'bg-white text-slate-700 border-slate-200'
          }`}
        >
          <ArrowRightLeft className="w-4 h-4" />
          Inter-Company Transfers ({transfers.length})
        </button>
        {isSuperAdmin && (
          <button
            type="button"
            onClick={() => setTab('PLATFORM')}
            className={`px-4 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 ${
              tab === 'PLATFORM' ? 'bg-[#030407] text-[#D4FF24] border-[#030407]' : 'bg-white text-slate-700 border-slate-200'
            }`}
          >
            <Building2 className="w-4 h-4" />
            Platform Governance & Onboarding
          </button>
        )}
      </div>

      {banner && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          {banner}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs flex items-center gap-2">
          <XCircle className="w-4 h-4 text-rose-600" />
          {error}
        </div>
      )}

      {tab === 'AGREEMENTS' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <form onSubmit={handleCreateAgreement} className="lg:col-span-4 bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800 flex items-center gap-1.5">
              <Plus className="w-4 h-4 text-blue-600" />
              Request Partnership Agreement
            </h3>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">Partner Courier Organization</label>
              <select
                required
                value={partnerOrgId}
                onChange={(e) => setPartnerOrgId(e.target.value)}
                className="w-full px-3 py-2 border rounded-xl text-xs bg-slate-50"
              >
                <option value="">Select authorized partner...</option>
                {orgs
                  .filter((o) => o.id !== user?.organization_id)
                  .map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} ({o.code})
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">Permitted TN Districts</label>
              <input
                type="text"
                value={districts}
                onChange={(e) => setDistricts(e.target.value)}
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">Partner Share Commission (%)</label>
              <input
                type="number"
                min="0"
                max="50"
                value={commissionPct}
                onChange={(e) => setCommissionPct(e.target.value)}
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
            </div>
            <button type="submit" className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold cursor-pointer">
              Send Partnership Request
            </button>
          </form>

          <div className="lg:col-span-8 bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Authorized Partner Agreements</h3>
            {agreements.length === 0 ? (
              <p className="text-xs text-slate-500 py-4">No partner agreements configured yet for this organization.</p>
            ) : (
              <div className="space-y-2.5">
                {agreements.map((ag) => (
                  <div key={ag.id} className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div>
                      <div className="font-semibold text-slate-900">
                        {ag.source_org_name || `Org #${ag.source_org_id}`} ⇄ {ag.partner_org_name || `Org #${ag.partner_org_id}`}
                      </div>
                      <div className="text-[11px] font-mono text-slate-500 mt-0.5">
                        Districts: {ag.permitted_districts} • Commission: {ag.commission_pct}% • {ag.is_demo ? 'DEMO' : 'VERIFIED'}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold ${
                          ag.status === 'ACTIVE'
                            ? 'bg-emerald-100 text-emerald-800'
                            : ag.status === 'PENDING'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-slate-200 text-slate-700'
                        }`}
                      >
                        {ag.status}
                      </span>
                      {ag.status === 'PENDING' && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleRespondAgreement(ag.id, 'APPROVE')}
                            className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold cursor-pointer"
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRespondAgreement(ag.id, 'REJECT')}
                            className="px-2.5 py-1 rounded-lg bg-rose-600 text-white font-semibold cursor-pointer"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {ag.status === 'ACTIVE' && (
                        <button
                          type="button"
                          onClick={() => handleRespondAgreement(ag.id, 'SUSPEND')}
                          className="px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 font-semibold cursor-pointer"
                        >
                          Suspend
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'TRANSFERS' && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200 space-y-3">
          <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Active Inter-Company Custody Transfers</h3>
          {transfers.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No inter-company parcel transfers recorded yet.</p>
          ) : (
            <div className="space-y-2.5">
              {transfers.map((tr) => (
                <div key={tr.id} className="p-3.5 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div>
                    <div className="font-mono font-bold text-slate-900">
                      {tr.transfer_code} • Global Tracking: {tr.tracking_number}
                    </div>
                    <div className="text-[11px] font-mono text-slate-600">
                      Org #{tr.source_org_id} → Partner Org #{tr.partner_org_id} • Fee: ₹{tr.transfer_fee_inr} •{' '}
                      {tr.handover_qr_verified ? 'QR Verified' : 'Pending Handover'}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-800 font-mono text-[10px] font-bold">
                      {tr.status}
                    </span>
                    {tr.status === 'REQUESTED' && (
                      <button
                        type="button"
                        onClick={() => handleTransferAction(tr.id, 'ACCEPT')}
                        className="px-2.5 py-1 rounded-lg bg-blue-600 text-white font-semibold cursor-pointer"
                      >
                        Accept
                      </button>
                    )}
                    {tr.status === 'ACCEPTED' && (
                      <button
                        type="button"
                        onClick={() => handleTransferAction(tr.id, 'DISPATCH')}
                        className="px-2.5 py-1 rounded-lg bg-amber-600 text-white font-semibold cursor-pointer"
                      >
                        Dispatch
                      </button>
                    )}
                    {tr.status === 'DISPATCHED' && (
                      <button
                        type="button"
                        onClick={() => handleTransferAction(tr.id, 'RECEIVE_HANDOVER')}
                        className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold cursor-pointer"
                      >
                        QR Receive Handover
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'PLATFORM' && isSuperAdmin && (
        <div className="space-y-6">
          {platformOverview && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="p-4 rounded-2xl bg-[#030407] text-white border border-slate-800">
                <div className="text-[11px] font-mono text-slate-400 uppercase">Directory Listed</div>
                <div className="text-2xl font-bold text-[#D4FF24] mt-1">{platformOverview.directory_companies_listed}</div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500 uppercase">Verified Active Partners</div>
                <div className="text-2xl font-bold text-blue-600 mt-1">{platformOverview.active_production_partners}</div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500 uppercase">Demo Orgs / Branches</div>
                <div className="text-2xl font-bold text-slate-900 mt-1">
                  {platformOverview.demonstration_organizations} / {platformOverview.demonstration_branches}
                </div>
              </div>
              <div className="p-4 rounded-2xl bg-white border border-slate-200">
                <div className="text-[11px] font-mono text-slate-500 uppercase">Active Partner Agreements</div>
                <div className="text-2xl font-bold text-emerald-600 mt-1">{platformOverview.active_partner_agreements}</div>
              </div>
            </div>
          )}

          <form onSubmit={handleOnboard} className="bg-white p-5 rounded-2xl border border-slate-200 space-y-4">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-900 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-blue-600" />
              Onboard Directory Company (CIN Verification Workflow)
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <input
                type="text"
                required
                placeholder="Company CIN (e.g. U63090TN...)"
                value={onboardForm.cin}
                onChange={(e) => setOnboardForm({ ...onboardForm, cin: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="text"
                required
                placeholder="Authorized Representative Name"
                value={onboardForm.representative_name}
                onChange={(e) => setOnboardForm({ ...onboardForm, representative_name: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="text"
                required
                placeholder="Serviceable Districts (comma-separated)"
                value={onboardForm.serviceable_districts}
                onChange={(e) => setOnboardForm({ ...onboardForm, serviceable_districts: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="text"
                required
                placeholder="Admin Full Name"
                value={onboardForm.admin_full_name}
                onChange={(e) => setOnboardForm({ ...onboardForm, admin_full_name: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="email"
                required
                placeholder="Company Admin Email"
                value={onboardForm.admin_email}
                onChange={(e) => setOnboardForm({ ...onboardForm, admin_email: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
              <input
                type="password"
                required
                placeholder="Initial Temp Password (min 8 chars)"
                value={onboardForm.admin_password}
                onChange={(e) => setOnboardForm({ ...onboardForm, admin_password: e.target.value })}
                className="px-3 py-2 border rounded-xl"
              />
            </div>
            <button type="submit" className="px-5 py-2.5 rounded-xl bg-blue-600 text-white text-xs font-bold cursor-pointer">
              Verify & Onboard Courier Organization
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
