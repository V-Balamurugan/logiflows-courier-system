import React, { useEffect, useRef } from 'react';
import L from 'leaflet';
import { MapPinOff } from 'lucide-react';
import { attachConfigurableTileLayer } from '../config/mapTiles';

export interface MapStopMarker {
  sequenceOrder: number;
  label: string;
  address?: string;
  latitude: number;
  longitude: number;
  status?: string;
  stopType?: 'PICKUP' | 'DELIVERY';
  coordsSource?: string;
}

export interface AlternativeMapPolyline {
  alternative_id: string;
  label?: string;
  distance_km?: number;
  duration_min?: number;
  delta_badge?: string;
  geometry: [number, number][];
  is_selected?: boolean;
}

interface LeafletMapProps {
  originLat?: number | null;
  originLng?: number | null;
  destLat?: number | null;
  destLng?: number | null;
  currentLat?: number | null;
  currentLng?: number | null;
  originName?: string;
  destName?: string;
  currentLocationName?: string;
  depotLat?: number | null;
  depotLng?: number | null;
  depotName?: string;
  stops?: MapStopMarker[];
  routePolyline?: [number, number][];
  alternativePolylines?: AlternativeMapPolyline[];
  onSelectAlternative?: (alternativeId: string) => void;
  selectedStepCoord?: [number, number] | null;
  followDriver?: boolean;
  showControls?: boolean;
  heightClassName?: string;
  driverLat?: number | null;
  driverLng?: number | null;
  driverName?: string;
  driverLastSeen?: string;
}

const isValidCoord = (lat?: number | null, lng?: number | null): boolean => {
  if (lat === undefined || lat === null || lng === undefined || lng === null) return false;
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return false;
  return lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
};

const escapeHtml = (value: string): string =>
  value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

const getStopPinColor = (status?: string): string => {
  switch (status) {
    case 'COMPLETED':
      return '#3f7d4e'; /* success */
    case 'FAILED':
      return '#b3392f'; /* danger */
    case 'ARRIVED':
    case 'EN_ROUTE':
      return '#b7791f'; /* warning */
    case 'SKIPPED':
      return '#8a7d6c'; /* muted */
    default:
      return '#c4532d'; /* accent */
  }
};

