import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  Compass,
  MapPin,
  Navigation,
  PackageCheck,
  Phone,
  Power,
  ShieldCheck,
  X,
} from 'lucide-react';
import { geographyApi, journeyApi, pickupApi } from '../api';
import { TamilNaduMap } from './TamilNaduMap';
import { AlternativeRouteResult } from '../types';

interface RapidoPickupPanelProps {
  currentCoords: { latitude: number; longitude: number } | null;
  onSyncCoords?: (lat: number, lng: number) => void;
}

export const RapidoPickupPanel: React.FC<RapidoPickupPanelProps> = ({ currentCoords, onSyncCoords }) => {
  const [presence, setPresence] = useState<any>(null);
  const [offers, setOffers] = useState<any[]>([]);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);
  const [scanCodeInput, setScanCodeInput] = useState('');
  const [verifiedWeight, setVerifiedWeight] = useState('');

  const loadState = useCallback(async () => {
    try {
      const [availRes, offersRes] = await Promise.all([
        pickupApi?.getMyAvailability?.() ?? Promise.resolve(null),
        pickupApi?.getMyOffers?.() ?? Promise.resolve({ offers: [] }),
      ]);
      if (availRes) setPresence(availRes);
      setOffers(offersRes?.offers || []);
    } catch {
      // ignore initial auth transition
    }
  }, []);

  useEffect(() => {
    loadState();
    geographyApi?.getTamilNaduBoundary?.()?.then(setBoundaryGeoJson).catch(() => {});
    const timer = setInterval(loadState, 8000);
    return () => clearInterval(timer);
  }, [loadState]);

  // Client-side countdown ticker for active 30s OFFERED offers
  useEffect(() => {
    const hasOffered = offers.some((o) => o.status === 'OFFERED' && o.seconds_remaining > 0);
    if (!hasOffered) return;
    const t = setInterval(() => {
      setOffers((prev) =>
        prev.map((o) =>
          o.status === 'OFFERED' && o.seconds_remaining > 0
            ? { ...o, seconds_remaining: o.seconds_remaining - 1 }
            : o
        )
      );
    }, 1000);
    return () => clearInterval(t);
  }, [offers]);

  const handleToggleOnline = async () => {
    if (!presence) return;
    setLoading(true);
    setErrMsg(null);
    try {
      const nextOnline = !presence.is_online;
      const updated = await pickupApi.setAvailability({
        is_online: nextOnline,
        is_available: nextOnline,
        latitude: currentCoords?.latitude ?? presence.current_latitude ?? undefined,
        longitude: currentCoords?.longitude ?? presence.current_longitude ?? undefined,
      });
      setPresence(updated);
      setStatusMsg(nextOnline ? 'You are ONLINE and visible for nearby Rapido pickup offers.' : 'You are now OFFLINE.');
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Failed to update availability.');
    } finally {
      setLoading(false);
    }
  };

  const handleToggleAutoAccept = async () => {
    if (!presence) return;
    setLoading(true);
    try {
      const updated = await pickupApi.setAvailability({
        is_online: presence.is_online,
        auto_accept_dedicated: !presence.auto_accept_dedicated,
      });
      setPresence(updated);
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Failed to update auto-accept preference.');
    } finally {
      setLoading(false);
    }
  };

  const handleAcceptOffer = async (offerId: number) => {
    setLoading(true);
    setErrMsg(null);
    try {
      const res = await pickupApi.acceptOffer(offerId);
      setStatusMsg(`Offer #${offerId} accepted! Sender details unlocked and navigation routed.`);
      if (res.offer?.tracking_number) setScanCodeInput(res.offer.tracking_number);
      await loadState();
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Offer could not be accepted (expired or already claimed).');
      await loadState();
    } finally {
      setLoading(false);
    }
  };

  const handleRejectOffer = async (offerId: number) => {
    setLoading(true);
    setErrMsg(null);
    try {
      await pickupApi.rejectOffer(offerId, 'Driver declined pickup offer');
      setStatusMsg('Offer declined and cascaded to next nearby agent.');
      await loadState();
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Failed to decline offer.');
    } finally {
      setLoading(false);
    }
  };

  const handleArriveSender = async (offer: any) => {
    setLoading(true);
    setErrMsg(null);
    try {
      const lat = currentCoords?.latitude ?? offer.sender_latitude;
      const lng = currentCoords?.longitude ?? offer.sender_longitude;
      if (lat == null || lng == null) {
        throw new Error('Sender coordinates missing');
      }
      const res = await pickupApi.arriveAtSender(offer.offer_id, { latitude: lat, longitude: lng });
      setStatusMsg(`Sender geofence verified (${res.distance_to_sender_m}m). Ready to scan parcel.`);
      onSyncCoords?.(lat, lng);
      await loadState();
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || err?.message || 'Geofence arrival check failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyPickupAndSwitch = async (offer: any) => {
    const code = (scanCodeInput || offer.tracking_number || '').trim();
    if (!code) {
      setErrMsg('Enter parcel tracking number or scan QR payload to verify pickup.');
      return;
    }
    setLoading(true);
    setErrMsg(null);
    try {
      const lat = currentCoords?.latitude ?? offer.sender_latitude;
      const lng = currentCoords?.longitude ?? offer.sender_longitude;
      const res = await pickupApi.verifyAndPickup(offer.offer_id, {
        scanned_code: code,
        actual_weight_kg: verifiedWeight ? parseFloat(verifiedWeight) : undefined,
        latitude: lat,
        longitude: lng,
      });
      setStatusMsg(
        `Parcel collected! Navigation auto-switched to Origin Branch: ${res.next_destination?.dest_label || 'Origin Branch'}.`
      );
      setSelectedAltIdx(0);
      await loadState();
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Pickup verification failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleHandoverBranch = async (offer: any) => {
    setLoading(true);
    setErrMsg(null);
    try {
      const lat = offer.origin_branch?.latitude ?? currentCoords?.latitude;
      const lng = offer.origin_branch?.longitude ?? currentCoords?.longitude;
      await pickupApi.handoverBranch(offer.offer_id, {
        latitude: lat,
        longitude: lng,
        notes: 'Doorstep parcel handed over cleanly at Origin Branch intake',
      });
      setStatusMsg('Handover completed at Origin Branch! Custody recorded & agent capacity released.');
      await loadState();
    } catch (err: any) {
      setErrMsg(err?.response?.data?.detail || 'Failed to complete branch handover.');
    } finally {
      setLoading(false);
    }
  };

  const handleSelectLegAlternative = async (offer: any, idx: number) => {
    setSelectedAltIdx(idx);
    const alts = offer.active_navigation_leg?.alternatives || [];
    const chosen = alts[idx];
    if (!chosen || !offer.parcel_id || !offer.active_navigation_leg?.leg_id) return;
    try {
      const j = await journeyApi.getAuthenticated(String(offer.parcel_id));
      await journeyApi.selectLegAlternative(j.journey_id, offer.active_navigation_leg.leg_id, chosen.alternative_id, 'Driver selected route alternative');
    } catch {
      // non-fatal visual switch
    }
  };

  const incomingOffers = offers.filter((o) => o.status === 'OFFERED');
  const activeJob = offers.find((o) => o.status === 'ACCEPTED');

  // Map alternatives into TamilNaduMap AlternativeRouteResult format
  const rawAlts = activeJob?.active_navigation_leg?.alternatives || [];
  const mappedAlts: AlternativeRouteResult[] = rawAlts.map((a: any, i: number) => ({
    route_index: i,
    distance_m: Math.round((a.distance_km || 0) * 1000),
    duration_s: Math.round((a.duration_min || 0) * 60),
    geometry: a.geometry || [],
    road_names: a.road_names || [],
    steps: a.steps || [],
    label: a.label || `Option ${i + 1}`,
  }));
  const activeGeom = mappedAlts[selectedAltIdx]?.geometry || [];

  return (
    <div className="space-y-4">
      {/* Online / Availability Bar */}
      <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-heading font-bold text-sm text-[var(--color-ink)] flex items-center gap-2">
              <Navigation className="w-4 h-4 text-blue-600" />
              Rapido Doorstep Pickup Console
            </h2>
            <p className="text-[11px] font-mono text-[var(--color-ink-2)]">
              Active tasks: {presence?.active_task_count ?? 0}/{presence?.max_concurrent_tasks ?? 5} • Reliability:{' '}
              {Math.round((presence?.reliability_score ?? 0.85) * 100)}%
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleToggleAutoAccept}
              disabled={loading || !presence}
              className={`px-2.5 py-1.5 rounded-full text-[11px] font-mono font-semibold border cursor-pointer ${
                presence?.auto_accept_dedicated
                  ? 'bg-blue-50 text-blue-800 border-blue-300'
                  : 'bg-stone-50 text-stone-600 border-stone-300'
              }`}
            >
              Auto-Accept: {presence?.auto_accept_dedicated ? 'ON' : 'OFF'}
            </button>
            <button
              type="button"
              onClick={handleToggleOnline}
              disabled={loading || !presence}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-mono font-bold border cursor-pointer ${
                presence?.is_online
                  ? 'bg-emerald-600 text-white border-emerald-700'
                  : 'bg-stone-700 text-white border-stone-800'
              }`}
            >
              <Power className="w-3.5 h-3.5" />
              {presence?.is_online ? 'ONLINE' : 'GO ONLINE'}
            </button>
          </div>
        </div>

        {statusMsg && (
          <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-xs flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
              {statusMsg}
            </span>
            <button type="button" onClick={() => setStatusMsg(null)}>
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
        {errMsg && (
          <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-300 text-rose-900 text-xs flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5">
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
              {errMsg}
            </span>
            <button type="button" onClick={() => setErrMsg(null)}>
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Incoming 30s Rapido Offer Alerts */}
      {incomingOffers.map((offer) => (
        <div
          key={offer.offer_id}
          className="p-4 rounded-2xl border-2 border-blue-600 bg-blue-50/70 shadow-md space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="px-2.5 py-0.5 rounded-full bg-blue-600 text-white text-[10px] font-mono font-bold uppercase">
              New Nearby Pickup Offer • Score {offer.score}
            </span>
            <span className="flex items-center gap-1 text-xs font-mono font-bold text-amber-800 bg-amber-100 px-2.5 py-0.5 rounded-full">
              <Clock className="w-3.5 h-3.5" />
              {offer.seconds_remaining}s left
            </span>
          </div>

          <div className="grid grid-cols-3 gap-2 text-xs font-mono bg-white p-2.5 rounded-xl border border-blue-200">
            <div>
              <div className="text-[10px] text-stone-500">Pickup ETA</div>
              <div className="font-bold text-stone-900">{offer.pickup_eta_min} min ({offer.distance_km} km)</div>
            </div>
            <div>
              <div className="text-[10px] text-stone-500">To Branch</div>
              <div className="font-bold text-stone-900">{offer.sender_to_branch_min} min</div>
            </div>
            <div>
              <div className="text-[10px] text-stone-500">Payload</div>
              <div className="font-bold text-stone-900">{offer.weight_kg} kg</div>
            </div>
          </div>

          <div className="text-xs text-stone-700 space-y-1">
            <p className="font-semibold flex items-center gap-1.5">
              <MapPin className="w-3.5 h-3.5 text-emerald-700" />
              Pickup Zone: {offer.sender_address} ({offer.sender_pincode})
            </p>
            <p className="text-[11px] font-mono text-stone-500">
              {offer.pii_masked
                ? 'Customer phone & full doorstep details unlock automatically upon acceptance.'
                : `Consignor: ${offer.sender_name}`}
            </p>
            {offer.origin_branch && (
              <p className="text-[11px] font-mono text-blue-800">
                Dropoff Branch: {offer.origin_branch.branch_name} ({offer.origin_branch.city})
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              disabled={loading}
              onClick={() => handleRejectOffer(offer.offer_id)}
              className="py-2.5 rounded-xl border border-stone-300 bg-white text-stone-800 font-bold text-xs flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <X className="w-4 h-4 text-rose-600" />
              Decline
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handleAcceptOffer(offer.offer_id)}
              className="py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Check className="w-4 h-4" />
              Accept Pickup
            </button>
          </div>
        </div>
      ))}

      {/* Active Doorstep Pickup Execution + Auto-Switch Workflow */}
      {activeJob && (
        <div className="p-4 rounded-2xl bg-[var(--color-surface)] border border-[var(--color-line)] shadow-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-[10px] font-mono font-bold uppercase px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                {activeJob.pickup_status === 'EN_ROUTE_TO_BRANCH' || activeJob.parcel_status === 'PICKED_UP'
                  ? 'STAGE 2: AUTO-SWITCHED TO ORIGIN BRANCH'
                  : `STAGE 1: PICKUP (${activeJob.pickup_status})`}
              </span>
              <h3 className="font-heading font-bold text-base text-[var(--color-ink)] mt-1">
                {activeJob.tracking_number} • {activeJob.sender_city}
              </h3>
            </div>
            {activeJob.origin_branch && (
              <div className="text-right text-[11px] font-mono text-blue-800">
                Branch: <strong>{activeJob.origin_branch.branch_name}</strong>
              </div>
            )}
          </div>

          {/* Unmasked Sender Card (Revealed after Accept) */}
          <div className="p-3 rounded-xl bg-[var(--color-paper-2)] border border-[var(--color-line)] text-xs space-y-1">
            <div className="flex items-center justify-between">
              <strong className="text-[var(--color-ink)]">{activeJob.sender_name}</strong>
              <span className="font-mono text-blue-700 flex items-center gap-1">
                <Phone className="w-3 h-3" />
                {activeJob.sender_phone}
              </span>
            </div>
            <p className="text-[var(--color-ink-2)]">{activeJob.sender_address} — PIN {activeJob.sender_pincode}</p>
            {activeJob.special_instructions && (
              <p className="text-[11px] font-mono text-amber-800">Note: {activeJob.special_instructions}</p>
            )}
          </div>

          {/* Multi-Alternative Navigation Map */}
          {mappedAlts.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap gap-2">
                {mappedAlts.map((alt, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSelectLegAlternative(activeJob, idx)}
                    className={`px-3 py-1 rounded-full text-[11px] font-mono font-semibold border cursor-pointer ${
                      selectedAltIdx === idx
                        ? 'bg-blue-600 text-white border-blue-700'
                        : 'bg-white text-stone-700 border-stone-300'
                    }`}
                  >
                    {alt.label}: {Math.round(alt.duration_s / 60)}m ({(alt.distance_m / 1000).toFixed(1)} km)
                  </button>
                ))}
              </div>
              <TamilNaduMap
                boundaryGeoJson={boundaryGeoJson}
                alternatives={mappedAlts}
                selectedAlternativeIdx={selectedAltIdx}
                onSelectAlternative={(idx) => handleSelectLegAlternative(activeJob, idx)}
                primaryGeometry={activeGeom}
                heightClassName="h-[260px]"
              />
            </div>
          )}

          {/* Action Controls Based on Stage */}
          {activeJob.parcel_status !== 'PICKED_UP' && activeJob.pickup_status !== 'EN_ROUTE_TO_BRANCH' ? (
            <div className="space-y-3 pt-1">
              {activeJob.pickup_status !== 'ARRIVED_AT_SENDER' && (
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => handleArriveSender(activeJob)}
                  className="w-full py-2.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold text-xs flex items-center justify-center gap-2 cursor-pointer"
                >
                  <Compass className="w-4 h-4" />
                  Mark Arrived at Sender (75m Geofence Check)
                </button>
              )}

              <div className="p-3 rounded-xl border border-emerald-300 bg-emerald-50/50 space-y-2">
                <div className="text-[11px] font-mono font-bold text-emerald-900 uppercase">
                  Verify Parcel QR & Auto-Switch to Origin Branch
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={scanCodeInput}
                    onChange={(e) => setScanCodeInput(e.target.value)}
                    placeholder={`Scan tracking (${activeJob.tracking_number})`}
                    className="px-3 py-2 rounded-xl border text-xs font-mono bg-white"
                  />
                  <input
                    type="number"
                    step="0.1"
                    value={verifiedWeight}
                    onChange={(e) => setVerifiedWeight(e.target.value)}
                    placeholder={`Verified weight kg (${activeJob.weight_kg})`}
                    className="px-3 py-2 rounded-xl border text-xs font-mono bg-white"
                  />
                </div>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => handleVerifyPickupAndSwitch(activeJob)}
                  className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs flex items-center justify-center gap-2 cursor-pointer"
                >
                  <PackageCheck className="w-4 h-4" />
                  Confirm Pickup & Auto-Switch to Origin Branch
                </button>
              </div>
            </div>
          ) : (
            <div className="p-3 rounded-xl border border-blue-300 bg-blue-50/60 space-y-2">
              <div className="text-xs font-semibold text-blue-900 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-blue-700" />
                Parcel picked up! Active route switched to {activeJob.origin_branch?.branch_name || 'Origin Branch'}.
              </div>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleHandoverBranch(activeJob)}
                className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs flex items-center justify-center gap-2 cursor-pointer"
              >
                <CheckCircle2 className="w-4 h-4" />
                Handover Parcel at Origin Branch
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
