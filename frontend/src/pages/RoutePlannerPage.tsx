import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  LocateFixed,
  Navigation,
  Play,
  Plus,
  Route,
  Search,
  Trash2,
} from 'lucide-react';
import { geographyApi, tnCompaniesApi, vehicleApi } from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { TamilNaduMap } from '../components/TamilNaduMap';
import { DispatcherPickupQueueCard } from '../components/DispatcherPickupQueueCard';
import { CompanyRouteResponse, LogisticsCompany, Vehicle, VehicleType } from '../types';

export const RoutePlannerPage: React.FC = () => {
  const { contextVersion, activeCompany } = useCompany();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [companyVehicles, setCompanyVehicles] = useState<Vehicle[]>([]);
  const [selectedFleetVehicleId, setSelectedFleetVehicleId] = useState<string>('');
  const [originQuery, setOriginQuery] = useState('');
  const [originResults, setOriginResults] = useState<LogisticsCompany[]>([]);
  const [destQuery, setDestQuery] = useState('');
  const [destResults, setDestResults] = useState<LogisticsCompany[]>([]);
  const [stopQuery, setStopQuery] = useState('');
  const [stopResults, setStopResults] = useState<LogisticsCompany[]>([]);

  const [originCompany, setOriginCompany] = useState<LogisticsCompany | null>(null);
  const [destCompany, setDestCompany] = useState<LogisticsCompany | null>(null);
  const [intermediateStops, setIntermediateStops] = useState<LogisticsCompany[]>([]);

  const [vehicleType, setVehicleType] = useState<VehicleType>('VAN');
  const [objective, setObjective] = useState<'FASTEST' | 'SHORTEST_DISTANCE'>('FASTEST');
  const [routeResult, setRouteResult] = useState<CompanyRouteResponse | null>(null);
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);

  const [optimizing, setOptimizing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    geographyApi
      .getTamilNaduBoundary?.()
      .then((b) => setBoundaryGeoJson(b))
      .catch(() => {});
  }, []);

  useEffect(() => {
    setCompanyVehicles([]);
    setSelectedFleetVehicleId('');
    vehicleApi
      ?.list?.()
      .then((vs) => {
        const usable = vs.filter((v) => v.status !== 'MAINTENANCE' && v.status !== 'RETIRED');
        setCompanyVehicles(usable);
      })
      .catch(() => {});
  }, [contextVersion]);

  // Hydrate companies if navigated from Logistics Companies page (?originCin=...&destCin=...&stopCins=...)
  useEffect(() => {
    const oCin = searchParams.get('originCin');
    const dCin = searchParams.get('destCin');
    const sCins = searchParams.get('stopCins');
    if (oCin) {
      tnCompaniesApi.getByCin(oCin).then(setOriginCompany).catch(() => {});
    }
    if (dCin) {
      tnCompaniesApi.getByCin(dCin).then(setDestCompany).catch(() => {});
    }
    if (sCins) {
      const list = sCins.split(',').filter(Boolean);
      Promise.all(list.map((cin) => tnCompaniesApi.getByCin(cin).catch(() => null))).then((res) => {
        setIntermediateStops(res.filter((c): c is LogisticsCompany => c !== null));
      });
    }
  }, [searchParams]);

  const searchCompanies = useCallback(
    async (query: string, setter: React.Dispatch<React.SetStateAction<LogisticsCompany[]>>) => {
      if (query.trim().length < 2) {
        setter([]);
        return;
      }
      try {
        const resp = await tnCompaniesApi.list({
          q: query.trim(),
          exclude_fallback: true,
          page_size: 8,
        });
        setter(resp.items);
      } catch {
        setter([]);
      }
    },
    []
  );

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(originQuery, setOriginResults), 220);
    return () => clearTimeout(t);
  }, [originQuery, searchCompanies]);

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(destQuery, setDestResults), 220);
    return () => clearTimeout(t);
  }, [destQuery, searchCompanies]);

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(stopQuery, setStopResults), 220);
    return () => clearTimeout(t);
  }, [stopQuery, searchCompanies]);

  const handleUseCurrentLocation = () => {
    if (!('geolocation' in navigator)) {
      setErrorMsg('Geolocation unavailable in this browser.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const nearest = await tnCompaniesApi.findNearest({
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
            limit: 1,
            exclude_fallback: true,
          });
          if (nearest.results.length > 0) {
            setOriginCompany(nearest.results[0].company);
            setOriginQuery('');
            setOriginResults([]);
          } else {
            setErrorMsg('No nearby Tamil Nadu company hub matched your GPS fix.');
          }
        } catch (err: any) {
          setErrorMsg(
            err?.response?.data?.detail || 'Your current GPS location is outside Tamil Nadu.'
          );
        }
      },
      (err) => setErrorMsg(`Location error: ${err.message}`)
    );
  };

  const handleAddStop = (comp: LogisticsCompany) => {
    if (
      comp.id === originCompany?.id ||
      comp.id === destCompany?.id ||
      intermediateStops.some((s) => s.id === comp.id)
    ) {
      return;
    }
    setIntermediateStops((prev) => [...prev, comp]);
    setStopQuery('');
    setStopResults([]);
  };

  const moveStop = (idx: number, dir: -1 | 1) => {
    const next = idx + dir;
    if (next < 0 || next >= intermediateStops.length) return;
    const copy = [...intermediateStops];
    const [item] = copy.splice(idx, 1);
    copy.splice(next, 0, item);
    setIntermediateStops(copy);
  };

  const handleOptimizeRoute = async () => {
    if (!originCompany || !destCompany) {
      setErrorMsg('Select both an Origin company and a Destination company.');
      return;
    }
    setErrorMsg(null);
    setOptimizing(true);
    try {
      const res = await tnCompaniesApi.optimizeRoute({
        source_company_id: originCompany.id,
        destination_company_id: destCompany.id,
        waypoint_company_ids: intermediateStops.map((s) => s.id),
        vehicle_type: vehicleType,
        objective,
        provider: 'osrm',
        strict_tamil_nadu: true,
        optimize_waypoints: true,
      });
      setRouteResult(res);
      setSelectedAltIdx(0);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Unable to compute Tamil Nadu road route.');
    } finally {
      setOptimizing(false);
    }
  };

  const handleStartTrip = () => {
    if (!originCompany || !destCompany) return;
    const params = new URLSearchParams({
      originId: String(originCompany.id),
      destId: String(destCompany.id),
      vehicle: vehicleType,
    });
    if (intermediateStops.length > 0) {
      params.set('stopIds', intermediateStops.map((s) => s.id).join(','));
    }
    navigate(`/live-tracking?${params.toString()}`);
  };

  const mapCompanies = useMemo(() => {
    const list: LogisticsCompany[] = [];
    if (originCompany) list.push(originCompany);
    intermediateStops.forEach((s) => list.push(s));
    if (destCompany) list.push(destCompany);
    return list;
  }, [originCompany, destCompany, intermediateStops]);

  const activeAlt =
    routeResult?.alternatives && routeResult.alternatives.length > 0
      ? routeResult.alternatives[selectedAltIdx] || routeResult.alternatives[0]
      : null;

  const activeGeometry =
    activeAlt?.geometry && activeAlt.geometry.length >= 2
      ? activeAlt.geometry
      : routeResult?.geometry || [];

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div
          role="alert"
          className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center justify-between"
        >
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="underline font-semibold cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* 30% Left Planning Panel / 70% Right Tamil Nadu Map Workspace (§5) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-4 space-y-4 bg-white border border-slate-200 rounded-xl p-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                <Route className="w-4 h-4 text-blue-600" />
                Route Planner
              </h1>
              {activeCompany && (
                <p className="text-[11px] text-slate-500 truncate max-w-[210px]">
                  {activeCompany.name}
                </p>
              )}
            </div>
            {(originCompany || destCompany || intermediateStops.length > 0) && (
              <button
                type="button"
                onClick={() => {
                  setOriginCompany(null);
                  setDestCompany(null);
                  setIntermediateStops([]);
                  setRouteResult(null);
                }}
                className="text-xs text-slate-500 hover:text-red-600 cursor-pointer"
              >
                Clear
              </button>
            )}
          </div>

          {/* Origin Search */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-slate-700">Origin</label>
              <button
                type="button"
                onClick={handleUseCurrentLocation}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-600 hover:underline cursor-pointer"
              >
                <LocateFixed className="w-3 h-3" />
                Use Current Location
              </button>
            </div>
            {originCompany ? (
              <div className="p-2.5 rounded-lg bg-blue-50/70 border border-blue-200 flex items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <p className="font-semibold text-slate-900 truncate">{originCompany.company_name}</p>
                  <p className="text-[11px] text-slate-600 font-mono">
                    {originCompany.demo_city} · {originCompany.gps_label}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOriginCompany(null)}
                  className="text-red-600 text-xs font-medium cursor-pointer"
                >
                  Change
                </button>
              </div>
            ) : (
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  aria-label="Search origin company"
                  value={originQuery}
                  onChange={(e) => setOriginQuery(e.target.value)}
                  placeholder="Search origin company, city, or CIN"
                  className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-blue-500"
                />
                {originResults.length > 0 && (
                  <div className="mt-1 border border-slate-200 rounded-lg bg-white divide-y divide-slate-100 max-h-40 overflow-y-auto shadow-lg z-20 relative">
                    {originResults.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => {
                          setOriginCompany(c);
                          setOriginQuery('');
                          setOriginResults([]);
                        }}
                        className="w-full text-left px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        <p className="font-medium text-slate-900 truncate">{c.company_name}</p>
                        <p className="text-[10px] text-slate-500 font-mono">
                          {c.demo_city} · PIN {c.pincode}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Intermediate Stops */}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-slate-700">
              Intermediate Stops ({intermediateStops.length})
            </label>
            {intermediateStops.map((stop, idx) => (
              <div
                key={stop.id}
                className="flex items-center justify-between gap-2 p-2 rounded-lg border border-slate-200 bg-slate-50 text-xs"
              >
                <span className="truncate font-medium text-slate-800">
                  {idx + 1}. {stop.company_name} ({stop.demo_city})
                </span>
                <div className="flex items-center gap-1 shrink-0">
                  <button type="button" onClick={() => moveStop(idx, -1)} className="p-1 hover:bg-white rounded cursor-pointer">
                    <ArrowUp className="w-3 h-3" />
                  </button>
                  <button type="button" onClick={() => moveStop(idx, 1)} className="p-1 hover:bg-white rounded cursor-pointer">
                    <ArrowDown className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setIntermediateStops((prev) => prev.filter((item) => item.id !== stop.id))
                    }
                    className="p-1 text-red-600 hover:bg-white rounded cursor-pointer"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              </div>
            ))}
            <div className="relative">
              <Plus className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                aria-label="Add intermediate stop"
                value={stopQuery}
                onChange={(e) => setStopQuery(e.target.value)}
                placeholder="Add intermediate company stop…"
                className="w-full pl-8 pr-3 py-1.5 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-blue-500"
              />
              {stopResults.length > 0 && (
                <div className="mt-1 border border-slate-200 rounded-lg bg-white divide-y divide-slate-100 max-h-36 overflow-y-auto shadow-lg z-20 relative">
                  {stopResults.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => handleAddStop(c)}
                      className="w-full text-left px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer"
                    >
                      <p className="font-medium text-slate-900 truncate">{c.company_name}</p>
                      <p className="text-[10px] text-slate-500 font-mono">{c.demo_city}</p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Destination Search */}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-slate-700">Destination</label>
            {destCompany ? (
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-300 flex items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <p className="font-semibold text-slate-900 truncate">{destCompany.company_name}</p>
                  <p className="text-[11px] text-slate-600 font-mono">
                    {destCompany.demo_city} · {destCompany.gps_label}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setDestCompany(null)}
                  className="text-red-600 text-xs font-medium cursor-pointer"
                >
                  Change
                </button>
              </div>
            ) : (
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  aria-label="Search destination company"
                  value={destQuery}
                  onChange={(e) => setDestQuery(e.target.value)}
                  placeholder="Search destination company, city, or CIN"
                  className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-blue-500"
                />
                {destResults.length > 0 && (
                  <div className="mt-1 border border-slate-200 rounded-lg bg-white divide-y divide-slate-100 max-h-40 overflow-y-auto shadow-lg z-20 relative">
                    {destResults.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => {
                          setDestCompany(c);
                          setDestQuery('');
                          setDestResults([]);
                        }}
                        className="w-full text-left px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer"
                      >
                        <p className="font-medium text-slate-900 truncate">{c.company_name}</p>
                        <p className="text-[10px] text-slate-500 font-mono">
                          {c.demo_city} · PIN {c.pincode}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Company Fleet Unit (optional company allocation) */}
          {companyVehicles.length > 0 && (
            <div className="text-xs">
              <label className="block font-medium text-slate-700 mb-1">
                Company Fleet Unit (Optional)
              </label>
              <select
                aria-label="Company fleet unit"
                value={selectedFleetVehicleId}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedFleetVehicleId(id);
                  const found = companyVehicles.find((v) => String(v.id) === id);
                  if (found) {
                    setVehicleType(found.vehicle_type);
                  }
                }}
                className="w-full px-2.5 py-2 rounded-lg border border-slate-200 bg-white"
              >
                <option value="">Any Vehicle Category</option>
                {companyVehicles.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_number} · {v.vehicle_type}
                    {v.assigned_driver_name ? ` (${v.assigned_driver_name})` : ' (Unassigned)'}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Vehicle & Fastest/Shortest Objective */}
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Vehicle</label>
              <select
                aria-label="Vehicle selection"
                value={vehicleType}
                onChange={(e) => setVehicleType(e.target.value as VehicleType)}
                className="w-full px-2.5 py-2 rounded-lg border border-slate-200 bg-white"
              >
                <option value="BIKE">Two-Wheeler</option>
                <option value="MOTORCYCLE">Motorcycle</option>
                <option value="SCOOTER">Scooter</option>
                <option value="THREE_WHEELER">Three-Wheeler</option>
                <option value="VAN">Delivery Van</option>
                <option value="LIGHT_COMMERCIAL">Light Commercial</option>
                <option value="MINI_TRUCK">Mini Truck</option>
                <option value="MEDIUM_TRUCK">Medium Truck</option>
                <option value="TRUCK">Truck</option>
                <option value="HEAVY_TRUCK">Heavy Truck</option>
                <option value="CONTAINER_TRUCK">Container Truck</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Objective</label>
              <select
                aria-label="Route objective"
                value={objective}
                onChange={(e) =>
                  setObjective(e.target.value as 'FASTEST' | 'SHORTEST_DISTANCE')
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-200 bg-white"
              >
                <option value="FASTEST">Fastest Route</option>
                <option value="SHORTEST_DISTANCE">Shortest Distance</option>
              </select>
            </div>
          </div>

          <button
            type="button"
            onClick={handleOptimizeRoute}
            disabled={optimizing}
            className="w-full py-2.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
          >
            <Navigation className="w-4 h-4" />
            {optimizing ? 'Optimizing Route…' : 'Optimize Route'}
          </button>

          {optimizing && (
            <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden" role="progressbar" aria-label="Calculating route">
              <div className="h-full w-2/3 bg-blue-600 rounded-full lf-skeleton" />
            </div>
          )}

          {/* Compact Route Comparison + Alternatives + Start Trip */}
          {routeResult && (
            <div className="pt-3 border-t border-slate-200 space-y-3" data-testid="planner-route-comparison">
              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="p-2 rounded-lg bg-slate-50 border border-slate-200">
                  <p className="text-[10px] text-slate-500">Distance</p>
                  <p className="text-sm font-semibold text-slate-900">{routeResult.distance_km} km</p>
                </div>
                <div className="p-2 rounded-lg bg-slate-50 border border-slate-200">
                  <p className="text-[10px] text-slate-500">Duration</p>
                  <p className="text-sm font-semibold text-slate-900">
                    {routeResult.estimated_travel_time_min} min
                  </p>
                </div>
                <div className="p-2 rounded-lg bg-slate-50 border border-slate-200">
                  <p className="text-[10px] text-slate-500">Saved</p>
                  <p className="text-sm font-semibold text-green-600">
                    {routeResult.comparison ? `${routeResult.comparison.distance_saved_km} km` : '0 km'}
                  </p>
                </div>
              </div>

              {routeResult.comparison && (
                <div className="space-y-0.5 text-[11px] text-slate-600 font-mono">
                  <p>
                    Original {routeResult.comparison.original_distance_km} km → Optimized{' '}
                    {routeResult.comparison.optimized_distance_km} km
                  </p>
                  {((routeResult.comparison.fuel_saved_liters ?? 0) > 0 || (routeResult.comparison.cost_saved_inr ?? 0) > 0) && (
                    <p className="text-emerald-700">
                      Est. Savings: {routeResult.comparison.fuel_saved_liters ?? 0} L · ₹{routeResult.comparison.cost_saved_inr ?? 0}
                    </p>
                  )}
                </div>
              )}

              <div className="space-y-1">
                <p className="text-[11px] font-medium text-slate-600">Optimized Stop Order</p>
                <ol className="text-xs text-slate-700 space-y-0.5 pl-4 list-decimal">
                  {routeResult.ordered_stops.map((st) => (
                    <li key={st.sequence}>
                      {st.company.company_name} ({st.company.demo_city})
                    </li>
                  ))}
                </ol>
              </div>

              {routeResult.alternatives && routeResult.alternatives.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-medium text-slate-600">Route Alternatives</p>
                  {routeResult.alternatives.map((alt, idx) => (
                    <button
                      key={alt.route_index}
                      type="button"
                      onClick={() => setSelectedAltIdx(idx)}
                      className={`w-full text-left p-2 rounded-lg border text-xs flex justify-between items-center cursor-pointer ${
                        idx === selectedAltIdx
                          ? 'bg-blue-50 border-blue-400 text-slate-900'
                          : 'bg-slate-50 border-slate-200 text-slate-600'
                      }`}
                    >
                      <span className="truncate font-medium">{alt.label}</span>
                      <span className="font-mono text-[11px] shrink-0 ml-2">
                        {(alt.distance_m / 1000).toFixed(1)} km · {Math.round(alt.duration_s / 60)} min
                      </span>
                    </button>
                  ))}
                </div>
              )}

              <button
                type="button"
                onClick={handleStartTrip}
                className="w-full py-2.5 rounded-lg bg-green-600 hover:bg-green-700 text-white text-xs font-semibold flex items-center justify-center gap-2 cursor-pointer"
              >
                <Play className="w-4 h-4" />
                Start Trip
              </button>
            </div>
          )}
        </div>

        {/* 70% Right Interactive Tamil Nadu Map */}
        <div className="lg:col-span-8">
          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            companies={mapCompanies}
            sourceCompany={originCompany}
            destCompany={destCompany}
            waypointCompanies={intermediateStops}
            primaryGeometry={activeGeometry}
            alternatives={routeResult?.alternatives || []}
            selectedAlternativeIdx={selectedAltIdx}
            onSelectAlternative={setSelectedAltIdx}
            heightClassName="h-[640px]"
          />
        </div>
      </div>

      {/* Live Agent Presence & Rapido Pickup Escalations */}
      <DispatcherPickupQueueCard />
    </div>
  );
};
