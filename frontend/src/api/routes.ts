/** Linehaul, road routing, geography, TN company routing, live location & service-area API clients. */
import api from './client';
import { getApiV1BaseUrl } from '../lib/firebase';
import type {
  ConsolidationBag,
  LinehaulManifest,
  ManifestReconciliationResult,
  TransferDiscrepancy,
  RouteObjective,
  RoutePreviewResponse,
  RouteStatus,
  RouteStopInput,
  RouteStopStatus,
  DeliveryRoute,
  RouteAlert,
  RouteTrailResponse,
  ProofOfDelivery,
  ProofOfDeliveryCreateRequest,
  RouteImportStopsRequest,
  RouteImportStopsResponse,
  RouteAutoAssignRequest,
  RouteAutoAssignResponse,
  StreamTokenResponse,
  GoogleDirectionsWaypointInput,
  GoogleDirectionsResponse,
  LogisticsCompany,
  CityClusterGroup,
  CompanyVerifyLocationRequest,
  PaginatedCompaniesResponse,
  TamilNaduStatsResponse,
  NearestCompaniesResponse,
  CompanyRouteRequest,
  CompanyRouteResponse,
  SimulateDispatchRequest,
  SimulateDispatchResponse,
  RouteETAResponse,
  RouteHistoryDetailResponse,
} from '../types';

