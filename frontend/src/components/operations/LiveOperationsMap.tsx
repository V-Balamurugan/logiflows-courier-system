import React, { useMemo, useState } from 'react';
import { Layers, MapPin, Navigation, RefreshCw, Truck } from 'lucide-react';
import { FacilityMapStop, TamilNaduMap } from '../TamilNaduMap';

interface LiveOperationsMapProps {
  mapData: any;
  loading?: boolean;
  onRefresh?: () => void;
  heightClassName?: string;
}

export const LiveOperationsMap: React.FC<LiveOperationsMapProps> = ({
  mapData,
  loading = false,
  onRefresh,
  heightClassName = 'h-[420px]',
}) => {
  const [showHubs, setShowHubs] = useState(true);
  const [showAgents, setShowAgents] = useState(true);
  const [showTasks, setShowTasks] = useState(true);
  const [selectedAgentId, setSelectedAgentId] = useState<number | null>(null);

  const hubs = mapData?.hubs || [];
  const agents = mapData?.agents || [];
  const tasks = mapData?.tasks || [];

  const stops: FacilityMapStop[] = useMemo(() => {
    const list: FacilityMapStop[] = [];
    let seq = 1;
    if (showHubs) {
      hubs.forEach((h: any) => {
        if (h.latitude != null && h.longitude != null) {
          list.push({
            sequence: seq++,
            role: h.is_hub ? 'HUB' : 'BRANCH',
            label: `${h.name} (${h.code})`,
            sublabel: h.is_hub ? 'Sorting & Linehaul Hub' : 'Service Branch',
            latitude: Number(h.latitude),
            longitude: Number(h.longitude),
          });
        }
      });
    }
    if (showTasks) {
      tasks.forEach((t: any) => {
        if (t.pickup_lat != null && t.pickup_lng != null) {
          list.push({
            sequence: seq++,
            role: 'PICKUP',
            label: `Pickup: ${t.tracking_number}`,
            sublabel: `${t.sender_city} (${t.status})`,
            latitude: Number(t.pickup_lat),
            longitude: Number(t.pickup_lng),
          });
        }
        if (t.delivery_lat != null && t.delivery_lng != null) {
          list.push({
            sequence: seq++,
            role: 'DELIVERY',
            label: `Delivery: ${t.tracking_number}`,
            sublabel: `${t.receiver_city} (${t.status})`,
            latitude: Number(t.delivery_lat),
            longitude: Number(t.delivery_lng),
          });
        }
      });
    }
    return list;
  }, [hubs, tasks, showHubs, showTasks]);

  const focusedAgent = useMemo(() => {
    if (!showAgents || agents.length === 0) return null;
    const target = agents.find((a: any) => a.agent_id === selectedAgentId) || agents[0];
    if (!target || target.latitude == null || target.longitude == null) return null;
    return {
      latitude: Number(target.latitude),
      longitude: Number(target.longitude),
      label: `${target.agent_name} · ${target.freshness?.label || target.availability_state}`,
      isSimulated: Boolean(target.is_simulated),
      lastUpdated: target.freshness?.label,
    };
  }, [agents, selectedAgentId, showAgents]);

  return (
    <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 shadow-xs space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Navigation className="w-4 h-4 text-[#1558C9]" />
          <h3 className="text-sm font-bold text-[var(--ink)]">Live Role-Scoped Operations Map</h3>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setShowHubs((v) => !v)}
            className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer ${
              showHubs ? 'bg-[#030407] text-[#D4FF24] border-[#030407]' : 'bg-[var(--surface-2)] text-[var(--ink-2)] border-[var(--border)]'
            }`}
          >
            <Layers className="w-3 h-3 inline mr-1" /> Hubs ({hubs.length})
          </button>
          <button
            type="button"
            onClick={() => setShowAgents((v) => !v)}
            className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer ${
              showAgents ? 'bg-[#1558C9] text-white border-[#1558C9]' : 'bg-[var(--surface-2)] text-[var(--ink-2)] border-[var(--border)]'
            }`}
          >
            <Truck className="w-3 h-3 inline mr-1" /> Agents ({agents.length})
          </button>
          <button
            type="button"
            onClick={() => setShowTasks((v) => !v)}
            className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer ${
              showTasks ? 'bg-emerald-700 text-white border-emerald-700' : 'bg-[var(--surface-2)] text-[var(--ink-2)] border-[var(--border)]'
            }`}
          >
            <MapPin className="w-3 h-3 inline mr-1" /> Shipments ({tasks.length})
          </button>
          {onRefresh && (
            <button
              type="button"
              disabled={loading}
              onClick={onRefresh}
              className="px-2.5 py-1 rounded-lg border border-[var(--border)] text-[11px] font-semibold hover:bg-[var(--surface-2)] inline-flex items-center gap-1 cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
              Refresh Map
            </button>
          )}
        </div>
      </div>

      {agents.length > 0 && showAgents && (
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
          {agents.map((ag: any) => {
            const st = ag.freshness?.status || 'UNAVAILABLE';
            const badgeColor =
              st === 'LIVE'
                ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                : st === 'RECENT'
                  ? 'border-blue-300 bg-blue-50 text-blue-800'
                  : 'border-amber-300 bg-amber-50 text-amber-800';
            const selected = (selectedAgentId ?? agents[0]?.agent_id) === ag.agent_id;
            return (
              <button
                key={ag.agent_id}
                type="button"
                onClick={() => setSelectedAgentId(ag.agent_id)}
                className={`shrink-0 px-2.5 py-1 rounded-lg border text-[11px] font-mono transition cursor-pointer ${badgeColor} ${
                  selected ? 'ring-2 ring-[#1558C9]' : ''
                }`}
              >
                {ag.agent_name} · {ag.freshness?.label || st}
              </button>
            );
          })}
        </div>
      )}

      <div className="rounded-xl overflow-hidden border border-[var(--border)]">
        <TamilNaduMap
          stops={stops}
          activeVehicle={focusedAgent}
          heightClassName={heightClassName}
        />
      </div>
    </div>
  );
};
