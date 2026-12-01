import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Building2,
  CheckCircle2,
  Clock,
  ExternalLink,
  Navigation,
  Package,
  PackagePlus,
  Radio,
  RefreshCw,
  Truck,
} from 'lucide-react';
import { analyticsApi, geographyApi, parcelApi, routeApi, tnCompaniesApi } from '../api';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { ActiveVehiclePosition, TamilNaduMap } from '../components/TamilNaduMap';
import { useAuth } from '../contexts/AuthContext';
import { DashboardStats, DeliveryRoute, LogisticsCompany, Parcel } from '../types';

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const role = user?.role;
  const isStaff = role !== 'CUSTOMER';
  const isDispatcherOrAdmin =
    role === 'SUPER_ADMIN' || role === 'ORG_ADMIN' || role === 'BRANCH_MANAGER';

  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedRouteId, setSelectedRouteId] = useState<number | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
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

      try {
        const [statsRes, parcelsRes, routesRes, boundaryRes] = await Promise.all([
          analyticsApi.getDashboard().catch(() => null),
          parcelApi.list({ search: '' }).catch(() => []),
          isStaff ? routeApi.listActive().catch(() => []) : Promise.resolve([]),
          geographyApi.getTamilNaduBoundary?.().catch(() => null) ?? Promise.resolve(null),
        ]);

        setStats(statsRes);
        setParcels(parcelsRes);
        setActiveRoutes(routesRes);
        if (routesRes.length > 0 && selectedRouteId === null) {
          setSelectedRouteId(routesRes[0].id);
        }
        if (boundaryRes) setBoundaryGeoJson(boundaryRes);
      } catch {
        setError('Unable to load operational overview data. Please retry.');
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [isStaff, selectedRouteId]
  );

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Only load clustered company sample when explicitly toggled on Overview map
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
        ['BOOKED', 'PICKUP_SCHEDULED', 'PICKED_UP', 'AT_ORIGIN_BRANCH', 'IN_TRANSIT', 'AT_DESTINATION_BRANCH', 'OUT_FOR_DELIVERY'].includes(
          p.delivery_status
        )
      ).length,
    [parcels]
  );

  const deliveredTodayCount = useMemo(() => {
    const todayStr = new Date().toISOString().slice(0, 10);
    const todayMatches = parcels.filter(
      (p) => p.delivery_status === 'DELIVERED' && (p.actual_delivery_date || p.booking_date || '').startsWith(todayStr)
    ).length;
    return todayMatches || stats?.delivered_parcels || 0;
  }, [parcels, stats?.delivered_parcels]);

  const vehiclesOnRouteCount = useMemo(
    () => activeRoutes.filter((r) => r.status === 'IN_PROGRESS' || r.status === 'DISPATCHED').length,
    [activeRoutes]
  );

  const selectedRoute = useMemo(
    () => activeRoutes.find((r) => r.id === selectedRouteId) || activeRoutes[0] || null,
    [activeRoutes, selectedRouteId]
  );

  const selectedRouteGeometry = useMemo(() => {
    return selectedRoute?.geometry_points || [];
  }, [selectedRoute]);

  const activeVehicleMarker: ActiveVehiclePosition | null = useMemo(() => {
    if (!selectedRoute || selectedRoute.current_latitude == null || selectedRoute.current_longitude == null) {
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

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-64 space-y-3">
        <div className="w-7 h-7 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
        <p className="text-xs font-mono text-slate-500">Loading Operations Overview…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Section A — Clean Overview Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-slate-900">
            Operations Overview
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {user?.organization_id
              ? `Organization #${user.organization_id}${user.branch_id ? ` · Branch #${user.branch_id}` : ''} · Tamil Nadu Operations`
              : 'Tamil Nadu Courier & Route Operations'}
          </p>
        </div>

        <button
          type="button"
          onClick={() => loadData(true)}
          disabled={refreshing}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin text-blue-600' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="p-3.5 rounded-lg border border-red-200 bg-red-50 text-red-700 text-xs flex items-center justify-between"
        >
          <span>{error}</span>
          <button type="button" onClick={() => loadData(true)} className="font-semibold underline cursor-pointer">
            Retry
          </button>
        </div>
      )}

      {/* Section B — Strictly 4 Operational Metric Cards (No Fake Percentage Trends) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 font-medium">
            <span>Active Shipments</span>
            <Package className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-semibold text-slate-900 mt-2">{activeShipmentsCount}</p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 font-medium">
            <span>Vehicles on Route</span>
            <Truck className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-semibold text-slate-900 mt-2">
            {isStaff ? vehiclesOnRouteCount : '—'}
          </p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 font-medium">
            <span>Pending Deliveries</span>
            <Clock className="w-4 h-4 text-amber-600" />
          </div>
          <p className="text-2xl font-semibold text-slate-900 mt-2">
            {stats?.pending_deliveries ?? activeShipmentsCount}
          </p>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 font-medium">
            <span>Delivered Today</span>
            <CheckCircle2 className="w-4 h-4 text-green-600" />
          </div>
          <p className="text-2xl font-semibold text-slate-900 mt-2">{deliveredTodayCount}</p>
        </div>
      </div>

      {/* Section C — Primary Live Tamil Nadu Fleet Map (Staff) or Track Hint (Customer) */}
      {isStaff && (
        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Live Tamil Nadu Fleet Map
              </h2>
              <p className="text-xs text-slate-500">
                {selectedRoute
                  ? `Showing ${selectedRoute.route_code} (${selectedRoute.status})`
                  : 'No active vehicles are currently on route.'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {activeRoutes.length > 0 && (
                <select
                  aria-label="Select active route"
                  value={selectedRoute?.id ?? ''}
                  onChange={(e) => setSelectedRouteId(Number(e.target.value))}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs text-slate-700"
                >
                  {activeRoutes.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.route_code} ({r.status})
                    </option>
                  ))}
                </select>
              )}

              <label className="inline-flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50">
                <input
                  type="checkbox"
                  checked={showCompaniesOnMap}
                  onChange={(e) => setShowCompaniesOnMap(e.target.checked)}
                  className="accent-blue-600"
                />
                Show Company Hubs
              </label>

              <Link
                to="/live-tracking"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium"
              >
                <Radio className="w-3.5 h-3.5" />
                Open Live Tracking
              </Link>
            </div>
          </div>

          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            companies={showCompaniesOnMap ? sampleCompanies : []}
            primaryGeometry={selectedRouteGeometry}
            activeVehicle={activeVehicleMarker}
            heightClassName="h-[360px]"
          />
        </div>
      )}

      {/* Section D — Strictly 4 Quick Actions */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {isDispatcherOrAdmin ? (
          <Link
            to="/route-planner"
            className="flex items-center justify-between p-4 rounded-xl border border-slate-200 bg-white hover:border-blue-300 hover:bg-blue-50/40 transition-colors"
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
        ) : (
          <Link
            to="/parcels"
            className="flex items-center justify-between p-4 rounded-xl border border-slate-200 bg-white hover:border-blue-300 hover:bg-blue-50/40 transition-colors"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center">
                <Package className="w-4 h-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">View Shipments</p>
                <p className="text-xs text-slate-500">Assigned parcels</p>
              </div>
            </div>
            <ExternalLink className="w-4 h-4 text-slate-400" />
          </Link>
        )}

        <Link
          to={isStaff ? '/live-tracking' : '/tracking'}
          className="flex items-center justify-between p-4 rounded-xl border border-slate-200 bg-white hover:border-blue-300 hover:bg-blue-50/40 transition-colors"
        >
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-sky-50 text-sky-600 flex items-center justify-center">
              <Radio className="w-4 h-4" />
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900">
                {isStaff ? 'Track Vehicle' : 'Track Shipment'}
              </p>
              <p className="text-xs text-slate-500">Live GPS &amp; ETA</p>
            </div>
          </div>
          <ExternalLink className="w-4 h-4 text-slate-400" />
        </Link>

        {role !== 'DELIVERY_AGENT' && (
          <Link
            to="/book-parcel"
            className="flex items-center justify-between p-4 rounded-xl border border-slate-200 bg-white hover:border-blue-300 hover:bg-blue-50/40 transition-colors"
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
        )}

        {isDispatcherOrAdmin && (
          <Link
            to="/logistics-companies"
            className="flex items-center justify-between p-4 rounded-xl border border-slate-200 bg-white hover:border-blue-300 hover:bg-blue-50/40 transition-colors"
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

      {/* Section E — Compact Active Deliveries Table (Max 5 rows + View All) */}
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
