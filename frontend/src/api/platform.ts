/** Notifications, system reliability, ML predictions, and billing/finance API clients. */
import api from './client';
import type {
  MLShipmentPrediction,
  MLStatusResponse,
  MLModelRegistryItem,
  MLTrainingRun,
  MLDelayRiskItem,
} from '../types';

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
