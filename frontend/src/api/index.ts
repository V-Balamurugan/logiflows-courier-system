import api from './client';
import {
  User,
  AuthResponse,
  Branch,
  BranchDetailResponse,
  HubSuggestionItem,
  Vehicle,
  Parcel,
  DeliveryAssignment,
  PublicTrackingResponse,
  DashboardStats,
  Organization,
  OrganizationDashboard,
  BranchDashboard,
  EmployeeDashboard,
  EmployeeInviteResponse,
  CustomerProfileUpdate,
  DispatchSuggestionsResponse,
  CustodyChainVerification,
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
  MLShipmentPrediction,
  MLStatusResponse,
  MLModelRegistryItem,
  MLTrainingRun,
  MLDelayRiskItem,
} from '../types';

export const organizationApi = {
  register: async (data: {
    name: string;
    code: string;
    admin_name: string;
    admin_email: string;
    admin_password: string;
    admin_phone?: string;
    contact_email?: string;
    contact_phone?: string;
    address?: string;
  }) => {
    const res = await api.post('/organizations/register', data);
    return res.data;
  },
  list: async (): Promise<Organization[]> => {
    const res = await api.get<Organization[]>('/organizations');
    return res.data;
  },
  listAuthorized: async (): Promise<Organization[]> => {
    const res = await api.get<Organization[]>('/organizations/authorized');
    return res.data;
  },
  getMyOrg: async (): Promise<Organization> => {
    const res = await api.get<Organization>('/organizations/my-org');
    return res.data;
  },
  updateMyOrg: async (data: Partial<Organization>): Promise<Organization> => {
    const res = await api.patch<Organization>('/organizations/my-org', data);
    return res.data;
  },
  get: async (id: number): Promise<Organization> => {
    const res = await api.get<Organization>(`/organizations/${id}`);
    return res.data;
  },
  create: async (data: {
    name: string;
    code: string;
    company_cin?: string;
    contact_email: string;
    contact_phone?: string;
    address?: string;
    is_active?: boolean;
  }): Promise<Organization> => {
    const res = await api.post<Organization>('/organizations', data);
    return res.data;
  },
  update: async (id: number, data: Partial<Organization>): Promise<Organization> => {
    const res = await api.patch<Organization>(`/organizations/${id}`, data);
    return res.data;
  },
  setStatus: async (id: number, is_active: boolean): Promise<Organization> => {
    const res = await api.patch<Organization>(`/organizations/${id}/status`, { is_active });
    return res.data;
  },
  delete: async (id: number): Promise<any> => {
    const res = await api.delete(`/organizations/${id}`);
    return res.data;
  },
  getDashboard: async (id: number): Promise<OrganizationDashboard> => {
    const res = await api.get<OrganizationDashboard>(`/organizations/${id}/dashboard`);
    return res.data;
  },
};

export const authApi = {
  login: async (credentials: { email: string; password: string }): Promise<AuthResponse> => {
    const res = await api.post<AuthResponse>('/auth/login', credentials);
    return res.data;
  },
  register: async (data: any): Promise<User> => {
    const res = await api.post<User>('/auth/register', data);
    return res.data;
  },
  getProfile: async (): Promise<User> => {
    const res = await api.get<User>('/auth/me');
    return res.data;
  },
  changePassword: async (data: { current_password: string; new_password: string }) => {
    const res = await api.put('/auth/change-password', data);
    return res.data;
  },
  linkFirebaseIdentity: async (firebaseIdToken: string) => {
    const res = await api.post('/auth/firebase/link', { firebase_id_token: firebaseIdToken });
    return res.data;
  },
  getFirebaseMigrationReport: async () => {
    const res = await api.get('/auth/firebase/migration-report');
    return res.data;
  },
};

