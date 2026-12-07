import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  Compass,
  MapPin,
  Navigation,
  Phone,
  Power,
  Radio,
  RotateCcw,
  ShieldCheck,
  Truck,
  X,
} from 'lucide-react';
import { gpfdDispatchApi, geographyApi } from '../api';
import { formatApiError } from '../api/client';
import { useEventStream } from '../hooks/useEventStream';
import { TamilNaduMap } from './TamilNaduMap';

interface GpfdAgentDispatchPanelProps {
  onSyncCoords?: (lat: number, lng: number) => void;
}

const AVAILABILITY_OPTIONS = [
  { value: 'AVAILABLE', label: 'Available', pill: 'bg-emerald-100 text-emerald-800 border-emerald-300' },
  { value: 'ON_BREAK', label: 'On Break', pill: 'bg-amber-100 text-amber-800 border-amber-300' },
  { value: 'BUSY', label: 'Busy', pill: 'bg-slate-200 text-slate-800 border-slate-300' },
  { value: 'UNAVAILABLE', label: 'Unavailable', pill: 'bg-slate-200 text-slate-800 border-slate-300' },
  { value: 'OFFLINE', label: 'Offline', pill: 'bg-rose-100 text-rose-800 border-rose-300' },
];

const DECLINE_REASONS = [
  'Unable to collect',
  'Vehicle unavailable',
  'Shift ending',
  'Pickup time unsuitable',
  'Other',
];

