import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, RefreshCw, Search, ShieldAlert } from 'lucide-react';
import { systemReliabilityApi } from '../api';
import { incidentsApi, weightDiscrepancyApi } from '../api/phase20';
import { useCompany } from '../contexts/CompanyContext';
import { PageHeader } from '../components/ui/PageHeader';
import { EmptyState } from '../components/ui/EmptyState';
import { Modal } from '../components/Modal';

export const ExceptionsPage: React.FC = () => {
  const { selectedOrganizationId } = useCompany();
  const [items, setItems] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState({
    status: 'OPEN',
    severity: '',
    search: '',
    page: 1,
    page_size: 20,
  });

  const [resolving, setResolving] = useState<any | null>(null);
  const [resolutionNotes, setResolutionNotes] = useState('');
  const [resolveStatus, setResolveStatus] = useState<'RESOLVED' | 'INVESTIGATING' | 'DISMISSED'>('RESOLVED');
  const [incidents, setIncidents] = useState<any[]>([]);
  const [weightDiscs, setWeightDiscs] = useState<any[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, incList, wdList] = await Promise.all([
        systemReliabilityApi.listExceptions({
          status: filters.status || undefined,
          severity: filters.severity || undefined,
          search: filters.search.trim() || undefined,
          company_id: selectedOrganizationId || undefined,
          page: filters.page,
          page_size: filters.page_size,
        }),
        incidentsApi?.list?.().catch(() => []),
        weightDiscrepancyApi?.list?.().catch(() => []),
      ]);
      setItems(res.exceptions || []);
      setTotal(Number(res.total || 0));
      setIncidents(incList || []);
      setWeightDiscs(wdList || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load operational exceptions.');
    } finally {
      setLoading(false);
    }
  }, [filters, selectedOrganizationId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSweep = async () => {
    setBanner(null);
    try {
      const res = await systemReliabilityApi.sweepExceptions();
      setBanner(`Exception scan completed (${res.exceptions_created ?? 0} new exceptions flagged).`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Exception sweep failed.');
    }
  };

  const handleResolveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resolving) return;
    try {
      await systemReliabilityApi.resolveException(resolving.id, {
        resolution_notes: resolutionNotes.trim(),
        status: resolveStatus,
      });
      setBanner(`Exception #${resolving.id} updated to ${resolveStatus}.`);
      setResolving(null);
      setResolutionNotes('');
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to resolve exception.');
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / filters.page_size));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Operational Exceptions Center"
        subtitle="Manage pickup escalations, stale GPS alerts, dead-lettered notifications, and linehaul mismatches without bypassing custody rules."
        actions={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={handleSweep}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-semibold hover:opacity-90 cursor-pointer min-h-[40px]"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              Run Exception Sweep
            </button>
            <button
              type="button"
              onClick={loadData}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-slate-700 text-xs font-medium hover:bg-slate-50 cursor-pointer min-h-[40px]"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Refresh
            </button>
          </div>
        }
      />

      {banner && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{banner}</div>
      )}
      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">{error}</div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-4 gap-3">
        <div className="relative sm:col-span-2">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={filters.search}
            onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value, page: 1 }))}
            placeholder="Search exception title or description..."
            className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-200 text-xs"
          />
        </div>
        <select
          value={filters.status}
          onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value, page: 1 }))}
          aria-label="Filter by status"
          className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
        >
          <option value="">All Statuses</option>
          <option value="OPEN">Open</option>
          <option value="INVESTIGATING">Investigating</option>
          <option value="RESOLVED">Resolved</option>
          <option value="DISMISSED">Dismissed</option>
        </select>
        <select
          value={filters.severity}
          onChange={(e) => setFilters((f) => ({ ...f, severity: e.target.value, page: 1 }))}
          aria-label="Filter by severity"
          className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
        >
          <option value="">All Severities</option>
          <option value="CRITICAL">Critical</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>
      </div>

      {loading ? (
        <div className="p-8 bg-white border border-slate-200 rounded-xl text-center text-xs text-slate-500">
          Loading exceptions...
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={CheckCircle2}
          title="No operational exceptions match current filters"
          description="Escalations, stale GPS alerts, OTP locks, and worker DLQ failures appear here automatically."
        />
      ) : (
        <div className="space-y-2">
          {items.map((e) => (
            <div
              key={e.id}
              className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            >
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                  <span className="text-xs font-bold text-slate-900">{e.title}</span>
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono text-[10px]">
                    {e.exception_type}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      e.severity === 'CRITICAL'
                        ? 'bg-rose-100 text-rose-800'
                        : e.severity === 'HIGH'
                          ? 'bg-orange-100 text-orange-800'
                          : 'bg-amber-50 text-amber-800'
                    }`}
                  >
                    {e.severity}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[10px] font-semibold">
                    {e.status}
                  </span>
                </div>
                <p className="text-xs text-slate-600">{e.description}</p>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                  {e.tracking_number && (
                    <Link to={`/parcels/${encodeURIComponent(e.tracking_number)}`} className="font-mono text-[#1558C9] hover:underline">
                      #{e.tracking_number}
                    </Link>
                  )}
                  {e.branch_name && <span>Branch: {e.branch_name}</span>}
                  <span>Logged: {e.created_at ? new Date(e.created_at).toLocaleString() : '-'}</span>
                </div>
                {e.resolution_notes && (
                  <p className="text-[11px] text-emerald-700 bg-emerald-50 px-2 py-1 rounded">
                    Resolution: {e.resolution_notes}
                  </p>
                )}
              </div>
              {e.status !== 'RESOLVED' && (
                <button
                  type="button"
                  onClick={() => {
                    setResolving(e);
                    setResolutionNotes('');
                    setResolveStatus('RESOLVED');
                  }}
                  className="px-3 py-2 rounded-lg bg-[#1558C9] text-white text-xs font-semibold hover:bg-blue-700 cursor-pointer shrink-0 min-h-[38px]"
                >
                  Resolve Exception
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="flex items-center justify-between pt-2 text-xs text-slate-600">
        <span>
          Page {filters.page} of {totalPages} ({total} total)
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={filters.page <= 1}
            onClick={() => setFilters((f) => ({ ...f, page: Math.max(1, f.page - 1) }))}
            className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 cursor-pointer"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={filters.page >= totalPages}
            onClick={() => setFilters((f) => ({ ...f, page: f.page + 1 }))}
            className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 cursor-pointer"
          >
            Next
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5">
          <h2 className="text-sm font-bold text-slate-900">Lost &amp; Damaged Parcel Incidents ({incidents.length})</h2>
          {incidents.length === 0 ? (
            <p className="text-slate-500">No shipment loss/damage incidents logged.</p>
          ) : (
            incidents.slice(0, 8).map((inc) => (
              <div key={inc.incident_code} className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex justify-between gap-2">
                <div>
                  <p className="font-mono font-bold text-slate-900">{inc.incident_code} · {inc.tracking_number} ({inc.category})</p>
                  <p className="text-slate-600">{inc.description}</p>
                </div>
                <span className="font-semibold text-[#1558C9]">{inc.status}</span>
              </div>
            ))
          )}
        </div>

        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5">
          <h2 className="text-sm font-bold text-slate-900">Weight Discrepancies ({weightDiscs.length})</h2>
          {weightDiscs.length === 0 ? (
            <p className="text-slate-500">No weight discrepancy adjustments recorded.</p>
          ) : (
            weightDiscs.slice(0, 8).map((wd) => (
              <div key={wd.id} className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex justify-between items-center gap-2">
                <div>
                  <p className="font-mono font-bold text-slate-900">
                    {wd.tracking_number} · {wd.declared_weight_kg}kg → {wd.measured_weight_kg}kg (+₹{wd.additional_charge_inr})
                  </p>
                  <p className="text-slate-600">Status: {wd.status}</p>
                </div>
                {wd.status === 'DETECTED' || wd.status === 'DISPUTED' ? (
                  <button
                    type="button"
                    onClick={() => weightDiscrepancyApi.review(wd.id, 'APPROVE').then(loadData)}
                    className="px-2.5 py-1 rounded bg-[#1558C9] text-white font-semibold cursor-pointer"
                  >
                    Approve Adj
                  </button>
                ) : null}
              </div>
            ))
          )}
        </div>
      </div>

      {resolving && (
        <Modal isOpen={true} title={`Resolve Exception #${resolving.id}`} onClose={() => setResolving(null)}>
          <form onSubmit={handleResolveSubmit} className="space-y-3">
            <p className="text-xs text-slate-600">{resolving.description}</p>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Target Status</label>
              <select
                value={resolveStatus}
                onChange={(e) => setResolveStatus(e.target.value as any)}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
              >
                <option value="RESOLVED">Resolved</option>
                <option value="INVESTIGATING">Investigating</option>
                <option value="DISMISSED">Dismissed</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Audit Resolution Notes (min 3 characters)
              </label>
              <textarea
                required
                minLength={3}
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                rows={3}
                placeholder="Describe corrective action taken cleanly (custody & OTP rules preserved)..."
                className="w-full px-3 py-2 rounded-lg border border-slate-200 text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setResolving(null)}
                className="px-3 py-2 rounded-lg border border-slate-200 text-xs font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-[#1558C9] text-white text-xs font-semibold cursor-pointer"
              >
                Submit Resolution
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
};
