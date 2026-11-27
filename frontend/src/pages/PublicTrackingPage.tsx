import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Search, AlertTriangle, Radio, Compass, MapPin, Clock, ArrowRight } from 'lucide-react';
import { trackingApi } from '../api';
import { PublicTrackingResponse } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { LeafletMap } from '../components/LeafletMap';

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
              return updated;
            });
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
          <span>ZERO-PII SECURE AUDIT TRACKER</span>
        </div>

        <h1 className="text-3xl font-extrabold font-mono tracking-tight text-[var(--ink)]">
          Public Shipment Journey
        </h1>
        <p className="text-xs font-mono text-[var(--ink-muted)] leading-relaxed">
          Verify consignment transit progression across distribution hubs and linehaul corridors with cryptographic hash chain integrity.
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
            </div>
            <div className="flex items-center gap-3">
              <StatusBadge status={data.status} size="md" />
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Origin Hub</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.origin_city}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Destination Hub</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.destination_city}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Manifested On</span>
              <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{data.booking_date.slice(0, 10)}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Target Handover</span>
              <p className="text-sm font-bold text-[var(--accent)] mt-0.5">
                {data.expected_delivery_date ? data.expected_delivery_date.slice(0, 10) : 'In Linehaul Transit'}
              </p>
            </div>
          </div>

          {/* Interactive Route Map */}
          <div>
            <div className="flex items-center justify-between mb-3 text-xs font-mono">
              <span className="font-bold uppercase tracking-wider text-[var(--ink)]">
                Geographical Transit Route Map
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
              />
            </div>
          </div>

          {/* Milestone Timeline */}
          <div>
            <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--ink)] mb-4">
              Chronological Milestone Audit Log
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
