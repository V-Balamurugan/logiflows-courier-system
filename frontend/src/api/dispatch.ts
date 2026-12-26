/** Pickup dispatch and GPFD proximity-based intelligent assignment API clients. */
import api from './client';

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
