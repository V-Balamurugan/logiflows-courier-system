import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Bike,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Compass,
  CornerUpLeft,
  CornerUpRight,
  Flag,
  Fuel,
  LocateFixed,
  MapPin,
  Navigation,
  Play,
  Plus,
  Route,
  Search,
  Sparkles,
  Trash2,
  Truck,
} from 'lucide-react';
import {
  geographyApi,
  locationApi,
  routeApi,
  tnCompaniesApi,
  vehicleApi,
} from '../api';
import { useCompany } from '../contexts/CompanyContext';
import { TamilNaduMap } from '../components/TamilNaduMap';
import { DispatcherPickupQueueCard } from '../components/DispatcherPickupQueueCard';
import {
  GoogleDirectionsAlternative,
  GoogleDirectionsResponse,
  LogisticsCompany,
  RouteStep,
  Vehicle,
  VehicleType,
} from '../types';

export interface PlannerPoint {
  id: string;
  label: string;
  sublabel?: string;
  latitude: number;
  longitude: number;
  source: 'LOCALITY' | 'COMPANY' | 'GEOCODED' | 'MAP_PIN' | 'GPS';
  company?: LogisticsCompany;
}

const VEHICLE_MODES: Array<{
  value: VehicleType;
  label: string;
  shortLabel: string;
  icon: 'bike' | 'van' | 'truck';
}> = [
  { value: 'BIKE', label: 'Two-Wheeler', shortLabel: 'Bike', icon: 'bike' },
  { value: 'THREE_WHEELER', label: 'Three-Wheeler', shortLabel: '3W Auto', icon: 'bike' },
  { value: 'VAN', label: 'Delivery Van', shortLabel: 'Van', icon: 'van' },
  { value: 'MINI_TRUCK', label: 'Mini Truck', shortLabel: 'Mini Truck', icon: 'truck' },
  { value: 'HEAVY_TRUCK', label: 'Heavy Truck', shortLabel: 'Heavy', icon: 'truck' },
];

const formatStepDistance = (meters: number): string => {
  if (!Number.isFinite(meters) || meters <= 0) return '0 m';
  return meters >= 1000 ? `${(meters / 1000).toFixed(1)} km` : `${Math.round(meters)} m`;
};