export const LeafletMap: React.FC<LeafletMapProps> = ({
  originLat,
  originLng,
  destLat,
  destLng,
  currentLat,
  currentLng,
  originName = 'Origin Hub',
  destName = 'Destination Hub',
  currentLocationName = 'In Transit',
  depotLat,
  depotLng,
  depotName = 'Branch Depot',
  stops,
  routePolyline,
  alternativePolylines,
  onSelectAlternative,
  selectedStepCoord,
  followDriver = false,
  showControls = false,
  heightClassName = 'h-80',
  driverLat,
  driverLng,
  driverName = 'Assigned Driver',
  driverLastSeen,
}) => {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const boundsRef = useRef<L.LatLngBounds | null>(null);
  const [followMode, setFollowMode] = React.useState<boolean>(followDriver);

  const validStops = (stops || []).filter((s) => isValidCoord(s.latitude, s.longitude));
  const validPolyline = (routePolyline || []).filter((pt) => isValidCoord(pt[0], pt[1]));
  const hasOrigin = isValidCoord(originLat, originLng);
  const hasDest = isValidCoord(destLat, destLng);
  const hasCurrent = isValidCoord(currentLat, currentLng);
  const hasDepot = isValidCoord(depotLat, depotLng);
  const hasDriver = isValidCoord(driverLat, driverLng);
  const hasAnyCoords =
    hasOrigin || hasDest || hasCurrent || hasDepot || hasDriver || validStops.length > 0 || validPolyline.length > 0;
  const isEstimatedLocal = validStops.length > 0 && validPolyline.length === 0;
  const routeSignature = JSON.stringify({
    validStops,
    validPolyline,
    alternativePolylines: (alternativePolylines || []).map((a) => ({
      id: a.alternative_id,
      sel: a.is_selected,
      len: a.geometry?.length || 0,
    })),
    selectedStepCoord,
    depotLat,
    depotLng,
    depotName,
    driverLat,
    driverLng,
  });

  useEffect(() => {
    if (!mapContainerRef.current || !hasAnyCoords) return;

    if (mapInstanceRef.current) {
      try {
        mapInstanceRef.current.remove();
      } catch (e) {
        console.warn('Error removing prior map instance:', e);
      }
      mapInstanceRef.current = null;
    }

    try {
      const defaultLat = hasCurrent
        ? currentLat!
        : hasDepot
          ? depotLat!
          : validStops.length > 0
            ? validStops[0].latitude
            : hasOrigin
              ? originLat!
              : hasDest
                ? destLat!
                : 20.5937;
      const defaultLng = hasCurrent
        ? currentLng!
        : hasDepot
          ? depotLng!
          : validStops.length > 0
            ? validStops[0].longitude
            : hasOrigin
              ? originLng!
              : hasDest
                ? destLng!
                : 78.9629;
      const zoomLevel = hasOrigin && hasDest ? 5 : validStops.length > 0 ? 12 : 6;

      const map = L.map(mapContainerRef.current).setView([defaultLat, defaultLng], zoomLevel);
      mapInstanceRef.current = map;

      // Configurable OpenStreetMap / offline-resilient tile layer
      attachConfigurableTileLayer(map, {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 18,
      });

      const latLngs: L.LatLngExpression[] = [];

      const createMarkerIcon = (color: string, label: string) =>
        L.divIcon({
          className: 'custom-leaflet-marker',
          html: `
            <div style="background-color: ${color}; width: 28px; height: 28px; border-radius: 50%; border: 2.5px solid #fffdf8; box-shadow: 0 4px 10px rgba(60,40,20,0.25); display: flex; align-items: center; justify-content: center; color: #fffdf8; font-size: 11px; font-weight: bold; font-family: 'JetBrains Mono', monospace;">
              ${escapeHtml(label)}
            </div>
          `,
          iconSize: [28, 28],
          iconAnchor: [14, 14],
        });

      // Add Origin Marker
      if (hasOrigin) {
        const originLatLng: [number, number] = [originLat!, originLng!] as [number, number];
        latLngs.push(originLatLng);
        L.marker(originLatLng, { icon: createMarkerIcon('#2f6f8f', 'O') })
          .addTo(map)
          .bindPopup(`<b>Origin:</b> ${escapeHtml(originName)}`);
      }

      // Add Destination Marker
      if (hasDest) {
        const destLatLng: [number, number] = [destLat!, destLng!] as [number, number];
        latLngs.push(destLatLng);
        L.marker(destLatLng, { icon: createMarkerIcon('#3f7d4e', 'D') })
          .addTo(map)
          .bindPopup(`<b>Destination:</b> ${escapeHtml(destName)}`);
      }

      // Add Current Position Marker
      if (hasCurrent) {
        const curLatLng: [number, number] = [currentLat!, currentLng!] as [number, number];
        L.marker(curLatLng, { icon: createMarkerIcon('#c4532d', '★') })
          .addTo(map)
          .bindPopup(`<b>Current Location:</b> ${escapeHtml(currentLocationName)}`)
          .openPopup();
      }

      // Add Depot Hub Marker
      if (hasDepot) {
        const depotLatLng: [number, number] = [depotLat!, depotLng!];
        latLngs.push(depotLatLng);
        L.marker(depotLatLng, { icon: createMarkerIcon('#231c14', 'H') })
          .addTo(map)
          .bindPopup(`<b>Hub Depot:</b> ${escapeHtml(depotName)}`);
      }

      // Add Driver Live Telemetry Marker
      if (hasDriver) {
        const driverLatLng: [number, number] = [driverLat!, driverLng!];
        latLngs.push(driverLatLng);
        L.marker(driverLatLng, { icon: createMarkerIcon('#3f7d4e', '🚗') })
          .addTo(map)
          .bindPopup(
            `<b>Driver:</b> ${escapeHtml(driverName)}<br/>` +
            `<small>Live Location${driverLastSeen ? ` • ${escapeHtml(driverLastSeen)}` : ''}</small>`
          );
      }

      // Add Numbered Route Stop Pins
      validStops.forEach((stop) => {
        const stopLatLng: [number, number] = [stop.latitude, stop.longitude];
        latLngs.push(stopLatLng);
        const color = getStopPinColor(stop.status);
        const details = [
          `<b>#${stop.sequenceOrder}: ${escapeHtml(stop.label)}</b>`,
          stop.stopType ? `Type: ${escapeHtml(stop.stopType)}` : '',
          stop.status ? `Status: ${escapeHtml(stop.status)}` : '',
          stop.address ? escapeHtml(stop.address) : '',
          stop.coordsSource ? `<small>Source: ${escapeHtml(stop.coordsSource)}</small>` : '',
        ]
          .filter(Boolean)
          .join('<br/>');
        L.marker(stopLatLng, { icon: createMarkerIcon(color, String(stop.sequenceOrder)) })
          .addTo(map)
          .bindPopup(details);
      });

      // Draw Alternative Routes first in neutral slate dashed stroke + clickable floating ETA pill
      (alternativePolylines || []).forEach((alt) => {
        const altPts = (alt.geometry || []).filter((pt) => isValidCoord(pt[0], pt[1]));
        if (altPts.length >= 2 && !alt.is_selected) {
          const line = L.polyline(altPts, {
            color: '#64748B',
            weight: 4,
            dashArray: '6, 6',
            opacity: 0.72,
          }).addTo(map);
          if (onSelectAlternative && typeof line?.on === 'function') {
            line.on('click', () => onSelectAlternative(alt.alternative_id));
          }
          const midPt = altPts[Math.floor(altPts.length / 2)];
          if (midPt && (alt.duration_min !== undefined || alt.distance_km !== undefined)) {
            const labelHtml = escapeHtml(
              `${alt.duration_min !== undefined ? `${Math.round(alt.duration_min)}m` : ''}${
                alt.distance_km !== undefined ? ` · ${alt.distance_km.toFixed(1)}km` : ''
              }`
            );
            const pillIcon = L.divIcon({
              className: 'lf-alt-route-pill',
              html: `<div style="padding:2px 7px;border-radius:999px;background:#ffffff;color:#334155;border:1px solid #94a3b8;font-size:10px;font-weight:700;white-space:nowrap;box-shadow:0 2px 6px rgba(15,23,42,0.18);cursor:pointer;">${labelHtml}</div>`,
              iconSize: [86, 22],
              iconAnchor: [43, 11],
            });
            const pill = L.marker(midPt, { icon: pillIcon }).addTo(map);
            if (onSelectAlternative && typeof pill?.on === 'function') {
              pill.on('click', () => onSelectAlternative(alt.alternative_id));
            }
          }
        }
      });

      // Draw Active Route Polyline in LogiFlows Electric Cobalt Blue (#1558C9)
      const pathCoords: L.LatLngExpression[] =
        validPolyline.length >= 2 ? validPolyline : latLngs;
      if (pathCoords.length >= 2) {
        const isOptimizedRoute = validPolyline.length >= 2 || validStops.length > 0;
        const polyline = L.polyline(pathCoords, {
          color: isOptimizedRoute ? '#1558C9' : '#94a3b8',
          weight: isOptimizedRoute ? 5 : 3,
          dashArray: isOptimizedRoute ? undefined : '6, 8',
          opacity: 0.92,
        }).addTo(map);

        const activeAltMeta = (alternativePolylines || []).find((a) => a.is_selected);
        if (activeAltMeta && validPolyline.length >= 2 && (activeAltMeta.duration_min !== undefined || activeAltMeta.distance_km !== undefined)) {
          const midActive = validPolyline[Math.floor(validPolyline.length * 0.45)];
          if (midActive) {
            const activeHtml = escapeHtml(
              `${activeAltMeta.duration_min !== undefined ? `${Math.round(activeAltMeta.duration_min)}m` : ''}${
                activeAltMeta.distance_km !== undefined ? ` · ${activeAltMeta.distance_km.toFixed(1)}km` : ''
              }`
            );
            const activePill = L.divIcon({
              className: 'lf-active-route-pill',
              html: `<div style="padding:2px 8px;border-radius:999px;background:#1558C9;color:#ffffff;border:1.5px solid #ffffff;font-size:10px;font-weight:800;white-space:nowrap;box-shadow:0 3px 8px rgba(21,88,201,0.4);">${activeHtml}</div>`,
              iconSize: [92, 22],
              iconAnchor: [46, 11],
            });
            L.marker(midActive, { icon: activePill }).addTo(map);
          }
        }

        if (selectedStepCoord && isValidCoord(selectedStepCoord[0], selectedStepCoord[1])) {
          L.marker([selectedStepCoord[0], selectedStepCoord[1]], {
            icon: createMarkerIcon('#030407', '↱'),
          })
            .addTo(map)
            .bindPopup('<b>Selected Turn Step</b>');
        }

        if (typeof polyline?.getBounds === 'function') {
          const b = polyline.getBounds();
          boundsRef.current = b;
          if (followMode && hasDriver && typeof map.setView === 'function') {
            map.setView([driverLat!, driverLng!], 15);
          } else {
            map.fitBounds(b, { padding: [50, 50] });
          }
        }
      } else if (latLngs.length > 0) {
        const bounds = L.latLngBounds(latLngs);
        boundsRef.current = bounds;
        if (followMode && hasDriver && typeof map.setView === 'function') {
          map.setView([driverLat!, driverLng!], 15);
        } else {
          map.fitBounds(bounds, { padding: [50, 50] });
        }
      }
    } catch (err) {
      console.error('Failed to initialize Leaflet map:', err);
    }

    return () => {
      if (mapInstanceRef.current) {
        try {
          mapInstanceRef.current.remove();
        } catch {
          // ignore cleanup error
        }
        mapInstanceRef.current = null;
      }
    };
  }, [originLat, originLng, destLat, destLng, currentLat, currentLng, hasAnyCoords, routeSignature]);

  if (!hasAnyCoords) {
    return (
      <div className={`w-full ${heightClassName} rounded-[16px] bg-[var(--color-paper-2)] border border-[var(--color-line)] flex flex-col items-center justify-center text-[var(--color-ink-3)] gap-2 p-4 text-center shadow-card`}>
        <MapPinOff className="w-8 h-8 text-[var(--color-ink-3)]" />
        <p className="text-sm font-medium text-[var(--color-ink-2)]">GPS location coordinates are not available for this consignment yet</p>
        <p className="text-xs text-[var(--color-ink-3)]">Coordinates will appear once transit checkpoints or delivery scans are recorded</p>
      </div>
    );
  }

  return (
    <div className={`relative w-full ${heightClassName} rounded-[16px] overflow-hidden border border-[var(--color-line)] shadow-card z-0`}>
      <div ref={mapContainerRef} className="w-full h-full" />
      {isEstimatedLocal && (
        <div className="absolute top-3 right-3 bg-[var(--color-warning)] text-[var(--color-paper)] text-xs font-semibold px-3 py-1.5 rounded-full shadow-card z-[1000] flex items-center gap-1.5 backdrop-blur-sm pointer-events-none">
          <span>Estimated (No road geometry)</span>
        </div>
      )}
      {showControls && (
        <div className="absolute bottom-3 right-3 z-[1000] flex flex-wrap gap-1.5">
          {hasDriver && (
            <button
              type="button"
              onClick={() => {
                setFollowMode(true);
                mapInstanceRef.current?.setView?.([driverLat!, driverLng!], 15);
              }}
              className="px-2.5 py-1.5 rounded-lg bg-[#030407]/90 text-[#D4FF24] text-[11px] font-semibold border border-white/15 shadow-sm cursor-pointer"
            >
              Recenter Map
            </button>
          )}
          <button
            type="button"
            onClick={() => setFollowMode((prev) => !prev)}
            className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border shadow-sm cursor-pointer ${
              followMode
                ? 'bg-[#1558C9] text-white border-blue-400'
                : 'bg-white/95 text-slate-800 border-slate-300'
            }`}
          >
            {followMode ? 'Following GPS' : 'Follow Current Location'}
          </button>
          <button
            type="button"
            onClick={() => {
              setFollowMode(false);
              if (boundsRef.current) {
                mapInstanceRef.current?.fitBounds?.(boundsRef.current, { padding: [45, 45] });
              }
            }}
            className="px-2.5 py-1.5 rounded-lg bg-white/95 text-slate-800 text-[11px] font-semibold border border-slate-300 shadow-sm cursor-pointer"
          >
            View Complete Route
          </button>
        </div>
      )}
    </div>
  );
};
