import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Radio, RefreshCw, UserCheck } from 'lucide-react';
import { pickupApi } from '../api';

export const DispatcherPickupQueueCard: React.FC = () => {
  const [agents, setAgents] = useState<any[]>([]);
  const [escalations, setEscalations] = useState<any[]>([]);
  const [stats, setStats] = useState({ count: 0, online: 0, available: 0 });
  const [selectedAgentByPr, setSelectedAgentByPr] = useState<Record<number, number>>({});
  const [banner, setBanner] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [presRes, escRes] = await Promise.all([
        pickupApi?.listAgentPresence?.(false) ?? Promise.resolve({ agents: [], count: 0, online_count: 0, available_count: 0 }),
        pickupApi?.listEscalations?.()?.catch(() => ({ escalations: [] })) ?? Promise.resolve({ escalations: [] }),
      ]);
      const list = presRes.agents || [];
      setAgents(list);
      setStats({
        count: presRes.count || list.length,
        online: presRes.online_count || 0,
        available: presRes.available_count || 0,
      });
      setEscalations(escRes.escalations || []);
    } catch {
      // ignore if viewer lacks branch manager privileges
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleManualAssign = async (pickupRequestId: number) => {
    const firstOnline = agents.find((a) => a.is_online && a.is_available) || agents[0];
    const agentId = selectedAgentByPr[pickupRequestId] || firstOnline?.agent_id;
    if (!agentId) return;
    setLoading(true);
    try {
      await pickupApi.manualAssignPickup(pickupRequestId, {
        agent_id: agentId,
        reason: 'Manual dispatcher escalation override from Route Planner',
      });
      setBanner(`Manually assigned Pickup Request #${pickupRequestId} to Agent #${agentId}.`);
      await loadData();
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-heading font-semibold text-sm text-slate-900 flex items-center gap-2">
            <Radio className="w-4 h-4 text-emerald-600" />
            Live Field Agents & Rapido Pickup Escalations
          </h3>
          <p className="text-xs text-slate-500">
            Online: {stats.online} • Available: {stats.available} • Tracked Agents: {stats.count} • Escalated Pickups:{' '}
            {escalations.length}
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-mono text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh Fleet
        </button>
      </div>

      {banner && (
        <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          {banner}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Agent Presence Pool */}
        <div className="space-y-2">
          <div className="text-[11px] font-mono font-bold uppercase text-slate-600">Agent Availability Pool</div>
          {agents.length === 0 ? (
            <p className="text-xs text-slate-500 font-mono">No agent GPS presence records registered yet.</p>
          ) : (
            <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
              {agents.slice(0, 12).map((a) => (
                <div
                  key={a.agent_id}
                  className="p-2.5 rounded-xl border border-slate-200 bg-slate-50/70 flex items-center justify-between text-xs"
                >
                  <div>
                    <div className="font-semibold text-slate-900">{a.agent_name}</div>
                    <div className="text-[11px] font-mono text-slate-500">
                      {a.vehicle_number || 'Unassigned vehicle'} • Tasks: {a.active_task_count}/{a.max_concurrent_tasks}
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold ${
                      a.is_online && a.is_available
                        ? 'bg-emerald-100 text-emerald-800'
                        : a.is_online
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-slate-200 text-slate-600'
                    }`}
                  >
                    {a.is_online && a.is_available ? 'ONLINE' : a.is_online ? 'BUSY' : 'OFFLINE'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Escalation Manual Override Queue */}
        <div className="space-y-2">
          <div className="text-[11px] font-mono font-bold uppercase text-amber-700 flex items-center gap-1">
            <AlertTriangle className="w-3.5 h-3.5" />
            Escalated Pickups Awaiting Dispatcher
          </div>
          {escalations.length === 0 ? (
            <p className="text-xs text-emerald-700 font-mono">Zero escalated pickups — all bookings auto-dispatched cleanly.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
              {escalations.map((esc) => (
                <div
                  key={esc.pickup_request_id}
                  className="p-2.5 rounded-xl border border-amber-300 bg-amber-50/50 space-y-2 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <strong>{esc.tracking_number}</strong>
                    <span className="text-[11px] font-mono text-amber-900">{esc.sender_city} ({esc.sender_pincode})</span>
                  </div>
                  <p className="text-[11px] text-amber-800">{esc.escalated_reason}</p>
                  {agents.length > 0 && (
                    <div className="flex items-center gap-2">
                      <select
                        value={selectedAgentByPr[esc.pickup_request_id] || agents[0]?.agent_id || ''}
                        onChange={(e) =>
                          setSelectedAgentByPr((prev) => ({
                            ...prev,
                            [esc.pickup_request_id]: Number(e.target.value),
                          }))
                        }
                        className="flex-1 px-2 py-1 rounded-lg border text-xs bg-white"
                      >
                        {agents.map((a) => (
                          <option key={a.agent_id} value={a.agent_id}>
                            {a.agent_name} ({a.is_online ? 'Online' : 'Offline'})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => handleManualAssign(esc.pickup_request_id)}
                        className="px-2.5 py-1 rounded-lg bg-blue-600 text-white font-semibold text-xs flex items-center gap-1 cursor-pointer"
                      >
                        <UserCheck className="w-3.5 h-3.5" />
                        Assign
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
