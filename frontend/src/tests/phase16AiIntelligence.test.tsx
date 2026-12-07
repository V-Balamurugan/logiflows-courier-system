import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { RiskBadge } from '../components/RiskBadge';
import { AIIntelligencePage } from '../pages/AIIntelligencePage';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, full_name: 'Super Admin', email: 'superadmin@logiflows.com', role: 'SUPER_ADMIN', organization_id: 1 },
  }),
}));

vi.mock('../contexts/CompanyContext', () => ({
  useCompany: () => ({
    selectedOrganizationId: null,
    contextVersion: 1,
  }),
}));

vi.mock('../api', () => ({
  mlApi: {
    getStatus: vi.fn().mockResolvedValue({
      ml_enabled: true,
      training_enabled: true,
      synthetic_training_allowed: true,
      manual_workflow_mode: true,
      feature_schema_version: '1.0.0',
      active_models: { END_TO_END_ETA: null, DELAY_CLASSIFICATION: null },
      dataset_inventory: {
        real_delivered_shipments: 12,
        demo_delivered_shipments: 40,
        tn_company_directory_records: 2238,
        provenance_note: 'Real operational shipments kept distinct from TN demo records.',
      },
      risk_thresholds: { medium: 0.3, high: 0.6, critical: 0.8 },
    }),
    getAnalytics: vi.fn().mockResolvedValue({
      active_shipments_count: 8,
      predicted_active_count: 8,
      prediction_coverage_pct: 100,
      high_risk_count: 1,
      critical_risk_count: 1,
      predicted_delayed_count: 2,
      avg_eta_error_minutes: 14.5,
      risk_distribution: { LOW: 5, MEDIUM: 1, HIGH: 1, CRITICAL: 1, NO_SLA: 0 },
      branch_bottlenecks: [{ branch_id: 2, branch_name: 'Madurai Central', city: 'Madurai', pending_backlog_count: 6 }],
    }),
    getMonitoring: vi.fn().mockResolvedValue({
      current: { prediction_count: 25, fallback_rate_pct: 100, avg_latency_ms: 4.2, p95_latency_ms: 9.1, drift_detected: false },
      snapshots: [],
    }),
    listModels: vi.fn().mockResolvedValue({ total: 0, models: [] }),
    listTrainingRuns: vi.fn().mockResolvedValue({ total: 0, training_runs: [] }),
    listDelayRisks: vi.fn().mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 15,
      risk_items: [
        {
          parcel_id: 101,
          tracking_number: 'LF-2026-MDUCBE99',
          delivery_status: 'IN_TRANSIT',
          shipment_stage: 'LINEHAUL_ETA',
          service_type: 'EXPRESS',
          sender_city: 'Madurai',
          receiver_city: 'Coimbatore',
          origin_branch_name: 'Madurai Central',
          predicted_delivery_at: '2026-12-08T12:00:00Z',
          predicted_duration_minutes: 185,
          delay_probability: 0.84,
          risk_level: 'CRITICAL',
          prediction_source: 'DETERMINISTIC_BASELINE',
          explanation_factors: [],
          recommended_action: 'Monitor linehaul schedule.',
        },
      ],
      recent_alerts: [],
    }),
  },
}));

describe('Phase 16 AI Intelligence UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders RiskBadge with accessible text labels rather than color alone', () => {
    render(
      <div>
        <RiskBadge level="CRITICAL" probability={0.87} />
        <RiskBadge level="NO_SLA" />
      </div>,
    );
    expect(screen.getByText(/CRITICAL RISK \(87%\)/i)).toBeTruthy();
    expect(screen.getByText(/NO PROMISED SLA/i)).toBeTruthy();
  });

  it('loads AI Intelligence dashboard with risk table, baseline indicator, and KPI summary', async () => {
    render(
      <MemoryRouter>
        <AIIntelligencePage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/AI Delay Prediction & Intelligent ETA/i)).toBeTruthy();
      expect(screen.getByText('LF-2026-MDUCBE99')).toBeTruthy();
      expect(screen.getByText(/CRITICAL RISK \(84%\)/i)).toBeTruthy();
      expect(screen.getByText(/14\.5 min/)).toBeTruthy();
    });
  });
});
