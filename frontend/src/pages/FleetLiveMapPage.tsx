import React, { useState, useEffect, useMemo, useRef } from 'react';
import L from 'leaflet';
import {
  Truck,
  Bike,
  Navigation,
  Radio,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Search,
  RefreshCw,
  MapPin,
  Compass,
  X,
} from 'lucide-react';
import { routeApi, branchApi } from '../api';
import { DeliveryRoute, RouteAlert, Branch, DriverBreadcrumb, RouteTrailResponse } from '../types';
import { useEventStream } from '../hooks/useEventStream';
import { Badge } from '../components/Badge';

interface LiveDriverState {
  driverId: number;
  driverName: string;
  vehicleNumber: string;
  vehicleType: string;
  routeId: number;
  routeCode: string;
  latitude: number;
  longitude: number;
  heading?: number;
  speedKmh?: number;
  accuracyM?: number;
  lastUpdated: string;
  status: 'EN_ROUTE' | 'IDLE' | 'DELAYED' | 'OFF_ROUTE';
  completedStops: number;
  totalStops: number;
  alerts: RouteAlert[];
}

export const FleetLiveMapPage: React.FC = () => {
  const [routes, setRoutes] = useState<DeliveryRoute[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<number | null>(null);
  const [selectedDriverId, setSelectedDriverId] = useState<number | null>(null);
  const [activeTrail, setActiveTrail] = useState<DriverBreadcrumb[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'EN_ROUTE' | 'ALERT' | 'IDLE'>('ALL');
  const [loading, setLoading] = useState(true);
  const [resolvingAlertId, setResolvingAlertId] = useState<number | null>(null);

  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const trailLayerRef = useRef<L.Polyline | null>(null);
  const routeLayerRef = useRef<L.Polyline | null>(null);

  // Fetch initial fleet routes and branches
  const fetchData = async () => {
    try {
      setLoading(true);
      const [fetchedRoutes, fetchedBranches] = await Promise.all([
        routeApi.list(),
        branchApi.list(),
      ]);
      setRoutes(fetchedRoutes);
      setBranches(fetchedBranches);
      if (fetchedBranches.length > 0 && selectedBranchId === null) {
        setSelectedBranchId(fetchedBranches[0].id);
      }
    } catch (err) {
      console.error('Failed to load fleet data:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  // Real-time Event Stream for fleet updates
  const { status: streamStatus, reconnect } = useEventStream('/routes/live/fleet', {
    useStreamToken: true,
    fallbackPollingIntervalMs: 10000,
    onPollFallback: async () => {
      try {
        const freshRoutes = await routeApi.list();
        setRoutes(freshRoutes);
      } catch (err) {
        console.warn('Fleet polling fallback failed:', err);
      }
    },
    onMessage: (event) => {
      if (event.type === 'FLEET_LOCATION_UPDATED' || event.type === 'ETA_CHANGED') {
        setRoutes((prevRoutes) =>
          prevRoutes.map((r) => {
            if (r.id === event.route_id) {
              return {
                ...r,
                current_latitude: event.latitude ?? r.current_latitude,
                current_longitude: event.longitude ?? r.current_longitude,
                last_telemetry_at: event.timestamp ?? new Date().toISOString(),
                completed_stops: event.completed_stops ?? r.completed_stops,
                total_stops: event.total_stops ?? r.total_stops,
              };
            }
            return r;
          })
        );
      } else if (event.type === 'ALERT_OFF_ROUTE' || event.type === 'ALERT_LATE') {
        fetchData();
      }
    },
  });

  // Transform active routes into Driver states
  const liveDrivers: LiveDriverState[] = useMemo(() => {
    return routes
      .filter((r) => r.status === 'DISPATCHED' || r.status === 'IN_PROGRESS')
      .map((r) => {
        const hasCoords = r.current_latitude != null && r.current_longitude != null;
        const lat = hasCoords ? (r.current_latitude as number) : (r.start_latitude || 12.9716);
        const lng = hasCoords ? (r.current_longitude as number) : (r.start_longitude || 77.5946);

        return {
          driverId: r.driver_id || 0,
          driverName: r.driver_name || 'Driver',
          vehicleNumber: r.vehicle_number || 'Fleet Vehicle',
          vehicleType: r.vehicle_type || 'BIKE',
          routeId: r.id,
          routeCode: r.route_code,
          latitude: lat,
          longitude: lng,
          lastUpdated: r.last_telemetry_at || r.updated_at || r.created_at,
          status: (r.status === 'IN_PROGRESS' ? 'EN_ROUTE' : 'IDLE') as 'EN_ROUTE' | 'IDLE',
          completedStops: r.completed_stops || 0,
          totalStops: r.total_stops || 0,
          alerts: [],
        };
      });
  }, [routes]);

  // Filter drivers based on search and status
  const filteredDrivers = useMemo(() => {
    return liveDrivers.filter((d) => {
      const matchesSearch =
        d.driverName.toLowerCase().includes(searchQuery.toLowerCase()) ||
        d.vehicleNumber.toLowerCase().includes(searchQuery.toLowerCase()) ||
        d.routeCode.toLowerCase().includes(searchQuery.toLowerCase());

      if (!matchesSearch) return false;
      if (statusFilter === 'ALL') return true;
      if (statusFilter === 'EN_ROUTE') return d.status === 'EN_ROUTE';
      if (statusFilter === 'IDLE') return d.status === 'IDLE';
      if (statusFilter === 'ALERT') return d.alerts.length > 0;
      return true;
    });
  }, [liveDrivers, searchQuery, statusFilter]);

  const selectedDriver = useMemo(() => {
    return liveDrivers.find((d) => d.driverId === selectedDriverId) || null;
  }, [liveDrivers, selectedDriverId]);

  // Fetch trail when a driver is selected
  useEffect(() => {
    if (selectedDriver) {
      routeApi
        .getRouteTrail(selectedDriver.routeId)
        .then((res: RouteTrailResponse) => setActiveTrail(res.breadcrumbs || []))
        .catch(() => setActiveTrail([]));
    } else {
      setActiveTrail([]);
    }
  }, [selectedDriver]);

  // Resolve alert handler
  const handleResolveAlert = async (alertId: number) => {
    try {
      setResolvingAlertId(alertId);
      await routeApi.resolveRouteAlert(alertId);
      await fetchData();
    } catch (err) {
      console.error('Failed to resolve alert:', err);
    } finally {
      setResolvingAlertId(null);
    }
  };

  // Initialize Leaflet Map
  useEffect(() => {
    if (!mapContainerRef.current) return;

    if (!mapInstanceRef.current) {
      const map = L.map(mapContainerRef.current, {
        center: [12.9716, 77.5946],
        zoom: 12,
        zoomControl: false,
      });

      L.control.zoom({ position: 'bottomright' }).addTo(map);

      // Warm paper-style OSM tile layer
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19,
      }).addTo(map);

      markersLayerRef.current = L.layerGroup().addTo(map);
      mapInstanceRef.current = map;
    }

    const map = mapInstanceRef.current;
    const markersGroup = markersLayerRef.current;
    if (!map || !markersGroup) return;

    markersGroup.clearLayers();

    // Render Depot Markers
    branches.forEach((b) => {
      if (b.latitude && b.longitude) {
        const depotIcon = L.divIcon({
          className: 'custom-depot-pin',
          html: `
            <div style="background-color: var(--color-ink); color: #fff; border-radius: 999px; padding: 6px; box-shadow: 0 4px 12px rgba(43,33,24,0.25); display: flex; align-items: center; justify-content: center; width: 32px; height: 32px; border: 2px solid var(--color-paper);">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path><polyline points="9 22 9 12 15 12 15 22"></polyline></svg>
            </div>
          `,
          iconSize: [32, 32],
          iconAnchor: [16, 16],
        });

        L.marker([b.latitude, b.longitude], { icon: depotIcon })
          .bindPopup(`<b>${b.branch_name}</b><br/><span style="font-size: 11px; color: #6b5d4f;">${b.city}, PIN ${b.pincode}</span>`)
          .addTo(markersGroup);
      }
    });

    // Render Active Driver Markers
    filteredDrivers.forEach((driver) => {
      const isSelected = driver.driverId === selectedDriverId;
      const isBike = driver.vehicleType === 'BIKE';
      const bgColor = isSelected ? 'var(--color-accent)' : 'var(--color-accent-2)';

      const driverIcon = L.divIcon({
        className: 'custom-driver-pin',
        html: `
          <div style="cursor: pointer; display: flex; flex-direction: column; align-items: center;">
            <div style="background-color: ${bgColor}; color: #fff; border-radius: 999px; padding: 6px; box-shadow: 0 4px 14px rgba(43,33,24,0.3); border: 2.5px solid #fff; display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; transform: scale(${isSelected ? 1.2 : 1.0}); transition: transform 0.2s;">
              ${
                isBike
                  ? '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18.5" cy="17.5" r="3.5"></circle><circle cx="5.5" cy="17.5" r="3.5"></circle><circle cx="15" cy="5" r="1"></circle><path d="M12 17.5V14l-3-3 4-3 2 3h2"></path></svg>'
                  : '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"></path><path d="M15 18H9"></path><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"></path><circle cx="17" cy="18" r="2"></circle><circle cx="7" cy="18" r="2"></circle></svg>'
              }
            </div>
            <span style="font-family: var(--font-mono); font-size: 10px; font-weight: 700; background: var(--color-surface); color: var(--color-ink); padding: 2px 6px; border-radius: 999px; margin-top: 3px; border: 1px solid var(--color-line); white-space: nowrap; box-shadow: 0 2px 6px rgba(0,0,0,0.08);">
              ${driver.driverName.split(' ')[0]}
            </span>
          </div>
        `,
        iconSize: [40, 56],
        iconAnchor: [20, 28],
      });

      const marker = L.marker([driver.latitude, driver.longitude], { icon: driverIcon }).addTo(markersGroup);
      marker.on('click', () => {
        setSelectedDriverId(driver.driverId);
      });
    });

    // Draw active breadcrumb trail if present
    if (trailLayerRef.current) {
      trailLayerRef.current.remove();
      trailLayerRef.current = null;
    }

    if (activeTrail.length >= 2) {
      const trailCoords: [number, number][] = activeTrail.map((b) => [b.latitude, b.longitude]);
      trailLayerRef.current = L.polyline(trailCoords, {
        color: 'var(--color-accent)',
        weight: 4,
        dashArray: '6, 6',
        opacity: 0.8,
      }).addTo(map);
    }

    // Auto-fit bounds if drivers exist
    if (selectedDriver) {
      map.panTo([selectedDriver.latitude, selectedDriver.longitude], { animate: true });
    } else if (filteredDrivers.length > 0) {
      const groupBounds = L.latLngBounds(filteredDrivers.map((d) => [d.latitude, d.longitude]));
      map.fitBounds(groupBounds, { padding: [50, 50], maxZoom: 14 });
    }
  }, [branches, filteredDrivers, selectedDriverId, selectedDriver, activeTrail]);

  // Clean up Leaflet on unmount
  useEffect(() => {
    return () => {
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
    };
  }, []);

  return (
    <div className="flex flex-col h-[calc(100vh-64px)] overflow-hidden bg-[var(--color-paper)]">
      {/* Top Operations Action Bar */}
      <div className="h-14 border-b border-[var(--color-line)] bg-[var(--color-surface)] px-6 flex items-center justify-between shrink-0 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-full bg-[var(--color-paper-2)] border border-[var(--color-line)] flex items-center justify-center text-[var(--color-accent)] shadow-xs">
            <Radio className="w-4 h-4 animate-pulse" />
          </div>
          <div>
            <h1 className="font-heading font-semibold text-lg text-[var(--color-ink)] leading-none flex items-center gap-2">
              Fleet Live Operations
              <span className="font-mono text-[10px] tracking-wider uppercase px-2 py-0.5 rounded-full bg-[var(--color-paper-2)] border border-[var(--color-line)] text-[var(--color-ink-2)]">
                Shipday Class
              </span>
            </h1>
          </div>
        </div>

        {/* Live SSE Status Pill */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 px-3 py-1 rounded-full border border-[var(--color-line)] bg-[var(--color-paper)] shadow-xs">
            <span
              className={`w-2.5 h-2.5 rounded-full ${
                streamStatus === 'LIVE'
                  ? 'bg-emerald-500 animate-ping'
                  : streamStatus === 'RECONNECTING' || streamStatus === 'CONNECTING'
                  ? 'bg-amber-500 animate-pulse'
                  : 'bg-rose-500'
              }`}
            />
            <span className="font-mono text-xs font-semibold uppercase text-[var(--color-ink)]">
              {streamStatus}
            </span>
            {streamStatus === 'OFFLINE' && (
              <button
                onClick={reconnect}
                className="text-xs text-[var(--color-accent)] hover:underline flex items-center gap-1 ml-1"
              >
                <RefreshCw className="w-3 h-3" /> Retry
              </button>
            )}
          </div>

          <button
            onClick={fetchData}
            disabled={loading}
            className="p-2 rounded-full border border-[var(--color-line)] text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-paper-2)] transition-colors min-h-[36px] min-w-[36px] flex items-center justify-center cursor-pointer shadow-xs"
            title="Refresh fleet positions"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Main Container: Sidebar + Map */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Left Side Panel: Driver & Fleet List */}
        <div className="w-96 border-r border-[var(--color-line)] bg-[var(--color-paper-2)] flex flex-col z-20 shadow-md">
          {/* Search & Status Filters */}
          <div className="p-4 border-b border-[var(--color-line)] bg-[var(--color-surface)] space-y-3">
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--color-ink-2)]" />
              <input
                type="text"
                placeholder="Search driver, vehicle, or route..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-3 py-1.5 text-sm rounded-lg border border-[var(--color-line)] bg-[var(--color-paper)] text-[var(--color-ink)] placeholder-[var(--color-ink-2)] focus:outline-none focus:ring-1 focus:ring-[var(--color-accent)]"
              />
            </div>

            {/* Filter Pills */}
            <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs">
              {(['ALL', 'EN_ROUTE', 'ALERT', 'IDLE'] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setStatusFilter(tab)}
                  className={`px-3 py-1 rounded-full font-mono font-semibold transition-colors shrink-0 ${
                    statusFilter === tab
                      ? 'bg-[var(--color-accent)] text-white shadow-xs'
                      : 'bg-[var(--color-paper)] text-[var(--color-ink-2)] hover:text-[var(--color-ink)] border border-[var(--color-line)]'
                  }`}
                >
                  {tab === 'ALL' && `All (${liveDrivers.length})`}
                  {tab === 'EN_ROUTE' && `En Route (${liveDrivers.filter((d) => d.status === 'EN_ROUTE').length})`}
                  {tab === 'ALERT' && `Alerts (${liveDrivers.filter((d) => d.alerts.length > 0).length})`}
                  {tab === 'IDLE' && `Idle (${liveDrivers.filter((d) => d.status === 'IDLE').length})`}
                </button>
              ))}
            </div>
          </div>

          {/* Drivers List */}
          <div className="flex-1 overflow-y-auto divide-y divide-[var(--color-line)]">
            {filteredDrivers.length === 0 ? (
              <div className="p-8 text-center text-[var(--color-ink-2)]">
                <MapPin className="w-8 h-8 mx-auto mb-2 opacity-40 text-[var(--color-accent)]" />
                <p className="font-heading font-medium text-sm text-[var(--color-ink)]">No active drivers</p>
                <p className="text-xs mt-1">No dispatched drivers match your current filter.</p>
              </div>
            ) : (
              filteredDrivers.map((driver) => {
                const isSelected = driver.driverId === selectedDriverId;
                return (
                  <div
                    key={driver.driverId}
                    onClick={() => setSelectedDriverId(driver.driverId)}
                    className={`p-3.5 cursor-pointer transition-all ${
                      isSelected
                        ? 'bg-[var(--color-surface)] border-l-4 border-l-[var(--color-accent)] shadow-xs'
                        : 'hover:bg-[var(--color-surface)]/60'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <div
                          className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 text-white ${
                            isSelected ? 'bg-[var(--color-accent)]' : 'bg-[var(--color-accent-2)]'
                          }`}
                        >
                          {driver.vehicleType === 'BIKE' ? (
                            <Bike className="w-4 h-4" />
                          ) : (
                            <Truck className="w-4 h-4" />
                          )}
                        </div>
                        <div>
                          <h4 className="font-heading font-semibold text-sm text-[var(--color-ink)] leading-tight">
                            {driver.driverName}
                          </h4>
                          <p className="font-mono text-xs text-[var(--color-ink-2)] mt-0.5">
                            {driver.vehicleNumber} • {driver.vehicleType}
                          </p>
                        </div>
                      </div>

                      <Badge
                        status={driver.status}
                        variant="status"
                      />
                    </div>

                    <div className="mt-2.5 flex items-center justify-between text-xs text-[var(--color-ink-2)] font-mono">
                      <span>Route: {driver.routeCode}</span>
                      <span>
                        Stops: {driver.completedStops}/{driver.totalStops}
                      </span>
                    </div>

                    {driver.alerts.length > 0 && (
                      <div className="mt-2 space-y-1">
                        {driver.alerts.map((a) => (
                          <div
                            key={a.id}
                            className="flex items-center justify-between gap-2 px-2 py-1 rounded bg-rose-50 border border-rose-200 text-rose-800 text-[11px]"
                          >
                            <span className="flex items-center gap-1 font-medium truncate">
                              <AlertTriangle className="w-3 h-3 shrink-0" /> {a.message}
                            </span>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleResolveAlert(a.id);
                              }}
                              disabled={resolvingAlertId === a.id}
                              className="text-[10px] font-bold underline hover:no-underline shrink-0"
                            >
                              Resolve
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Center / Right: Leaflet Interactive Map */}
        <div className="flex-1 relative h-full">
          <div ref={mapContainerRef} className="w-full h-full z-10" />

          {/* Selected Driver Inspection Drawer */}
          {selectedDriver && (
            <div className="absolute top-4 right-4 z-20 w-80 bg-[var(--color-surface)] border border-[var(--color-line)] rounded-xl shadow-pop p-4 space-y-3">
              <div className="flex items-start justify-between border-b border-[var(--color-line)] pb-3">
                <div>
                  <h3 className="font-heading font-semibold text-base text-[var(--color-ink)]">
                    {selectedDriver.driverName}
                  </h3>
                  <p className="font-mono text-xs text-[var(--color-ink-2)]">
                    {selectedDriver.vehicleNumber} ({selectedDriver.vehicleType})
                  </p>
                </div>
                <button
                  onClick={() => setSelectedDriverId(null)}
                  className="p-1 rounded-full text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)] cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="space-y-2 text-xs">
                <div className="flex justify-between py-1 border-b border-[var(--color-line)]/50">
                  <span className="text-[var(--color-ink-2)] flex items-center gap-1.5">
                    <Navigation className="w-3.5 h-3.5 text-[var(--color-accent)]" /> Active Route
                  </span>
                  <span className="font-mono font-semibold text-[var(--color-ink)]">
                    {selectedDriver.routeCode}
                  </span>
                </div>

                <div className="flex justify-between py-1 border-b border-[var(--color-line)]/50">
                  <span className="text-[var(--color-ink-2)] flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-[var(--color-accent-2)]" /> Stops Progress
                  </span>
                  <span className="font-mono font-semibold text-[var(--color-ink)]">
                    {selectedDriver.completedStops} / {selectedDriver.totalStops} completed
                  </span>
                </div>

                <div className="flex justify-between py-1 border-b border-[var(--color-line)]/50">
                  <span className="text-[var(--color-ink-2)] flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-amber-600" /> GPS Last Ping
                  </span>
                  <span className="font-mono text-[var(--color-ink)]">
                    {new Date(selectedDriver.lastUpdated).toLocaleTimeString()}
                  </span>
                </div>
              </div>

              {activeTrail.length > 0 && (
                <div className="pt-2 border-t border-[var(--color-line)]">
                  <p className="font-mono text-[11px] text-[var(--color-ink-2)] flex items-center gap-1">
                    <Compass className="w-3.5 h-3.5 text-[var(--color-accent)]" /> Breadcrumbs active (
                    {activeTrail.length} recorded points)
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
