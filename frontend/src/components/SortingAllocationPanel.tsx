import React, { useCallback, useEffect, useState } from 'react';
import { Boxes, CheckCircle2, Sparkles, Truck } from 'lucide-react';
import { lifecycleApi } from '../api';
import { formatApiError } from '../api/client';
import { Branch } from '../types';

interface SortingAllocationPanelProps {
  branches: Branch[];
  defaultBranchId?: number | null;
  onAllocated?: () => void;
}

export const SortingAllocationPanel: React.FC<SortingAllocationPanelProps> = ({
  branches,
  defaultBranchId,
  onAllocated,
}) => {
  const [branchId, setBranchId] = useState<string>(defaultBranchId ? String(defaultBranchId) : '');
  const [groups, setGroups] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isManualMode, setIsManualMode] = useState<boolean>(true);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await lifecycleApi.getSortingQueue(branchId ? Number(branchId) : undefined);
      setGroups(res.groups || []);
    } catch (err: any) {
      setError(formatApiError(err, 'Failed to load destination sorting queue.'));
    } finally {
      setLoading(false);
    }
  }, [branchId]);

  useEffect(() => {
    loadQueue();
    lifecycleApi
      .getWorkflowMode?.()
      .then((res) => setIsManualMode(Boolean(res?.is_manual_mode ?? true)))
      .catch(() => setIsManualMode(true));
  }, [loadQueue]);

  const handleSortParcel = async (tn: string) => {
    setBusy(true);
    setError(null);
    try {
      await lifecycleApi.sortParcel(tn);
      setNotice(`Parcel ${tn} confirmed SORTED for destination dispatch.`);
      await loadQueue();
      onAllocated?.();
    } catch (err: any) {
      setError(formatApiError(err, 'Sorting scan confirmation failed.'));
    } finally {
      setBusy(false);
    }
  };

  const handleAutoAllocate = async () => {
    const targetBranch = Number(branchId || branches[0]?.id || 0);
    if (!targetBranch) {
      setError('Select an origin branch first to run manifest vehicle allocation.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await lifecycleApi.autoAllocateManifests(targetBranch);
      setNotice(
        res.allocated_manifest_count > 0
          ? `Allocated ${res.allocated_manifest_count} destination-grouped manifest(s) onto available vehicles.`
          : res.message || 'No unassigned parcels ready for allocation.',
      );
      await loadQueue();
      onAllocated?.();
    } catch (err: any) {
      setError(formatApiError(err, 'Vehicle manifest allocation failed.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="text-[10px] font-mono font-bold uppercase text-[var(--accent)]">
            DESTINATION SORTING &amp; AUTO ALLOCATION
          </span>
          <h3 className="text-sm font-bold text-[var(--ink)]">
            Origin Branch Sorting Queue &amp; Vehicle Consolidation
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={branchId}
            onChange={(e) => setBranchId(e.target.value)}
            aria-label="Filter sorting origin branch"
            className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs"
          >
            <option value="">All My Origin Branches</option>
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.branch_code} · {b.branch_name}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy}
            onClick={handleAutoAllocate}
            className="px-3.5 py-1.5 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <Sparkles className="w-3.5 h-3.5" />
            {isManualMode ? 'Auto-Allocate (Optional Helper)' : 'Auto-Allocate Vehicles & Manifests'}
          </button>
        </div>
      </div>

      {isManualMode && (
        <div className="p-2.5 rounded-xl bg-blue-50/70 border border-blue-200 text-blue-950 text-[11px]">
          <strong>Manual-First Mode Active:</strong> Confirm sorting scan for each parcel here, then create your Transfer Manifest and allocate vehicle/driver manually in the Transfer Manifests tab. Auto-allocate remains optional.
        </div>
      )}

      {notice && (
        <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">
          {notice}
        </div>
      )}
      {error && (
        <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-slate-500">Loading destination groups...</p>
      ) : groups.length === 0 ? (
        <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-500 flex items-center gap-2">
          <Boxes className="w-4 h-4 text-slate-400" />
          No parcels currently waiting in origin-branch sorting queue.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {groups.map((g) => (
            <div key={g.dest_branch_id} className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Truck className="w-4 h-4 text-[#1558C9]" />
                  <span className="font-semibold text-xs text-slate-900">
                    To: {g.dest_branch_name} ({g.dest_district || 'Destination'})
                  </span>
                </div>
                <span className="text-[11px] font-mono text-slate-600">
                  {g.total_count}p · {g.total_weight_kg} kg
                </span>
              </div>
              <div className="space-y-1.5">
                {g.parcels.map((p: any) => (
                  <div
                    key={p.id}
                    className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 text-xs"
                  >
                    <div>
                      <span className="font-mono font-bold text-slate-900">{p.tracking_number}</span>
                      <span className="ml-2 text-[11px] text-slate-500">{p.weight_kg} kg</span>
                      {p.company_name && (
                        <span className="ml-2 text-[10px] text-slate-500">· {p.company_name}</span>
                      )}
                    </div>
                    {p.status === 'SORTED' ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Sorted
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleSortParcel(p.tracking_number)}
                        className="px-2.5 py-1 rounded bg-slate-900 text-white text-[11px] font-medium hover:bg-slate-800 cursor-pointer"
                      >
                        Confirm Sort QR
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