export const branchApi = {
  list: async (params?: {
    search?: string;
    city?: string;
    is_active?: boolean;
    is_hub?: boolean;
  }): Promise<Branch[]> => {
    const res = await api.get<Branch[]>('/branches', { params });
    return res.data;
  },
  listHubs: async (params?: { search?: string }): Promise<Branch[]> => {
    const res = await api.get<Branch[]>('/branches/hubs', { params });
    return res.data;
  },
  getDetails: async (id: number): Promise<BranchDetailResponse> => {
    const res = await api.get<BranchDetailResponse>(`/branches/${id}/details`);
    return res.data;
  },
  assignHub: async (id: number, parent_hub_id: number | null): Promise<Branch> => {
    const res = await api.post<Branch>(`/branches/${id}/assign-hub`, { parent_hub_id });
    return res.data;
  },
  suggestHubs: async (id: number): Promise<HubSuggestionItem[]> => {
    const res = await api.get<HubSuggestionItem[]>(`/branches/${id}/suggest-hub`);
    return res.data;
  },
  create: async (data: Partial<Branch>): Promise<Branch> => {
    const res = await api.post<Branch>('/branches', data);
    return res.data;
  },
  update: async (id: number, data: Partial<Branch>): Promise<Branch> => {
    const res = await api.put<Branch>(`/branches/${id}`, data);
    return res.data;
  },
  updateOperations: async (id: number, data: Partial<Branch>): Promise<Branch> => {
    const res = await api.patch<Branch>(`/branches/${id}/operations`, data);
    return res.data;
  },
  delete: async (id: number) => {
    const res = await api.delete(`/branches/${id}`);
    return res.data;
  },
  activate: async (id: number): Promise<Branch> => {
    const res = await api.post<Branch>(`/branches/${id}/activate`);
    return res.data;
  },
  deactivate: async (id: number) => {
    const res = await api.post(`/branches/${id}/deactivate`);
    return res.data;
  },
  getDashboard: async (id: number): Promise<BranchDashboard> => {
    const res = await api.get<BranchDashboard>(`/branches/${id}/dashboard`);
    return res.data;
  },
};

export const employeeApi = {
  list: async (params?: {
    branch_id?: number;
    role?: string;
    is_active?: boolean;
    search?: string;
    designation?: string;
    availability_status?: string;
  }): Promise<User[]> => {
    const res = await api.get<User[]>('/employees', { params });
    return res.data;
  },
  create: async (data: any): Promise<User> => {
    const res = await api.post<User>('/employees', data);
    return res.data;
  },
  update: async (id: number, data: Partial<User>): Promise<User> => {
    const res = await api.put<User>(`/employees/${id}`, data);
    return res.data;
  },
  activate: async (id: number): Promise<User> => {
    const res = await api.post<User>(`/employees/${id}/activate`);
    return res.data;
  },
  deactivate: async (id: number): Promise<User> => {
    const res = await api.post<User>(`/employees/${id}/deactivate`);
    return res.data;
  },
  delete: async (id: number): Promise<any> => {
    const res = await api.delete(`/employees/${id}`);
    return res.data;
  },
  getWorkload: async (id: number) => {
    const res = await api.get(`/employees/${id}/workload`);
    return res.data;
  },
  invite: async (id: number): Promise<EmployeeInviteResponse> => {
    const res = await api.post<EmployeeInviteResponse>(`/employees/${id}/invite`);
    return res.data;
  },
  acceptInvite: async (data: {
    invite_token: string;
    new_password: string;
    full_name?: string;
    phone?: string;
  }) => {
    const res = await api.post('/employees/accept-invite', data);
    return res.data;
  },
  getDashboard: async (id: number): Promise<EmployeeDashboard> => {
    const res = await api.get<EmployeeDashboard>(`/employees/${id}/dashboard`);
    return res.data;
  },
};

