import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Compass,
  Navigation,
  Route as RouteIcon,
  ShieldCheck,
  Truck,
} from 'lucide-react';
import { geographyApi, journeyApi, pickupApi } from '../api';
import { TamilNaduMap } from './TamilNaduMap';
import { AlternativeRouteResult } from '../types';

interface ShipmentJourneyCardProps {
  trackingNumber: string;
  isPublic?: boolean;
  canManageDispatch?: boolean;
  onStatusChanged?: () => void;
}

export const ShipmentJourneyCard: React.FC<ShipmentJourneyCardProps> = ({
  trackingNumber,
  isPublic = false,
  canManageDispatch = false,
  onStatusChanged,
}) => {
  const [journey, setJourney] = useState<any>(null);
  const [boundary, setBoundary] = useState<any>(null);
  const [selectedLegIdx, setSelectedLegIdx] = useState<number>(0);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadJourney = useCallback(async () => {
    try {
      const data = isPublic
        ? await journeyApi.getPublic(trackingNumber)
        : await journeyApi.getAuthenticated(trackingNumber);
      setJourney(data);
      const inProgIdx = (data.legs || []).findIndex((l: any) => l.status === 'IN_PROGRESS');
      if (inProgIdx >= 0) {
        setSelectedLegIdx(inProgIdx);
      }
    } catch {
      setJourney(null);
    }
  }, [trackingNumber, isPublic]);

  useEffect(() => {
    loadJourney();
    if (!isPublic) {
      geographyApi.getTamilNaduBoundary().then(setBoundary).catch(() => {});
    }
  }, [loadJourney, isPublic]);

  if (!journey) return null;

  const legs: any[] = journey.legs || [];
  const activeLeg = legs[selectedLegIdx] || legs[0];
  const rawAlts: any[] = activeLeg?.alternatives || [];
  const mappedAlts: AlternativeRouteResult[] = rawAlts.map((a, i) => ({
    route_index: i,
    distance_m: Math.round((a.distance_km || 0) * 1000),
    duration_s: Math.round((a.duration_min || 0) * 60),
    geometry: a.geometry || [],
    road_names: a.road_names || [],
    steps: a.steps || [],
    label: a.label || `Option ${i + 1}`,
  }));
  const selAltIdx = Math.max(
    0,
    rawAlts.findIndex((a) => a.alternative_id === activeLeg?.selected_alternative_id || a.is_selected)
  );
  const primaryGeom = mappedAlts[selAltIdx]?.geometry || [];

  const runAction = async (fn: () => Promise<any>, okText: string) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      setMsg(okText);
      await loadJourney();
      onStatusChanged?.();
    } catch (e: any) {
      setErr(e?.response?.data?.detail || 'Operation failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="bg-[var(--surface,white)] p-5 rounded-2xl border border-[var(--border,#e5dfd5)] shadow-xs space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-[10px] font-mono font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-800 border border-blue-200">
            End-to-End Multi-Leg Shipment Journey
          </span>
          <h3 className="font-heading font-bold text-base text-[var(--ink,#1e1b18)] mt-1">
            {journey.customer_status_label || journey.parcel_status}
          </h3>
          {(journey.booking_company_name || journey.current_owner_company_name) && (
            <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
              {journey.booking_company_name && (
                <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-800 border border-slate-300">
                  Booked via: {journey.booking_company_name}
                </span>
              )}
              {journey.current_owner_company_name && (
                <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-[#030407] text-[#D4FF24] border border-slate-800">
                  Custody Owner: {journey.current_owner_company_name}
                </span>
              )}
            </div>
          )}
          {Array.isArray(journey.inter_company_transfers) && journey.inter_company_transfers.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mt-1.5">
              {journey.inter_company_transfers.map((tx: any, idx: number) => (
                <span
                  key={tx.id || idx}
                  className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-amber-50 text-amber-900 border border-amber-200"
                >
                  Partner Handover: {tx.from_org_name || 'Origin'} → {tx.to_org_name || 'Partner'} ({tx.status})
                </span>
              ))}
            </div>
          )}
          {journey.pickup_request?.branch_selection_reason && !isPublic && (
            <p className="text-[11px] font-mono text-emerald-800 mt-0.5">
              {journey.pickup_request.branch_selection_reason}
            </p>
          )}
        </div>

        {canManageDispatch && !isPublic && (
          <div className="flex flex-wrap gap-2">
            {['AT_ORIGIN_BRANCH', 'SORTED', 'AT_ORIGIN_HUB', 'IN_TRANSIT', 'AT_DESTINATION_HUB'].includes(journey.parcel_status) && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  runAction(() => journeyApi.dispatchLinehaul(trackingNumber), 'Inter-hub Dijkstra/A* linehaul completed to destination branch.')
                }
                className="px-3 py-1.5 rounded-xl bg-blue-600 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer"
              >
                <Truck className="w-3.5 h-3.5" />
                Dispatch Inter-Hub Linehaul
              </button>
            )}
            {['AT_DESTINATION_BRANCH', 'DELIVERY_FAILED'].includes(journey.parcel_status) && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  runAction(() => pickupApi.autoAssignDelivery(journey.parcel_id), 'Auto-assigned last-mile delivery agent (OUT_FOR_DELIVERY).')
                }
                className="px-3 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer"
              >
                <Navigation className="w-3.5 h-3.5" />
                Auto-Assign Last-Mile
              </button>
            )}
            {journey.parcel_status === 'OUT_FOR_DELIVERY' && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  runAction(
                    () =>
                      pickupApi.completeDelivery(journey.parcel_id, {
                        recipient_name: 'Verified Consignee',
                        override_geofence: true,
                      }),
                    'Final proof-of-delivery confirmed and ShipmentJourney completed.'
                  )
                }
                className="px-3 py-1.5 rounded-xl bg-emerald-700 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Confirm Final Delivery (POD)
              </button>
            )}
          </div>
        )}
      </div>

      {msg && (
        <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-300 text-emerald-900 text-xs">
          {msg}
        </div>
      )}
      {err && (
        <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-300 text-rose-900 text-xs">
          {err}
        </div>
      )}

      {/* Leg Stepper */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
        {legs.map((leg, i) => (
          <button
            key={leg.id}
            type="button"
            onClick={() => setSelectedLegIdx(i)}
            className={`text-left p-3 rounded-xl border transition-all cursor-pointer ${
              selectedLegIdx === i
                ? 'border-blue-600 bg-blue-50/60'
                : leg.status === 'COMPLETED'
                ? 'border-emerald-300 bg-emerald-50/40'
                : 'border-stone-200 bg-stone-50/40'
            }`}
          >
            <div className="flex items-center justify-between text-[10px] font-mono font-bold">
              <span className="uppercase text-stone-600">Leg {leg.sequence_order}: {leg.leg_type.replaceAll('_', ' ')}</span>
              <span
                className={`px-1.5 py-0.5 rounded-full ${
                  leg.status === 'COMPLETED'
                    ? 'bg-emerald-100 text-emerald-800'
                    : leg.status === 'IN_PROGRESS'
                    ? 'bg-blue-100 text-blue-800'
                    : 'bg-stone-200 text-stone-700'
                }`}
              >
                {leg.status}
              </span>
            </div>
            <div className="text-xs font-semibold text-stone-900 mt-1 truncate">
              {leg.source_label} → {leg.dest_label}
            </div>
            <div className="text-[11px] font-mono text-stone-600 mt-0.5">
              {leg.estimated_distance_km ?? '--'} km • {leg.estimated_duration_min ?? '--'} min
            </div>
          </button>
        ))}
      </div>

      {/* Selected Leg Alternatives & Map */}
      {!isPublic && mappedAlts.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-mono text-stone-600 flex items-center gap-1">
              <RouteIcon className="w-3.5 h-3.5 text-blue-600" />
              Leg {activeLeg.sequence_order} Route Alternatives:
            </span>
            {mappedAlts.map((alt, idx) => (
              <button
                key={idx}
                type="button"
                disabled={!canManageDispatch || busy}
                onClick={() =>
                  runAction(
                    () =>
                      journeyApi.selectLegAlternative(
                        journey.journey_id,
                        activeLeg.id,
                        rawAlts[idx].alternative_id,
                        'Dispatcher switched leg corridor'
                      ),
                    `Switched Leg ${activeLeg.sequence_order} to ${alt.label}`
                  )
                }
                className={`px-2.5 py-1 rounded-full text-[11px] font-mono font-semibold border cursor-pointer ${
                  idx === selAltIdx
                    ? 'bg-blue-600 text-white border-blue-700'
                    : 'bg-white text-stone-700 border-stone-300'
                }`}
              >
                {alt.label} ({Math.round(alt.duration_s / 60)}m · {(alt.distance_m / 1000).toFixed(1)}km)
              </button>
            ))}
          </div>

          <TamilNaduMap
            boundaryGeoJson={boundary}
            alternatives={mappedAlts}
            selectedAlternativeIdx={selAltIdx}
            onSelectAlternative={(idx) => {
              if (canManageDispatch) {
                runAction(
                  () =>
                    journeyApi.selectLegAlternative(
                      journey.journey_id,
                      activeLeg.id,
                      rawAlts[idx].alternative_id,
                      'Map click leg route switch'
                    ),
                  `Switched Leg ${activeLeg.sequence_order} alternative`
                );
              }
            }}
            primaryGeometry={primaryGeom}
            heightClassName="h-[260px]"
          />
        </div>
      )}

      {!isPublic && journey.delivery_attempts?.length > 0 && (
        <div className="pt-2 border-t border-stone-200 text-xs font-mono space-y-1">
          <div className="font-bold text-stone-700 uppercase text-[10px]">Delivery Attempts ({journey.delivery_attempts.length})</div>
          {journey.delivery_attempts.map((a: any) => (
            <div key={a.attempt_number} className="flex items-center justify-between text-[11px]">
              <span>
                Attempt #{a.attempt_number}: <strong>{a.status}</strong> {a.failure_reason ? `— ${a.failure_reason}` : ''}
              </span>
              <span className="text-stone-500">{a.attempted_at ? new Date(a.attempted_at).toLocaleString() : ''}</span>
            </div>
          ))}
        </div>
      )}

      {isPublic && (
        <div className="p-2.5 rounded-xl bg-stone-50 border border-stone-200 text-[11px] font-mono text-stone-600 flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
          Privacy-protected customer timeline: personal phone numbers, street coordinates, and agent credentials are masked.
        </div>
      )}
    </div>
  );
};
