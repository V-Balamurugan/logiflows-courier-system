import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
  Clock,
  Compass,
  Download,
  FileSpreadsheet,
  Layers,
  MapPin,
  Navigation,
  Play,
  Plus,
  RefreshCw,
  Route as RouteIcon,
  Send,
  Sparkles,
  Truck,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { branchApi, employeeApi, parcelApi, routeApi, vehicleApi } from '../api';
import { Badge } from '../components/Badge';
import { LeafletMap, MapStopMarker } from '../components/LeafletMap';
import { Modal } from '../components/Modal';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { MetricCard } from '../design-system/components/MetricCard';
import {
  Branch,
  DeliveryRoute,
  Parcel,
  RouteObjective,
  RoutePreviewResponse,
  RouteStatus,
  RouteStop,
  RouteStopInput,
  RouteStopStatus,
  RouteStopType,
  RouteAlert,
  RouteAutoAssignResponse,
  RouteImportStopsResponse,
  RouteImportStopItem,
  GoogleDirectionsResponse,
  StopPriority,
  User,
  Vehicle,
} from '../types';

const DELIVERY_ELIGIBLE = new Set([
  'PICKED_UP',
  'AT_ORIGIN_BRANCH',
  'AT_DESTINATION_BRANCH',
  'DELIVERY_FAILED',
]);
const PICKUP_ELIGIBLE = new Set(['BOOKED', 'PICKUP_SCHEDULED']);

const extractError = (err: unknown, fallback: string): string => {
  const axiosErr = err as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = axiosErr?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string };
    if (first?.msg) return first.msg;
  }
  return axiosErr?.message || fallback;
};

