import React, { useCallback, useEffect, useState } from 'react';
import { Activity, Cpu, Database, Globe, Play, Radio, RefreshCw, RotateCcw, Server, ShieldCheck } from 'lucide-react';
import { systemReliabilityApi } from '../api';
import { regionsApi } from '../api/regions';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../components/ui/PageHeader';

export const SystemHealthPage: React.FC = () => {
  const { user } = useAuth();
  const [metrics, setMetrics] = useState<any | null>(null);
  const [outboxEvents, setOutboxEvents] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [regionOverview, setRegionOverview] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, ob, jb, reg] = await Promise.all([
        systemReliabilityApi.getHealthMetrics(),
        systemReliabilityApi.listOutbox({ page: 1, page_size: 15 }),
        systemReliabilityApi.listJobs({ page: 1, page_size: 15 }),
        regionsApi?.getOverview ? regionsApi.getOverview().catch(() => null) : Promise.resolve(null),
      ]);
      setMetrics(m);
      setOutboxEvents(ob.events || []);
      setJobs(jb.jobs || []);
      setRegionOverview(reg);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load live system health telemetry.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  const handleRunWorker = async () => {
    setBanner(null);
    try {
      const res = await systemReliabilityApi.runWorkerOnce();
      setBanner(
        `Worker sweep executed: ${res.jobs_processed ?? 0} jobs processed, ${res.outbox?.published ?? 0} outbox published.`,
      );
      await loadHealth();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to trigger worker sweep.');
    }
  };

  const handleReplayOutbox = async (id: number) => {
    await systemReliabilityApi.replayOutbox(id);
    setBanner(`Outbox event #${id} queued for replay.`);
    await loadHealth();
  };

  const handleRetryJob = async (id: number) => {
    await systemReliabilityApi.retryJob(id);
    setBanner(`Background job #${id} re-queued.`);
    await loadHealth();
  };

  const handleToggleInterDistrict = async () => {
    if (!regionOverview?.policy) return;
    setError(null);
    setBanner(null);
    try {
      const next = !regionOverview.policy.allow_inter_district_shipments;
      await regionsApi.updatePolicy({ allow_inter_district_shipments: next });
      setBanner(`Inter-district shipments policy updated: ${next ? 'ENABLED' : 'DISABLED'}.`);
      await loadHealth();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to update regional policy.');
    }
  };

  const handleActivateDistrict = async (code: string) => {
    setError(null);
    setBanner(null);
    try {
      await regionsApi.activateDistrict(code);
      setBanner(`District '${code}' activated cleanly.`);
      await loadHealth();
    } catch (err: any) {
      setError(err?.response?.data?.detail || `Failed to activate ${code}.`);
    }
  };

  const handleDeactivateDistrict = async (code: string, mode: 'strict' | 'drain' = 'drain') => {
    setError(null);
    setBanner(null);
    try {
      const res = await regionsApi.deactivateDistrict(code, mode);
      setBanner(res?.message || `District '${code}' updated to ${res?.activation_status || 'INACTIVE'}.`);
      await loadHealth();
    } catch (err: any) {
      setError(err?.response?.data?.detail || `Failed to deactivate ${code}.`);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="System Health & Reliability Console"
        subtitle="Real-time operational diagnostics derived directly from PostgreSQL/SQLite tables, worker heartbeats, outbox queues & provider circuits."
        actions={
          <div className="flex flex-wrap gap-2">
            {user?.role === 'SUPER_ADMIN' && (
              <button
                type="button"
                onClick={handleRunWorker}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-semibold cursor-pointer min-h-[40px]"
              >
                <Play className="w-3.5 h-3.5" />
                Tick Platform Worker
              </button>
            )}
            <button
              type="button"
              onClick={loadHealth}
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

      {loading && !metrics ? (
        <div className="p-8 bg-white border border-slate-200 rounded-xl text-center text-xs text-slate-500">
          Measuring system telemetry...
        </div>
      ) : metrics ? (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-[#030407] text-white rounded-xl p-4 space-y-1">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>DATABASE & API</span>
                <Database className="w-4 h-4 text-[#D4FF24]" />
              </div>
              <div className="text-xl font-bold text-[#D4FF24]">
                {metrics.database?.connected ? 'CONNECTED' : 'UNAVAILABLE'}
              </div>
              <div className="text-xs text-slate-300 font-mono">
                Query Latency: {metrics.database?.database_latency_ms ?? metrics.database?.latency_ms} ms · Mode:{' '}
                {String(metrics.workflow_mode || 'manual').toUpperCase()}
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-1">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>WORKERS & QUEUES</span>
                <Server className="w-4 h-4 text-[#1558C9]" />
              </div>
              <div className="flex items-center justify-between gap-2">
                <div className="text-xl font-bold text-slate-900">
                  {metrics.workers?.alive_last_60s ?? 0} Alive
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                    metrics.worker_available === false
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-emerald-100 text-emerald-800'
                  }`}
                >
                  {String(metrics.background_worker_mode || 'in_process').replace(/_/g, ' ')}
                </span>
              </div>
              <div className="text-xs text-slate-600">
                Queued Jobs: {metrics.queues?.platform_jobs_queued ?? 0} · Delayed:{' '}
                {metrics.delayed_jobs_count ?? 0} · Oldest:{' '}
                {metrics.queues?.oldest_pending_job_age_seconds ?? 0}s
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-1">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>OUTBOX & NOTIFICATIONS</span>
                <Activity className="w-4 h-4 text-emerald-600" />
              </div>
              <div className="text-xl font-bold text-slate-900">
                {metrics.notifications?.delivered ?? 0} Delivered
              </div>
              <div className="text-xs text-slate-600">
                Outbox Pending: {metrics.queues?.outbox_pending_or_retry ?? 0} · DLQ:{' '}
                {metrics.queues?.outbox_dead_lettered ?? 0} · Failed Notifs:{' '}
                {metrics.notifications?.failed_or_dead_lettered ?? 0}
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-1">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>SSE, ROUTING & ML</span>
                <Cpu className="w-4 h-4 text-purple-600" />
              </div>
              <div className="text-xl font-bold text-slate-900 flex items-center gap-1.5">
                <Radio className="w-4 h-4 text-[#1558C9]" />
                {metrics.sse?.active_local_connections ?? 0} Live Streams
              </div>
              <div className="text-xs text-slate-600 truncate">
                Redis: {metrics.redis?.status} · ETA: {metrics.ml?.eta_engine}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Transactional Outbox Inspector */}
            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900">Recent Domain Outbox Events</h3>
                <span className="text-[11px] font-mono text-slate-500">
                  Escalations: {metrics.dispatch?.escalated_manual_fallback_count ?? 0}
                </span>
              </div>
              {outboxEvents.length === 0 ? (
                <p className="text-xs text-slate-500">No outbox events recorded yet.</p>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto">
                  {outboxEvents.map((ev) => (
                    <div key={ev.id} className="p-2.5 rounded-lg border border-slate-100 text-xs flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-slate-900 truncate">
                          {ev.event_type} · {ev.tracking_number || `${ev.aggregate_type}#${ev.aggregate_id}`}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Status: {ev.status} · Attempts: {ev.attempt_count}
                        </div>
                      </div>
                      {(ev.status === 'DEAD_LETTERED' || ev.status === 'RETRY_SCHEDULED') && (
                        <button
                          type="button"
                          onClick={() => handleReplayOutbox(ev.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-50 text-[#1558C9] font-semibold text-[11px] cursor-pointer shrink-0"
                        >
                          <RotateCcw className="w-3 h-3" />
                          Replay
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Unified Background Jobs */}
            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-900">Background Worker Queue</h3>
                <span className="text-[11px] font-mono text-slate-500 inline-flex items-center gap-1">
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                  Fresh GPS: {metrics.gps?.fresh_gps_agents ?? 0}/{metrics.gps?.online_agents ?? 0}
                </span>
              </div>
              {jobs.length === 0 ? (
                <p className="text-xs text-slate-500">No background jobs queued or completed yet.</p>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto">
                  {jobs.map((j) => (
                    <div key={j.id} className="p-2.5 rounded-lg border border-slate-100 text-xs flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-slate-900 truncate">
                          #{j.id} · {j.job_type} (P{j.priority})
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Status: {j.status} · Attempts: {j.attempt_count}/{j.max_attempts}
                        </div>
                      </div>
                      {j.status === 'DEAD_LETTERED' && (
                        <button
                          type="button"
                          onClick={() => handleRetryJob(j.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-50 text-rose-700 font-semibold text-[11px] cursor-pointer shrink-0"
                        >
                          <RotateCcw className="w-3 h-3" />
                          Retry DLQ
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {regionOverview && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-3">
                <div className="flex items-center gap-2">
                  <Globe className="w-4 h-4 text-[#1558C9]" />
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">
                      Regional Activation & Prototype Scope ({regionOverview.policy?.deployment_profile})
                    </h3>
                    <p className="text-xs text-slate-500">
                      Active districts: {(regionOverview.policy?.active_districts || []).join(', ')} · Workflow mode:{' '}
                      {regionOverview.policy?.workflow_mode} · Inter-district:{' '}
                      {regionOverview.policy?.allow_inter_district_shipments ? 'Enabled' : 'Disabled'}
                    </p>
                  </div>
                </div>
                {user?.role === 'SUPER_ADMIN' && (
                  <button
                    type="button"
                    onClick={handleToggleInterDistrict}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-semibold text-slate-800 hover:bg-slate-50 cursor-pointer"
                  >
                    {regionOverview.policy?.allow_inter_district_shipments
                      ? 'Disable Inter-District Shipments'
                      : 'Allow Inter-District Shipments'}
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {(regionOverview.active_regions || []).map((reg: any) => (
                  <div key={reg.code} className="p-3.5 rounded-lg border border-emerald-200 bg-emerald-50/40 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-xs text-slate-900">
                        {reg.name} ({reg.code})
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                        {reg.activation_status || 'ACTIVE'}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600">
                      Boundary: {reg.crs || 'EPSG:4326'} · {reg.vertex_count || 0} vertices · {reg.license_info || 'ODbL'}
                    </p>
                    <p className="text-[11px] text-slate-600">
                      Service Zones: {reg.zones_count ?? 0} · Localities: {reg.localities_count ?? 0}
                    </p>
                    {user?.role === 'SUPER_ADMIN' && (regionOverview.active_regions || []).length > 1 && (
                      <button
                        type="button"
                        onClick={() => handleDeactivateDistrict(reg.code, 'drain')}
                        className="mt-1 px-2.5 py-1 rounded bg-amber-100 text-amber-900 text-[11px] font-semibold cursor-pointer"
                      >
                        Drain & Deactivate
                      </button>
                    )}
                  </div>
                ))}

                {(regionOverview.inactive_expansion_districts || [])
                  .filter((d: any) => d.has_verified_polygon)
                  .map((d: any) => (
                    <div key={d.code} className="p-3.5 rounded-lg border border-slate-200 bg-slate-50/60 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-xs text-slate-800">
                          {d.name} ({d.code}) — Ready for Expansion
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-200 text-slate-700">
                          INACTIVE
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-500">
                        Verified GeoJSON ready ({d.vertex_count || 0} vertices · {d.crs || 'EPSG:4326'}).
                      </p>
                      {user?.role === 'SUPER_ADMIN' && (
                        <button
                          type="button"
                          onClick={() => handleActivateDistrict(d.code)}
                          className="mt-1 px-2.5 py-1 rounded bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                        >
                          Activate {d.name}
                        </button>
                      )}
                    </div>
                  ))}
              </div>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
};