const formatArrivalClock = (iso?: string): string | null => {
  if (!iso) return null;
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return null;
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

const StepManeuverIcon: React.FC<{ step: RouteStep }> = ({ step }) => {
  const mType = (step.maneuver_type || '').toLowerCase();
  const mod = (step.maneuver_modifier || '').toLowerCase();
  if (mType === 'arrive') return <Flag className="w-3.5 h-3.5 text-emerald-600 shrink-0" />;
  if (mType === 'depart') return <Navigation className="w-3.5 h-3.5 text-[#1558C9] shrink-0" />;
  if (mod.includes('left')) return <CornerUpLeft className="w-3.5 h-3.5 text-slate-700 shrink-0" />;
  if (mod.includes('right')) return <CornerUpRight className="w-3.5 h-3.5 text-slate-700 shrink-0" />;
  return <ArrowUp className="w-3.5 h-3.5 text-slate-600 shrink-0" />;
};

export const RoutePlannerPage: React.FC = () => {
  const { contextVersion, activeCompany } = useCompany();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [localities, setLocalities] = useState<
    Array<{ name: string; lat: number; lng: number; postcode: string }>
  >([]);
  const [companyVehicles, setCompanyVehicles] = useState<Vehicle[]>([]);
  const [selectedFleetVehicleId, setSelectedFleetVehicleId] = useState<string>('');

  const [originQuery, setOriginQuery] = useState('');
  const [originCompanies, setOriginCompanies] = useState<LogisticsCompany[]>([]);
  const [destQuery, setDestQuery] = useState('');
  const [destCompanies, setDestCompanies] = useState<LogisticsCompany[]>([]);
  const [stopQuery, setStopQuery] = useState('');
  const [stopCompanies, setStopCompanies] = useState<LogisticsCompany[]>([]);

  const [originPoint, setOriginPoint] = useState<PlannerPoint | null>(null);
  const [destPoint, setDestPoint] = useState<PlannerPoint | null>(null);
  const [intermediateStops, setIntermediateStops] = useState<PlannerPoint[]>([]);

  const [mapPickMode, setMapPickMode] = useState<'none' | 'origin' | 'dest' | 'stop'>('none');
  const [vehicleType, setVehicleType] = useState<VehicleType>('VAN');
  const [objective, setObjective] = useState<'FASTEST' | 'SHORTEST_DISTANCE'>('FASTEST');
  const [optimizeWaypoints, setOptimizeWaypoints] = useState(true);

  const [directions, setDirections] = useState<GoogleDirectionsResponse | null>(null);
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);
  const [stepsExpanded, setStepsExpanded] = useState(true);
  const [focusStepCoord, setFocusStepCoord] = useState<[number, number] | null>(null);

  const [optimizing, setOptimizing] = useState(false);
  const [geocodingField, setGeocodingField] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    try {
      geographyApi
        ?.getRegionalBoundary?.(true)
        ?.then((b) => setBoundaryGeoJson(b))
        .catch(() => {
          geographyApi?.getTamilNaduBoundary?.()?.then((b) => setBoundaryGeoJson(b)).catch(() => {});
        });
    } catch {
      try {
        geographyApi?.getTamilNaduBoundary?.()?.then((b) => setBoundaryGeoJson(b)).catch(() => {});
      } catch {
        // Ignore partial mock in unit tests
      }
    }
    try {
      locationApi
        ?.listLocalities?.('VIRUDHUNAGAR')
        ?.then((res) => setLocalities(res.localities || []))
        .catch(() => {});
    } catch {
      // Ignore partial mock when locationApi is omitted in unrelated test suites
    }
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
      tnCompaniesApi
        .getByCin(oCin)
        .then((c) =>
          setOriginPoint({
            id: `company-${c.id}`,
            label: c.company_name,
            sublabel: `${c.demo_city} · ${c.gps_label}`,
            latitude: c.effective_latitude,
            longitude: c.effective_longitude,
            source: 'COMPANY',
            company: c,
          }),
        )
        .catch(() => {});
    }
    if (dCin) {
      tnCompaniesApi
        .getByCin(dCin)
        .then((c) =>
          setDestPoint({
            id: `company-${c.id}`,
            label: c.company_name,
            sublabel: `${c.demo_city} · ${c.gps_label}`,
            latitude: c.effective_latitude,
            longitude: c.effective_longitude,
            source: 'COMPANY',
            company: c,
          }),
        )
        .catch(() => {});
    }
    if (sCins) {
      const list = sCins.split(',').filter(Boolean);
      Promise.all(list.map((cin) => tnCompaniesApi.getByCin(cin).catch(() => null))).then((res) => {
        setIntermediateStops(
          res
            .filter((c): c is LogisticsCompany => c !== null)
            .map((c) => ({
              id: `company-${c.id}`,
              label: c.company_name,
              sublabel: c.demo_city,
              latitude: c.effective_latitude,
              longitude: c.effective_longitude,
              source: 'COMPANY',
              company: c,
            })),
        );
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
          page_size: 6,
        });
        setter(resp.items);
      } catch {
        setter([]);
      }
    },
    [],
  );

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(originQuery, setOriginCompanies), 220);
    return () => clearTimeout(t);
  }, [originQuery, searchCompanies]);

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(destQuery, setDestCompanies), 220);
    return () => clearTimeout(t);
  }, [destQuery, searchCompanies]);

  useEffect(() => {
    const t = setTimeout(() => searchCompanies(stopQuery, setStopCompanies), 220);
    return () => clearTimeout(t);
  }, [stopQuery, searchCompanies]);

  const filterLocalities = useCallback(
    (query: string) => {
      const clean = query.trim().toLowerCase();
      if (!clean) return [];
      return localities
        .filter(
          (l) =>
            l.name.toLowerCase().includes(clean) ||
            (l.postcode && l.postcode.toLowerCase().includes(clean)),
        )
        .slice(0, 5);
    },
    [localities],
  );

  const originLocalityMatches = useMemo(
    () => filterLocalities(originQuery),
    [filterLocalities, originQuery],
  );
  const destLocalityMatches = useMemo(
    () => filterLocalities(destQuery),
    [filterLocalities, destQuery],
  );
  const stopLocalityMatches = useMemo(
    () => filterLocalities(stopQuery),
    [filterLocalities, stopQuery],
  );

  const handleGeocodeLookup = async (
    target: 'origin' | 'dest' | 'stop',
    rawAddress: string,
  ) => {
    if (rawAddress.trim().length < 2) return;
    setGeocodingField(target);
    setErrorMsg(null);
    try {
      const res = await locationApi.geocode({
        address: rawAddress.trim(),
        district: 'VIRUDHUNAGAR',
      });
      const point: PlannerPoint = {
        id: `geo-${Date.now()}-${target}`,
        label: res.resolved_locality || res.normalized_address || rawAddress.trim(),
        sublabel: `${res.district || 'Virudhunagar'}${res.postcode ? ` · PIN ${res.postcode}` : ''} (${res.source || 'Geocoded'})`,
        latitude: Number(res.latitude),
        longitude: Number(res.longitude),
        source: 'GEOCODED',
      };
      if (target === 'origin') {
        setOriginPoint(point);
        setOriginQuery('');
        setOriginCompanies([]);
      } else if (target === 'dest') {
        setDestPoint(point);
        setDestQuery('');
        setDestCompanies([]);
      } else {
        setIntermediateStops((prev) => [...prev, point]);
        setStopQuery('');
        setStopCompanies([]);
      }
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || `Could not geocode "${rawAddress}". Try picking a town or clicking the map.`);
    } finally {
      setGeocodingField(null);
    }
  };

  const handleUseCurrentLocation = () => {
    if (!('geolocation' in navigator)) {
      setErrorMsg('Geolocation unavailable in this browser.');
      return;
    }
    setErrorMsg(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        try {
          const rev = await locationApi.reverseGeocode(lat, lng);
          setOriginPoint({
            id: `gps-${Date.now()}`,
            label: rev.locality || 'My Current Location',
            sublabel: `${rev.district || 'Virudhunagar'} · ${lat.toFixed(4)}, ${lng.toFixed(4)}`,
            latitude: lat,
            longitude: lng,
            source: 'GPS',
          });
        } catch {
          setOriginPoint({
            id: `gps-${Date.now()}`,
            label: 'My Current Location',
            sublabel: `${lat.toFixed(4)}, ${lng.toFixed(4)}`,
            latitude: lat,
            longitude: lng,
            source: 'GPS',
          });
        }
        setOriginQuery('');
        setOriginCompanies([]);
      },
      (err) => setErrorMsg(`Location error: ${err.message}`),
    );
  };

  const handleMapClickCoords = async (lat: number, lng: number) => {
    if (mapPickMode === 'none') return;
    let label = `Map Pin (${lat.toFixed(4)}, ${lng.toFixed(4)})`;
    let sublabel = 'Custom map pin';
    try {
      const rev = await locationApi.reverseGeocode(lat, lng);
      label = rev.locality || rev.formatted_address || label;
      sublabel = `${rev.district || 'Virudhunagar'}${rev.postcode ? ` · PIN ${rev.postcode}` : ''}`;
    } catch {
      // keep raw coordinates label cleanly
    }
    const point: PlannerPoint = {
      id: `pin-${Date.now()}`,
      label,
      sublabel,
      latitude: Number(lat.toFixed(6)),
      longitude: Number(lng.toFixed(6)),
      source: 'MAP_PIN',
    };
    if (mapPickMode === 'origin') {
      setOriginPoint(point);
      setOriginQuery('');
    } else if (mapPickMode === 'dest') {
      setDestPoint(point);
      setDestQuery('');
    } else {
      setIntermediateStops((prev) => [...prev, point]);
    }
    setMapPickMode('none');
  };

  const handleDragOriginPin = async (lat: number, lng: number) => {
    setOriginPoint((prev) =>
      prev
        ? {
            ...prev,
            latitude: Number(lat.toFixed(6)),
            longitude: Number(lng.toFixed(6)),
            sublabel: `${lat.toFixed(4)}, ${lng.toFixed(4)} (Adjusted)`,
            source: 'MAP_PIN',
          }
        : prev,
    );
  };

  const handleDragDestPin = async (lat: number, lng: number) => {
    setDestPoint((prev) =>
      prev
        ? {
            ...prev,
            latitude: Number(lat.toFixed(6)),
            longitude: Number(lng.toFixed(6)),
            sublabel: `${lat.toFixed(4)}, ${lng.toFixed(4)} (Adjusted)`,
            source: 'MAP_PIN',
          }
        : prev,
    );
  };

  const handleSwapEndpoints = () => {
    setOriginPoint(destPoint);
    setDestPoint(originPoint);
    setDirections(null);
    setFocusStepCoord(null);
  };

  const handleAddStopPoint = (point: PlannerPoint) => {
    if (
      point.id === originPoint?.id ||
      point.id === destPoint?.id ||
      intermediateStops.some((s) => s.id === point.id)
    ) {
      return;
    }
    setIntermediateStops((prev) => [...prev, point]);
    setStopQuery('');
    setStopCompanies([]);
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
    if (!originPoint || !destPoint) {
      setErrorMsg('Select both an Origin and a Destination (town, company, address, or map pin).');
      return;
    }
    setErrorMsg(null);
    setOptimizing(true);
    setFocusStepCoord(null);
    try {
      const res = await routeApi.getGoogleDirections({
        origin: {
          latitude: originPoint.latitude,
          longitude: originPoint.longitude,
          label: originPoint.label,
          address: originPoint.sublabel,
        },
        destination: {
          latitude: destPoint.latitude,
          longitude: destPoint.longitude,
          label: destPoint.label,
          address: destPoint.sublabel,
        },
        waypoints: intermediateStops.map((s) => ({
          latitude: s.latitude,
          longitude: s.longitude,
          label: s.label,
          address: s.sublabel,
        })),
        vehicle_type: vehicleType,
        objective,
        optimize_waypoints: optimizeWaypoints,
        provider: 'auto',
        max_alternatives: 3,
      });
      setDirections(res);
      setSelectedAltIdx(0);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Unable to compute optimized road directions.');
    } finally {
      setOptimizing(false);
    }
  };

  const handleStartTrip = () => {
    if (originPoint?.company && destPoint?.company) {
      const params = new URLSearchParams({
        originId: String(originPoint.company.id),
        destId: String(destPoint.company.id),
        vehicle: vehicleType,
      });
      const companyStopIds = intermediateStops
        .map((s) => s.company?.id)
        .filter((id): id is number => Boolean(id));
      if (companyStopIds.length > 0) {
        params.set('stopIds', companyStopIds.join(','));
      }
      navigate(`/live-tracking?${params.toString()}`);
      return;
    }
    navigate('/live-tracking');
  };

  const mapCompanies = useMemo(() => {
    const list: LogisticsCompany[] = [];
    if (originPoint?.company) list.push(originPoint.company);
    intermediateStops.forEach((s) => {
      if (s.company) list.push(s.company);
    });
    if (destPoint?.company) list.push(destPoint.company);
    return list;
  }, [originPoint, destPoint, intermediateStops]);

  const activeAlt: GoogleDirectionsAlternative | null =
    directions?.alternatives && directions.alternatives.length > 0
      ? directions.alternatives[selectedAltIdx] || directions.alternatives[0]
      : null;

  const activeGeometry = activeAlt?.geometry && activeAlt.geometry.length >= 2 ? activeAlt.geometry : [];

  const mapAlternatives = useMemo(
    () =>
      (directions?.alternatives || []).map((a) => ({
        route_index: a.route_index,
        distance_m: a.distance_km * 1000,
        duration_s: a.duration_min * 60,
        geometry: a.geometry,
        road_names: a.road_names,
        steps: a.steps,
        label: a.label,
      })),
    [directions?.alternatives],
  );

  const stopPinsForMap = useMemo(() => {
    if (directions?.ordered_stops?.length) {
      return directions.ordered_stops
        .filter((s) => s.role === 'STOP')
        .map((s, i) => ({
          sequence: i + 1,
          label: s.label,
          latitude: s.latitude,
          longitude: s.longitude,
        }));
    }
    return intermediateStops.map((s, i) => ({
      sequence: i + 1,
      label: s.label,
      latitude: s.latitude,
      longitude: s.longitude,
    }));
  }, [directions?.ordered_stops, intermediateStops]);

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div
          role="alert"
          className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center justify-between"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="underline font-semibold cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {mapPickMode !== 'none' && (
        <div className="p-2.5 rounded-xl bg-[#030407] text-white text-xs flex items-center justify-between border border-[#1558C9]/40">
          <span className="flex items-center gap-2">
            <MapPin className="w-4 h-4 text-[#D4FF24]" />
            Click anywhere inside Virudhunagar / Tamil Nadu on the map to set{' '}
            <strong className="text-[#D4FF24] uppercase">{mapPickMode}</strong>.
          </span>
          <button
            type="button"
            onClick={() => setMapPickMode('none')}
            className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px] font-semibold cursor-pointer"
          >
            Cancel
          </button>
        </div>
      )}

      {/* Google Maps-style Split Workspace: Left Directions/Optimizer Card + Right Full Map */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-5 xl:col-span-4 space-y-3 bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
          {/* Header + Clear */}
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-base font-bold text-[#030407] flex items-center gap-2">
                <Route className="w-4 h-4 text-[#1558C9]" />
                Route Planner
              </h1>
              <p className="text-[11px] text-slate-500 truncate max-w-[230px]">
                {activeCompany?.name || 'Virudhunagar Multi-Stop Road Optimizer'}
              </p>
            </div>
            {(originPoint || destPoint || intermediateStops.length > 0) && (
              <button
                type="button"
                onClick={() => {
                  setOriginPoint(null);
                  setDestPoint(null);
                  setIntermediateStops([]);
                  setDirections(null);
                  setFocusStepCoord(null);
                }}
                className="text-xs text-slate-500 hover:text-red-600 cursor-pointer font-medium"
              >
                Clear All
              </button>
            )}
          </div>

          {/* Transport Mode Strip (Google Maps-style mode selector) */}
          <div className="grid grid-cols-5 gap-1 p-1 rounded-xl bg-slate-100 border border-slate-200">
            {VEHICLE_MODES.map((m) => {
              const active = vehicleType === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => setVehicleType(m.value)}
                  title={m.label}
                  className={`flex flex-col items-center justify-center py-1.5 px-1 rounded-lg text-[10px] font-semibold transition-colors cursor-pointer ${
                    active
                      ? 'bg-[#030407] text-[#D4FF24] shadow-xs'
                      : 'text-slate-600 hover:bg-white'
                  }`}
                >
                  {m.icon === 'bike' ? (
                    <Bike className="w-3.5 h-3.5 mb-0.5" />
                  ) : m.icon === 'van' ? (
                    <Navigation className="w-3.5 h-3.5 mb-0.5" />
                  ) : (
                    <Truck className="w-3.5 h-3.5 mb-0.5" />
                  )}
                  <span className="truncate max-w-full">{m.shortLabel}</span>
                </button>
              );
            })}
          </div>

          {/* Origin + Swap + Destination Card */}
          <div className="space-y-2.5">
            {/* Origin */}
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <label className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-600 inline-block" />
                  Origin
                </label>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setMapPickMode(mapPickMode === 'origin' ? 'none' : 'origin')}
                    className={`inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer ${
                      mapPickMode === 'origin' ? 'text-[#1558C9] underline' : 'text-slate-600 hover:text-[#1558C9]'
                    }`}
                  >
                    <MapPin className="w-3 h-3" />
                    Pick on Map
                  </button>
                  <button
                    type="button"
                    onClick={handleUseCurrentLocation}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#1558C9] hover:underline cursor-pointer"
                  >
                    <LocateFixed className="w-3 h-3" />
                    Use Current Location
                  </button>
                </div>
              </div>

              {originPoint ? (
                <div className="p-2.5 rounded-xl bg-emerald-50/70 border border-emerald-200 flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-900 truncate">{originPoint.label}</p>
                    <p className="text-[10px] text-slate-600 font-mono truncate">
                      {originPoint.sublabel || `${originPoint.latitude}, ${originPoint.longitude}`}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setOriginPoint(null)}
                    className="text-red-600 text-xs font-semibold cursor-pointer shrink-0"
                  >
                    Change
                  </button>
                </div>
              ) : (
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    aria-label="Search origin town, address, PIN, or company"
                    value={originQuery}
                    onChange={(e) => setOriginQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && originQuery.trim().length >= 2) {
                        e.preventDefault();
                        void handleGeocodeLookup('origin', originQuery);
                      }
                    }}
                    placeholder="Choose starting town, address, PIN, or company"
                    className="w-full pl-8 pr-16 py-2 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-[#1558C9]"
                  />
                  {originQuery.trim().length >= 2 && (
                    <button
                      type="button"
                      onClick={() => void handleGeocodeLookup('origin', originQuery)}
                      disabled={geocodingField === 'origin'}
                      className="absolute right-1.5 top-1.5 px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700 cursor-pointer"
                    >
                      {geocodingField === 'origin' ? '…' : 'Pin'}
                    </button>
                  )}
                  {(originLocalityMatches.length > 0 || originCompanies.length > 0) && (
                    <div className="mt-1 border border-slate-200 rounded-xl bg-white divide-y divide-slate-100 max-h-44 overflow-y-auto shadow-lg z-20 relative">
                      {originLocalityMatches.map((loc) => (
                        <button
                          key={`o-loc-${loc.name}-${loc.postcode}`}
                          type="button"
                          onClick={() => {
                            setOriginPoint({
                              id: `loc-${loc.name}`,
                              label: loc.name,
                              sublabel: `Virudhunagar · PIN ${loc.postcode}`,
                              latitude: loc.lat,
                              longitude: loc.lng,
                              source: 'LOCALITY',
                            });
                            setOriginQuery('');
                            setOriginCompanies([]);
                          }}
                          className="w-full text-left px-3 py-2 text-xs hover:bg-emerald-50/50 cursor-pointer flex items-center justify-between gap-2"
                        >
                          <div>
                            <p className="font-semibold text-slate-900">{loc.name}</p>
                            <p className="text-[10px] text-slate-500">Town / Locality · PIN {loc.postcode}</p>
                          </div>
                          <span className="text-[10px] font-mono text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded">
                            Locality
                          </span>
                        </button>
                      ))}
                      {originCompanies.map((c) => (
                        <button
                          key={`o-co-${c.id}`}
                          type="button"
                          onClick={() => {
                            setOriginPoint({
                              id: `company-${c.id}`,
                              label: c.company_name,
                              sublabel: `${c.demo_city} · ${c.gps_label}`,
                              latitude: c.effective_latitude,
                              longitude: c.effective_longitude,
                              source: 'COMPANY',
                              company: c,
                            });
                            setOriginQuery('');
                            setOriginCompanies([]);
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

            {/* Swap Origin/Dest Bar */}
            <div className="flex items-center justify-between px-1">
              <span className="text-[10px] uppercase tracking-wide text-slate-400 font-mono">
                {intermediateStops.length} Stop{intermediateStops.length === 1 ? '' : 's'}
              </span>
              <button
                type="button"
                onClick={handleSwapEndpoints}
                title="Swap Origin & Destination"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border border-slate-200 bg-slate-50 hover:bg-slate-100 text-[11px] font-semibold text-slate-700 cursor-pointer"
              >
                <ArrowUpDown className="w-3 h-3" />
                Swap A ↔ B
              </button>
            </div>

            {/* Intermediate Stops */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold text-slate-700">
                  Intermediate Stops ({intermediateStops.length})
                </label>
                <button
                  type="button"
                  onClick={() => setMapPickMode(mapPickMode === 'stop' ? 'none' : 'stop')}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-[#1558C9] cursor-pointer"
                >
                  <Plus className="w-3 h-3" />
                  Add Stop on Map
                </button>
              </div>
              {intermediateStops.map((stop, idx) => (
                <div
                  key={stop.id}
                  className="flex items-center justify-between gap-2 p-2 rounded-xl border border-slate-200 bg-slate-50 text-xs"
                >
                  <span className="truncate font-medium text-slate-800">
                    {idx + 1}. {stop.label}
                  </span>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => moveStop(idx, -1)}
                      aria-label="Move stop up"
                      className="p-1 hover:bg-white rounded cursor-pointer"
                    >
                      <ArrowUp className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveStop(idx, 1)}
                      aria-label="Move stop down"
                      className="p-1 hover:bg-white rounded cursor-pointer"
                    >
                      <ArrowDown className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setIntermediateStops((prev) => prev.filter((item) => item.id !== stop.id))
                      }
                      aria-label="Remove stop"
                      className="p-1 text-red-600 hover:bg-white rounded cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ))}
              <div className="relative">
                <Plus className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2" />
                <input
                  type="text"
                  aria-label="Add stop town, address, or company"
                  value={stopQuery}
                  onChange={(e) => setStopQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && stopQuery.trim().length >= 2) {
                      e.preventDefault();
                      void handleGeocodeLookup('stop', stopQuery);
                    }
                  }}
                  placeholder="Add stop (Sivakasi, Sattur, address, company…)"
                  className="w-full pl-8 pr-14 py-1.5 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-[#1558C9]"
                />
                {stopQuery.trim().length >= 2 && (
                  <button
                    type="button"
                    onClick={() => void handleGeocodeLookup('stop', stopQuery)}
                    disabled={geocodingField === 'stop'}
                    className="absolute right-1.5 top-1 px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700 cursor-pointer"
                  >
                    +Pin
                  </button>
                )}
                {(stopLocalityMatches.length > 0 || stopCompanies.length > 0) && (
                  <div className="mt-1 border border-slate-200 rounded-xl bg-white divide-y divide-slate-100 max-h-36 overflow-y-auto shadow-lg z-20 relative">
                    {stopLocalityMatches.map((loc) => (
                      <button
                        key={`s-loc-${loc.name}-${loc.postcode}`}
                        type="button"
                        onClick={() =>
                          handleAddStopPoint({
                            id: `loc-${loc.name}`,
                            label: loc.name,
                            sublabel: `Virudhunagar · PIN ${loc.postcode}`,
                            latitude: loc.lat,
                            longitude: loc.lng,
                            source: 'LOCALITY',
                          })
                        }
                        className="w-full text-left px-3 py-2 text-xs hover:bg-blue-50/40 cursor-pointer flex items-center justify-between"
                      >
                        <span className="font-medium text-slate-900">{loc.name}</span>
                        <span className="text-[10px] font-mono text-slate-500">PIN {loc.postcode}</span>
                      </button>
                    ))}
                    {stopCompanies.map((c) => (
                      <button
                        key={`s-co-${c.id}`}
                        type="button"
                        onClick={() =>
                          handleAddStopPoint({
                            id: `company-${c.id}`,
                            label: c.company_name,
                            sublabel: c.demo_city,
                            latitude: c.effective_latitude,
                            longitude: c.effective_longitude,
                            source: 'COMPANY',
                            company: c,
                          })
                        }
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

            {/* Destination */}
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold text-slate-700 flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-[#1558C9] inline-block" />
                  Destination
                </label>
                <button
                  type="button"
                  onClick={() => setMapPickMode(mapPickMode === 'dest' ? 'none' : 'dest')}
                  className={`inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer ${
                    mapPickMode === 'dest' ? 'text-[#1558C9] underline' : 'text-slate-600 hover:text-[#1558C9]'
                  }`}
                >
                  <MapPin className="w-3 h-3" />
                  Pick on Map
                </button>
              </div>
              {destPoint ? (
                <div className="p-2.5 rounded-xl bg-blue-50/70 border border-blue-200 flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-900 truncate">{destPoint.label}</p>
                    <p className="text-[10px] text-slate-600 font-mono truncate">
                      {destPoint.sublabel || `${destPoint.latitude}, ${destPoint.longitude}`}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setDestPoint(null)}
                    className="text-red-600 text-xs font-semibold cursor-pointer shrink-0"
                  >
                    Change
                  </button>
                </div>
              ) : (
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    aria-label="Search destination town, address, PIN, or company"
                    value={destQuery}
                    onChange={(e) => setDestQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && destQuery.trim().length >= 2) {
                        e.preventDefault();
                        void handleGeocodeLookup('dest', destQuery);
                      }
                    }}
                    placeholder="Choose destination town, address, PIN, or company"
                    className="w-full pl-8 pr-16 py-2 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-[#1558C9]"
                  />
                  {destQuery.trim().length >= 2 && (
                    <button
                      type="button"
                      onClick={() => void handleGeocodeLookup('dest', destQuery)}
                      disabled={geocodingField === 'dest'}
                      className="absolute right-1.5 top-1.5 px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700 cursor-pointer"
                    >
                      {geocodingField === 'dest' ? '…' : 'Pin'}
                    </button>
                  )}
                  {(destLocalityMatches.length > 0 || destCompanies.length > 0) && (
                    <div className="mt-1 border border-slate-200 rounded-xl bg-white divide-y divide-slate-100 max-h-44 overflow-y-auto shadow-lg z-20 relative">
                      {destLocalityMatches.map((loc) => (
                        <button
                          key={`d-loc-${loc.name}-${loc.postcode}`}
                          type="button"
                          onClick={() => {
                            setDestPoint({
                              id: `loc-${loc.name}`,
                              label: loc.name,
                              sublabel: `Virudhunagar · PIN ${loc.postcode}`,
                              latitude: loc.lat,
                              longitude: loc.lng,
                              source: 'LOCALITY',
                            });
                            setDestQuery('');
                            setDestCompanies([]);
                          }}
                          className="w-full text-left px-3 py-2 text-xs hover:bg-blue-50/50 cursor-pointer flex items-center justify-between gap-2"
                        >
                          <div>
                            <p className="font-semibold text-slate-900">{loc.name}</p>
                            <p className="text-[10px] text-slate-500">Town / Locality · PIN {loc.postcode}</p>
                          </div>
                          <span className="text-[10px] font-mono text-[#1558C9] bg-blue-50 px-1.5 py-0.5 rounded">
                            Locality
                          </span>
                        </button>
                      ))}
                      {destCompanies.map((c) => (
                        <button
                          key={`d-co-${c.id}`}
                          type="button"
                          onClick={() => {
                            setDestPoint({
                              id: `company-${c.id}`,
                              label: c.company_name,
                              sublabel: `${c.demo_city} · ${c.gps_label}`,
                              latitude: c.effective_latitude,
                              longitude: c.effective_longitude,
                              source: 'COMPANY',
                              company: c,
                            });
                            setDestQuery('');
                            setDestCompanies([]);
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
          </div>

          {/* Optional Company Fleet Unit + Objective */}
          <div className="grid grid-cols-2 gap-2 text-xs pt-1">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Route Priority</label>
              <select
                aria-label="Route objective"
                value={objective}
                onChange={(e) => setObjective(e.target.value as 'FASTEST' | 'SHORTEST_DISTANCE')}
                className="w-full px-2.5 py-2 rounded-xl border border-slate-200 bg-white"
              >
                <option value="FASTEST">Fastest Time</option>
                <option value="SHORTEST_DISTANCE">Shortest Distance</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">
                {companyVehicles.length > 0 ? 'Fleet Unit (Opt.)' : 'Stop Ordering'}
              </label>
              {companyVehicles.length > 0 ? (
                <select
                  aria-label="Company fleet unit"
                  value={selectedFleetVehicleId}
                  onChange={(e) => {
                    const id = e.target.value;
                    setSelectedFleetVehicleId(id);
                    const found = companyVehicles.find((v) => String(v.id) === id);
                    if (found) setVehicleType(found.vehicle_type);
                  }}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-200 bg-white"
                >
                  <option value="">Any Vehicle</option>
                  {companyVehicles.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.vehicle_number} ({v.vehicle_type})
                    </option>
                  ))}
                </select>
              ) : (
                <button
                  type="button"
                  onClick={() => setOptimizeWaypoints((v) => !v)}
                  className={`w-full px-2.5 py-2 rounded-xl border text-left font-medium cursor-pointer ${
                    optimizeWaypoints
                      ? 'border-[#1558C9] bg-blue-50 text-[#1558C9]'
                      : 'border-slate-200 bg-white text-slate-600'
                  }`}
                >
                  {optimizeWaypoints ? 'Auto-Optimize Stops' : 'Manual Stop Order'}
                </button>
              )}
            </div>
          </div>

          {companyVehicles.length > 0 && intermediateStops.length > 1 && (
            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={optimizeWaypoints}
                onChange={(e) => setOptimizeWaypoints(e.target.checked)}
                className="rounded border-slate-300 text-[#1558C9]"
              />
              Auto-reorder intermediate stops for shortest route (TSP 2-opt)
            </label>
          )}

          <button
            type="button"
            onClick={handleOptimizeRoute}
            disabled={optimizing}
            className="w-full py-2.5 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-bold flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60 shadow-sm"
          >
            <Compass className="w-4 h-4" />
            {optimizing ? 'Optimizing Route…' : 'Optimize Route & Directions'}
          </button>

          {optimizing && (
            <div
              className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden"
              role="progressbar"
              aria-label="Calculating route"
            >
              <div className="h-full w-2/3 bg-[#1558C9] rounded-full lf-skeleton" />
            </div>
          )}

          {/* Google Maps Route Results Panel */}
          {directions && activeAlt && (
            <div
              className="pt-3 border-t border-slate-200 space-y-3"
              data-testid="planner-route-comparison"
            >
              {/* Primary Hero Summary */}
              <div className="p-3 rounded-xl bg-[#030407] text-white space-y-2">
                <div className="flex items-baseline justify-between gap-2">
                  <div className="flex items-baseline gap-2">
                    <span className="text-xl font-extrabold text-[#D4FF24]">
                      {Math.round(activeAlt.duration_min)} min
                    </span>
                    <span className="text-xs text-slate-300 font-mono">
                      ({activeAlt.distance_km.toFixed(1)} km)
                    </span>
                  </div>
                  {formatArrivalClock(activeAlt.eta_arrival_iso) && (
                    <span className="text-[11px] font-mono text-emerald-300 flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      Arrive ~{formatArrivalClock(activeAlt.eta_arrival_iso)}
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-300">
                  <span className="inline-flex items-center gap-1">
                    <Fuel className="w-3 h-3 text-[#D4FF24]" />
                    ~{activeAlt.estimated_fuel_liters} L (₹{activeAlt.estimated_fuel_cost_inr})
                  </span>
                  <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white/10">
                    {directions.provider_used === 'OSRM_ROAD_NETWORK' ? 'OSRM Live Road Graph' : directions.provider_used}
                  </span>
                </div>

                <p className="text-[10px] text-slate-400">
                  Static posted road speeds used · Live traffic feed unavailable
                </p>
              </div>

              {/* Multi-Stop TSP Optimization Savings */}
              {directions.comparison && intermediateStops.length > 0 && (
                <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs space-y-1">
                  <div className="flex items-center justify-between font-semibold text-emerald-800">
                    <span className="flex items-center gap-1">
                      <Sparkles className="w-3.5 h-3.5" />
                      Multi-Stop Optimization
                    </span>
                    <span>
                      Saved {directions.comparison.distance_saved_km} km ·{' '}
                      {directions.comparison.time_saved_min} min
                    </span>
                  </div>
                  <p className="text-[11px] text-emerald-700 font-mono">
                    {directions.comparison.original_distance_km} km →{' '}
                    {directions.comparison.optimized_distance_km} km · Est. ₹
                    {directions.comparison.cost_saved_inr} saved
                  </p>
                </div>
              )}

              {/* Clickable Route Alternatives */}
              {directions.alternatives.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-semibold text-slate-600 uppercase tracking-wide">
                    Suggested Routes ({directions.alternatives.length})
                  </p>
                  {directions.alternatives.map((alt, idx) => {
                    const isSelected = idx === selectedAltIdx;
                    return (
                      <button
                        key={alt.alternative_id}
                        type="button"
                        onClick={() => {
                          setSelectedAltIdx(idx);
                          setFocusStepCoord(null);
                        }}
                        className={`w-full text-left p-2.5 rounded-xl border text-xs transition-colors cursor-pointer ${
                          isSelected
                            ? 'bg-blue-50/90 border-[#1558C9] text-slate-900 shadow-xs'
                            : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-white'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold truncate flex items-center gap-1.5">
                            {isSelected && <CheckCircle2 className="w-3.5 h-3.5 text-[#1558C9] shrink-0" />}
                            {alt.label}
                          </span>
                          <span className="font-mono text-[11px] font-bold shrink-0">
                            {Math.round(alt.duration_min)} min · {alt.distance_km.toFixed(1)} km
                          </span>
                        </div>
                        <div className="flex items-center justify-between text-[10px] text-slate-500 mt-1">
                          <span className="truncate">
                            {alt.road_names?.slice(0, 3).join(' · ') || 'Regional Corridor'}
                          </span>
                          {alt.delta_badge && (
                            <span className="font-mono px-1.5 py-0.5 rounded bg-white border border-slate-200 shrink-0">
                              {alt.delta_badge}
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}

              {/* Ordered Stop Schedule */}
              <div className="space-y-1">
                <p className="text-[11px] font-semibold text-slate-600 uppercase tracking-wide">
                  Stop Schedule ({directions.ordered_stops.length})
                </p>
                <ol className="text-xs text-slate-700 space-y-1">
                  {directions.ordered_stops.map((st) => (
                    <li
                      key={`${st.sequence}-${st.label}`}
                      className="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg bg-slate-50 border border-slate-100"
                    >
                      <span className="truncate">
                        <strong className="font-mono mr-1">
                          {st.role === 'ORIGIN' ? 'A' : st.role === 'DESTINATION' ? 'B' : st.sequence - 1}.
                        </strong>
                        {st.label}
                      </span>
                      <span className="text-[10px] font-mono text-slate-500 shrink-0">
                        {st.cumulative_eta_min > 0 ? `+${Math.round(st.cumulative_eta_min)}m` : 'Start'}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>

              {/* Turn-by-Turn Step Instructions (Click to Focus on Map) */}
              {activeAlt.steps && activeAlt.steps.length > 0 && (
                <div className="border border-slate-200 rounded-xl overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setStepsExpanded((v) => !v)}
                    className="w-full px-3 py-2 bg-slate-50 hover:bg-slate-100 flex items-center justify-between text-xs font-semibold text-slate-800 cursor-pointer"
                  >
                    <span>Turn-by-Turn Directions ({activeAlt.steps.length} steps)</span>
                    {stepsExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  </button>
                  {stepsExpanded && (
                    <div className="max-h-56 overflow-y-auto divide-y divide-slate-100 bg-white">
                      {activeAlt.steps.map((step, sIdx) => {
                        const coord =
                          Array.isArray(step.location) && step.location.length >= 2
                            ? ([step.location[0], step.location[1]] as [number, number])
                            : null;
                        const isFocused =
                          focusStepCoord &&
                          coord &&
                          focusStepCoord[0] === coord[0] &&
                          focusStepCoord[1] === coord[1];
                        return (
                          <button
                            key={sIdx}
                            type="button"
                            disabled={!coord}
                            onClick={() => coord && setFocusStepCoord(coord)}
                            className={`w-full text-left px-3 py-2 text-xs flex items-start justify-between gap-2 transition-colors ${
                              coord ? 'cursor-pointer hover:bg-blue-50/50' : 'cursor-default'
                            } ${isFocused ? 'bg-blue-50' : ''}`}
                          >
                            <div className="flex items-start gap-2 min-w-0">
                              <span className="mt-0.5">
                                <StepManeuverIcon step={step} />
                              </span>
                              <div className="min-w-0">
                                <p className="font-medium text-slate-800 leading-snug">
                                  {step.instruction}
                                </p>
                                {step.road_name && (
                                  <p className="text-[10px] text-slate-500 truncate">{step.road_name}</p>
                                )}
                              </div>
                            </div>
                            <span className="text-[10px] font-mono text-slate-500 shrink-0 mt-0.5">
                              {formatStepDistance(step.distance_m)}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              <button
                type="button"
                onClick={handleStartTrip}
                className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold flex items-center justify-center gap-2 cursor-pointer"
              >
                <Play className="w-4 h-4" />
                Start Live Navigation / Trip
              </button>
            </div>
          )}
        </div>

        {/* Right Interactive Tamil Nadu / Virudhunagar Google Maps Canvas */}
        <div className="lg:col-span-7 xl:col-span-8">
          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            companies={mapCompanies}
            sourceCompany={originPoint?.company || null}
            destCompany={destPoint?.company || null}
            waypointCompanies={intermediateStops
              .map((s) => s.company)
              .filter((c): c is LogisticsCompany => Boolean(c))}
            pickupPin={
              originPoint
                ? {
                    latitude: originPoint.latitude,
                    longitude: originPoint.longitude,
                    label: `Origin: ${originPoint.label} (Drag to adjust)`,
                  }
                : null
            }
            dropPin={
              destPoint
                ? {
                    latitude: destPoint.latitude,
                    longitude: destPoint.longitude,
                    label: `Destination: ${destPoint.label} (Drag to adjust)`,
                  }
                : null
            }
            stopPins={stopPinsForMap}
            focusPoint={focusStepCoord}
            pinPickingMode={mapPickMode !== 'none'}
            onMapClickCoords={handleMapClickCoords}
            onDragPickupPin={handleDragOriginPin}
            onDragDropPin={handleDragDestPin}
            primaryGeometry={activeGeometry}
            alternatives={mapAlternatives}
            selectedAlternativeIdx={selectedAltIdx}
            onSelectAlternative={(idx) => {
              setSelectedAltIdx(idx);
              setFocusStepCoord(null);
            }}
            heightClassName="h-[700px]"
          />
        </div>
      </div>

      {/* Live Agent Presence & Rapido Pickup Escalations */}
      <DispatcherPickupQueueCard />
    </div>
  );
};
