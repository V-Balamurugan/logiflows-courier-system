import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Search,
  AlertTriangle,
  Radio,
  Compass,
  MapPin,
  Clock,
  ArrowRight,
  Truck,
  Bike,
  ShieldCheck,
  CheckCircle2,
  PenTool,
  Camera,
} from 'lucide-react';
import { trackingApi } from '../api';
import { PublicTrackingResponse } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { LeafletMap } from '../components/LeafletMap';
import { ShipmentJourneyCard } from '../components/ShipmentJourneyCard';

export const PublicTrackingPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [trackingNumber, setTrackingNumber] = useState(searchParams.get('number') || '');
  const [data, setData] = useState<PublicTrackingResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [isLiveActive, setIsLiveActive] = useState(false);

  const fetchTracking = async (num: string) => {
    if (!num.trim()) return;
    setLoading(true);
    setError('');
    try {
      const res = await trackingApi.getPublic(num.trim());
      setData(res);
      setSearchParams({ number: num.trim() });
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Tracking number not found. Please verify the code.');
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const num = searchParams.get('number');
    if (num) {
      setTrackingNumber(num);
      fetchTracking(num);
    }
  }, []);

  // Real-Time Server-Sent Events (SSE) Live Milestone Listener
  useEffect(() => {
    if (!data?.tracking_number) {
      setIsLiveActive(false);
      return;
    }

    let eventSource: EventSource | null = null;
    try {
      const sseUrl = trackingApi.getLiveEventSourceUrl(data.tracking_number);
      eventSource = new EventSource(sseUrl);

      eventSource.onopen = () => {
        setIsLiveActive(true);
      };

      eventSource.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload.status) {
            setData((prev) => {
              if (!prev) return prev;
              const updated = { ...prev, status: payload.status };
              if (payload.location) {
                updated.current_location = payload.location;
              }
              if (payload.latitude != null && payload.longitude != null) {
                updated.current_lat = payload.latitude;
                updated.current_lng = payload.longitude;
              }
              if (payload.timestamp && payload.status) {
                const alreadyExists = prev.milestones.some(
                  (m) => m.status === payload.status && m.timestamp === payload.timestamp
                );
                if (!alreadyExists) {
                  updated.milestones = [
                    ...prev.milestones,
                    {
                      status: payload.status,
                      location: payload.location || null,
                      remarks: payload.remarks || null,
                      timestamp: payload.timestamp
                    }
                  ];
                }
              }
              if (payload.event === 'eta_updated') {
                updated.predicted_delivery_at = payload.predicted_delivery_at || prev.predicted_delivery_at;
                updated.predicted_delivery_window_start =
                  payload.predicted_delivery_window_start || prev.predicted_delivery_window_start;
                updated.predicted_delivery_window_end =
                  payload.predicted_delivery_window_end || prev.predicted_delivery_window_end;
                updated.customer_eta_message = payload.customer_message || prev.customer_eta_message;
                updated.prediction_last_updated_at = new Date().toISOString();
              }
              return updated;
            });
          } else if (payload.event === 'eta_updated') {
            setData((prev) =>
              prev
                ? {
                    ...prev,
                    predicted_delivery_at: payload.predicted_delivery_at || prev.predicted_delivery_at,
                    predicted_delivery_window_start:
                      payload.predicted_delivery_window_start || prev.predicted_delivery_window_start,
                    predicted_delivery_window_end:
                      payload.predicted_delivery_window_end || prev.predicted_delivery_window_end,
                    customer_eta_message: payload.customer_message || prev.customer_eta_message,
                    prediction_last_updated_at: new Date().toISOString(),
                  }
                : prev,
            );
          }
        } catch {
          // Keep-alive or non-JSON comments
        }
      };

      eventSource.onerror = () => {
        setIsLiveActive(false);
      };
    } catch {
      setIsLiveActive(false);
    }

    return () => {
      if (eventSource) {
        eventSource.close();
      }
      setIsLiveActive(false);
    };
  }, [data?.tracking_number]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    fetchTracking(trackingNumber);
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-12 space-y-8 animate-in fade-in duration-200">
      {/* Search Header */}
      <div className="text-center space-y-4 max-w-2xl mx-auto">
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono font-semibold bg-[var(--surface-2)] text-[var(--ink-muted)] border border-[var(--border)]">
          <Compass className="w-3.5 h-3.5 text-[var(--accent)]" />
          <span>LIVE PARCEL TRACKER</span>
        </div>

        <h1 className="text-3xl font-extrabold font-mono tracking-tight text-[var(--ink)]">
          Track Your Parcel
        </h1>
        <p className="text-xs font-mono text-[var(--ink-muted)] leading-relaxed">
          Follow your shipment in real time from doorstep pickup to final verified delivery.
        </p>

        <form onSubmit={handleSearch} className="flex gap-2 max-w-lg mx-auto pt-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-[var(--ink-subtle)] absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={trackingNumber}
              onChange={(e) => setTrackingNumber(e.target.value)}
              placeholder="e.g. LF-2026-BOM001"
              className="w-full pl-10 pr-4 py-2.5 bg-[var(--surface)] border border-[var(--border)] rounded-xl text-xs font-mono font-bold text-[var(--ink)] placeholder:text-[var(--ink-subtle)] focus:outline-hidden focus:border-[var(--accent)]"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="px-5 py-2.5 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs transition-colors cursor-pointer"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            {loading ? 'Locating...' : 'Track'}
          </button>
        </form>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-[var(--accent-subtle)] border border-[#E6BCB8] text-[var(--accent)] flex items-center gap-3 text-xs font-mono max-w-lg mx-auto">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {data && (
        <div
          className="rounded-3xl border bg-[var(--surface)] border-[var(--border)] overflow-hidden space-y-6 p-6 sm:p-8"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          {/* Top Banner */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-[var(--border)]">
            <div>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-mono font-bold uppercase text-[var(--ink-muted)] tracking-wider">
                  Consignment Tracking Code
                </span>
                {isLiveActive && (
                  <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-bold bg-[var(--accent-2-subtle)] text-[var(--accent-2)] border border-[#C4DFC6]">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#558A59] animate-ping" />
                    LIVE SSE GPS FEED
                  </span>
                )}
              </div>
              <h2 className="text-2xl font-black font-mono tracking-tight text-[var(--ink)] mt-1">
                {data.tracking_number}
              </h2>
              {(data.company_name || data.current_branch_name || data.assigned_agent_name) && (
                <p className="text-xs text-[var(--ink-muted)] mt-1">
                  {data.company_name ? <strong>{data.company_name}</strong> : null}
                  {data.current_branch_name ? ` · Branch: ${data.current_branch_name}` : ''}
                  {data.assigned_agent_name
                    ? ` · Courier: ${data.assigned_agent_name}${data.assigned_agent_employee_code ? ` (${data.assigned_agent_employee_code})` : ''}`
                    : ''}
                </p>
              )}
            </div>
            <div className="flex items-center gap-3">
              <StatusBadge status={data.status} size="md" />
            </div>
          </div>

          {/* CUSTOMER INTELLIGENT DELIVERY WINDOW (Non-guaranteed predictive estimate) */}
          {data.status !== 'DELIVERED' && data.status !== 'CANCELLED' && (data.predicted_delivery_window_start || data.predicted_delivery_at) && (
            <div className="p-4 rounded-2xl bg-blue-50/70 border border-blue-200 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-mono font-bold text-[#1558C9]">
                  <Clock className="w-4 h-4 shrink-0" />
                  <span>Estimated Delivery Window</span>
                </div>
                {data.prediction_last_updated_at && (
                  <span className="text-[11px] font-mono text-slate-500">
                    Updated: {new Date(data.prediction_last_updated_at).toLocaleString()}
                  </span>
                )}
              </div>
              <p className="text-sm font-bold text-slate-900">
                {data.predicted_delivery_window_start && data.predicted_delivery_window_end
                  ? `${new Date(data.predicted_delivery_window_start).toLocaleString([], {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })} – ${new Date(data.predicted_delivery_window_end).toLocaleString([], {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}`
                  : data.predicted_delivery_at
                    ? new Date(data.predicted_delivery_at).toLocaleString()
                    : 'Calculating...'}
              </p>
              {data.customer_eta_message && (
                <p className="text-xs text-slate-700">{data.customer_eta_message}</p>
              )}
              <p className="text-[11px] text-slate-500">
                {data.eta_disclaimer ||
                  'Estimated delivery windows are predictive estimates based on active transit stages and are not guaranteed times.'}
              </p>
            </div>
          )}

          {/* LIVE COURIER DELIVERY HUD (When Out for Delivery) */}
          {data.status === 'OUT_FOR_DELIVERY' && (
            <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-br from-amber-50/80 to-[var(--surface-2)] border-2 border-[var(--accent)] shadow-xs space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-full bg-[var(--accent)] text-white flex items-center justify-center shrink-0 shadow-xs">
                    {data.vehicle_type === 'BIKE' ? (
                      <Bike className="w-5 h-5" />
                    ) : (
                      <Truck className="w-5 h-5" />
                    )}
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-[var(--accent)] text-white">
                        COURIER ON THE MOVE
                      </span>
                      {data.vehicle_type && (
                        <span className="font-mono text-[10px] text-[var(--ink-muted)]">
                          {data.vehicle_type === 'BIKE' ? 'Bike Courier' : 'Delivery Van'}
                        </span>
                      )}
                    </div>
                    <h3 className="font-heading font-bold text-base text-[var(--ink)] mt-0.5">
                      {data.driver_first_name
                        ? `${data.driver_first_name} is delivering your package`
                        : 'Your delivery agent is en route'}
                    </h3>
                  </div>
                </div>

                {data.live_eta_minutes != null && (
                  <div className="text-right sm:border-l sm:border-[var(--border)] sm:pl-4">
                    <span className="text-[10px] font-mono uppercase text-[var(--ink-muted)] block">
                      Estimated Arrival
                    </span>
                    <span className="text-xl font-mono font-extrabold text-[var(--accent)]">
                      ~{data.live_eta_minutes.toFixed(0)} min
                    </span>
                  </div>
                )}
              </div>

              {data.stops_away != null && (
                <div className="p-2.5 rounded-xl bg-white/70 border border-amber-200 text-xs font-mono flex items-center justify-between text-[var(--ink)]">
                  <span className="text-[var(--ink-muted)]">Route Sequence Status:</span>
                  <span className="font-bold text-[var(--accent)]">
                    {data.stops_away === 0
                      ? '🎯 Next Stop! You are next on the courier route'
                      : `📦 ${data.stops_away} stops away before your address`}
                  </span>
                </div>
              )}
            </div>
          )}

          {/* PROOF OF DELIVERY (POD) RECEIPT CARD (When Delivered) */}
          {data.status === 'DELIVERED' && data.pod_recipient_name && (
            <div className="p-5 rounded-2xl bg-emerald-50/70 border-2 border-emerald-500 shadow-xs space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-full bg-emerald-600 text-white flex items-center justify-center shrink-0">
                    <ShieldCheck className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-heading font-bold text-base text-emerald-950 leading-tight">
                      Proof of Delivery Verified
                    </h3>
                    <p className="font-mono text-xs text-emerald-800">
                      Cryptographically recorded handover receipt
                    </p>
                  </div>
                </div>

                <span className="px-2.5 py-1 rounded-full text-xs font-mono font-bold bg-emerald-200 text-emerald-900">
                  DELIVERED
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-mono">
                <div className="p-3 rounded-xl bg-white/80 border border-emerald-200">
                  <span className="text-[10px] text-emerald-800 uppercase block font-bold">
                    Handed Over To
                  </span>
                  <span className="font-bold text-emerald-950 text-sm mt-0.5 block">
                    {data.pod_recipient_name}
                  </span>
                </div>

                {data.pod_delivered_at && (
                  <div className="p-3 rounded-xl bg-white/80 border border-emerald-200">
                    <span className="text-[10px] text-emerald-800 uppercase block font-bold">
                      Delivered Timestamp
                    </span>
                    <span className="font-bold text-emerald-950 text-sm mt-0.5 block">
                      {new Date(data.pod_delivered_at).toLocaleString()}
                    </span>
                  </div>
                )}
              </div>

              {/* Signature confirmation badge (signature image stays private to authorized parties) & photo */}
              {(data.pod_signature_url || data.pod_photo_url) && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  {data.pod_signature_url && (
                    <div className="p-3 rounded-xl bg-white/90 border border-emerald-200 flex items-center gap-2.5">
                      <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
                      <div>
                        <span className="text-[10px] font-mono uppercase font-bold text-emerald-800 block">
                          Digital Receiver Signature
                        </span>
                        <span className="text-xs text-slate-600">
                          Verified signature captured securely on file
                        </span>
                      </div>
                    </div>
                  )}

                  {data.pod_photo_url && (
                    <div className="p-3 rounded-xl bg-white/90 border border-emerald-200 space-y-1.5">
                      <span className="text-[10px] font-mono uppercase font-bold text-emerald-800 flex items-center gap-1">
                        <Camera className="w-3.5 h-3.5" /> Handover Confirmation Photo
                      </span>
                      <div className="h-20 bg-stone-50 rounded-lg border border-stone-200 flex items-center justify-center overflow-hidden">
                        <img
                          src={data.pod_photo_url}
                          alt="Delivery Confirmation"
                          className="max-h-full object-cover rounded"
                        />
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 9-Stage Simplified Customer Progress Timeline */}
          <div className="p-4 rounded-xl bg-[var(--surface-2)]/60 border border-[var(--border)]">
            <div className="flex items-center justify-between mb-3">
              <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-[var(--ink)]">
                Delivery Progress
              </span>
              <span className="text-[11px] text-[var(--ink-muted)]">
                {data.status === 'BOOKED'
                  ? 'Your parcel is booked. We are finding a nearby pickup agent.'
                  : data.status === 'PICKUP_SCHEDULED'
                    ? 'Your pickup agent has been assigned and is on the way.'
                    : data.status === 'PICKED_UP'
                      ? 'Your parcel has been collected successfully and is on its way to the local courier branch.'
                      : data.status === 'AT_ORIGIN_BRANCH' || data.status === 'SORTED'
                        ? 'Your parcel has arrived at the courier branch.'
                        : data.status === 'IN_TRANSIT' || data.status === 'AT_ORIGIN_HUB' || data.status === 'AT_DESTINATION_HUB'
                          ? 'Your parcel is travelling to the destination city.'
                          : data.status === 'AT_DESTINATION_BRANCH'
                            ? 'Your parcel has arrived at the destination courier branch.'
                            : data.status === 'OUT_FOR_DELIVERY'
                              ? 'Your parcel is out for delivery.'
                              : data.status === 'DELIVERED'
                                ? 'Your parcel has been delivered successfully.'
                                : 'Our local team is actively coordinating your shipment.'}
              </span>
            </div>
            <div className="grid grid-cols-3 sm:grid-cols-9 gap-1.5 text-center">
              {[
                { key: 'Booking Confirmed', minRank: 1 },
                { key: 'Finding Agent', minRank: 2 },
                { key: 'Agent Assigned', minRank: 3 },
                { key: 'Collected', minRank: 4 },
                { key: 'Origin Branch', minRank: 5 },
                { key: 'On the Way', minRank: 6 },
                { key: 'Dest Branch', minRank: 7 },
                { key: 'Out for Delivery', minRank: 8 },
                { key: 'Delivered', minRank: 9 },
              ].map((st) => {
                const rankMap: Record<string, number> = {
                  BOOKED: 2,
                  PICKUP_SCHEDULED: 3,
                  PICKED_UP: 4,
                  AT_ORIGIN_BRANCH: 5,
                  SORTED: 5,
                  AT_ORIGIN_HUB: 6,
                  IN_TRANSIT: 6,
                  AT_DESTINATION_HUB: 6,
                  AT_DESTINATION_BRANCH: 7,
                  OUT_FOR_DELIVERY: 8,
                  DELIVERED: 9,
                };
                const curRank = rankMap[data.status] || 1;
                const completed = curRank >= st.minRank;
                const active = curRank === st.minRank;
                return (
                  <div
                    key={st.key}
                    className={`p-2 rounded-lg border text-[10px] font-medium transition-colors ${
                      active
                        ? 'bg-[#1558C9] text-white border-[#1558C9] font-semibold'
                        : completed
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : 'bg-white text-slate-400 border-slate-200'
                    }`}
                  >
                    <div className="truncate">{st.key}</div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Multi-Leg Customer-Safe Shipment Journey */}
          <ShipmentJourneyCard trackingNumber={data.tracking_number} isPublic={true} />

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">From City</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.origin_city}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Destination City</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.destination_city}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Booked On</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.booking_date.slice(0, 10)}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Expected Delivery</span>
              <p className="text-sm font-bold text-[var(--accent)] mt-0.5">
                {data.expected_delivery_date ? data.expected_delivery_date.slice(0, 10) : 'In Transit'}
              </p>
            </div>
          </div>

          {/* Interactive Route Map */}
          <div>
            <div className="flex items-center justify-between mb-3 text-xs font-mono">
              <span className="font-bold uppercase tracking-wider text-[var(--ink)]">
                Transit Geo-Route Map
              </span>
              <span className="text-[var(--ink-muted)]">Hub Checkpoint Coordinates</span>
            </div>
            <div className="rounded-2xl overflow-hidden border border-[var(--border)]">
              <LeafletMap
                originLat={data.origin_lat}
                originLng={data.origin_lng}
                destLat={data.dest_lat}
                destLng={data.dest_lng}
                currentLat={data.current_lat}
                currentLng={data.current_lng}
                originName={data.origin_city}
                destName={data.destination_city}
                currentLocationName={data.current_location || 'Transit Hub'}
                driverLat={data.status === 'OUT_FOR_DELIVERY' ? data.current_lat : undefined}
                driverLng={data.status === 'OUT_FOR_DELIVERY' ? data.current_lng : undefined}
                driverName={data.driver_first_name}
              />
            </div>
          </div>

          {/* Milestone Timeline */}
          <div>
            <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--ink)] mb-4">
              Milestone History
            </h3>
            <div className="space-y-3 relative before:absolute before:inset-0 before:left-3 before:w-0.5 before:bg-[#DDD3C5]">
              {data.milestones.map((m, idx) => (
                <div key={idx} className="relative flex items-start gap-4 pl-7 text-xs font-mono">
                  <div className="absolute left-1.5 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[var(--surface)] border-3 border-[var(--accent)] shrink-0" />
                  <div className="p-3.5 rounded-xl border border-[var(--border)]/80 bg-[var(--bg)]/60 flex-1 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={m.status} size="sm" />
                        {m.location && (
                          <span className="font-bold text-[var(--ink)]">@ {m.location}</span>
                        )}
                      </div>
                      {m.remarks && (
                        <p className="text-[var(--ink-muted)] mt-1">{m.remarks}</p>
                      )}
                    </div>
                    <div className="text-[11px] text-[var(--ink-subtle)] shrink-0 font-mono">
                      {new Date(m.timestamp).toLocaleString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
