import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Building2,
  CheckCircle2,
  Clock,
  ExternalLink,
  GitBranch,
  Navigation,
  Package,
  PackagePlus,
  Radio,
  RefreshCw,
  Truck,
  Users,
  Warehouse,
} from 'lucide-react';
import { analyticsApi, geographyApi, parcelApi, routeApi, tnCompaniesApi } from '../api';
import { regionsApi } from '../api/regions';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { ActiveVehiclePosition, TamilNaduMap } from '../components/TamilNaduMap';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { DashboardStats, DeliveryRoute, LogisticsCompany, Parcel } from '../types';

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const { activeCompany, branches, contextVersion, selectedBranchId, switching } = useCompany();
  const role = user?.role;
  const isStaff = role !== 'CUSTOMER';
  const isDispatcherOrAdmin =
    role === 'SUPER_ADMIN' || role === 'ORG_ADMIN' || role === 'BRANCH_MANAGER';

  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [biOverview, setBiOverview] = useState<any>(null);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedRouteId, setSelectedRouteId] = useState<number | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [activeRegionInfo, setActiveRegionInfo] = useState<any>(null);
  const [sampleCompanies, setSampleCompanies] = useState<LogisticsCompany[]>([]);
  const [showCompaniesOnMap, setShowCompaniesOnMap] = useState(false);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(
    async (isManual = false) => {
      if (isManual) setRefreshing(true);
      else setLoading(true);
      setError(null);

      // Clear stale previous-company state immediately before re-fetching (§5)
      if (!isManual) {
        setParcels([]);
        setActiveRoutes([]);
        setSelectedRouteId(null);
      }

      try {
        const branchParam = selectedBranchId !== 'ALL' ? selectedBranchId : undefined;
        const [statsRes, biRes, parcelsRes, routesRes, boundaryRes, regionRes] = await Promise.all([
          analyticsApi.getDashboard().catch(() => null),
          isDispatcherOrAdmin && analyticsApi?.getOverview
            ? analyticsApi.getOverview({ branch_id: branchParam }).catch(() => null)
            : Promise.resolve(null),
          parcelApi.list({ search: '', branch_id: branchParam }).catch(() => []),
          isStaff ? routeApi.listActive().catch(() => []) : Promise.resolve([]),
          (geographyApi?.getRegionalBoundary
            ? geographyApi.getRegionalBoundary().catch(() => geographyApi?.getTamilNaduBoundary?.().catch(() => null))
            : geographyApi?.getTamilNaduBoundary?.().catch(() => null)) ?? Promise.resolve(null),
          regionsApi?.getActive ? regionsApi.getActive().catch(() => null) : Promise.resolve(null),
        ]);

        setStats(statsRes);
        setBiOverview(biRes);
        setParcels(parcelsRes);
        if (regionRes) setActiveRegionInfo(regionRes);
        const filteredRoutes = branchParam
          ? routesRes.filter((r) => r.branch_id === branchParam)
          : routesRes;
        setActiveRoutes(filteredRoutes);
        if (filteredRoutes.length > 0) {
          setSelectedRouteId((prev) =>
            filteredRoutes.some((r) => r.id === prev) ? prev : filteredRoutes[0].id,
          );
        }
        if (boundaryRes) setBoundaryGeoJson(boundaryRes);
      } catch {
        setError('Unable to load operational overview data. Please retry.');
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [isStaff, isDispatcherOrAdmin, contextVersion, selectedBranchId],
  );

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!showCompaniesOnMap || sampleCompanies.length > 0) return;
    tnCompaniesApi
      .getMapPoints({ exclude_fallback: true, limit: 150 })
      .then((pts) => setSampleCompanies(pts))
      .catch(() => {});
  }, [showCompaniesOnMap, sampleCompanies.length]);

  const activeShipmentsCount = useMemo(
    () =>
      parcels.filter((p) =>
        [
          'BOOKED',
          'PICKUP_SCHEDULED',
          'PICKED_UP',
          'AT_ORIGIN_BRANCH',
          'IN_TRANSIT',
          'AT_DESTINATION_BRANCH',
          'OUT_FOR_DELIVERY',
        ].includes(p.delivery_status),
      ).length,
    [parcels],
  );

  const pendingDeliveriesCount = useMemo(
    () =>
      parcels.filter((p) =>
        ['BOOKED', 'PICKUP_SCHEDULED', 'AT_ORIGIN_BRANCH', 'OUT_FOR_DELIVERY'].includes(
          p.delivery_status,
        ),
      ).length,
    [parcels],
  );

  const deliveredTodayCount = useMemo(() => {
    const todayStr = new Date().toISOString().slice(0, 10);
    const todayMatches = parcels.filter(
      (p) =>
        p.delivery_status === 'DELIVERED' &&
        (p.actual_delivery_date || p.booking_date || '').startsWith(todayStr),
    ).length;
    return todayMatches || stats?.delivered_parcels || 0;
  }, [parcels, stats?.delivered_parcels]);

  const vehiclesOnRouteCount = useMemo(
    () => activeRoutes.filter((r) => r.status === 'IN_PROGRESS' || r.status === 'DISPATCHED').length,
    [activeRoutes],
  );

  const selectedRoute = useMemo(
    () => activeRoutes.find((r) => r.id === selectedRouteId) || activeRoutes[0] || null,
    [activeRoutes, selectedRouteId],
  );

  const selectedRouteGeometry = useMemo(
    () => selectedRoute?.geometry_points || [],
    [selectedRoute],
  );

  const validFacilityStops = useMemo(() => {
    return branches
      .filter((b) => b.latitude != null && b.longitude != null)
      .map((b, i) => ({
        sequence: i + 1,
        role: b.is_hub ? 'ORIGIN' : 'WAYPOINT',
        label: `${b.is_hub ? 'HUB' : 'Branch'}: ${b.branch_name}`,
        sublabel: `${b.city}${b.is_demo ? ' · Demo' : ''}`,
        latitude: Number(b.latitude),
        longitude: Number(b.longitude),
      }));
  }, [branches]);

  const activeVehicleMarker: ActiveVehiclePosition | null = useMemo(() => {
    if (
      !selectedRoute ||
      selectedRoute.current_latitude == null ||
      selectedRoute.current_longitude == null
    ) {
      return null;
    }
    return {
      latitude: selectedRoute.current_latitude,
      longitude: selectedRoute.current_longitude,
      label: `${selectedRoute.vehicle_number || selectedRoute.route_code} · Live`,
      isSimulated: false,
      lastUpdated: selectedRoute.last_telemetry_at ?? undefined,
    };
  }, [selectedRoute]);

  const companyBranchesCount = stats?.total_branches ?? branches.filter((b) => !b.is_hub).length;
  const companyHubsCount = stats?.total_hubs ?? branches.filter((b) => b.is_hub).length;
  const companyEmployeesCount = stats?.active_employees ?? 0;
  const companyVehiclesCount = stats?.total_vehicles ?? stats?.available_vehicles ?? 0;

  if (loading || switching) {
    return (
      <div className="space-y-6">
        <div className="h-24 rounded-xl border border-slate-200 lf-skeleton" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((idx) => (
            <div key={idx} className="h-24 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
        <div className="h-80 rounded-xl border border-slate-200 lf-skeleton" />
      </div>
    );
  }

  return (
    <div className="space-y-6 lf-panel-enter">
      {/* Section A — Page Header + Selected Company Information (§7) */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl sm:text-2xl font-semibold text-slate-900">Operations Overview</h1>
            {activeRegionInfo?.active_districts?.length > 0 && (
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-blue-50 text-[#1558C9] border border-blue-200">
                Active Region: {activeRegionInfo.active_districts.join(', ')} ({activeRegionInfo.deployment_profile})
              </span>
            )}
          </div>
          <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
            {user?.role === 'SUPER_ADMIN'
              ? 'LogiFlows Global Limited · Centralized Regional Logistics Network'
              : `${activeCompany ? activeCompany.name : `Organization #${user?.organization_id || 1}`} · Regional Courier Operations`}
          </p>
        </div>

        <button
          type="button"
          onClick={() => loadData(true)}
          disabled={refreshing}
          className="self-start sm:self-auto px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5 cursor-pointer transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
          <span>{refreshing ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* Selected Company Context Banner & Compact Company Resources (§7) */}
      {(activeCompany || isStaff) && (
        <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-start gap-3 min-w-0">
            <div className="w-10 h-10 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
              <Building2 className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-semibold text-slate-900 truncate">
                  {user?.role === 'SUPER_ADMIN' && !activeCompany
                    ? 'LogiFlows Global Limited'
                    : activeCompany?.logistics_company?.company_name || activeCompany?.name || 'Authorized Company'}
                </span>
                {activeCompany?.company_cin && (
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                    CIN {activeCompany.company_cin}
                  </span>
                )}
                {activeCompany?.is_demo && (
                  <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                    DEMO DATASET COMPANY
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 mt-0.5 truncate">
                {user?.role === 'SUPER_ADMIN' && !activeCompany
                  ? `Unified ${activeRegionInfo?.active_districts?.length ? activeRegionInfo.active_districts.join(', ') : 'Regional'} Multi-Company Network · Centralized Operations`
                  : activeCompany?.logistics_company
                    ? `${activeCompany.logistics_company.service_category} · ${activeCompany.logistics_company.demo_city} (PIN ${activeCompany.logistics_company.pincode}) · ${activeCompany.logistics_company.gps_label}`
                    : activeCompany?.address || 'Authorized Logistics Operator'}
              </p>
            </div>
          </div>

          {isStaff && (
            <div className="flex flex-wrap items-center gap-3 pt-2 lg:pt-0 border-t lg:border-t-0 border-slate-100 text-xs shrink-0">
              <Link to="/branches" className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-200 text-slate-700 hover:border-blue-300">
                <GitBranch className="w-3.5 h-3.5 text-blue-600" />
                <span className="font-semibold text-slate-900">{companyBranchesCount}</span> Branches
              </Link>
              <Link to="/branch-hubs" className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-200 text-slate-700 hover:border-blue-300">
                <Warehouse className="w-3.5 h-3.5 text-blue-600" />
                <span className="font-semibold text-slate-900">{companyHubsCount}</span> Hubs
              </Link>
              <Link to="/employees" className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-200 text-slate-700 hover:border-blue-300">
                <Users className="w-3.5 h-3.5 text-blue-600" />
                <span className="font-semibold text-slate-900">{companyEmployeesCount}</span> Staff
              </Link>
              <Link to="/vehicles" className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-200 text-slate-700 hover:border-blue-300">
                <Truck className="w-3.5 h-3.5 text-blue-600" />
                <span className="font-semibold text-slate-900">{companyVehiclesCount}</span> Vehicles
              </Link>
            </div>
          )}
        </div>
      )}

      {error && (
        <div role="alert" className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">
          {error}
        </div>
      )}

      {/* Section B — 4 Primary Operational Metric Cards (§7 Max 4 cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4 transition-shadow hover:shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">Active Shipments</span>
            <Package className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">{activeShipmentsCount}</p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 transition-shadow hover:shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">Vehicles on Route</span>
            <Truck className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">{vehiclesOnRouteCount}</p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 transition-shadow hover:shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">Pending Deliveries</span>
            <Clock className="w-4 h-4 text-amber-600" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">{pendingDeliveriesCount}</p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 transition-shadow hover:shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-500">Delivered Today</span>
            <CheckCircle2 className="w-4 h-4 text-green-600" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">{deliveredTodayCount}</p>
        </div>
      </div>

      {isDispatcherOrAdmin && biOverview?.operational_summary && (
        <div
          className="bg-white border border-slate-200 rounded-xl p-4"
          data-testid="dashboard-bi-summary"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#1558C9]" />
              <h2 className="text-sm font-semibold text-slate-900">
                Operational Performance Summary
              </h2>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                {biOverview.scope?.region || 'VIRUDHUNAGAR'} · 30d
              </span>
            </div>
            <Link
              to="/reports"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1558C9] hover:underline"
            >
              <BarChart3 className="w-3.5 h-3.5" />
              Open Full Reports &amp; Insights
            </Link>
          </div>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2">
              <p className="text-slate-500">Completed Deliveries</p>
              <p className="text-base font-bold text-slate-900 mt-0.5">
                {biOverview.operational_summary.completed_deliveries ?? 0}
              </p>
            </div>
            <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2">
              <p className="text-slate-500">On-Time SLA Rate</p>
              <p className="text-base font-bold text-slate-900 mt-0.5">
                {biOverview.operational_summary.on_time_delivery_rate_pct !== null &&
                biOverview.operational_summary.on_time_delivery_rate_pct !== undefined
                  ? `${biOverview.operational_summary.on_time_delivery_rate_pct}%`
                  : 'N/A'}
              </p>
            </div>
            <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2">
              <p className="text-slate-500">Avg Delivery Duration</p>
              <p className="text-base font-bold text-slate-900 mt-0.5">
                {biOverview.operational_summary.avg_delivery_duration_hours !== null &&
                biOverview.operational_summary.avg_delivery_duration_hours !== undefined
                  ? `${biOverview.operational_summary.avg_delivery_duration_hours} hrs`
                  : 'N/A'}
              </p>
            </div>
            <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2">
              <p className="text-slate-500">Pending Branch Ops</p>
              <p className="text-base font-bold text-slate-900 mt-0.5">
                {biOverview.operational_summary.pending_branch_operations ?? 0}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Section C — Primary Map Widget */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-900">Live Tamil Nadu Fleet Map</h2>
              {activeRegionInfo?.enforcement_enabled && activeRegionInfo?.active_districts?.length === 1 && (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-blue-50 text-[#1558C9] border border-blue-200">
                  {activeRegionInfo.active_districts[0]} Active Scope
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              {activeRoutes.length > 0
                ? `${activeRoutes.length} active route(s) · ${validFacilityStops.length} mapped facility pins`
                : `${validFacilityStops.length} mapped branches/hubs · Toggle company hubs if needed`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeRoutes.length > 1 && (
              <select
                aria-label="Select active vehicle on map"
                value={selectedRoute?.id ?? ''}
                onChange={(e) => setSelectedRouteId(Number(e.target.value))}
                className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
              >
                {activeRoutes.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.route_code} ({r.vehicle_number || r.status})
                  </option>
                ))}
              </select>
            )}
            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={showCompaniesOnMap}
                onChange={(e) => setShowCompaniesOnMap(e.target.checked)}
              />
              <span>Show Company Hubs</span>
            </label>
            {isStaff && (
              <Link
                to="/live-tracking"
                className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium inline-flex items-center gap-1"
              >
                <Radio className="w-3.5 h-3.5" />
                Open Live Tracking
              </Link>
            )}
          </div>
        </div>

        <TamilNaduMap
          boundaryGeoJson={boundaryGeoJson}
          companies={showCompaniesOnMap ? sampleCompanies : []}
          routeGeometry={selectedRouteGeometry}
          stops={validFacilityStops}
          activeVehicle={activeVehicleMarker}
          heightClass="h-[340px] lg:h-[400px]"
        />
      </div>

      {/* Section D — Quick Actions */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {isDispatcherOrAdmin && (
          <Link
            to="/route-planner"
            className="bg-white border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 rounded-xl p-4 flex items-center justify-between transition-all duration-150"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center">
                <Navigation className="w-4 h-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">Plan Route</p>
                <p className="text-xs text-slate-500">Optimize TN stops</p>
              </div>
            </div>
            <ExternalLink className="w-4 h-4 text-slate-400" />
          </Link>
        )}

        {isStaff && (
          <Link
            to="/live-tracking"
            className="bg-white border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 rounded-xl p-4 flex items-center justify-between transition-all duration-150"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-sky-50 text-sky-600 flex items-center justify-center">
                <Radio className="w-4 h-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">Track Vehicle</p>
                <p className="text-xs text-slate-500">Live GPS &amp; ETA</p>
              </div>
            </div>
            <ExternalLink className="w-4 h-4 text-slate-400" />
          </Link>
        )}

        <Link
          to="/book-parcel"
          className="bg-white border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 rounded-xl p-4 flex items-center justify-between transition-all duration-150"
        >
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-green-50 text-green-600 flex items-center justify-center">
              <PackagePlus className="w-4 h-4" />
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900">Book Parcel</p>
              <p className="text-xs text-slate-500">New consignment</p>
            </div>
          </div>
          <ExternalLink className="w-4 h-4 text-slate-400" />
        </Link>

        {isDispatcherOrAdmin && (
          <Link
            to="/logistics-companies"
            className="bg-white border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 rounded-xl p-4 flex items-center justify-between transition-all duration-150"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-amber-50 text-amber-600 flex items-center justify-center">
                <Building2 className="w-4 h-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">Find Logistics Company</p>
                <p className="text-xs text-slate-500">2,238 TN directory</p>
              </div>
            </div>
            <ExternalLink className="w-4 h-4 text-slate-400" />
          </Link>
        )}
      </div>

      {/* Section E — Active Deliveries */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">Active Deliveries</h2>
          <Link
            to="/parcels"
            className="text-xs font-medium text-blue-600 hover:text-blue-700 hover:underline"
          >
            View All
          </Link>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 font-medium">
                <th className="py-2.5 px-3 sm:px-4">ID</th>
                <th className="hidden sm:table-cell py-2.5 px-4">Destination</th>
                <th className="py-2.5 px-3 sm:px-4">Status</th>
                <th className="py-2.5 px-3 sm:px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {parcels.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-8 text-center text-slate-500">
                    No active shipments recorded yet.
                  </td>
                </tr>
              ) : (
                parcels.slice(0, 5).map((parcel) => (
                  <tr key={parcel.id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-3 sm:px-4 font-mono font-semibold text-slate-900">
                      <div>{parcel.tracking_number}</div>
                      <div className="sm:hidden font-sans font-normal text-[11px] text-slate-500">
                        {parcel.receiver_city}, {parcel.receiver_state}
                      </div>
                    </td>
                    <td className="hidden sm:table-cell py-2.5 px-4 text-slate-700">
                      {parcel.receiver_city}, {parcel.receiver_state}
                    </td>
                    <td className="py-2.5 px-3 sm:px-4">
                      <StatusBadge status={parcel.delivery_status} size="sm" />
                    </td>
                    <td className="py-2.5 px-3 sm:px-4 text-right whitespace-nowrap">
                      <Link
                        to={`/parcels/${parcel.tracking_number}`}
                        className="text-blue-600 hover:underline font-medium"
                      >
                        View
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
