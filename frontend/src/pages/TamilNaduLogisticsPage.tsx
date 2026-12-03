import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Building2,
  CheckCircle2,
  Clock,
  Compass,
  Crosshair,
  History,
  IndianRupee,
  Lock,
  MapPin,
  Navigation,
  Pause,
  Play,
  Plus,
  Radio,
  RefreshCw,
  RotateCcw,
  Route,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Truck,
  Unlock,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { geographyApi, routeApi, tnCompaniesApi } from '../api';
import { ActiveVehiclePosition, TamilNaduMap } from '../components/TamilNaduMap';
import { useAuth } from '../contexts/AuthContext';
import {
  CompanyRouteResponse,
  DeliveryRoute,
  LogisticsCompany,
  NearestCompaniesResponse,
  PaginatedCompaniesResponse,
  RouteHistoryDetailResponse,
  RouteStep,
  SimulateDispatchResponse,
  TamilNaduStatsResponse,
  VehicleType,
} from '../types';

type WorkspaceMode = 'PLANNER' | 'LIVE_NAV' | 'HISTORY';
type TrackingMode = 'DEMO' | 'REAL_GPS';

export const TamilNaduLogisticsPage: React.FC = () => {
  const { user } = useAuth();
  const canVerifyCoords =
    user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN' || user?.role === 'BRANCH_MANAGER';

  const [mode, setMode] = useState<WorkspaceMode>('PLANNER');
  const [trackingMode, setTrackingMode] = useState<TrackingMode>('DEMO');

  const [stats, setStats] = useState<TamilNaduStatsResponse | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [directory, setDirectory] = useState<PaginatedCompaniesResponse | null>(null);
  const [mapPoints, setMapPoints] = useState<LogisticsCompany[]>([]);

  // Search & Filter State (server-side paginated)
  const [searchText, setSearchText] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [selectedCity, setSelectedCity] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [excludeFallback, setExcludeFallback] = useState(false);
  const [page, setPage] = useState(1);

  // Selected / Planned Entities
  const [selectedCompany, setSelectedCompany] = useState<LogisticsCompany | null>(null);
  const [sourceCompany, setSourceCompany] = useState<LogisticsCompany | null>(null);
  const [destCompany, setDestCompany] = useState<LogisticsCompany | null>(null);
  const [waypointStops, setWaypointStops] = useState<
    Array<{ company: LogisticsCompany; locked: boolean }>
  >([]);

  // Routing Controls
  const [vehicleType, setVehicleType] = useState<VehicleType>('VAN');
  const [objective, setObjective] = useState<'FASTEST' | 'SHORTEST_DISTANCE'>('FASTEST');
  const [provider, setProvider] = useState<'osrm' | 'openrouteservice' | 'local'>('osrm');
  const [allowFallbackSim, setAllowFallbackSim] = useState(false);
  const [strictTamilNadu, setStrictTamilNadu] = useState(true);
  const [cargoWeightKg, setCargoWeightKg] = useState(150);

  const [nearestResult, setNearestResult] = useState<NearestCompaniesResponse | null>(null);
  const [routeResult, setRouteResult] = useState<CompanyRouteResponse | null>(null);
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);

  // Manual Coordinate Verification State
  const [verifyOpen, setVerifyOpen] = useState(false);
  const [pinPickingMode, setPinPickingMode] = useState(false);
  const [verifyLat, setVerifyLat] = useState('');
  const [verifyLng, setVerifyLng] = useState('');
  const [verifyLabel, setVerifyLabel] = useState('');
  const [savingVerify, setSavingVerify] = useState(false);

  // Live Navigation & Simulation State
  const [simulationResult, setSimulationResult] = useState<SimulateDispatchResponse | null>(null);
  const [simStepIdx, setSimStepIdx] = useState(0);
  const [simPlaying, setSimPlaying] = useState(false);
  const [simSpeed, setSimSpeed] = useState<1 | 2 | 4>(1);
  const [simDeviated, setSimDeviated] = useState(false);
  const [recalculatingMsg, setRecalculatingMsg] = useState<string | null>(null);
  const [followVehicle, setFollowVehicle] = useState(true);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const lastSpokenStepRef = useRef<string>('');

  // Real GPS State
  const [activeDbRoutes, setActiveDbRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedActiveRouteId, setSelectedActiveRouteId] = useState<number | null>(null);
  const [gpsPermissionError, setGpsPermissionError] = useState<string | null>(null);
  const [realVehiclePos, setRealVehiclePos] = useState<ActiveVehiclePosition | null>(null);
  const [realTelemetryStatus, setRealTelemetryStatus] = useState<{
    remainingKm: number;
    remainingMin: number;
    etaIst?: string | null;
    rerouteStatus?: string | null;
  } | null>(null);
  const watchIdRef = useRef<number | null>(null);
  const lastPingTsRef = useRef<number>(0);

  // History State
  const [historyRoutes, setHistoryRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedHistoryDetail, setSelectedHistoryDetail] =
    useState<RouteHistoryDetailResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const directoryReqSeqRef = useRef(0);
  const [routingLoading, setRoutingLoading] = useState(false);
  const [simLoading, setSimLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchText);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [searchText]);

  const loadInitialMetadata = useCallback(async () => {
    try {
      const [s, boundary] = await Promise.all([
        tnCompaniesApi.getStats(),
        geographyApi.getTamilNaduBoundary?.().catch(() => null) ?? Promise.resolve(null),
      ]);
      setStats(s);
      if (boundary) setBoundaryGeoJson(boundary);
    } catch (err) {
      console.error('Failed to load Tamil Nadu metadata:', err);
    }
  }, []);

  const loadDirectoryAndMarkers = useCallback(async () => {
    const reqId = ++directoryReqSeqRef.current;
    setLoading(true);
    try {
      const params = {
        q: debouncedSearch || undefined,
        city: selectedCity || undefined,
        service_category: selectedCategory || undefined,
        exclude_fallback: excludeFallback,
      };
      const [dirResp, pointsResp] = await Promise.all([
        tnCompaniesApi.list({ ...params, page, page_size: 20 }),
        tnCompaniesApi.getMapPoints({ ...params, limit: 600 }),
      ]);
      if (reqId !== directoryReqSeqRef.current) return;
      setDirectory(dirResp);
      setMapPoints(pointsResp);
    } catch (err) {
      if (reqId !== directoryReqSeqRef.current) return;
      console.error('Failed to load Tamil Nadu companies:', err);
      setErrorMsg('Failed to load Tamil Nadu logistics dataset.');
    } finally {
      if (reqId === directoryReqSeqRef.current) {
        setLoading(false);
      }
    }
  }, [debouncedSearch, selectedCity, selectedCategory, excludeFallback, page]);

  useEffect(() => {
    loadInitialMetadata();
  }, [loadInitialMetadata]);

  useEffect(() => {
    loadDirectoryAndMarkers();
  }, [loadDirectoryAndMarkers]);

  // Load Active or History routes when switching modes
  useEffect(() => {
    if (mode === 'LIVE_NAV' && typeof routeApi.listActive === 'function') {
      routeApi
        .listActive()
        .then((list) => {
          setActiveDbRoutes(list);
          if (list.length > 0 && selectedActiveRouteId === null) {
            setSelectedActiveRouteId(list[0].id);
          }
        })
        .catch(() => {});
    } else if (mode === 'HISTORY' && typeof routeApi.listHistory === 'function') {
      routeApi
        .listHistory()
        .then((list) => setHistoryRoutes(list))
        .catch(() => {});
    }
  }, [mode, selectedActiveRouteId]);

  // Open verification editor for selected company
  const openVerifyEditor = (company: LogisticsCompany) => {
    setSelectedCompany(company);
    setVerifyLat(String(company.effective_latitude));
    setVerifyLng(String(company.effective_longitude));
    setVerifyLabel(company.operational_label || '');
    setVerifyOpen(true);
  };

  const handleSaveVerification = async () => {
    if (!selectedCompany) return;
    const lat = Number(verifyLat);
    const lng = Number(verifyLng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      setErrorMsg('Enter valid finite coordinates inside Tamil Nadu.');
      return;
    }
    setSavingVerify(true);
    setErrorMsg(null);
    try {
      const updated = await tnCompaniesApi.verifyLocation(selectedCompany.cin, {
        latitude: lat,
        longitude: lng,
        operational_label: verifyLabel.trim() || undefined,
        verification_status: 'VERIFIED',
        coordinate_source: 'MANUAL_MAP_PIN',
        confidence: 1.0,
      });
      setSelectedCompany(updated);
      setPinPickingMode(false);
      setVerifyOpen(false);
      setStatusBanner(`Verified operational location saved for ${updated.company_name}.`);
      loadInitialMetadata();
      loadDirectoryAndMarkers();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Coordinate verification rejected outside Tamil Nadu.');
    } finally {
      setSavingVerify(false);
    }
  };

  const handleFindNearestForCompany = useCallback(
    async (company: LogisticsCompany) => {
      setSelectedCompany(company);
      setErrorMsg(null);
      try {
        const res = await tnCompaniesApi.findNearest({
          company_id: company.id,
          limit: 6,
          exclude_fallback: !allowFallbackSim,
        });
        setNearestResult(res);
      } catch (err: any) {
        setErrorMsg(err?.response?.data?.detail || 'Failed to compute nearest companies.');
      }
    },
    [allowFallbackSim]
  );

  const handleMapClickCoords = useCallback(
    async (lat: number, lng: number) => {
      if (pinPickingMode) {
        setVerifyLat(lat.toFixed(6));
        setVerifyLng(lng.toFixed(6));
        setPinPickingMode(false);
        return;
      }
      try {
        const res = await tnCompaniesApi.findNearest({
          lat,
          lng,
          limit: 6,
          exclude_fallback: !allowFallbackSim,
        });
        setNearestResult(res);
      } catch (err: any) {
        setErrorMsg(err?.response?.data?.detail || 'Clicked location lies outside Tamil Nadu boundary.');
      }
    },
    [pinPickingMode, allowFallbackSim]
  );

  const addWaypoint = (company: LogisticsCompany) => {
    if (company.id === sourceCompany?.id || company.id === destCompany?.id) return;
    if (waypointStops.some((w) => w.company.id === company.id)) return;
    setWaypointStops((prev) => [...prev, { company, locked: false }]);
  };

  const moveWaypoint = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= waypointStops.length) return;
    const copy = [...waypointStops];
    const [item] = copy.splice(idx, 1);
    copy.splice(target, 0, item);
    setWaypointStops(copy);
  };

  const handleOptimizeRoute = async (optimizeWaypoints: boolean = true) => {
    if (!sourceCompany || !destCompany) {
      setErrorMsg('Please select both an Origin Company and Destination Company.');
      return;
    }
    setErrorMsg(null);
    setRoutingLoading(true);
    try {
      const res = await tnCompaniesApi.optimizeRoute({
        source_company_id: sourceCompany.id,
        destination_company_id: destCompany.id,
        waypoint_company_ids: waypointStops.map((w) => w.company.id),
        vehicle_type: vehicleType,
        objective,
        provider,
        allow_fallback_simulation: allowFallbackSim,
        strict_tamil_nadu: strictTamilNadu,
        optimize_waypoints: optimizeWaypoints && waypointStops.every((w) => !w.locked),
      });
      setRouteResult(res);
      setSelectedAltIdx(0);
      setSimulationResult(null);
      setSimPlaying(false);
      setSimDeviated(false);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to compute Tamil Nadu road route.');
    } finally {
      setRoutingLoading(false);
    }
  };

  const handleSimulateDispatch = async () => {
    if (!sourceCompany || !destCompany) {
      setErrorMsg('Please select Origin and Destination companies before running simulation.');
      return;
    }
    setErrorMsg(null);
    setSimLoading(true);
    try {
      const res = await tnCompaniesApi.simulateDispatch({
        source_company_id: sourceCompany.id,
        destination_company_id: destCompany.id,
        waypoint_company_ids: waypointStops.map((w) => w.company.id),
        vehicle_type: vehicleType,
        cargo_weight_kg: cargoWeightKg,
        provider,
        allow_fallback_simulation: allowFallbackSim,
        steps: 10,
      });
      setSimulationResult(res);
      setRouteResult(res.route);
      setSelectedAltIdx(0);
      setSimStepIdx(0);
      setSimDeviated(false);
      setTrackingMode('DEMO');
      setSimPlaying(true);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to simulate vehicle dispatch.');
    } finally {
      setSimLoading(false);
    }
  };

  const handleSimulateDeviationAndReroute = () => {
    if (!simulationResult) return;
    setSimPlaying(false);
    setSimDeviated(true);
    setRecalculatingMsg('Recalculating route... Off-route deviation detected (>50m x 3 observations).');
    setTimeout(() => {
      setRecalculatingMsg('Route recalculated to next committed stop cleanly.');
      setSimDeviated(false);
      setTimeout(() => setRecalculatingMsg(null), 3500);
    }, 1000);
  };

  // Simulation Playback Timer
  useEffect(() => {
    if (!simPlaying || !simulationResult || trackingMode !== 'DEMO') return;
    const total = simulationResult.checkpoints.length;
    if (total === 0) return;

    const intervalMs = Math.max(250, Math.round(1000 / simSpeed));
    const timer = setInterval(() => {
      setSimStepIdx((prev) => {
        if (prev >= total - 1) {
          setSimPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, intervalMs);
    return () => clearInterval(timer);
  }, [simPlaying, simulationResult, simSpeed, trackingMode]);

  // Real Device GPS Watch in LIVE_NAV + REAL_GPS mode
  useEffect(() => {
    if (mode !== 'LIVE_NAV' || trackingMode !== 'REAL_GPS') {
      if (watchIdRef.current !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
      return;
    }

    if (!('geolocation' in navigator)) {
      setGpsPermissionError('Browser geolocation is unavailable in this context (requires HTTPS or localhost).');
      return;
    }

    setGpsPermissionError(null);
    watchIdRef.current = navigator.geolocation.watchPosition(
      async (pos) => {
        const { latitude, longitude, accuracy, speed, heading } = pos.coords;
        const speedKmh = speed != null && Number.isFinite(speed) ? Math.round(speed * 3.6) : 0;
        setRealVehiclePos({
          latitude,
          longitude,
          heading: heading != null && Number.isFinite(heading) ? heading : 0,
          accuracyM: accuracy,
          speedKmh,
          label: 'Live Device GPS',
          isSimulated: false,
          lastUpdated: new Date().toLocaleTimeString(),
        });

        if (selectedActiveRouteId && Date.now() - lastPingTsRef.current >= 2500) {
          lastPingTsRef.current = Date.now();
          try {
            const resp = await routeApi.sendTelemetry(selectedActiveRouteId, {
              latitude,
              longitude,
              speed_kmh: speedKmh,
              heading_deg: heading ?? 0,
              accuracy_m: accuracy,
              timestamp: new Date().toISOString(),
            });
            setRealTelemetryStatus({
              remainingKm: resp.remaining_distance_km,
              remainingMin: resp.remaining_duration_min,
              etaIst: resp.current_eta_ist,
              rerouteStatus: resp.reroute_status,
            });
            if (resp.reroute_triggered) {
              setRecalculatingMsg('Automatic rerouting triggered from live GPS deviation!');
            }
          } catch (err) {
            console.warn('Real GPS telemetry sync warning:', err);
          }
        }
      },
      (err) => {
        setGpsPermissionError(
          err.code === err.PERMISSION_DENIED
            ? 'GPS permission denied. Authorize browser location access to stream real telemetry.'
            : `GPS sensor warning: ${err.message}`
        );
      },
      { enableHighAccuracy: true, maximumAge: 3000, timeout: 10000 }
    );

    return () => {
      if (watchIdRef.current !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
    };
  }, [mode, trackingMode, selectedActiveRouteId]);

  const activeAlternative = useMemo(() => {
    if (!routeResult?.alternatives || routeResult.alternatives.length === 0) return null;
    return routeResult.alternatives[selectedAltIdx] || routeResult.alternatives[0];
  }, [routeResult, selectedAltIdx]);

  const activeGeometry = useMemo(() => {
    if (activeAlternative?.geometry && activeAlternative.geometry.length >= 2) {
      return activeAlternative.geometry;
    }
    return routeResult?.geometry || [];
  }, [activeAlternative, routeResult]);

  const activeSteps: RouteStep[] = useMemo(() => {
    if (activeAlternative?.steps && activeAlternative.steps.length > 0) {
      return activeAlternative.steps;
    }
    return routeResult?.steps || [];
  }, [activeAlternative, routeResult]);

  const currentCheckpoint = useMemo(() => {
    if (!simulationResult || simulationResult.checkpoints.length === 0) return null;
    return simulationResult.checkpoints[simStepIdx] || simulationResult.checkpoints[0];
  }, [simulationResult, simStepIdx]);

  const currentNavStep = useMemo(() => {
    if (activeSteps.length === 0) return null;
    if (!simulationResult || simulationResult.checkpoints.length <= 1) return activeSteps[0];
    const ratio = simStepIdx / (simulationResult.checkpoints.length - 1);
    const idx = Math.min(activeSteps.length - 1, Math.floor(ratio * activeSteps.length));
    return activeSteps[idx];
  }, [activeSteps, simulationResult, simStepIdx]);

  // Optional non-repetitive SpeechSynthesis voice guidance
  useEffect(() => {
    if (!voiceEnabled || mode !== 'LIVE_NAV' || !currentNavStep) return;
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    const text = currentNavStep.instruction;
    if (text && text !== lastSpokenStepRef.current) {
      lastSpokenStepRef.current = text;
      try {
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
      } catch {
        // Ignore in unsupported browsers
      }
    }
  }, [voiceEnabled, mode, currentNavStep]);

  const displayedVehicle: ActiveVehiclePosition | null = useMemo(() => {
    if (mode === 'LIVE_NAV' && trackingMode === 'REAL_GPS') return realVehiclePos;
    if (simulationResult && currentCheckpoint) {
      return {
        latitude: simDeviated
          ? Number((currentCheckpoint.latitude + 0.012).toFixed(6))
          : currentCheckpoint.latitude,
        longitude: simDeviated
          ? Number((currentCheckpoint.longitude + 0.012).toFixed(6))
          : currentCheckpoint.longitude,
        heading: 140,
        label: `DEMO: ${simulationResult.allocated_vehicle.vehicle_number} (${currentCheckpoint.progress_pct}%) • Simulated`,
        isSimulated: true,
      };
    }
    return null;
  }, [mode, trackingMode, realVehiclePos, simulationResult, currentCheckpoint, simDeviated]);

  const completedGeometry = useMemo(() => {
    if (!activeGeometry || activeGeometry.length < 2 || !currentCheckpoint) return [];
    const count = Math.max(
      2,
      Math.round((currentCheckpoint.progress_pct / 100) * activeGeometry.length)
    );
    return activeGeometry.slice(0, count);
  }, [activeGeometry, currentCheckpoint]);

  const loadRouteHistoryDetail = async (routeId: number) => {
    try {
      const detail = await routeApi.getHistory(routeId);
      setSelectedHistoryDetail(detail);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to load route history details.');
    }
  };

  return (
    <div className="space-y-4 pb-8">
      {/* Unified Header + 3-Screen Navigation Switcher */}
      <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold uppercase bg-[var(--color-accent-50)] text-[var(--color-accent)] border border-[var(--color-line)]">
              <MapPin className="w-3 h-3" />
              Tamil Nadu Logistics GIS
            </span>
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-[var(--color-paper-2)] text-[var(--color-ink-2)] border border-[var(--color-line)]">
              {stats ? `${stats.total_companies.toLocaleString('en-IN')} Companies` : 'Loading…'} •{' '}
              {stats ? `${stats.verified_gps_count} Verified` : ''}
            </span>
          </div>
          <h1 className="font-heading text-xl sm:text-2xl font-semibold text-[var(--color-ink)] mt-1">
            Tamil Nadu Route Optimization &amp; Live GPS Studio
          </h1>
        </div>

        {/* 3 Primary Modes (§30) */}
        <div
          role="tablist"
          aria-label="Route Workspace Modes"
          className="inline-flex flex-wrap gap-1.5 bg-[var(--color-paper-2)] p-1 rounded-full border border-[var(--color-line)]"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'PLANNER'}
            onClick={() => setMode('PLANNER')}
            className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition-all cursor-pointer ${
              mode === 'PLANNER'
                ? 'bg-[var(--color-accent)] text-[#fffdf8] shadow-sm'
                : 'text-[var(--color-ink-2)] hover:text-[var(--color-ink)]'
            }`}
          >
            <Route className="w-3.5 h-3.5" />
            Route Planner
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'LIVE_NAV'}
            onClick={() => setMode('LIVE_NAV')}
            className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition-all cursor-pointer ${
              mode === 'LIVE_NAV'
                ? 'bg-[var(--color-info)] text-[#fffdf8] shadow-sm'
                : 'text-[var(--color-ink-2)] hover:text-[var(--color-ink)]'
            }`}
          >
            <Navigation className="w-3.5 h-3.5" />
            Live Tracking &amp; Navigation
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'HISTORY'}
            onClick={() => setMode('HISTORY')}
            className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition-all cursor-pointer ${
              mode === 'HISTORY'
                ? 'bg-[var(--color-ink)] text-[#fffdf8] shadow-sm'
                : 'text-[var(--color-ink-2)] hover:text-[var(--color-ink)]'
            }`}
          >
            <History className="w-3.5 h-3.5" />
            Route History
          </button>
        </div>
      </div>

      {/* Live Dynamic Stats Strip (Zero hardcoded values) */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] px-4 py-3 shadow-card">
          <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">Dataset Total</p>
          <p className="font-heading text-xl font-semibold text-[var(--color-ink)]" data-testid="kpi-total-companies">
            {stats ? stats.total_companies.toLocaleString('en-IN') : '—'}
          </p>
        </div>
        <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] px-4 py-3 shadow-card">
          <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">TN Cities / Hubs</p>
          <p className="font-heading text-xl font-semibold text-[var(--color-ink)]" data-testid="kpi-cities-count">
            {stats ? `${stats.cities_count} Cities` : '—'}
          </p>
        </div>
        <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] px-4 py-3 shadow-card">
          <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">Demo GPS Coords</p>
          <p className="font-heading text-xl font-semibold text-[var(--color-warning)]" data-testid="kpi-demo-gps">
            {stats ? `${stats.demo_gps_count.toLocaleString('en-IN')} Demo GPS` : '—'}
          </p>
        </div>
        <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] px-4 py-3 shadow-card">
          <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">Fallback Unmatched</p>
          <p className="font-heading text-xl font-semibold text-[var(--color-danger)]" data-testid="kpi-fallback-count">
            {stats ? `${stats.fallback_location_count} Unmatched` : '—'}
          </p>
        </div>
      </div>

      {/* Feedback Alerts */}
      {errorMsg && (
        <div
          role="alert"
          className="flex items-start gap-2.5 p-3.5 rounded-[var(--radius-card)] bg-[var(--color-danger-50)] border border-[#f0c0b9] text-[var(--color-danger)] text-xs"
        >
          <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
          <span className="flex-1">{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="font-semibold underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}
      {statusBanner && (
        <div className="flex items-center gap-2.5 p-3.5 rounded-[var(--radius-card)] bg-[var(--color-success-50)] border border-[#b9dec1] text-[var(--color-success)] text-xs">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span className="flex-1">{statusBanner}</span>
          <button type="button" onClick={() => setStatusBanner(null)} className="font-semibold underline cursor-pointer">
            OK
          </button>
        </div>
      )}

      {/* ==================== MODE 1 & MODE 2: MAP-FIRST WORKSPACE ==================== */}
      {mode !== 'HISTORY' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left Rail (Google Maps–style side drawer) */}
          <div className="xl:col-span-5 space-y-4">
            {mode === 'PLANNER' && (
              <>
                {/* Company Search & Filter Card */}
                <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="font-heading text-base font-semibold text-[var(--color-ink)]">
                      Search Tamil Nadu Dataset
                    </h2>
                    <button
                      type="button"
                      onClick={() => {
                        loadInitialMetadata();
                        loadDirectoryAndMarkers();
                      }}
                      className="text-xs font-semibold text-[var(--color-accent)] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
                      Refresh
                    </button>
                  </div>

                  <div className="relative">
                    <Search className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={searchText}
                      onChange={(e) => setSearchText(e.target.value)}
                      placeholder="Name, CIN, Madurai, PIN 625020, Freight…"
                      className="w-full pl-9 pr-3 py-2 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)] text-xs text-[var(--color-ink)]"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <select
                      aria-label="Filter by Tamil Nadu City"
                      value={selectedCity}
                      onChange={(e) => {
                        setSelectedCity(e.target.value);
                        setPage(1);
                      }}
                      className="px-2.5 py-2 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)] text-xs"
                    >
                      <option value="">All TN Cities ({stats?.total_companies ?? '…'})</option>
                      {stats?.cities.map((c) => (
                        <option key={c.city} value={c.city}>
                          {c.city} ({c.count})
                        </option>
                      ))}
                    </select>

                    <select
                      aria-label="Service Category"
                      value={selectedCategory}
                      onChange={(e) => {
                        setSelectedCategory(e.target.value);
                        setPage(1);
                      }}
                      className="px-2.5 py-2 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)] text-xs"
                    >
                      <option value="">All Categories</option>
                      {stats?.categories.map((cat) => (
                        <option key={cat.category} value={cat.category}>
                          {cat.category} ({cat.count})
                        </option>
                      ))}
                    </select>
                  </div>

                  <label className="inline-flex items-center gap-2 text-[11px] text-[var(--color-ink-2)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={excludeFallback}
                      onChange={(e) => {
                        setExcludeFallback(e.target.checked);
                        setPage(1);
                      }}
                      className="accent-[var(--color-accent)]"
                    />
                    <span>Exclude unmatched fallback hubs (fallback_demo_hub_not_address_matched)</span>
                  </label>
                </div>

                {/* Route Builder Card */}
                <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="font-heading text-base font-semibold text-[var(--color-ink)]">
                      Corridor &amp; Multi-Stop Planner
                    </h2>
                    {(sourceCompany || destCompany || waypointStops.length > 0) && (
                      <button
                        type="button"
                        onClick={() => {
                          setSourceCompany(null);
                          setDestCompany(null);
                          setWaypointStops([]);
                          setRouteResult(null);
                        }}
                        className="text-[11px] font-semibold text-[var(--color-danger)] cursor-pointer"
                      >
                        Clear Route
                      </button>
                    )}
                  </div>

                  {/* Origin */}
                  <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)] text-xs">
                    <span className="font-mono text-[10px] uppercase text-[var(--color-accent)] font-semibold">
                      Origin (A)
                    </span>
                    {sourceCompany ? (
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <div className="min-w-0">
                          <p className="font-semibold truncate">{sourceCompany.company_name}</p>
                          <p className="font-mono text-[10px] text-[var(--color-ink-2)]">
                            {sourceCompany.demo_city} • {sourceCompany.gps_label}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setSourceCompany(null)}
                          className="text-[var(--color-danger)] text-[11px] font-semibold cursor-pointer"
                        >
                          Remove
                        </button>
                      </div>
                    ) : (
                      <p className="text-[var(--color-ink-3)] text-[11px] mt-0.5">
                        Pick Origin from map marker or directory below.
                      </p>
                    )}
                  </div>

                  {/* Intermediate Stops */}
                  {waypointStops.length > 0 && (
                    <div className="space-y-1.5">
                      {waypointStops.map((wp, idx) => (
                        <div
                          key={wp.company.id}
                          className="flex items-center justify-between gap-2 p-2 rounded-[var(--radius-control)] bg-[var(--color-paper)] border border-[var(--color-line)] text-xs"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="font-semibold truncate">
                              #{idx + 1}: {wp.company.company_name}
                            </p>
                            <p className="font-mono text-[10px] text-[var(--color-ink-2)]">
                              {wp.company.demo_city} ({wp.company.pincode})
                            </p>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              title={wp.locked ? 'Unlock Stop' : 'Lock Stop'}
                              onClick={() =>
                                setWaypointStops((prev) =>
                                  prev.map((item, i) =>
                                    i === idx ? { ...item, locked: !item.locked } : item
                                  )
                                )
                              }
                              className="p-1 rounded hover:bg-[var(--color-surface)] cursor-pointer"
                            >
                              {wp.locked ? (
                                <Lock className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                              ) : (
                                <Unlock className="w-3.5 h-3.5 text-[var(--color-ink-3)]" />
                              )}
                            </button>
                            <button
                              type="button"
                              onClick={() => moveWaypoint(idx, -1)}
                              className="p-1 rounded hover:bg-[var(--color-surface)] cursor-pointer"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => moveWaypoint(idx, 1)}
                              className="p-1 rounded hover:bg-[var(--color-surface)] cursor-pointer"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                setWaypointStops((prev) => prev.filter((_, i) => i !== idx))
                              }
                              className="p-1 rounded text-[var(--color-danger)] hover:bg-[var(--color-surface)] cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Destination */}
                  <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)] text-xs">
                    <span className="font-mono text-[10px] uppercase text-[var(--color-info)] font-semibold">
                      Destination (B)
                    </span>
                    {destCompany ? (
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <div className="min-w-0">
                          <p className="font-semibold truncate">{destCompany.company_name}</p>
                          <p className="font-mono text-[10px] text-[var(--color-ink-2)]">
                            {destCompany.demo_city} • {destCompany.gps_label}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setDestCompany(null)}
                          className="text-[var(--color-danger)] text-[11px] font-semibold cursor-pointer"
                        >
                          Remove
                        </button>
                      </div>
                    ) : (
                      <p className="text-[var(--color-ink-3)] text-[11px] mt-0.5">
                        Pick Destination from map marker or directory below.
                      </p>
                    )}
                  </div>

                  {/* Objective, Vehicle, Engine */}
                  <div className="grid grid-cols-3 gap-2 text-xs">
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-[var(--color-ink-2)] mb-1">
                        Objective
                      </label>
                      <select
                        aria-label="Optimization Objective"
                        value={objective}
                        onChange={(e) =>
                          setObjective(e.target.value as 'FASTEST' | 'SHORTEST_DISTANCE')
                        }
                        className="w-full px-2 py-1.5 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)]"
                      >
                        <option value="FASTEST">Fastest Time</option>
                        <option value="SHORTEST_DISTANCE">Shortest Km</option>
                      </select>
                    </div>
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-[var(--color-ink-2)] mb-1">
                        Vehicle
                      </label>
                      <select
                        aria-label="Vehicle Class"
                        value={vehicleType}
                        onChange={(e) => setVehicleType(e.target.value as VehicleType)}
                        className="w-full px-2 py-1.5 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)]"
                      >
                        <option value="BIKE">BIKE</option>
                        <option value="VAN">VAN</option>
                        <option value="TRUCK">TRUCK</option>
                      </select>
                    </div>
                    <div>
                      <label className="block font-mono text-[10px] uppercase text-[var(--color-ink-2)] mb-1">
                        Provider
                      </label>
                      <select
                        aria-label="Routing Engine"
                        value={provider}
                        onChange={(e) =>
                          setProvider(e.target.value as 'osrm' | 'openrouteservice' | 'local')
                        }
                        className="w-full px-2 py-1.5 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)]"
                      >
                        <option value="osrm">OSRM Road</option>
                        <option value="local">Local Matrix</option>
                        <option value="openrouteservice">ORS</option>
                      </select>
                    </div>
                  </div>

                  <div className="space-y-1 text-[11px] text-[var(--color-ink-2)]">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={strictTamilNadu}
                        onChange={(e) => setStrictTamilNadu(e.target.checked)}
                        className="accent-[var(--color-accent)]"
                      />
                      <span>Strict Tamil Nadu road corridor boundary check</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={allowFallbackSim}
                        onChange={(e) => setAllowFallbackSim(e.target.checked)}
                        className="accent-[var(--color-accent)]"
                      />
                      <span>Allow fallback hubs strictly for simulation</span>
                    </label>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => handleOptimizeRoute(true)}
                      disabled={routingLoading}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-full bg-[var(--color-accent)] text-[#fffdf8] text-xs font-semibold min-h-[42px] cursor-pointer disabled:opacity-60"
                    >
                      <Route className="w-4 h-4" />
                      {routingLoading ? 'Optimizing…' : 'Optimize Road Route'}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        handleSimulateDispatch().then(() => setMode('LIVE_NAV'));
                      }}
                      disabled={simLoading}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-full border-[1.5px] border-[var(--color-ink)] text-[var(--color-ink)] text-xs font-semibold min-h-[42px] cursor-pointer disabled:opacity-60"
                    >
                      <Truck className="w-4 h-4" />
                      {simLoading ? 'Allocating…' : 'Simulate Dispatch'}
                    </button>
                  </div>
                </div>

                {/* Route Results, Alternatives & Multi-Stop Comparison */}
                {routeResult && (
                  <div
                    data-testid="route-summary-panel"
                    className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-[var(--color-ink)]">
                        Selected Road Summary ({routeResult.provider_used})
                      </span>
                      <button
                        type="button"
                        onClick={() => setMode('LIVE_NAV')}
                        className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[var(--color-info)] text-[#fffdf8] text-[11px] font-semibold cursor-pointer"
                      >
                        <Navigation className="w-3 h-3" />
                        Start Navigation
                      </button>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-center">
                      <div className="p-2 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)]">
                        <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">
                          Road Km
                        </p>
                        <p className="font-heading text-base font-semibold">
                          {routeResult.distance_km} km
                        </p>
                      </div>
                      <div className="p-2 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)]">
                        <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">
                          Travel Time
                        </p>
                        <p className="font-heading text-base font-semibold">
                          {routeResult.estimated_travel_time_min} min
                        </p>
                      </div>
                      <div className="p-2 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)]">
                        <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">
                          Cost (INR)
                        </p>
                        <p className="font-heading text-base font-semibold text-[var(--color-accent)] inline-flex items-center">
                          <IndianRupee className="w-3 h-3" />
                          {routeResult.cost_breakdown.total_cost_inr.toLocaleString('en-IN')}
                        </p>
                      </div>
                    </div>

                    {/* Multi-Stop Comparison (§14) */}
                    {routeResult.comparison && (
                      <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-success-50)] border border-[#b9dec1] text-[11px] space-y-1">
                        <p className="font-semibold text-[var(--color-success)]">
                          Multi-Stop Optimization Comparison ({routeResult.comparison.matrix_source})
                        </p>
                        <div className="flex justify-between font-mono">
                          <span>Original: {routeResult.comparison.original_distance_km} km</span>
                          <span>Optimized: {routeResult.comparison.optimized_distance_km} km</span>
                          <span>Saved: {routeResult.comparison.distance_saved_km} km</span>
                        </div>
                        <div className="flex justify-between font-mono text-[10px] text-[var(--color-ink-2)]">
                          <span>Time Saved: {routeResult.comparison.time_saved_min} min</span>
                          <span>Solver: {routeResult.comparison.optimization_runtime_ms} ms</span>
                        </div>
                      </div>
                    )}

                    {/* Alternative Road Options (§12, §26) */}
                    {routeResult.alternatives && routeResult.alternatives.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)]">
                          Alternative Routes (No Live Traffic Data — Static Road Duration)
                        </p>
                        {routeResult.alternatives.map((alt, idx) => (
                          <button
                            key={alt.route_index}
                            type="button"
                            onClick={() => setSelectedAltIdx(idx)}
                            className={`w-full text-left p-2 rounded-[var(--radius-control)] border text-xs flex items-center justify-between cursor-pointer ${
                              idx === selectedAltIdx
                                ? 'bg-[var(--color-info-50)] border-[var(--color-info)] text-[var(--color-ink)]'
                                : 'bg-[var(--color-paper-2)] border-[var(--color-line)] text-[var(--color-ink-2)]'
                            }`}
                          >
                            <div className="min-w-0">
                              <p className="font-semibold truncate">{alt.label}</p>
                              <p className="text-[10px] truncate">
                                {alt.road_names.join(' → ') || 'Regional Tamil Nadu road corridor'}
                              </p>
                            </div>
                            <div className="text-right font-mono text-[11px] shrink-0 ml-2">
                              <div>{(alt.distance_m / 1000).toFixed(1)} km</div>
                              <div>{Math.round(alt.duration_s / 60)} min</div>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                    {routeResult.warnings.length > 0 && (
                      <div className="p-2 rounded-[var(--radius-control)] bg-[var(--color-warning-50)] border border-[#ebd2a2] text-[11px] text-[var(--color-warning)]">
                        {routeResult.warnings.map((w, i) => (
                          <p key={i}>• {w}</p>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}

            {/* ==================== MODE 2 LEFT RAIL: NAVIGATION & REAL/DEMO GPS ==================== */}
            {mode === 'LIVE_NAV' && (
              <div className="space-y-4">
                {/* Explicit REAL GPS MODE vs DEMONSTRATION MODE Selector (§29) */}
                <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-[var(--color-ink)]">
                      Telemetry Operating Mode
                    </span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-semibold uppercase ${
                        trackingMode === 'DEMO'
                          ? 'bg-[var(--color-warning-50)] text-[var(--color-warning)] border border-[#ebd2a2]'
                          : 'bg-[var(--color-success-50)] text-[var(--color-success)] border border-[#b9dec1]'
                      }`}
                    >
                      {trackingMode === 'DEMO' ? 'DEMO MODE (SIMULATED)' : 'REAL GPS MODE'}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setTrackingMode('REAL_GPS')}
                      className={`px-3 py-2 rounded-full text-xs font-semibold cursor-pointer border ${
                        trackingMode === 'REAL_GPS'
                          ? 'bg-[var(--color-success)] text-[#fffdf8] border-[var(--color-success)]'
                          : 'bg-[var(--color-paper-2)] text-[var(--color-ink)] border-[var(--color-line)]'
                      }`}
                    >
                      <Radio className="w-3.5 h-3.5 inline mr-1" />
                      Real Device GPS
                    </button>
                    <button
                      type="button"
                      onClick={() => setTrackingMode('DEMO')}
                      className={`px-3 py-2 rounded-full text-xs font-semibold cursor-pointer border ${
                        trackingMode === 'DEMO'
                          ? 'bg-[var(--color-ink)] text-[#fffdf8] border-[var(--color-ink)]'
                          : 'bg-[var(--color-paper-2)] text-[var(--color-ink)] border-[var(--color-line)]'
                      }`}
                    >
                      <Truck className="w-3.5 h-3.5 inline mr-1" />
                      Demo Simulation
                    </button>
                  </div>

                  {trackingMode === 'REAL_GPS' ? (
                    <div className="space-y-2 text-xs">
                      <label className="block font-mono text-[10px] uppercase text-[var(--color-ink-2)]">
                        Bind Telemetry to Active Route
                      </label>
                      <select
                        value={selectedActiveRouteId ?? ''}
                        onChange={(e) =>
                          setSelectedActiveRouteId(e.target.value ? Number(e.target.value) : null)
                        }
                        className="w-full px-2.5 py-2 rounded-[var(--radius-control)] border border-[var(--color-line-strong)] bg-[var(--color-surface)] text-xs"
                      >
                        <option value="">Local Device Preview Only (No Route Bound)</option>
                        {activeDbRoutes.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.route_code} ({r.status})
                          </option>
                        ))}
                      </select>

                      {gpsPermissionError ? (
                        <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-danger-50)] border border-[#f0c0b9] text-[var(--color-danger)] text-[11px]">
                          {gpsPermissionError}
                        </div>
                      ) : realVehiclePos ? (
                        <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-success-50)] border border-[#b9dec1] font-mono text-[11px] space-y-1">
                          <div>
                            Fix: {realVehiclePos.latitude.toFixed(5)},{' '}
                            {realVehiclePos.longitude.toFixed(5)}
                          </div>
                          <div>
                            Accuracy: ±{Math.round(realVehiclePos.accuracyM || 0)}m • Speed:{' '}
                            {realVehiclePos.speedKmh} km/h
                          </div>
                          {realTelemetryStatus && (
                            <div>
                              Rem: {realTelemetryStatus.remainingKm} km /{' '}
                              {realTelemetryStatus.remainingMin} min
                            </div>
                          )}
                        </div>
                      ) : (
                        <p className="text-[11px] text-[var(--color-ink-2)]">
                          Waiting for browser `watchPosition()` fix…
                        </p>
                      )}
                      <p className="text-[10px] text-[var(--color-ink-3)]">
                        Note: Browser geolocation pauses if the mobile screen locks or tab is backgrounded.
                      </p>
                    </div>
                  ) : (
                    <div
                      data-testid="simulation-tracking-panel"
                      className="space-y-3 text-xs pt-1"
                    >
                      {!simulationResult ? (
                        <div className="space-y-2">
                          <p className="text-[var(--color-ink-2)]">
                            Generate a simulated corridor dispatch from your Planner Origin &amp; Destination:
                          </p>
                          <button
                            type="button"
                            onClick={handleSimulateDispatch}
                            disabled={simLoading}
                            className="w-full py-2.5 rounded-full bg-[var(--color-accent)] text-[#fffdf8] font-semibold cursor-pointer"
                          >
                            {simLoading ? 'Allocating Simulated Vehicle…' : 'Start Demo Simulation'}
                          </button>
                        </div>
                      ) : (
                        <>
                          <div className="flex items-center justify-between">
                            <div>
                              <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-[var(--color-warning-50)] text-[var(--color-warning)]">
                                Simulated Dispatch • Not Live Fleet GPS
                              </span>
                              <h3 className="font-semibold text-[var(--color-ink)] mt-1">
                                {simulationResult.allocated_vehicle.vehicle_number} (
                                {simulationResult.allocated_vehicle.model})
                              </h3>
                            </div>
                            <span className="font-mono text-[11px]">
                              {simulationResult.allocated_vehicle.capacity_utilization_pct}%
                            </span>
                          </div>

                          {currentCheckpoint && (
                            <div className="p-2.5 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] border border-[var(--color-line)] space-y-1">
                              <div className="flex justify-between font-mono text-[10px] text-[var(--color-accent)] font-semibold">
                                <span>{currentCheckpoint.status}</span>
                                <span>{currentCheckpoint.progress_pct}% Complete</span>
                              </div>
                              <p className="font-medium text-[var(--color-ink)]">
                                {currentCheckpoint.location_label}
                              </p>
                              <div className="flex justify-between font-mono text-[11px] text-[var(--color-ink-2)]">
                                <span>Covered: {currentCheckpoint.distance_covered_km} km</span>
                                <span>ETA Rem: {currentCheckpoint.eta_remaining_min} min</span>
                              </div>
                            </div>
                          )}

                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => setSimPlaying((p) => !p)}
                              className="px-3.5 py-1.5 rounded-full bg-[var(--color-ink)] text-[#fffdf8] text-xs font-semibold cursor-pointer"
                            >
                              {simPlaying ? <Pause className="w-3.5 h-3.5 inline mr-1" /> : <Play className="w-3.5 h-3.5 inline mr-1" />}
                              {simPlaying ? 'Pause' : 'Play'}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setSimPlaying(false);
                                setSimStepIdx(0);
                              }}
                              className="px-3 py-1.5 rounded-full border border-[var(--color-line-strong)] text-xs font-semibold cursor-pointer"
                            >
                              <RotateCcw className="w-3.5 h-3.5 inline mr-1" />
                              Reset
                            </button>
                            <select
                              aria-label="Simulation speed"
                              value={simSpeed}
                              onChange={(e) => setSimSpeed(Number(e.target.value) as 1 | 2 | 4)}
                              className="px-2 py-1.5 rounded-full border border-[var(--color-line-strong)] text-xs bg-[var(--color-surface)]"
                            >
                              <option value={1}>1x</option>
                              <option value={2}>2x</option>
                              <option value={4}>4x</option>
                            </select>
                          </div>

                          <input
                            type="range"
                            aria-label="Simulation timeline step"
                            min={0}
                            max={Math.max(0, simulationResult.checkpoints.length - 1)}
                            value={simStepIdx}
                            onChange={(e) => {
                              setSimPlaying(false);
                              setSimStepIdx(Number(e.target.value));
                            }}
                            className="w-full accent-[var(--color-accent)]"
                          />

                          <button
                            type="button"
                            onClick={handleSimulateDeviationAndReroute}
                            className="w-full py-2 rounded-full border border-[var(--color-warning)] bg-[var(--color-warning-50)] text-[var(--color-warning)] text-xs font-semibold cursor-pointer"
                          >
                            Simulate Off-Route Deviation &amp; Auto Reroute
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>

                {/* Turn-by-Turn Steps List */}
                {activeSteps.length > 0 && (
                  <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-2 max-h-[280px] overflow-y-auto">
                    <div className="flex items-center justify-between">
                      <h3 className="font-heading text-sm font-semibold">
                        Turn-by-Turn Instructions ({activeSteps.length})
                      </h3>
                      <button
                        type="button"
                        onClick={() => setVoiceEnabled((v) => !v)}
                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--color-info)] cursor-pointer"
                      >
                        {voiceEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
                        {voiceEnabled ? 'Voice On' : 'Voice Muted'}
                      </button>
                    </div>
                    <div className="divide-y divide-[var(--color-line)] text-xs">
                      {activeSteps.map((st, idx) => (
                        <div key={idx} className="py-1.5 flex items-center justify-between gap-2">
                          <span>{st.instruction}</span>
                          <span className="font-mono text-[10px] text-[var(--color-ink-2)] shrink-0">
                            {st.distance_m >= 1000
                              ? `${(st.distance_m / 1000).toFixed(1)} km`
                              : `${Math.round(st.distance_m)} m`}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right Expansive Map Column (Map-First Experience) */}
          <div className="xl:col-span-7 space-y-3">
            {/* Google Maps–Style Top Navigation Banner inside LIVE_NAV */}
            {mode === 'LIVE_NAV' && (
              <div className="bg-[#231c14] text-[#fffdf8] rounded-[var(--radius-card)] p-4 shadow-pop flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-full bg-[var(--color-accent)] flex items-center justify-center shrink-0">
                    <Navigation className="w-5 h-5 text-[#fffdf8]" />
                  </div>
                  <div>
                    <p className="text-[10px] font-mono uppercase tracking-wider text-[#e6d9c6]">
                      {recalculatingMsg ? 'DYNAMIC REROUTING' : 'NEXT MANEUVER'}
                    </p>
                    <p className="font-heading text-lg font-semibold leading-snug">
                      {recalculatingMsg ||
                        currentNavStep?.instruction ||
                        (routeResult
                          ? `Proceed from ${routeResult.source_company.demo_city} to ${routeResult.destination_company.demo_city}`
                          : 'Optimize or start a route to begin turn-by-turn navigation')}
                    </p>
                  </div>
                </div>
                {currentNavStep && !recalculatingMsg && (
                  <div className="text-right font-mono shrink-0">
                    <div className="text-base font-bold">
                      {currentNavStep.distance_m >= 1000
                        ? `${(currentNavStep.distance_m / 1000).toFixed(1)} km`
                        : `${Math.round(currentNavStep.distance_m)} m`}
                    </div>
                    <div className="text-[11px] text-[#e6d9c6]">
                      {currentNavStep.road_name || 'Tamil Nadu Highway'}
                    </div>
                  </div>
                )}
              </div>
            )}

            <TamilNaduMap
              boundaryGeoJson={boundaryGeoJson}
              companies={mapPoints}
              sourceCompany={sourceCompany}
              destCompany={destCompany}
              waypointCompanies={waypointStops.map((w) => w.company)}
              selectedCompany={selectedCompany}
              primaryGeometry={activeGeometry}
              completedGeometry={mode === 'LIVE_NAV' ? completedGeometry : []}
              alternatives={routeResult?.alternatives || []}
              selectedAlternativeIdx={selectedAltIdx}
              onSelectAlternative={setSelectedAltIdx}
              activeVehicle={mode === 'LIVE_NAV' ? displayedVehicle : null}
              followVehicle={followVehicle}
              onToggleFollowVehicle={setFollowVehicle}
              pinPickingMode={pinPickingMode}
              onMapClickCoords={handleMapClickCoords}
              onSelectCompany={setSelectedCompany}
              onSetSource={setSourceCompany}
              onSetDest={setDestCompany}
              onAddWaypoint={addWaypoint}
              onFindNearest={handleFindNearestForCompany}
              heightClassName="h-[520px]"
            />

            {/* Selected Company Detail & Coordinate Verification Card */}
            {selectedCompany && (
              <div
                data-testid="selected-company-card"
                className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-2.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--color-info-50)] text-[var(--color-info)]">
                        {selectedCompany.service_category}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--color-warning-50)] text-[var(--color-warning)]">
                        {selectedCompany.gps_label}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-[var(--color-paper-2)] border border-[var(--color-line)]">
                        Status: {selectedCompany.verification_status || 'APPROXIMATE'}
                      </span>
                      {selectedCompany.duplicate_coord_group_size &&
                        selectedCompany.duplicate_coord_group_size > 1 && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-[var(--color-paper-2)] text-[var(--color-ink-2)]">
                            Shared hub ({selectedCompany.duplicate_coord_group_size} companies)
                          </span>
                        )}
                    </div>
                    <h3 className="font-heading text-base font-semibold mt-1">
                      {selectedCompany.company_name}
                    </h3>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => setSourceCompany(selectedCompany)}
                      className="px-3 py-1 rounded-full bg-[var(--color-accent)] text-[#fffdf8] text-[11px] font-semibold cursor-pointer"
                    >
                      Origin
                    </button>
                    <button
                      type="button"
                      onClick={() => addWaypoint(selectedCompany)}
                      className="px-3 py-1 rounded-full bg-[var(--color-success)] text-[#fffdf8] text-[11px] font-semibold cursor-pointer"
                    >
                      <Plus className="w-3 h-3 inline mr-0.5" />
                      Stop
                    </button>
                    <button
                      type="button"
                      onClick={() => setDestCompany(selectedCompany)}
                      className="px-3 py-1 rounded-full bg-[var(--color-info)] text-[#fffdf8] text-[11px] font-semibold cursor-pointer"
                    >
                      Dest
                    </button>
                    {canVerifyCoords && (
                      <button
                        type="button"
                        onClick={() => openVerifyEditor(selectedCompany)}
                        className="px-3 py-1 rounded-full border border-[var(--color-ink)] text-[var(--color-ink)] text-[11px] font-semibold cursor-pointer"
                      >
                        <ShieldCheck className="w-3 h-3 inline mr-1" />
                        Verify Pin
                      </button>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[11px] font-mono text-[var(--color-ink-2)] bg-[var(--color-paper-2)] p-2.5 rounded-[var(--radius-control)]">
                  <div>CIN: {selectedCompany.cin}</div>
                  <div>
                    PIN: {selectedCompany.pincode}{' '}
                    {selectedCompany.is_valid_pincode === false && '(Invalid PIN)'} • District:{' '}
                    {selectedCompany.district || selectedCompany.demo_city}
                  </div>
                  <div>
                    Original: {selectedCompany.latitude.toFixed(4)},{' '}
                    {selectedCompany.longitude.toFixed(4)}
                  </div>
                  <div>
                    Operational:{' '}
                    {selectedCompany.resolved_latitude != null
                      ? `${selectedCompany.resolved_latitude.toFixed(4)}, ${selectedCompany.resolved_longitude?.toFixed(4)}`
                      : 'Uses Regional Estimate'}
                  </div>
                  <div className="sm:col-span-2 font-sans">
                    Address: {selectedCompany.registered_address}
                  </div>
                </div>

                {/* Inline Manual Pin Verification Editor (§5 Step 5) */}
                {verifyOpen && canVerifyCoords && (
                  <div className="p-3 rounded-[var(--radius-control)] border border-[var(--color-accent)] bg-[var(--color-paper)] space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[var(--color-ink)]">
                        Verify Operational Location (Original CSV Coordinates Preserved)
                      </span>
                      <button
                        type="button"
                        onClick={() => setPinPickingMode((v) => !v)}
                        className="px-2.5 py-1 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] text-[11px] font-semibold cursor-pointer"
                      >
                        <Crosshair className="w-3 h-3 inline mr-1" />
                        {pinPickingMode ? 'Cancel Map Pick' : 'Pick on Map'}
                      </button>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <input
                        type="text"
                        value={verifyLat}
                        onChange={(e) => setVerifyLat(e.target.value)}
                        placeholder="Latitude"
                        className="px-2.5 py-1.5 rounded border border-[var(--color-line-strong)] bg-[var(--color-surface)] font-mono"
                      />
                      <input
                        type="text"
                        value={verifyLng}
                        onChange={(e) => setVerifyLng(e.target.value)}
                        placeholder="Longitude"
                        className="px-2.5 py-1.5 rounded border border-[var(--color-line-strong)] bg-[var(--color-surface)] font-mono"
                      />
                      <input
                        type="text"
                        value={verifyLabel}
                        onChange={(e) => setVerifyLabel(e.target.value)}
                        placeholder="Operational Warehouse Label"
                        className="px-2.5 py-1.5 rounded border border-[var(--color-line-strong)] bg-[var(--color-surface)]"
                      />
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setVerifyOpen(false);
                          setPinPickingMode(false);
                        }}
                        className="px-3 py-1 rounded-full border border-[var(--color-line-strong)] cursor-pointer"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={savingVerify}
                        onClick={handleSaveVerification}
                        className="px-4 py-1 rounded-full bg-[var(--color-success)] text-[#fffdf8] font-semibold cursor-pointer"
                      >
                        {savingVerify ? 'Saving…' : 'Save Verified Pin'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Nearest Companies Haversine Panel */}
            {nearestResult && (
              <div
                data-testid="nearest-results-panel"
                className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-2"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-heading font-semibold inline-flex items-center gap-1.5">
                    <Compass className="w-4 h-4 text-[var(--color-accent)]" />
                    Nearest Companies (Geodesic Lookup)
                  </span>
                  <span className="font-mono text-[10px] text-[var(--color-ink-2)]">
                    {nearestResult.origin_latitude.toFixed(4)},{' '}
                    {nearestResult.origin_longitude.toFixed(4)}
                  </span>
                </div>
                <div className="divide-y divide-[var(--color-line)] text-xs">
                  {nearestResult.results.map((item) => (
                    <div
                      key={item.company.id}
                      className="py-1.5 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold truncate">{item.company.company_name}</p>
                        <p className="font-mono text-[10px] text-[var(--color-ink-2)]">
                          {item.company.demo_city} • {item.company.gps_label}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded-full bg-[var(--color-paper-2)] border border-[var(--color-line)]">
                          {item.distance_km.toFixed(1)} km
                        </span>
                        <button
                          type="button"
                          onClick={() => setDestCompany(item.company)}
                          className="px-2.5 py-1 rounded-full bg-[var(--color-info)] text-[#fffdf8] text-[10px] font-semibold cursor-pointer"
                        >
                          Dest
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== DIRECTORY TABLE IN PLANNER MODE ==================== */}
      {mode === 'PLANNER' && (
        <div className="bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Building2 className="w-4 h-4 text-[var(--color-accent)]" />
              <h2 className="font-heading text-base font-semibold">
                Tamil Nadu Logistics Directory ({directory?.total.toLocaleString('en-IN') ?? 0})
              </h2>
            </div>
            <div className="flex items-center gap-2 text-xs font-mono">
              <span>
                Page {directory?.page ?? 1} / {directory?.total_pages ?? 1}
              </span>
              <button
                type="button"
                disabled={!directory || directory.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1 rounded-full border border-[var(--color-line-strong)] disabled:opacity-40 cursor-pointer"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={!directory || directory.page >= directory.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1 rounded-full border border-[var(--color-line-strong)] disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[var(--color-line)] text-[10px] font-mono uppercase text-[var(--color-ink-2)]">
                  <th className="py-2 pr-3">Company &amp; CIN</th>
                  <th className="py-2 px-3">Category</th>
                  <th className="py-2 px-3">City / District / PIN</th>
                  <th className="py-2 px-3">Coordinate Status</th>
                  <th className="py-2 pl-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-line)]">
                {directory?.items.map((comp) => (
                  <tr key={comp.id} className="hover:bg-[var(--color-paper-2)]/60">
                    <td className="py-2.5 pr-3 max-w-md">
                      <button
                        type="button"
                        onClick={() => setSelectedCompany(comp)}
                        className="font-semibold text-[var(--color-ink)] hover:text-[var(--color-accent)] text-left cursor-pointer"
                      >
                        {comp.company_name}
                      </button>
                      <p className="font-mono text-[10px] text-[var(--color-ink-2)]">{comp.cin}</p>
                    </td>
                    <td className="py-2.5 px-3">
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--color-info-50)] text-[var(--color-info)]">
                        {comp.service_category}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-[11px]">
                      <div>{comp.demo_city}</div>
                      <div className="text-[10px] text-[var(--color-ink-2)]">PIN {comp.pincode}</div>
                    </td>
                    <td className="py-2.5 px-3">
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--color-warning-50)] text-[var(--color-warning)]">
                        {comp.gps_label}
                      </span>
                    </td>
                    <td className="py-2.5 pl-3 text-right">
                      <div className="inline-flex flex-wrap justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => setSourceCompany(comp)}
                          className="px-2.5 py-1 rounded-full bg-[var(--color-accent)] text-[#fffdf8] text-[10px] font-semibold cursor-pointer"
                        >
                          Source
                        </button>
                        <button
                          type="button"
                          onClick={() => addWaypoint(comp)}
                          className="px-2.5 py-1 rounded-full bg-[var(--color-success)] text-[#fffdf8] text-[10px] font-semibold cursor-pointer"
                        >
                          + Stop
                        </button>
                        <button
                          type="button"
                          onClick={() => setDestCompany(comp)}
                          className="px-2.5 py-1 rounded-full bg-[var(--color-info)] text-[#fffdf8] text-[10px] font-semibold cursor-pointer"
                        >
                          Dest
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ==================== MODE 3: ROUTE HISTORY & REVISIONS (§30) ==================== */}
      {mode === 'HISTORY' && (
        <div
          data-testid="route-history-panel"
          className="grid grid-cols-1 lg:grid-cols-12 gap-4"
        >
          <div className="lg:col-span-7 bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
            <h2 className="font-heading text-base font-semibold">
              Completed &amp; Cancelled Route Executions ({historyRoutes.length})
            </h2>
            {historyRoutes.length === 0 ? (
              <p className="text-xs text-[var(--color-ink-2)] py-6 text-center">
                No completed or cancelled operational routes yet.
              </p>
            ) : (
              <div className="divide-y divide-[var(--color-line)] text-xs">
                {historyRoutes.map((r) => (
                  <div
                    key={r.id}
                    className="py-3 flex items-center justify-between gap-3 hover:bg-[var(--color-paper-2)]/50 px-2 rounded"
                  >
                    <div>
                      <p className="font-mono font-semibold text-[var(--color-ink)]">
                        {r.route_code} • {r.status}
                      </p>
                      <p className="text-[11px] text-[var(--color-ink-2)]">
                        Baseline {r.baseline_distance_km} km → Optimized {r.total_distance_km} km
                        (Saved {r.distance_saved_km} km) • Stops: {r.completed_stops}/{r.total_stops}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => loadRouteHistoryDetail(r.id)}
                      className="px-3 py-1.5 rounded-full border border-[var(--color-ink)] text-xs font-semibold cursor-pointer"
                    >
                      Inspect Revisions
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="lg:col-span-5 bg-[var(--color-surface)] border border-[var(--color-line)] rounded-[var(--radius-card)] p-4 shadow-card space-y-3">
            <h2 className="font-heading text-base font-semibold flex items-center gap-1.5">
              <Clock className="w-4 h-4 text-[var(--color-accent)]" />
              Route Revision &amp; Telemetry Log
            </h2>
            {!selectedHistoryDetail ? (
              <p className="text-xs text-[var(--color-ink-2)] py-6 text-center">
                Select a route to inspect route revisions, reroute triggers, and duration metrics.
              </p>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="p-3 rounded-[var(--radius-control)] bg-[var(--color-paper-2)] font-mono space-y-1">
                  <div className="font-semibold">{selectedHistoryDetail.route_code}</div>
                  <div>
                    Estimated: {selectedHistoryDetail.estimated_duration_min} min • Actual:{' '}
                    {selectedHistoryDetail.actual_duration_min ?? '—'} min
                  </div>
                  <div>GPS Breadcrumbs Recorded: {selectedHistoryDetail.telemetry_points_count}</div>
                </div>
                {selectedHistoryDetail.revisions.length === 0 ? (
                  <p className="text-[var(--color-ink-2)]">
                    No mid-trip reroutes recorded on this route.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selectedHistoryDetail.revisions.map((rev) => (
                      <div
                        key={rev.id}
                        className="p-2.5 rounded-[var(--radius-control)] border border-[var(--color-line)] space-y-1"
                      >
                        <div className="font-mono font-semibold text-[var(--color-accent)]">
                          Revision #{rev.revision_number} ({rev.trigger_source})
                        </div>
                        <p>{rev.recalculation_reason}</p>
                        <div className="font-mono text-[10px] text-[var(--color-ink-2)]">
                          Dist: {rev.previous_distance_km} → {rev.updated_distance_km} km • ETA:{' '}
                          {rev.previous_eta_min} → {rev.updated_eta_min} min
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
