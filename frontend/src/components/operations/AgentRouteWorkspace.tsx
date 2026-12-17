import React, { useState } from 'react';
import {
  CheckCircle2,
  Compass,
  Navigation,
  RefreshCw,
  Route as RouteIcon,
} from 'lucide-react';
import { agentOpsApi, formatApiError } from '../../api';
import { Badge } from '../Badge';

interface AgentRouteWorkspaceProps {
  workspace: any;
  onRefresh: () => Promise<void> | void;
}

export const AgentRouteWorkspace: React.FC<AgentRouteWorkspaceProps> = ({
  workspace,
  onRefresh,
}) => {
  const routes = workspace?.active_routes || [];
  const vehicle = workspace?.vehicle || null;
  const [busyRouteId, setBusyRouteId] = useState<number | null>(null);
  const [objective, setObjective] = useState<'FASTEST' | 'SHORTEST'>('FASTEST');
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const handleRecalculate = async (route: any) => {
    setBusyRouteId(route.id);
    setFeedback(null);
    try {
      await agentOpsApi.recalculateRoute(route.id, {
        objective,
        provider: 'auto',
        expected_version_id: route.version_id,
      });
      setFeedback({
        type: 'ok',
        text: `Route ${route.route_code} recalculated (${objective}). Completed stops preserved.`,
      });
      await onRefresh();
    } catch (err: any) {
      setFeedback({ type: 'err', text: formatApiError(err, 'Route recalculation blocked or failed') });
    } finally {
      setBusyRouteId(null);
    }
  };

  return (
    <div className="space-y-4">
      {feedback && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            feedback.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-red-50 border-red-200 text-red-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {vehicle && (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs font-bold text-[var(--ink)]">
              Vehicle Capacity Utilization — {vehicle.vehicle_number}
            </div>
            <div className="text-[11px] text-[var(--ink-muted)]">
              {vehicle.used_weight_kg?.toFixed?.(1) ?? 0} kg used of {vehicle.max_weight_kg} kg ({vehicle.utilization_pct ?? 0}%)
            </div>
          </div>
          <div className="w-full sm:w-56 h-2.5 rounded-full bg-slate-200 overflow-hidden">
            <div
              className={`h-full transition-all ${
                Number(vehicle.utilization_pct || 0) > 90 ? 'bg-red-600' : 'bg-[#1558C9]'
              }`}
              style={{ width: `${Math.min(100, Number(vehicle.utilization_pct || 0))}%` }}
            />
          </div>
        </div>
      )}

      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <RouteIcon className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">Active Stop-by-Stop Navigation Plans ({routes.length})</h3>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <label className="text-[var(--ink-muted)]">Objective:</label>
            <select
              value={objective}
              onChange={(e) => setObjective(e.target.value as 'FASTEST' | 'SHORTEST')}
              className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-xs"
            >
              <option value="FASTEST">Fastest Road Time</option>
              <option value="SHORTEST">Shortest Road Distance</option>
            </select>
          </div>
        </div>

        {routes.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)] py-3">
            No multi-stop route plan active right now. Accept pickup or last-mile assignments to generate a route.
          </p>
        ) : (
          <div className="space-y-4">
            {routes.map((rt: any) => {
              const stops = rt.stops || [];
              const completed = stops.filter((s: any) => ['COMPLETED', 'FAILED', 'SKIPPED'].includes(s.status)).length;
              return (
                <div key={rt.id} className="rounded-xl border border-[var(--border)] p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-[#1558C9]">{rt.route_code}</span>
                      <Badge status={rt.status} />
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[var(--surface-2)]">
                        {rt.is_fallback ? `Estimated Fallback (${rt.provider_used})` : `Road Routing (${rt.provider_used})`}
                      </span>
                    </div>
                    <button
                      type="button"
                      disabled={busyRouteId === rt.id}
                      onClick={() => handleRecalculate(rt)}
                      className="min-h-[36px] px-3 py-1.5 rounded-xl bg-[#1558C9] text-white text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-[#1044A3] disabled:opacity-50 cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${busyRouteId === rt.id ? 'animate-spin' : ''}`} />
                      {busyRouteId === rt.id ? 'Recalculating...' : 'Recalculate Pending Stops'}
                    </button>
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-xs">
                    <div className="rounded-lg bg-[var(--surface-2)] px-3 py-2">
                      <div className="text-[11px] text-[var(--ink-muted)]">Progress</div>
                      <div className="font-mono font-bold">{completed} / {rt.total_stops || stops.length} stops</div>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-2)] px-3 py-2">
                      <div className="text-[11px] text-[var(--ink-muted)]">Total Distance</div>
                      <div className="font-mono font-bold">{rt.total_distance_km != null ? `${Number(rt.total_distance_km).toFixed(1)} km` : 'N/A'}</div>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-2)] px-3 py-2">
                      <div className="text-[11px] text-[var(--ink-muted)]">Est. Duration</div>
                      <div className="font-mono font-bold">{rt.estimated_duration_min != null ? `${Math.round(rt.estimated_duration_min)} min` : 'N/A'}</div>
                    </div>
                  </div>

                  <div className="divide-y divide-[var(--border)]">
                    {stops.map((st: any) => {
                      const isDone = st.status === 'COMPLETED';
                      const gmapsUrl =
                        st.latitude != null && st.longitude != null
                          ? `https://www.google.com/maps/dir/?api=1&destination=${st.latitude},${st.longitude}`
                          : null;
                      return (
                        <div key={st.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex items-start gap-2.5">
                            <span
                              className={`w-6 h-6 rounded-full flex items-center justify-center font-mono text-[11px] font-bold shrink-0 ${
                                isDone ? 'bg-emerald-600 text-white' : 'bg-[#030407] text-[#D4FF24]'
                              }`}
                            >
                              {isDone ? <CheckCircle2 className="w-3.5 h-3.5" /> : st.sequence_order}
                            </span>
                            <div>
                              <div className="font-semibold text-[var(--ink)]">
                                {st.stop_type}: {st.tracking_number || `Stop #${st.id}`} — {st.location_name || st.city || 'Location'}
                              </div>
                              <div className="text-[11px] text-[var(--ink-muted)]">
                                {st.leg_distance_km != null ? `${Number(st.leg_distance_km).toFixed(1)} km` : 'N/A'} · Status: {st.status}
                              </div>
                            </div>
                          </div>
                          {gmapsUrl && !isDone && (
                            <a
                              href={gmapsUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="px-2.5 py-1 rounded-lg border border-[var(--border)] text-[11px] font-semibold text-[#1558C9] hover:bg-blue-50 inline-flex items-center gap-1"
                            >
                              <Navigation className="w-3 h-3" />
                              Navigate
                            </a>
                          )}
                          {isDone && (
                            <span className="text-[11px] font-mono text-emerald-700 font-semibold flex items-center gap-1">
                              <Compass className="w-3 h-3" /> Completed (Locked)
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
