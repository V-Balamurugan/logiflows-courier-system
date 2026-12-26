import React, { useState } from 'react';
import {
  AlertTriangle,
  Compass,
  MapPin,
  Navigation,
  Radio,
  RefreshCw,
  Route as RouteIcon,
} from 'lucide-react';
import { lifecycleApi, routeApi } from '../api';
import { formatApiError } from '../api/client';
import { LeafletMap } from './LeafletMap';

interface LiveNavigationPanelProps {
  trackingNumber: string;
  activeRoute: any;
  destinationLabel: string;
  destinationAddress?: string | null;
  destinationLat?: number | null;
  destinationLng?: number | null;
  currentCoords?: {
    latitude: number;
    longitude: number;
    accuracy?: number;
    lastPing?: string;
  } | null;
  gpsWarning?: string | null;
  isOffline?: boolean;
  onArrivalConfirm?: () => void;
  arrivalCtaLabel?: string;
  arrivalBusy?: boolean;
  onRouteRefreshed?: () => void;
}

const EXCEPTION_OPTIONS = [
  { value: 'SENDER_UNAVAILABLE', label: 'Sender unavailable' },
  { value: 'INCORRECT_PARCEL_QR', label: 'Incorrect / unreadable parcel QR' },
  { value: 'DAMAGED_PARCEL', label: 'Damaged parcel packaging' },
  { value: 'GPS_PERMISSION_DENIED', label: 'GPS unavailable / permission denied' },
  { value: 'ROUTE_CALCULATION_FAILURE', label: 'Road closure / route blocked' },
  { value: 'VEHICLE_BREAKDOWN', label: 'Vehicle breakdown' },
  { value: 'BRANCH_CLOSED', label: 'Branch gate closed' },
  { value: 'RECEIVER_UNAVAILABLE', label: 'Receiver unavailable' },
  { value: 'INTERNET_INTERRUPTED', label: 'Weak mobile signal / connectivity' },
];

