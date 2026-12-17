import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Compass,
  Navigation,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Truck,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { geographyApi, routeApi, tnCompaniesApi, trackingApi } from '../api';
import { isLiveGpsStale, subscribeAuthorizedLiveSession } from '../services/liveLocation';
import { useCompany } from '../contexts/CompanyContext';
import { ActiveVehiclePosition, TamilNaduMap } from '../components/TamilNaduMap';
import {
  DeliveryRoute,
  RouteStep,
  SimulateDispatchResponse,
  VehicleType,
} from '../types';

type TrackingStatusLabel =
  | 'Live'
  | 'Offline'
  | 'GPS unavailable'
  | 'Recalculating route'
  | 'Route completed';

export const LiveTrackingPage: React.FC = () => {
  const { contextVersion, selectedBranchId } = useCompany();
  const [searchParams] = useSearchParams();
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedRouteId, setSelectedRouteId] = useState<number | null>(null);

  const [demoMode, setDemoMode] = useState(false);
  const [trackingEnabled, setTrackingEnabled] = useState(false);
  const [followVehicle, setFollowVehicle] = useState(true);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [isOffline, setIsOffline] = useState(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );

  // Real GPS Sensor State
  const [trackingStatus, setTrackingStatus] = useState<TrackingStatusLabel>('GPS unavailable');
  const [realVehiclePos, setRealVehiclePos] = useState<ActiveVehiclePosition | null>(null);
  const [navMetrics, setNavMetrics] = useState<{
    remainingKm: number;
    remainingMin: number;
    etaIst?: string | null;
    speedKmh: number;
    accuracyM?: number;
    lastUpdated?: string;
  } | null>(null);
  const watchIdRef = useRef<number | null>(null);
  const lastPingTsRef = useRef(0);
  const lastSpokenRef = useRef('');

  // Separated Demo Simulation State (Never mixed with Real GPS telemetry)
  const [simulation, setSimulation] = useState<SimulateDispatchResponse | null>(null);
  const [simStepIdx, setSimStepIdx] = useState(0);
  const [simPlaying, setSimPlaying] = useState(false);
  const [simSpeed, setSimSpeed] = useState<1 | 2 | 4>(1);
  const [simDeviated, setSimDeviated] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setActiveRoutes([]);
    setSelectedRouteId(null);
    geographyApi.getTamilNaduBoundary?.().then(setBoundaryGeoJson).catch(() => {});
    routeApi
      .listActive()
      .then((routes) => {
        const scoped =
          selectedBranchId !== 'ALL'
            ? routes.filter((r) => r.branch_id === selectedBranchId)
            : routes;
        setActiveRoutes(scoped);
        const paramRouteId = Number(searchParams.get('routeId'));
        if (paramRouteId && scoped.some((r) => r.id === paramRouteId)) {
          setSelectedRouteId(paramRouteId);
        } else if (scoped.length > 0) {
          setSelectedRouteId(scoped[0].id);
        }
      })
      .catch(() => {});
  }, [contextVersion, selectedBranchId, searchParams]);

  useEffect(() => {
    const onOn = () => setIsOffline(false);
    const onOff = () => {
      setIsOffline(true);
      setTrackingStatus('Offline');
    };
    window.addEventListener('online', onOn);
    window.addEventListener('offline', onOff);
    return () => {
      window.removeEventListener('online', onOn);
      window.removeEventListener('offline', onOff);
    };
  }, []);

  // Auto-prepare Demo Simulation when arriving via Route Planner "Start Trip" (?originId=...&destId=...)
  useEffect(() => {
    const originId = Number(searchParams.get('originId'));
    const destId = Number(searchParams.get('destId'));
    if (!originId || !destId) return;

    const stopIds = (searchParams.get('stopIds') || '')
      .split(',')
      .map(Number)
      .filter((n) => Number.isFinite(n) && n > 0);
    const vehicle = (searchParams.get('vehicle') as VehicleType) || 'VAN';

    setDemoMode(true);
    tnCompaniesApi
      .simulateDispatch({
        source_company_id: originId,
        destination_company_id: destId,
        waypoint_company_ids: stopIds,
        vehicle_type: vehicle,
        provider: 'osrm',
        steps: 10,
      })
      .then((res) => {
        setSimulation(res);
        setSimStepIdx(0);
        setSimPlaying(true);
      })
      .catch((err: any) =>
        setErrorMsg(err?.response?.data?.detail || 'Unable to start simulated corridor trip.')
      );
  }, [searchParams]);

  // Real GPS Watch
  useEffect(() => {
    if (demoMode || !trackingEnabled) {
      if (watchIdRef.current !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
      return;
    }

    if (!('geolocation' in navigator)) {
      setTrackingStatus('GPS unavailable');
      setErrorMsg('Browser geolocation is unavailable (requires HTTPS or localhost).');
      return;
    }

    setErrorMsg(null);
    watchIdRef.current = navigator.geolocation.watchPosition(
      async (pos) => {
        const { latitude, longitude, accuracy, speed, heading } = pos.coords;
        const speedKmh = speed != null && Number.isFinite(speed) ? Math.round(speed * 3.6) : 0;
        const nowStr = new Date().toLocaleTimeString();

        setTrackingStatus(isOffline ? 'Offline' : 'Live');
        setRealVehiclePos({
          latitude,
          longitude,
          heading: heading ?? 0,
          accuracyM: accuracy,
          speedKmh,
          label: 'Live GPS Position',
          isSimulated: false,
          lastUpdated: nowStr,
        });

        setNavMetrics((prev) => ({
          remainingKm: prev?.remainingKm ?? 0,
          remainingMin: prev?.remainingMin ?? 0,
          etaIst: prev?.etaIst,
          speedKmh,
          accuracyM: accuracy,
          lastUpdated: nowStr,
        }));

        if (selectedRouteId && Date.now() - lastPingTsRef.current >= 2500) {
          lastPingTsRef.current = Date.now();
          try {
            const resp = await routeApi.sendTelemetry(selectedRouteId, {
              latitude,
              longitude,
              speed_kmh: speedKmh,
              heading_deg: heading ?? 0,
              accuracy_m: accuracy,
              timestamp: new Date().toISOString(),
            });
            setNavMetrics({
              remainingKm: resp.remaining_distance_km,
              remainingMin: resp.remaining_duration_min,
              etaIst: resp.current_eta_ist,
              speedKmh,
              accuracyM: accuracy,
              lastUpdated: nowStr,
            });
            if (resp.reroute_triggered) {
              setTrackingStatus('Recalculating route');
              setTimeout(() => setTrackingStatus('Live'), 2500);
            } else if (resp.remaining_stops_count === 0) {
              setTrackingStatus('Route completed');
            }
          } catch {
            // Keep UI responsive on rate limit or temporary network blip
          }
        }
      },
      (err) => {
        setTrackingStatus('GPS unavailable');
        setErrorMsg(
          err.code === err.PERMISSION_DENIED
            ? 'GPS permission denied by user.'
            : `GPS error: ${err.message}`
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
  }, [demoMode, trackingEnabled, selectedRouteId, isOffline]);

  // Authorized Firebase Realtime Database subscription for non-simulated live routes
  useEffect(() => {
    if (demoMode || !selectedRouteId) return;
    const activeRoute = activeRoutes.find((r) => r.id === selectedRouteId);
    const activeStop = activeRoute?.stops?.find((s) => s.tracking_number);
    const tn = activeStop?.tracking_number;
    if (!tn) return;

    let cancelled = false;
    let unsubRtdb = () => {};

    trackingApi
      .getAuthorizedLiveSession?.(tn)
      ?.then((sess) => {
        if (cancelled || !sess?.active || !sess?.rtdb_path) return;
        if (sess.is_stale) {
          setTrackingStatus('GPS unavailable');
        }
        if (sess.firebase_realtime_enabled) {
          unsubRtdb = subscribeAuthorizedLiveSession(sess.rtdb_path, (sample) => {
            if (!sample || sample.latitude == null || sample.longitude == null) return;
            setRealVehiclePos((prev) => ({
              latitude: Number(sample.latitude),
              longitude: Number(sample.longitude),
              heading: Number(sample.heading || 0),
              label: activeRoute?.vehicle_number || activeRoute?.route_code || tn,
              isSimulated: Boolean(sample.is_simulated),
              speedKmh: sample.speed_kmh,
              accuracyM: sample.accuracy,
              lastUpdated: sample.timestamp || prev?.lastUpdated,
            }));
            setTrackingStatus(
              isLiveGpsStale(sample.timestamp_ms || sample.timestamp) ? 'GPS unavailable' : 'Live',
            );
          });
        }
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      unsubRtdb();
    };
  }, [demoMode, selectedRouteId, activeRoutes]);

  // Demo Playback Timer
  useEffect(() => {
    if (!demoMode || !simPlaying || !simulation) return;
    const total = simulation.checkpoints.length;
    if (total === 0) return;

    const timer = setInterval(() => {
      setSimStepIdx((prev) => {
        if (prev >= total - 1) {
          setSimPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, Math.max(250, Math.round(1000 / simSpeed)));

    return () => clearInterval(timer);
  }, [demoMode, simPlaying, simulation, simSpeed]);

  const selectedActiveRoute = useMemo(
    () => activeRoutes.find((r) => r.id === selectedRouteId) || null,
    [activeRoutes, selectedRouteId]
  );

  const selectedRouteGeom = useMemo(() => {
    if (demoMode && simulation) return simulation.route.geometry || [];
    if (selectedActiveRoute?.geometry_points?.length) {
      return selectedActiveRoute.geometry_points;
    }
    return [];
  }, [demoMode, simulation, selectedActiveRoute]);

  const currentCp = useMemo(() => {
    if (!simulation || simulation.checkpoints.length === 0) return null;
    return simulation.checkpoints[simStepIdx] || simulation.checkpoints[0];
  }, [simulation, simStepIdx]);

  const completedGeom = useMemo(() => {
    if (!selectedRouteGeom || selectedRouteGeom.length < 2 || !currentCp || !demoMode) return [];
    const sliceIdx = Math.max(
      2,
      Math.round((currentCp.progress_pct / 100) * selectedRouteGeom.length)
    );
    return selectedRouteGeom.slice(0, sliceIdx);
  }, [selectedRouteGeom, currentCp, demoMode]);

  const activeVehicleMarker: ActiveVehiclePosition | null = useMemo(() => {
    if (demoMode && simulation && currentCp) {
      return {
        latitude: simDeviated ? currentCp.latitude + 0.01 : currentCp.latitude,
        longitude: simDeviated ? currentCp.longitude + 0.01 : currentCp.longitude,
        heading: 145,
        label: `DEMO: ${simulation.allocated_vehicle.vehicle_number}`,
        isSimulated: true,
      };
    }
    if (!demoMode && realVehiclePos) return realVehiclePos;
    if (
      !demoMode &&
      selectedActiveRoute?.current_latitude != null &&
      selectedActiveRoute?.current_longitude != null
    ) {
      return {
        latitude: selectedActiveRoute.current_latitude,
        longitude: selectedActiveRoute.current_longitude,
        label: selectedActiveRoute.vehicle_number || selectedActiveRoute.route_code,
        isSimulated: false,
        lastUpdated: selectedActiveRoute.last_telemetry_at ?? undefined,
      };
    }
    return null;
  }, [demoMode, simulation, currentCp, simDeviated, realVehiclePos, selectedActiveRoute]);

  const steps: RouteStep[] = demoMode && simulation?.route.steps ? simulation.route.steps : [];
  const currentStep = useMemo(() => {
    if (steps.length === 0) return null;
    if (!simulation || simulation.checkpoints.length <= 1) return steps[0];
    const ratio = simStepIdx / (simulation.checkpoints.length - 1);
    return steps[Math.min(steps.length - 1, Math.floor(ratio * steps.length))];
  }, [steps, simulation, simStepIdx]);

  useEffect(() => {
    if (!voiceEnabled || !currentStep?.instruction) return;
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    if (lastSpokenRef.current !== currentStep.instruction) {
      lastSpokenRef.current = currentStep.instruction;
      try {
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(currentStep.instruction));
      } catch {
        // Safe fallback
      }
    }
  }, [voiceEnabled, currentStep]);

  const nextStop = selectedActiveRoute?.stops?.find(
    (s) => s.status === 'EN_ROUTE' || s.status === 'PENDING' || s.status === 'ARRIVED'
  );

  return (
    <div className="space-y-4">
      {/* Top Google Maps–Style Navigation Bar */}
      <div className="bg-slate-900 text-white rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-blue-600 flex items-center justify-center shrink-0">
            <Navigation className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-mono uppercase tracking-wider text-slate-300">
                {demoMode ? 'SIMULATED GPS DATA — DEMO MODE' : `GPS STATUS: ${trackingStatus.toUpperCase()}`}
              </span>
            </div>
            <p className="text-base font-semibold">
              {currentStep?.instruction ||
                (nextStop
                  ? `Next Stop: ${nextStop.location_name}`
                  : 'Select an active route or launch Demo Simulation')}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setVoiceEnabled((v) => !v)}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            {voiceEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            {voiceEnabled ? 'Voice On' : 'Mute'}
          </button>
          {(import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEMO_FEATURES === 'true') && (
          <button
            type="button"
            onClick={() => setDemoMode((v) => !v)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
              demoMode ? 'bg-amber-500 text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'
            }`}
          >
            {demoMode ? 'Demo Mode Active' : 'Switch to Demo Mode'}
          </button>
          )}
        </div>
      </div>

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

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Map-First Canvas */}
        <div className="lg:col-span-8">
          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            companies={[]}
            primaryGeometry={selectedRouteGeom}
            completedGeometry={completedGeom}
            activeVehicle={activeVehicleMarker}
            followVehicle={followVehicle}
            onToggleFollowVehicle={setFollowVehicle}
            heightClassName="h-[580px]"
          />
        </div>

        {/* Focused Controls & Telemetry HUD */}
        <div className="lg:col-span-4 space-y-4">
          {!demoMode ? (
            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                  <Radio className="w-4 h-4 text-blue-600" />
                  Live Vehicle Tracking
                </h2>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-blue-50 text-blue-700">
                  {trackingStatus}
                </span>
              </div>

              <div>
                <label className="block font-medium text-slate-700 mb-1">Active Route / Vehicle</label>
                <select
                  aria-label="Select active vehicle route"
                  value={selectedRouteId ?? ''}
                  onChange={(e) => setSelectedRouteId(e.target.value ? Number(e.target.value) : null)}
                  className="w-full px-2.5 py-2 rounded-lg border border-slate-200 bg-white"
                >
                  <option value="">Local Device Preview</option>
                  {activeRoutes.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.route_code} · {r.vehicle_number || 'Unassigned'} ({r.status})
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                onClick={() => setTrackingEnabled((v) => !v)}
                className={`w-full py-2.5 rounded-lg text-xs font-semibold cursor-pointer ${
                  trackingEnabled
                    ? 'bg-red-600 hover:bg-red-700 text-white'
                    : 'bg-blue-600 hover:bg-blue-700 text-white'
                }`}
              >
                {trackingEnabled ? 'End Authorized Tracking' : 'Start Authorized GPS Tracking'}
              </button>

              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 font-mono space-y-1 text-[11px] text-slate-700">
                <div>
                  Location:{' '}
                  {activeVehicleMarker
                    ? `${activeVehicleMarker.latitude.toFixed(4)}, ${activeVehicleMarker.longitude.toFixed(4)}`
                    : 'Waiting for GPS'}
                </div>
                <div>
                  Accuracy:{' '}
                  {navMetrics?.accuracyM != null ? `±${Math.round(navMetrics.accuracyM)}m` : '—'} ·
                  Speed: {navMetrics?.speedKmh ?? 0} km/h
                </div>
                <div>
                  Remaining:{' '}
                  {navMetrics?.remainingKm ?? selectedActiveRoute?.total_distance_km ?? 0} km (
                  {navMetrics?.remainingMin ?? selectedActiveRoute?.estimated_duration_min ?? 0} min)
                </div>
                <div>Last Update: {navMetrics?.lastUpdated || '—'}</div>
              </div>
            </div>
          ) : (
            <div className="bg-white border border-amber-300 rounded-xl p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                  <Truck className="w-4 h-4 text-amber-600" />
                  Demo Mode Simulation
                </h2>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-amber-100 text-amber-800">
                  SIMULATED
                </span>
              </div>

              {currentCp ? (
                <>
                  <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                    <p className="font-mono text-[10px] text-blue-600 font-semibold">
                      {currentCp.status} · {currentCp.progress_pct}%
                    </p>
                    <p className="font-medium text-slate-900">{currentCp.location_label}</p>
                    <p className="font-mono text-[11px] text-slate-600">
                      Covered {currentCp.distance_covered_km} km · ETA Rem {currentCp.eta_remaining_min} min
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setSimPlaying((p) => !p)}
                      className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-semibold cursor-pointer"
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
                      className="px-3 py-1.5 rounded-lg border border-slate-200 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5 inline mr-1" />
                      Reset
                    </button>
                    <select
                      aria-label="Simulation speed"
                      value={simSpeed}
                      onChange={(e) => setSimSpeed(Number(e.target.value) as 1 | 2 | 4)}
                      className="px-2 py-1.5 rounded-lg border border-slate-200 bg-white"
                    >
                      <option value={1}>1x</option>
                      <option value={2}>2x</option>
                      <option value={4}>4x</option>
                    </select>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setSimDeviated(true);
                      setTrackingStatus('Recalculating route');
                      setTimeout(() => {
                        setSimDeviated(false);
                        setTrackingStatus('Live');
                      }, 1500);
                    }}
                    className="w-full py-2 rounded-lg border border-amber-400 bg-amber-50 text-amber-800 font-semibold cursor-pointer"
                  >
                    Simulate Off-Route Deviation &amp; Auto Reroute
                  </button>
                </>
              ) : (
                <p className="text-slate-600">
                  Launch a corridor from Route Planner → Start Trip to replay turn-by-turn navigation in Demo Mode.
                </p>
              )}
            </div>
          )}

          {/* Navigation Steps List */}
          {steps.length > 0 && (
            <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-2 max-h-72 overflow-y-auto">
              <h3 className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                <Compass className="w-3.5 h-3.5 text-blue-600" />
                Turn-by-Turn Instructions
              </h3>
              <div className="divide-y divide-slate-100 text-xs">
                {steps.map((s, idx) => (
                  <div key={idx} className="py-1.5 flex justify-between gap-2 text-slate-700">
                    <span>{s.instruction}</span>
                    <span className="font-mono text-[10px] text-slate-500 shrink-0">
                      {s.distance_m >= 1000
                        ? `${(s.distance_m / 1000).toFixed(1)} km`
                        : `${Math.round(s.distance_m)} m`}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