export const linehaulApi = {
  // Consolidation Bags
  listBags: async (params?: {
    status?: string;
    origin_branch_id?: number;
    dest_branch_id?: number;
    unassigned_only?: boolean;
  }): Promise<ConsolidationBag[]> => {
    const res = await api.get<ConsolidationBag[]>('/linehaul/bags', { params });
    return res.data;
  },
  createBag: async (data: {
    origin_branch_id: number;
    dest_branch_id: number;
    notes?: string;
  }): Promise<ConsolidationBag> => {
    const res = await api.post<ConsolidationBag>('/linehaul/bags', data);
    return res.data;
  },
  attachParcelsToBag: async (
    bagId: number,
    data: { parcel_ids?: number[]; tracking_numbers?: string[] }
  ): Promise<ConsolidationBag> => {
    const res = await api.post<ConsolidationBag>(`/linehaul/bags/${bagId}/parcels`, data);
    return res.data;
  },
  removeParcelFromBag: async (bagId: number, parcelId: number): Promise<ConsolidationBag> => {
    const res = await api.delete<ConsolidationBag>(`/linehaul/bags/${bagId}/parcels/${parcelId}`);
    return res.data;
  },
  sealBag: async (bagId: number, seal_number?: string): Promise<ConsolidationBag> => {
    const res = await api.post<ConsolidationBag>(`/linehaul/bags/${bagId}/seal`, {
      seal_number: seal_number || undefined,
    });
    return res.data;
  },
  debagBag: async (bagId: number, notes?: string): Promise<ConsolidationBag> => {
    const res = await api.post<ConsolidationBag>(`/linehaul/bags/${bagId}/debag`, { notes });
    return res.data;
  },

  // Linehaul Manifests
  listManifests: async (params?: {
    status?: string;
    origin_branch_id?: number;
    dest_branch_id?: number;
  }): Promise<LinehaulManifest[]> => {
    const res = await api.get<LinehaulManifest[]>('/linehaul/manifests', { params });
    return res.data;
  },
  getManifest: async (id: number): Promise<LinehaulManifest> => {
    const res = await api.get<LinehaulManifest>(`/linehaul/manifests/${id}`);
    return res.data;
  },
  createManifest: async (data: {
    origin_branch_id: number;
    dest_branch_id: number;
    vehicle_id?: number;
    driver_id?: number;
    seal_number?: string;
    planned_departure_at?: string;
    bag_ids?: number[];
    parcel_ids?: number[];
    notes?: string;
  }): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>('/linehaul/manifests', data);
    return res.data;
  },
  attachManifestItems: async (
    id: number,
    data: { bag_ids?: number[]; parcel_ids?: number[]; tracking_numbers?: string[] }
  ): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/items`, data);
    return res.data;
  },
  sealManifest: async (id: number, seal_number?: string): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/seal`, {
      seal_number: seal_number || undefined,
    });
    return res.data;
  },
  acceptManifest: async (id: number): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/accept`);
    return res.data;
  },
  dispatchManifest: async (
    id: number,
    data: { vehicle_id?: number; driver_id?: number; seal_number?: string; notes?: string }
  ): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/dispatch`, data);
    return res.data;
  },
  arriveManifest: async (
    id: number,
    data: { seal_intact?: boolean; notes?: string }
  ): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/arrive`, data);
    return res.data;
  },
  reconcileManifest: async (
    id: number,
    data: {
      received_tracking_numbers: string[];
      damaged_tracking_numbers?: string[];
      missing_tracking_numbers?: string[];
      excess_tracking_numbers?: string[];
      seal_intact?: boolean;
      finalize?: boolean;
      notes?: string;
    }
  ): Promise<ManifestReconciliationResult> => {
    const res = await api.post<ManifestReconciliationResult>(`/linehaul/manifests/${id}/reconcile`, data);
    return res.data;
  },
  cancelManifest: async (id: number, reason: string): Promise<LinehaulManifest> => {
    const res = await api.post<LinehaulManifest>(`/linehaul/manifests/${id}/cancel`, { reason });
    return res.data;
  },

  // Discrepancies
  listDiscrepancies: async (params?: {
    manifest_id?: number;
    status?: string;
    discrepancy_type?: string;
  }): Promise<TransferDiscrepancy[]> => {
    const res = await api.get<TransferDiscrepancy[]>('/linehaul/discrepancies', { params });
    return res.data;
  },
  reportDiscrepancy: async (data: {
    manifest_id: number;
    parcel_id?: number;
    tracking_number?: string;
    bag_id?: number;
    discrepancy_type: string;
    severity?: string;
    description: string;
  }): Promise<TransferDiscrepancy> => {
    const res = await api.post<TransferDiscrepancy>('/linehaul/discrepancies', data);
    return res.data;
  },
  resolveDiscrepancy: async (
    id: number,
    data: { status?: string; resolution_notes: string; release_parcel_to_dest?: boolean }
  ): Promise<TransferDiscrepancy> => {
    const res = await api.patch<TransferDiscrepancy>(`/linehaul/discrepancies/${id}`, data);
    return res.data;
  },
};

export const routeApi = {
  preview: async (data: {
    branch_id: number;
    vehicle_id?: number;
    objective?: RouteObjective;
    provider?: string;
    return_to_hub?: boolean;
    parcel_ids?: number[];
    stops?: RouteStopInput[];
  }): Promise<RoutePreviewResponse> => {
    const res = await api.post<RoutePreviewResponse>('/routes/preview', data);
    return res.data;
  },
  list: async (params?: {
    branch_id?: number;
    status?: RouteStatus;
    vehicle_id?: number;
    driver_id?: number;
  }): Promise<DeliveryRoute[]> => {
    const res = await api.get<DeliveryRoute[]>('/routes', { params });
    return res.data;
  },
  get: async (id: number): Promise<DeliveryRoute> => {
    const res = await api.get<DeliveryRoute>(`/routes/${id}`);
    return res.data;
  },
  create: async (data: {
    branch_id: number;
    vehicle_id?: number;
    driver_id?: number;
    objective?: RouteObjective;
    provider?: string;
    return_to_hub?: boolean;
    parcel_ids?: number[];
    stops?: RouteStopInput[];
    notes?: string;
  }): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>('/routes', data);
    return res.data;
  },
  reoptimize: async (
    id: number,
    data: {
      objective?: RouteObjective;
      provider?: string;
      return_to_hub?: boolean;
      manual_stop_ids?: number[];
      expected_version_id?: number;
    }
  ): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${id}/reoptimize`, data);
    return res.data;
  },
  driverOptimize: async (
    id: number,
    data: {
      objective?: RouteObjective;
      provider?: string;
      return_to_hub?: boolean;
      expected_version_id?: number;
    }
  ): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${id}/driver-optimize`, data);
    return res.data;
  },
  dispatch: async (
    id: number,
    data: {
      driver_id?: number;
      vehicle_id?: number;
      expected_version_id?: number;
      notes?: string;
      low_confidence_override_reason?: string;
    }
  ): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${id}/dispatch`, data);
    return res.data;
  },
  getAllocationRecommendations: async (id: number): Promise<any> => {
    const res = await api.get(`/routes/${id}/allocation-recommendations`);
    return res.data;
  },
  sendTelemetry: async (
    id: number,
    data: {
      latitude: number;
      longitude: number;
      speed_kmh?: number;
      heading_deg?: number;
      accuracy_m?: number;
      timestamp?: string;
      is_simulated?: boolean;
      telemetry_source?: string;
      auto_reroute?: boolean;
    }
  ): Promise<any> => {
    const res = await api.post(`/routes/${id}/telemetry`, data);
    return res.data;
  },
  getProvidersHealth: async (): Promise<any> => {
    const res = await api.get('/routes/providers/health');
    return res.data;
  },
  start: async (id: number): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${id}/start`);
    return res.data;
  },
  updateStop: async (
    routeId: number,
    stopId: number,
    data: {
      status: RouteStopStatus;
      latitude?: number;
      longitude?: number;
      failure_reason?: string;
      notes?: string;
    }
  ): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${routeId}/stops/${stopId}/update`, data);
    return res.data;
  },
  cancel: async (id: number, cancellation_reason: string): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${id}/cancel`, { cancellation_reason });
    return res.data;
  },
  getStreamToken: async (): Promise<StreamTokenResponse> => {
    const res = await api.post<StreamTokenResponse>('/routes/stream-token');
    return res.data;
  },
  getRouteTrail: async (routeId: number): Promise<RouteTrailResponse> => {
    const res = await api.get<RouteTrailResponse>(`/routes/${routeId}/trail`);
    return res.data;
  },
  getRouteAlerts: async (routeId: number): Promise<RouteAlert[]> => {
    const res = await api.get<RouteAlert[]>(`/routes/${routeId}/alerts`);
    return res.data;
  },
  resolveRouteAlert: async (alertId: number): Promise<RouteAlert> => {
    const res = await api.post<RouteAlert>(`/routes/alerts/${alertId}/resolve`);
    return res.data;
  },
  importStops: async (data: RouteImportStopsRequest): Promise<RouteImportStopsResponse> => {
    const res = await api.post<RouteImportStopsResponse>('/routes/import-stops', data);
    return res.data;
  },
  getImportTemplateUrl: (): string => {
    return `${getApiV1BaseUrl()}/routes/import-template`;
  },
  autoAssign: async (data: RouteAutoAssignRequest): Promise<RouteAutoAssignResponse> => {
    const res = await api.post<RouteAutoAssignResponse>('/routes/auto-assign', data);
    return res.data;
  },
  submitPod: async (
    routeId: number,
    stopId: number,
    data: ProofOfDeliveryCreateRequest
  ): Promise<ProofOfDelivery> => {
    const res = await api.post<ProofOfDelivery>(`/routes/${routeId}/stops/${stopId}/pod`, data);
    return res.data;
  },
  getPod: async (routeId: number, stopId: number): Promise<ProofOfDelivery> => {
    const res = await api.get<ProofOfDelivery>(`/routes/${routeId}/stops/${stopId}/pod`);
    return res.data;
  },
  listActive: async (): Promise<DeliveryRoute[]> => {
    const res = await api.get<DeliveryRoute[]>('/routes/active');
    return res.data;
  },
  listHistory: async (): Promise<DeliveryRoute[]> => {
    const res = await api.get<DeliveryRoute[]>('/routes/history');
    return res.data;
  },
  reroute: async (
    routeId: number,
    data: { origin_latitude?: number; origin_longitude?: number; reason?: string; provider?: string }
  ): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${routeId}/reroute`, data);
    return res.data;
  },
  getEta: async (routeId: number): Promise<RouteETAResponse> => {
    const res = await api.get<RouteETAResponse>(`/routes/${routeId}/eta`);
    return res.data;
  },
  getHistory: async (routeId: number): Promise<RouteHistoryDetailResponse> => {
    const res = await api.get<RouteHistoryDetailResponse>(`/routes/${routeId}/history`);
    return res.data;
  },
  complete: async (routeId: number): Promise<DeliveryRoute> => {
    const res = await api.post<DeliveryRoute>(`/routes/${routeId}/complete`);
    return res.data;
  },
  getAlternatives: async (data: {
    source_lat: number;
    source_lng: number;
    dest_lat: number;
    dest_lng: number;
    vehicle_type?: string;
    provider?: string;
    max_alternatives?: number;
  }): Promise<any> => {
    const res = await api.post('/routes/alternatives', data);
    return res.data;
  },
  getGoogleDirections: async (data: {
    origin: GoogleDirectionsWaypointInput;
    destination: GoogleDirectionsWaypointInput;
    waypoints?: GoogleDirectionsWaypointInput[];
    vehicle_type?: string;
    objective?: 'FASTEST' | 'SHORTEST' | 'SHORTEST_DISTANCE';
    optimize_waypoints?: boolean;
    provider?: string;
    max_alternatives?: number;
  }): Promise<GoogleDirectionsResponse> => {
    const res = await api.post<GoogleDirectionsResponse>('/routes/directions', data);
    return res.data;
  },
};

