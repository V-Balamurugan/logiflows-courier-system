/** Organization, user authentication, branch, employee, customer, ecosystem & centralized admin API clients. */
import api from './client';
import type {
  User,
  AuthResponse,
  Branch,
  BranchDetailResponse,
  HubSuggestionItem,
  Parcel,
  Organization,
  OrganizationDashboard,
  BranchDashboard,
  EmployeeDashboard,
  EmployeeInviteResponse,
  CustomerProfileUpdate,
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
  getProfile: async (config?: { _skipAuthRedirect?: boolean }): Promise<User> => {
    const res = await api.get<User>('/auth/me', config as any);
    return res.data;
  },
  firebaseRegister: async (payload: {
    firebase_id_token: string;
    full_name: string;
    phone: string;
    company_name?: string;
    gst_number?: string;
    default_address?: string;
    accepted_terms: boolean;
  }): Promise<{
    user: User;
    requires_email_verification: boolean;
    requires_profile_completion: boolean;
  }> => {
    const res = await api.post('/auth/firebase/register', payload, { _skipAuthRedirect: true } as any);
    return res.data;
  },
  firebaseLogin: async (payload: {
    firebase_id_token: string;
    full_name?: string;
  }): Promise<{
    user: User;
    requires_email_verification: boolean;
    requires_profile_completion: boolean;
  }> => {
    const res = await api.post('/auth/firebase/login', payload, { _skipAuthRedirect: true } as any);
    return res.data;
  },
  firebaseSyncProfile: async (payload: {
    full_name?: string;
    phone?: string;
    company_name?: string;
    gst_number?: string;
    default_pickup_address?: string;
    default_delivery_address?: string;
  }): Promise<{
    user: User;
    requires_email_verification: boolean;
    requires_profile_completion: boolean;
  }> => {
    const res = await api.post('/auth/firebase/sync-profile', payload);
    return res.data;
  },
  firebaseMigrateExisting: async (payload: {
    firebase_id_token: string;
    legacy_password: string;
  }): Promise<{
    user: User;
    requires_email_verification: boolean;
    requires_profile_completion: boolean;
  }> => {
    const res = await api.post('/auth/firebase/migrate-existing', payload, { _skipAuthRedirect: true } as any);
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