export const GpfdAgentDispatchPanel: React.FC<GpfdAgentDispatchPanelProps> = ({ onSyncCoords }) => {
  const [presence, setPresence] = useState<any>(null);
  const [offers, setOffers] = useState<any[]>([]);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [declineReasons, setDeclineReasons] = useState<Record<number, string>>({});
  const [optimizedRoutePreview, setOptimizedRoutePreview] = useState<any>(null);
  const [optimizingId, setOptimizingId] = useState<number | null>(null);
  const [navStartedId, setNavStartedId] = useState<number | null>(null);
  const [demoLat, setDemoLat] = useState('13.0827');
  const [demoLng, setDemoLng] = useState('80.2707');
  const [soundEnabled, setSoundEnabled] = useState(false);
  const gpsHeartbeatRef = useRef<any>(null);
  const presenceSeqRef = useRef(0);

  const loadDispatchState = useCallback(async () => {
    const seq = ++presenceSeqRef.current;
    try {
      const [availRes, offersRes] = await Promise.all([
        gpfdDispatchApi.getMyAvailability().catch(() => null),
        gpfdDispatchApi.getMyOffers(true).catch(() => ({ offers: [] })),
      ]);
      if (availRes && seq === presenceSeqRef.current) setPresence(availRes);
      if (offersRes?.offers) setOffers(offersRes.offers);
    } catch {
      // ignore initial transition
    }
  }, []);

  useEffect(() => {
    loadDispatchState();
    geographyApi?.getTamilNaduBoundary?.()?.then(setBoundaryGeoJson).catch(() => {});
  }, [loadDispatchState]);

  const { status: sseStatus, reconnect: reconnectStream } = useEventStream('/agents/me/stream', {
    enabled: true,
    useStreamToken: true,
    fallbackPollingIntervalMs: 8000,
    onPollFallback: loadDispatchState,
    onMessage: (evt) => {
      const evType = evt?.event_type || evt?.type || '';
      if (evType.startsWith('dispatch.')) {
        if (evType === 'dispatch.offer.created' && soundEnabled && typeof window !== 'undefined' && 'AudioContext' in window) {
          try {
            const ctx = new AudioContext();
            const osc = ctx.createOscillator();
            osc.frequency.value = 660;
            osc.connect(ctx.destination);
            osc.start();
            osc.stop(ctx.currentTime + 0.12);
          } catch {
            // browser blocked audio without gesture
          }
        }
        loadDispatchState();
      }
    },
  });

  // Periodic pre-assignment GPS heartbeat (15-20s) strictly while AVAILABLE
  useEffect(() => {
    if (gpsHeartbeatRef.current) {
      clearInterval(gpsHeartbeatRef.current);
      gpsHeartbeatRef.current = null;
    }
    if (!presence || presence.availability_state !== 'AVAILABLE') {
      return;
    }
    const pushDeviceGps = () => {
      if (typeof navigator === 'undefined' || !('geolocation' in navigator)) return;
      navigator.geolocation.getCurrentPosition(
        async (pos) => {
          const seq = ++presenceSeqRef.current;
          try {
            const updated = await gpfdDispatchApi.updateMyLocation({
              latitude: pos.coords.latitude,
              longitude: pos.coords.longitude,
              accuracy_m: pos.coords.accuracy || 15,
              heading_deg: pos.coords.heading ?? undefined,
              speed_kmh: pos.coords.speed != null ? pos.coords.speed * 3.6 : undefined,
              device_timestamp: new Date().toISOString(),
              location_source: 'BROWSER_GPS',
              is_simulated: false,
            });
            if (seq === presenceSeqRef.current) {
              setPresence(updated);
            }
            onSyncCoords?.(pos.coords.latitude, pos.coords.longitude);
          } catch {
            // stay silent if backgrounded or outside TN
          }
        },
        () => {},
        { enableHighAccuracy: true, maximumAge: 10000, timeout: 8000 },
      );
    };
    gpsHeartbeatRef.current = setInterval(pushDeviceGps, 20000);
    return () => {
      if (gpsHeartbeatRef.current) clearInterval(gpsHeartbeatRef.current);
    };
  }, [presence?.availability_state, onSyncCoords]);

  // Accessible 1s countdown ticker for PENDING offers
  useEffect(() => {
    const hasPending = offers.some((o) => o.offer_status === 'PENDING' && o.seconds_remaining > 0);
    if (!hasPending) return;
    const t = setInterval(() => {
      setOffers((prev) =>
        prev.map((o) =>
          o.offer_status === 'PENDING' && o.seconds_remaining > 0
            ? { ...o, seconds_remaining: o.seconds_remaining - 1 }
            : o,
        ),
      );
    }, 1000);
    return () => clearInterval(t);
  }, [offers]);

  const handleStateChange = async (nextState: string) => {
    const seq = ++presenceSeqRef.current;
    setLoading(true);
    setErrorMsg(null);
    try {
      const updated = await gpfdDispatchApi.setMyAvailability({
        availability_state: nextState,
      });
      if (seq === presenceSeqRef.current) {
        setPresence(updated);
      }
      setStatusBanner(
        nextState === 'AVAILABLE'
          ? 'Operational status set to AVAILABLE. Real-time GPS & GPFD pickup offers active.'
          : `Operational status set to ${nextState}. Background tracking paused.`,
      );
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to update operational availability.'));
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitDemoCoords = async (e: React.FormEvent) => {
    e.preventDefault();
    const seq = ++presenceSeqRef.current;
    setLoading(true);
    setErrorMsg(null);
    try {
      const lat = Number(demoLat);
      const lng = Number(demoLng);
      const updated = await gpfdDispatchApi.updateMyLocation({
        latitude: lat,
        longitude: lng,
        accuracy_m: 10.0,
        device_timestamp: new Date().toISOString(),
        location_source: 'DEMO_GPS_CONTROL',
        is_simulated: true,
      });
      if (seq === presenceSeqRef.current) {
        setPresence(updated);
      }
      onSyncCoords?.(lat, lng);
      setStatusBanner(`Demonstration GPS presence synced (${lat.toFixed(4)}, ${lng.toFixed(4)}).`);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to submit GPS presence.'));
    } finally {
      setLoading(false);
    }
  };

  const handleAccept = async (offerId: number) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await gpfdDispatchApi.acceptOffer(offerId);
      setStatusBanner(res.message || 'Acceptance received. Waiting for assignment confirmation.');
      await loadDispatchState();
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to accept offer.'));
      await loadDispatchState();
    } finally {
      setLoading(false);
    }
  };

  const handleDecline = async (offerId: number) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      await gpfdDispatchApi.declineOffer(offerId, declineReasons[offerId] || 'Unable to collect');
      setStatusBanner('Offer declined cleanly (no fairness penalty applied).');
      await loadDispatchState();
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to decline offer.'));
    } finally {
      setLoading(false);
    }
  };

  const handleOptimizePickupRoute = async (assignmentId: number, objective: 'FASTEST' | 'SHORTEST' = 'FASTEST') => {
    setOptimizingId(assignmentId);
    setErrorMsg(null);
    try {
      const res = await gpfdDispatchApi.optimizePickupRoute(assignmentId, objective);
      setOptimizedRoutePreview(res);
      setStatusBanner(`Pickup route optimized for ${res.tracking_number} (${objective}).`);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to optimize pickup route.'));
    } finally {
      setOptimizingId(null);
    }
  };

  const currentState = presence?.availability_state || 'OFFLINE';
  const activeOffers = offers.filter((o) =>
    ['PENDING', 'ACCEPTED_PENDING_CONFIRMATION', 'SELECTED', 'NOT_SELECTED', 'EXPIRED', 'REVOKED'].includes(
      o.offer_status,
    ),
  );

  return (
    <div className="p-4 sm:p-5 rounded-2xl bg-[var(--color-surface)] border border-[#1558C9]/30 shadow-card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--color-line)] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4 text-[#1558C9]" />
            <h2 className="font-heading font-bold text-base text-[var(--color-ink)]">
              GPFD Intelligent Pickup Dispatch
            </h2>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold border ${
                sseStatus === 'LIVE'
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border-amber-200'
              }`}
            >
              SSE {sseStatus}
            </span>
          </div>
          <p className="text-xs text-[var(--color-ink-2)] mt-0.5">
            Real-time 1 km proximity offers, fair multi-criteria selection, and pickup navigation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setSoundEnabled((s) => !s)}
            className="px-2.5 py-1.5 rounded-lg border border-[var(--color-line)] text-[11px] font-medium cursor-pointer"
          >
            {soundEnabled ? 'Alerts: Sound On' : 'Alerts: Silent'}
          </button>
          <button
            type="button"
            onClick={() => {
              reconnectStream();
              loadDispatchState();
            }}
            className="px-2.5 py-1.5 rounded-lg border border-[var(--color-line)] text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" /> Sync Offers
          </button>
        </div>
      </div>

      {statusBanner && (
        <div role="status" className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between items-center">
          <span>{statusBanner}</span>
          <button type="button" onClick={() => setStatusBanner(null)} className="underline ml-2 cursor-pointer">
            Dismiss
          </button>
        </div>
      )}
      {errorMsg && (
        <div role="alert" className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Agent Operational Availability & Pre-Assignment GPS Presence */}
      <div className="p-3.5 rounded-xl bg-[var(--color-paper)] border border-[var(--color-line)] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-[var(--color-ink)]">
            <Power className="w-4 h-4 text-[#1558C9]" />
            <span>Operational Availability:</span>
            <span className="font-mono px-2 py-0.5 rounded-full bg-slate-900 text-[#D4FF24] text-[11px]">
              {currentState}
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {AVAILABILITY_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                disabled={loading}
                onClick={() => handleStateChange(opt.value)}
                aria-pressed={currentState === opt.value}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border cursor-pointer transition-all ${
                  currentState === opt.value
                    ? `${opt.pill} ring-2 ring-[#1558C9]/30`
                    : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* GPS Presence & Explicit Demonstration GPS Tool (hidden in strict prod builds) */}
        {(import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEMO_FEATURES === 'true') && (
        <form onSubmit={handleSubmitDemoCoords} className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end pt-2 border-t border-[var(--color-line)] text-[11px]">
          <div className="sm:col-span-4">
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
              Presence Latitude (TN)
            </label>
            <input
              type="number"
              step="0.0001"
              aria-label="Presence Latitude"
              value={demoLat}
              onChange={(e) => setDemoLat(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 font-mono text-xs bg-white"
            />
          </div>
          <div className="sm:col-span-4">
            <label className="block text-[10px] font-mono uppercase text-slate-500 mb-1">
              Presence Longitude (TN)
            </label>
            <input
              type="number"
              step="0.0001"
              aria-label="Presence Longitude"
              value={demoLng}
              onChange={(e) => setDemoLng(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 font-mono text-xs bg-white"
            />
          </div>
          <div className="sm:col-span-4">
            <button
              type="submit"
              disabled={loading || currentState === 'OFFLINE'}
              className="w-full py-1.5 px-3 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-semibold text-xs inline-flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Compass className="w-3.5 h-3.5" />
              <span>Update GPS Presence</span>
            </button>
          </div>
        </form>
        )}

        {presence?.stats && (
          <div className="flex flex-wrap gap-3 text-[11px] font-mono text-slate-600 pt-1">
            <span>Wait Credit: {Math.round(presence.stats.available_waiting_seconds / 60)} min</span>
            <span>24h Confirmed: {presence.stats.recent_confirmed_assignments}</span>
            <span>Active Tasks: {presence.active_task_count}/{presence.max_concurrent_tasks}</span>
            {presence.vehicle_number && <span>Vehicle: {presence.vehicle_number}</span>}
          </div>
        )}
      </div>

      {/* Offer Queue */}
      {activeOffers.length === 0 ? (
        <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 text-center text-xs text-slate-500">
          {currentState === 'AVAILABLE'
            ? 'Listening for incoming 1 km proximity pickup offers via SSE...'
            : 'Switch operational availability to AVAILABLE to receive nearby pickup offers.'}
        </div>
      ) : (
        <div className="space-y-3">
          {activeOffers.map((off) => {
            const isPending = off.offer_status === 'PENDING';
            const isWaitingConfirm = off.offer_status === 'ACCEPTED_PENDING_CONFIRMATION';
            const isSelected = off.offer_status === 'SELECTED';
            const isNotSelected = off.offer_status === 'NOT_SELECTED';
            const isExpired = off.offer_status === 'EXPIRED';
            const isRevoked = off.offer_status === 'REVOKED';

            return (
              <div
                key={off.offer_id}
                className={`p-4 rounded-xl border space-y-3 ${
                  isSelected
                    ? 'bg-emerald-50/70 border-emerald-300'
                    : isWaitingConfirm
                      ? 'bg-blue-50/70 border-blue-300'
                      : isPending
                        ? 'bg-white border-[#1558C9] shadow-xs'
                        : 'bg-slate-50 border-slate-200 opacity-85'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-slate-900">
                        {isSelected ? 'Assignment Confirmed' : 'New Pickup Request'}
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-slate-900 text-white font-mono text-[10px]">
                        {off.company_name}
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono text-[10px]">
                        Wave #{off.wave_number}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 mt-1 inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5 text-[#1558C9]" />
                      <span>{off.sender_address || off.pickup_area}</span>
                    </p>
                  </div>

                  {isPending && (
                    <div
                      aria-live="polite"
                      className="px-3 py-1 rounded-full bg-amber-100 border border-amber-300 text-amber-900 font-mono font-bold text-xs inline-flex items-center gap-1"
                    >
                      <Clock className="w-3.5 h-3.5" />
                      <span>{off.seconds_remaining}s</span>
                    </div>
                  )}
                  {isWaitingConfirm && (
                    <span className="px-3 py-1 rounded-full bg-blue-100 border border-blue-300 text-blue-900 font-semibold text-xs">
                      Waiting Confirmation
                    </span>
                  )}
                  {isSelected && (
                    <span className="px-3 py-1 rounded-full bg-emerald-600 text-white font-semibold text-xs inline-flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Confirmed
                    </span>
                  )}
                  {isNotSelected && (
                    <span className="px-3 py-1 rounded-full bg-slate-200 text-slate-700 font-semibold text-xs">
                      Not Selected
                    </span>
                  )}
                  {isExpired && (
                    <span className="px-3 py-1 rounded-full bg-rose-100 text-rose-800 font-semibold text-xs">
                      Offer Expired
                    </span>
                  )}
                  {isRevoked && (
                    <span className="px-3 py-1 rounded-full bg-rose-100 text-rose-800 font-semibold text-xs">
                      Order Cancelled
                    </span>
                  )}
                </div>

                {/* Offer Specs */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono text-slate-700 bg-white/70 p-2.5 rounded-lg border border-slate-200/70">
                  <div>
                    <span className="text-slate-400 block">Proximity</span>
                    <span>{Math.round(off.straight_line_distance_m || 0)} m straight</span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Road Pickup</span>
                    <span>
                      {off.road_distance_m ? `${(off.road_distance_m / 1000).toFixed(2)} km` : 'Est.'} ·{' '}
                      {off.pickup_eta_seconds ? `${Math.round(off.pickup_eta_seconds / 60)} min` : '—'}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Payload / Class</span>
                    <span>
                      {off.weight_kg} kg · {off.parcel_category || 'Standard'}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Vehicle Required</span>
                    <span>{off.required_vehicle_type || 'Any Fleet'}</span>
                  </div>
                </div>

                {isWaitingConfirm && (
                  <p className="text-xs font-medium text-blue-800">
                    Acceptance received. Waiting for assignment confirmation.
                  </p>
                )}

                {isNotSelected && (
                  <p className="text-xs font-medium text-slate-700">
                    This pickup was assigned to another eligible agent. You remain available for the next wave.
                  </p>
                )}

                {isPending && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={loading || off.seconds_remaining <= 0}
                      onClick={() => handleAccept(off.offer_id)}
                      className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-bold text-xs inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                    >
                      <Check className="w-4 h-4" />
                      <span>ACCEPT</span>
                    </button>
                    <select
                      aria-label="Decline reason"
                      value={declineReasons[off.offer_id] || 'Unable to collect'}
                      onChange={(e) => setDeclineReasons({ ...declineReasons, [off.offer_id]: e.target.value })}
                      className="px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-xs"
                    >
                      {DECLINE_REASONS.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => handleDecline(off.offer_id)}
                      className="px-4 py-2 rounded-lg border border-rose-300 text-rose-700 hover:bg-rose-50 font-semibold text-xs inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                    >
                      <X className="w-4 h-4" />
                      <span>DECLINE</span>
                    </button>
                  </div>
                )}

                {isSelected && (
                  <div className="space-y-3 pt-2 border-t border-emerald-200">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs text-slate-800">
                      <div className="inline-flex items-center gap-1.5">
                        <ShieldCheck className="w-4 h-4 text-emerald-700" />
                        <span>Consignor: {off.sender_name}</span>
                      </div>
                      <div className="inline-flex items-center gap-1.5 font-mono">
                        <Phone className="w-4 h-4 text-emerald-700" />
                        <span>{off.sender_phone}</span>
                      </div>
                      <div className="inline-flex items-center gap-1.5 font-mono">
                        <Truck className="w-4 h-4 text-emerald-700" />
                        <span>Vehicle: {off.vehicle_number || 'Assigned Fleet'}</span>
                      </div>
                    </div>

                    {off.confirmed_assignment_id && (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={optimizingId === off.confirmed_assignment_id}
                          onClick={() => handleOptimizePickupRoute(off.confirmed_assignment_id, 'FASTEST')}
                          className="px-3.5 py-2 rounded-lg bg-[#030407] text-[#D4FF24] font-semibold text-xs inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Navigation className="w-3.5 h-3.5" />
                          <span>
                            {optimizingId === off.confirmed_assignment_id ? 'Optimizing...' : 'Optimize Pickup Route'}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setNavStartedId(off.confirmed_assignment_id)}
                          className="px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs inline-flex items-center gap-1.5 cursor-pointer"
                        >
                          <Compass className="w-3.5 h-3.5" />
                          <span>
                            {navStartedId === off.confirmed_assignment_id ? 'Navigation Active' : 'Start Navigation'}
                          </span>
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Optimized Pickup Route Preview & Turn-by-Turn Instructions */}
      {optimizedRoutePreview && (
        <div className="p-4 rounded-xl bg-white border border-slate-200 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Pickup Navigation Route ({optimizedRoutePreview.tracking_number})
            </h3>
            <button
              type="button"
              onClick={() => setOptimizedRoutePreview(null)}
              className="text-xs text-slate-500 underline cursor-pointer"
            >
              Close Map
            </button>
          </div>
          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            pickupPin={{
              latitude: optimizedRoutePreview.pickup_stop.latitude,
              longitude: optimizedRoutePreview.pickup_stop.longitude,
              label: `Pickup: ${optimizedRoutePreview.pickup_stop.label}`,
            }}
            dropPin={{
              latitude: optimizedRoutePreview.branch_stop.latitude,
              longitude: optimizedRoutePreview.branch_stop.longitude,
              label: `Branch: ${optimizedRoutePreview.branch_stop.branch_name}`,
            }}
            alternatives={optimizedRoutePreview.to_pickup_alternatives || []}
            primaryGeometry={optimizedRoutePreview.to_pickup_alternatives?.[0]?.geometry}
            heightClassName="h-[240px]"
          />
        </div>
      )}
    </div>
  );
};
