import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Save, Sliders, AlertCircle } from 'lucide-react';
import { gpfdDispatchApi } from '../api';
import { formatApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

export const GpfdPolicySettingsPanel: React.FC = () => {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';
  const [policies, setPolicies] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [form, setForm] = useState<any>(null);
  const [saving, setSaving] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadPolicies = useCallback(async () => {
    try {
      const res = await gpfdDispatchApi.listPolicies();
      const items = res.items || [];
      setPolicies(items);
      if (items.length > 0) {
        const current = items[0];
        setSelectedId(current.id);
        setForm({ ...current });
      }
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to load auto-dispatch policies.'));
    }
  }, []);

  useEffect(() => {
    if (user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN') {
      loadPolicies();
    }
  }, [user?.role, loadPolicies]);

  if (!user || (user.role !== 'SUPER_ADMIN' && user.role !== 'ORG_ADMIN') || !form) {
    return null;
  }

  const weightSum =
    Number(form.eta_weight || 0) +
    Number(form.workload_weight || 0) +
    Number(form.idle_weight || 0) +
    Number(form.fairness_weight || 0);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setSaving(true);
    setSuccessMsg(null);
    setErrorMsg(null);
    try {
      const updated = await gpfdDispatchApi.updatePolicy(selectedId, {
        auto_dispatch_enabled: Boolean(form.auto_dispatch_enabled),
        initial_radius_meters: Number(form.initial_radius_meters),
        radius_steps_meters: form.radius_steps_meters,
        max_radius_meters: Number(form.max_radius_meters),
        offer_batch_size: Number(form.offer_batch_size),
        offer_timeout_seconds: Number(form.offer_timeout_seconds),
        max_dispatch_duration_seconds: Number(form.max_dispatch_duration_seconds),
        location_max_age_seconds: Number(form.location_max_age_seconds),
        location_max_accuracy_meters: Number(form.location_max_accuracy_meters),
        max_agent_workload: Number(form.max_agent_workload),
        eta_weight: Number(form.eta_weight),
        workload_weight: Number(form.workload_weight),
        idle_weight: Number(form.idle_weight),
        fairness_weight: Number(form.fairness_weight),
        allow_cross_branch: Boolean(form.allow_cross_branch),
        ...(isSuperAdmin ? { allow_cross_company: Boolean(form.allow_cross_company) } : {}),
      });
      setForm(updated);
      setSuccessMsg(`Saved GPFD Dispatch Policy v${updated.policy_version} (${updated.organization_name}).`);
      loadPolicies();
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to update GPFD policy.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-[var(--surface)] p-6 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-2 border-b border-[var(--border)]/60">
        <div className="flex items-center gap-2">
          <Sliders className="w-4 h-4 text-[#1558C9]" />
          <h3 className="font-mono font-bold text-[var(--ink)] text-xs uppercase tracking-wider">
            GPFD Intelligent Auto-Dispatch Settings (Policy v{form.policy_version})
          </h3>
        </div>
        {policies.length > 1 && (
          <select
            aria-label="Select dispatch policy scope"
            value={selectedId || ''}
            onChange={(e) => {
              const p = policies.find((x) => x.id === Number(e.target.value));
              if (p) {
                setSelectedId(p.id);
                setForm({ ...p });
              }
            }}
            className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs bg-white"
          >
            {policies.map((p) => (
              <option key={p.id} value={p.id}>
                {p.organization_name}
              </option>
            ))}
          </select>
        )}
      </div>

      {successMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-4 text-xs">
        <label className="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-200 cursor-pointer">
          <div>
            <span className="font-semibold text-slate-900 block">Enable Automatic Proximity Dispatch (GPFD)</span>
            <span className="text-[11px] text-slate-500">
              Automatically emit 1 km nearby pickup offers upon eligible parcel booking.
            </span>
          </div>
          <input
            type="checkbox"
            checked={Boolean(form.auto_dispatch_enabled)}
            onChange={(e) => setForm({ ...form, auto_dispatch_enabled: e.target.checked })}
            className="w-4 h-4 accent-[#1558C9]"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Initial Radius (m)</label>
            <input
              type="number"
              min={100}
              max={50000}
              value={form.initial_radius_meters}
              onChange={(e) => setForm({ ...form, initial_radius_meters: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Radius Expansion Steps (m)</label>
            <input
              type="text"
              value={form.radius_steps_meters}
              onChange={(e) => setForm({ ...form, radius_steps_meters: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Max Search Radius (m)</label>
            <input
              type="number"
              min={100}
              max={50000}
              value={form.max_radius_meters}
              onChange={(e) => setForm({ ...form, max_radius_meters: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Batch Size</label>
            <input
              type="number"
              min={1}
              max={25}
              value={form.offer_batch_size}
              onChange={(e) => setForm({ ...form, offer_batch_size: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Offer Timeout (s)</label>
            <input
              type="number"
              min={5}
              max={300}
              value={form.offer_timeout_seconds}
              onChange={(e) => setForm({ ...form, offer_timeout_seconds: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">GPS Max Age (s)</label>
            <input
              type="number"
              min={10}
              max={600}
              value={form.location_max_age_seconds}
              onChange={(e) => setForm({ ...form, location_max_age_seconds: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">Max Accuracy (m)</label>
            <input
              type="number"
              min={5}
              max={500}
              value={form.location_max_accuracy_meters}
              onChange={(e) => setForm({ ...form, location_max_accuracy_meters: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
            />
          </div>
        </div>

        <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-slate-800">GPFD Multi-Criteria Weights (auto-normalized on save)</span>
            <span className="font-mono text-[11px] text-slate-600">Sum: {weightSum.toFixed(2)}</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div>
              <label className="block text-[10px] text-slate-500">ETA Weight</label>
              <input
                type="number"
                step="0.05"
                min={0}
                value={form.eta_weight}
                onChange={(e) => setForm({ ...form, eta_weight: e.target.value })}
                className="w-full px-2.5 py-1.5 rounded border border-slate-300 font-mono bg-white"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-500">Workload Weight</label>
              <input
                type="number"
                step="0.05"
                min={0}
                value={form.workload_weight}
                onChange={(e) => setForm({ ...form, workload_weight: e.target.value })}
                className="w-full px-2.5 py-1.5 rounded border border-slate-300 font-mono bg-white"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-500">Idle-Time Weight</label>
              <input
                type="number"
                step="0.05"
                min={0}
                value={form.idle_weight}
                onChange={(e) => setForm({ ...form, idle_weight: e.target.value })}
                className="w-full px-2.5 py-1.5 rounded border border-slate-300 font-mono bg-white"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-500">Fairness Weight</label>
              <input
                type="number"
                step="0.05"
                min={0}
                value={form.fairness_weight}
                onChange={(e) => setForm({ ...form, fairness_weight: e.target.value })}
                className="w-full px-2.5 py-1.5 rounded border border-slate-300 font-mono bg-white"
              />
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-4 text-xs">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(form.allow_cross_branch)}
              onChange={(e) => setForm({ ...form, allow_cross_branch: e.target.checked })}
              className="accent-[#1558C9]"
            />
            <span>Allow Cross-Branch Fallback (Same Company)</span>
          </label>
          {isSuperAdmin && (
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(form.allow_cross_company)}
                onChange={(e) => setForm({ ...form, allow_cross_company: e.target.checked })}
                className="accent-[#1558C9]"
              />
              <span>Allow Partner Agreement Cross-Company Dispatch</span>
            </label>
          )}
        </div>

        <button
          type="submit"
          disabled={saving}
          className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
        >
          <Save className="w-3.5 h-3.5" />
          <span>{saving ? 'Saving Policy...' : 'Save GPFD Policy'}</span>
        </button>
      </form>
    </div>
  );
};
