/** Phase 20 IELOE Hub Network, Inventory, FFD Consolidation Batches, Pickup OTP & Reverse Logistics API client. */
import api from './client';

export const orchestrationApi = {
  getControlSummary: async (organizationId?: number) => {
    const res = await api.get('/orchestration/control-summary', {
      params: organizationId ? { organization_id: organizationId } : undefined,
    });
    return res.data;
  },
  listHubConnections: async (organizationId?: number) => {
    const res = await api.get('/orchestration/hubs/connections', {
      params: organizationId ? { organization_id: organizationId } : undefined,
    });
    return res.data;
  },
  queryHubPaths: async (
    originHubId: number,
    destHubId: number,
    k = 3,
    objective: 'EARLIEST_ARRIVAL' | 'LOWEST_COST' | 'SHORTEST_DISTANCE' = 'EARLIEST_ARRIVAL',
  ) => {
    const res = await api.get('/orchestration/hubs/paths', {
      params: { origin_hub_id: originHubId, dest_hub_id: destHubId, k, objective },
    });
    return res.data;
  },
  seedVirudhunagarNetwork: async (organizationId?: number) => {
    const res = await api.post('/orchestration/hubs/seed-virudhunagar-network', null, {
      params: organizationId ? { organization_id: organizationId } : undefined,
    });
    return res.data;
  },
  getHubInventory: async (hubId: number) => {
    const res = await api.get(`/orchestration/hubs/${hubId}/inventory`);
    return res.data;
  },
  receiveAtHub: async (payload: {
    tracking_or_id: string;
    hub_id: number;
    scan_qr?: string;
    measured_weight_kg?: number;
    condition_notes?: string;
  }) => {
    const res = await api.post('/orchestration/hubs/receive', payload);
    return res.data;
  },
  sortAtHub: async (payload: { tracking_or_id: string; hub_id: number }) => {
    const res = await api.post('/orchestration/hubs/sort', payload);
    return res.data;
  },
  listBatches: async (params?: { hub_id?: number; status?: string; organization_id?: number }) => {
    const res = await api.get('/orchestration/batches', { params });
    return res.data;
  },
  packBatchesFfd: async (payload: {
    hub_id: number;
    next_hub_id?: number;
    max_weight_kg?: number;
    max_volume_cbm?: number;
  }) => {
    const res = await api.post('/orchestration/batches/pack-ffd', payload);
    return res.data;
  },
  splitBatch: async (batchId: number, parcelIds: number[], reason: string) => {
    const res = await api.post(`/orchestration/batches/${batchId}/split`, {
      parcel_ids: parcelIds,
      reason,
    });
    return res.data;
  },
  mergeBatches: async (targetBatchId: number, sourceBatchId: number, reason: string) => {
    const res = await api.post(`/orchestration/batches/${targetBatchId}/merge`, {
      source_batch_id: sourceBatchId,
      reason,
    });
    return res.data;
  },
  allocateVehicleToBatch: async (
    batchId: number,
    payload: { vehicle_id?: number; driver_id?: number; manual_override_reason?: string } = {},
  ) => {
    const res = await api.post(`/orchestration/batches/${batchId}/allocate-vehicle`, payload);
    return res.data;
  },
  scanLoadBatch: async (batchId: number, qrPayload: string) => {
    const res = await api.post(`/orchestration/batches/${batchId}/scan-load`, { qr_payload: qrPayload });
    return res.data;
  },
  dispatchBatch: async (
    batchId: number,
    payload: { stop_hub_ids?: number[]; require_load_scan?: boolean } = {},
  ) => {
    const res = await api.post(`/orchestration/batches/${batchId}/dispatch`, payload);
    return res.data;
  },
  unloadBatchAtHub: async (
    batchId: number,
    payload: { hub_id: number; tracking_numbers?: string[]; measured_weights?: Record<string, number> },
  ) => {
    const res = await api.post(`/orchestration/batches/${batchId}/unload`, payload);
    return res.data;
  },
  issuePickupOtp: async (trackingOrId: string) => {
    const res = await api.post(`/orchestration/parcels/${encodeURIComponent(trackingOrId)}/pickup-otp/issue`);
    return res.data;
  },
  verifyPickupOtp: async (
    trackingOrId: string,
    payload: { otp_code: string; verified_weight_kg?: number; condition_notes?: string },
  ) => {
    const res = await api.post(`/orchestration/parcels/${encodeURIComponent(trackingOrId)}/pickup-otp/verify`, payload);
    return res.data;
  },
  replanJourney: async (
    trackingOrId: string,
    payload: { reason: string; objective?: 'EARLIEST_ARRIVAL' | 'LOWEST_COST' | 'SHORTEST_DISTANCE' },
  ) => {
    const res = await api.post(`/orchestration/parcels/${encodeURIComponent(trackingOrId)}/replan-journey`, payload);
    return res.data;
  },
  dispatchLastMileZone: async (hubId: number, zoneKey?: string) => {
    const res = await api.post(`/orchestration/hubs/${hubId}/dispatch-last-mile`, null, {
      params: zoneKey ? { zone_key: zoneKey } : undefined,
    });
    return res.data;
  },
  recordDeliveryFailureOrRto: async (
    trackingOrId: string,
    payload: { reason: string; latitude?: number; longitude?: number; force_rto?: boolean },
  ) => {
    const res = await api.post(
      `/orchestration/parcels/${encodeURIComponent(trackingOrId)}/delivery-failure-rto`,
      payload,
    );
    return res.data;
  },
  completeReturnToSender: async (trackingOrId: string, notes?: string) => {
    const res = await api.post(`/orchestration/parcels/${encodeURIComponent(trackingOrId)}/complete-return`, null, {
      params: notes ? { notes } : undefined,
    });
    return res.data;
  },
};
