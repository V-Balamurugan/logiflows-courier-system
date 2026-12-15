import React, { useCallback, useEffect, useState } from 'react';
import { Boxes, GitFork, PackageCheck, RefreshCw, Truck } from 'lucide-react';
import { orchestrationApi } from '../api';
import { Branch } from '../types';

interface IeloeHubBatchPanelProps {
  branches: Branch[];
  onRefreshLinehaul?: () => void;
}

export const IeloeHubBatchPanel: React.FC<IeloeHubBatchPanelProps> = ({ branches, onRefreshLinehaul }) => {
  const [selectedHubId, setSelectedHubId] = useState<string>('');
  const [inventory, setInventory] = useState<any>(null);
  const [batches, setBatches] = useState<any[]>([]);
  const [connections, setConnections] = useState<any[]>([]);
  const [loadQrMap, setLoadQrMap] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const hubChoices = branches.filter((b) => b.is_hub);
  const activeList = hubChoices.length > 0 ? hubChoices : branches;

  useEffect(() => {
    if (!selectedHubId && activeList.length > 0) {
      setSelectedHubId(String(activeList[0].id));
    }
  }, [activeList, selectedHubId]);

  const loadData = useCallback(async () => {
    setBusy(true);
    try {
      const [conns, bList, inv] = await Promise.all([
        orchestrationApi.listHubConnections().catch(() => []),
        orchestrationApi.listBatches(selectedHubId ? { hub_id: Number(selectedHubId) } : undefined).catch(() => []),
        selectedHubId ? orchestrationApi.getHubInventory(Number(selectedHubId)).catch(() => null) : Promise.resolve(null),
      ]);
      setConnections(Array.isArray(conns) ? conns : []);
      setBatches(Array.isArray(bList) ? bList : []);
      setInventory(inv);
    } finally {
      setBusy(false);
    }
  }, [selectedHubId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const runAction = async (fn: () => Promise<any>, okText: string) => {
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      await fn();
      setMsg(okText);
      await loadData();
      onRefreshLinehaul?.();
    } catch (e: any) {
      setErr(e?.response?.data?.detail || 'Operation failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <GitFork className="w-4 h-4 text-[#1558C9]" />
          <h3 className="font-heading font-bold text-sm text-[var(--color-ink)]">
            IELOE Hub Network, Hash-Sort Inventory &amp; FFD Consolidation
          </h3>
          <select
            aria-label="Select hub"
            value={selectedHubId}
            onChange={(e) => setSelectedHubId(e.target.value)}
            className="px-3 py-1.5 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)] text-xs"
          >
            {activeList.map((b) => (
              <option key={b.id} value={b.id}>
                {b.branch_name} ({b.branch_code})
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            disabled={busy || !selectedHubId}
            onClick={() =>
              runAction(
                () => orchestrationApi.packBatchesFfd({ hub_id: Number(selectedHubId) }),
                'Ran Volumetric FFD batch consolidation over sorted hub inventory.',
              )
            }
            className="px-3 py-1.5 rounded-xl bg-[#030407] text-[#D4FF24] font-bold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Boxes className="w-3.5 h-3.5" />
            Pack FFD Batches
          </button>
          <button
            type="button"
            disabled={busy || !selectedHubId}
            onClick={() =>
              runAction(
                () => orchestrationApi.dispatchLastMileZone(Number(selectedHubId)),
                'Clustered ready destination parcels by zone and triggered GPFD last-mile offers.',
              )
            }
            className="px-3 py-1.5 rounded-xl bg-[#1558C9] text-white font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Truck className="w-3.5 h-3.5" />
            Dispatch Last-Mile Zones
          </button>
          <button
            type="button"
            onClick={loadData}
            className="p-1.5 rounded-xl border border-[var(--color-line)] text-slate-600 cursor-pointer"
            aria-label="Refresh hub orchestration"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {msg && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{msg}</div>}
      {err && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs">{err}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Hub Inventory & Hash-Sorted Bins */}
        <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] space-y-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-mono font-bold uppercase text-[var(--color-ink)]">
              Active Hub Inventory ({inventory?.total_active_parcels ?? 0})
            </span>
            <span className="font-mono text-[11px] text-[var(--color-ink-3)]">
              Corridors: {connections.length}
            </span>
          </div>
          {inventory?.items?.length ? (
            <div className="max-h-64 overflow-y-auto divide-y divide-slate-100 text-xs">
              {inventory.items.map((item: any) => (
                <div key={item.inventory_id} className="py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="font-mono font-bold text-slate-900">{item.tracking_number}</div>
                    <div className="text-[11px] text-slate-500">
                      Bin: {item.sortation_bin} · Zone: {item.staging_zone} · {item.weight_kg} kg
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-800 text-[10px] font-mono">
                      {item.status}
                    </span>
                    {item.status === 'RECEIVED' && (
                      <button
                        type="button"
                        onClick={() =>
                          runAction(
                            () =>
                              orchestrationApi.sortAtHub({
                                tracking_or_id: item.tracking_number,
                                hub_id: Number(selectedHubId),
                              }),
                            `Hash-sorted ${item.tracking_number} cleanly.`,
                          )
                        }
                        className="px-2 py-1 rounded-lg bg-[#1558C9] text-white text-[10px] font-semibold cursor-pointer"
                      >
                        Hash Sort
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500 py-3">No active inventory in selected hub.</p>
          )}
        </div>

        {/* FFD Consolidation Batches */}
        <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] space-y-2.5">
          <div className="font-mono font-bold uppercase text-xs text-[var(--color-ink)]">
            FFD Consolidation Batches ({batches.length})
          </div>
          {batches.length ? (
            <div className="max-h-64 overflow-y-auto space-y-2.5 text-xs">
              {batches.map((b: any) => (
                <div key={b.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold text-[#1558C9]">{b.batch_code}</span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-800 text-[10px] font-mono">
                      {b.status} · {b.capacity_utilization_pct}%
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-600">
                    {b.total_parcel_count} parcel(s) · {b.total_weight_kg} kg · {b.total_volume_cbm} cbm · Priority:{' '}
                    {b.delivery_priority}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {!b.allocated_vehicle_id && ['OPEN', 'QUEUED_NO_VEHICLE'].includes(b.status) && (
                      <button
                        type="button"
                        onClick={() =>
                          runAction(
                            () =>
                              orchestrationApi.allocateVehicleToBatch(b.id, {
                                manual_override_reason: 'Manager requested linehaul vehicle reservation',
                              }),
                            `Reserved best-fit vehicle and driver for batch ${b.batch_code}.`,
                          )
                        }
                        className="px-2.5 py-1 rounded-lg bg-[#030407] text-[#D4FF24] text-[11px] font-bold cursor-pointer"
                      >
                        Reserve Best-Fit Vehicle
                      </button>
                    )}
                    {b.status === 'READY' && (
                      <>
                        <input
                          type="text"
                          value={loadQrMap[b.id] ?? ''}
                          onChange={(e) => setLoadQrMap((prev) => ({ ...prev, [b.id]: e.target.value }))}
                          placeholder="Scan QR to load"
                          className="px-2 py-1 rounded border border-slate-300 text-[11px] font-mono w-32"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            runAction(
                              () => orchestrationApi.scanLoadBatch(b.id, loadQrMap[b.id] || ''),
                              `QR load scanned onto ${b.batch_code}.`,
                            )
                          }
                          className="px-2 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold cursor-pointer"
                        >
                          <PackageCheck className="w-3 h-3 inline mr-1" />
                          Load
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            runAction(
                              () => orchestrationApi.dispatchBatch(b.id, { require_load_scan: false }),
                              `Dispatched batch ${b.batch_code} onto linehaul.`,
                            )
                          }
                          className="px-2.5 py-1 rounded-lg bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                        >
                          Dispatch
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500 py-3">No FFD batches at this hub yet.</p>
          )}
        </div>
      </div>
    </div>
  );
};
