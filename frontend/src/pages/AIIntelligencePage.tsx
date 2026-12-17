import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Info,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { mlApi } from '../api';
import { formatApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { RiskBadge } from '../components/RiskBadge';
import { Modal } from '../components/Modal';
import {
  MLDelayRiskItem,
  MLModelRegistryItem,
  MLShipmentPrediction,
  MLStatusResponse,
  MLTrainingRun,
} from '../types';

type TabKey = 'RISKS' | 'ANALYTICS' | 'MODELS' | 'MONITORING';

export const AIIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const { selectedOrganizationId, contextVersion } = useCompany();
  const isAdmin = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';

  const [tab, setTab] = useState<TabKey>('RISKS');
  const [statusData, setStatusData] = useState<MLStatusResponse | null>(null);
  const [analytics, setAnalytics] = useState<any>(null);
  const [monitoring, setMonitoring] = useState<any>(null);
  const [models, setModels] = useState<MLModelRegistryItem[]>([]);
  const [runs, setRuns] = useState<MLTrainingRun[]>([]);
  const [riskItems, setRiskItems] = useState<MLDelayRiskItem[]>([]);
  const [recentAlerts, setRecentAlerts] = useState<any[]>([]);
  const [riskTotal, setRiskTotal] = useState(0);

  const [filters, setFilters] = useState({
    risk_level: '',
    stage: '',
    prediction_source: '',
    district: '',
    search: '',
    page: 1,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [detailPred, setDetailPred] = useState<MLShipmentPrediction | null>(null);
  const [detailHistory, setDetailHistory] = useState<MLShipmentPrediction[]>([]);
  const [detailOpen, setDetailOpen] = useState(false);

  const [trainBusy, setTrainBusy] = useState(false);
  const [useSyntheticFallback, setUseSyntheticFallback] = useState(true);
  const [syntheticCount, setSyntheticCount] = useState(5000);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [stRes, anRes, monRes, modRes, runRes, rskRes] = await Promise.all([
        mlApi.getStatus(),
        mlApi.getAnalytics(),
        mlApi.getMonitoring(168),
        mlApi.listModels({ page: 1, page_size: 20 }),
        mlApi.listTrainingRuns({ page: 1, page_size: 15 }),
        mlApi.listDelayRisks({
          company_id: selectedOrganizationId || undefined,
          risk_level: filters.risk_level || undefined,
          stage: filters.stage || undefined,
          prediction_source: filters.prediction_source || undefined,
          district: filters.district || undefined,
          search: filters.search || undefined,
          page: filters.page,
          page_size: 15,
        }),
      ]);
      setStatusData(stRes);
      setAnalytics(anRes);
      setMonitoring(monRes);
      setModels(modRes.models || []);
      setRuns(runRes.training_runs || []);
      setRiskItems(rskRes.risk_items || []);
      setRecentAlerts(rskRes.recent_alerts || []);
      setRiskTotal(rskRes.total || 0);
    } catch (err: any) {
      setError(formatApiError(err, 'Unable to load Predictive Logistics intelligence workspace.'));
    } finally {
      setLoading(false);
    }
  }, [filters, selectedOrganizationId]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace, contextVersion]);

  const openShipmentDetail = async (trackingNumber: string, recalc = false) => {
    try {
      const pred = recalc
        ? await mlApi.recalculateShipmentPrediction(trackingNumber)
        : await mlApi.getShipmentPrediction(trackingNumber);
      const hist = await mlApi.getPredictionHistory(trackingNumber);
      setDetailPred(pred);
      setDetailHistory(hist.history || []);
      setDetailOpen(true);
    } catch (err: any) {
      setError(formatApiError(err, 'Failed to inspect shipment prediction.'));
    }
  };

  const handleAcknowledgeAlert = async (alertId: number) => {
    try {
      await mlApi.acknowledgeAlert(alertId);
      setBanner(`Delay alert #${alertId} acknowledged.`);
      await loadWorkspace();
    } catch (err: any) {
      setError(formatApiError(err, 'Failed to acknowledge alert.'));
    }
  };

  const handleStartTraining = async () => {
    setTrainBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await mlApi.startTrainingRun({
        task_type: 'FULL_SUITE',
        allow_synthetic_fallback: Boolean(useSyntheticFallback && statusData?.synthetic_training_allowed),
        synthetic_shipment_count: syntheticCount,
        allow_cross_company: isSuperAdmin,
        auto_activate_if_better: false,
        run_async: false,
      });
      const r = res.training_run;
      setBanner(
        r.status === 'COMPLETED'
          ? `Training run ${r.run_code} completed (${r.data_source}, train=${r.train_count}, val=${r.val_count}, test=${r.test_count}). Review candidate metrics before activating.`
          : `Training run ${r.run_code} finished with status ${r.status}: ${r.error_message || ''}`,
      );
      await loadWorkspace();
    } catch (err: any) {
      setError(formatApiError(err, 'Failed to execute training run.'));
    } finally {
      setTrainBusy(false);
    }
  };

  const handleActivateModel = async (modelId: number, rollback = false) => {
    try {
      if (rollback) {
        await mlApi.rollbackModel(modelId, 'Operator rollback via AI Intelligence Console');
        setBanner(`Rolled back active model to registry entry #${modelId}.`);
      } else {
        await mlApi.activateModel(modelId, 'Promoted via AI Intelligence Console');
        setBanner(`Activated model #${modelId} for live ETA/delay inference.`);
      }
      await loadWorkspace();
    } catch (err: any) {
      setError(formatApiError(err, 'Model activation/rollback failed.'));
    }
  };

  const handleMonitoringSweep = async () => {
    try {
      await mlApi.triggerMonitoringSweep();
      setBanner('MLOps monitoring & PSI drift sweep persisted cleanly.');
      await loadWorkspace();
    } catch (err: any) {
      setError(formatApiError(err, 'Failed to run monitoring sweep.'));
    }
  };

  const activeEta = statusData?.active_models?.END_TO_END_ETA;
  const activeDelay = statusData?.active_models?.DELAY_CLASSIFICATION;

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="AI Delay Prediction & Intelligent ETA"
        badge={statusData?.manual_workflow_mode ? 'MANUAL-FIRST ADVISORY MODE' : 'PREDICTIVE LOGISTICS'}
        subtitle="Stage-aware ETA estimation, probabilistic delay alerts, branch bottleneck analytics, and governed MLOps model lifecycle."
        actions={
          <button
            type="button"
            onClick={loadWorkspace}
            className="px-3.5 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-xs font-mono font-semibold text-slate-800 flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh Telemetry</span>
          </button>
        }
      />

      {/* Top Executive KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-2xl bg-[#030407] text-white border border-slate-800">
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-400 uppercase">
            <span>Active Inference Engine</span>
            <Cpu className="w-4 h-4 text-[#D4FF24]" />
          </div>
          <p className="text-lg font-bold font-mono text-[#D4FF24] mt-1.5 truncate">
            {activeEta ? activeEta.algorithm : 'DETERMINISTIC_BASELINE_V1'}
          </p>
          <p className="text-[11px] text-slate-300 mt-1">
            {activeEta
              ? `ETA ${activeEta.model_version} (${activeEta.is_synthetic ? 'Synthetic Lab' : 'Real Ops'})`
              : 'Deterministic Stage-Aware Baseline Active'}
          </p>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200">
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 uppercase">
            <span>High &amp; Critical Risk</span>
            <AlertTriangle className="w-4 h-4 text-orange-600" />
          </div>
          <p className="text-2xl font-black font-mono text-slate-900 mt-1.5">
            {analytics?.predicted_delayed_count ?? 0}
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            High: {analytics?.high_risk_count ?? 0} · Critical: {analytics?.critical_risk_count ?? 0}
          </p>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200">
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 uppercase">
            <span>Prediction Coverage</span>
            <ShieldCheck className="w-4 h-4 text-[#1558C9]" />
          </div>
          <p className="text-2xl font-black font-mono text-slate-900 mt-1.5">
            {analytics?.prediction_coverage_pct ?? 100}%
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            {analytics?.predicted_active_count ?? 0} / {analytics?.active_shipments_count ?? 0} active shipments covered
          </p>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200">
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 uppercase">
            <span>Observed ETA Error (MAE)</span>
            <Clock className="w-4 h-4 text-emerald-600" />
          </div>
          <p className="text-2xl font-black font-mono text-slate-900 mt-1.5">
            {analytics?.avg_eta_error_minutes != null ? `${analytics.avg_eta_error_minutes} min` : 'Awaiting PODs'}
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            Measured strictly against completed deliveries
          </p>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs flex justify-between items-center">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}
      {banner && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between items-center">
          <span>{banner}</span>
          <button type="button" onClick={() => setBanner(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { key: 'RISKS', label: `Delay Risks & Alerts (${riskTotal})`, Icon: AlertTriangle },
          { key: 'ANALYTICS', label: 'Bottlenecks & Risk Breakdown', Icon: BarChart3 },
          { key: 'MODELS', label: `Models & Training (${models.length})`, Icon: Cpu },
          { key: 'MONITORING', label: 'MLOps Monitoring & Drift', Icon: Activity },
        ].map(({ key, label, Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key as TabKey)}
            className={`px-4 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 transition-colors ${
              tab === key
                ? 'bg-[#1558C9] text-white border-[#1248A6]'
                : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
            }`}
          >
            <Icon className="w-4 h-4" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {/* TAB 1: DELAY RISKS & ALERTS */}
      {tab === 'RISKS' && (
        <div className="space-y-4">
          {recentAlerts.length > 0 && (
            <div className="p-4 rounded-2xl bg-orange-50/70 border border-orange-200 space-y-2.5">
              <div className="flex items-center gap-2 text-xs font-mono font-bold uppercase text-orange-950">
                <AlertTriangle className="w-4 h-4 text-orange-700" />
                <span>Open Proactive Delay Alerts ({recentAlerts.length})</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {recentAlerts.slice(0, 6).map((al) => (
                  <div
                    key={al.id}
                    className="p-3 rounded-xl bg-white border border-orange-200 flex items-start justify-between gap-3 text-xs"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <strong className="font-mono text-slate-900">{al.tracking_number}</strong>
                        <RiskBadge level={al.risk_level} probability={al.delay_probability} />
                      </div>
                      <p className="text-slate-700">{al.recommended_action}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleAcknowledgeAlert(al.id)}
                      className="px-2.5 py-1 rounded-lg bg-slate-900 text-white text-[11px] font-mono hover:bg-slate-800 shrink-0 cursor-pointer"
                    >
                      Acknowledge
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Filters */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value, page: 1 }))}
                placeholder="Search tracking #..."
                aria-label="Search tracking number"
                className="w-full pl-8 pr-3 py-2 rounded-xl border border-slate-200"
              />
            </div>
            <select
              value={filters.risk_level}
              onChange={(e) => setFilters((f) => ({ ...f, risk_level: e.target.value, page: 1 }))}
              aria-label="Filter by risk level"
              className="px-3 py-2 rounded-xl border border-slate-200 bg-white"
            >
              <option value="">All Risk Levels</option>
              <option value="CRITICAL">Critical Risk</option>
              <option value="HIGH">High Risk</option>
              <option value="MEDIUM">Medium Risk</option>
              <option value="LOW">Low Risk</option>
              <option value="NO_SLA">No Promised SLA</option>
            </select>
            <select
              value={filters.stage}
              onChange={(e) => setFilters((f) => ({ ...f, stage: e.target.value, page: 1 }))}
              aria-label="Filter by shipment stage"
              className="px-3 py-2 rounded-xl border border-slate-200 bg-white"
            >
              <option value="">All Stages</option>
              <option value="PICKUP_ETA">Pickup</option>
              <option value="ORIGIN_BRANCH_ETA">Origin Branch Inward</option>
              <option value="BRANCH_PROCESSING">Branch Sorting / Manifest</option>
              <option value="LINEHAUL_ETA">Linehaul Transit</option>
              <option value="LAST_MILE_ETA">Last-Mile Delivery</option>
            </select>
            <select
              value={filters.prediction_source}
              onChange={(e) => setFilters((f) => ({ ...f, prediction_source: e.target.value, page: 1 }))}
              aria-label="Filter by prediction source"
              className="px-3 py-2 rounded-xl border border-slate-200 bg-white"
            >
              <option value="">All Prediction Sources</option>
              <option value="ML_MODEL">ML Model</option>
              <option value="DETERMINISTIC_BASELINE">Deterministic Baseline</option>
            </select>
            <input
              type="text"
              value={filters.district}
              onChange={(e) => setFilters((f) => ({ ...f, district: e.target.value, page: 1 }))}
              placeholder="District (e.g. Madurai)"
              aria-label="Filter by district"
              className="px-3 py-2 rounded-xl border border-slate-200"
            />
          </div>

          {/* Risk Table */}
          <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-mono uppercase text-slate-600">
                  <th className="py-3 px-4">Tracking #</th>
                  <th className="py-3 px-4">Route Corridor</th>
                  <th className="py-3 px-4">Current Stage</th>
                  <th className="py-3 px-4">Predicted ETA</th>
                  <th className="py-3 px-4">Delay Risk</th>
                  <th className="py-3 px-4">Source</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {riskItems.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-slate-500">
                      {loading ? 'Loading active shipment risk telemetry...' : 'No active shipments match the current filters.'}
                    </td>
                  </tr>
                ) : (
                  riskItems.map((item) => (
                    <tr key={item.parcel_id} className="border-b border-slate-100 hover:bg-slate-50/70">
                      <td className="py-3 px-4">
                        <Link
                          to={`/parcels/${item.tracking_number}`}
                          className="font-mono font-bold text-[#1558C9] hover:underline"
                        >
                          {item.tracking_number}
                        </Link>
                        <div className="text-[11px] text-slate-500">{item.service_type}</div>
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-800">
                          {item.sender_city} → {item.receiver_city}
                        </div>
                        <div className="text-[11px] text-slate-500">{item.origin_branch_name || 'Origin Branch'}</div>
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-700">{item.shipment_stage}</td>
                      <td className="py-3 px-4">
                        <div className="font-mono font-semibold text-slate-900">
                          ~{Math.round(item.predicted_duration_minutes)} min
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {item.predicted_delivery_at ? new Date(item.predicted_delivery_at).toLocaleString() : '—'}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <RiskBadge level={item.risk_level} probability={item.delay_probability} />
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-600">{item.prediction_source}</td>
                      <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => openShipmentDetail(item.tracking_number, false)}
                          className="px-2.5 py-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-[11px] font-semibold cursor-pointer"
                        >
                          Inspect
                        </button>
                        <button
                          type="button"
                          onClick={() => openShipmentDetail(item.tracking_number, true)}
                          className="px-2.5 py-1 rounded-lg bg-[#1558C9] text-white hover:bg-[#1248A6] text-[11px] font-semibold cursor-pointer"
                        >
                          Recalculate
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>

            {riskTotal > 15 && (
              <div className="px-4 py-3 flex items-center justify-between border-t border-slate-200 text-xs">
                <span className="text-slate-600">
                  Page {filters.page} · {riskTotal} active shipments evaluated
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={filters.page <= 1}
                    onClick={() => setFilters((f) => ({ ...f, page: Math.max(1, f.page - 1) }))}
                    className="px-3 py-1 rounded-lg border border-slate-300 disabled:opacity-40 cursor-pointer"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={filters.page * 15 >= riskTotal}
                    onClick={() => setFilters((f) => ({ ...f, page: f.page + 1 }))}
                    className="px-3 py-1 rounded-lg border border-slate-300 disabled:opacity-40 cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: BOTTLENECKS & RISK BREAKDOWN */}
      {tab === 'ANALYTICS' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="p-5 rounded-2xl bg-white border border-slate-200 space-y-4">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
              Active Shipment Delay Risk Distribution
            </h3>
            <div className="space-y-3 text-xs">
              {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'NO_SLA'] as const).map((lvl) => {
                const count = analytics?.risk_distribution?.[lvl] ?? 0;
                const denom = Math.max(1, analytics?.predicted_active_count || 1);
                const pct = Math.round((count / denom) * 100);
                const barColor =
                  lvl === 'CRITICAL'
                    ? 'bg-rose-600'
                    : lvl === 'HIGH'
                      ? 'bg-orange-500'
                      : lvl === 'MEDIUM'
                        ? 'bg-amber-500'
                        : lvl === 'LOW'
                          ? 'bg-emerald-500'
                          : 'bg-slate-400';
                return (
                  <div key={lvl} className="space-y-1">
                    <div className="flex justify-between items-center">
                      <RiskBadge level={lvl} />
                      <span className="font-mono font-bold text-slate-800">
                        {count} ({pct}%)
                      </span>
                    </div>
                    <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                      <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="p-5 rounded-2xl bg-white border border-slate-200 space-y-4">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
              Branch Processing &amp; Dispatch Bottlenecks
            </h3>
            {!analytics?.branch_bottlenecks?.length ? (
              <p className="text-xs text-slate-500 py-6">No active branch backlogs detected.</p>
            ) : (
              <div className="space-y-2.5 text-xs">
                {analytics.branch_bottlenecks.map((b: any) => (
                  <div
                    key={b.branch_id}
                    className="p-3 rounded-xl border border-slate-200 flex items-center justify-between"
                  >
                    <div>
                      <p className="font-semibold text-slate-900">{b.branch_name}</p>
                      <p className="text-[11px] text-slate-500">{b.city}</p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 font-mono font-bold text-[11px]">
                      {b.pending_backlog_count} pending
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: MODEL REGISTRY & TRAINING */}
      {tab === 'MODELS' && (
        <div className="space-y-5">
          {/* Dataset Inventory & Safety Separation */}
          <div className="p-5 rounded-2xl bg-white border border-slate-200 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h3 className="text-xs font-mono font-bold uppercase text-slate-800 flex items-center gap-1.5">
                  <Database className="w-4 h-4 text-[#1558C9]" />
                  <span>Dataset Provenance &amp; Training Controls</span>
                </h3>
                <p className="text-xs text-slate-600 mt-1">
                  {statusData?.dataset_inventory?.provenance_note}
                </p>
              </div>
              {isAdmin && (
                <div className="flex flex-wrap items-center gap-2">
                  {statusData?.synthetic_training_allowed && (
                    <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={useSyntheticFallback}
                        onChange={(e) => setUseSyntheticFallback(e.target.checked)}
                      />
                      <span>Synthetic TN Fallback</span>
                    </label>
                  )}
                  {useSyntheticFallback && statusData?.synthetic_training_allowed && (
                    <select
                      value={syntheticCount}
                      onChange={(e) => setSyntheticCount(Number(e.target.value))}
                      aria-label="Synthetic dataset size"
                      className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                    >
                      <option value={1000}>1,000 Shipments (Quick)</option>
                      <option value={5000}>5,000 Shipments (Dev)</option>
                      <option value={10000}>10,000 Shipments (Compare)</option>
                    </select>
                  )}
                  <button
                    type="button"
                    disabled={trainBusy}
                    onClick={handleStartTraining}
                    className="px-3.5 py-2 rounded-xl bg-[#030407] hover:bg-slate-900 text-[#D4FF24] text-xs font-mono font-bold flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
                  >
                    <Play className="w-3.5 h-3.5" />
                    <span>{trainBusy ? 'Training Pipeline Running...' : 'Run Training Suite'}</span>
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">Real Completed</span>
                <p className="font-mono font-bold text-base text-slate-900">
                  {statusData?.dataset_inventory?.real_delivered_shipments ?? 0}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">Demo Completed</span>
                <p className="font-mono font-bold text-base text-slate-900">
                  {statusData?.dataset_inventory?.demo_delivered_shipments ?? 0}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">TN Directory Records</span>
                <p className="font-mono font-bold text-base text-slate-900">
                  {statusData?.dataset_inventory?.tn_company_directory_records ?? 0}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">Active Delay Model</span>
                <p className="font-mono font-bold text-sm text-slate-900 truncate">
                  {activeDelay ? activeDelay.algorithm : 'Heuristic Fallback'}
                </p>
              </div>
            </div>
          </div>

          {/* Registered Models */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
              Governed Model Registry (Verify &amp; Promote / Rollback)
            </h3>
            {models.length === 0 ? (
              <p className="text-xs text-slate-500 py-4">
                No ML models registered yet. Deterministic stage-aware baseline is serving predictions safely.
              </p>
            ) : (
              <div className="space-y-2.5">
                {models.map((m) => (
                  <div
                    key={m.id}
                    className={`p-3.5 rounded-xl border text-xs flex flex-col md:flex-row md:items-center justify-between gap-3 ${
                      m.is_active ? 'border-emerald-400 bg-emerald-50/40' : 'border-slate-200'
                    }`}
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <strong className="font-mono text-slate-900">{m.model_version}</strong>
                        <span className="px-2 py-0.5 rounded bg-slate-100 font-mono text-[10px] text-slate-800">
                          {m.task_type}
                        </span>
                        <span className="font-semibold text-[#1558C9]">{m.algorithm}</span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold ${
                            m.status === 'ACTIVE'
                              ? 'bg-emerald-200 text-emerald-950'
                              : m.status === 'REJECTED'
                                ? 'bg-rose-100 text-rose-900'
                                : 'bg-slate-200 text-slate-800'
                          }`}
                        >
                          {m.status}
                        </span>
                        {m.is_synthetic && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-amber-100 text-amber-900">
                            SYNTHETIC DATA
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] font-mono text-slate-600 flex flex-wrap gap-3">
                        <span>Rows: {m.training_record_count}</span>
                        <span>Beats Baseline: {m.beats_baseline ? 'YES' : 'NO'}</span>
                        {m.evaluation_metrics?.test?.mae_minutes != null && (
                          <span>Test MAE: {m.evaluation_metrics.test.mae_minutes} min</span>
                        )}
                        {m.evaluation_metrics?.test?.roc_auc != null && (
                          <span>ROC-AUC: {m.evaluation_metrics.test.roc_auc}</span>
                        )}
                        {m.evaluation_metrics?.test?.brier_score != null && (
                          <span>Brier: {m.evaluation_metrics.test.brier_score}</span>
                        )}
                      </div>
                    </div>

                    {isAdmin && !m.is_active && (m.status === 'CANDIDATE' || m.status === 'ARCHIVED') && (
                      <div className="flex gap-2 shrink-0">
                        <button
                          type="button"
                          onClick={() => handleActivateModel(m.id, m.status === 'ARCHIVED')}
                          className="px-3 py-1.5 rounded-lg bg-[#1558C9] hover:bg-[#1248A6] text-white text-[11px] font-mono font-bold flex items-center gap-1 cursor-pointer"
                        >
                          {m.status === 'ARCHIVED' ? (
                            <>
                              <RotateCcw className="w-3.5 h-3.5" />
                              <span>Rollback</span>
                            </>
                          ) : (
                            <>
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              <span>Activate</span>
                            </>
                          )}
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Recent Training Runs */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase text-slate-800">Training &amp; Evaluation History</h3>
            {runs.length === 0 ? (
              <p className="text-xs text-slate-500">No training runs recorded yet.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {runs.map((r) => (
                  <div key={r.id} className="p-3 rounded-xl border border-slate-200 flex flex-wrap justify-between gap-2">
                    <div>
                      <strong className="font-mono">{r.run_code}</strong> · {r.task_type} ({r.data_source})
                      <div className="text-[11px] text-slate-500">
                        Split: {r.train_count} train / {r.val_count} val / {r.test_count} test ·{' '}
                        {r.duration_seconds != null ? `${r.duration_seconds}s` : '—'}
                      </div>
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-slate-100 font-mono text-[11px] font-bold h-fit">
                      {r.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 4: MLOPS MONITORING */}
      {tab === 'MONITORING' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-xs font-mono font-bold uppercase text-slate-800">
                Production MLOps Telemetry, PSI Drift &amp; Fallback Tracking
              </h3>
              <p className="text-xs text-slate-500 mt-1">
                Tracks prediction latency, baseline fallback rate, outcome calibration error, and feature/probability drift.
              </p>
            </div>
            {isAdmin && (
              <button
                type="button"
                onClick={handleMonitoringSweep}
                className="px-3.5 py-2 rounded-xl bg-[#1558C9] hover:bg-[#1248A6] text-white text-xs font-mono font-semibold cursor-pointer"
              >
                Record Monitoring Snapshot
              </button>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
              <span className="text-[10px] font-mono uppercase text-slate-500">7d Predictions</span>
              <p className="font-mono font-bold text-lg">{monitoring?.current?.prediction_count ?? 0}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
              <span className="text-[10px] font-mono uppercase text-slate-500">Fallback Rate</span>
              <p className="font-mono font-bold text-lg">{monitoring?.current?.fallback_rate_pct ?? 0}%</p>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
              <span className="text-[10px] font-mono uppercase text-slate-500">Latency (Avg / P95)</span>
              <p className="font-mono font-bold text-lg">
                {monitoring?.current?.avg_latency_ms ?? 0} / {monitoring?.current?.p95_latency_ms ?? 0} ms
              </p>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
              <span className="text-[10px] font-mono uppercase text-slate-500">Drift Status (PSI)</span>
              <p className="font-mono font-bold text-lg">
                {monitoring?.current?.drift_psi_max != null ? monitoring.current.drift_psi_max : 'Stable'}
                {monitoring?.current?.drift_detected ? ' (ALERT)' : ''}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Shipment Prediction Detail Modal */}
      <Modal
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={`Prediction Breakdown: ${detailPred?.tracking_number || ''}`}
      >
        {detailPred && (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-200">
              <RiskBadge level={detailPred.risk_level} probability={detailPred.delay_probability} />
              <span className="font-mono text-[11px] text-slate-600">
                {detailPred.prediction_source} · {detailPred.model_version}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">Estimated Remaining Time</span>
                <p className="font-mono font-bold text-base text-slate-900">
                  {Math.round(detailPred.predicted_duration_minutes)} minutes
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-mono uppercase text-slate-500">
                  Window ({Math.round(detailPred.confidence_level * 100)}% {detailPred.uncertainty_method})
                </span>
                <p className="font-mono font-semibold text-slate-900">
                  {detailPred.uncertainty_low_at
                    ? `${new Date(detailPred.uncertainty_low_at).toLocaleTimeString()} – ${new Date(detailPred.uncertainty_high_at || detailPred.uncertainty_low_at).toLocaleTimeString()}`
                    : 'Delivered / Closed'}
                </p>
              </div>
            </div>

            <div className="space-y-1.5">
              <h4 className="font-mono font-bold uppercase text-[11px] text-slate-700">Stage Breakdown</h4>
              {detailPred.stages.map((st) => (
                <div
                  key={st.stage_name}
                  className="p-2 rounded-lg border border-slate-200 flex items-center justify-between"
                >
                  <span className="font-mono">
                    {st.stage_order}. {st.stage_name}
                  </span>
                  <span className="font-mono font-semibold">
                    {st.is_completed ? 'Completed' : st.is_skipped ? 'Skipped (Local)' : `~${Math.round(st.predicted_duration_minutes)} min`}
                  </span>
                </div>
              ))}
            </div>

            <div className="space-y-1.5">
              <h4 className="font-mono font-bold uppercase text-[11px] text-slate-700">Contributing Factors</h4>
              {detailPred.explanation_factors.map((f, idx) => (
                <div key={idx} className="p-2 rounded-lg bg-slate-50 border border-slate-200">
                  <strong>{f.label}:</strong> {f.detail}
                </div>
              ))}
            </div>

            {detailHistory.length > 1 && (
              <div className="text-[11px] text-slate-500 font-mono">
                Recorded prediction updates: {detailHistory.length} snapshot(s)
              </div>
            )}

            <div className="p-2.5 rounded-xl bg-blue-50/70 border border-blue-200 text-[11px] text-blue-950 flex gap-2">
              <Info className="w-4 h-4 text-blue-700 shrink-0" />
              <span>{detailPred.disclaimer}</span>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