export const LiveNavigationPanel: React.FC<LiveNavigationPanelProps> = ({
  trackingNumber,
  activeRoute,
  destinationLabel,
  destinationAddress,
  destinationLat,
  destinationLng,
  currentCoords,
  gpsWarning,
  isOffline,
  onArrivalConfirm,
  arrivalCtaLabel,
  arrivalBusy,
  onRouteRefreshed,
}) => {
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const [issueOpen, setIssueOpen] = useState(false);
  const [excType, setExcType] = useState('ROUTE_CALCULATION_FAILURE');
  const [excNotes, setExcNotes] = useState('');
  const [navNotice, setNavNotice] = useState<string | null>(null);
  const [navError, setNavError] = useState<string | null>(null);

  const alternatives: any[] = activeRoute?.alternatives || [];
  const chosenAlt = alternatives[selectedAltIdx] || null;
  const polyline: [number, number][] =
    chosenAlt?.geometry?.length >= 2
      ? chosenAlt.geometry
      : activeRoute?.geometry_points || [];
  const steps: any[] = activeRoute?.steps || [];
  const nextStep = steps[1] || steps[0] || null;

  const remKm =
    chosenAlt?.distance_km ?? activeRoute?.remaining_distance_km ?? activeRoute?.total_distance_km ?? 0;
  const remMin =
    chosenAlt?.duration_min ?? activeRoute?.remaining_duration_min ?? activeRoute?.estimated_duration_min ?? 0;
  const progressPct = Number(activeRoute?.route_progress_pct || 0);

  const handleRetryCalculation = async () => {
    setRetrying(true);
    setNavError(null);
    setNavNotice(null);
    try {
      if (activeRoute?.route_id) {
        await routeApi.reroute(activeRoute.route_id, {
          origin_latitude: currentCoords?.latitude,
          origin_longitude: currentCoords?.longitude,
          reason: 'Driver requested route recalculation',
        });
      }
      setNavNotice('Road route recalculated from your latest GPS coordinates.');
      onRouteRefreshed?.();
    } catch (err: any) {
      setNavError(formatApiError(err, 'Route recalculation unavailable; keeping valid route and custody.'));
    } finally {
      setRetrying(false);
    }
  };

  const handleReportIssue = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!excNotes.trim()) return;
    setNavError(null);
    setNavNotice(null);
    try {
      await lifecycleApi.reportException(trackingNumber, {
        exception_type: excType,
        description: excNotes.trim(),
        latitude: currentCoords?.latitude,
        longitude: currentCoords?.longitude,
      });
      setNavNotice('Delivery issue reported to your branch team while keeping your parcel custody safe.');
      setExcNotes('');
      setIssueOpen(false);
    } catch (err: any) {
      setNavError(formatApiError(err, 'Could not log delivery issue.'));
    }
  };

  return (
    <div className="rounded-2xl bg-[#030407] text-white border border-slate-800 shadow-lg overflow-hidden space-y-3 p-4 transition-all motion-reduce:transition-none">
      {/* Turn-by-Turn Guidance Header */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#1558C9] text-white text-[10px] font-mono font-bold uppercase tracking-wider">
              <Navigation className="w-3 h-3" />
              Live Navigation
            </span>
            {activeRoute?.route_code && (
              <span className="text-[11px] font-mono text-slate-400">{activeRoute.route_code}</span>
            )}
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
              No live traffic feed
            </span>
          </div>
          <h4 className="text-sm font-bold text-[#D4FF24] flex items-center gap-1.5">
            <Compass className="w-4 h-4 shrink-0" />
            <span>{activeRoute?.next_turn_instruction || nextStep?.instruction || `Proceed toward ${destinationLabel}`}</span>
          </h4>
          <p className="text-xs text-slate-300 flex items-center gap-1">
            <MapPin className="w-3.5 h-3.5 text-[#1558C9] shrink-0" />
            Destination: <strong className="text-white">{destinationLabel}</strong>
            {destinationAddress ? ` · ${destinationAddress}` : ''}
          </p>
        </div>

        <div className="text-right font-mono">
          <div className="text-lg font-black text-[#D4FF24]">{Number(remKm).toFixed(1)} km</div>
          <div className="text-xs text-slate-300">~{Math.round(Number(remMin))} min remaining</div>
          {activeRoute?.current_eta_ist && (
            <div className="text-[10px] text-slate-400">
              ETA: {new Date(activeRoute.current_eta_ist).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </div>
          )}
        </div>
      </div>

      {/* Route progress bar & GPS health strip */}
      <div className="space-y-1.5">
        <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div
            className="h-full bg-[#1558C9] transition-all duration-300 motion-reduce:transition-none"
            style={{ width: `${Math.max(8, Math.min(100, progressPct))}%` }}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-400">
          <span className="flex items-center gap-1">
            <Radio className={`w-3 h-3 ${currentCoords ? 'text-[#D4FF24]' : 'text-amber-400'}`} />
            {currentCoords
              ? `GPS: ${currentCoords.latitude.toFixed(4)}, ${currentCoords.longitude.toFixed(4)} (±${Math.round(currentCoords.accuracy || 15)}m)`
              : 'GPS signal waiting'}
          </span>
          <span>
            {currentCoords?.lastPing ? `Updated: ${currentCoords.lastPing}` : activeRoute?.current_direction || 'Route active'}
          </span>
        </div>
      </div>

      {(isOffline || gpsWarning || navError || navNotice) && (
        <div className="space-y-1.5">
          {isOffline && (
            <div className="p-2 rounded-lg bg-amber-950/70 border border-amber-700 text-amber-200 text-xs">
              Internet interrupted — keeping verified custody and last valid route locally.
            </div>
          )}
          {gpsWarning && (
            <div className="p-2 rounded-lg bg-amber-950/70 border border-amber-700 text-amber-200 text-xs">
              {gpsWarning}
            </div>
          )}
          {navError && (
            <div className="p-2 rounded-lg bg-rose-950/70 border border-rose-700 text-rose-200 text-xs">
              {navError}
            </div>
          )}
          {navNotice && (
            <div className="p-2 rounded-lg bg-emerald-950/70 border border-emerald-700 text-[#D4FF24] text-xs">
              {navNotice}
            </div>
          )}
        </div>
      )}

      {/* Alternative route selector when OSRM / Corridor graph returned multiple paths */}
      {alternatives.length > 1 && (
        <div className="flex flex-wrap gap-1.5">
          {alternatives.map((alt, idx) => (
            <button
              key={alt.alternative_id || idx}
              type="button"
              onClick={() => setSelectedAltIdx(idx)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-mono border cursor-pointer transition-colors ${
                selectedAltIdx === idx
                  ? 'bg-[#1558C9] text-white border-blue-400'
                  : 'bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800'
              }`}
            >
              {alt.label || `Route ${idx + 1}`}: {Number(alt.distance_km).toFixed(1)} km · ~{Math.round(Number(alt.duration_min))}m
            </button>
          ))}
        </div>
      )}

      {/* Embedded Mobile-First Interactive Route Map */}
      <LeafletMap
        heightClassName="h-56 sm:h-64"
        driverLat={currentCoords?.latitude ?? activeRoute?.current_latitude}
        driverLng={currentCoords?.longitude ?? activeRoute?.current_longitude}
        driverName="Your Location"
        destLat={destinationLat}
        destLng={destinationLng}
        destName={destinationLabel}
        routePolyline={polyline}
        alternativePolylines={alternatives.map((a, idx) => ({
          alternative_id: a.alternative_id || String(idx),
          label: a.label,
          geometry: a.geometry || [],
          is_selected: idx === selectedAltIdx,
        }))}
        showControls={true}
      />

      {/* Upcoming turn-by-turn steps preview */}
      {steps.length > 0 && (
        <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-2.5 max-h-28 overflow-y-auto space-y-1">
          {steps.slice(0, 5).map((s, idx) => (
            <div key={idx} className="flex items-center justify-between text-[11px] text-slate-300 gap-2">
              <span className="flex items-center gap-1.5">
                <RouteIcon className="w-3 h-3 text-[#1558C9] shrink-0" />
                {s.instruction}
              </span>
              {s.distance_m > 0 && (
                <span className="font-mono text-slate-400 shrink-0">
                  {s.distance_m >= 1000 ? `${(s.distance_m / 1000).toFixed(1)} km` : `${Math.round(s.distance_m)} m`}
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Navigation Utility Controls + Destination Arrival CTA */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={retrying}
            onClick={handleRetryCalculation}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${retrying ? 'animate-spin' : ''}`} />
            {retrying ? 'Recalculating...' : 'Retry Route Calculation'}
          </button>
          <button
            type="button"
            onClick={() => setIssueOpen((v) => !v)}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-amber-300 hover:bg-slate-800 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <AlertTriangle className="w-3.5 h-3.5" />
            Report Delivery Issue
          </button>
        </div>

        {onArrivalConfirm && arrivalCtaLabel && (
          <button
            type="button"
            disabled={arrivalBusy}
            onClick={onArrivalConfirm}
            className="px-4 py-2 rounded-xl bg-[#D4FF24] hover:bg-lime-300 text-[#030407] text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer shadow-xs"
          >
            <MapPin className="w-3.5 h-3.5" />
            {arrivalBusy ? 'Confirming Arrival...' : arrivalCtaLabel}
          </button>
        )}
      </div>

      {issueOpen && (
        <form onSubmit={handleReportIssue} className="p-3 rounded-xl bg-slate-900 border border-slate-700 space-y-2">
          <select
            value={excType}
            onChange={(e) => setExcType(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-[#030407] border border-slate-700 text-xs text-white"
          >
            {EXCEPTION_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <input
            type="text"
            required
            minLength={3}
            value={excNotes}
            onChange={(e) => setExcNotes(e.target.value)}
            placeholder="Describe the delivery or road issue for your branch manager"
            className="w-full px-3 py-2 rounded-lg bg-[#030407] border border-slate-700 text-xs text-white"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIssueOpen(false)}
              className="px-3 py-1.5 rounded-lg text-xs text-slate-400 hover:text-white cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-3 py-1.5 rounded-lg bg-[#1558C9] text-white text-xs font-semibold cursor-pointer"
            >
              Submit Issue Report
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
