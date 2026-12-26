import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet.markercluster';
import { attachConfigurableTileLayer } from '../config/mapTiles';
import {
  Compass,
  Crosshair,
  Layers,
  LocateFixed,
  Maximize2,
  Minimize2,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import {
  AlternativeRouteResult,
  LogisticsCompany,
} from '../types';
import { useReducedMotion } from '../lib/motion';

export const TN_CENTER: [number, number] = [11.1271, 78.6569];
export const TN_MAX_BOUNDS: L.LatLngBoundsExpression = [
  [7.75, 75.85],
  [13.9, 80.75],
];

export interface ActiveVehiclePosition {
  latitude: number;
  longitude: number;
  heading?: number;
  accuracyM?: number;
  speedKmh?: number;
  label: string;
  isSimulated: boolean;
  lastUpdated?: string;
}

export interface FacilityMapStop {
  sequence: number;
  role: string;
  label: string;
  sublabel?: string;
  latitude: number;
  longitude: number;
}

interface TamilNaduMapProps {
  boundaryGeoJson?: any;
  companies?: LogisticsCompany[];
  sourceCompany?: LogisticsCompany | null;
  destCompany?: LogisticsCompany | null;
  waypointCompanies?: LogisticsCompany[];
  selectedCompany?: LogisticsCompany | null;
  primaryGeometry?: number[][];
  routeGeometry?: number[][];
  completedGeometry?: number[][];
  stops?: FacilityMapStop[];
  alternatives?: AlternativeRouteResult[];
  selectedAlternativeIdx?: number;
  onSelectAlternative?: (idx: number) => void;
  activeVehicle?: ActiveVehiclePosition | null;
  followVehicle?: boolean;
  onToggleFollowVehicle?: (val: boolean) => void;
  pinPickingMode?: boolean;
  onMapClickCoords?: (lat: number, lng: number) => void;
  pickupPin?: { latitude: number; longitude: number; label?: string } | null;
  dropPin?: { latitude: number; longitude: number; label?: string } | null;
  focusPoint?: [number, number] | null;
  stopPins?: Array<{ sequence: number; label: string; latitude: number; longitude: number }>;
  onDragPickupPin?: (lat: number, lng: number) => void;
  onDragDropPin?: (lat: number, lng: number) => void;
  onSelectCompany?: (company: LogisticsCompany) => void;
  onSetSource?: (company: LogisticsCompany) => void;
  onSetDest?: (company: LogisticsCompany) => void;
  onAddWaypoint?: (company: LogisticsCompany) => void;
  onFindNearest?: (company: LogisticsCompany) => void;
  heightClassName?: string;
  heightClass?: string;
}

function buildSafePopup(
  company: LogisticsCompany,
  onSetSource?: (c: LogisticsCompany) => void,
  onSetDest?: (c: LogisticsCompany) => void,
  onAddWaypoint?: (c: LogisticsCompany) => void,
  onFindNearest?: (c: LogisticsCompany) => void
): HTMLElement {
  const wrap = document.createElement('div');
  wrap.className = 'text-xs space-y-1.5 min-w-[235px] max-w-[285px] text-[#231c14]';

  const header = document.createElement('div');
  header.className = 'font-semibold text-sm leading-snug text-[#231c14]';
  header.textContent = company.company_name;
  wrap.appendChild(header);

  const badgesRow = document.createElement('div');
  badgesRow.className = 'flex flex-wrap gap-1 pt-0.5';

  const catBadge = document.createElement('span');
  catBadge.className =
    'px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#e6f1f6] text-[#2f6f8f] border border-[#c5dce8]';
  catBadge.textContent = company.service_category;
  badgesRow.appendChild(catBadge);

  const isVerified = company.verification_status === 'VERIFIED' && company.resolved_latitude != null;
  const gpsBadge = document.createElement('span');
  gpsBadge.className = isVerified
    ? 'px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#e8f3ea] text-[#3f7d4e] border border-[#b9dec1]'
    : 'px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#fbf1de] text-[#b7791f] border border-[#ebd2a2]';
  gpsBadge.textContent = isVerified ? 'Verified Operational Location' : company.gps_label || 'Demo GPS Location';
  badgesRow.appendChild(gpsBadge);

  if (company.is_fallback_location) {
    const fbBadge = document.createElement('span');
    fbBadge.className =
      'px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#fbe9e6] text-[#b3392f] border border-[#f0c0b9]';
    fbBadge.textContent = 'Fallback Hub (Unverified)';
    badgesRow.appendChild(fbBadge);
  }
  wrap.appendChild(badgesRow);

  const meta = document.createElement('div');
  meta.className = 'space-y-0.5 text-[11px] text-[#5f5446] font-mono pt-1';

  const cinRow = document.createElement('div');
  cinRow.textContent = `CIN: ${company.cin}`;
  meta.appendChild(cinRow);

  const pinRow = document.createElement('div');
  pinRow.textContent = `${company.demo_city}${company.district ? ` (${company.district})` : ''} • PIN ${company.pincode}`;
  meta.appendChild(pinRow);

  const coordRow = document.createElement('div');
  coordRow.textContent = `GPS: ${company.effective_latitude.toFixed(4)}, ${company.effective_longitude.toFixed(4)}`;
  meta.appendChild(coordRow);
  wrap.appendChild(meta);

  const addr = document.createElement('div');
  addr.className = 'text-[11px] text-[#5f5446] leading-snug pt-0.5';
  addr.textContent = company.registered_address;
  wrap.appendChild(addr);

  const actions = document.createElement('div');
  actions.className = 'flex flex-wrap gap-1.5 pt-2';

  if (onSetSource) {
    const btnSrc = document.createElement('button');
    btnSrc.type = 'button';
    btnSrc.className =
      'px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#c4532d] text-[#fffdf8] cursor-pointer';
    btnSrc.textContent = 'Origin';
    btnSrc.onclick = () => onSetSource(company);
    actions.appendChild(btnSrc);
  }
  if (onSetDest) {
    const btnDst = document.createElement('button');
    btnDst.type = 'button';
    btnDst.className =
      'px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#2f6f8f] text-[#fffdf8] cursor-pointer';
    btnDst.textContent = 'Dest';
    btnDst.onclick = () => onSetDest(company);
    actions.appendChild(btnDst);
  }
  if (onAddWaypoint) {
    const btnStop = document.createElement('button');
    btnStop.type = 'button';
    btnStop.className =
      'px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#3f7d4e] text-[#fffdf8] cursor-pointer';
    btnStop.textContent = '+ Stop';
    btnStop.onclick = () => onAddWaypoint(company);
    actions.appendChild(btnStop);
  }
  if (onFindNearest) {
    const btnNear = document.createElement('button');
    btnNear.type = 'button';
    btnNear.className =
      'px-2.5 py-1 rounded-full text-[11px] font-semibold border border-[#d4c3a8] bg-[#faf4ea] text-[#231c14] cursor-pointer';
    btnNear.textContent = 'Nearest';
    btnNear.onclick = () => onFindNearest(company);
    actions.appendChild(btnNear);
  }

  wrap.appendChild(actions);
  return wrap;
}

export const TamilNaduMap: React.FC<TamilNaduMapProps> = ({
  boundaryGeoJson,
  companies = [],
  sourceCompany,
  destCompany,
  waypointCompanies = [],
  selectedCompany,
  primaryGeometry,
  routeGeometry,
  completedGeometry,
  stops = [],
  alternatives = [],
  selectedAlternativeIdx = 0,
  onSelectAlternative,
  activeVehicle,
  followVehicle = true,
  onToggleFollowVehicle,
  pinPickingMode = false,
  onMapClickCoords,
  pickupPin = null,
  dropPin = null,
  focusPoint = null,
  stopPins = [],
  onDragPickupPin,
  onDragDropPin,
  onSelectCompany,
  onSetSource,
  onSetDest,
  onAddWaypoint,
  onFindNearest,
  heightClassName = 'h-[540px]',
  heightClass,
}) => {
  const reducedMotion = useReducedMotion();
  const effectivePrimaryGeom = primaryGeometry ?? routeGeometry;
  const effectiveHeight = heightClass ?? heightClassName;

  const wrapperRef = useRef<HTMLDivElement>(null);
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const boundaryLayerRef = useRef<L.LayerGroup | null>(null);
  const districtsLayerRef = useRef<L.LayerGroup | null>(null);
  const clusterLayerRef = useRef<L.LayerGroup | null>(null);
  const facilityLayerRef = useRef<L.LayerGroup | null>(null);
  const routeLinesLayerRef = useRef<L.LayerGroup | null>(null);
  const vehicleMarkerRef = useRef<L.Marker | null>(null);
  const vehicleAccCircleRef = useRef<L.Circle | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const prevVehiclePosRef = useRef<[number, number] | null>(null);

  const [showDistricts, setShowDistricts] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Store latest click callback without recreating map instance
  const clickCbRef = useRef(onMapClickCoords);
  clickCbRef.current = onMapClickCoords;
  const followCbRef = useRef(onToggleFollowVehicle);
  followCbRef.current = onToggleFollowVehicle;

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: TN_CENTER,
      zoom: 7,
      minZoom: 6,
      maxZoom: 18,
      maxBounds: TN_MAX_BOUNDS,
      maxBoundsViscosity: 0.95,
      zoomControl: false,
    });

    attachConfigurableTileLayer(map, {
      attribution: '&copy; OpenStreetMap contributors | Tamil Nadu GIS Mask',
      maxZoom: 18,
    });

    boundaryLayerRef.current = L.layerGroup().addTo(map);
    districtsLayerRef.current = L.layerGroup().addTo(map);
    routeLinesLayerRef.current = L.layerGroup().addTo(map);
    facilityLayerRef.current = L.layerGroup().addTo(map);

    const anyL = L as any;
    const clusterGroup: L.LayerGroup =
      typeof anyL.markerClusterGroup === 'function'
        ? anyL.markerClusterGroup({
            chunkedLoading: true,
            maxClusterRadius: 42,
            spiderfyOnMaxZoom: true,
            showCoverageOnHover: false,
          })
        : L.layerGroup();

    clusterGroup.addTo(map);
    clusterLayerRef.current = clusterGroup;
    mapRef.current = map;

    map.on('click', (evt: L.LeafletMouseEvent) => {
      clickCbRef.current?.(evt.latlng.lat, evt.latlng.lng);
    });

    // Pause automatic vehicle-follow if operator manually drags map
    map.on('dragstart', () => {
      followCbRef.current?.(false);
    });

    return () => {
      if (animFrameRef.current !== null) cancelAnimationFrame(animFrameRef.current);
      map.remove();
      mapRef.current = null;
      boundaryLayerRef.current = null;
      districtsLayerRef.current = null;
      clusterLayerRef.current = null;
      facilityLayerRef.current = null;
      routeLinesLayerRef.current = null;
      vehicleMarkerRef.current = null;
      vehicleAccCircleRef.current = null;
    };
  }, []);

  // Render Tamil Nadu GeoJSON exterior mask + state border + 38 district markers
  useEffect(() => {
    const bLayer = boundaryLayerRef.current;
    const dLayer = districtsLayerRef.current;
    if (!bLayer || !dLayer || !boundaryGeoJson?.features) return;

    bLayer.clearLayers();
    dLayer.clearLayers();

    if (typeof (L as any).geoJSON === 'function') {
      const activeBoundsList: L.LatLngBounds[] = [];
      for (const feat of boundaryGeoJson.features) {
        const ftype = feat?.properties?.feature_type || feat?.properties?.kind;
        if (ftype === 'exterior_mask') {
          (L as any).geoJSON(feat, {
            interactive: false,
            style: {
              color: 'transparent',
              fillColor: '#cbd5e1',
              fillOpacity: 0.72,
            },
          }).addTo(bLayer);
        } else if (ftype === 'state_boundary') {
          (L as any).geoJSON(feat, {
            interactive: false,
            style: {
              color: '#64748b',
              weight: 1.5,
              dashArray: '4 4',
              opacity: 0.65,
              fillOpacity: 0.0,
            },
          }).addTo(bLayer);
        } else if (ftype === 'active_district_boundary') {
          const districtLayer = (L as any).geoJSON(feat, {
            interactive: false,
            style: {
              color: '#1558C9',
              weight: 2.75,
              opacity: 0.95,
              fillColor: '#1558C9',
              fillOpacity: 0.08,
            },
          }).addTo(bLayer);
          if (typeof districtLayer?.getBounds === 'function') {
            const b = districtLayer.getBounds();
            if (b && typeof b.isValid === 'function' && b.isValid()) {
              activeBoundsList.push(b);
            }
          }
        } else if (ftype === 'district_hq' && showDistricts) {
          const coords = feat?.geometry?.coordinates;
          const dname = feat?.properties?.name || feat?.properties?.district;
          const isOperational = feat?.properties?.is_operational !== false;
          if (Array.isArray(coords) && coords.length >= 2 && dname) {
            const labelColor = isOperational ? '#1558C9' : '#64748b';
            const labelBg = isOperational ? 'rgba(255,255,255,0.92)' : 'rgba(248,250,252,0.75)';
            const icon = L.divIcon({
              className: 'tn-district-label',
              html: `<div style="font-size:9px;font-weight:600;color:${labelColor};background:${labelBg};padding:1px 4px;border-radius:4px;border:1px solid #cbd5e1;white-space:nowrap;">${dname}${isOperational ? '' : ' (Future)'}</div>`,
              iconSize: [86, 16],
              iconAnchor: [43, 8],
            });
            L.marker([coords[1], coords[0]], { icon, interactive: false }).addTo(dLayer);
          }
        }
      }

      if (activeBoundsList.length > 0 && mapRef.current && typeof mapRef.current.fitBounds === 'function') {
        const combined = activeBoundsList[0];
        for (let i = 1; i < activeBoundsList.length; i += 1) {
          combined.extend(activeBoundsList[i]);
        }
        mapRef.current.fitBounds(combined, { padding: [24, 24], maxZoom: 11 });
      }
    }
  }, [boundaryGeoJson, showDistricts]);

  // Render clustered company markers with distinct styling per role & verification status
  useEffect(() => {
    const layer = clusterLayerRef.current;
    if (!layer) return;

    layer.clearLayers();
    const waypointIds = new Set(waypointCompanies.map((w) => w.id));
    const markers: L.Layer[] = [];

    for (const company of companies) {
      const isSource = company.id === sourceCompany?.id;
      const isDest = company.id === destCompany?.id;
      const wpIdx = waypointIds.has(company.id)
        ? waypointCompanies.findIndex((w) => w.id === company.id)
        : -1;
      const isSelected = company.id === selectedCompany?.id;

      let bg = '#b7791f'; // approximate amber default
      let badgeText = '';
      if (isSource) {
        bg = '#c4532d';
        badgeText = 'A';
      } else if (isDest) {
        bg = '#2f6f8f';
        badgeText = 'B';
      } else if (wpIdx >= 0) {
        bg = '#3f7d4e';
        badgeText = String(wpIdx + 1);
      } else if (company.is_fallback_location) {
        bg = '#b3392f';
      } else if (company.verification_status === 'VERIFIED') {
        bg = '#3f7d4e';
        badgeText = '✓';
      }

      const size = badgeText || isSelected ? 22 : 14;
      const icon = L.divIcon({
        className: 'tn-company-pin',
        html: `<div style="width:${size}px;height:${size}px;border-radius:999px;background:${bg};color:#fffdf8;font-size:10px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fffdf8;box-shadow:0 2px 6px rgba(35,28,20,0.45);">${badgeText}</div>`,
        iconSize: [size, size],
        iconAnchor: [size / 2, size / 2],
      });

      const marker = L.marker([company.effective_latitude, company.effective_longitude], { icon });
      marker.bindPopup(() =>
        buildSafePopup(company, onSetSource, onSetDest, onAddWaypoint, onFindNearest)
      );
      marker.on('click', () => onSelectCompany?.(company));
      markers.push(marker);
    }

    const anyLayer = layer as any;
    if (typeof anyLayer.addLayers === 'function') {
      anyLayer.addLayers(markers);
    } else {
      markers.forEach((m) => layer.addLayer(m));
    }
  }, [
    companies,
    sourceCompany?.id,
    destCompany?.id,
    selectedCompany?.id,
    waypointCompanies,
    onSelectCompany,
    onSetSource,
    onSetDest,
    onAddWaypoint,
    onFindNearest,
  ]);

  // Render branch & hub facility pins cleanly when provided
  useEffect(() => {
    const fLayer = facilityLayerRef.current;
    if (!fLayer) return;
    fLayer.clearLayers();
    for (const s of stops) {
      if (!Number.isFinite(s.latitude) || !Number.isFinite(s.longitude)) continue;
      const isHub = s.role === 'ORIGIN';
      const bg = isHub ? '#1d4ed8' : '#0f172a';
      const icon = L.divIcon({
        className: 'tn-facility-pin',
        html: `<div style="padding:2px 6px;border-radius:999px;background:${bg};color:#fff;font-size:10px;font-weight:700;border:2px solid #fff;box-shadow:0 2px 6px rgba(15,23,42,0.35);white-space:nowrap;">${isHub ? 'HUB' : s.sequence}</div>`,
        iconSize: [28, 22],
        iconAnchor: [14, 11],
      });
      const marker = L.marker([s.latitude, s.longitude], { icon });
      marker.bindTooltip(`${s.label}${s.sublabel ? ` (${s.sublabel})` : ''}`, { direction: 'top' });
      fLayer.addLayer(marker);
    }
  }, [stops]);

  // Render alternative routes (gray) + active route (blue #2563eb) + completed progress (muted)
  useEffect(() => {
    const map = mapRef.current;
    const linesLayer = routeLinesLayerRef.current;
    if (!map || !linesLayer) return;

    linesLayer.clearLayers();
    const boundsPoints: [number, number][] = [];

    // Draw unselected alternatives in muted gray first so active route sits on top
    alternatives.forEach((alt, idx) => {
      if (idx === selectedAlternativeIdx || !alt.geometry || alt.geometry.length < 2) return;
      const pts = alt.geometry.map((p) => [p[0], p[1]] as [number, number]);
      const line = L.polyline(pts, {
        color: '#64748b',
        weight: 4,
        opacity: 0.55,
        dashArray: '6 5',
      }).addTo(linesLayer);
      line.on('click', () => onSelectAlternative?.(idx));

      // Floating clickable ETA/distance pill at route midpoint
      const midPt = pts[Math.floor(pts.length / 2)];
      if (midPt) {
        const durMin = Math.round((alt.duration_s || 0) / 60);
        const distKm = ((alt.distance_m || 0) / 1000).toFixed(1);
        const pillIcon = L.divIcon({
          className: 'tn-route-alt-pill',
          html: `<div style="padding:2px 7px;border-radius:999px;background:#f8fafc;color:#475569;border:1px solid #94a3b8;font-size:10px;font-weight:700;white-space:nowrap;box-shadow:0 1px 4px rgba(15,23,42,0.18);cursor:pointer;">${durMin}m · ${distKm}km</div>`,
          iconSize: [74, 20],
          iconAnchor: [37, 10],
        });
        const pillMarker = L.marker(midPt, { icon: pillIcon }).addTo(linesLayer);
        pillMarker.on('click', () => onSelectAlternative?.(idx));
      }
      pts.forEach((p) => boundsPoints.push(p));
    });

    if (effectivePrimaryGeom && effectivePrimaryGeom.length >= 2) {
      const pts = effectivePrimaryGeom.map((p) => [p[0], p[1]] as [number, number]);
      L.polyline(pts, {
        color: '#2563eb',
        weight: 5,
        opacity: 0.94,
        className: reducedMotion ? undefined : 'lf-route-reveal',
      }).addTo(linesLayer);

      const selAlt = alternatives[selectedAlternativeIdx];
      const midPt = pts[Math.floor(pts.length * 0.45)];
      if (selAlt && midPt) {
        const durMin = Math.round((selAlt.duration_s || 0) / 60);
        const distKm = ((selAlt.distance_m || 0) / 1000).toFixed(1);
        const pillIcon = L.divIcon({
          className: 'tn-route-active-pill',
          html: `<div style="padding:2px 8px;border-radius:999px;background:#2563eb;color:#ffffff;border:1.5px solid #ffffff;font-size:10px;font-weight:700;white-space:nowrap;box-shadow:0 2px 6px rgba(37,99,235,0.45);">${durMin}m · ${distKm}km</div>`,
          iconSize: [78, 22],
          iconAnchor: [39, 11],
        });
        L.marker(midPt, { icon: pillIcon }).addTo(linesLayer);
      }
      pts.forEach((p) => boundsPoints.push(p));
    }

    // Draggable Booking Pickup (P) and Drop (D) pins
    if (pickupPin && Number.isFinite(pickupPin.latitude) && Number.isFinite(pickupPin.longitude)) {
      const pIcon = L.divIcon({
        className: 'tn-booking-pickup-pin',
        html: `<div style="width:26px;height:26px;border-radius:999px;background:#059669;color:#ffffff;font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;border:2px solid #ffffff;box-shadow:0 3px 8px rgba(5,150,105,0.45);">P</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });
      const pm = L.marker([pickupPin.latitude, pickupPin.longitude], {
        icon: pIcon,
        draggable: Boolean(onDragPickupPin),
      }).addTo(linesLayer);
      pm.bindTooltip(pickupPin.label || 'Pickup Pin (Drag to adjust)', { direction: 'top' });
      if (onDragPickupPin) {
        pm.on('dragend', () => {
          const ll = pm.getLatLng();
          onDragPickupPin(ll.lat, ll.lng);
        });
      }
      boundsPoints.push([pickupPin.latitude, pickupPin.longitude]);
    }

    if (dropPin && Number.isFinite(dropPin.latitude) && Number.isFinite(dropPin.longitude)) {
      const dIcon = L.divIcon({
        className: 'tn-booking-drop-pin',
        html: `<div style="width:26px;height:26px;border-radius:999px;background:#2563eb;color:#ffffff;font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;border:2px solid #ffffff;box-shadow:0 3px 8px rgba(37,99,235,0.45);">D</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });
      const dm = L.marker([dropPin.latitude, dropPin.longitude], {
        icon: dIcon,
        draggable: Boolean(onDragDropPin),
      }).addTo(linesLayer);
      dm.bindTooltip(dropPin.label || 'Drop Pin (Drag to adjust)', { direction: 'top' });
      if (onDragDropPin) {
        dm.on('dragend', () => {
          const ll = dm.getLatLng();
          onDragDropPin(ll.lat, ll.lng);
        });
      }
      boundsPoints.push([dropPin.latitude, dropPin.longitude]);
    }

    if (completedGeometry && completedGeometry.length >= 2) {
      const cPts = completedGeometry.map((p) => [p[0], p[1]] as [number, number]);
      L.polyline(cPts, {
        color: '#16a34a',
        weight: 5,
        opacity: 0.85,
      }).addTo(linesLayer);
    }

    stopPins.forEach((sp) => {
      if (!Number.isFinite(sp.latitude) || !Number.isFinite(sp.longitude)) return;
      const wpIcon = L.divIcon({
        className: 'tn-waypoint-pin',
        html: `<div style="width:22px;height:22px;border-radius:999px;background:#030407;color:#D4FF24;font-size:10px;font-weight:800;display:flex;align-items:center;justify-content:center;border:2px solid #ffffff;box-shadow:0 2px 6px rgba(3,4,7,0.4);">${sp.sequence}</div>`,
        iconSize: [22, 22],
        iconAnchor: [11, 11],
      });
      L.marker([sp.latitude, sp.longitude], { icon: wpIcon })
        .addTo(linesLayer)
        .bindTooltip(`${sp.sequence}. ${sp.label}`, { direction: 'top' });
      boundsPoints.push([sp.latitude, sp.longitude]);
    });

    if (focusPoint && Number.isFinite(focusPoint[0]) && Number.isFinite(focusPoint[1])) {
      const focusIcon = L.divIcon({
        className: 'tn-step-focus-pin',
        html: `<div style="width:24px;height:24px;border-radius:999px;background:#D4FF24;color:#030407;font-size:12px;font-weight:900;display:flex;align-items:center;justify-content:center;border:2.5px solid #030407;box-shadow:0 0 0 4px rgba(212,255,36,0.35);">↱</div>`,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });
      L.marker([focusPoint[0], focusPoint[1]], { icon: focusIcon }).addTo(linesLayer);
      if (typeof map.setView === 'function') {
        map.setView([focusPoint[0], focusPoint[1]], Math.max(map.getZoom?.() || 12, 13));
      }
    }

    if (!focusPoint && boundsPoints.length >= 2 && typeof L.latLngBounds === 'function') {
      try {
        map.fitBounds(L.latLngBounds(boundsPoints), { padding: [36, 36], maxZoom: 13 });
      } catch {
        // Safe in headless/mocked DOM
      }
    }
  }, [effectivePrimaryGeom, completedGeometry, alternatives, selectedAlternativeIdx, onSelectAlternative, reducedMotion, pickupPin, dropPin, focusPoint, stopPins, onDragPickupPin, onDragDropPin]);

  // Smooth interpolated live vehicle marker (only transitions between received observations)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (!activeVehicle) {
      if (vehicleMarkerRef.current) {
        map.removeLayer(vehicleMarkerRef.current);
        vehicleMarkerRef.current = null;
      }
      if (vehicleAccCircleRef.current) {
        map.removeLayer(vehicleAccCircleRef.current);
        vehicleAccCircleRef.current = null;
      }
      prevVehiclePosRef.current = null;
      return;
    }

    const targetLat = activeVehicle.latitude;
    const targetLng = activeVehicle.longitude;
    const heading = activeVehicle.heading ?? 0;
    const iconHtml = `<div style="transform:rotate(${heading}deg);width:28px;height:28px;border-radius:999px;background:${
      activeVehicle.isSimulated ? '#0f172a' : '#2563eb'
    };border:2.5px solid #ffffff;color:#ffffff;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;box-shadow:0 3px 10px rgba(15,23,42,0.35);">▲</div>`;
    const icon = L.divIcon({
      className: 'tn-live-vehicle-icon',
      html: iconHtml,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });

    if (!vehicleMarkerRef.current) {
      const marker = L.marker([targetLat, targetLng], { icon }).addTo(map);
      marker.bindTooltip(activeVehicle.label, { direction: 'top' });
      vehicleMarkerRef.current = marker;
      prevVehiclePosRef.current = [targetLat, targetLng];
    } else if (reducedMotion) {
      vehicleMarkerRef.current.setIcon(icon);
      vehicleMarkerRef.current.setLatLng([targetLat, targetLng]);
      prevVehiclePosRef.current = [targetLat, targetLng];
    } else {
      const marker = vehicleMarkerRef.current;
      marker.setIcon(icon);
      const startPos = prevVehiclePosRef.current || [targetLat, targetLng];
      const startTime = performance.now();
      const durationMs = 450;

      if (animFrameRef.current !== null) cancelAnimationFrame(animFrameRef.current);
      const animate = (now: number) => {
        const t = Math.min(1, (now - startTime) / durationMs);
        const lat = startPos[0] + (targetLat - startPos[0]) * t;
        const lng = startPos[1] + (targetLng - startPos[1]) * t;
        marker.setLatLng([lat, lng]);
        if (t < 1) {
          animFrameRef.current = requestAnimationFrame(animate);
        } else {
          prevVehiclePosRef.current = [targetLat, targetLng];
        }
      };
      animFrameRef.current = requestAnimationFrame(animate);
    }

    if (activeVehicle.accuracyM && activeVehicle.accuracyM > 0 && typeof (L as any).circle === 'function') {
      if (vehicleAccCircleRef.current) {
        vehicleAccCircleRef.current.setLatLng([targetLat, targetLng]);
        vehicleAccCircleRef.current.setRadius(activeVehicle.accuracyM);
      } else {
        vehicleAccCircleRef.current = (L as any).circle([targetLat, targetLng], {
          radius: activeVehicle.accuracyM,
          color: activeVehicle.isSimulated ? '#b7791f' : '#2f6f8f',
          fillOpacity: 0.12,
          weight: 1,
        }).addTo(map);
      }
    }

    if (followVehicle) {
      map.setView([targetLat, targetLng], Math.max(map.getZoom?.() || 10, 11));
    }
  }, [activeVehicle, followVehicle]);

  const handleLocateMe = () => {
    if (!navigator.geolocation || !mapRef.current) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      mapRef.current?.setView([pos.coords.latitude, pos.coords.longitude], 13);
      onMapClickCoords?.(pos.coords.latitude, pos.coords.longitude);
    });
  };

  const handleFitRoute = () => {
    if (!mapRef.current || !primaryGeometry || primaryGeometry.length < 2) return;
    if (typeof L.latLngBounds === 'function') {
      mapRef.current.fitBounds(
        L.latLngBounds(primaryGeometry.map((p) => [p[0], p[1]] as [number, number])),
        { padding: [36, 36], maxZoom: 13 }
      );
    }
  };

  const handleToggleFullscreen = () => {
    if (!wrapperRef.current) return;
    if (!document.fullscreenElement && wrapperRef.current.requestFullscreen) {
      wrapperRef.current.requestFullscreen().catch(() => {});
      setIsFullscreen(true);
    } else if (document.fullscreenElement && document.exitFullscreen) {
      document.exitFullscreen().catch(() => {});
      setIsFullscreen(false);
    }
  };

  return (
    <div
      ref={wrapperRef}
      className={`relative rounded-[var(--radius-card)] overflow-hidden border border-[var(--color-line)] bg-[var(--color-paper-2)] shadow-card ${
        pinPickingMode ? 'ring-2 ring-[var(--color-accent)]' : ''
      }`}
    >
      <div
        ref={mapContainerRef}
        data-testid="tn-logistics-map"
        className={`w-full ${effectiveHeight}`}
      />

      {/* Top-Left North-Up & Mode Indicator */}
      <div className="absolute top-3 left-3 z-[400] flex flex-wrap items-center gap-1.5 pointer-events-none">
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[var(--color-surface)]/95 border border-[var(--color-line)] text-[10px] font-mono font-semibold text-[var(--color-ink)] shadow-sm">
          <Compass className="w-3 h-3 text-[var(--color-accent)]" />
          North-Up
        </span>
        {pinPickingMode && (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[var(--color-accent)] text-[#fffdf8] text-[10px] font-mono font-semibold shadow-sm">
            <Crosshair className="w-3 h-3" />
            Click Map inside Tamil Nadu to Set Pin
          </span>
        )}
      </div>

      {/* Right Map Control Stack (Google Maps–style controls) */}
      <div className="absolute top-3 right-3 z-[400] flex flex-col gap-1.5">
        <button
          type="button"
          title="Zoom In"
          onClick={() => mapRef.current?.zoomIn()}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        <button
          type="button"
          title="Zoom Out"
          onClick={() => mapRef.current?.zoomOut()}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          type="button"
          title="Reset Tamil Nadu View"
          onClick={() => mapRef.current?.setView(TN_CENTER, 7)}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          <RotateCcw className="w-4 h-4" />
        </button>
        <button
          type="button"
          title="Fit Active Route"
          onClick={handleFitRoute}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          <Crosshair className="w-4 h-4" />
        </button>
        <button
          type="button"
          title="Current GPS Location"
          onClick={handleLocateMe}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          <LocateFixed className="w-4 h-4" />
        </button>
        <button
          type="button"
          title={showDistricts ? 'Hide 38 District Labels' : 'Show 38 District Labels'}
          onClick={() => setShowDistricts((v) => !v)}
          className={`w-9 h-9 rounded-lg border flex items-center justify-center shadow-sm cursor-pointer ${
            showDistricts
              ? 'bg-[var(--color-accent-50)] border-[var(--color-accent)] text-[var(--color-accent)]'
              : 'bg-[var(--color-surface)] border-[var(--color-line)] text-[var(--color-ink)]'
          }`}
        >
          <Layers className="w-4 h-4" />
        </button>
        <button
          type="button"
          title={isFullscreen ? 'Exit Fullscreen' : 'Fullscreen Map'}
          onClick={handleToggleFullscreen}
          className="w-9 h-9 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-ink)] flex items-center justify-center shadow-sm hover:bg-[var(--color-paper-2)] cursor-pointer"
        >
          {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
        </button>
      </div>

      {/* Follow Vehicle Recenter Floating Pill */}
      {activeVehicle && !followVehicle && onToggleFollowVehicle && (
        <button
          type="button"
          onClick={() => onToggleFollowVehicle(true)}
          className="absolute bottom-4 right-4 z-[400] inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[var(--color-info)] text-[#fffdf8] text-xs font-semibold shadow-pop cursor-pointer"
        >
          <LocateFixed className="w-3.5 h-3.5" />
          Recenter on Vehicle
        </button>
      )}
    </div>
  );
};