export const routesApi = routeApi;

export const geographyApi = {
  getTamilNaduBoundary: async (): Promise<any> => {
    const res = await api.get('/geography/tamil-nadu-boundary');
    return res.data;
  },
  getRegionalBoundary: async (includeInactiveCentroids = true): Promise<any> => {
    const res = await api.get('/geography/regional-boundary', {
      params: { include_inactive_centroids: includeInactiveCentroids },
    });
    return res.data;
  },
  validatePoint: async (
    lat: number,
    lng: number,
  ): Promise<{
    inside_tamil_nadu: boolean;
    nearest_district?: string;
    serviceable?: boolean;
    district_code?: string;
    enforcement_enabled?: boolean;
    message_en?: string | null;
    message_ta?: string | null;
  }> => {
    const res = await api.get('/geography/validate-point', { params: { lat, lng } });
    return res.data;
  },
};

export const tnCompaniesApi = {
  getStats: async (): Promise<TamilNaduStatsResponse> => {
    const res = await api.get<TamilNaduStatsResponse>('/tn-companies/stats');
    return res.data;
  },
  list: async (params?: {
    q?: string;
    city?: string;
    district?: string;
    service_category?: string;
    verification_status?: string;
    exclude_fallback?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedCompaniesResponse> => {
    const res = await api.get<PaginatedCompaniesResponse>('/tn-companies', { params });
    return res.data;
  },
  getByCin: async (cin: string): Promise<LogisticsCompany> => {
    const res = await api.get<LogisticsCompany>(`/tn-companies/${cin}`);
    return res.data;
  },
  verifyLocation: async (
    cin: string,
    data: CompanyVerifyLocationRequest
  ): Promise<LogisticsCompany> => {
    const res = await api.post<LogisticsCompany>(`/tn-companies/${cin}/verify-location`, data);
    return res.data;
  },
  geocode: async (cin: string): Promise<LogisticsCompany> => {
    const res = await api.post<LogisticsCompany>(`/tn-companies/${cin}/geocode`);
    return res.data;
  },
  getClusters: async (params?: {
    q?: string;
    city?: string;
    service_category?: string;
    exclude_fallback?: boolean;
  }): Promise<CityClusterGroup[]> => {
    const res = await api.get<CityClusterGroup[]>('/tn-companies/clusters', { params });
    return res.data;
  },
  getMapPoints: async (params?: {
    q?: string;
    city?: string;
    district?: string;
    service_category?: string;
    exclude_fallback?: boolean;
    min_lat?: number;
    max_lat?: number;
    min_lng?: number;
    max_lng?: number;
    limit?: number;
  }): Promise<LogisticsCompany[]> => {
    const res = await api.get<LogisticsCompany[]>('/tn-companies/map-points', { params });
    return res.data;
  },
  findNearest: async (params: {
    lat?: number;
    lng?: number;
    company_id?: number;
    limit?: number;
    max_distance_km?: number;
    service_category?: string;
    exclude_fallback?: boolean;
  }): Promise<NearestCompaniesResponse> => {
    const res = await api.get<NearestCompaniesResponse>('/tn-companies/nearest', { params });
    return res.data;
  },
  optimizeRoute: async (data: CompanyRouteRequest): Promise<CompanyRouteResponse> => {
    const res = await api.post<CompanyRouteResponse>('/tn-companies/route-optimize', data);
    return res.data;
  },
  simulateDispatch: async (data: SimulateDispatchRequest): Promise<SimulateDispatchResponse> => {
    const res = await api.post<SimulateDispatchResponse>('/tn-companies/simulate-dispatch', data);
    return res.data;
  },
};

export const locationApi = {
  listDistricts: async (): Promise<{ count: number; districts: Array<{ district: string; latitude: number; longitude: number }> }> => {
    const res = await api.get('/locations/districts');
    return res.data;
  },
  listLocalities: async (district = 'VIRUDHUNAGAR'): Promise<{ district: string; count: number; localities: Array<{ name: string; lat: number; lng: number; postcode: string }> }> => {
    const res = await api.get('/locations/localities', { params: { district } });
    return res.data;
  },
  geocode: async (data: { address: string; city?: string; district?: string; pincode?: string }): Promise<any> => {
    const res = await api.post('/locations/geocode', data);
    return res.data;
  },
  reverseGeocode: async (latitude: number, longitude: number): Promise<any> => {
    const res = await api.post('/locations/reverse-geocode', { latitude, longitude });
    return res.data;
  },
};

export const serviceAreaApi = {
  list: async (params?: { organization_id?: number; district?: string }): Promise<any> => {
    const res = await api.get('/branches/service-areas', { params });
    return res.data;
  },
  nearestBranch: async (data: {
    organization_id?: number;
    sender_lat: number;
    sender_lng: number;
    pincode?: string;
    district?: string;
    weight_kg?: number;
  }): Promise<any> => {
    const res = await api.post('/branches/nearest', data);
    return res.data;
  },
};
