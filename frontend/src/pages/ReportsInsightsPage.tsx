import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Building2,
  CheckCircle2,
  Cpu,
  Download,
  FileText,
  Filter,
  IndianRupee,
  MapPin,
  RefreshCw,
  Settings2,
  Truck,
  Users,
} from 'lucide-react';
import { analyticsApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { Modal } from '../components/Modal';

type ReportTab =
  | 'OVERVIEW'
  | 'SHIPMENTS'
  | 'BRANCHES'
  | 'AGENTS'
  | 'FLEET_ROUTES'
  | 'FINANCE'
  | 'AI_DECISIONS';

const DATE_PRESETS = [
  { key: 'today', label: 'Today' },
  { key: 'last_7d', label: 'Last 7 Days' },
  { key: 'last_30d', label: 'Last 30 Days' },
  { key: 'current_month', label: 'Current Month' },
  { key: 'previous_month', label: 'Previous Month' },
];

const formatNull = (val: unknown, suffix = '') =>
  val === null || val === undefined ? 'N/A (No data)' : `${val}${suffix}`;

export const ReportsInsightsPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const role = user?.role || 'CUSTOMER';
  const isManager = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(role);
  const isAdmin = ['SUPER_ADMIN', 'ORG_ADMIN'].includes(role);

  const [tab, setTab] = useState<ReportTab>((searchParams.get('tab') as ReportTab) || 'OVERVIEW');
  const [preset, setPreset] = useState(searchParams.get('preset') || 'last_30d');
  const [startDate, setStartDate] = useState(searchParams.get('start_date') || '');
  const [endDate, setEndDate] = useState(searchParams.get('end_date') || '');
  const [districtFilter, setDistrictFilter] = useState(searchParams.get('district') || '');
  const [localityFilter, setLocalityFilter] = useState(searchParams.get('locality') || '');

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const [overviewData, setOverviewData] = useState<any>(null);
  const [shipmentsData, setShipmentsData] = useState<any>(null);
  const [branchesData, setBranchesData] = useState<any>(null);
  const [companiesData, setCompaniesData] = useState<any>(null);
  const [agentsData, setAgentsData] = useState<any>(null);
  const [dispatchData, setDispatchData] = useState<any>(null);
  const [fleetData, setFleetData] = useState<any>(null);
  const [geoData, setGeoData] = useState<any>(null);
  const [financeData, setFinanceData] = useState<any>(null);
  const [mlData, setMlData] = useState<any>(null);
  const [recsData, setRecsData] = useState<any>(null);
  const [thresholds, setThresholds] = useState<any>(null);
  const [exportsList, setExportsList] = useState<any[]>([]);
  const [kpis, setKpis] = useState<any[]>([]);
  const [kpiModalOpen, setKpiModalOpen] = useState(false);
  const [thresholdModalOpen, setThresholdModalOpen] = useState(false);

  const buildFilterParams = useCallback(() => {
    const p: Record<string, any> = { preset };
    if (startDate && endDate) {
      p.start_date = startDate;
      p.end_date = endDate;
    }
    if (districtFilter.trim()) p.district = districtFilter.trim();
    if (localityFilter.trim()) p.locality = localityFilter.trim();
    return p;
  }, [preset, startDate, endDate, districtFilter, localityFilter]);

  const fetchTabData = useCallback(
    async (targetTab: ReportTab, filterParams: Record<string, any>) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        if (targetTab === 'OVERVIEW') {
          const [ov, recs, exp] = await Promise.all([
            analyticsApi.getOverview(filterParams),
            isManager ? analyticsApi.getRecommendations({ refresh: true }).catch(() => null) : Promise.resolve(null),
            role !== 'CUSTOMER' ? analyticsApi.listExports().catch(() => ({ exports: [] })) : Promise.resolve({ exports: [] }),
          ]);
          setOverviewData(ov);
          if (recs) setRecsData(recs);
          setExportsList(exp?.exports || []);
        } else if (targetTab === 'SHIPMENTS') {
          const shp = await analyticsApi.getShipments(filterParams);
          setShipmentsData(shp);
        } else if (targetTab === 'BRANCHES') {
          const [br, geo, comp] = await Promise.all([
            analyticsApi.getBranches(filterParams),
            analyticsApi.getGeospatial(filterParams),
            isAdmin ? analyticsApi.getCompanies(filterParams).catch(() => null) : Promise.resolve(null),
          ]);
          setBranchesData(br);
          setGeoData(geo);
          if (comp) setCompaniesData(comp);
        } else if (targetTab === 'AGENTS') {
          const [ag, disp] = await Promise.all([
            analyticsApi.getAgents(filterParams),
            isManager ? analyticsApi.getDispatch(filterParams).catch(() => null) : Promise.resolve(null),
          ]);
          setAgentsData(ag);
          if (disp) setDispatchData(disp);
        } else if (targetTab === 'FLEET_ROUTES') {
          const fl = await analyticsApi.getFleetAndRoutes(filterParams);
          setFleetData(fl);
        } else if (targetTab === 'FINANCE') {
          const fin = await analyticsApi.getFinance(filterParams);
          setFinanceData(fin);
        } else if (targetTab === 'AI_DECISIONS') {
          const [ml, recs, thr] = await Promise.all([
            analyticsApi.getMl(filterParams).catch(() => null),
            analyticsApi.getRecommendations({ refresh: true }).catch(() => null),
            analyticsApi.getThresholds().catch(() => null),
          ]);
          if (ml) setMlData(ml);
          if (recs) setRecsData(recs);
          if (thr) setThresholds(thr);
        }
      } catch (err: any) {
        setErrorMsg(err?.response?.data?.detail || 'Unable to load analytics report for the selected filters.');
      } finally {
        setLoading(false);
      }
    },
    [isManager, isAdmin, role],
  );

  useEffect(() => {
    let active = true;
    const params = buildFilterParams();
    analyticsApi
      .getOverview(params)
      .then((res) => {
        if (active) setOverviewData(res);
      })
      .catch(() => {});
    analyticsApi
      .listKpis()
      .then((res) => {
        if (active) setKpis(res.definitions || []);
      })
      .catch(() => {});
    if (isManager) {
      analyticsApi
        .getRecommendations({ refresh: false })
        .then((res) => {
          if (active) setRecsData(res);
        })
        .catch(() => {});
    }
    return () => {
      active = false;
    };
  }, [buildFilterParams, isManager]);

  const handleSelectTab = (nextTab: ReportTab) => {
    setTab(nextTab);
    setSearchParams((prev) => {
      const n = new URLSearchParams(prev);
      n.set('tab', nextTab);
      return n;
    });
    fetchTabData(nextTab, buildFilterParams());
  };

  const handleApplyFilters = (e?: React.FormEvent) => {
    e?.preventDefault();
    const params = buildFilterParams();
    setSearchParams((prev) => {
      const n = new URLSearchParams(prev);
      n.set('preset', preset);
      if (districtFilter) n.set('district', districtFilter);
      else n.delete('district');
      return n;
    });
    fetchTabData(tab, params);
  };

  const handleExport = async (format: 'CSV' | 'PDF' | 'EXCEL') => {
    const reportMap: Record<ReportTab, string> = {
      OVERVIEW: 'OVERVIEW',
      SHIPMENTS: 'SHIPMENTS',
      BRANCHES: 'BRANCHES',
      AGENTS: 'AGENTS',
      FLEET_ROUTES: 'FLEET_ROUTES',
      FINANCE: 'FINANCE',
      AI_DECISIONS: 'DISPATCH',
    };
    try {
      setBannerMsg(null);
      const created = await analyticsApi.createExport({
        report_type: reportMap[tab],
        export_format: format,
        ...buildFilterParams(),
      });
      await analyticsApi.downloadExport(created.export_id, created.file_name);
      setBannerMsg(`Exported ${created.file_name} (${created.row_count} rows, ${created.data_classification}).`);
      const listRes = await analyticsApi.listExports().catch(() => ({ exports: [] }));
      setExportsList(listRes.exports || []);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Report export is not authorized for this account.');
    }
  };

  const handleRecommendationAction = async (recId: number, action: 'ACKNOWLEDGE' | 'RESOLVE' | 'DISMISS') => {
    try {
      await analyticsApi.actionRecommendation(recId, { action });
      setBannerMsg(`Recommendation #${recId} marked ${action}.`);
      const fresh = await analyticsApi.getRecommendations({ refresh: false });
      setRecsData(fresh);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update recommendation.');
    }
  };

  const handleSaveThresholds = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!thresholds) return;
    try {
      const saved = await analyticsApi.updateThresholds({
        district_code: thresholds.district_code || 'VIRUDHUNAGAR',
        branch_dwell_threshold_min: Number(thresholds.branch_dwell_threshold_min),
        pickup_wait_threshold_min: Number(thresholds.pickup_wait_threshold_min),
        vehicle_utilization_low_pct: Number(thresholds.vehicle_utilization_low_pct),
        delay_risk_threshold: Number(thresholds.delay_risk_threshold),
      });
      setThresholds(saved);
      setThresholdModalOpen(false);
      setBannerMsg('Operational analytics thresholds saved and recorded in Audit Log.');
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to save thresholds.');
    }
  };

  const visibleTabs: Array<{ key: ReportTab; label: string; icon: React.ReactNode }> = [
    { key: 'OVERVIEW', label: 'Overview', icon: <BarChart3 className="w-4 h-4" /> },
    { key: 'SHIPMENTS', label: 'Shipments & SLA', icon: <Activity className="w-4 h-4" /> },
    ...(isManager ? [{ key: 'BRANCHES' as ReportTab, label: 'Branches & Geo', icon: <Building2 className="w-4 h-4" /> }] : []),
    ...(role !== 'CUSTOMER' ? [{ key: 'AGENTS' as ReportTab, label: 'Delivery Agents', icon: <Users className="w-4 h-4" /> }] : []),
    ...(role !== 'CUSTOMER' ? [{ key: 'FLEET_ROUTES' as ReportTab, label: 'Fleet & Routes', icon: <Truck className="w-4 h-4" /> }] : []),
    ...(isManager ? [{ key: 'FINANCE' as ReportTab, label: 'Finance', icon: <IndianRupee className="w-4 h-4" /> }] : []),
    ...(isManager ? [{ key: 'AI_DECISIONS' as ReportTab, label: 'AI & Decisions', icon: <Cpu className="w-4 h-4" /> }] : []),
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports & Business Intelligence"
        badge="PHASE 19 • VIRUDHUNAGAR BI • KPI GOVERNANCE"
        subtitle="Unified SQL-backed shipment SLA, branch bottleneck, fleet savings, ledger financial analytics, and advisory recommendations."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setKpiModalOpen(true)}
              className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5 cursor-pointer"
            >
              <BookOpen className="w-3.5 h-3.5 text-[#1558C9]" />
              KPI Definitions ({kpis.length})
            </button>
            {role !== 'CUSTOMER' && (
              <>
                <button
                  type="button"
                  onClick={() => handleExport('CSV')}
                  className="px-3 py-2 rounded-lg bg-[#030407] text-[#D4FF24] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export CSV
                </button>
                <button
                  type="button"
                  onClick={() => handleExport('EXCEL')}
                  className="px-3 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export Excel
                </button>
                <button
                  type="button"
                  onClick={() => handleExport('PDF')}
                  className="px-3 py-2 rounded-lg bg-[#1558C9] hover:bg-[#1044A3] text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <FileText className="w-3.5 h-3.5" />
                  Export PDF
                </button>
              </>
            )}
          </div>
        }
      />

      {errorMsg && (
        <div role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {bannerMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{bannerMsg}</span>
        </div>
      )}

      {/* Date Range (Asia/Kolkata -> UTC) & Scope Filters */}
      <form
        onSubmit={handleApplyFilters}
        className="bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap items-end gap-3"
      >
        <div>
          <label className="block text-[11px] font-mono uppercase text-slate-500 mb-1">Reporting Window (IST)</label>
          <select
            aria-label="Reporting window preset"
            value={preset}
            onChange={(e) => setPreset(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
          >
            {DATE_PRESETS.map((p) => (
              <option key={p.key} value={p.key}>
                {p.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-mono uppercase text-slate-500 mb-1">Start Date</label>
          <input
            type="date"
            aria-label="Report start date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
          />
        </div>

        <div>
          <label className="block text-[11px] font-mono uppercase text-slate-500 mb-1">End Date</label>
          <input
            type="date"
            aria-label="Report end date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
          />
        </div>

        <div>
          <label className="block text-[11px] font-mono uppercase text-slate-500 mb-1">Locality</label>
          <input
            type="text"
            placeholder="e.g. Sivakasi"
            value={localityFilter}
            onChange={(e) => setLocalityFilter(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white w-36"
          />
        </div>

        <div>
          <label className="block text-[11px] font-mono uppercase text-slate-500 mb-1">District</label>
          <input
            type="text"
            placeholder="Virudhunagar"
            value={districtFilter}
            onChange={(e) => setDistrictFilter(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white w-36"
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-[#1044A3] text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
        >
          <Filter className="w-3.5 h-3.5" />
          Apply Filters
        </button>

        <button
          type="button"
          onClick={() => fetchTabData(tab, { ...buildFilterParams(), bypass_cache: true })}
          disabled={loading}
          className="px-3 py-2 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs text-slate-700 inline-flex items-center gap-1 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </form>

      {/* Role-Aware Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2" role="tablist">
        {visibleTabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            type="button"
            onClick={() => handleSelectTab(t.key)}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
              tab === t.key
                ? 'bg-[#030407] text-[#D4FF24]'
                : 'bg-white border border-slate-200 text-slate-700 hover:border-[#1558C9]'
            }`}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: OVERVIEW */}
      {tab === 'OVERVIEW' && overviewData && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-slate-500">
            <span>
              Active District Scope: <strong>{(overviewData.scope?.active_districts || []).join(', ')}</strong> · Profile:{' '}
              {overviewData.scope?.deployment_profile}
            </span>
            <span>
              Metric v{overviewData.metric_version} · Freshness: {new Date(overviewData.generated_at).toLocaleString()}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <span className="text-xs text-slate-500">Active Shipments</span>
              <p className="text-2xl font-bold text-[#030407] mt-1">{overviewData.primary_kpis?.active_shipments ?? 0}</p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <span className="text-xs text-slate-500">Pending Assignments</span>
              <p className="text-2xl font-bold text-[#1558C9] mt-1">{overviewData.primary_kpis?.pending_assignments ?? 0}</p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <span className="text-xs text-slate-500">Available Agents</span>
              <p className="text-2xl font-bold text-[#030407] mt-1">
                {formatNull(overviewData.primary_kpis?.available_delivery_agents)}
              </p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <span className="text-xs text-slate-500">Delivery Exceptions</span>
              <p className="text-2xl font-bold text-amber-700 mt-1">{overviewData.primary_kpis?.delivery_exceptions ?? 0}</p>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div>
              <span className="text-xs text-slate-500">Completed Deliveries</span>
              <p className="text-xl font-bold text-slate-900 mt-1">
                {overviewData.operational_summary.completed_deliveries}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">On-Time SLA Rate</span>
              <p className="text-xl font-bold text-emerald-700 mt-1">
                {formatNull(overviewData.operational_summary.on_time_delivery_rate_pct, '%')}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Avg Delivery Duration</span>
              <p className="text-xl font-bold text-slate-900 mt-1">
                {formatNull(overviewData.operational_summary.avg_delivery_duration_hours, ' hrs')}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Pending Branch Ops</span>
              <p className="text-xl font-bold text-slate-900 mt-1">
                {overviewData.operational_summary.pending_branch_operations}
              </p>
            </div>
          </div>

          {exportsList.length > 0 && (
            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-2">
              <h3 className="text-xs font-mono font-bold uppercase text-slate-700">Recent Authorized Exports</h3>
              <div className="divide-y divide-slate-100 text-xs">
                {exportsList.slice(0, 5).map((ex) => (
                  <div key={ex.export_id} className="py-2 flex items-center justify-between gap-2">
                    <span className="font-mono">{ex.file_name} ({ex.row_count} rows · {ex.data_classification})</span>
                    <button
                      type="button"
                      onClick={() => analyticsApi.downloadExport(ex.export_id, ex.file_name)}
                      className="text-[#1558C9] font-semibold hover:underline cursor-pointer"
                    >
                      Download
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: SHIPMENTS, SLA & BOTTLENECKS */}
      {tab === 'SHIPMENTS' && shipmentsData && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {Object.entries(shipmentsData.counts).map(([k, v]) => (
              <div key={k} className="bg-white border border-slate-200 rounded-xl p-3.5">
                <span className="text-[11px] font-mono uppercase text-slate-500">{k.replace(/_/g, ' ')}</span>
                <p className="text-xl font-bold text-slate-900 mt-1">{String(v)}</p>
              </div>
            ))}
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">SLA Performance & Active Risk</h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200">
                <span className="text-emerald-800">On-Time Rate</span>
                <p className="text-lg font-bold text-emerald-950 mt-0.5">
                  {formatNull(shipmentsData.sla.on_time_delivery_rate_pct, '%')}
                </p>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-600">On-Time Completed</span>
                <p className="text-lg font-bold text-slate-900 mt-0.5">{shipmentsData.sla.on_time_completed}</p>
              </div>
              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200">
                <span className="text-rose-800">Late Completed</span>
                <p className="text-lg font-bold text-rose-950 mt-0.5">{shipmentsData.sla.late_completed}</p>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-600">Unknown SLA</span>
                <p className="text-lg font-bold text-slate-900 mt-0.5">{shipmentsData.sla.unknown_sla_completed}</p>
              </div>
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200">
                <span className="text-amber-800">At-Risk (ML)</span>
                <p className="text-lg font-bold text-amber-950 mt-0.5">{shipmentsData.sla.active_at_risk_predicted}</p>
              </div>
              <div className="p-3 rounded-lg bg-red-50 border border-red-200">
                <span className="text-red-800">Overdue Active</span>
                <p className="text-lg font-bold text-red-950 mt-0.5">{shipmentsData.sla.active_overdue_actual}</p>
              </div>
            </div>
            <p className="text-[11px] text-slate-500">{shipmentsData.sla.denominator_note}</p>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3 overflow-x-auto">
            <h3 className="text-sm font-semibold text-slate-900">
              Lifecycle Stage Bottlenecks (Largest Delay Stage:{' '}
              {shipmentsData.bottlenecks.largest_delay_stage || 'Insufficient timestamps'})
            </h3>
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 font-mono uppercase">
                  <th className="py-2 pr-3">Stage</th>
                  <th className="py-2 pr-3">Samples</th>
                  <th className="py-2 pr-3">Avg (min)</th>
                  <th className="py-2 pr-3">Median (min)</th>
                  <th className="py-2">P95 (min)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(shipmentsData.bottlenecks.stages).map(([stage, st]: [string, any]) => (
                  <tr key={stage}>
                    <td className="py-2 pr-3 font-mono font-medium text-slate-900">{stage}</td>
                    <td className="py-2 pr-3">{st.count}</td>
                    <td className="py-2 pr-3">{formatNull(st.avg)}</td>
                    <td className="py-2 pr-3">{formatNull(st.median)}</td>
                    <td className="py-2">{formatNull(st.p95)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: BRANCHES, GEO HOTSPOTS & COMPANIES */}
      {tab === 'BRANCHES' && branchesData && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 rounded-xl p-5 overflow-x-auto space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Branch Inventory, Queue & Dwell Time ({branchesData.branch_count} facilities ·{' '}
                {branchesData.overloaded_count} overloaded)
              </h3>
              <span className="text-xs font-mono text-slate-500">
                Dwell Threshold: {branchesData.dwell_threshold_min} min
              </span>
            </div>
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 font-mono uppercase">
                  <th className="py-2 pr-3">Branch</th>
                  <th className="py-2 pr-3">Locality</th>
                  <th className="py-2 pr-3">Company</th>
                  <th className="py-2 pr-3">Inventory</th>
                  <th className="py-2 pr-3">Pending Sort</th>
                  <th className="py-2 pr-3">Pending Last-Mile</th>
                  <th className="py-2 pr-3">Avg Dwell</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {branchesData.branches.map((b: any) => (
                  <tr key={b.branch_id}>
                    <td className="py-2 pr-3 font-medium text-slate-900">{b.branch_name}</td>
                    <td className="py-2 pr-3">{b.locality}</td>
                    <td className="py-2 pr-3">{b.company_name}</td>
                    <td className="py-2 pr-3">{b.current_inventory}</td>
                    <td className="py-2 pr-3">{b.pending_sorting}</td>
                    <td className="py-2 pr-3">{b.pending_last_mile_assignment}</td>
                    <td className="py-2 pr-3">{formatNull(b.avg_dwell_time_min, ' min')}</td>
                    <td className="py-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold ${
                          b.overloaded_advisory
                            ? 'bg-amber-100 text-amber-900'
                            : 'bg-emerald-100 text-emerald-900'
                        }`}
                      >
                        {b.overloaded_advisory ? 'OVERLOAD ADVISORY' : 'HEALTHY'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {geoData && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                  <MapPin className="w-4 h-4 text-[#1558C9]" />
                  Virudhunagar Locality Demand & Exception Aggregation
                </h3>
                <span className="text-[11px] font-mono text-slate-500">{geoData.privacy_guard}</span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
                {geoData.locality_hotspots.map((loc: any) => (
                  <div key={`${loc.locality}-${loc.district}`} className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                    <p className="font-semibold text-slate-900 truncate">{loc.locality}</p>
                    <p className="text-[11px] text-slate-600 mt-1">
                      Pickups: <strong>{loc.pickup_count}</strong> · Delivered: <strong>{loc.delivery_count}</strong>
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {companiesData && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2 overflow-x-auto">
              <h3 className="text-sm font-semibold text-slate-900">Authorized Courier Company Overview</h3>
              <p className="text-[11px] text-slate-500">{companiesData.sample_size_note}</p>
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 font-mono uppercase">
                    <th className="py-2 pr-3">Company</th>
                    <th className="py-2 pr-3">Bookings</th>
                    <th className="py-2 pr-3">Delivered</th>
                    <th className="py-2 pr-3">SLA %</th>
                    <th className="py-2 pr-3">Fleet Util %</th>
                    <th className="py-2">Revenue (INR)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {companiesData.companies.map((c: any) => (
                    <tr key={c.organization_id}>
                      <td className="py-2 pr-3 font-medium text-slate-900">
                        {c.company_name} {c.low_sample_warning ? '(Low sample)' : ''}
                      </td>
                      <td className="py-2 pr-3">{c.booking_volume}</td>
                      <td className="py-2 pr-3">{c.completed_deliveries}</td>
                      <td className="py-2 pr-3">{formatNull(c.on_time_delivery_rate_pct, '%')}</td>
                      <td className="py-2 pr-3">{formatNull(c.fleet_utilization_pct, '%')}</td>
                      <td className="py-2">₹{c.recognized_revenue_inr}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: DELIVERY AGENTS & GPFD DISPATCH */}
      {tab === 'AGENTS' && agentsData && (
        <div className="space-y-6">
          {dispatchData && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
              <h3 className="text-sm font-semibold text-slate-900">GPFD Automatic Dispatch & Fairness Summary</h3>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs pt-1">
                <div>Requests: <strong>{dispatchData.dispatch_requests}</strong></div>
                <div>Auto Confirmed: <strong>{dispatchData.successful_auto_assignments}</strong></div>
                <div>Manual Fallback: <strong>{dispatchData.manual_fallback_assignments}</strong></div>
                <div>15-Min Escalations: <strong>{dispatchData.fifteen_min_escalations}</strong></div>
                <div>Jain Fairness: <strong>{formatNull(dispatchData.fairness.jains_fairness_index)}</strong></div>
              </div>
              <p className="text-[11px] text-slate-500">{dispatchData.fairness.limitations}</p>
            </div>
          )}

          <div className="bg-white border border-slate-200 rounded-xl p-5 overflow-x-auto space-y-2">
            <h3 className="text-sm font-semibold text-slate-900">Explainable Agent Performance ({agentsData.agent_count})</h3>
            <p className="text-[11px] text-slate-500">{agentsData.fairness_explanation}</p>
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 font-mono uppercase">
                  <th className="py-2 pr-3">Agent</th>
                  <th className="py-2 pr-3">Branch</th>
                  <th className="py-2 pr-3">Completed</th>
                  <th className="py-2 pr-3">Active</th>
                  <th className="py-2 pr-3">Pickup Rate</th>
                  <th className="py-2 pr-3">Delivery Rate</th>
                  <th className="py-2">Route km</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {agentsData.agents.map((a: any) => (
                  <tr key={a.employee_id}>
                    <td className="py-2 pr-3 font-medium text-slate-900">{a.employee_name}</td>
                    <td className="py-2 pr-3">{a.branch_name || 'Unassigned'}</td>
                    <td className="py-2 pr-3">{a.completed_assignments}</td>
                    <td className="py-2 pr-3">{a.active_assignments}</td>
                    <td className="py-2 pr-3">{formatNull(a.pickup_completion_rate_pct, '%')}</td>
                    <td className="py-2 pr-3">{formatNull(a.delivery_completion_rate_pct, '%')}</td>
                    <td className="py-2">{a.planned_route_distance_km} km</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 5: FLEET & ROUTES */}
      {tab === 'FLEET_ROUTES' && fleetData && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 rounded-xl p-5 grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
            <div>
              <span className="text-slate-500">Planned Route Distance</span>
              <p className="text-lg font-bold text-slate-900">{fleetData.routes.planned_distance_km} km</p>
            </div>
            <div>
              <span className="text-slate-500">Recorded Telemetry Distance</span>
              <p className="text-lg font-bold text-slate-900">{fleetData.routes.actual_recorded_distance_km} km</p>
            </div>
            <div>
              <span className="text-slate-500">Planned Savings vs Baseline</span>
              <p className="text-lg font-bold text-emerald-700">
                {formatNull(fleetData.routes.planned_distance_savings_pct, '%')}
              </p>
            </div>
            <div>
              <span className="text-slate-500">Deviations / Reroutes</span>
              <p className="text-lg font-bold text-slate-900">
                {fleetData.routes.route_deviations} / {fleetData.routes.route_recalculations}
              </p>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 overflow-x-auto space-y-2">
            <h3 className="text-sm font-semibold text-slate-900">Fleet Utilization ({fleetData.fleet.vehicle_count} vehicles)</h3>
            <p className="text-[11px] text-slate-500">{fleetData.fleet.fuel_assumption_note}</p>
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 font-mono uppercase">
                  <th className="py-2 pr-3">Registration</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Trips</th>
                  <th className="py-2 pr-3">Recorded km</th>
                  <th className="py-2 pr-3">Planned km</th>
                  <th className="py-2">Weight Util %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {fleetData.fleet.vehicles.map((v: any) => (
                  <tr key={v.vehicle_id}>
                    <td className="py-2 pr-3 font-mono font-medium">{v.registration_number}</td>
                    <td className="py-2 pr-3">{v.vehicle_type}</td>
                    <td className="py-2 pr-3">{v.status}</td>
                    <td className="py-2 pr-3">{v.completed_trips}</td>
                    <td className="py-2 pr-3">{v.total_recorded_distance_km}</td>
                    <td className="py-2 pr-3">{v.planned_route_distance_km}</td>
                    <td className="py-2">{formatNull(v.weight_utilization_pct, '%')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 6: FINANCE & UNIT ECONOMICS */}
      {tab === 'FINANCE' && financeData && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Ledger-Verified Revenue, COD Liability & Unit Margin</h3>
            <Link to="/billing-intelligence" className="text-xs font-semibold text-[#1558C9] hover:underline">
              Open Full Finance Workspace →
            </Link>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <span>Recognized Shipping Revenue</span>
              <p className="text-lg font-bold text-[#030407] mt-0.5">₹{financeData.recognized_shipping_revenue_inr}</p>
            </div>
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-200">
              <span>Merchant COD Liability (2300)</span>
              <p className="text-lg font-bold text-amber-950 mt-0.5">₹{financeData.merchant_cod_liabilities_inr}</p>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <span>Recorded Expenses</span>
              <p className="text-lg font-bold text-slate-900 mt-0.5">₹{financeData.recorded_expenses_inr}</p>
            </div>
            <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200">
              <span>Est. Contribution Margin</span>
              <p className="text-lg font-bold text-emerald-950 mt-0.5">
                ₹{financeData.unit_economics.estimated_contribution_margin_inr}
              </p>
            </div>
          </div>
          <p className="text-[11px] text-slate-500">{financeData.unit_economics.cost_disclaimer}</p>
        </div>
      )}

      {/* TAB 7: AI PERFORMANCE & ADVISORY RECOMMENDATIONS */}
      {tab === 'AI_DECISIONS' && (
        <div className="space-y-6">
          {mlData && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900">Phase 16 ML Monitoring (Real vs Synthetic Separated)</h3>
                <Link to="/ai-intelligence" className="text-xs font-semibold text-[#1558C9] hover:underline">
                  Open ML Registry →
                </Link>
              </div>
              <p className="text-xs text-slate-600">{mlData.synthetic_separation_note}</p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs pt-2">
                <div>Predictions (7d): <strong>{mlData.monitoring?.prediction_count ?? 0}</strong></div>
                <div>Operational MAE: <strong>{formatNull(mlData.monitoring?.mae_seconds ? (mlData.monitoring.mae_seconds / 60).toFixed(1) : null, ' min')}</strong></div>
                <div>Open Risk Alerts: <strong>{mlData.open_delay_alerts}</strong></div>
                <div>Active Models: <strong>{mlData.active_models?.length ?? 0}</strong></div>
              </div>
            </div>
          )}

          {recsData && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Advisory Operational Recommendations ({recsData.count})</h3>
                  <p className="text-[11px] text-slate-500">{recsData.advisory_disclaimer}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setThresholdModalOpen(true)}
                  className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                >
                  <Settings2 className="w-3.5 h-3.5 text-[#1558C9]" />
                  Thresholds
                </button>
              </div>

              {recsData.recommendations.length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No open threshold anomalies detected in active scope.</p>
              ) : (
                <div className="space-y-2.5">
                  {recsData.recommendations.map((r: any) => (
                    <div key={r.id} className="p-3.5 rounded-xl border border-slate-200 bg-slate-50 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="space-y-1 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2 py-0.5 rounded bg-[#030407] text-[#D4FF24] font-mono text-[10px] font-bold">
                            {r.severity}
                          </span>
                          <span className="font-semibold text-slate-900">{r.entity_label}</span>
                          <span className="font-mono text-[11px] text-slate-500">[{r.status}]</span>
                        </div>
                        <p className="text-slate-700">{r.explanation}</p>
                        <p className="text-[#1558C9] font-medium">Suggested Action: {r.suggested_action}</p>
                      </div>
                      {r.status === 'OPEN' && (
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            onClick={() => handleRecommendationAction(r.id, 'ACKNOWLEDGE')}
                            className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-300 text-xs font-medium cursor-pointer"
                          >
                            Acknowledge
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRecommendationAction(r.id, 'RESOLVE')}
                            className="px-2.5 py-1.5 rounded-lg bg-[#1558C9] text-white text-xs font-medium cursor-pointer"
                          >
                            Resolve
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* KPI Definitions Modal */}
      <Modal isOpen={kpiModalOpen} onClose={() => setKpiModalOpen(false)} title="Centralized KPI Definition Registry">
        <div className="space-y-3 max-h-[65vh] overflow-y-auto pr-1 text-xs">
          {kpis.map((k) => (
            <div key={k.metric_id} className="p-3 rounded-lg border border-slate-200 bg-slate-50 space-y-1">
              <div className="flex items-center justify-between font-mono font-bold text-[#1558C9]">
                <span>{k.name}</span>
                <span>{k.unit} · v{k.version}</span>
              </div>
              <p className="text-slate-700">{k.description}</p>
              <p className="font-mono text-[11px] text-slate-600">Formula: {k.formula}</p>
              <p className="text-[11px] text-amber-800">Note: {k.limitations}</p>
            </div>
          ))}
        </div>
      </Modal>

      {/* Threshold Settings Modal */}
      <Modal isOpen={thresholdModalOpen} onClose={() => setThresholdModalOpen(false)} title="Operational Analytics Thresholds">
        {thresholds && (
          <form onSubmit={handleSaveThresholds} className="space-y-3 text-xs">
            <label className="block">
              <span className="font-medium text-slate-700">Branch Dwell Threshold (minutes)</span>
              <input
                type="number"
                value={thresholds.branch_dwell_threshold_min}
                onChange={(e) => setThresholds({ ...thresholds, branch_dwell_threshold_min: e.target.value })}
                className="w-full mt-1 px-3 py-2 rounded-lg border border-slate-300"
              />
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Pickup Wait Threshold (minutes)</span>
              <input
                type="number"
                value={thresholds.pickup_wait_threshold_min}
                onChange={(e) => setThresholds({ ...thresholds, pickup_wait_threshold_min: e.target.value })}
                className="w-full mt-1 px-3 py-2 rounded-lg border border-slate-300"
              />
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Low Vehicle Utilization Alert (%)</span>
              <input
                type="number"
                step="0.5"
                value={thresholds.vehicle_utilization_low_pct}
                onChange={(e) => setThresholds({ ...thresholds, vehicle_utilization_low_pct: e.target.value })}
                className="w-full mt-1 px-3 py-2 rounded-lg border border-slate-300"
              />
            </label>
            <button type="submit" className="w-full py-2.5 rounded-lg bg-[#1558C9] text-white font-semibold cursor-pointer">
              Save Threshold Policy
            </button>
          </form>
        )}
      </Modal>
    </div>
  );
};
