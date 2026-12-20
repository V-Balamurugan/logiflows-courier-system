/** Parcel, assignment, vehicle, tracking, custody, analytics, booking, journey, confirmation & lifecycle API clients. */
import api from './client';
import { getApiV1BaseUrl } from '../lib/firebase';
import type {
  Vehicle,
  Parcel,
  DeliveryAssignment,
  PublicTrackingResponse,
  DashboardStats,
  DispatchSuggestionsResponse,
  CustodyChainVerification,
} from '../types';

export const parcelApi = {
  quote: async (data: {
    weight_kg: number;
    length_cm: number;
    width_cm: number;
    height_cm: number;
    service_type: string;
  }) => {
    const res = await api.post('/parcels/quote', data);
    return res.data;
  },
  book: async (data: any): Promise<Parcel> => {
    const res = await api.post<Parcel>('/parcels', data);
    return res.data;
  },
  list: async (params?: { status?: string; branch_id?: number; search?: string }): Promise<Parcel[]> => {
    const res = await api.get<Parcel[]>('/parcels', { params });
    return res.data;
  },
  get: async (trackingNumber: string): Promise<Parcel> => {
    const res = await api.get<Parcel>(`/parcels/${trackingNumber}`);
    return res.data;
  },
  getIntelligence: async (
    trackingNumber: string,
    params?: { timeline_limit?: number; timeline_offset?: number },
  ): Promise<any> => {
    const res = await api.get(`/parcels/${encodeURIComponent(trackingNumber)}/intelligence`, { params });
    return res.data;
  },
  update: async (trackingNumber: string, data: Partial<Parcel>): Promise<Parcel> => {
    const res = await api.patch<Parcel>(`/parcels/${trackingNumber}`, data);
    return res.data;
  },
  cancel: async (trackingNumber: string, cancellation_reason: string): Promise<Parcel> => {
    const res = await api.post<Parcel>(`/parcels/${trackingNumber}/cancel`, { cancellation_reason });
    return res.data;
  },
  getBranchRecommendations: async (trackingNumber: string) => {
    const res = await api.get(`/parcels/${encodeURIComponent(trackingNumber)}/branch-recommendations`);
    return res.data;
  },
  review: async (
    trackingNumber: string,
    data: {
      action: 'APPROVE' | 'REQUEST_CORRECTION' | 'REJECT';
      origin_branch_id?: number;
      dest_branch_id?: number;
      origin_hub_id?: number;
      dest_hub_id?: number;
      confirm_shipment_plan?: boolean;
      notes?: string;
    },
  ): Promise<Parcel> => {
    const res = await api.post<Parcel>(`/parcels/${encodeURIComponent(trackingNumber)}/review`, data);
    return res.data;
  },
  downloadLabel: async (trackingNumber: string, format: 'a4' | 'thermal' | 'letter' = 'a4') => {
    const res = await api.get(`/parcels/${trackingNumber}/label?format=${format}`, {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `shipping_label_${trackingNumber}_${format}.pdf`);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },
};

export const assignmentApi = {
  list: async (params?: { employee_id?: number; status?: string }): Promise<DeliveryAssignment[]> => {
    const res = await api.get<DeliveryAssignment[]>('/assignments', { params });
    return res.data;
  },
  get: async (id: number): Promise<DeliveryAssignment> => {
    const res = await api.get<DeliveryAssignment>(`/assignments/${id}`);
    return res.data;
  },
  create: async (data: {
    parcel_id: number;
    employee_id: number;
    vehicle_id?: number;
    assignment_type: string;
    notes?: string;
  }): Promise<DeliveryAssignment> => {
    const res = await api.post<DeliveryAssignment>('/assignments', data);
    return res.data;
  },
  updateStatus: async (id: number, status: string, notes?: string): Promise<DeliveryAssignment> => {
    const res = await api.put<DeliveryAssignment>(`/assignments/${id}/status`, { status, notes });
    return res.data;
  },
  cancel: async (id: number, cancellation_reason: string): Promise<DeliveryAssignment> => {
    const res = await api.post<DeliveryAssignment>(`/assignments/${id}/cancel`, { cancellation_reason });
    return res.data;
  },
  getSuggestions: async (parcelId: number): Promise<DispatchSuggestionsResponse> => {
    const res = await api.get<DispatchSuggestionsResponse>(`/assignments/suggestions/${parcelId}`);
    return res.data;
  },
  listEligibleAgents: async (params?: {
    parcel_id?: number;
    company_id?: number;
    district?: string;
    city?: string;
    branch_id?: number;
    role?: string;
    availability?: string;
    vehicle_type?: string;
    max_distance_km?: number;
    search?: string;
  }) => {
    const res = await api.get('/assignments/eligible-agents', { params });
    return res.data;
  },
};

export const vehicleApi = {
  list: async (params?: { branch_id?: number; status?: string }): Promise<Vehicle[]> => {
    const res = await api.get<Vehicle[]>('/vehicles', { params });
    return res.data;
  },
  create: async (data: Partial<Vehicle>): Promise<Vehicle> => {
    const res = await api.post<Vehicle>('/vehicles', data);
    return res.data;
  },
  update: async (id: number, data: Partial<Vehicle>): Promise<Vehicle> => {
    const res = await api.put<Vehicle>(`/vehicles/${id}`, data);
    return res.data;
  },
  assignDriver: async (id: number, employee_id: number | null): Promise<Vehicle> => {
    const res = await api.post<Vehicle>(`/vehicles/${id}/assign-driver`, { employee_id });
    return res.data;
  },
  setMaintenance: async (id: number, is_in_maintenance: boolean, notes?: string): Promise<Vehicle> => {
    const res = await api.patch<Vehicle>(`/vehicles/${id}/maintenance`, { is_in_maintenance, notes });
    return res.data;
  },
  activate: async (id: number): Promise<Vehicle> => {
    const res = await api.post<Vehicle>(`/vehicles/${id}/activate`);
    return res.data;
  },
  deactivate: async (id: number): Promise<Vehicle> => {
    const res = await api.post<Vehicle>(`/vehicles/${id}/deactivate`);
    return res.data;
  },
  delete: async (id: number): Promise<any> => {
    const res = await api.delete(`/vehicles/${id}`);
    return res.data;
  },
};

export const trackingApi = {
  getPublic: async (trackingNumber: string): Promise<PublicTrackingResponse> => {
    const res = await api.get<PublicTrackingResponse>(`/tracking/public/${trackingNumber}`);
    return res.data;
  },
  getAuthenticated: async (trackingNumber: string): Promise<any> => {
    const res = await api.get(`/tracking/${trackingNumber}`);
    return res.data;
  },
  updateMilestone: async (trackingNumber: string, data: any) => {
    const res = await api.post(`/tracking/${trackingNumber}/update`, data);
    return res.data;
  },
  updateStatus: async (trackingNumber: string, data: any) => {
    const res = await api.post(`/tracking/${trackingNumber}/update`, data);
    return res.data;
  },
  getLiveEventSourceUrl: (trackingNumber: string): string => {
    return `${getApiV1BaseUrl()}/tracking/live/${trackingNumber}`;
  },
  startLiveSession: async (data: { route_id: number; tracking_number?: string; is_simulated?: boolean }) => {
    const res = await api.post('/tracking/live-session/start', data);
    return res.data;
  },
  endLiveSession: async (routeId: number) => {
    const res = await api.post(`/tracking/live-session/${routeId}/end`);
    return res.data;
  },
  getAuthorizedLiveSession: async (trackingNumber: string) => {
    const res = await api.get(`/tracking/live-session/${encodeURIComponent(trackingNumber)}`);
    return res.data;
  },
};

export const custodyApi = {
  scan: async (data: {
    tracking_number: string;
    scan_type: string;
    branch_id?: number;
    latitude?: number;
    longitude?: number;
    notes?: string;
    timestamp?: string;
  }) => {
    const res = await api.post('/custody/scan', data);
    return res.data;
  },
  getHistory: async (trackingNumber: string) => {
    const res = await api.get(`/custody/${trackingNumber}/history`);
    return res.data;
  },
  verifyChain: async (trackingNumber: string): Promise<CustodyChainVerification> => {
    const res = await api.get<CustodyChainVerification>(`/custody/${trackingNumber}/verify-chain`);
    return res.data;
  },
};

export const analyticsApi = {
  getDashboard: async (): Promise<DashboardStats> => {
    const res = await api.get<DashboardStats>('/analytics/dashboard');
    return res.data;
  },
  exportCsv: async (params?: { status?: string; branch_id?: number }) => {
    const res = await api.get('/analytics/export/csv', {
      params,
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'logiflows_parcels.csv');
    document.body.appendChild(link);
    link.click();
    link.remove();
  },
  listKpis: async () => {
    const res = await api.get('/analytics/kpis');
    return res.data;
  },
  getOverview: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/overview', { params });
    return res.data;
  },
  getShipments: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/shipments', { params });
    return res.data;
  },
  getBranches: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/branches', { params });
    return res.data;
  },
  getCompanies: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/companies', { params });
    return res.data;
  },
  getAgents: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/agents', { params });
    return res.data;
  },
  getDispatch: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/dispatch', { params });
    return res.data;
  },
  getFleetAndRoutes: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/fleet', { params });
    return res.data;
  },
  getGeospatial: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/geospatial', { params });
    return res.data;
  },
  getFinance: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/finance', { params });
    return res.data;
  },
  getMl: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/ml', { params });
    return res.data;
  },
  getThresholds: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/thresholds', { params });
    return res.data;
  },
  updateThresholds: async (payload: Record<string, any>) => {
    const res = await api.put('/analytics/thresholds', payload);
    return res.data;
  },
  getRecommendations: async (params?: Record<string, any>) => {
    const res = await api.get('/analytics/recommendations', { params });
    return res.data;
  },
  actionRecommendation: async (recId: number, payload: { action: 'ACKNOWLEDGE' | 'RESOLVE' | 'DISMISS'; notes?: string }) => {
    const res = await api.post(`/analytics/recommendations/${recId}/action`, payload);
    return res.data;
  },
  listExports: async () => {
    const res = await api.get('/analytics/exports');
    return res.data;
  },
  createExport: async (payload: Record<string, any>) => {
    const res = await api.post('/analytics/exports', payload);
    return res.data;
  },
  downloadExport: async (exportId: string, fallbackName = 'logiflows_report.csv') => {
    const res = await api.get(`/analytics/exports/${exportId}`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', fallbackName);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
};

export const bookingApi = {
  createDoorstepBooking: async (data: any): Promise<any> => {
    const res = await api.post('/bookings', data);
    return res.data;
  },
};

export const journeyApi = {
  getAuthenticated: async (trackingOrId: string): Promise<any> => {
    const res = await api.get(`/shipments/${trackingOrId}/journey`);
    return res.data;
  },
  getPublic: async (trackingNumber: string): Promise<any> => {
    const res = await api.get(`/tracking/public/${trackingNumber}/journey`);
    return res.data;
  },
  selectLegAlternative: async (journeyId: number, legId: number, alternativeId: string, reason?: string): Promise<any> => {
    const res = await api.post(`/journeys/${journeyId}/legs/${legId}/select-alternative`, {
      alternative_id: alternativeId,
      reason,
    });
    return res.data;
  },
  dispatchLinehaul: async (trackingOrId: string): Promise<any> => {
    const res = await api.post(`/shipments/${trackingOrId}/dispatch-linehaul`);
    return res.data;
  },
};

export const deliveryConfirmationApi = {
  initiate: async (trackingNumber: string) => {
    const res = await api.post(
      `/pickups/parcels/${encodeURIComponent(trackingNumber)}/initiate-delivery-confirmation`,
    );
    return res.data;
  },
  getPublicSession: async (sessionToken: string) => {
    const res = await api.get(`/confirm-delivery/${encodeURIComponent(sessionToken)}`);
    return res.data;
  },
  resendOtp: async (sessionToken: string) => {
    const res = await api.post(`/confirm-delivery/${encodeURIComponent(sessionToken)}/resend-otp`);
    return res.data;
  },
  verifyAndCompletePublic: async (
    sessionToken: string,
    payload: {
      otp_code: string;
      recipient_name: string;
      signature_data: string;
      photo_url?: string;
      notes?: string;
      latitude?: number;
      longitude?: number;
    },
  ) => {
    const res = await api.post(`/confirm-delivery/${encodeURIComponent(sessionToken)}/verify-and-complete`, payload);
    return res.data;
  },
  completeDeliveryWithOtpStaff: async (
    trackingNumber: string,
    payload: {
      otp_code: string;
      recipient_name: string;
      signature_data: string;
      photo_url?: string;
      notes?: string;
      latitude?: number;
      longitude?: number;
    },
  ) => {
    const res = await api.post(
      `/pickups/parcels/${encodeURIComponent(trackingNumber)}/complete-delivery-with-otp`,
      payload,
    );
    return res.data;
  },
};

export const lifecycleApi = {
  getWorkflowMode: async () => {
    const res = await api.get('/lifecycle/workflow-mode');
    return res.data;
  },
  getMyTasks: async () => {
    const res = await api.get('/lifecycle/agents/me/tasks');
    return res.data;
  },
  acceptAssignment: async (assignmentId: number) => {
    const res = await api.post(`/lifecycle/assignments/${assignmentId}/accept`);
    return res.data;
  },
  declineAssignment: async (assignmentId: number, reason: string) => {
    const res = await api.post(`/lifecycle/assignments/${assignmentId}/decline`, { reason });
    return res.data;
  },
  getOperationsCenter: async (params?: {
    company_id?: number;
    branch_id?: number;
    district?: string;
    city?: string;
    search?: string;
  }) => {
    const res = await api.get('/lifecycle/operations-center', { params });
    return res.data;
  },
  getParcelNextAction: async (trackingNumber: string) => {
    const res = await api.get(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/next-action`);
    return res.data;
  },
  startPickupNavigation: async (
    trackingNumber: string,
    payload: { latitude?: number; longitude?: number } = {},
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/start-pickup-navigation`, payload);
    return res.data;
  },
  confirmPickupArrival: async (
    trackingNumber: string,
    payload: { latitude?: number; longitude?: number; accuracy_m?: number } = {},
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/confirm-pickup-arrival`, payload);
    return res.data;
  },
  verifyPickupQr: async (
    trackingNumber: string,
    payload: { qr_payload: string; latitude?: number; longitude?: number },
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/verify-pickup-qr`, payload);
    return res.data;
  },
  confirmPickup: async (
    trackingNumber: string,
    payload: {
      qr_payload?: string;
      latitude?: number;
      longitude?: number;
      notes?: string;
      confirmed_acknowledgment?: boolean;
      pickup_otp_code?: string;
      verified_weight_kg?: number;
      condition_notes?: string;
    },
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/confirm-pickup`, payload);
    return res.data;
  },
  authorizeDirectDelivery: async (
    trackingNumber: string,
    payload: { authorize: boolean; reason?: string },
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/authorize-direct-delivery`, payload);
    return res.data;
  },
  startTransportation: async (
    trackingNumber: string,
    payload: {
      latitude?: number;
      longitude?: number;
      alternative_id?: string;
      confirmed_acknowledgment?: boolean;
      provider?: string;
    } = {},
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/start-transportation`, payload);
    return res.data;
  },
  confirmBranchArrival: async (
    trackingNumber: string,
    payload: { latitude?: number; longitude?: number } = {},
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/confirm-branch-arrival`, payload);
    return res.data;
  },
  confirmReceiverArrival: async (
    trackingNumber: string,
    payload: { latitude?: number; longitude?: number } = {},
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/confirm-receiver-arrival`, payload);
    return res.data;
  },
  verifyDeliveryQr: async (trackingNumber: string, payload: { qr_payload: string }) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/verify-delivery-qr`, payload);
    return res.data;
  },
  optimizeMyPickups: async (payload: { latitude?: number; longitude?: number; objective?: string } = {}) => {
    const res = await api.post('/lifecycle/agents/me/optimize-pickups', payload);
    return res.data;
  },
  reportException: async (
    trackingNumber: string,
    payload: { exception_type: string; description: string; latitude?: number; longitude?: number },
  ) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/report-exception`, payload);
    return res.data;
  },
  listPendingHandovers: async (branchId?: number) => {
    const res = await api.get('/lifecycle/handovers/pending', {
      params: branchId ? { branch_id: branchId } : undefined,
    });
    return res.data;
  },
  initiateHandover: async (payload: {
    tracking_number: string;
    handover_type?: string;
    branch_id?: number;
    manifest_id?: number;
    qr_payload?: string;
    latitude?: number;
    longitude?: number;
    notes?: string;
  }) => {
    const res = await api.post('/lifecycle/handovers/initiate', payload);
    return res.data;
  },
  confirmHandover: async (
    handoverId: number,
    payload: { qr_payload: string; latitude?: number; longitude?: number; notes?: string },
  ) => {
    const res = await api.post(`/lifecycle/handovers/${handoverId}/confirm`, payload);
    return res.data;
  },
  getSortingQueue: async (branchId?: number) => {
    const res = await api.get('/lifecycle/sorting-queue', {
      params: branchId ? { branch_id: branchId } : undefined,
    });
    return res.data;
  },
  sortParcel: async (trackingNumber: string, qrPayload?: string) => {
    const res = await api.post(`/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/sort`, {
      qr_payload: qrPayload,
    });
    return res.data;
  },
  autoAllocateManifests: async (originBranchId: number) => {
    const res = await api.post('/lifecycle/linehaul/auto-allocate', null, {
      params: { origin_branch_id: originBranchId },
    });
    return res.data;
  },
  verifyManifestItemLoad: async (manifestId: number, qrPayload: string) => {
    const res = await api.post(`/lifecycle/linehaul/manifests/${manifestId}/verify-item-load`, {
      qr_payload: qrPayload,
    });
    return res.data;
  },
  triggerLastMileDispatch: async (trackingNumber: string) => {
    const res = await api.post(
      `/lifecycle/parcels/${encodeURIComponent(trackingNumber)}/trigger-last-mile-dispatch`,
    );
    return res.data;
  },
  listExceptions: async (status?: string) => {
    const res = await api.get('/lifecycle/exceptions', { params: status ? { status } : undefined });
    return res.data;
  },
  resolveException: async (exceptionId: number, resolutionNotes: string, status = 'RESOLVED') => {
    const res = await api.post(`/lifecycle/exceptions/${exceptionId}/resolve`, {
      resolution_notes: resolutionNotes,
      status,
    });
    return res.data;
  },
};
