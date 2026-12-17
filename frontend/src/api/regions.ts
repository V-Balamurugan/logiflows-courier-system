import api from './client';

export const regionsApi = {
  getActive: async (): Promise<any> => {
    const res = await api.get('/regions/active');
    return res.data;
  },
  checkServiceability: async (params: {
    lat?: number;
    lng?: number;
    city?: string;
    pincode?: string;
    district?: string;
  }): Promise<any> => {
    const res = await api.get('/regions/check-serviceability', { params });
    return res.data;
  },
  getOverview: async (): Promise<any> => {
    const res = await api.get('/regions/overview');
    return res.data;
  },
  activateDistrict: async (districtCode: string): Promise<any> => {
    const res = await api.post(`/regions/districts/${districtCode}/activate`);
    return res.data;
  },
  deactivateDistrict: async (districtCode: string, mode: 'strict' | 'drain' = 'strict'): Promise<any> => {
    const res = await api.post(`/regions/districts/${districtCode}/deactivate`, { mode });
    return res.data;
  },
  updatePolicy: async (payload: {
    allow_inter_district_shipments?: boolean;
    enforcement_enabled?: boolean;
    deployment_profile?: string;
  }): Promise<any> => {
    const res = await api.patch('/regions/policy', payload);
    return res.data;
  },
};
