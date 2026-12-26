import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ControlTowerPage } from '../pages/ControlTowerPage';
import { WarehouseOperationsPage } from '../pages/WarehouseOperationsPage';
import { ReturnsAndNdrPage } from '../pages/ReturnsAndNdrPage';
import { SupportCenterPage } from '../pages/SupportCenterPage';
import { WorkforceFleetSlaPage } from '../pages/WorkforceFleetSlaPage';
import { BulkBookingPage } from '../pages/BulkBookingPage';
import * as AuthContext from '../contexts/AuthContext';
import { CompanyProvider } from '../contexts/CompanyContext';
import {
  branchApi,
  bulkBookingApi,
  controlTowerApi,
  fleetApi,
  ndrApi,
  organizationApi,
  returnsApi,
  slaApi,
  supportApi,
  vehicleApi,
  warehouseApi,
  workforceApi,
} from '../api';

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CompanyProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </CompanyProvider>
    </QueryClientProvider>,
  );
}

describe('Phase 20 Complete Frontend Modules', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(organizationApi, 'listAuthorized').mockResolvedValue([]);
    vi.spyOn(branchApi, 'list').mockResolvedValue([
      { id: 1, branch_code: 'EXP-SVK-BR01', branch_name: 'Sivakasi Branch', city: 'Sivakasi' } as any,
    ]);
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 10, full_name: 'Mgr Sivakasi', email: 'bm@demo.example', role: 'BRANCH_MANAGER', organization_id: 2 },
      token: 'tok',
      loading: false,
      authMode: 'jwt',
      hasRole: () => true,
    } as any);
  });

  it('renders ControlTowerPage metrics and direct workspace links', async () => {
    vi.spyOn(controlTowerApi, 'getSummary').mockResolvedValue({
      shipments: { total: 150, pending_pickups: 18, in_transit: 14, failed_deliveries: 6 },
      operations: {
        hub_inventory_active: 12,
        open_returns: 4,
        open_sla_breaches: 2,
        pending_cod_inr: 4250,
        available_agents: 8,
        online_agents: 10,
        available_vehicles: 11,
        maintenance_vehicles: 1,
        active_manifests: 3,
        failed_background_jobs: 0,
      },
    });
    wrap(<ControlTowerPage />);
    await waitFor(() => expect(screen.getByText('Logistics Control Tower')).toBeInTheDocument());
    expect(screen.getByText('150')).toBeInTheDocument();
    expect(screen.getByText('₹4250')).toBeInTheDocument();
  });

  it('renders WarehouseOperationsPage ageing buckets, storage bins, and physical reconciliation', async () => {
    vi.spyOn(warehouseApi, 'getDashboard').mockResolvedValue({
      summary: {
        total_in_facility: 14,
        incoming_parcels: 4,
        pending_sorting: 5,
        ready_for_dispatch: 3,
        ready_for_last_mile: 2,
        delayed_parcels: 1,
        damaged_parcels: 1,
        return_parcels: 2,
        missing_parcels: 0,
        storage_utilization_pct: 23.3,
      },
      ageing_buckets: { under_12h: 8, '12h_to_24h': 4, '24h_to_48h': 2, over_48h: 0 },
      storage_locations: [
        { id: 1, location_code: 'SORT-R1-B01', zone_code: 'SORT', rack_code: 'R1', bin_code: 'B01', capacity_parcels: 60 },
      ],
    });
    vi.spyOn(warehouseApi, 'listReconciliations').mockResolvedValue([]);
    vi.spyOn(warehouseApi, 'reconcile').mockResolvedValue({
      id: 9,
      status: 'COMPLETED',
      scanned_count: 1,
      expected_count: 1,
    });

    wrap(<WarehouseOperationsPage />);
    await waitFor(() => expect(screen.getByText('SORT-R1-B01')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Run Physical Reconciliation/i }));
    await waitFor(() => expect(warehouseApi.reconcile).toHaveBeenCalled());
  });

  it('renders ReturnsAndNdrPage with NDR queue, reschedules, and returns tabs', async () => {
    vi.spyOn(ndrApi, 'getQueue').mockResolvedValue({
      items: [
        {
          parcel_id: 91,
          tracking_number: 'LF-VNR-2026-01025',
          delivery_status: 'DELIVERY_FAILED',
          receiver_name: 'Selvi',
          receiver_city: 'Sattur',
          attempt_count: 1,
          max_attempts: 3,
          rto_recommended: false,
          latest_failure_reason: 'RECEIVER_UNAVAILABLE',
        },
      ],
    });
    vi.spyOn(ndrApi, 'listReschedules').mockResolvedValue([]);
    vi.spyOn(returnsApi, 'list').mockResolvedValue([]);

    wrap(<ReturnsAndNdrPage />);
    await waitFor(() => expect(screen.getByText('LF-VNR-2026-01025')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Returns & Reverse Logistics/i }));
    expect(screen.getByText('Initiate Return / Reverse Pickup')).toBeInTheDocument();
  });

  it('renders SupportCenterPage ticket creation, thread view, and feedback', async () => {
    vi.spyOn(supportApi, 'listTickets').mockResolvedValue([
      {
        id: 1,
        ticket_code: 'TKT-20261220-AA11BB',
        subject: 'Delay in Sattur linehaul',
        category: 'DELAYED_DELIVERY',
        priority: 'HIGH',
        status: 'OPEN',
      },
    ]);
    vi.spyOn(supportApi, 'getTicket').mockResolvedValue({
      ticket_code: 'TKT-20261220-AA11BB',
      status: 'OPEN',
      messages: [{ id: 1, message_body: 'Customer waiting', is_internal_note: false, created_at: '2026-12-20' }],
    });
    vi.spyOn(supportApi, 'listFeedback').mockResolvedValue([]);

    wrap(<SupportCenterPage />);
    await waitFor(() => expect(screen.getByText('TKT-20261220-AA11BB')).toBeInTheDocument());
    fireEvent.click(screen.getByText('TKT-20261220-AA11BB'));
    await waitFor(() => expect(screen.getByText('Customer waiting')).toBeInTheDocument());
  });

  it('renders WorkforceFleetSlaPage tabs for leaves, maintenance, and SLA metrics', async () => {
    vi.spyOn(workforceApi, 'listShifts').mockResolvedValue([]);
    vi.spyOn(workforceApi, 'listLeaves').mockResolvedValue([
      { id: 1, employee_id: 5, leave_type: 'CASUAL', start_date: '2026-12-22', end_date: '2026-12-23', reason: 'Family', status: 'PENDING' },
    ]);
    vi.spyOn(fleetApi, 'listMaintenance').mockResolvedValue([]);
    vi.spyOn(fleetApi, 'listBreakdowns').mockResolvedValue([]);
    vi.spyOn(vehicleApi, 'list').mockResolvedValue([]);
    vi.spyOn(slaApi, 'getPerformance').mockResolvedValue({
      total_shipments: 150,
      on_time_delivery_rate_pct: 94.5,
      avg_delivery_duration_hours: 11.2,
      failed_delivery_rate_pct: 4.0,
      open_sla_violations: 1,
    });
    vi.spyOn(slaApi, 'listViolations').mockResolvedValue([]);

    wrap(<WorkforceFleetSlaPage />);
    await waitFor(() => expect(screen.getByText(/Emp #5 · CASUAL/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /SLA Monitoring/i }));
    await waitFor(() => expect(screen.getByText('94.5%')).toBeInTheDocument());
  });

  it('renders BulkBookingPage templates and import history cleanly', async () => {
    vi.spyOn(bulkBookingApi, 'listJobs').mockResolvedValue([
      { job_code: 'BULK-20261220-01', file_name: 'vnr_orders.xlsx', status: 'COMPLETED', total_rows: 10, created_count: 10 },
    ]);
    wrap(<BulkBookingPage />);
    await waitFor(() => expect(screen.getByText('BULK-20261220-01')).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /Excel \(\.xlsx\) Template/i })).toBeInTheDocument();
  });
});
