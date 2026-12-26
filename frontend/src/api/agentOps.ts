/** Unified Agent Operations & Supervisor Control Center API client. */
import api from './client';

export interface AgentWorkspaceFilters {
  search?: string;
  status_bucket?: string;
  assignment_type?: string;
}

export interface SupervisorOverviewFilters {
  organization_id?: number;
  branch_id?: number;
  district?: string;
  role_filter?: string;
  availability_filter?: string;
  status_filter?: string;
  vehicle_id?: number;
  search?: string;
  sort_by?: string;
  sort_dir?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface DutyAndIssuesPayload {
  availability_state?: string;
  is_online?: boolean;
  shift_active?: boolean;
  unavailable_reason?: string;
  vehicle_issue_notes?: string;
  latitude?: number;
  longitude?: number;
}

export interface SupervisorOverridePayload {
  action: 'ASSIGN' | 'REASSIGN' | 'REASSIGN_VEHICLE' | 'CANCEL' | 'RESCHEDULE';
  parcel_id: number;
  employee_id?: number;
  vehicle_id?: number;
  reason: string;
  reschedule_at?: string;
  organization_id?: number;
}

export const agentOpsApi = {
  getWorkspace: async (params?: AgentWorkspaceFilters): Promise<any> => {
    const res = await api.get('/agent-ops/workspace', { params });
    return res.data;
  },
  getOverview: async (params?: SupervisorOverviewFilters): Promise<any> => {
    const res = await api.get('/agent-ops/overview', { params });
    return res.data;
  },
  getAgentDetail: async (agentId: number, organization_id?: number): Promise<any> => {
    const res = await api.get(`/agent-ops/agents/${agentId}/detail`, {
      params: organization_id !== undefined ? { organization_id } : undefined,
    });
    return res.data;
  },
  updateDutyAndIssues: async (payload: DutyAndIssuesPayload): Promise<any> => {
    const res = await api.post('/agent-ops/me/duty-and-issues', payload);
    return res.data;
  },
  submitOverride: async (payload: SupervisorOverridePayload): Promise<any> => {
    const res = await api.post('/agent-ops/overrides', payload);
    return res.data;
  },
  getLiveMap: async (params?: { organization_id?: number; branch_id?: number }): Promise<any> => {
    const res = await api.get('/agent-ops/live-map', { params });
    return res.data;
  },
  reportTripBreakdown: async (
    manifestId: number,
    payload: { description: string; severity?: 'MEDIUM' | 'HIGH' | 'CRITICAL'; latitude?: number; longitude?: number },
  ): Promise<any> => {
    const res = await api.post(`/agent-ops/trips/${manifestId}/breakdown`, payload);
    return res.data;
  },
  recalculateRoute: async (
    routeId: number,
    payload: {
      objective?: string;
      provider?: string;
      return_to_hub?: boolean;
      manual_stop_ids?: number[];
      expected_version_id?: number;
      idempotency_key?: string;
    },
  ): Promise<any> => {
    const res = await api.post(`/agent-ops/routes/${routeId}/recalculate`, payload);
    return res.data;
  },
};
