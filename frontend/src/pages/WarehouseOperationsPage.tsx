import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ClipboardCheck, Layers, Plus, RefreshCw, Warehouse } from 'lucide-react';
import { warehouseApi, branchApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const WarehouseOperationsPage: React.FC = () => {
  const { selectedBranchId } = useCompany();
  const [branches, setBranches] = useState<any[]>([]);
  const [branchId, setBranchId] = useState<number | undefined>(
    selectedBranchId !== 'ALL' ? Number(selectedBranchId) : undefined,
  );
  const [dashboard, setDashboard] = useState<any>(null);
  const [reconciliations, setReconciliations] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [newLoc, setNewLoc] = useState({ zone_code: 'SORT', rack_code: 'R5', bin_code: 'B01', capacity_parcels: '60' });
  const [scanInput, setScanInput] = useState('');
  const [scanNotes, setScanNotes] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [brList, dash, recs] = await Promise.all([
        branchApi.list().catch(() => []),
        warehouseApi.getDashboard(branchId),
        warehouseApi.listReconciliations(branchId).catch(() => []),
      ]);
      setBranches(brList || []);
      if (!branchId && brList && brList.length > 0) {
        setBranchId(brList[0].id);
      }
      setDashboard(dash);
      setReconciliations(recs || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load warehouse dashboard.');
    } finally {
      setLoading(false);
    }
  }, [branchId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateLocation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId) return;
    setError(null);
    setBanner(null);
    try {
      const created = await warehouseApi.createLocation({
        branch_id: branchId,
        zone_code: newLoc.zone_code,
        rack_code: newLoc.rack_code,
        bin_code: newLoc.bin_code,
        capacity_parcels: Number(newLoc.capacity_parcels) || 50,
      });
      setBanner(`Storage location ${created.location_code} created.`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to create storage bin.');
    }
  };

  const handleReconcile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId) return;
    setError(null);
    setBanner(null);
    try {
      const trackingNumbers = scanInput
        .split(/[\s,;]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await warehouseApi.reconcile({
        branch_id: branchId,
        scanned_tracking_numbers: trackingNumbers,
        notes: scanNotes || undefined,
      });
      setBanner(`Physical reconciliation complete (${res.status}): ${res.scanned_count} scanned vs ${res.expected_count} expected.`);
      setScanInput('');
      setScanNotes('');
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Inventory reconciliation failed.');
    }
  };

  const summary = dashboard?.summary || {};
  const ageing = dashboard?.ageing_buckets || {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="Hub Inventory & Warehouse Operations"
        subtitle="Track facility storage zones, rack/bin capacity, parcel ageing buckets, and non-destructive physical inventory cycle counts."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={branchId || ''}
              onChange={(e) => setBranchId(e.target.value ? Number(e.target.value) : undefined)}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-xs font-medium"
            >
              <option value="">All Scoped Facilities</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_code} · {b.branch_name}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => loadData()}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        }
      />

      {banner && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{banner}</div>}
      {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>}

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-xs">
        {[
          ['Total In Facility', summary.total_in_facility ?? 0],
          ['Incoming', summary.incoming_parcels ?? 0],
          ['Pending Sorting', summary.pending_sorting ?? 0],
          ['Ready For Dispatch', summary.ready_for_dispatch ?? 0],
          ['Ready Last-Mile', summary.ready_for_last_mile ?? 0],
          ['Storage Utilization', `${summary.storage_utilization_pct ?? 0}%`],
          ['Delayed', summary.delayed_parcels ?? 0],
          ['Damaged', summary.damaged_parcels ?? 0],
          ['Returns', summary.return_parcels ?? 0],
          ['Missing Incidents', summary.missing_parcels ?? 0],
          ['Ageing 24-48h', ageing['24h_to_48h'] ?? 0],
          ['Ageing > 48h', ageing.over_48h ?? 0],
        ].map(([k, v]) => (
          <div key={String(k)} className="bg-white border border-slate-200 rounded-xl p-3">
            <p className="text-slate-500">{k}</p>
            <p className="text-lg font-bold text-slate-900 mt-1">{v}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <form onSubmit={handleCreateLocation} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Warehouse className="w-4 h-4 text-[#1558C9]" />
            Configure Rack / Bin Storage Location
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <select
              value={newLoc.zone_code}
              onChange={(e) => setNewLoc({ ...newLoc, zone_code: e.target.value })}
              className="px-2.5 py-2 rounded-lg border border-slate-200"
            >
              <option value="SORT">SORT</option>
              <option value="DISPATCH">DISPATCH</option>
              <option value="HOLD">HOLD</option>
              <option value="DAMAGED">DAMAGED</option>
              <option value="RETURNS">RETURNS</option>
            </select>
            <input
              value={newLoc.rack_code}
              onChange={(e) => setNewLoc({ ...newLoc, rack_code: e.target.value })}
              placeholder="Rack (R5)"
              required
              className="px-2.5 py-2 rounded-lg border border-slate-200"
            />
            <input
              value={newLoc.bin_code}
              onChange={(e) => setNewLoc({ ...newLoc, bin_code: e.target.value })}
              placeholder="Bin (B01)"
              required
              className="px-2.5 py-2 rounded-lg border border-slate-200"
            />
            <input
              type="number"
              min={1}
              value={newLoc.capacity_parcels}
              onChange={(e) => setNewLoc({ ...newLoc, capacity_parcels: e.target.value })}
              placeholder="Cap"
              required
              className="px-2.5 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <button
            type="submit"
            disabled={!branchId}
            className="px-4 py-2 rounded-xl bg-[#030407] text-[#D4FF24] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Storage Slot
          </button>
          <div className="pt-2 border-t border-slate-100 max-h-48 overflow-y-auto space-y-1.5 text-xs">
            {(dashboard?.storage_locations || []).map((loc: any) => (
              <div key={loc.id} className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-slate-50">
                <span className="font-mono font-semibold text-slate-900">{loc.location_code}</span>
                <span className="text-slate-600">Zone: {loc.zone_code} · Cap: {loc.capacity_parcels}</span>
              </div>
            ))}
          </div>
        </form>

        <form onSubmit={handleReconcile} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <ClipboardCheck className="w-4 h-4 text-[#1558C9]" />
            Physical Inventory Cycle-Count Verification
          </h2>
          <p className="text-xs text-slate-500">
            Scan or paste observed tracking numbers in this facility to detect missing/unexpected parcels without altering custody logs.
          </p>
          <textarea
            rows={3}
            value={scanInput}
            onChange={(e) => setScanInput(e.target.value)}
            placeholder="LF-VNR-2026-01001, LF-VNR-2026-01002 ..."
            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs font-mono"
          />
          <input
            value={scanNotes}
            onChange={(e) => setScanNotes(e.target.value)}
            placeholder="Supervisor cycle count remarks"
            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs"
          />
          <button
            type="submit"
            disabled={!branchId}
            className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            Run Physical Reconciliation
          </button>

          <div className="pt-2 border-t border-slate-100 space-y-2 text-xs">
            <p className="font-semibold text-slate-700 flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5" />
              Recent Audits ({reconciliations.length})
            </p>
            {reconciliations.slice(0, 5).map((r) => (
              <div key={r.id} className="p-2.5 rounded-lg bg-slate-50 border border-slate-100 flex justify-between">
                <span>
                  #{r.id} · <strong>{r.status}</strong> ({r.scanned_count}/{r.expected_count})
                </span>
                <span className="text-slate-500">
                  Missing: {r.missing_tracking_numbers?.length || 0} · Extra: {r.unexpected_tracking_numbers?.length || 0}
                </span>
              </div>
            ))}
          </div>
        </form>
      </div>
    </div>
  );
};