export const RoutesPage: React.FC = () => {
  const { user } = useAuth();
  const isManager =
    user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN' || user?.role === 'BRANCH_MANAGER';

  const [routes, setRoutes] = useState<DeliveryRoute[]>([]);
  const [selectedRoute, setSelectedRoute] = useState<DeliveryRoute | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [routeDirections, setRouteDirections] = useState<GoogleDirectionsResponse | null>(null);
  const [selectedAltId, setSelectedAltId] = useState<string | null>(null);
  const [selectedStepCoord, setSelectedStepCoord] = useState<[number, number] | null>(null);
  const [loadingDirections, setLoadingDirections] = useState(false);

  // Reference data for managers
  const [branches, setBranches] = useState<Branch[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<User[]>([]);
  const [parcels, setParcels] = useState<Parcel[]>([]);

  // Planner Mode
  const [plannerOpen, setPlannerOpen] = useState(false);
  const [planBranchId, setPlanBranchId] = useState<string>('');
  const [planVehicleId, setPlanVehicleId] = useState<string>('');
  const [planDriverId, setPlanDriverId] = useState<string>('');
  const [planObjective, setPlanObjective] = useState<RouteObjective>('FASTEST');
  const [planReturnToHub, setPlanReturnToHub] = useState(true);
  const [planNotes, setPlanNotes] = useState('');
  const [selectedParcelStops, setSelectedParcelStops] = useState<Record<number, RouteStopType>>({});
  const [adhocStops, setAdhocStops] = useState<RouteStopInput[]>([]);
  const [adhocForm, setAdhocForm] = useState({
    location_name: '',
    latitude: '',
    longitude: '',
    stop_type: 'DELIVERY' as RouteStopType,
  });
  const [previewResult, setPreviewResult] = useState<RoutePreviewResponse | null>(null);

  // Dispatch Modal
  const [dispatchModalOpen, setDispatchModalOpen] = useState(false);
  const [dispatchForm, setDispatchForm] = useState({
    vehicle_id: '',
    driver_id: '',
    notes: '',
    low_confidence_override_reason: '',
  });

  // Allocation Recommendations Modal
  const [allocModalOpen, setAllocModalOpen] = useState(false);
  const [allocRecs, setAllocRecs] = useState<any | null>(null);
  const [loadingAllocRecs, setLoadingAllocRecs] = useState(false);

  // Cancel Modal
  const [cancelModalOpen, setCancelModalOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState('');

  // Stop Execution Modal
  const [stopTarget, setStopTarget] = useState<RouteStop | null>(null);
  const [stopForm, setStopForm] = useState({
    status: 'COMPLETED' as RouteStopStatus,
    latitude: '',
    longitude: '',
    failure_reason: '',
    notes: '',
  });

  // Route Alerts & Resolution
  const [routeAlerts, setRouteAlerts] = useState<RouteAlert[]>([]);
  const [resolvingAlertId, setResolvingAlertId] = useState<number | null>(null);

  // Bulk Stop Import Modal
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [importBranchId, setImportBranchId] = useState<string>('');
  const [importCsvText, setImportCsvText] = useState('');
  const [importResult, setImportResult] = useState<RouteImportStopsResponse | null>(null);
  const [importingStops, setImportingStops] = useState(false);

  // Fleet Auto-Assign Modal
  const [autoAssignModalOpen, setAutoAssignModalOpen] = useState(false);
  const [autoAssignBranchId, setAutoAssignBranchId] = useState<string>('');
  const [autoAssignObjective, setAutoAssignObjective] = useState<RouteObjective>('FASTEST');
  const [autoAssignSelectedParcels, setAutoAssignSelectedParcels] = useState<number[]>([]);
  const [autoAssignSelectedVehicles, setAutoAssignSelectedVehicles] = useState<number[]>([]);
  const [autoAssignResult, setAutoAssignResult] = useState<RouteAutoAssignResponse | null>(null);
  const [autoAssigning, setAutoAssigning] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const routeData = await routeApi.list(
        statusFilter !== 'ALL' ? { status: statusFilter as RouteStatus } : undefined
      );
      setRoutes(routeData);
      setSelectedRoute((prev) => {
        if (routeData.length === 0) return null;
        if (prev) {
          const match = routeData.find((r) => r.id === prev.id);
          if (match) return match;
        }
        return routeData[0];
      });

      if (isManager) {
        const [brData, vehData, empData, pclData] = await Promise.all([
          branchApi.list({ is_active: true }),
          vehicleApi.list(),
          employeeApi.list({ is_active: true }),
          parcelApi.list(),
        ]);
        setBranches(brData);
        setVehicles(vehData.filter((v) => v.is_active && v.status !== 'RETIRED'));
        setDrivers(
          empData.filter(
            (e) => e.is_active && (e.role === 'DELIVERY_AGENT' || e.role === 'BRANCH_MANAGER')
          )
        );
        setParcels(pclData);

        if (!planBranchId) {
          const preferredBranch =
            (user?.branch_id && brData.find((b) => b.id === user.branch_id)) ||
            brData.find((b) => b.latitude != null && b.longitude != null) ||
            brData[0];
          if (preferredBranch) {
            setPlanBranchId(String(preferredBranch.id));
          }
        }
      }
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to load route optimization data.'));
    } finally {
      setLoading(false);
    }
  }, [isManager, planBranchId, statusFilter, user?.branch_id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const activeBranchId = planBranchId ? Number(planBranchId) : undefined;

  const branchParcels = useMemo(() => {
    if (!activeBranchId) return [];
    return parcels.filter((p) => {
      const touchesBranch = p.origin_branch_id === activeBranchId || p.dest_branch_id === activeBranchId;
      if (!touchesBranch) return false;
      return DELIVERY_ELIGIBLE.has(p.delivery_status) || PICKUP_ELIGIBLE.has(p.delivery_status);
    });
  }, [activeBranchId, parcels]);

  const branchVehicles = useMemo(() => {
    if (!activeBranchId) return vehicles;
    return vehicles.filter((v) => !v.branch_id || v.branch_id === activeBranchId);
  }, [activeBranchId, vehicles]);

  const branchDrivers = useMemo(() => {
    if (!activeBranchId) return drivers;
    return drivers.filter((d) => !d.branch_id || d.branch_id === activeBranchId);
  }, [activeBranchId, drivers]);

  const buildPlannerStops = (): RouteStopInput[] => {
    const parcelStops: RouteStopInput[] = Object.entries(selectedParcelStops).map(
      ([parcelIdStr, stopType]) => ({
        parcel_id: Number(parcelIdStr),
        stop_type: stopType,
      })
    );
    return [...parcelStops, ...adhocStops];
  };

  const toggleParcelSelection = (parcel: Parcel) => {
    setPreviewResult(null);
    setSelectedParcelStops((prev) => {
      const next = { ...prev };
      if (next[parcel.id]) {
        delete next[parcel.id];
      } else {
        next[parcel.id] = PICKUP_ELIGIBLE.has(parcel.delivery_status) ? 'PICKUP' : 'DELIVERY';
      }
      return next;
    });
  };

  const handleAddAdhocStop = () => {
    const lat = Number(adhocForm.latitude);
    const lng = Number(adhocForm.longitude);
    if (!adhocForm.location_name.trim() || !Number.isFinite(lat) || !Number.isFinite(lng)) {
      setErrorMsg('Provide a stop label along with valid latitude and longitude.');
      return;
    }
    setPreviewResult(null);
    setErrorMsg(null);
    setAdhocStops((prev) => [
      ...prev,
      {
        stop_type: adhocForm.stop_type,
        location_name: adhocForm.location_name.trim(),
        latitude: lat,
        longitude: lng,
      },
    ]);
    setAdhocForm({ location_name: '', latitude: '', longitude: '', stop_type: 'DELIVERY' });
  };

  const handlePreviewRoute = async () => {
    if (!activeBranchId) {
      setErrorMsg('Select a branch hub with coordinates configured.');
      return;
    }
    const stops = buildPlannerStops();
    if (stops.length === 0) {
      setErrorMsg('Select at least one parcel or add an ad-hoc stop to preview.');
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await routeApi.preview({
        branch_id: activeBranchId,
        vehicle_id: planVehicleId ? Number(planVehicleId) : undefined,
        objective: planObjective,
        return_to_hub: planReturnToHub,
        stops,
      });
      setPreviewResult(res);
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to compute route preview.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateRoute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBranchId) {
      setErrorMsg('Select a branch hub first.');
      return;
    }
    const stops = buildPlannerStops();
    if (stops.length === 0) {
      setErrorMsg('Select at least one parcel or add an ad-hoc stop.');
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const created = await routeApi.create({
        branch_id: activeBranchId,
        vehicle_id: planVehicleId ? Number(planVehicleId) : undefined,
        driver_id: planDriverId ? Number(planDriverId) : undefined,
        objective: planObjective,
        return_to_hub: planReturnToHub,
        stops,
        notes: planNotes.trim() || undefined,
      });
      setSelectedRoute(created);
      setPlannerOpen(false);
      setPreviewResult(null);
      setSelectedParcelStops({});
      setAdhocStops([]);
      setPlanNotes('');
      setBannerMsg(
        `Route ${created.route_code} saved (${created.total_distance_km.toFixed(1)} km, saved ${created.distance_saved_km.toFixed(1)} km).`
      );
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to create optimized route plan.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReoptimizeSelected = async (objective: RouteObjective) => {
    if (!selectedRoute) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.reoptimize(selectedRoute.id, {
        objective,
        expected_version_id: selectedRoute.version_id,
      });
      setSelectedRoute(updated);
      setBannerMsg(`Route ${updated.route_code} re-optimized (${updated.optimization_objective}).`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to re-optimize route.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleMoveStop = async (stopId: number, direction: -1 | 1) => {
    if (!selectedRoute) return;
    const mutableStops = selectedRoute.stops.filter(
      (s) => s.status === 'PENDING' || s.status === 'EN_ROUTE'
    );
    const idx = mutableStops.findIndex((s) => s.id === stopId);
    const swapIdx = idx + direction;
    if (idx < 0 || swapIdx < 0 || swapIdx >= mutableStops.length) return;

    const reorderedIds = mutableStops.map((s) => s.id);
    [reorderedIds[idx], reorderedIds[swapIdx]] = [reorderedIds[swapIdx], reorderedIds[idx]];

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.reoptimize(selectedRoute.id, {
        objective: 'MANUAL',
        manual_stop_ids: reorderedIds,
        expected_version_id: selectedRoute.version_id,
      });
      setSelectedRoute(updated);
      setBannerMsg(`Updated manual stop sequence on ${updated.route_code}.`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to reorder route stops.'));
    } finally {
      setSubmitting(false);
    }
  };

  const openDispatchModal = () => {
    if (!selectedRoute) return;
    setDispatchForm({
      vehicle_id: selectedRoute.vehicle_id ? String(selectedRoute.vehicle_id) : '',
      driver_id: selectedRoute.driver_id ? String(selectedRoute.driver_id) : '',
      notes: '',
      low_confidence_override_reason: selectedRoute.low_confidence_override_reason || '',
    });
    setDispatchModalOpen(true);
  };

  const handleOpenAllocRecs = async () => {
    if (!selectedRoute) return;
    setAllocModalOpen(true);
    setLoadingAllocRecs(true);
    setErrorMsg(null);
    try {
      const data = await routeApi.getAllocationRecommendations(selectedRoute.id);
      setAllocRecs(data);
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to fetch allocation recommendations.'));
    } finally {
      setLoadingAllocRecs(false);
    }
  };

  const handleDispatchSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRoute) return;

    if (
      selectedRoute.has_low_confidence_stops &&
      dispatchForm.low_confidence_override_reason.trim().length < 10
    ) {
      setErrorMsg(
        'Manager override justification (minimum 10 characters) is required to dispatch routes with low-confidence stops.'
      );
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.dispatch(selectedRoute.id, {
        vehicle_id: dispatchForm.vehicle_id ? Number(dispatchForm.vehicle_id) : undefined,
        driver_id: dispatchForm.driver_id ? Number(dispatchForm.driver_id) : undefined,
        expected_version_id: selectedRoute.version_id,
        notes: dispatchForm.notes.trim() || undefined,
        low_confidence_override_reason: dispatchForm.low_confidence_override_reason.trim() || undefined,
      });
      setSelectedRoute(updated);
      setDispatchModalOpen(false);
      setBannerMsg(`Dispatched ${updated.route_code} to ${updated.driver_name || 'driver'} (${updated.vehicle_number || 'vehicle'}).`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to dispatch route.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleStartRoute = async () => {
    if (!selectedRoute) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.start(selectedRoute.id);
      setSelectedRoute(updated);
      setBannerMsg(`Route ${updated.route_code} is now IN PROGRESS.`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to start route.'));
    } finally {
      setSubmitting(false);
    }
  };

  const openStopActionModal = (stop: RouteStop, status: RouteStopStatus) => {
    setStopTarget(stop);
    setStopForm({
      status,
      latitude: String(stop.latitude),
      longitude: String(stop.longitude),
      failure_reason: '',
      notes: '',
    });
  };

  const handleStopUpdateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRoute || !stopTarget) return;
    const hasLat = stopForm.latitude.trim() !== '';
    const hasLng = stopForm.longitude.trim() !== '';
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.updateStop(selectedRoute.id, stopTarget.id, {
        status: stopForm.status,
        latitude: hasLat && hasLng ? Number(stopForm.latitude) : undefined,
        longitude: hasLat && hasLng ? Number(stopForm.longitude) : undefined,
        failure_reason:
          stopForm.status === 'FAILED' ? stopForm.failure_reason.trim() : undefined,
        notes: stopForm.notes.trim() || undefined,
      });
      setSelectedRoute(updated);
      setStopTarget(null);
      setBannerMsg(`Stop #${stopTarget.sequence_order} marked ${stopForm.status}.`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to update route stop status.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelRouteSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRoute) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await routeApi.cancel(selectedRoute.id, cancelReason.trim());
      setSelectedRoute(updated);
      setCancelModalOpen(false);
      setCancelReason('');
      setBannerMsg(`Route ${updated.route_code} cancelled and fleet/parcels restored.`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to cancel route.'));
    } finally {
      setSubmitting(false);
    }
  };

  useEffect(() => {
    if (selectedRoute) {
      routeApi
        .getRouteAlerts(selectedRoute.id)
        .then((alerts) => setRouteAlerts(alerts.filter((a) => !a.is_resolved)))
        .catch(() => setRouteAlerts([]));
    } else {
      setRouteAlerts([]);
    }
  }, [selectedRoute?.id]);

  const handleResolveAlert = async (alertId: number) => {
    try {
      setResolvingAlertId(alertId);
      await routeApi.resolveRouteAlert(alertId);
      setRouteAlerts((prev) => prev.filter((a) => a.id !== alertId));
      setBannerMsg('Operational alert resolved.');
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to resolve alert.'));
    } finally {
      setResolvingAlertId(null);
    }
  };

  const handleRunImportStops = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importCsvText.trim()) return;
    setImportingStops(true);
    setErrorMsg(null);

    try {
      const bId = Number(importBranchId || planBranchId || branches[0]?.id);
      const lines = importCsvText.trim().split('\n');
      const stopItems: RouteImportStopItem[] = [];

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (!line || (i === 0 && line.toLowerCase().includes('location_name'))) continue;
        const parts = line.split(',').map((p) => p.trim());
        if (parts.length >= 3) {
          stopItems.push({
            location_name: parts[0],
            address: parts[1],
            pincode: parts[2],
            priority: (parts[3] as StopPriority) || 'STANDARD',
            service_minutes: parts[4] ? parseFloat(parts[4]) : 5.0,
          });
        }
      }

      if (stopItems.length === 0) {
        setErrorMsg('No valid CSV rows parsed. Format: location_name,address,pincode[,priority,service_minutes]');
        setImportingStops(false);
        return;
      }

      const res = await routeApi.importStops({
        branch_id: bId,
        stops_data: stopItems,
      });

      setImportResult(res);
      setBannerMsg(`Stop import processed: ${res.valid_stops_count} valid (${res.geocoded_count} geocoded), ${res.rejected_count} rejected.`);
    } catch (err) {
      setErrorMsg(extractError(err, 'Failed to import stops.'));
    } finally {
      setImportingStops(false);
    }
  };

  const handleApplyImportedStops = () => {
    if (!importResult || importResult.stops.length === 0) return;
    setAdhocStops((prev) => [...prev, ...importResult.stops]);
    setImportModalOpen(false);
    setPlannerOpen(true);
    setBannerMsg(`Added ${importResult.stops.length} imported stops to route planner.`);
  };

  const handleRunAutoAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    const bId = Number(autoAssignBranchId || planBranchId || branches[0]?.id);
    if (autoAssignSelectedParcels.length === 0) {
      setErrorMsg('Please select at least one parcel for auto-assignment.');
      return;
    }
    setAutoAssigning(true);
    setErrorMsg(null);

    try {
      const res = await routeApi.autoAssign({
        branch_id: bId,
        parcel_ids: autoAssignSelectedParcels,
        vehicle_ids: autoAssignSelectedVehicles.length > 0 ? autoAssignSelectedVehicles : undefined,
        objective: autoAssignObjective,
        return_to_hub: true,
      });

      setAutoAssignResult(res);
      setBannerMsg(`Fleet auto-assignment completed: ${res.assigned_parcels}/${res.total_parcels} parcels assigned across ${res.routes.length} vehicle routes.`);
      await loadData();
    } catch (err) {
      setErrorMsg(extractError(err, 'Fleet auto-assignment failed.'));
    } finally {
      setAutoAssigning(false);
    }
  };

  const kpis = useMemo(() => {
    const active = routes.filter((r) => r.status === 'DISPATCHED' || r.status === 'IN_PROGRESS').length;
    const planned = routes.filter((r) => r.status === 'PLANNED').length;
    const totalDist = routes.reduce((acc, r) => acc + (r.total_distance_km || 0), 0);
    const totalSaved = routes.reduce((acc, r) => acc + (r.distance_saved_km || 0), 0);
    return { active, planned, totalDist, totalSaved };
  }, [routes]);

  const activeMapStops: MapStopMarker[] = useMemo(() => {
    if (plannerOpen && previewResult) {
      return previewResult.stops.map((s) => ({
        sequenceOrder: s.sequence_order,
        label: s.location_name,
        address: s.address,
        latitude: s.latitude,
        longitude: s.longitude,
        stopType: s.stop_type,
        coordsSource: s.coords_source,
      }));
    }
    if (!selectedRoute) return [];
    return selectedRoute.stops.map((s) => ({
      sequenceOrder: s.sequence_order,
      label: s.location_name,
      address: s.address,
      latitude: s.latitude,
      longitude: s.longitude,
      status: s.status,
      stopType: s.stop_type,
      coordsSource: s.coords_source,
    }));
  }, [plannerOpen, previewResult, selectedRoute]);

  const selectedDirectionAlt = useMemo(() => {
    const alts = routeDirections?.alternatives || [];
    if (alts.length === 0) return null;
    return alts.find((a) => a.alternative_id === selectedAltId) || alts[0];
  }, [routeDirections, selectedAltId]);

  const activeAltPolylines = useMemo(() => {
    const alts = routeDirections?.alternatives || [];
    if (alts.length === 0 || plannerOpen) return undefined;
    const activeId = selectedDirectionAlt?.alternative_id;
    return alts.map((a) => ({
      alternative_id: a.alternative_id,
      label: a.label,
      distance_km: a.distance_km,
      duration_min: a.duration_min,
      delta_badge: a.delta_badge,
      geometry: (a.geometry || []) as [number, number][],
      is_selected: a.alternative_id === activeId,
    }));
  }, [routeDirections, selectedDirectionAlt, plannerOpen]);

  const activePolyline = useMemo<[number, number][]>(() => {
    if (plannerOpen && previewResult) return previewResult.geometry_points;
    if (!plannerOpen && selectedDirectionAlt?.geometry && selectedDirectionAlt.geometry.length >= 2) {
      return selectedDirectionAlt.geometry as [number, number][];
    }
    if (selectedRoute) return selectedRoute.geometry_points;
    return [];
  }, [plannerOpen, previewResult, selectedRoute, selectedDirectionAlt]);

  useEffect(() => {
    setRouteDirections(null);
    setSelectedAltId(null);
    setSelectedStepCoord(null);
  }, [selectedRoute?.id]);

  const handleLoadRoadDirections = async () => {
    if (!selectedRoute) return;
    const validStops = (selectedRoute.stops || []).filter(
      (s) => Number.isFinite(s.latitude) && Number.isFinite(s.longitude),
    );
    if (
      validStops.length === 0 ||
      !Number.isFinite(selectedRoute.start_latitude) ||
      !Number.isFinite(selectedRoute.start_longitude)
    ) {
      setErrorMsg('Route requires depot and stop GPS coordinates to compute turn-by-turn road directions.');
      return;
    }
    setLoadingDirections(true);
    setErrorMsg(null);
    try {
      const destStop = validStops[validStops.length - 1];
      const midStops = validStops.slice(0, -1);
      const res = await routeApi.getGoogleDirections?.({
        origin: {
          latitude: Number(selectedRoute.start_latitude),
          longitude: Number(selectedRoute.start_longitude),
          label: selectedRoute.branch_name || 'Origin Depot',
        },
        destination: {
          latitude: Number(destStop.latitude),
          longitude: Number(destStop.longitude),
          label: destStop.location_name,
          address: destStop.address || undefined,
        },
        waypoints: midStops.map((s) => ({
          latitude: Number(s.latitude),
          longitude: Number(s.longitude),
          label: s.location_name,
          address: s.address || undefined,
        })),
        vehicle_type: selectedRoute.vehicle_type || 'VAN',
        objective: selectedRoute.optimization_objective === 'SHORTEST' ? 'SHORTEST_DISTANCE' : 'FASTEST',
        optimize_waypoints: false,
        provider: 'auto',
        max_alternatives: 3,
      });
      if (res) {
        setRouteDirections(res);
        setSelectedAltId(res.selected_alternative_id || res.alternatives?.[0]?.alternative_id || null);
      }
    } catch (err) {
      setErrorMsg(extractError(err, 'Unable to load road directions & alternatives.'));
    } finally {
      setLoadingDirections(false);
    }
  };

  return (
    <div className="space-y-6 min-w-0 max-w-full overflow-x-hidden animate-in fade-in duration-300">
      {/* Editorial Page Header */}
      <PageHeader
        title="Dynamic Route Optimization & Map"
        badge="2-OPT TSP"
        subtitle="Multi-stop 2-opt TSP sequence planning, ETA calculation, atomic vehicle dispatch, and live itinerary tracking."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => loadData()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-xs font-semibold hover:border-[var(--accent)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]"
            >
              <RefreshCw className="w-4 h-4" />
              Refresh
            </button>
            {isManager && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setImportModalOpen(true);
                    setImportResult(null);
                    setImportCsvText('');
                    setImportBranchId(planBranchId || (branches[0] ? String(branches[0].id) : ''));
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-xs font-semibold hover:border-[var(--accent)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]"
                >
                  <UploadCloud className="w-4 h-4 text-[var(--accent)]" />
                  Import Stops (CSV)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAutoAssignModalOpen(true);
                    setAutoAssignBranchId(planBranchId || (branches[0] ? String(branches[0].id) : ''));
                    setAutoAssignResult(null);
                    // Preselect all eligible parcels in that branch
                    const eligibleIds = parcels
                      .filter(
                        (p) =>
                          p.dest_branch_id === Number(planBranchId || branches[0]?.id) &&
                          DELIVERY_ELIGIBLE.has(p.delivery_status)
                      )
                      .map((p) => p.id);
                    setAutoAssignSelectedParcels(eligibleIds);
                    // Preselect all available vehicles
                    const availVehs = vehicles
                      .filter((v) => v.status === 'AVAILABLE')
                      .map((v) => v.id);
                    setAutoAssignSelectedVehicles(availVehs);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-xs font-semibold hover:border-[var(--accent-2)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]"
                >
                  <Layers className="w-4 h-4 text-[var(--accent-2)]" />
                  Auto-Assign Fleet
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPlannerOpen((prev) => !prev);
                    setErrorMsg(null);
                  }}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#B76E43] text-white text-xs font-bold hover:bg-[#A35D35] shadow-[1.5px_2px_0_#7C3E1D] transition-transform active:translate-y-0.5"
                >
                  <Plus className="w-4 h-4" />
                  {plannerOpen ? 'View Active Routes' : 'Plan New Route'}
                </button>
              </>
            )}
          </div>
        }
      />

      {/* Feedback Banners */}
      {bannerMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-50/80 border border-emerald-300 text-emerald-800 text-xs font-semibold flex items-center justify-between gap-2 shadow-[1.5px_2px_0_#A7F3D0]">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
            <span>{bannerMsg}</span>
          </div>
          <button type="button" onClick={() => setBannerMsg(null)} className="text-emerald-700 hover:underline">
            Dismiss
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-rose-50/80 border border-rose-300 text-rose-800 text-xs font-semibold flex items-center justify-between gap-2 shadow-[1.5px_2px_0_#FECDD3]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{errorMsg}</span>
          </div>
          <button type="button" onClick={() => setErrorMsg(null)} className="text-rose-700 hover:underline">
            Dismiss
          </button>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Active Dispatched"
          value={kpis.active}
          subtext="En-route or in-transit"
        />
        <MetricCard
          label="Planned Waves"
          value={kpis.planned}
          subtext="Ready for dispatch"
          accent="primary"
        />
        <MetricCard
          label="Total Route Distance"
          value={`${kpis.totalDist.toFixed(1)} km`}
          subtext="Active fleet coverage"
        />
        <MetricCard
          label="Distance Saved"
          value={`${kpis.totalSaved.toFixed(1)} km`}
          subtext="2-opt route economy"
          accent="emerald"
        />
      </div>

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start min-w-0">
        {/* Left: Route List */}
        <div className="lg:col-span-4 space-y-3 min-w-0">
          <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-4 space-y-3 min-w-0 shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--ink)]">Route Plans</h2>
              <select
                aria-label="Filter routes by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="max-w-full min-w-0 text-xs font-mono font-semibold border border-[var(--border)] rounded-lg px-2.5 py-1.5 bg-[var(--bg)] text-[var(--ink)]"
              >
                <option value="ALL">All Statuses</option>
                <option value="PLANNED">Planned</option>
                <option value="DISPATCHED">Dispatched</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="COMPLETED">Completed</option>
                <option value="CANCELLED">Cancelled</option>
              </select>
            </div>

            {loading ? (
              <div className="p-4 sm:p-12 flex flex-col items-center justify-center text-stone-400 gap-2">
                <div className="w-7 h-7 border-4 border-[var(--accent)] border-t-transparent rounded-full animate-spin" />
                <span className="text-xs font-medium font-mono">Loading route plans...</span>
              </div>
            ) : routes.length === 0 ? (
              <div className="p-4 sm:p-12 text-center space-y-2 border border-dashed border-[var(--border)] rounded-xl bg-[var(--bg)]/50">
                <RouteIcon className="w-8 h-8 text-stone-400 mx-auto" />
                <p className="text-xs font-semibold text-[var(--ink)]">No route plans found</p>
                <p className="text-[11px] text-stone-500">
                  {isManager
                    ? 'Click "Plan New Route" to optimize stops for a branch hub.'
                    : 'Assigned routes will appear here once dispatched.'}
                </p>
              </div>
            ) : (
              <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
                {routes.map((route) => {
                  const isSelected = selectedRoute?.id === route.id && !plannerOpen;
                  return (
                    <button
                      key={route.id}
                      type="button"
                      onClick={() => {
                        setPlannerOpen(false);
                        setSelectedRoute(route);
                      }}
                      className={`w-full text-left p-3.5 rounded-xl border transition-all ${
                        isSelected
                          ? 'bg-[#EFE6D6] border-[var(--accent)] shadow-[1.5px_2px_0_#B76E43]'
                          : 'bg-[var(--bg)]/60 border-[var(--border)] hover:border-[var(--accent)]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-mono font-extrabold text-[var(--ink)] truncate">
                          {route.route_code}
                        </span>
                        <Badge status={route.status} />
                      </div>
                      <div className="mt-1.5 text-[11px] text-stone-500 flex flex-wrap gap-x-3 gap-y-1">
                        <span>{route.branch_name || `Branch #${route.branch_id}`}</span>
                        <span className="font-mono">
                          {route.completed_stops}/{route.total_stops} stops
                        </span>
                        <span className="font-mono">{route.total_distance_km.toFixed(1)} km</span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px]">
                        {route.distance_saved_km > 0 && (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-mono font-semibold border border-emerald-300 text-[10px]">
                            Saved {route.distance_saved_km.toFixed(1)} km ({route.distance_saved_pct}%)
                          </span>
                        )}
                        {route.is_fallback && (
                          <span className="px-2 py-0.5 rounded-full bg-amber-50 text-amber-700 font-mono font-semibold border border-amber-300 text-[10px]">
                            Local 2-opt fallback
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Right: Planner OR Selected Route Detail + Interactive Map */}
        <div className="lg:col-span-8 space-y-4 min-w-0">
          {plannerOpen && isManager ? (
            <form onSubmit={handleCreateRoute} className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-4 sm:p-6 space-y-5 min-w-0 max-w-full overflow-hidden shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border)]/60">
                <div className="min-w-0">
                  <h2 className="text-base font-extrabold text-[var(--ink)] flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-[var(--accent)] shrink-0" />
                    <span>Optimize New Multi-Stop Route</span>
                  </h2>
                  <p className="text-xs text-[var(--color-ink-3)]">
                    Select eligible parcels or custom waypoints, preview distance & ETA, then save or dispatch.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setPlannerOpen(false)}
                  className="text-xs font-semibold text-[var(--color-ink-3)] hover:text-[var(--color-ink)] self-start"
                >
                  Close Planner
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 min-w-0">
                <div className="min-w-0">
                  <label htmlFor="route-branch-select" className="block text-[11px] font-bold text-[var(--color-ink-2)] uppercase mb-1">
                    Anchor Branch
                  </label>
                  <select
                    id="route-branch-select"
                    value={planBranchId}
                    onChange={(e) => {
                      setPlanBranchId(e.target.value);
                      setSelectedParcelStops({});
                      setPreviewResult(null);
                    }}
                    className="w-full min-w-0 max-w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] font-semibold"
                  >
                    <option value="">Select Branch</option>
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.branch_name} ({b.branch_code})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="min-w-0">
                  <label htmlFor="route-objective-select" className="block text-[11px] font-bold text-[var(--color-ink-2)] uppercase mb-1">
                    Objective
                  </label>
                  <select
                    id="route-objective-select"
                    value={planObjective}
                    onChange={(e) => {
                      setPlanObjective(e.target.value as RouteObjective);
                      setPreviewResult(null);
                    }}
                    className="w-full min-w-0 max-w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] font-semibold"
                  >
                    <option value="FASTEST">Fastest Time</option>
                    <option value="SHORTEST">Shortest Distance</option>
                    <option value="BALANCED">Balanced (Express Priority)</option>
                  </select>
                </div>

                <div className="min-w-0">
                  <label htmlFor="route-vehicle-select" className="block text-[11px] font-bold text-[var(--color-ink-2)] uppercase mb-1">
                    Vehicle (Optional)
                  </label>
                  <select
                    id="route-vehicle-select"
                    value={planVehicleId}
                    onChange={(e) => {
                      setPlanVehicleId(e.target.value);
                      setPreviewResult(null);
                    }}
                    className="w-full min-w-0 max-w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] font-semibold"
                  >
                    <option value="">Unassigned</option>
                    {branchVehicles.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.vehicle_number} ({v.vehicle_type}, {v.max_weight_kg}kg, {v.status})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="min-w-0">
                  <label htmlFor="route-driver-select" className="block text-[11px] font-bold text-[var(--color-ink-2)] uppercase mb-1">
                    Driver (Optional)
                  </label>
                  <select
                    id="route-driver-select"
                    value={planDriverId}
                    onChange={(e) => setPlanDriverId(e.target.value)}
                    className="w-full min-w-0 max-w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] font-semibold"
                  >
                    <option value="">Unassigned</option>
                    {branchDrivers.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.role})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Eligible Parcels Selection */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-[var(--color-ink)]">
                    Eligible Branch Parcels ({branchParcels.length})
                  </span>
                  <label className="inline-flex items-center gap-2 text-xs font-semibold text-[var(--color-ink-2)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={planReturnToHub}
                      onChange={(e) => {
                        setPlanReturnToHub(e.target.checked);
                        setPreviewResult(null);
                      }}
                      className="rounded border-[var(--color-line)] text-[var(--color-accent)]"
                    />
                    Return to Hub Depot
                  </label>
                </div>

                {branchParcels.length === 0 ? (
                  <div className="p-4 rounded-xl border border-dashed border-[var(--color-line)] bg-[var(--color-paper-2)] text-xs text-[var(--color-ink-3)]">
                    No parcels awaiting pickup or delivery at this branch yet. You can add custom GPS waypoints below.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-48 overflow-y-auto pr-1">
                    {branchParcels.map((p) => {
                      const stopType = selectedParcelStops[p.id];
                      const checked = Boolean(stopType);
                      return (
                        <div
                          key={p.id}
                          className={`p-2.5 rounded-xl border text-xs flex items-center justify-between gap-2 ${
                            checked ? 'bg-[var(--color-accent-50)] border-indigo-300' : 'bg-[var(--color-paper-2)] border-[var(--color-line)]'
                          }`}
                        >
                          <label className="flex items-start gap-2 cursor-pointer flex-1 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleParcelSelection(p)}
                              className="mt-0.5 rounded border-[var(--color-line)] text-[var(--color-accent)]"
                            />
                            <div className="min-w-0">
                              <div className="font-bold text-[var(--color-ink)] truncate">{p.tracking_number}</div>
                              <div className="text-[11px] text-[var(--color-ink-3)] truncate">
                                {p.receiver_name} ({p.weight_kg}kg · {p.delivery_status})
                              </div>
                            </div>
                          </label>
                          {checked && (
                            <select
                              aria-label={`Stop type for ${p.tracking_number}`}
                              value={stopType}
                              onChange={(e) =>
                                setSelectedParcelStops((prev) => ({
                                  ...prev,
                                  [p.id]: e.target.value as RouteStopType,
                                }))
                              }
                              className="text-[11px] font-bold border border-[var(--color-line)] rounded-lg px-2 py-1 bg-[var(--color-surface)]"
                            >
                              <option value="DELIVERY">DELIVERY</option>
                              <option value="PICKUP">PICKUP</option>
                            </select>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Ad-Hoc Waypoint Adder */}
              <div className="p-3.5 rounded-xl bg-[var(--color-paper-2)] border border-[var(--color-line)] space-y-2.5 min-w-0">
                <div className="text-xs font-bold text-[var(--color-ink)]">Add Custom GPS Waypoint (Optional)</div>
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 min-w-0">
                  <input
                    type="text"
                    placeholder="Stop location name"
                    value={adhocForm.location_name}
                    onChange={(e) => setAdhocForm({ ...adhocForm, location_name: e.target.value })}
                    className="w-full min-w-0 px-3 py-1.5 text-xs rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)]"
                  />
                  <input
                    type="number"
                    step="0.0001"
                    placeholder="Latitude (e.g. 19.11)"
                    value={adhocForm.latitude}
                    onChange={(e) => setAdhocForm({ ...adhocForm, latitude: e.target.value })}
                    className="w-full min-w-0 px-3 py-1.5 text-xs rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)]"
                  />
                  <input
                    type="number"
                    step="0.0001"
                    placeholder="Longitude (e.g. 72.89)"
                    value={adhocForm.longitude}
                    onChange={(e) => setAdhocForm({ ...adhocForm, longitude: e.target.value })}
                    className="w-full min-w-0 px-3 py-1.5 text-xs rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)]"
                  />
                  <button
                    type="button"
                    onClick={handleAddAdhocStop}
                    className="w-full min-w-0 px-3 py-1.5 text-xs font-bold rounded-lg bg-[var(--color-accent)] text-white hover:bg-[var(--color-accent)]"
                  >
                    + Add Stop
                  </button>
                </div>
                {adhocStops.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1 min-w-0">
                    {adhocStops.map((s, idx) => (
                      <span
                        key={`${s.location_name}-${idx}`}
                        className="inline-flex max-w-full items-center gap-1.5 px-2.5 py-1 rounded-full bg-[var(--color-surface)] border border-[var(--color-line)] text-[11px] font-semibold text-[var(--color-ink)] break-all"
                      >
                        {s.location_name} ({s.latitude}, {s.longitude})
                        <button
                          type="button"
                          onClick={() => {
                            setAdhocStops((prev) => prev.filter((_, i) => i !== idx));
                            setPreviewResult(null);
                          }}
                          className="text-rose-600 font-bold"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <input
                  type="text"
                  placeholder="Dispatch / route planner notes (optional)"
                  value={planNotes}
                  onChange={(e) => setPlanNotes(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--border)] bg-[var(--bg)]/50 text-[var(--ink)]"
                />
              </div>

              <div className="flex flex-wrap items-center gap-3 min-w-0">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handlePreviewRoute}
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3 sm:px-4 py-2 rounded-full border-[1.5px] border-[var(--color-ink)] bg-transparent text-[var(--color-ink)] text-xs font-bold hover:bg-[var(--color-paper-2)] disabled:opacity-50 whitespace-normal text-center shadow-card cursor-pointer"
                >
                  <Compass className="w-4 h-4 shrink-0 text-[var(--color-accent)]" />
                  Preview Optimized Route
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-3 sm:px-4 py-2 rounded-full bg-[var(--color-accent)] text-[var(--color-paper)] text-xs font-bold hover:bg-[var(--color-accent-600)] disabled:opacity-50 whitespace-normal text-center shadow-card cursor-pointer"
                >
                  <Plus className="w-4 h-4 shrink-0" />
                  Save Route Plan
                </button>
              </div>

              {/* Preview Comparison Result & Map */}
              {previewResult && (
                <div className="pt-4 border-t border-[var(--border)]/60 space-y-4">
                  {previewResult.capacity_exceeded && (
                    <div className="p-3 rounded-xl bg-rose-50/80 border border-rose-300 text-rose-800 text-xs font-semibold flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                      <span>
                        Cargo weight ({previewResult.total_weight_kg} kg) exceeds vehicle capacity ({previewResult.vehicle_max_weight_kg} kg · {previewResult.utilization_pct}%).
                      </span>
                    </div>
                  )}
                  {previewResult.is_fallback && previewResult.fallback_reason && (
                    <div className="p-3 rounded-xl bg-amber-50/80 border border-amber-300 text-amber-800 text-xs font-semibold flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600" />
                      <span>{previewResult.fallback_reason}</span>
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
                    <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                      <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Optimized Dist</div>
                      <div className="font-mono font-black text-[var(--ink)] text-sm mt-0.5">{previewResult.total_distance_km} km</div>
                    </div>
                    <div className="p-3 rounded-xl bg-emerald-50/60 border border-emerald-300 shadow-[1px_1px_0_#A7F3D0]">
                      <div className="text-emerald-700 font-mono text-[10px] uppercase font-semibold">Savings vs Baseline</div>
                      <div className="font-mono font-black text-emerald-800 text-sm mt-0.5">
                        {previewResult.distance_saved_km} km ({previewResult.distance_saved_pct}%)
                      </div>
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                      <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Est. Duration</div>
                      <div className="font-mono font-black text-[var(--ink)] text-sm mt-0.5">{previewResult.estimated_duration_min} min</div>
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                      <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Provider</div>
                      <div className="font-mono font-bold text-[var(--accent)] text-sm mt-0.5">{previewResult.provider_used}</div>
                    </div>
                  </div>

                  <LeafletMap
                    depotLat={previewResult.start_latitude}
                    depotLng={previewResult.start_longitude}
                    depotName={previewResult.branch_name}
                    stops={activeMapStops}
                    routePolyline={activePolyline}
                  />
                </div>
              )}
            </form>
          ) : selectedRoute ? (
            <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] p-4 sm:p-6 space-y-5 min-w-0 max-w-full overflow-hidden shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
              {/* Route Header & Actions */}
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 pb-4 border-b border-[var(--border)]/60">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2 className="text-lg font-mono font-black text-[var(--ink)]">{selectedRoute.route_code}</h2>
                    <Badge status={selectedRoute.status} />
                    <span className="text-[11px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-[#EFE6D6] text-[var(--ink)] border border-[var(--border)]">
                      {selectedRoute.optimization_objective} · v{selectedRoute.version_id}
                    </span>
                  </div>
                  <div className="text-xs text-stone-500 mt-1.5 flex flex-wrap gap-x-4 gap-y-1">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5" />
                      {selectedRoute.branch_name || `Branch #${selectedRoute.branch_id}`}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <Truck className="w-3.5 h-3.5" />
                      {selectedRoute.vehicle_number || 'Unassigned Vehicle'}
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono">
                      <Clock className="w-3.5 h-3.5" />
                      {selectedRoute.estimated_duration_min.toFixed(0)} min · {selectedRoute.total_distance_km.toFixed(1)} km
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {isManager && selectedRoute.status === 'PLANNED' && (
                    <>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={handleOpenAllocRecs}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg)] text-[var(--accent)] text-xs font-bold hover:border-[var(--accent)] shadow-[1px_1px_0_var(--border-strong,#DDD3C5)]"
                        title="AI-assisted driver and vehicle allocation recommendations"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        Allocation AI
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleReoptimizeSelected('SHORTEST')}
                        className="px-3 py-1.5 rounded-xl border border-[var(--border)] text-xs font-bold text-[var(--ink)] hover:bg-[#EFE6D6]/40"
                      >
                        Re-optimize
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={openDispatchModal}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#B76E43] text-white text-xs font-bold hover:bg-[#A35D35] shadow-[1.5px_2px_0_#7C3E1D] transition-transform active:translate-y-0.5"
                      >
                        <Send className="w-3.5 h-3.5" />
                        Dispatch Route
                      </button>
                    </>
                  )}
                  {selectedRoute.status === 'DISPATCHED' && (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={handleStartRoute}
                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-[1.5px_2px_0_#065F46]"
                    >
                      <Play className="w-3.5 h-3.5" />
                      Start Route
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={loadingDirections}
                    onClick={() => void handleLoadRoadDirections()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#1558C9]/30 bg-blue-50 text-[#1558C9] text-xs font-bold hover:bg-blue-100 cursor-pointer disabled:opacity-50"
                  >
                    <Navigation className="w-3.5 h-3.5" />
                    {loadingDirections ? 'Loading Directions…' : 'Road Alternatives & Steps'}
                  </button>
                  {isManager &&
                    selectedRoute.status !== 'COMPLETED' &&
                    selectedRoute.status !== 'CANCELLED' && (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => setCancelModalOpen(true)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-rose-300 bg-rose-50/60 text-rose-700 text-xs font-bold hover:bg-rose-100/60"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        Cancel Route
                      </button>
                    )}
                </div>
              </div>

              {selectedRoute.is_fallback && (
                <div className="p-3 rounded-xl bg-amber-50/80 border border-amber-300 text-amber-800 text-xs font-semibold flex items-center gap-2 shadow-[1px_1px_0_#FDE68A]">
                  <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600" />
                  <span>
                    {selectedRoute.fallback_reason || `Using ${selectedRoute.provider_used} fallback routing engine.`}
                  </span>
                </div>
              )}

              {/* Metrics Strip */}
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
                <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                  <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Progress</div>
                  <div className="font-mono font-black text-[var(--ink)] text-sm mt-0.5">
                    {selectedRoute.completed_stops} / {selectedRoute.total_stops} Stops
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-emerald-50/60 border border-emerald-300 shadow-[1px_1px_0_#A7F3D0]">
                  <div className="text-emerald-700 font-mono text-[10px] uppercase font-semibold">Distance Saved</div>
                  <div className="font-mono font-black text-emerald-800 text-sm mt-0.5">
                    {selectedRoute.distance_saved_km.toFixed(1)} km ({selectedRoute.distance_saved_pct}%)
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                  <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Cargo Load</div>
                  <div className="font-mono font-black text-[var(--ink)] text-sm mt-0.5">
                    {selectedRoute.total_weight_kg.toFixed(1)} kg
                    {selectedRoute.utilization_pct != null ? ` (${selectedRoute.utilization_pct}%)` : ''}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg)]/60 border border-[var(--border)] shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]">
                  <div className="text-stone-400 font-mono text-[10px] uppercase font-semibold">Driver / Engine</div>
                  <div className="font-bold text-[var(--ink)] text-sm truncate mt-0.5">
                    {selectedRoute.driver_name || 'Unassigned'} · <span className="font-mono text-xs">{selectedRoute.provider_used}</span>
                  </div>
                </div>
              </div>

              {/* Active Route Alerts */}
              {routeAlerts.length > 0 && (
                <div className="space-y-2">
                  {routeAlerts.map((a) => (
                    <div
                      key={a.id}
                      className="p-3 rounded-xl bg-rose-50 border border-rose-300 text-rose-900 text-xs flex items-center justify-between gap-3 shadow-[1.5px_2px_0_#FECDD3]"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="w-7 h-7 rounded-full bg-rose-200 text-rose-700 flex items-center justify-center shrink-0">
                          <AlertTriangle className="w-4 h-4" />
                        </div>
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-bold uppercase text-[10px] bg-rose-200/80 text-rose-800 px-2 py-0.5 rounded-full">
                              {a.alert_type}
                            </span>
                            <span className="font-mono text-[10px] text-rose-700">
                              {new Date(a.created_at).toLocaleTimeString()}
                            </span>
                          </div>
                          <p className="font-medium text-xs mt-0.5">{a.message}</p>
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={resolvingAlertId === a.id}
                        onClick={() => handleResolveAlert(a.id)}
                        className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-bold text-xs hover:bg-rose-700 shadow-xs shrink-0 cursor-pointer disabled:opacity-50"
                      >
                        {resolvingAlertId === a.id ? 'Resolving...' : 'Resolve Alert'}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {/* Interactive Route Map */}
              <LeafletMap
                depotLat={selectedRoute.start_latitude}
                depotLng={selectedRoute.start_longitude}
                depotName={selectedRoute.branch_name || 'Branch Depot'}
                stops={activeMapStops}
                routePolyline={activePolyline}
                alternativePolylines={activeAltPolylines}
                onSelectAlternative={(altId) => {
                  setSelectedAltId(altId);
                  setSelectedStepCoord(null);
                }}
                selectedStepCoord={selectedStepCoord}
                showControls
                driverLat={selectedRoute.current_latitude}
                driverLng={selectedRoute.current_longitude}
                driverName={selectedRoute.driver_name}
                driverLastSeen={selectedRoute.last_telemetry_at || undefined}
              />

              {routeDirections && selectedDirectionAlt && (
                <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[#030407]">
                      Google Maps Road Alternatives &amp; Turn-by-Turn
                    </h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      {routeDirections.provider_used} · Static posted speeds
                    </span>
                  </div>

                  {routeDirections.alternatives.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                      {routeDirections.alternatives.map((alt) => {
                        const isSel = alt.alternative_id === selectedDirectionAlt.alternative_id;
                        return (
                          <button
                            key={alt.alternative_id}
                            type="button"
                            onClick={() => {
                              setSelectedAltId(alt.alternative_id);
                              setSelectedStepCoord(null);
                            }}
                            className={`text-left p-2.5 rounded-xl border text-xs cursor-pointer ${
                              isSel
                                ? 'bg-blue-50 border-[#1558C9] text-slate-900 shadow-xs'
                                : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300'
                            }`}
                          >
                            <div className="font-bold truncate">{alt.label}</div>
                            <div className="font-mono text-[11px] text-slate-700 mt-0.5">
                              {Math.round(alt.duration_min)} min · {alt.distance_km.toFixed(1)} km
                            </div>
                            <div className="text-[10px] text-slate-500 mt-0.5">
                              Fuel ~{alt.estimated_fuel_liters} L (₹{alt.estimated_fuel_cost_inr})
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {selectedDirectionAlt.steps && selectedDirectionAlt.steps.length > 0 && (
                    <div className="max-h-48 overflow-y-auto divide-y divide-slate-200/70 rounded-xl border border-slate-200 bg-white">
                      {selectedDirectionAlt.steps.map((step, sIdx) => {
                        const pt =
                          Array.isArray(step.location) && step.location.length >= 2
                            ? ([step.location[0], step.location[1]] as [number, number])
                            : null;
                        return (
                          <button
                            key={sIdx}
                            type="button"
                            disabled={!pt}
                            onClick={() => pt && setSelectedStepCoord(pt)}
                            className="w-full text-left px-3 py-2 text-xs flex items-center justify-between gap-2 hover:bg-blue-50/40 cursor-pointer disabled:cursor-default"
                          >
                            <span className="truncate font-medium text-slate-800">
                              {sIdx + 1}. {step.instruction}
                            </span>
                            <span className="font-mono text-[10px] text-slate-500 shrink-0">
                              {step.distance_m >= 1000
                                ? `${(step.distance_m / 1000).toFixed(1)} km`
                                : `${Math.round(step.distance_m)} m`}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* Ordered Stop Itinerary */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--ink)]">Ordered Stop Itinerary</h3>
                  <span className="text-[11px] font-mono text-stone-500">
                    {selectedRoute.return_to_hub ? 'Round-trip to depot' : 'One-way final stop'}
                  </span>
                </div>

                {selectedRoute.stops.map((stop) => {
                  const isMutable = stop.status === 'PENDING' || stop.status === 'EN_ROUTE';
                  const isTerminal =
                    stop.status === 'COMPLETED' || stop.status === 'FAILED' || stop.status === 'SKIPPED';
                  const canExecute =
                    !isTerminal &&
                    (selectedRoute.status === 'DISPATCHED' || selectedRoute.status === 'IN_PROGRESS');

                  return (
                    <div
                      key={stop.id}
                      className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--bg)]/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-[1px_1px_0_var(--border-subtle,#DDD3C5)]"
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <div className="w-7 h-7 rounded-full bg-[#B76E43] text-white text-xs font-mono font-black flex items-center justify-center shrink-0 mt-0.5">
                          {stop.sequence_order}
                        </div>
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-bold text-[var(--ink)]">{stop.location_name}</span>
                            <Badge status={stop.status} />
                            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-[#EFE6D6] text-[var(--ink)]">
                              {stop.stop_type}
                            </span>
                            {stop.tracking_number && (
                              <span className="text-[11px] font-mono font-bold text-[var(--accent)]">
                                {stop.tracking_number}
                              </span>
                            )}
                          </div>
                          {stop.address && <p className="text-[11px] text-stone-500">{stop.address}</p>}
                          <div className="flex flex-wrap items-center gap-3 text-[11px] text-stone-500 font-mono">
                            <span>Leg: {stop.distance_from_prev_km.toFixed(2)} km</span>
                            <span>ETA: +{stop.eta_minutes_from_start.toFixed(0)} min</span>
                            <span
                              className={`font-semibold ${
                                (stop.coordinate_source || stop.coords_source) === 'BRANCH_VICINITY_ESTIMATE'
                                  ? 'text-amber-700'
                                  : (stop.coordinate_source || stop.coords_source) === 'VERIFIED_GPS'
                                    ? 'text-emerald-700'
                                    : 'text-[var(--accent)]'
                              }`}
                            >
                              Coords: {(stop.coordinate_source || stop.coords_source) === 'BRANCH_VICINITY_ESTIMATE'
                                ? 'Vicinity Est.'
                                : (stop.coordinate_source || stop.coords_source) === 'VERIFIED_GPS'
                                  ? 'Verified GPS'
                                  : (stop.coordinate_source || stop.coords_source) === 'VERIFIED_GEOCODING'
                                    ? 'Geocoded'
                                    : (stop.coordinate_source || stop.coords_source || 'EXPLICIT')}
                              {stop.confidence != null ? ` (${Math.round(stop.confidence * 100)}%)` : ''}
                            </span>
                          </div>
                          {stop.failure_reason && (
                            <p className="text-[11px] font-semibold text-rose-600">
                              Failure: {stop.failure_reason}
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        {isManager &&
                          isMutable &&
                          selectedRoute.status !== 'COMPLETED' &&
                          selectedRoute.status !== 'CANCELLED' && (
                            <>
                              <button
                                type="button"
                                aria-label={`Move stop ${stop.sequence_order} up`}
                                disabled={submitting}
                                onClick={() => handleMoveStop(stop.id, -1)}
                                className="p-1.5 rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)]"
                              >
                                <ArrowUp className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Move stop ${stop.sequence_order} down`}
                                disabled={submitting}
                                onClick={() => handleMoveStop(stop.id, 1)}
                                className="p-1.5 rounded-lg border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)]"
                              >
                                <ArrowDown className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                        {canExecute && (
                          <>
                            {stop.status !== 'ARRIVED' && (
                              <button
                                type="button"
                                onClick={() => openStopActionModal(stop, 'ARRIVED')}
                                className="px-2.5 py-1 rounded-lg border border-cyan-200 bg-cyan-50 text-cyan-800 text-[11px] font-bold hover:bg-cyan-100"
                              >
                                Arrive
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => openStopActionModal(stop, 'COMPLETED')}
                              className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-bold hover:bg-emerald-700"
                            >
                              Complete
                            </button>
                            <button
                              type="button"
                              onClick={() => openStopActionModal(stop, 'FAILED')}
                              className="px-2.5 py-1 rounded-lg bg-rose-600 text-white text-[11px] font-bold hover:bg-rose-700"
                            >
                              Fail
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="bg-[var(--color-surface)] rounded-2xl border border-[var(--color-line)] p-4 sm:p-12 text-center space-y-3">
              <Navigation className="w-10 h-10 text-[var(--color-ink-3)] mx-auto" />
              <h3 className="text-sm font-bold text-[var(--color-ink)]">Select or Plan a Route</h3>
              <p className="text-xs text-[var(--color-ink-3)] max-w-md mx-auto">
                Choose a route plan on the left to inspect its interactive Leaflet map, stop sequence, and live execution actions.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Dispatch Route Modal */}
      <Modal
        isOpen={dispatchModalOpen}
        onClose={() => setDispatchModalOpen(false)}
        title={`Dispatch ${selectedRoute?.route_code || 'Route'}`}
        maxWidth="md"
      >
        <form onSubmit={handleDispatchSubmit} className="space-y-4">
          <div>
            <label htmlFor="dispatch-vehicle" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
              Assign Available Vehicle
            </label>
            <select
              id="dispatch-vehicle"
              required
              value={dispatchForm.vehicle_id}
              onChange={(e) => setDispatchForm({ ...dispatchForm, vehicle_id: e.target.value })}
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
            >
              <option value="">Select Vehicle</option>
              {vehicles
                .filter((v) => v.status === 'AVAILABLE' || String(v.id) === dispatchForm.vehicle_id)
                .map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_number} ({v.vehicle_type} · {v.max_weight_kg}kg · {v.status})
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label htmlFor="dispatch-driver" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
              Assign Driver / Delivery Agent
            </label>
            <select
              id="dispatch-driver"
              required
              value={dispatchForm.driver_id}
              onChange={(e) => setDispatchForm({ ...dispatchForm, driver_id: e.target.value })}
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
            >
              <option value="">Select Driver</option>
              {drivers.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.role})
                </option>
              ))}
            </select>
          </div>
          {selectedRoute?.has_low_confidence_stops && (
            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs space-y-1.5">
              <div className="flex items-center gap-2 font-bold text-amber-900">
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                <span>Low-Confidence Stop Dispatch Guard</span>
              </div>
              <p className="text-[11px] text-amber-800 leading-relaxed">
                This route contains address stops with estimated or unverified coordinates. Manager verification and an explicit override justification (minimum 10 characters) are required to proceed with dispatch.
              </p>
              <div>
                <label htmlFor="low-conf-override" className="block text-[11px] font-bold text-amber-900 mt-2 mb-1">
                  Manager Override Justification *
                </label>
                <input
                  id="low-conf-override"
                  type="text"
                  required
                  minLength={10}
                  value={dispatchForm.low_confidence_override_reason}
                  onChange={(e) =>
                    setDispatchForm({ ...dispatchForm, low_confidence_override_reason: e.target.value })
                  }
                  className="w-full px-3 py-2 text-xs rounded-xl border border-amber-300 bg-[var(--color-surface)] text-[var(--color-ink)] focus:ring-2 focus:ring-amber-500"
                  placeholder="e.g. Phone-verified receiver address; landmarks confirmed"
                />
                <div className="text-[10px] text-amber-700 mt-1">
                  {dispatchForm.low_confidence_override_reason.length}/10 characters minimum
                </div>
              </div>
            </div>
          )}
          <div>
            <label htmlFor="dispatch-notes" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
              Dispatch Instructions (Optional)
            </label>
            <input
              id="dispatch-notes"
              type="text"
              value={dispatchForm.notes}
              onChange={(e) => setDispatchForm({ ...dispatchForm, notes: e.target.value })}
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
              placeholder="Priority handling or gate pass notes"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setDispatchModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-[var(--color-accent)] text-white text-xs font-bold hover:bg-[var(--color-accent-600)]"
            >
              Confirm Atomic Dispatch
            </button>
          </div>
        </form>
      </Modal>

      {/* Allocation Recommendations Modal */}
      <Modal
        isOpen={allocModalOpen}
        onClose={() => setAllocModalOpen(false)}
        title="AI-Assisted Allocation Recommendations"
        maxWidth="lg"
      >
        <div className="space-y-4">
          <p className="text-xs text-[var(--color-ink-3)]">
            Explainable driver and vehicle allocation suggestions based on live workload, shift, branch proximity, and vehicle capacity.
          </p>

          {loadingAllocRecs ? (
            <div className="py-8 text-center text-xs text-[var(--color-ink-3)] flex items-center justify-center gap-2">
              <RefreshCw className="w-4 h-4 animate-spin text-[var(--color-accent)]" />
              <span>Evaluating driver availability and fleet payload fit...</span>
            </div>
          ) : allocRecs ? (
            <div className="space-y-4">
              <div>
                <h4 className="text-xs font-bold text-[var(--color-ink)] uppercase tracking-wider mb-2">
                  Recommended Drivers
                </h4>
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {allocRecs.recommended_drivers?.map((d: any) => (
                    <div
                      key={d.driver_id}
                      className={`p-2.5 rounded-xl border flex items-center justify-between text-xs ${
                        d.is_eligible
                          ? 'border-emerald-200 bg-emerald-50/50'
                          : 'border-[var(--color-line)] bg-[var(--color-paper-2)] opacity-70'
                      }`}
                    >
                      <div>
                        <div className="font-bold text-[var(--color-ink)] flex items-center gap-2">
                          <span>{d.driver_name}</span>
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded font-extrabold ${
                              d.is_eligible ? 'bg-emerald-200 text-emerald-800' : 'bg-slate-200 text-[var(--color-ink-2)]'
                            }`}
                          >
                            {d.is_eligible ? 'Eligible' : 'Blocked'}
                          </span>
                        </div>
                        <div className="text-[11px] text-[var(--color-ink-3)] mt-0.5">
                          Active Routes: {d.current_active_routes} · Assignments: {d.current_active_assignments}
                        </div>
                        {d.suitability_reasons?.length > 0 && (
                          <div className="text-[10px] text-emerald-700 mt-1">
                            ✓ {d.suitability_reasons.join(' · ')}
                          </div>
                        )}
                        {d.blocking_reasons?.length > 0 && (
                          <div className="text-[10px] text-rose-600 mt-1">
                            ⚠ {d.blocking_reasons.join(' · ')}
                          </div>
                        )}
                      </div>
                      {d.is_eligible && (
                        <button
                          type="button"
                          onClick={() => {
                            setDispatchForm((prev) => ({ ...prev, driver_id: String(d.driver_id) }));
                            setAllocModalOpen(false);
                            setDispatchModalOpen(true);
                          }}
                          className="px-2.5 py-1 rounded-lg bg-[var(--color-accent)] text-white text-[11px] font-bold hover:bg-[var(--color-accent-600)] shrink-0"
                        >
                          Select
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="text-xs font-bold text-[var(--color-ink)] uppercase tracking-wider mb-2">
                  Fleet Vehicle Fit
                </h4>
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {allocRecs.recommended_vehicles?.map((v: any) => (
                    <div
                      key={v.vehicle_id}
                      className={`p-2.5 rounded-xl border flex items-center justify-between text-xs ${
                        v.is_eligible
                          ? 'border-emerald-200 bg-emerald-50/50'
                          : 'border-[var(--color-line)] bg-[var(--color-paper-2)] opacity-70'
                      }`}
                    >
                      <div>
                        <div className="font-bold text-[var(--color-ink)] flex items-center gap-2">
                          <span>{v.vehicle_number}</span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded font-extrabold bg-slate-200 text-[var(--color-ink)] uppercase">
                            {v.vehicle_type}
                          </span>
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded font-extrabold ${
                              v.is_eligible ? 'bg-emerald-200 text-emerald-800' : 'bg-slate-200 text-[var(--color-ink-2)]'
                            }`}
                          >
                            {v.is_eligible ? 'Compatible' : 'Ineligible'}
                          </span>
                        </div>
                        <div className="text-[11px] text-[var(--color-ink-3)] mt-0.5">
                          Max Payload: {v.max_weight_kg} kg
                          {v.capacity_utilization_pct != null &&
                            ` · Est. Utilization: ${v.capacity_utilization_pct.toFixed(1)}%`}
                        </div>
                        {v.suitability_reasons?.length > 0 && (
                          <div className="text-[10px] text-emerald-700 mt-1">
                            ✓ {v.suitability_reasons.join(' · ')}
                          </div>
                        )}
                        {v.blocking_reasons?.length > 0 && (
                          <div className="text-[10px] text-rose-600 mt-1">
                            ⚠ {v.blocking_reasons.join(' · ')}
                          </div>
                        )}
                      </div>
                      {v.is_eligible && (
                        <button
                          type="button"
                          onClick={() => {
                            setDispatchForm((prev) => ({ ...prev, vehicle_id: String(v.vehicle_id) }));
                            setAllocModalOpen(false);
                            setDispatchModalOpen(true);
                          }}
                          className="px-2.5 py-1 rounded-lg bg-[var(--color-accent)] text-white text-[11px] font-bold hover:bg-[var(--color-accent-600)] shrink-0"
                        >
                          Select
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="py-4 text-center text-xs text-[var(--color-ink-3)]">
              No allocation candidates found for this route's branch.
            </div>
          )}

          <div className="flex justify-end pt-2">
            <button
              type="button"
              onClick={() => setAllocModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)]"
            >
              Close
            </button>
          </div>
        </div>
      </Modal>

      {/* Stop Update Modal */}
      <Modal
        isOpen={Boolean(stopTarget)}
        onClose={() => setStopTarget(null)}
        title={`Update Stop #${stopTarget?.sequence_order ?? ''} (${stopForm.status})`}
        maxWidth="md"
      >
        <form onSubmit={handleStopUpdateSubmit} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="stop-lat" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
                GPS Latitude
              </label>
              <input
                id="stop-lat"
                type="number"
                step="0.0001"
                value={stopForm.latitude}
                onChange={(e) => setStopForm({ ...stopForm, latitude: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
              />
            </div>
            <div>
              <label htmlFor="stop-lng" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
                GPS Longitude
              </label>
              <input
                id="stop-lng"
                type="number"
                step="0.0001"
                value={stopForm.longitude}
                onChange={(e) => setStopForm({ ...stopForm, longitude: e.target.value })}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
              />
            </div>
          </div>
          {stopForm.status === 'FAILED' && (
            <div>
              <label htmlFor="stop-fail-reason" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
                Failure Reason
              </label>
              <input
                id="stop-fail-reason"
                type="text"
                required
                minLength={3}
                value={stopForm.failure_reason}
                onChange={(e) => setStopForm({ ...stopForm, failure_reason: e.target.value })}
                placeholder="Customer unavailable / premises closed"
                className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
              />
            </div>
          )}
          <div>
            <label htmlFor="stop-notes" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
              POD / Checkpoint Notes
            </label>
            <input
              id="stop-notes"
              type="text"
              value={stopForm.notes}
              onChange={(e) => setStopForm({ ...stopForm, notes: e.target.value })}
              placeholder="Optional delivery remarks"
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setStopTarget(null)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-[var(--color-accent)] text-white text-xs font-bold hover:bg-[var(--color-accent-600)]"
            >
              Submit Update
            </button>
          </div>
        </form>
      </Modal>

      {/* Cancel Route Modal */}
      <Modal
        isOpen={cancelModalOpen}
        onClose={() => setCancelModalOpen(false)}
        title={`Cancel ${selectedRoute?.route_code || 'Route'}`}
        maxWidth="md"
      >
        <form onSubmit={handleCancelRouteSubmit} className="space-y-4">
          <div>
            <label htmlFor="cancel-route-reason" className="block text-xs font-bold text-[var(--color-ink)] mb-1">
              Cancellation Reason
            </label>
            <input
              id="cancel-route-reason"
              type="text"
              required
              minLength={3}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="e.g. Vehicle reassigned or wave consolidated"
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)]"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCancelModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Keep Route
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-bold hover:bg-rose-700"
            >
              Confirm Cancel
            </button>
          </div>
        </form>
      </Modal>

      {/* Bulk Stop Import Modal */}
      <Modal
        isOpen={importModalOpen}
        onClose={() => setImportModalOpen(false)}
        title="Bulk Stop Import (CSV / Tabular)"
        maxWidth="lg"
      >
        <form onSubmit={handleRunImportStops} className="space-y-4">
          <p className="text-xs text-[var(--color-ink-2)]">
            Upload or paste custom delivery/pickup stops for route planning with 6-digit Indian PIN code geocoding.
          </p>

          <div className="flex items-center justify-between gap-3 p-3 rounded-xl bg-[var(--color-paper-2)] border border-[var(--color-line)] text-xs">
            <div className="flex items-center gap-2">
              <FileSpreadsheet className="w-4 h-4 text-[var(--color-accent)]" />
              <span>Standard Template (with Indian PIN codes)</span>
            </div>
            <a
              href={routeApi.getImportTemplateUrl()}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[var(--color-surface)] border border-[var(--color-line)] text-[var(--color-accent)] font-bold text-xs hover:border-[var(--color-accent)]"
            >
              <Download className="w-3.5 h-3.5" />
              Download Template
            </a>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Select Branch Depot
            </label>
            <select
              value={importBranchId}
              onChange={(e) => setImportBranchId(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            >
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_name} ({b.city}, PIN {b.pincode})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              CSV Content (location_name, address, pincode, priority, service_minutes)
            </label>
            <textarea
              rows={6}
              required
              value={importCsvText}
              onChange={(e) => setImportCsvText(e.target.value)}
              placeholder="location_name,address,pincode,priority,service_minutes&#10;Koramangala Hub,80 Feet Road 4th Block,560034,HIGH,5.0&#10;Indiranagar Delivery,100 Feet Road,560038,STANDARD,5.0"
              className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
            />
          </div>

          {importResult && (
            <div className="p-3.5 rounded-xl border border-[var(--color-line)] bg-[var(--color-paper-2)] space-y-2 text-xs">
              <div className="flex items-center justify-between font-mono font-semibold">
                <span className="text-emerald-700">Valid Stops: {importResult.valid_stops_count}</span>
                <span className="text-blue-700">Geocoded: {importResult.geocoded_count}</span>
                <span className="text-rose-700">Rejected: {importResult.rejected_count}</span>
              </div>
              {importResult.rejection_errors.length > 0 && (
                <div className="p-2 rounded bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-mono space-y-1">
                  {importResult.rejection_errors.map((err, idx) => (
                    <div key={idx}>• {err}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--color-line)]">
            <button
              type="button"
              onClick={() => setImportModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              Close
            </button>
            {importResult && importResult.valid_stops_count > 0 ? (
              <button
                type="button"
                onClick={handleApplyImportedStops}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700"
              >
                Apply {importResult.valid_stops_count} Stops to Route Planner
              </button>
            ) : (
              <button
                type="submit"
                disabled={importingStops || !importCsvText.trim()}
                className="px-4 py-2 rounded-xl bg-[var(--color-accent)] text-white text-xs font-bold hover:bg-[var(--color-accent-600)] disabled:opacity-50"
              >
                {importingStops ? 'Validating...' : 'Validate & Import'}
              </button>
            )}
          </div>
        </form>
      </Modal>

      {/* Multi-Driver Fleet Auto-Assignment Modal */}
      <Modal
        isOpen={autoAssignModalOpen}
        onClose={() => setAutoAssignModalOpen(false)}
        title="Multi-Driver Fleet Auto-Assignment (VRP)"
        maxWidth="lg"
      >
        <form onSubmit={handleRunAutoAssign} className="space-y-4">
          <p className="text-xs text-[var(--color-ink-2)]">
            Automatically partition pending parcels across your available vehicle fleet using multi-vehicle VRP optimization.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
                Branch Depot
              </label>
              <select
                value={autoAssignBranchId}
                onChange={(e) => {
                  const bId = e.target.value;
                  setAutoAssignBranchId(bId);
                  const eligible = parcels
                    .filter(
                      (p) =>
                        p.dest_branch_id === Number(bId) &&
                        DELIVERY_ELIGIBLE.has(p.delivery_status)
                    )
                    .map((p) => p.id);
                  setAutoAssignSelectedParcels(eligible);
                }}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
                Optimization Objective
              </label>
              <select
                value={autoAssignObjective}
                onChange={(e) => setAutoAssignObjective(e.target.value as RouteObjective)}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] text-[var(--color-ink)]"
              >
                <option value="FASTEST">Fastest Duration</option>
                <option value="SHORTEST">Shortest Total Distance</option>
                <option value="BALANCED">Balanced Workload</option>
              </select>
            </div>
          </div>

          {/* Parcels Selection */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-[var(--color-ink)]">
                Select Parcels ({autoAssignSelectedParcels.length} selected)
              </label>
              <button
                type="button"
                onClick={() => {
                  const allEligible = parcels
                    .filter(
                      (p) =>
                        p.dest_branch_id === Number(autoAssignBranchId || planBranchId || branches[0]?.id) &&
                        DELIVERY_ELIGIBLE.has(p.delivery_status)
                    )
                    .map((p) => p.id);
                  setAutoAssignSelectedParcels(
                    autoAssignSelectedParcels.length === allEligible.length ? [] : allEligible
                  );
                }}
                className="text-[11px] font-bold text-[var(--color-accent)] hover:underline"
              >
                Toggle Select All
              </button>
            </div>
            <div className="max-h-36 overflow-y-auto border border-[var(--color-line)] rounded-xl p-2 bg-[var(--color-surface)] space-y-1 divide-y divide-[var(--color-line)] text-xs">
              {parcels
                .filter(
                  (p) =>
                    p.dest_branch_id === Number(autoAssignBranchId || planBranchId || branches[0]?.id) &&
                    DELIVERY_ELIGIBLE.has(p.delivery_status)
                )
                .map((p) => (
                  <label key={p.id} className="flex items-center gap-2 py-1 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoAssignSelectedParcels.includes(p.id)}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setAutoAssignSelectedParcels((prev) => [...prev, p.id]);
                        } else {
                          setAutoAssignSelectedParcels((prev) => prev.filter((id) => id !== p.id));
                        }
                      }}
                      className="rounded text-[var(--color-accent)]"
                    />
                    <span className="font-mono font-semibold">{p.tracking_number}</span>
                    <span className="text-[var(--color-ink-2)] truncate">
                      • {p.receiver_name} ({p.weight_kg}kg)
                    </span>
                  </label>
                ))}
            </div>
          </div>

          {/* Vehicles Selection */}
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink)] mb-1">
              Fleet Vehicles to Participate ({autoAssignSelectedVehicles.length} selected)
            </label>
            <div className="grid grid-cols-2 gap-2 text-xs">
              {vehicles
                .filter((v) => v.status === 'AVAILABLE')
                .map((v) => (
                  <label
                    key={v.id}
                    className="p-2 rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)] flex items-center gap-2 cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={autoAssignSelectedVehicles.includes(v.id)}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setAutoAssignSelectedVehicles((prev) => [...prev, v.id]);
                        } else {
                          setAutoAssignSelectedVehicles((prev) => prev.filter((id) => id !== v.id));
                        }
                      }}
                      className="rounded text-[var(--color-accent)]"
                    />
                    <div>
                      <div className="font-mono font-semibold text-[var(--color-ink)]">
                        {v.vehicle_number}
                      </div>
                      <div className="text-[10px] text-[var(--color-ink-2)]">
                        {v.vehicle_type} • max {v.max_weight_kg}kg
                      </div>
                    </div>
                  </label>
                ))}
            </div>
          </div>

          {autoAssignResult && (
            <div className="p-3.5 rounded-xl border border-emerald-300 bg-emerald-50 text-xs space-y-2">
              <div className="flex items-center gap-2 font-bold text-emerald-800">
                <Check className="w-4 h-4" />
                VRP Solver Succeeded ({autoAssignResult.solve_time_ms}ms)
              </div>
              <div className="font-mono text-emerald-900 grid grid-cols-3 gap-2">
                <div>Assigned: {autoAssignResult.assigned_parcels} parcels</div>
                <div>Distance: {autoAssignResult.total_distance_km} km</div>
                <div>Duration: {autoAssignResult.total_estimated_duration_min} min</div>
              </div>
              <div className="mt-2 space-y-1">
                {autoAssignResult.routes.map((rt, idx) => (
                  <div
                    key={idx}
                    className="p-2 rounded-lg bg-white/80 border border-emerald-200 font-mono text-[11px] flex justify-between"
                  >
                    <span>
                      Route #{idx + 1}: {rt.vehicle_number || `Vehicle #${rt.vehicle_id}`} ({rt.stops_count} stops)
                    </span>
                    <span>
                      {rt.total_distance_km}km · {rt.total_duration_min}m
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--color-line)]">
            <button
              type="button"
              onClick={() => setAutoAssignModalOpen(false)}
              className="px-4 py-2 rounded-xl border border-[var(--color-line)] text-xs font-semibold text-[var(--color-ink-2)]"
            >
              {autoAssignResult ? 'Done' : 'Cancel'}
            </button>
            {!autoAssignResult && (
              <button
                type="submit"
                disabled={autoAssigning || autoAssignSelectedParcels.length === 0}
                className="px-4 py-2 rounded-xl bg-[var(--color-accent-2)] text-white text-xs font-bold hover:opacity-90 disabled:opacity-50"
              >
                {autoAssigning ? 'Solving VRP Partition...' : 'Run Fleet Auto-Assignment'}
              </button>
            )}
          </div>
        </form>
      </Modal>
    </div>
  );
};
