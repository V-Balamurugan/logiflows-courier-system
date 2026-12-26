/** Phase 20 Complete Operations, Customer Self-Service, Warehouse, NDR, Returns, Incidents, Support, SLA, Workforce, Fleet & Control Tower API clients. */
import api from './client';

export const addressBookApi = {
  list: async () => {
    const res = await api.get<any[]>('/customers/me/addresses');
    return res.data;
  },
  create: async (payload: any) => {
    const res = await api.post('/customers/me/addresses', payload);
    return res.data;
  },
  update: async (addressId: number, payload: any) => {
    const res = await api.put(`/customers/me/addresses/${addressId}`, payload);
    return res.data;
  },
  remove: async (addressId: number) => {
    const res = await api.delete(`/customers/me/addresses/${addressId}`);
    return res.data;
  },
};

export const bulkBookingApi = {
  downloadTemplate: async (format: 'csv' | 'xlsx' = 'csv') => {
    const res = await api.get(`/parcels/bulk/template?format=${format}`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `logiflows_bulk_booking_template.${format}`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
  previewUpload: async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    const res = await api.post('/parcels/bulk/preview', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return res.data;
  },
  commitJob: async (jobCode: string) => {
    const res = await api.post(`/parcels/bulk/${encodeURIComponent(jobCode)}/commit`);
    return res.data;
  },
  listJobs: async () => {
    const res = await api.get<any[]>('/parcels/bulk/jobs');
    return res.data;
  },
  getJobDetail: async (jobCode: string) => {
    const res = await api.get(`/parcels/bulk/jobs/${encodeURIComponent(jobCode)}`);
    return res.data;
  },
  downloadJobLabels: async (jobCode: string, format: 'a4' | 'thermal' = 'a4') => {
    const res = await api.get(`/parcels/bulk/jobs/${encodeURIComponent(jobCode)}/labels?format=${format}`, {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `bulk_labels_${jobCode}_${format}.pdf`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
};

export const warehouseApi = {
  listLocations: async (branchId?: number) => {
    const res = await api.get<any[]>('/warehouse/locations', { params: branchId ? { branch_id: branchId } : undefined });
    return res.data;
  },
  createLocation: async (payload: {
    branch_id: number;
    zone_code: string;
    rack_code: string;
    bin_code: string;
    capacity_parcels?: number;
    notes?: string;
  }) => {
    const res = await api.post('/warehouse/locations', payload);
    return res.data;
  },
  getDashboard: async (branchId?: number) => {
    const res = await api.get('/warehouse/dashboard', { params: branchId ? { branch_id: branchId } : undefined });
    return res.data;
  },
  reconcile: async (payload: { branch_id: number; scanned_tracking_numbers: string[]; notes?: string }) => {
    const res = await api.post('/warehouse/reconcile', payload);
    return res.data;
  },
  listReconciliations: async (branchId?: number) => {
    const res = await api.get<any[]>('/warehouse/reconciliations', {
      params: branchId ? { branch_id: branchId } : undefined,
    });
    return res.data;
  },
};

export const ndrApi = {
  getQueue: async (branchId?: number) => {
    const res = await api.get('/ndr/queue', { params: branchId ? { branch_id: branchId } : undefined });
    return res.data;
  },
  actionParcel: async (
    trackingOrId: string,
    payload: {
      action: 'SCHEDULE_REATTEMPT' | 'CORRECT_ADDRESS' | 'REASSIGN_AGENT' | 'HOLD_PARCEL' | 'INITIATE_RTO';
      notes?: string;
      corrected_address?: string;
      reassign_agent_id?: number;
      requested_date?: string;
      time_window?: string;
    },
  ) => {
    const res = await api.post(`/ndr/parcels/${encodeURIComponent(trackingOrId)}/action`, payload);
    return res.data;
  },
  listReschedules: async () => {
    const res = await api.get<any[]>('/reschedule');
    return res.data;
  },
  createReschedule: async (payload: {
    tracking_number: string;
    request_type: 'PICKUP' | 'DELIVERY';
    requested_date: string;
    time_window: 'MORNING_09_12' | 'AFTERNOON_12_16' | 'EVENING_16_20';
    reason: string;
    updated_address?: string;
  }) => {
    const res = await api.post('/reschedule', payload);
    return res.data;
  },
  reviewReschedule: async (reqId: number, payload: { decision: 'APPROVE' | 'REJECT'; review_notes?: string }) => {
    const res = await api.post(`/reschedule/${reqId}/review`, payload);
    return res.data;
  },
};

export const returnsApi = {
  list: async () => {
    const res = await api.get<any[]>('/returns');
    return res.data;
  },
  create: async (payload: {
    tracking_number: string;
    return_type?: 'CUSTOMER_RETURN' | 'RTO_FAILED_DELIVERY' | 'OPERATIONAL_EXCEPTION';
    reason_code: string;
    reason_notes?: string;
  }) => {
    const res = await api.post('/returns', payload);
    return res.data;
  },
  action: async (
    returnCode: string,
    payload: {
      action: 'APPROVE' | 'REJECT' | 'ASSIGN_PICKUP' | 'MARK_IN_TRANSIT' | 'RECEIVE_ORIGIN' | 'COMPLETE_HANDOVER';
      assigned_agent_id?: number;
      notes?: string;
      issue_refund?: boolean;
    },
  ) => {
    const res = await api.post(`/returns/${encodeURIComponent(returnCode)}/action`, payload);
    return res.data;
  },
};

export const incidentsApi = {
  list: async () => {
    const res = await api.get<any[]>('/incidents');
    return res.data;
  },
  report: async (payload: {
    tracking_number: string;
    category: string;
    severity?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
    description: string;
    evidence_urls?: string[];
  }) => {
    const res = await api.post('/incidents', payload);
    return res.data;
  },
  investigate: async (
    incidentCode: string,
    payload: {
      investigator_id?: number;
      status?: string;
      investigation_notes?: string;
      liability_party?: string;
      approve_liability?: boolean;
      resolution_summary?: string;
    },
  ) => {
    const res = await api.post(`/incidents/${encodeURIComponent(incidentCode)}/investigate`, payload);
    return res.data;
  },
  submitClaim: async (incidentCode: string, payload: { claimed_amount_inr: number; justification: string }) => {
    const res = await api.post(`/incidents/${encodeURIComponent(incidentCode)}/claims`, payload);
    return res.data;
  },
  adjudicateClaim: async (
    claimCode: string,
    payload: { decision: 'APPROVE' | 'REJECT'; approved_amount_inr?: number; review_notes?: string },
  ) => {
    const res = await api.post(`/incidents/claims/${encodeURIComponent(claimCode)}/adjudicate`, payload);
    return res.data;
  },
};

export const weightDiscrepancyApi = {
  list: async () => {
    const res = await api.get<any[]>('/weight-discrepancies');
    return res.data;
  },
  record: async (payload: { tracking_number: string; measured_weight_kg: number; evidence_notes?: string }) => {
    const res = await api.post('/weight-discrepancies', payload);
    return res.data;
  },
  dispute: async (discId: number, reason: string) => {
    const res = await api.post(`/weight-discrepancies/${discId}/dispute`, { reason });
    return res.data;
  },
  review: async (discId: number, decision: 'APPROVE' | 'WAIVE' | 'SETTLE') => {
    const res = await api.post(`/weight-discrepancies/${discId}/review`, { decision });
    return res.data;
  },
};

export const supportApi = {
  listTickets: async () => {
    const res = await api.get<any[]>('/support/tickets');
    return res.data;
  },
  createTicket: async (payload: {
    category: string;
    priority: 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT';
    subject: string;
    description: string;
    tracking_number?: string;
    organization_id?: number;
  }) => {
    const res = await api.post('/support/tickets', payload);
    return res.data;
  },
  getTicket: async (ticketCode: string) => {
    const res = await api.get(`/support/tickets/${encodeURIComponent(ticketCode)}`);
    return res.data;
  },
  addMessage: async (
    ticketCode: string,
    payload: { message_body: string; is_internal_note?: boolean; attachment_url?: string },
  ) => {
    const res = await api.post(`/support/tickets/${encodeURIComponent(ticketCode)}/messages`, payload);
    return res.data;
  },
  updateStatus: async (
    ticketCode: string,
    payload: { status: string; assigned_to_id?: number; resolution_summary?: string },
  ) => {
    const res = await api.post(`/support/tickets/${encodeURIComponent(ticketCode)}/status`, payload);
    return res.data;
  },
  listFeedback: async () => {
    const res = await api.get<any[]>('/feedback');
    return res.data;
  },
  submitFeedback: async (payload: {
    tracking_number: string;
    delivery_rating: number;
    service_rating: number;
    comments?: string;
  }) => {
    const res = await api.post('/feedback', payload);
    return res.data;
  },
  moderateFeedback: async (feedbackId: number, payload: { moderation_status: string; moderation_notes?: string }) => {
    const res = await api.post(`/feedback/${feedbackId}/moderate`, payload);
    return res.data;
  },
};

export const slaApi = {
  listPolicies: async () => {
    const res = await api.get<any[]>('/sla/policies');
    return res.data;
  },
  upsertPolicy: async (payload: any) => {
    const res = await api.put('/sla/policies', payload);
    return res.data;
  },
  evaluate: async () => {
    const res = await api.post('/sla/evaluate');
    return res.data;
  },
  listViolations: async () => {
    const res = await api.get<any[]>('/sla/violations');
    return res.data;
  },
  resolveViolation: async (violationId: number, resolution_notes: string) => {
    const res = await api.post(`/sla/violations/${violationId}/resolve`, { resolution_notes });
    return res.data;
  },
  getPerformance: async () => {
    const res = await api.get('/sla/performance');
    return res.data;
  },
};

export const workforceApi = {
  listShifts: async (employeeId?: number) => {
    const res = await api.get<any[]>('/workforce/shifts', {
      params: employeeId ? { employee_id: employeeId } : undefined,
    });
    return res.data;
  },
  createShift: async (payload: {
    employee_id: number;
    shift_date: string;
    shift_name: string;
    start_time: string;
    end_time: string;
  }) => {
    const res = await api.post('/workforce/shifts', payload);
    return res.data;
  },
  listLeaves: async () => {
    const res = await api.get<any[]>('/workforce/leaves');
    return res.data;
  },
  requestLeave: async (payload: {
    leave_type: 'CASUAL' | 'SICK' | 'EMERGENCY' | 'ANNUAL';
    start_date: string;
    end_date: string;
    reason: string;
    employee_id?: number;
  }) => {
    const res = await api.post('/workforce/leaves', payload);
    return res.data;
  },
  reviewLeave: async (leaveId: number, payload: { decision: 'APPROVE' | 'REJECT'; review_notes?: string }) => {
    const res = await api.post(`/workforce/leaves/${leaveId}/review`, payload);
    return res.data;
  },
};

export const fleetApi = {
  listMaintenance: async (vehicleId?: number) => {
    const res = await api.get<any[]>('/fleet/maintenance', {
      params: vehicleId ? { vehicle_id: vehicleId } : undefined,
    });
    return res.data;
  },
  scheduleMaintenance: async (payload: {
    vehicle_id: number;
    maintenance_type: string;
    scheduled_date: string;
    status?: string;
    odometer_km?: number;
    cost_inr?: number;
    vendor_name?: string;
    notes?: string;
  }) => {
    const res = await api.post('/fleet/maintenance', payload);
    return res.data;
  },
  updateMaintenanceStatus: async (recordId: number, status: string, notes?: string) => {
    const res = await api.post(`/fleet/maintenance/${recordId}/status`, { status, notes });
    return res.data;
  },
  listBreakdowns: async () => {
    const res = await api.get<any[]>('/fleet/breakdowns');
    return res.data;
  },
  reportBreakdown: async (payload: {
    vehicle_id: number;
    description: string;
    severity?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
    location_text?: string;
    manifest_id?: number;
  }) => {
    const res = await api.post('/fleet/breakdowns', payload);
    return res.data;
  },
  replaceVehicle: async (breakdownId: number, replacement_vehicle_id: number) => {
    const res = await api.post(`/fleet/breakdowns/${breakdownId}/replace-vehicle`, { replacement_vehicle_id });
    return res.data;
  },
};

export const offlineSyncApi = {
  syncBatch: async (events: any[]) => {
    const res = await api.post('/agent-ops/offline-sync', { events });
    return res.data;
  },
  listHistory: async () => {
    const res = await api.get<any[]>('/agent-ops/offline-sync/history');
    return res.data;
  },
};

export const controlTowerApi = {
  getSummary: async (branchId?: number) => {
    const res = await api.get('/control-tower/summary', { params: branchId ? { branch_id: branchId } : undefined });
    return res.data;
  },
};