export const customerApi = {
  list: async (search?: string): Promise<User[]> => {
    const res = await api.get<User[]>('/customers', { params: { search } });
    return res.data;
  },
  create: async (data: {
    email: string;
    full_name: string;
    password?: string;
    phone?: string;
    company_name?: string;
    gst_number?: string;
    default_pickup_address?: string;
    default_delivery_address?: string;
  }): Promise<User> => {
    const res = await api.post<User>('/customers', data);
    return res.data;
  },
  update: async (
    id: number,
    data: {
      full_name?: string;
      phone?: string;
      is_active?: boolean;
      company_name?: string;
      gst_number?: string;
      default_pickup_address?: string;
      default_delivery_address?: string;
    },
  ): Promise<User> => {
    const res = await api.patch<User>(`/customers/${id}`, data);
    return res.data;
  },
  delete: async (id: number): Promise<any> => {
    const res = await api.delete(`/customers/${id}`);
    return res.data;
  },
  get: async (id: number): Promise<User> => {
    const res = await api.get<User>(`/customers/${id}`);
    return res.data;
  },
  getParcels: async (id: number): Promise<Parcel[]> => {
    const res = await api.get<Parcel[]>(`/customers/${id}/parcels`);
    return res.data;
  },
  getMyProfile: async (): Promise<User> => {
    const res = await api.get<User>('/customers/me/profile');
    return res.data;
  },
  updateMyProfile: async (data: CustomerProfileUpdate): Promise<User> => {
    const res = await api.put<User>('/customers/me/profile', data);
    return res.data;
  },
  getMyParcels: async (): Promise<Parcel[]> => {
    const res = await api.get<Parcel[]>('/customers/me/parcels');
    return res.data;
  },
};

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
  downloadLabel: async (trackingNumber: string) => {
    const res = await api.get(`/parcels/${trackingNumber}/label`, {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `shipping_label_${trackingNumber}.pdf`);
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
    const origin = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
    return `${origin}/api/v1/tracking/live/${trackingNumber}`;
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
};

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
    const baseUrl = import.meta.env.VITE_API_URL || '/api/v1';
    return `${baseUrl}/routes/import-template`;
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

export { regionsApi } from './regions';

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

export const pickupApi = {
  setAvailability: async (data: {
    is_online: boolean;
    is_available?: boolean;
    auto_accept_dedicated?: boolean;
    latitude?: number;
    longitude?: number;
  }): Promise<any> => {
    const res = await api.post('/agents/availability', data);
    return res.data;
  },
  getMyAvailability: async (): Promise<any> => {
    const res = await api.get('/agents/availability');
    return res.data;
  },
  listAgentPresence: async (onlineOnly = false): Promise<any> => {
    const res = await api.get('/agents/presence', { params: { online_only: onlineOnly } });
    return res.data;
  },
  sendAgentLocation: async (data: {
    latitude: number;
    longitude: number;
    gps_accuracy_m?: number;
    heading_deg?: number;
    speed_kmh?: number;
    is_simulated?: boolean;
  }): Promise<any> => {
    const res = await api.post('/agents/location', data);
    return res.data;
  },
  getMyOffers: async (statusFilter?: string): Promise<any> => {
    const res = await api.get('/agents/offers', { params: statusFilter ? { status_filter: statusFilter } : undefined });
    return res.data;
  },
  acceptOffer: async (offerId: number): Promise<any> => {
    const res = await api.post(`/pickups/offers/${offerId}/accept`);
    return res.data;
  },
  rejectOffer: async (offerId: number, reason = 'Agent declined offer'): Promise<any> => {
    const res = await api.post(`/pickups/offers/${offerId}/reject`, { reason });
    return res.data;
  },
  arriveAtSender: async (offerId: number, data: { latitude: number; longitude: number; override_reason?: string }): Promise<any> => {
    const res = await api.post(`/pickups/offers/${offerId}/arrive`, data);
    return res.data;
  },
  verifyAndPickup: async (
    offerId: number,
    data: { scanned_code: string; actual_weight_kg?: number; latitude?: number; longitude?: number; notes?: string }
  ): Promise<any> => {
    const res = await api.post(`/pickups/offers/${offerId}/verify-pickup`, data);
    return res.data;
  },
  handoverBranch: async (
    offerId: number,
    data: { latitude?: number; longitude?: number; notes?: string }
  ): Promise<any> => {
    const res = await api.post(`/pickups/offers/${offerId}/handover-branch`, data);
    return res.data;
  },
  listEscalations: async (): Promise<any> => {
    const res = await api.get('/pickups/escalations');
    return res.data;
  },
  manualAssignPickup: async (pickupRequestId: number, data: { agent_id: number; vehicle_id?: number; reason?: string }): Promise<any> => {
    const res = await api.post(`/pickups/${pickupRequestId}/manual-assign`, data);
    return res.data;
  },
  autoAssignDelivery: async (parcelId: number): Promise<any> => {
    const res = await api.post(`/assignments/auto-assign-delivery/${parcelId}`);
    return res.data;
  },
  completeDelivery: async (parcelId: number, data: { latitude?: number; longitude?: number; recipient_name?: string; notes?: string; override_geofence?: boolean }): Promise<any> => {
    const res = await api.post(`/deliveries/${parcelId}/complete`, data);
    return res.data;
  },
  failDelivery: async (parcelId: number, data: { failure_reason: string; latitude?: number; longitude?: number; notes?: string }): Promise<any> => {
    const res = await api.post(`/deliveries/${parcelId}/fail`, data);
    return res.data;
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

export const ecosystemApi = {
  getPlatformOverview: async (): Promise<any> => {
    const res = await api.get('/platform/overview');
    return res.data;
  },
  onboardCompany: async (data: {
    cin: string;
    representative_name: string;
    admin_email: string;
    admin_full_name: string;
    admin_password: string;
    serviceable_districts: string[];
    supported_service_types: string[];
    activate_immediately: boolean;
  }): Promise<any> => {
    const res = await api.post('/platform/onboarding', data);
    return res.data;
  },
  updateOnboardingStatus: async (orgId: number, onboarding_status: string, representative_verified?: boolean): Promise<any> => {
    const res = await api.patch(`/platform/onboarding/${orgId}/status`, {
      onboarding_status,
      representative_verified,
    });
    return res.data;
  },
  listPartnerAgreements: async (orgId?: number): Promise<any> => {
    const res = await api.get('/partners', { params: orgId ? { org_id: orgId } : undefined });
    return res.data;
  },
  createPartnerAgreement: async (data: {
    source_org_id?: number;
    partner_org_id: number;
    permitted_services?: string;
    permitted_districts?: string;
    allow_hub_sharing?: boolean;
    allow_vehicle_sharing?: boolean;
    allow_last_mile_transfer?: boolean;
    commission_pct?: number;
    settlement_terms?: string;
    auto_activate?: boolean;
  }): Promise<any> => {
    const res = await api.post('/partners/agreements', data);
    return res.data;
  },
  respondPartnerAgreement: async (agreementId: number, action: 'APPROVE' | 'REJECT' | 'SUSPEND', reason?: string): Promise<any> => {
    const res = await api.post(`/partners/agreements/${agreementId}/respond`, { action, reason });
    return res.data;
  },
  getRecommendations: async (data: {
    sender_city: string;
    receiver_city: string;
    weight_kg: number;
    length_cm?: number;
    width_cm?: number;
    height_cm?: number;
    service_type?: string;
    preference?: string;
    include_demo?: boolean;
  }): Promise<any> => {
    const res = await api.post('/bookings/recommendations', data);
    return res.data;
  },
  listTransfers: async (): Promise<any> => {
    const res = await api.get('/transfers');
    return res.data;
  },
  initiateTransfer: async (data: {
    parcel_id: number;
    partner_org_id: number;
    to_branch_id: number;
    transfer_fee_inr?: number;
    notes?: string;
  }): Promise<any> => {
    const res = await api.post('/transfers', data);
    return res.data;
  },
  actionTransfer: async (transferId: number, action: 'ACCEPT' | 'DISPATCH' | 'RECEIVE_HANDOVER', vehicle_id?: number, driver_id?: number): Promise<any> => {
    const res = await api.post(`/transfers/${transferId}/action`, { action, vehicle_id, driver_id });
    return res.data;
  },
  upsertPricingRule: async (data: any): Promise<any> => {
    const res = await api.post('/billing/pricing-rules', data);
    return res.data;
  },
  listInvoices: async (): Promise<any> => {
    const res = await api.get('/billing/invoices');
    return res.data;
  },
  generateInvoice: async (parcelId: number): Promise<any> => {
    const res = await api.post(`/billing/invoices/${parcelId}`);
    return res.data;
  },
  listSettlements: async (): Promise<any> => {
    const res = await api.get('/billing/settlements');
    return res.data;
  },
  actionSettlement: async (settlementId: number, action: 'APPROVE' | 'SETTLE'): Promise<any> => {
    const res = await api.post(`/billing/settlements/${settlementId}/action`, { action });
    return res.data;
  },
  listAiModels: async (): Promise<any> => {
    const res = await api.get('/ai/models');
    return res.data;
  },
  trainAiModel: async (): Promise<any> => {
    const res = await api.post('/ai/models/train');
    return res.data;
  },
  getUtilization: async (): Promise<any> => {
    const res = await api.get('/ai/utilization');
    return res.data;
  },
  listNotifications: async (): Promise<any> => {
    const res = await api.get('/notifications');
    return res.data;
  },
  listIntegrations: async (): Promise<any> => {
    const res = await api.get('/integrations');
    return res.data;
  },
  createIntegration: async (data: { provider_name: string; base_url: string; sync_direction?: string }): Promise<any> => {
    const res = await api.post('/integrations', data);
    return res.data;
  },
};

export interface PaginatedResponse<T = any> {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: T[];
}

export const centralizedApi = {
  getFilterOptions: async (params?: { company_id?: number; district?: string; city?: string }): Promise<any> => {
    const res = await api.get('/centralized/filter-options', { params });
    return res.data;
  },
  listCompanies: async (params?: {
    q?: string;
    district?: string;
    city?: string;
    service_category?: string;
    verification_status?: string;
    onboarding_status?: string;
    is_active?: boolean;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: string;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/companies', { params });
    return res.data;
  },
  createCompany: async (data: any): Promise<any> => {
    const res = await api.post('/centralized/companies', data);
    return res.data;
  },
  updateCompany: async (companyId: number, data: any): Promise<any> => {
    const res = await api.patch(`/centralized/companies/${companyId}`, data);
    return res.data;
  },
  deleteCompany: async (companyId: number): Promise<any> => {
    const res = await api.delete(`/centralized/companies/${companyId}`);
    return res.data;
  },
  listOrganizations: async (params?: {
    search?: string;
    is_active?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/organizations', { params });
    return res.data;
  },
  listCustomers: async (params?: {
    company_id?: number;
    is_active?: boolean;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/customers', { params });
    return res.data;
  },
  listBranches: async (params?: {
    company_id?: number;
    district?: string;
    city?: string;
    hub_id?: number;
    operating_status?: string;
    search?: string;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: string;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/branches', { params });
    return res.data;
  },
  listHubs: async (params?: {
    company_id?: number;
    district?: string;
    city?: string;
    hub_type?: string;
    operating_status?: string;
    search?: string;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: string;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/hubs', { params });
    return res.data;
  },
  listEmployees: async (params?: {
    company_id?: number;
    district?: string;
    city?: string;
    branch_id?: number;
    hub_id?: number;
    role?: string;
    designation?: string;
    availability?: string;
    account_status?: string;
    search?: string;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: string;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/employees', { params });
    return res.data;
  },
  listVehicles: async (params?: {
    company_id?: number;
    district?: string;
    city?: string;
    branch_id?: number;
    hub_id?: number;
    vehicle_type?: string;
    status_filter?: string;
    search?: string;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: string;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/vehicles', { params });
    return res.data;
  },
  listShipments: async (params?: {
    company_id?: number;
    district?: string;
    city?: string;
    branch_id?: number;
    status_filter?: string;
    priority?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/centralized/shipments', { params });
    return res.data;
  },
  listUsers: async (params?: {
    company_id?: number;
    branch_id?: number;
    role?: string;
    is_active?: boolean;
    email_verified?: boolean;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/users', { params });
    return res.data;
  },
  inviteUser: async (data: {
    email: string;
    full_name: string;
    role: string;
    organization_id?: number;
    branch_id?: number;
    designation?: string;
    phone?: string;
    licensed_vehicle_types?: string;
  }): Promise<any> => {
    const res = await api.post('/users/invite', data);
    return res.data;
  },
  updateUserAccess: async (userId: number, data: { role?: string; is_active?: boolean; organization_id?: number; branch_id?: number }): Promise<any> => {
    const res = await api.patch(`/users/${userId}/access`, data);
    return res.data;
  },
  revokeUserSessions: async (userId: number): Promise<any> => {
    const res = await api.post(`/users/${userId}/revoke-sessions`);
    return res.data;
  },
  resetUserPassword: async (userId: number): Promise<any> => {
    const res = await api.post(`/users/${userId}/reset-password`);
    return res.data;
  },
  listAuditLogs: async (params?: {
    company_id?: number;
    action?: string;
    resource_type?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedResponse> => {
    const res = await api.get('/audit-logs', { params });
    return res.data;
  },
};

export const gpfdDispatchApi = {
  getMyAvailability: async () => {
    const res = await api.get('/agents/me/availability');
    return res.data;
  },
  setMyAvailability: async (data: {
    availability_state?: string;
    is_online?: boolean;
    is_available?: boolean;
    shift_active?: boolean;
    vehicle_id?: number;
    branch_id?: number;
    latitude?: number;
    longitude?: number;
    accuracy_m?: number;
    location_source?: string;
    is_simulated?: boolean;
  }) => {
    const res = await api.post('/agents/me/availability', data);
    return res.data;
  },
  updateMyLocation: async (data: {
    latitude: number;
    longitude: number;
    accuracy_m?: number;
    heading_deg?: number;
    speed_kmh?: number;
    device_timestamp?: string;
    location_source?: string;
    is_simulated?: boolean;
  }) => {
    const res = await api.post('/agents/me/location', data);
    return res.data;
  },
  getMyOffers: async (includeClosed = true) => {
    const res = await api.get('/dispatch/offers/me', { params: { include_closed: includeClosed } });
    return res.data;
  },
  acceptOffer: async (offerId: number) => {
    const res = await api.post(`/dispatch/offers/${offerId}/accept`);
    return res.data;
  },
  declineOffer: async (offerId: number, reason?: string) => {
    const res = await api.post(`/dispatch/offers/${offerId}/decline`, reason ? { reason } : {});
    return res.data;
  },
  optimizePickupRoute: async (assignmentId: number, objective: 'FASTEST' | 'SHORTEST' = 'FASTEST') => {
    const res = await api.post(`/dispatch/assignments/${assignmentId}/optimize-pickup-route`, null, {
      params: { objective },
    });
    return res.data;
  },
  listRequests: async (params?: {
    company_id?: number;
    branch_id?: number;
    dispatch_status?: string;
    agent_id?: number;
    search?: string;
    page?: number;
    page_size?: number;
  }) => {
    const res = await api.get('/dispatch/requests', { params });
    return res.data;
  },
  getRequestDetail: async (requestId: number) => {
    const res = await api.get(`/dispatch/requests/${requestId}`);
    return res.data;
  },
  retryRequest: async (requestId: number) => {
    const res = await api.post(`/dispatch/requests/${requestId}/retry`);
    return res.data;
  },
  cancelRequest: async (requestId: number, reason: string) => {
    const res = await api.post(`/dispatch/requests/${requestId}/cancel`, { reason });
    return res.data;
  },
  manualAssignRequest: async (
    requestId: number,
    data: { agent_id: number; vehicle_id?: number; reason: string },
  ) => {
    const res = await api.post(`/dispatch/requests/${requestId}/manual-assign`, data);
    return res.data;
  },
  withdrawRequest: async (requestId: number, data: { reason: string; requeue?: boolean }) => {
    const res = await api.post(`/dispatch/requests/${requestId}/withdraw`, data);
    return res.data;
  },
  getMetrics: async (params?: { company_id?: number }) => {
    const res = await api.get('/dispatch/metrics', { params });
    return res.data;
  },
  listPolicies: async () => {
    const res = await api.get('/dispatch/policies');
    return res.data;
  },
  updatePolicy: async (policyId: number, data: Record<string, any>) => {
    const res = await api.patch(`/dispatch/policies/${policyId}`, data);
    return res.data;
  },
  getParcelPickupStatus: async (trackingNumber: string) => {
    const res = await api.get(`/parcels/${encodeURIComponent(trackingNumber)}/pickup-status`);
    return res.data;
  },
};

export const notificationsApi = {
  list: async (params?: {
    unread_only?: boolean;
    category?: string;
    severity?: string;
    status?: string;
    search?: string;
    company_id?: number;
    branch_id?: number;
    page?: number;
    page_size?: number;
    limit?: number;
  }) => {
    const res = await api.get('/notifications', { params });
    return res.data;
  },
  markRead: async (notificationId: number) => {
    const res = await api.post(`/notifications/${notificationId}/read`);
    return res.data;
  },
  markAllRead: async () => {
    const res = await api.post('/notifications/read-all');
    return res.data;
  },
  getPreferences: async () => {
    const res = await api.get('/notifications/preferences');
    return res.data;
  },
  updatePreferences: async (payload: Record<string, any>) => {
    const res = await api.put('/notifications/preferences', payload);
    return res.data;
  },
  getProvidersHealth: async () => {
    const res = await api.get('/notifications/providers/health');
    return res.data;
  },
  listDevices: async () => {
    const res = await api.get('/notifications/devices');
    return res.data;
  },
  registerFcmDevice: async (payload: { token: string; device_platform?: 'WEB' | 'ANDROID' | 'IOS'; device_label?: string }) => {
    const res = await api.post('/notifications/devices/register', payload);
    return res.data;
  },
  revokeFcmDevice: async (token: string) => {
    const res = await api.post('/notifications/devices/revoke', { token });
    return res.data;
  },
};

export const systemReliabilityApi = {
  getHealthMetrics: async () => {
    const res = await api.get('/system/health-metrics');
    return res.data;
  },
  listOutbox: async (params?: Record<string, any>) => {
    const res = await api.get('/system/outbox', { params });
    return res.data;
  },
  replayOutbox: async (outboxId: number) => {
    const res = await api.post(`/system/outbox/${outboxId}/replay`);
    return res.data;
  },
  listJobs: async (params?: Record<string, any>) => {
    const res = await api.get('/system/jobs', { params });
    return res.data;
  },
  retryJob: async (jobId: number) => {
    const res = await api.post(`/system/jobs/${jobId}/retry`);
    return res.data;
  },
  runWorkerOnce: async () => {
    const res = await api.post('/system/workers/run-once');
    return res.data;
  },
  runRetentionCleanup: async (payload: { dry_run?: boolean; outbox_days?: number; jobs_days?: number }) => {
    const res = await api.post('/system/retention/cleanup', payload);
    return res.data;
  },
  listExceptions: async (params?: Record<string, any>) => {
    const res = await api.get('/system/exceptions', { params });
    return res.data;
  },
  sweepExceptions: async () => {
    const res = await api.post('/system/exceptions/sweep');
    return res.data;
  },
  resolveException: async (exceptionId: number, payload: { resolution_notes: string; status: string }) => {
    const res = await api.post(`/system/exceptions/${exceptionId}/resolve`, payload);
    return res.data;
  },
  listLinehaulRecommendations: async (params?: Record<string, any>) => {
    const res = await api.get('/linehaul/recommendations', { params });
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

export const mlApi = {
  getStatus: async (): Promise<MLStatusResponse> => {
    const res = await api.get<MLStatusResponse>('/ml/status');
    return res.data;
  },
  listModels: async (params?: { task_type?: string; status?: string; page?: number; page_size?: number }): Promise<{ total: number; models: MLModelRegistryItem[] }> => {
    const res = await api.get('/ml/models', { params });
    return res.data;
  },
  listTrainingRuns: async (params?: { page?: number; page_size?: number }): Promise<{ total: number; training_runs: MLTrainingRun[] }> => {
    const res = await api.get('/ml/training-runs', { params });
    return res.data;
  },
  startTrainingRun: async (payload: {
    task_type?: string;
    organization_id?: number;
    allow_synthetic_fallback?: boolean;
    synthetic_shipment_count?: number;
    allow_cross_company?: boolean;
    auto_activate_if_better?: boolean;
    run_async?: boolean;
  }) => {
    const res = await api.post('/ml/training-runs', payload);
    return res.data;
  },
  activateModel: async (modelId: number, reason?: string): Promise<MLModelRegistryItem> => {
    const res = await api.post<MLModelRegistryItem>(`/ml/models/${modelId}/activate`, { reason });
    return res.data;
  },
  rollbackModel: async (modelId: number, reason?: string): Promise<MLModelRegistryItem> => {
    const res = await api.post<MLModelRegistryItem>(`/ml/models/${modelId}/rollback`, { reason });
    return res.data;
  },
  getShipmentPrediction: async (trackingNumber: string): Promise<MLShipmentPrediction> => {
    const res = await api.get<MLShipmentPrediction>(`/ml/shipments/${encodeURIComponent(trackingNumber)}/prediction`);
    return res.data;
  },
  recalculateShipmentPrediction: async (trackingNumber: string): Promise<MLShipmentPrediction> => {
    const res = await api.post<MLShipmentPrediction>(`/ml/shipments/${encodeURIComponent(trackingNumber)}/recalculate`);
    return res.data;
  },
  getPredictionHistory: async (trackingNumber: string): Promise<{ tracking_number: string; count: number; history: MLShipmentPrediction[] }> => {
    const res = await api.get(`/ml/shipments/${encodeURIComponent(trackingNumber)}/prediction-history`);
    return res.data;
  },
  getShipmentRecommendations: async (trackingNumber: string) => {
    const res = await api.get(`/ml/shipments/${encodeURIComponent(trackingNumber)}/recommendations`);
    return res.data;
  },
  listDelayRisks: async (params?: Record<string, any>): Promise<{ total: number; page: number; page_size: number; risk_items: MLDelayRiskItem[]; recent_alerts: any[] }> => {
    const res = await api.get('/ml/delay-risks', { params });
    return res.data;
  },
  acknowledgeAlert: async (alertId: number) => {
    const res = await api.post(`/ml/delay-risks/${alertId}/acknowledge`);
    return res.data;
  },
  getAnalytics: async () => {
    const res = await api.get('/ml/analytics');
    return res.data;
  },
  getMonitoring: async (windowHours = 168) => {
    const res = await api.get('/ml/monitoring', { params: { window_hours: windowHours } });
    return res.data;
  },
  triggerMonitoringSweep: async () => {
    const res = await api.post('/ml/monitoring/sweep');
    return res.data;
  },
};

export const financeApi = {
  getOverview: async (params?: { organization_id?: number; bypass_cache?: boolean }) => {
    const res = await api.get('/finance/overview', { params });
    return res.data;
  },
  listTaxConfigs: async (organization_id?: number) => {
    const res = await api.get('/tax-configurations', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  upsertTaxConfig: async (payload: any) => {
    const res = await api.post('/tax-configurations', payload);
    return res.data;
  },
  listTariffs: async (organization_id?: number) => {
    const res = await api.get('/tariffs', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  createTariff: async (payload: any) => {
    const res = await api.post('/tariffs', payload);
    return res.data;
  },
  calculateQuotation: async (payload: any) => {
    const res = await api.post('/quotations/calculate', payload);
    return res.data;
  },
  listQuotations: async () => {
    const res = await api.get('/quotations');
    return res.data;
  },
  createPaymentOrder: async (payload: {
    parcel_id: number;
    quotation_id?: number;
    provider?: string;
    payment_method: string;
    idempotency_key?: string;
  }) => {
    const res = await api.post('/payments/orders', payload);
    return res.data;
  },
  verifyPayment: async (
    paymentId: number,
    payload: {
      provider_payment_id?: string;
      provider_signature?: string;
      amount?: number;
      currency?: string;
      simulate_outcome?: string;
      failure_reason?: string;
    },
  ) => {
    const res = await api.post(`/payments/${paymentId}/verify`, payload);
    return res.data;
  },
  listPayments: async (params?: { organization_id?: number; status?: string }) => {
    const res = await api.get('/payments', { params });
    return res.data;
  },
  getProviderHealth: async () => {
    const res = await api.get('/payments/providers/health');
    return res.data;
  },
  listInvoices: async (organization_id?: number) => {
    const res = await api.get('/invoices', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  ensureInvoiceForParcel: async (parcelId: number) => {
    const res = await api.post(`/invoices/parcel/${parcelId}`);
    return res.data;
  },
  getInvoiceDetail: async (invoiceId: number) => {
    const res = await api.get(`/invoices/${invoiceId}`);
    return res.data;
  },
  downloadInvoicePdf: async (invoiceId: number, invoiceNumber: string) => {
    const res = await api.get(`/invoices/${invoiceId}/pdf`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
    const a = document.createElement('a');
    a.href = url;
    a.setAttribute('download', `${invoiceNumber}.pdf`);
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },
  requestRefund: async (payload: {
    parcel_id: number;
    payment_id?: number;
    requested_amount: number;
    reason: string;
    trigger_type?: string;
    idempotency_key?: string;
  }) => {
    const res = await api.post('/refunds', payload);
    return res.data;
  },
  actOnRefund: async (
    refundId: number,
    payload: { action: 'REVIEW' | 'APPROVE' | 'REJECT' | 'EXECUTE'; approved_amount?: number; notes?: string },
  ) => {
    const res = await api.post(`/refunds/${refundId}/action`, payload);
    return res.data;
  },
  listRefunds: async (organization_id?: number) => {
    const res = await api.get('/refunds', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  recordCashCollection: async (payload: {
    parcel_id: number;
    collected_shipping_amount: number;
    collection_stage: 'PICKUP' | 'DELIVERY';
    notes?: string;
  }) => {
    const res = await api.post('/cod/cash-collections', payload);
    return res.data;
  },
  recordCodCollection: async (payload: {
    parcel_id: number;
    collected_merchant_cod_amount: number;
    collected_shipping_amount: number;
    payment_mode: 'CASH' | 'UPI_QR' | 'POS_CARD';
    notes?: string;
  }) => {
    const res = await api.post('/cod/collections', payload);
    return res.data;
  },
  submitRemittance: async (payload: {
    branch_id: number;
    cash_collection_ids?: number[];
    cod_collection_ids?: number[];
    declared_shipping_cash?: number;
    declared_cod_cash?: number;
    notes?: string;
  }) => {
    const res = await api.post('/cod/remittances', payload);
    return res.data;
  },
  acknowledgeRemittance: async (
    remittanceId: number,
    payload: { verified_total: number; discrepancy_notes?: string },
  ) => {
    const res = await api.post(`/cod/remittances/${remittanceId}/acknowledge`, payload);
    return res.data;
  },
  getCodSummary: async (organization_id?: number) => {
    const res = await api.get('/cod/summary', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  recordExpense: async (payload: any) => {
    const res = await api.post('/expenses', payload);
    return res.data;
  },
  actOnExpense: async (expenseId: number, action: 'APPROVE' | 'REJECT', notes?: string) => {
    const res = await api.post(`/expenses/${expenseId}/action`, { action, notes });
    return res.data;
  },
  listExpenses: async (organization_id?: number) => {
    const res = await api.get('/expenses', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  estimateTransportCost: async (params: {
    distance_km: number;
    vehicle_id?: number;
    manifest_id?: number;
    parcel_count?: number;
    organization_id?: number;
  }) => {
    const res = await api.get('/finance/transport-cost-estimate', { params });
    return res.data;
  },
  getLedgerAccounts: async (organization_id?: number) => {
    const res = await api.get('/finance/ledger/accounts', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  listLedgerEntries: async (organization_id?: number) => {
    const res = await api.get('/finance/ledger/entries', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  prepareSettlement: async (payload: any) => {
    const res = await api.post('/settlements/prepare', payload);
    return res.data;
  },
  actOnSettlement: async (
    settlementId: number,
    payload: { action: 'APPROVE' | 'MARK_PAID' | 'DISPUTE'; payout_reference?: string; notes?: string },
  ) => {
    const res = await api.post(`/settlements/${settlementId}/action`, payload);
    return res.data;
  },
  listSettlements: async (organization_id?: number) => {
    const res = await api.get('/settlements', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
  runReconciliation: async (payload: any) => {
    const res = await api.post('/reconciliation/run', payload);
    return res.data;
  },
  resolveReconciliation: async (recId: number, resolved_notes: string) => {
    const res = await api.post(`/reconciliation/${recId}/resolve`, { resolved_notes });
    return res.data;
  },
  listReconciliations: async (organization_id?: number) => {
    const res = await api.get('/reconciliation', { params: organization_id ? { organization_id } : undefined });
    return res.data;
  },
};



