import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Navigation,
  MapPin,
  CheckCircle2,
  AlertCircle,
  Compass,
  Camera,
  PenTool,
  RotateCcw,
  ExternalLink,
  ShieldCheck,
  Radio,
  Play,
  Check,
  X,
  Truck,
  Bike,
  RefreshCw,
} from 'lucide-react';
import { agentOpsApi, routeApi, SupervisorOverviewFilters } from '../api';
import { DeliveryRoute, RouteStop } from '../types';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { useEventStream } from '../hooks/useEventStream';
import { Modal } from '../components/Modal';
import { Badge } from '../components/Badge';
import { RapidoPickupPanel } from '../components/RapidoPickupPanel';
import { GpfdAgentDispatchPanel } from '../components/GpfdAgentDispatchPanel';
import { StageNextActionWorkspace } from '../components/StageNextActionWorkspace';
import { AgentCashCodPanel } from '../components/AgentCashCodPanel';
import { AgentPersonalOverview } from '../components/operations/AgentPersonalOverview';
import { AgentOffersAndAssignments } from '../components/operations/AgentOffersAndAssignments';
import { TransportDriverTripsPanel } from '../components/operations/TransportDriverTripsPanel';
import { AgentRouteWorkspace } from '../components/operations/AgentRouteWorkspace';
import { SupervisorOperationsView } from '../components/operations/SupervisorOperationsView';
import { LiveOperationsMap } from '../components/operations/LiveOperationsMap';
import { useNetworkResilience } from '../utils/offlineQueue';

