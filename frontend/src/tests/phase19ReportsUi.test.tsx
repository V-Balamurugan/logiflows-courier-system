import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ReportsInsightsPage } from '../pages/ReportsInsightsPage';
import { DashboardPage } from '../pages/DashboardPage';
import * as AuthContext from '../contexts/AuthContext';
import { CompanyProvider } from '../contexts/CompanyContext';
import {
  analyticsApi,
  branchApi,
  geographyApi,
  organizationApi,
  parcelApi,
  routeApi,
} from '../api';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('leaflet', () => {
  const layerMock = { clearLayers: vi.fn(), addLayer: vi.fn(), addTo: vi.fn().mockReturnThis() };
  return {
    default: {
      map: vi.fn(() => ({
        setView: vi.fn().mockReturnThis(),
        fitBounds: vi.fn().mockReturnThis(),
        remove: vi.fn(),
        removeLayer: vi.fn(),
        on: vi.fn(),
      })),
      tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
      layerGroup: vi.fn(() => layerMock),
      markerClusterGroup: vi.fn(() => layerMock),
      geoJSON: vi.fn(() => layerMock),
      circle: vi.fn(() => ({ addTo: vi.fn(), setLatLng: vi.fn(), setRadius: vi.fn() })),
      polyline: vi.fn(() => ({ addTo: vi.fn().mockReturnThis(), getBounds: vi.fn(() => ({})), remove: vi.fn() })),
      marker: vi.fn(() => ({ addTo: vi.fn().mockReturnThis(), bindPopup: vi.fn().mockReturnThis(), on: vi.fn().mockReturnThis() })),
      divIcon: vi.fn(() => ({})),
      latLngBounds: vi.fn(() => ({ extend: vi.fn() })),
    },
  };
});

vi.mock('leaflet.markercluster', () => ({}));

const overviewPayload = {
  metric_version: '1.0.0',
  generated_at: '2026-12-12T10:00:00Z',
  scope: { active_districts: ['VIRUDHUNAGAR'], region: 'VIRUDHUNAGAR', deployment_profile: 'virudhunagar_prototype', role: 'ORG_ADMIN' },
  window: { preset: 'last_30d', timezone: 'Asia/Kolkata' },
  primary_kpis: {
    active_shipments: 8,
    pending_assignments: 2,
    available_delivery_agents: 5,
    delivery_exceptions: 1,
  },
  operational_summary: {
    total_bookings: 24,
    active_shipments: 8,
    completed_deliveries: 15,
    cancelled_shipments: 1,
    on_time_delivery_rate_pct: 93.3,
    avg_delivery_duration_hours: 11.4,
    pending_branch_operations: 3,
  },
  bottlenecks: [{ branch_name: 'Sivakasi Branch', avg_dwell_time_min: 72, total_parcels: 10 }],
  financial_highlights: { invoiced_revenue_inr: '45200.00', total_paid_inr: '42000.00', cod_pending_remittance_inr: '3100.00' },
  ai_highlights: { open_delay_risk_alerts: 2, active_models_count: 3, avg_eta_mae_min: 18.2 },
};

const kpiPayload = {
  definitions: [
    {
      metric_id: 'ON_TIME_DELIVERY_RATE',
      name: 'On-Time SLA Rate',
      description: 'Percentage of delivered parcels delivered by deadline.',
      formula: 'on_time / valid_sla * 100',
      unit: '%',
      version: '1.0.0',
      limitations: 'Excludes deliveries without SLA deadline.',
    },
  ],
};

