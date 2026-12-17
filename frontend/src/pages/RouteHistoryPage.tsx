import React, { useEffect, useState } from 'react';
import { History, X } from 'lucide-react';
import { geographyApi, routeApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { TamilNaduMap } from '../components/TamilNaduMap';
import { DeliveryRoute, RouteHistoryDetailResponse } from '../types';

export const RouteHistoryPage: React.FC = () => {
  const { contextVersion } = useCompany();
  const [routes, setRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedRoute, setSelectedRoute] = useState<DeliveryRoute | null>(null);
  const [detail, setDetail] = useState<RouteHistoryDetailResponse | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setRoutes([]);
    setSelectedRoute(null);
    setDetail(null);
    Promise.all([
      routeApi.listHistory(),
      geographyApi.getTamilNaduBoundary?.().catch(() => null) ?? Promise.resolve(null),
    ])
      .then(([list, boundary]) => {
        setRoutes(list);
        if (boundary) setBoundaryGeoJson(boundary);
      })
      .catch(() => setErrorMsg('Failed to load completed & cancelled route history.'))
      .finally(() => setLoading(false));
  }, [contextVersion]);

  const handleInspect = async (r: DeliveryRoute) => {
    setSelectedRoute(r);
    try {
      const hist = await routeApi.getHistory(r.id);
      setDetail(hist);
    } catch {
      setDetail(null);
    }
  };

  const selectedGeometry = selectedRoute?.geometry_points || [];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 flex items-center gap-2">
          <History className="w-5 h-5 text-blue-600" />
          Route History
        </h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Completed and cancelled route executions, original vs optimized distances, and reroute revisions.
        </p>
      </div>

      {errorMsg && (
        <div role="alert" className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">
          {errorMsg}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 font-medium">
                <th className="py-2.5 px-4">Route ID</th>
                <th className="py-2.5 px-4">Stops Summary</th>
                <th className="py-2.5 px-4">Vehicle</th>
                <th className="py-2.5 px-4">Date</th>
                <th className="py-2.5 px-4">Original / Optimized</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-500">
                    Loading route history…
                  </td>
                </tr>
              ) : routes.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-500">
                    No completed or cancelled route records found.
                  </td>
                </tr>
              ) : (
                routes.map((r) => {
                  const stops = r.stops || [];
                  const firstStop = stops[0]?.location_name || r.branch_name || 'Origin Depot';
                  const lastStop =
                    stops[stops.length - 1]?.location_name || 'Destination';
                  return (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="py-2.5 px-4 font-mono font-semibold text-slate-900">
                        {r.route_code}
                      </td>
                      <td className="py-2.5 px-4 text-slate-700 max-w-xs truncate">
                        {firstStop} → {lastStop} ({r.completed_stops}/{r.total_stops})
                      </td>
                      <td className="py-2.5 px-4 font-mono text-slate-600">
                        {r.vehicle_number || '—'}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-slate-500">
                        {(r.completed_at || r.created_at || '').slice(0, 10) || '—'}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-slate-700">
                        {r.baseline_distance_km} km → {r.total_distance_km} km
                      </td>
                      <td className="py-2.5 px-4">
                        <StatusBadge status={r.status} size="sm" />
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        <button
                          type="button"
                          onClick={() => handleInspect(r)}
                          className="text-blue-600 hover:underline font-medium cursor-pointer"
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Inspection Drawer */}
      {selectedRoute && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
          <div className="w-full max-w-lg bg-white h-full overflow-y-auto p-5 space-y-4 shadow-xl">
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900 font-mono">
                  {selectedRoute.route_code}
                </h2>
                <p className="text-xs text-slate-500">
                  {selectedRoute.completed_stops}/{selectedRoute.total_stops} stops completed
                </p>
              </div>
              <button
                type="button"
                aria-label="Close history drawer"
                onClick={() => setSelectedRoute(null)}
                className="p-1.5 rounded-lg hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {selectedGeometry.length >= 2 && (
              <TamilNaduMap
                boundaryGeoJson={boundaryGeoJson}
                companies={[]}
                primaryGeometry={selectedGeometry}
                heightClassName="h-52"
              />
            )}

            <div className="grid grid-cols-2 gap-2 text-xs font-mono bg-slate-50 p-3 rounded-lg border border-slate-200">
              <div>Baseline: {selectedRoute.baseline_distance_km} km</div>
              <div>Optimized: {selectedRoute.total_distance_km} km</div>
              <div>Est. Duration: {selectedRoute.estimated_duration_min} min</div>
              <div>Actual: {detail?.actual_duration_min ?? '—'} min</div>
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-semibold text-slate-900">Stops</h3>
              <div className="divide-y divide-slate-100 text-xs">
                {selectedRoute.stops.map((st) => (
                  <div key={st.id} className="py-1.5 flex justify-between gap-2">
                    <span>
                      #{st.sequence_order} {st.location_name}
                    </span>
                    <StatusBadge status={st.status} size="sm" />
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-semibold text-slate-900">
                Route Revisions &amp; Rerouting Events ({detail?.revisions.length ?? 0})
              </h3>
              {!detail || detail.revisions.length === 0 ? (
                <p className="text-xs text-slate-500">No route deviations or reroutes recorded.</p>
              ) : (
                <div className="space-y-2">
                  {detail.revisions.map((rev) => (
                    <div
                      key={rev.id}
                      className="p-2.5 rounded-lg border border-slate-200 bg-slate-50 text-xs space-y-1"
                    >
                      <p className="font-mono font-semibold text-blue-700">
                        Revision #{rev.revision_number} · {rev.trigger_source}
                      </p>
                      <p className="text-slate-700">{rev.recalculation_reason}</p>
                      <p className="font-mono text-[11px] text-slate-500">
                        {rev.previous_distance_km} → {rev.updated_distance_km} km · ETA{' '}
                        {rev.previous_eta_min} → {rev.updated_eta_min} min
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