export const DriverModePage: React.FC = () => {
  const { user } = useAuth();
  const { selectedOrganizationId, selectedBranchId } = useCompany();
  const isSupervisor = Boolean(
    user && ['BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'].includes(user.role),
  );
  const { isOnline, pendingOps, syncing, flushQueue } = useNetworkResilience();
  const [agentTab, setAgentTab] = useState<'workspace' | 'navigation' | 'trips' | 'map'>('navigation');
  const [supervisorTab, setSupervisorTab] = useState<'overview' | 'map'>('overview');
  const [workspaceData, setWorkspaceData] = useState<any | null>(null);
  const [overviewData, setOverviewData] = useState<any | null>(null);
  const [liveMapData, setLiveMapData] = useState<any | null>(null);
  const [opsLoading, setOpsLoading] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const lastSyncMsRef = useRef<number>(0);
  const [supFilters, setSupFilters] = useState<SupervisorOverviewFilters>({
    page: 1,
    page_size: 25,
    sort_by: 'workload',
    sort_dir: 'desc',
  });
  const [activeRoute, setActiveRoute] = useState<DeliveryRoute | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  // GPS Telemetry State
  const [gpsActive, setGpsActive] = useState<boolean>(true);
  const [gpsWarning, setGpsWarning] = useState<string | null>(null);
  const [isOffline, setIsOffline] = useState<boolean>(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );
  const [reroutingNotice, setReroutingNotice] = useState<string | null>(null);
  const [navStats, setNavStats] = useState<{
    remainingKm: number;
    remainingMin: number;
    etaIst?: string | null;
  } | null>(null);
  const [currentCoords, setCurrentCoords] = useState<{
    latitude: number;
    longitude: number;
    accuracy?: number;
    speed?: number;
    heading?: number;
    lastPing?: string;
  } | null>(null);

  const lastPingTimeRef = useRef<number>(0);
  const watchIdRef = useRef<number | null>(null);

  // Proof of Delivery Modal State
  const [podModalOpen, setPodModalOpen] = useState(false);
  const [podStop, setPodStop] = useState<RouteStop | null>(null);
  const [recipientName, setRecipientName] = useState('');
  const [podNotes, setPodNotes] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [submittingPod, setSubmittingPod] = useState(false);

  // Canvas Signature Pad State
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const isDrawingRef = useRef(false);
  const hasSignatureRef = useRef(false);

  // Failure Modal State
  const [failModalOpen, setFailModalOpen] = useState(false);
  const [failStop, setFailStop] = useState<RouteStop | null>(null);
  const [failReason, setFailReason] = useState('Customer unavailable');

  // Load Driver's Assigned Route
  const loadDriverRoute = useCallback(async () => {
    try {
      setLoading(true);
      setErrorMsg(null);
      const routes = await routeApi.list();
      // Find active route for this driver (or any in_progress/dispatched route)
      const assigned = routes.find(
        (r) =>
          (r.status === 'IN_PROGRESS' || r.status === 'DISPATCHED') &&
          (user?.id ? r.driver_id === user.id : true)
      ) || routes.find((r) => r.status === 'IN_PROGRESS' || r.status === 'DISPATCHED') || null;

      setActiveRoute(assigned);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to load driver route.');
    } finally {
      setLoading(false);
    }
  }, [user?.id]);

  const loadOperationsData = useCallback(async () => {
    if (!user) return;
    setOpsLoading(true);
    try {
      const scopedOrgNum = typeof selectedOrganizationId === 'number' ? selectedOrganizationId : undefined;
      const scopedBranchNum = typeof selectedBranchId === 'number' ? selectedBranchId : undefined;
      const [mapRes, roleRes] = await Promise.allSettled([
        agentOpsApi.getLiveMap({
          organization_id: scopedOrgNum,
          branch_id: scopedBranchNum,
        }),
        isSupervisor
          ? agentOpsApi.getOverview({
              ...supFilters,
              organization_id: scopedOrgNum,
              branch_id: supFilters.branch_id ?? scopedBranchNum,
            })
          : agentOpsApi.getWorkspace(),
      ]);
      if (mapRes.status === 'fulfilled') setLiveMapData(mapRes.value);
      if (roleRes.status === 'fulfilled') {
        if (isSupervisor) setOverviewData(roleRes.value);
        else setWorkspaceData(roleRes.value);
      }
      lastSyncMsRef.current = Date.now();
      setLastSyncedAt(new Date().toLocaleTimeString());
    } finally {
      setOpsLoading(false);
    }
  }, [user, isSupervisor, selectedOrganizationId, selectedBranchId, supFilters]);

  useEffect(() => {
    loadDriverRoute();
  }, [loadDriverRoute]);

  useEffect(() => {
    loadOperationsData();
  }, [loadOperationsData]);

  useEventStream('/routes/live/fleet', {
    enabled: Boolean(user && typeof EventSource !== 'undefined'),
    useStreamToken: true,
    fallbackPollingIntervalMs: 25000,
    onPollFallback: loadOperationsData,
    onMessage: (evt) => {
      const evtTs = evt?.timestamp ? new Date(evt.timestamp).getTime() : Date.now();
      if (evtTs && lastSyncMsRef.current && evtTs + 1000 < lastSyncMsRef.current) return;
      if (
        evt.type &&
        evt.type !== 'CONNECTED' &&
        evt.type !== 'HEARTBEAT' &&
        evt.type !== 'INITIAL_STATE'
      ) {
        void loadOperationsData();
        if (!isSupervisor) void loadDriverRoute();
      }
    },
  });

  useEffect(() => {
    const onOnline = () => setIsOffline(false);
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  // Geolocation Stream Tracking
  const sendTelemetryPing = useCallback(
    async (coords: GeolocationCoordinates) => {
      if (!activeRoute || activeRoute.status !== 'IN_PROGRESS') return;
      if (coords.accuracy > 120) {
        setGpsWarning(`Poor GPS accuracy (±${Math.round(coords.accuracy)}m) — holding unreliable fix.`);
        return;
      }
      setGpsWarning(null);
      const now = Date.now();
      // Minimum 2.5s between pings to respect rate limits safely
      if (now - lastPingTimeRef.current < 2500) return;

      lastPingTimeRef.current = now;
      try {
        const resp = await routeApi.sendTelemetry(activeRoute.id, {
          latitude: coords.latitude,
          longitude: coords.longitude,
          speed_kmh: coords.speed != null ? coords.speed * 3.6 : 30.0,
          heading_deg: coords.heading != null ? coords.heading : undefined,
          accuracy_m: coords.accuracy,
          timestamp: new Date().toISOString(),
        });
        setNavStats({
          remainingKm: resp.remaining_distance_km,
          remainingMin: resp.remaining_duration_min,
          etaIst: resp.current_eta_ist,
        });
        if (resp.reroute_triggered) {
          setReroutingNotice('Recalculating route... Off-route deviation detected. Updated route synced.');
          await loadDriverRoute();
        } else {
          setReroutingNotice(null);
        }
        setCurrentCoords({
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy: coords.accuracy,
          speed: coords.speed != null ? coords.speed * 3.6 : undefined,
          heading: coords.heading != null ? coords.heading : undefined,
          lastPing: new Date().toLocaleTimeString(),
        });
      } catch (err) {
        console.warn('Failed to send GPS telemetry ping:', err);
      }
    },
    [activeRoute, loadDriverRoute]
  );

  useEffect(() => {
    if (!gpsActive || !('geolocation' in navigator)) {
      if (watchIdRef.current !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
      return;
    }

    watchIdRef.current = navigator.geolocation.watchPosition(
      (pos) => {
        sendTelemetryPing(pos.coords);
      },
      (err) => {
        setGpsWarning(
          err.code === err.PERMISSION_DENIED
            ? 'GPS permission denied. Enable location access to stream live vehicle telemetry.'
            : `Geolocation warning: ${err.message}`
        );
      },
      {
        enableHighAccuracy: true,
        maximumAge: 3000,
        timeout: 10000,
      }
    );

    return () => {
      if (watchIdRef.current !== null) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
    };
  }, [gpsActive, sendTelemetryPing]);

  // Start Dispatched Route
  const handleStartRoute = async () => {
    if (!activeRoute) return;
    try {
      setLoading(true);
      const updated = await routeApi.start(activeRoute.id);
      setActiveRoute(updated);
      setBannerMsg(`Route ${updated.route_code} is now IN_PROGRESS. Live GPS tracking active.`);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to start route.');
    } finally {
      setLoading(false);
    }
  };

  const [optimizingRoute, setOptimizingRoute] = useState(false);
  const [driverObjective, setDriverObjective] = useState<'FASTEST' | 'SHORTEST'>('FASTEST');

  const handleOptimizeDriverRoute = async () => {
    if (!activeRoute) return;
    setOptimizingRoute(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.driverOptimize(activeRoute.id, {
        objective: driverObjective,
        expected_version_id: activeRoute.version_id,
      });
      setActiveRoute(updated);
      setBannerMsg(
        `Optimized pending stops (${driverObjective}): ${updated.total_distance_km.toFixed(1)} km · ~${updated.estimated_duration_min.toFixed(0)} min.`,
      );
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Could not re-optimize pending stops.');
    } finally {
      setOptimizingRoute(false);
    }
  };

  // Mark Stop Arrived
  const handleMarkArrived = async (stop: RouteStop) => {
    if (!activeRoute) return;
    try {
      const updated = await routeApi.updateStop(activeRoute.id, stop.id, {
        status: 'ARRIVED',
        latitude: currentCoords?.latitude || stop.latitude,
        longitude: currentCoords?.longitude || stop.longitude,
      });
      setActiveRoute(updated);
      setBannerMsg(`Arrived at Stop #${stop.sequence_order}: ${stop.location_name}`);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to mark stop as arrived.');
    }
  };

  // Mark Stop Failed
  const handleMarkFailed = async () => {
    if (!activeRoute || !failStop) return;
    try {
      const updated = await routeApi.updateStop(activeRoute.id, failStop.id, {
        status: 'FAILED',
        failure_reason: failReason,
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setActiveRoute(updated);
      setFailModalOpen(false);
      setFailStop(null);
      setBannerMsg(`Stop #${failStop.sequence_order} marked FAILED.`);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to mark stop failed.');
    }
  };

  // Canvas Signature Pad Helpers
  const initCanvas = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.lineWidth = 2.5;
    ctx.lineCap = 'round';
    ctx.strokeStyle = '#2b2118';
  }, []);

  useEffect(() => {
    if (podModalOpen) {
      setTimeout(initCanvas, 50);
    }
  }, [podModalOpen, initCanvas]);

  const startDrawing = (e: React.MouseEvent<HTMLCanvasElement> | React.TouchEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    isDrawingRef.current = true;
    hasSignatureRef.current = true;

    const rect = canvas.getBoundingClientRect();
    const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX;
    const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY;

    ctx.beginPath();
    ctx.moveTo(clientX - rect.left, clientY - rect.top);
  };

  const draw = (e: React.MouseEvent<HTMLCanvasElement> | React.TouchEvent<HTMLCanvasElement>) => {
    if (!isDrawingRef.current) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const rect = canvas.getBoundingClientRect();
    const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX;
    const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY;

    ctx.lineTo(clientX - rect.left, clientY - rect.top);
    ctx.stroke();
  };

  const stopDrawing = () => {
    isDrawingRef.current = false;
  };

  const clearSignature = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    hasSignatureRef.current = false;
  };

  // Open POD Modal
  const openPodModal = (stop: RouteStop) => {
    setPodStop(stop);
    setRecipientName(stop.receiver_name || '');
    setPodNotes('');
    setOtpCode('');
    setPhotoPreview(null);
    hasSignatureRef.current = false;
    setPodModalOpen(true);
  };

  // Photo Upload Handler
  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (ev) => {
        setPhotoPreview(ev.target?.result as string);
      };
      reader.readAsDataURL(file);
    }
  };

  // Submit Proof of Delivery
  const handleSubmitPod = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRoute || !podStop) return;

    setSubmittingPod(true);
    setErrorMsg(null);

    let signatureDataUrl: string | undefined = undefined;
    if (canvasRef.current && hasSignatureRef.current) {
      signatureDataUrl = canvasRef.current.toDataURL('image/png');
    }

    try {
      await routeApi.submitPod(activeRoute.id, podStop.id, {
        recipient_name: recipientName.trim(),
        signature_url: signatureDataUrl,
        photo_url: photoPreview || undefined,
        notes: podNotes.trim() || undefined,
        otp_code: otpCode.trim() || undefined,
      });

      setPodModalOpen(false);
      setPodStop(null);
      setBannerMsg(`Proof of Delivery submitted for Stop #${podStop.sequence_order}. Parcel marked DELIVERED.`);
      await loadDriverRoute();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to submit Proof of Delivery.');
    } finally {
      setSubmittingPod(false);
    }
  };

  const orderedStops = activeRoute
    ? [...activeRoute.stops].sort((a, b) => a.sequence_order - b.sequence_order)
    : [];

  const nextStop = orderedStops.find(
    (s) => s.status === 'PENDING' || s.status === 'EN_ROUTE' || s.status === 'ARRIVED'
  );

  return (
    <div className="min-h-screen bg-[var(--color-paper)] p-3 sm:p-6 space-y-5 max-w-7xl mx-auto pb-24">
      {/* Unified Role-Aware Header Card */}
      <div className="p-4 sm:p-5 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] shadow-card flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-full bg-[#030407] text-[#D4FF24] flex items-center justify-center font-bold shadow-xs">
            {activeRoute?.vehicle_type === 'BIKE' ? (
              <Bike className="w-5 h-5" />
            ) : (
              <Truck className="w-5 h-5" />
            )}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-heading font-bold text-lg text-[var(--color-ink)] leading-tight">
                {isSupervisor ? 'Agent Operations Control Center' : 'Field Agent & Driver Workspace'}
              </h1>
              <Badge status={user?.role || 'DELIVERY_AGENT'} variant="role" />
            </div>
            <p className="font-mono text-xs text-[var(--color-ink-2)] mt-0.5">
              {user?.full_name || 'Agent'}
              {activeRoute?.vehicle_number ? ` · ${activeRoute.vehicle_number}` : ''}
              {lastSyncedAt ? ` · Synced at ${lastSyncedAt}` : ''}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={opsLoading}
            onClick={() => {
              void loadOperationsData();
              if (!isSupervisor) void loadDriverRoute();
            }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-mono font-semibold border border-[var(--color-line)] bg-[var(--color-paper-2)] hover:bg-slate-200 transition cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${opsLoading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          {!isSupervisor && (
            <button
              type="button"
              onClick={() => setGpsActive(!gpsActive)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-mono font-bold border transition-colors cursor-pointer ${
                gpsActive
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                  : 'bg-stone-100 text-stone-500 border-stone-300'
              }`}
              title="Toggle GPS Telemetry stream"
            >
              <Radio className={`w-3.5 h-3.5 ${gpsActive ? 'text-emerald-600 animate-pulse' : ''}`} />
              {gpsActive ? 'GPS ON' : 'GPS OFF'}
            </button>
          )}
        </div>
      </div>

      {/* Role-Specific Segmented Navigation */}
      {isSupervisor ? (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {[
            { id: 'overview', label: 'Operations & Agent Roster' },
            { id: 'map', label: 'Live Fleet & Dispatch Map' },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSupervisorTab(tab.id as any)}
              className={`shrink-0 px-4 py-2 rounded-full text-xs font-bold border transition cursor-pointer ${
                supervisorTab === tab.id
                  ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
                  : 'bg-[var(--color-surface)] text-[var(--color-ink-2)] border-[var(--color-line)] hover:bg-[var(--color-paper-2)]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      ) : (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {[
            { id: 'workspace', label: 'Workspace, Offers & Pickups' },
            { id: 'navigation', label: 'Navigation & Stop POD' },
            { id: 'trips', label: `Linehaul Trips (${workspaceData?.transport_trips?.length ?? 0})` },
            { id: 'map', label: 'Live Operations Map' },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setAgentTab(tab.id as any)}
              className={`shrink-0 px-4 py-2 rounded-full text-xs font-bold border transition cursor-pointer ${
                agentTab === tab.id
                  ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
                  : 'bg-[var(--color-surface)] text-[var(--color-ink-2)] border-[var(--color-line)] hover:bg-[var(--color-paper-2)]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      )}

      {/* Banners */}
      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-300 text-rose-800 text-xs flex items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{errorMsg}</span>
          </div>
          <button onClick={() => setErrorMsg(null)} className="text-rose-500 hover:text-rose-700">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {bannerMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-300 text-emerald-800 text-xs flex items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
            <span>{bannerMsg}</span>
          </div>
          <button onClick={() => setBannerMsg(null)} className="text-emerald-500 hover:text-emerald-700">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {isSupervisor && (
        <>
          {supervisorTab === 'overview' && (
            <SupervisorOperationsView
              overview={overviewData}
              filters={supFilters}
              onChangeFilters={(next) => setSupFilters(next)}
              onRefresh={loadOperationsData}
              selectedOrganizationId={selectedOrganizationId ?? undefined}
            />
          )}
          {supervisorTab === 'map' && (
            <LiveOperationsMap
              mapData={liveMapData}
              loading={opsLoading}
              onRefresh={loadOperationsData}
              heightClassName="h-[520px]"
            />
          )}
        </>
      )}

      {!isSupervisor && agentTab === 'workspace' && (
        <>
          <AgentPersonalOverview
            workspace={workspaceData}
            currentCoords={currentCoords}
            onRefresh={async () => {
              await loadOperationsData();
              await loadDriverRoute();
            }}
          />
          <AgentOffersAndAssignments
            workspace={workspaceData}
            currentCoords={
              currentCoords
                ? {
                    latitude: currentCoords.latitude,
                    longitude: currentCoords.longitude,
                    accuracy: currentCoords.accuracy,
                  }
                : null
            }
            gpsWarning={gpsWarning}
            isOffline={isOffline || !isOnline}
            onRefresh={async () => {
              await loadOperationsData();
              await loadDriverRoute();
            }}
          />
          {/* Keep GPFD real-time SSE + Rapido panel integrated cleanly */}
          <GpfdAgentDispatchPanel
            onSyncCoords={(lat, lng) =>
              setCurrentCoords({
                latitude: lat,
                longitude: lng,
                accuracy: 10,
                speed: 0,
                lastPing: new Date().toLocaleTimeString(),
              })
            }
          />
          <RapidoPickupPanel
            currentCoords={currentCoords ? { latitude: currentCoords.latitude, longitude: currentCoords.longitude } : null}
            onSyncCoords={(lat, lng) =>
              setCurrentCoords({
                latitude: lat,
                longitude: lng,
                accuracy: 12,
                speed: 0,
                lastPing: new Date().toLocaleTimeString(),
              })
            }
          />
        </>
      )}

      {!isSupervisor && agentTab === 'trips' && (
        <TransportDriverTripsPanel
          workspace={workspaceData}
          currentCoords={currentCoords ? { latitude: currentCoords.latitude, longitude: currentCoords.longitude } : null}
          onRefresh={loadOperationsData}
        />
      )}

      {!isSupervisor && agentTab === 'map' && (
        <LiveOperationsMap
          mapData={liveMapData}
          loading={opsLoading}
          onRefresh={loadOperationsData}
          heightClassName="h-[500px]"
        />
      )}

      {!isSupervisor && agentTab === 'navigation' && (
        <>
          <AgentRouteWorkspace
            workspace={workspaceData}
            onRefresh={async () => {
              await loadOperationsData();
              await loadDriverRoute();
            }}
          />
          {/* GPS Status, Permission, Offline & Rerouting HUD */}
          {isOffline && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs font-medium">
              Offline Mode: Network unreachable. GPS updates will resume once connection restores.
            </div>
          )}
          {gpsWarning && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs font-medium">
              {gpsWarning}
            </div>
          )}
          {gpsActive && (
            <div className="px-3 py-2 rounded-xl bg-blue-50/70 border border-blue-200 text-blue-900 text-[11px]">
              Browser GPS active: Keep this screen unlocked and in the foreground while in transit; standard mobile browsers pause geolocation when backgrounded.
            </div>
          )}
          {reroutingNotice && (
            <div className="p-3 rounded-xl bg-[#e6f1f6] border border-[#2f6f8f] text-[#231c14] text-xs font-semibold">
              {reroutingNotice}
            </div>
          )}
          {currentCoords && (
            <div className="p-3 rounded-xl bg-[var(--color-paper-2)] border border-[var(--color-line)] text-xs font-mono space-y-1 text-[var(--color-ink-2)]">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1">
                  <Compass className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                  {currentCoords.latitude.toFixed(4)}, {currentCoords.longitude.toFixed(4)}
                </span>
                <span>Speed: {currentCoords.speed ? `${currentCoords.speed.toFixed(0)} km/h` : '0 km/h'}</span>
                <span>Last Sync: {currentCoords.lastPing}</span>
              </div>
              {navStats && (
                <div className="flex items-center justify-between text-[11px] pt-1 border-t border-[var(--color-line)]">
                  <span>Remaining: {navStats.remainingKm} km ({navStats.remainingMin} min)</span>
                  <span>Accuracy: ±{Math.round(currentCoords.accuracy || 0)}m</span>
                </div>
              )}
              <p className="text-[10px] font-sans text-[var(--color-ink-3)]">
                Browser GPS tracking may pause when the screen locks, permissions are revoked, or the tab is backgrounded.
              </p>
            </div>
          )}

          <StageNextActionWorkspace
            currentCoords={
              currentCoords
                ? {
                    latitude: currentCoords.latitude,
                    longitude: currentCoords.longitude,
                    accuracy: currentCoords.accuracy,
                    lastPing: currentCoords.lastPing,
                  }
                : null
            }
            gpsWarning={gpsWarning}
            isOffline={isOffline || !isOnline}
            onTaskUpdated={loadDriverRoute}
          />

          {(!isOnline || pendingOps.length > 0) && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-900">
              <span>
                {!isOnline
                  ? 'Weak/Offline Network: Custody & POD actions require server confirmation before finalization.'
                  : `${pendingOps.length} pending field operation(s) queued with idempotency protection.`}
              </span>
              {isOnline && pendingOps.length > 0 && (
                <button
                  type="button"
                  disabled={syncing}
                  onClick={() => flushQueue()}
                  className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer"
                >
                  {syncing ? 'Reconciling...' : 'Reconcile Pending Ops'}
                </button>
              )}
            </div>
          )}
        </>
      )}

      {/* No Active Route State (visible in Navigation & POD tab) */}
      {!isSupervisor && agentTab === 'navigation' && !loading && !activeRoute && (
        <div className="p-8 text-center bg-[var(--color-surface)] border border-[var(--color-line)] rounded-2xl shadow-card">
          <Navigation className="w-10 h-10 mx-auto text-[var(--color-accent)] opacity-40 mb-2" />
          <h2 className="font-heading font-semibold text-base text-[var(--color-ink)]">
            No Active Assigned Route
          </h2>
          <p className="text-xs text-[var(--color-ink-2)] mt-1">
            You do not currently have a dispatched route assigned. Please contact your branch manager.
          </p>
        </div>
      )}

      {/* Active Route Overview */}
      {!isSupervisor && agentTab === 'navigation' && activeRoute && (
        <>
          <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] shadow-card space-y-3">
            <div className="flex items-start justify-between">
              <div>
                <span className="font-mono text-[10px] tracking-wider uppercase font-bold text-[var(--color-ink-2)]">
                  ACTIVE ROUTE
                </span>
                <h2 className="font-heading font-bold text-xl text-[var(--color-ink)]">
                  {activeRoute.route_code}
                </h2>
                <p className="font-mono text-xs text-[var(--color-ink-2)] mt-0.5">
                  Vehicle: {activeRoute.vehicle_number || 'Unassigned'} •{' '}
                  {activeRoute.total_distance_km.toFixed(1)} km total • Est. ~{Math.round(activeRoute.estimated_duration_min)} min
                </p>
                {(activeRoute.eta_delay_minutes ?? 0) >= 15 && (
                  <p className="mt-1 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-mono font-bold bg-orange-100 text-orange-900 border border-orange-300">
                    Delay Warning: Route running +{Math.round(activeRoute.eta_delay_minutes ?? 0)} min behind schedule
                  </p>
                )}
              </div>

              <Badge status={activeRoute.status} variant="status" />
            </div>

            {activeRoute.status !== 'COMPLETED' && activeRoute.status !== 'CANCELLED' && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <select
                  aria-label="Driver route optimization objective"
                  value={driverObjective}
                  onChange={(e) => setDriverObjective(e.target.value as 'FASTEST' | 'SHORTEST')}
                  className="px-2.5 py-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper)] text-xs font-medium"
                >
                  <option value="FASTEST">Fastest ETA</option>
                  <option value="SHORTEST">Shortest Distance</option>
                </select>
                <button
                  type="button"
                  onClick={handleOptimizeDriverRoute}
                  disabled={optimizingRoute}
                  className="px-3.5 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>{optimizingRoute ? 'Optimizing...' : 'Optimize My Route'}</span>
                </button>
              </div>
            )}

            {/* If DISPATCHED, show Start Route Button */}
            {activeRoute.status === 'DISPATCHED' && (
              <button
                onClick={handleStartRoute}
                className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-heading font-bold text-sm shadow-md flex items-center justify-center gap-2 cursor-pointer transition-transform active:scale-98"
              >
                <Play className="w-4 h-4 fill-white" />
                Start Route Execution
              </button>
            )}

            {/* Progress Bar */}
            <div>
              <div className="flex justify-between text-xs font-mono text-[var(--color-ink-2)] mb-1">
                <span>Completed Stops</span>
                <span>
                  {activeRoute.completed_stops} / {activeRoute.total_stops}
                </span>
              </div>
              <div className="w-full h-2 rounded-full bg-[var(--color-line)] overflow-hidden">
                <div
                  className="h-full bg-[var(--color-accent)] transition-all duration-300"
                  style={{
                    width: `${
                      activeRoute.total_stops > 0
                        ? (activeRoute.completed_stops / activeRoute.total_stops) * 100
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>
          </div>

          {/* NEXT STOP HIGHLIGHT CARD */}
          {nextStop && (
            <div className="p-5 rounded-2xl bg-gradient-to-br from-[var(--color-surface)] to-[var(--color-paper-2)] border-2 border-[var(--color-accent)] shadow-pop space-y-4">
              <div className="flex items-start justify-between">
                <div>
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-[var(--color-accent)] text-white">
                    NEXT STOP #{nextStop.sequence_order}
                  </span>
                  <h3 className="font-heading font-bold text-lg text-[var(--color-ink)] mt-1.5">
                    {nextStop.location_name}
                  </h3>
                  <p className="text-xs text-[var(--color-ink-2)] mt-0.5 flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5 text-[var(--color-accent)] shrink-0" />
                    {nextStop.address || 'Address provided on manifest'}
                  </p>
                </div>

                <Badge status={nextStop.status} variant="status" />
              </div>

              {nextStop.tracking_number && (
                <div className="p-2.5 rounded-xl bg-[var(--color-paper)] border border-[var(--color-line)] text-xs font-mono flex items-center justify-between">
                  <span className="text-[var(--color-ink-2)]">AWB / Parcel:</span>
                  <span className="font-bold text-[var(--color-ink)]">{nextStop.tracking_number}</span>
                </div>
              )}

              {/* Action Buttons for Next Stop */}
              <div className="grid grid-cols-2 gap-2 pt-1">
                {/* External Turn-by-Turn GPS Navigation */}
                <a
                  href={`https://www.google.com/maps/dir/?api=1&destination=${nextStop.latitude},${nextStop.longitude}`}
                  target="_blank"
                  rel="noreferrer"
                  className="py-2.5 px-3 rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] hover:bg-[var(--color-paper)] text-[var(--color-ink)] text-xs font-bold font-heading flex items-center justify-center gap-1.5 shadow-xs"
                >
                  <ExternalLink className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                  Navigate
                </a>

                {/* Arrived Button */}
                {nextStop.status !== 'ARRIVED' ? (
                  <button
                    onClick={() => handleMarkArrived(nextStop)}
                    className="py-2.5 px-3 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold font-heading flex items-center justify-center gap-1.5 shadow-xs cursor-pointer"
                  >
                    <MapPin className="w-3.5 h-3.5" />
                    Mark Arrived
                  </button>
                ) : (
                  <button
                    disabled
                    className="py-2.5 px-3 rounded-xl bg-amber-100 text-amber-800 text-xs font-bold font-heading flex items-center justify-center gap-1.5 cursor-default"
                  >
                    <Check className="w-3.5 h-3.5" />
                    At Destination
                  </button>
                )}

                {/* Deliver (POD) Button */}
                <button
                  onClick={() => openPodModal(nextStop)}
                  className="py-2.5 px-3 rounded-xl bg-[var(--color-accent)] hover:opacity-95 text-white text-xs font-bold font-heading flex items-center justify-center gap-1.5 shadow-xs cursor-pointer"
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  Deliver (POD)
                </button>

                {/* Mark Failed Button */}
                <button
                  onClick={() => {
                    setFailStop(nextStop);
                    setFailModalOpen(true);
                  }}
                  className="py-2.5 px-3 rounded-xl border border-rose-300 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-bold font-heading flex items-center justify-center gap-1.5 shadow-xs cursor-pointer"
                >
                  <AlertCircle className="w-3.5 h-3.5" />
                  Mark Failed
                </button>
              </div>
            </div>
          )}

          {/* All Route Stops Itinerary */}
          <div className="space-y-2.5">
            <h3 className="font-heading font-semibold text-sm text-[var(--color-ink)] px-1">
              Route Itinerary ({orderedStops.length} stops)
            </h3>

            <div className="space-y-2">
              {orderedStops.map((stop) => {
                const isNext = nextStop?.id === stop.id;
                const isDone = stop.status === 'COMPLETED';
                const isFail = stop.status === 'FAILED';

                return (
                  <div
                    key={stop.id}
                    className={`p-3 rounded-xl border transition-colors flex items-center justify-between gap-3 ${
                      isNext
                        ? 'border-[var(--color-accent)] bg-[var(--color-surface)] shadow-xs'
                        : isDone
                        ? 'border-emerald-200 bg-emerald-50/50 opacity-80'
                        : isFail
                        ? 'border-rose-200 bg-rose-50/50 opacity-80'
                        : 'border-[var(--color-line)] bg-[var(--color-surface)]/70'
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-mono font-bold shrink-0 ${
                          isDone
                            ? 'bg-emerald-600 text-white'
                            : isFail
                            ? 'bg-rose-600 text-white'
                            : isNext
                            ? 'bg-[var(--color-accent)] text-white'
                            : 'bg-[var(--color-paper-2)] text-[var(--color-ink-2)]'
                        }`}
                      >
                        {stop.sequence_order}
                      </div>

                      <div className="min-w-0 truncate">
                        <h4 className="font-heading font-medium text-xs text-[var(--color-ink)] truncate">
                          {stop.location_name}
                        </h4>
                        <p className="font-mono text-[10px] text-[var(--color-ink-2)] truncate">
                          {stop.address || 'Address on parcel'}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <Badge status={stop.status} variant="status" />

                      {!isDone && !isFail && !isNext && (
                        <button
                          onClick={() => openPodModal(stop)}
                          className="px-2 py-1 rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)] text-[10px] font-bold text-[var(--color-ink)] hover:border-[var(--color-accent)]"
                        >
                          POD
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}

      {!isSupervisor && <AgentCashCodPanel />}

      <Modal
        isOpen={podModalOpen}
        onClose={() => setPodModalOpen(false)}
        title={`Proof of Delivery — Stop #${podStop?.sequence_order ?? ''}`}
        maxWidth="md"
      >
        <form onSubmit={handleSubmitPod} className="space-y-4">
          <p className="text-xs text-[var(--color-ink-2)]">
            Capture recipient identity, digital signature, and optional photo confirmation.
          </p>

          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Recipient Name *
            </label>
            <input
              type="text"
              required
              value={recipientName}
              onChange={(e) => setRecipientName(e.target.value)}
              placeholder="e.g. Kavita Rao / Security Desk"
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            />
          </div>

          {/* HTML5 Digital Signature Canvas */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-semibold text-[var(--color-ink)] flex items-center gap-1.5">
                <PenTool className="w-3.5 h-3.5 text-[var(--color-accent)]" />
                Customer Digital Signature
              </label>
              <button
                type="button"
                onClick={clearSignature}
                className="text-[11px] font-mono text-[var(--color-accent)] hover:underline flex items-center gap-1"
              >
                <RotateCcw className="w-3 h-3" /> Clear
              </button>
            </div>
            <div className="border border-[var(--color-line)] rounded-xl overflow-hidden bg-white shadow-inner">
              <canvas
                ref={canvasRef}
                width={360}
                height={130}
                onMouseDown={startDrawing}
                onMouseMove={draw}
                onMouseUp={stopDrawing}
                onMouseLeave={stopDrawing}
                onTouchStart={startDrawing}
                onTouchMove={draw}
                onTouchEnd={stopDrawing}
                className="w-full h-32 touch-none cursor-crosshair bg-stone-50/50"
              />
            </div>
          </div>

          {/* Delivery Photo Attachment */}
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1 flex items-center gap-1.5">
              <Camera className="w-3.5 h-3.5 text-blue-600" />
              Delivery Confirmation Photo (Optional)
            </label>
            <input
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handlePhotoSelect}
              className="w-full text-xs text-[var(--color-ink-2)] file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:border-[var(--color-line)] file:bg-[var(--color-surface)] file:text-xs file:font-bold file:text-[var(--color-ink)] hover:file:bg-[var(--color-paper-2)]"
            />
            {photoPreview && (
              <div className="mt-2 relative inline-block">
                <img
                  src={photoPreview}
                  alt="Delivery Proof"
                  className="w-20 h-20 object-cover rounded-lg border border-[var(--color-line)] shadow-xs"
                />
                <button
                  type="button"
                  onClick={() => setPhotoPreview(null)}
                  className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-rose-600 text-white flex items-center justify-center text-xs shadow-xs"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            )}
          </div>

          {/* OTP Input (Optional) */}
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Customer Delivery OTP (Optional)
            </label>
            <input
              type="text"
              maxLength={6}
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
              placeholder="e.g. 562189"
              className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            />
          </div>

          {/* Driver Delivery Notes */}
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Delivery Notes (Optional)
            </label>
            <textarea
              rows={2}
              value={podNotes}
              onChange={(e) => setPodNotes(e.target.value)}
              placeholder="e.g. Handed to security guard at reception desk"
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-[var(--color-line)]">
            <button
              type="button"
              onClick={() => setPodModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submittingPod || !recipientName.trim()}
              className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 disabled:opacity-50 flex items-center gap-1.5"
            >
              <CheckCircle2 className="w-4 h-4" />
              {submittingPod ? 'Submitting...' : 'Confirm Delivery'}
            </button>
          </div>
        </form>
      </Modal>

      {/* MARK FAILED MODAL */}
      <Modal
        isOpen={failModalOpen}
        onClose={() => setFailModalOpen(false)}
        title={`Mark Stop #${failStop?.sequence_order ?? ''} Failed`}
        maxWidth="sm"
      >
        <div className="space-y-4">
          <p className="text-xs text-[var(--color-ink-2)]">
            Select failure reason for stop {failStop?.location_name}.
          </p>

          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Failure Reason *
            </label>
            <select
              value={failReason}
              onChange={(e) => setFailReason(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            >
              <option value="Customer unavailable">Customer unavailable / Premises locked</option>
              <option value="Incorrect address or phone">Incorrect address or phone unreachable</option>
              <option value="Customer refused delivery">Customer refused delivery</option>
              <option value="Security restriction / Gate pass denied">Security restriction / Gate pass denied</option>
              <option value="Bad weather or road closed">Bad weather or road closed</option>
            </select>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-[var(--color-line)]">
            <button
              type="button"
              onClick={() => setFailModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleMarkFailed}
              className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-bold hover:bg-rose-700"
            >
              Mark Stop Failed
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