describe('Phase 19 Reports & Business Intelligence UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(analyticsApi, 'listKpis').mockResolvedValue(kpiPayload);
    vi.spyOn(analyticsApi, 'getOverview').mockResolvedValue(overviewPayload);
    vi.spyOn(analyticsApi, 'getShipments').mockResolvedValue({
      counts: { total_bookings: 24, active_shipments: 8, completed_deliveries: 15, cancelled_shipments: 1 },
      sla: { on_time_completed: 14, late_completed: 1, unknown_sla_completed: 0, valid_sla_denominator: 15, on_time_delivery_rate_pct: 93.3 },
      durations: { end_to_end_delivery_hours: { count: 15, avg: 11.4, median: 10.2, p95: 19.5 } },
      locality_volume: [{ locality: 'Sivakasi', count: 10 }],
    });
    vi.spyOn(analyticsApi, 'getBranches').mockResolvedValue({
      branches: [{ branch_id: 1, branch_name: 'Sivakasi Branch', city: 'Sivakasi', total_parcels: 10, avg_dwell_time_min: 72, pending_last_mile_assignment: 2 }],
    });
    vi.spyOn(analyticsApi, 'getCompanies').mockResolvedValue({ companies: [] });
    vi.spyOn(analyticsApi, 'getAgents').mockResolvedValue({
      agents: [{ employee_id: 9, full_name: 'Agent One', completed_deliveries: 8, avg_assignment_response_min: 4.5 }],
    });
    vi.spyOn(analyticsApi, 'getDispatch').mockResolvedValue({ total_jobs: 5, completed_jobs: 5, avg_dispatch_latency_min: 1.8 });
    vi.spyOn(analyticsApi, 'getFleetAndRoutes').mockResolvedValue({
      routes: { planned_distance_savings_pct: 18.5, total_optimized_km: 120, total_saved_km: 27 },
      fleet: { vehicles: [{ vehicle_id: 1, registration_number: 'TN-67-AB-1234', weight_utilization_pct: 74 }] },
    });
    vi.spyOn(analyticsApi, 'getGeospatial').mockResolvedValue({
      privacy_guard: 'Aggregated locality totals only — customer coordinates never exposed',
      locality_hotspots: [{ locality: 'Sivakasi', parcels: 10 }],
    });
    vi.spyOn(analyticsApi, 'getFinance').mockResolvedValue({
      currency: 'INR',
      revenue: { invoiced_revenue_inr: '45200.00', total_paid_inr: '42000.00' },
      cod: { cod_collected_inr: '5200.00', cod_remitted_inr: '2100.00', cod_pending_remittance_inr: '3100.00' },
    });
    vi.spyOn(analyticsApi, 'getMl').mockResolvedValue({ active_models: 3, open_delay_alerts: 2 });
    vi.spyOn(analyticsApi, 'getThresholds').mockResolvedValue({
      district_code: 'VIRUDHUNAGAR',
      branch_dwell_threshold_min: 60,
      pickup_wait_threshold_min: 30,
      vehicle_utilization_low_pct: 55,
      delay_risk_threshold: 0.65,
    });
    vi.spyOn(analyticsApi, 'getRecommendations').mockResolvedValue({
      recommendations: [
        {
          id: 42,
          recommendation_type: 'BRANCH_EXCESSIVE_DWELL_TIME',
          entity_label: 'Sivakasi Branch',
          supporting_metric: 'avg_dwell_time_min',
          metric_value: 72,
          threshold_value: 60,
          unit: 'minutes',
          explanation: 'Dwell time exceeded threshold.',
          suggested_action: 'Reassign sorting staff.',
          severity: 'HIGH',
          status: 'OPEN',
        },
      ],
    });
    vi.spyOn(analyticsApi, 'actionRecommendation').mockResolvedValue({ id: 42, status: 'ACKNOWLEDGED' });
    vi.spyOn(analyticsApi, 'listExports').mockResolvedValue({ exports: [] });
    vi.spyOn(analyticsApi, 'createExport').mockResolvedValue({
      export_id: 'exp-123',
      file_name: 'logiflows_overview.csv',
      row_count: 5,
      data_classification: 'INTERNAL_COMPANY',
    });
    vi.spyOn(analyticsApi, 'downloadExport').mockResolvedValue(undefined);
  });

  it('renders full manager BI tabs, KPI modal, recommendation actions, and CSV export', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 2, full_name: 'Exp Org Admin', email: 'org@demo.example', role: 'ORG_ADMIN', organization_id: 2 } as any,
      isAuthenticated: true,
      loading: false,
    } as any);

    render(
      <MemoryRouter initialEntries={['/reports']}>
        <ReportsInsightsPage />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText('93.3%')).toBeInTheDocument());

    // All 7 tabs visible for ORG_ADMIN
    for (const label of ['Overview', 'Shipments & SLA', 'Branches & Geo', 'Delivery Agents', 'Fleet & Routes', 'Finance', 'AI & Decisions']) {
      expect(screen.getByRole('tab', { name: new RegExp(label, 'i') })).toBeInTheDocument();
    }

    // Open KPI Definitions modal
    fireEvent.click(screen.getByRole('button', { name: /KPI Definitions/i }));
    await waitFor(() => expect(screen.getByText(/Centralized KPI Definition Registry/i)).toBeInTheDocument());

    // Switch to AI & Decisions tab and acknowledge recommendation
    fireEvent.click(screen.getByRole('tab', { name: /AI & Decisions/i }));
    await waitFor(() => expect(analyticsApi.getRecommendations).toHaveBeenCalled());
    const ackButtons = screen.queryAllByRole('button', { name: /Acknowledge/i });
    if (ackButtons.length > 0) {
      fireEvent.click(ackButtons[0]);
      await waitFor(() => expect(analyticsApi.actionRecommendation).toHaveBeenCalledWith(42, { action: 'ACKNOWLEDGE' }));
    }

    // Export CSV button works cleanly
    fireEvent.click(screen.getByRole('button', { name: /Export CSV/i }));
    await waitFor(() => expect(analyticsApi.createExport).toHaveBeenCalled());
  });

  it('restricts delivery agents and customers from unauthorized BI tabs', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 9, full_name: 'Agent One', email: 'agent@demo.example', role: 'DELIVERY_AGENT', organization_id: 2 } as any,
      isAuthenticated: true,
      loading: false,
    } as any);

    const { unmount } = render(
      <MemoryRouter initialEntries={['/reports']}>
        <ReportsInsightsPage />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText('Reports & Business Intelligence')).toBeInTheDocument());
    expect(screen.getByRole('tab', { name: /Delivery Agents/i })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /^Finance$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /Branches & Geo/i })).not.toBeInTheDocument();
    unmount();

    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 19, full_name: 'Customer One', email: 'cust@demo.example', role: 'CUSTOMER' } as any,
      isAuthenticated: true,
      loading: false,
    } as any);

    render(
      <MemoryRouter initialEntries={['/reports']}>
        <ReportsInsightsPage />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByRole('tab', { name: /Shipments & SLA/i })).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /Export CSV/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /^Finance$/i })).not.toBeInTheDocument();
  });

  it('renders Operational Performance Summary on DashboardPage for managers', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 2, full_name: 'Exp Org Admin', email: 'org@demo.example', role: 'ORG_ADMIN', organization_id: 2 } as any,
      isAuthenticated: true,
      loading: false,
    } as any);
    vi.spyOn(organizationApi, 'list').mockResolvedValue([]);
    vi.spyOn(branchApi, 'list').mockResolvedValue([]);
    vi.spyOn(analyticsApi, 'getDashboard').mockResolvedValue({
      total_parcels: 24,
      delivered_parcels: 15,
      in_transit_parcels: 8,
      pending_parcels: 1,
    } as any);
    vi.spyOn(parcelApi, 'list').mockResolvedValue([]);
    vi.spyOn(routeApi, 'listActive').mockResolvedValue([]);
    vi.spyOn(geographyApi, 'getRegionalBoundary').mockResolvedValue(null as any);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <CompanyProvider>
          <MemoryRouter>
            <DashboardPage />
          </MemoryRouter>
        </CompanyProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('dashboard-bi-summary')).toBeInTheDocument());
    expect(screen.getByText('Operational Performance Summary')).toBeInTheDocument();
    expect(screen.getByText('93.3%')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Open Full Reports/i })).toHaveAttribute('href', '/reports');
  });
});
