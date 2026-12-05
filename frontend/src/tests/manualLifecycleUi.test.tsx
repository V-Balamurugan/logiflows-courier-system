import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AssignmentsPage } from '../pages/AssignmentsPage';
import { ParcelDetailPage } from '../pages/ParcelDetailPage';
import { LinehaulPage } from '../pages/LinehaulPage';
import * as AuthContext from '../contexts/AuthContext';
import * as CompanyContext from '../contexts/CompanyContext';
import { parcelApi, assignmentApi, linehaulApi, lifecycleApi } from '../api';

vi.mock('../components/LeafletMap', () => ({
  LeafletMap: () => <div data-testid="mock-leaflet-map">Map</div>,
}));

vi.mock('../components/ShipmentJourneyCard', () => ({
  ShipmentJourneyCard: () => <div data-testid="mock-journey-card">Journey</div>,
}));

vi.mock('../api', () => ({
  gpfdDispatchApi: {
    getParcelDispatchStatus: vi.fn().mockRejectedValue(new Error('No dispatch')),
    getParcelPickupStatus: vi.fn().mockResolvedValue(null),
    getParcelCandidates: vi.fn().mockResolvedValue({ candidates: [] }),
  },
  geographyApi: {
    getTamilNaduBoundary: vi.fn().mockResolvedValue(null),
  },
  trackingApi: {
    getJourney: vi.fn().mockResolvedValue(null),
  },
  parcelApi: {
    list: vi.fn().mockResolvedValue([
      {
        id: 101,
        tracking_number: 'LF-2026-MAN001',
        company_name: 'Madurai Swift Express',
        origin_branch_id: 1,
        dest_branch_id: 2,
        origin_branch_name: 'Madurai West Hub',
        origin_branch_code: 'MDU-01',
        dest_branch_name: 'Chennai Guindy Hub',
        dest_branch_code: 'CHE-01',
        sender_name: 'Arun Customer',
        sender_phone: '9840111222',
        sender_address: '44 West Masi St',
        sender_city: 'Madurai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '625001',
        receiver_name: 'Lakshmi',
        receiver_phone: '9840998877',
        receiver_address: '18 Guindy',
        receiver_city: 'Chennai',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '600032',
        weight_kg: 3.5,
        delivery_status: 'BOOKED',
        review_status: 'PENDING_REVIEW',
        shipment_plan_confirmed: false,
        payment_status: 'PAID',
        total_charge: 180,
        created_at: new Date().toISOString(),
        tracking_events: [],
      },
    ]),
    get: vi.fn().mockResolvedValue({
      id: 101,
      tracking_number: 'LF-2026-MAN001',
      company_name: 'Madurai Swift Express',
      origin_branch_id: 1,
      dest_branch_id: 2,
      origin_branch_name: 'Madurai West Hub',
      origin_branch_code: 'MDU-01',
      dest_branch_name: 'Chennai Guindy Hub',
      dest_branch_code: 'CHE-01',
      sender_name: 'Arun Customer',
      sender_phone: '9840111222',
      sender_address: '44 West Masi St',
      sender_city: 'Madurai',
      sender_state: 'Tamil Nadu',
      sender_pincode: '625001',
      receiver_name: 'Lakshmi',
      receiver_phone: '9840998877',
      receiver_address: '18 Guindy',
      receiver_city: 'Chennai',
      receiver_state: 'Tamil Nadu',
      receiver_pincode: '600032',
      weight_kg: 3.5,
      delivery_status: 'BOOKED',
      review_status: 'PENDING_REVIEW',
      shipment_plan_confirmed: false,
      payment_status: 'PAID',
      total_charge: 180,
      created_at: new Date().toISOString(),
      tracking_events: [],
    }),
    getBranchRecommendations: vi.fn().mockResolvedValue({
      recommended_origin_branches: [
        { id: 1, branch_code: 'MDU-01', branch_name: 'Madurai West Hub', city: 'Madurai' },
      ],
      recommended_dest_branches: [
        { id: 2, branch_code: 'CHE-01', branch_name: 'Chennai Guindy Hub', city: 'Chennai' },
      ],
      available_hubs: [],
    }),
    review: vi.fn().mockResolvedValue({
      id: 101,
      tracking_number: 'LF-2026-MAN001',
      delivery_status: 'BOOKED',
      review_status: 'APPROVED',
      shipment_plan_confirmed: true,
      origin_branch_id: 1,
      dest_branch_id: 2,
      company_name: 'Madurai Swift Express',
      origin_branch_name: 'Madurai West Hub',
      dest_branch_name: 'Chennai Guindy Hub',
      tracking_events: [],
    }),
    getQrCode: vi.fn().mockResolvedValue('data:image/png;base64,AAA'),
    downloadReceiptPdf: vi.fn(),
  },
  assignmentApi: {
    list: vi.fn().mockResolvedValue([
      {
        id: 88,
        parcel_id: 101,
        employee_id: 301,
        vehicle_id: 401,
        assignment_type: 'PICKUP',
        assignment_source: 'MANUAL_ASSIGNMENT',
        status: 'ASSIGNED',
        tracking_number: 'LF-2026-MAN001',
        parcel_status: 'PICKUP_SCHEDULED',
        company_name: 'Madurai Swift Express',
        branch_name: 'Madurai West Hub',
        employee_name: 'Karthik Agent',
        employee_code: 'EMP-AG-301',
        assigned_by_name: 'Suresh Origin Manager',
        vehicle_number: 'TN59AB3010',
        assigned_at: new Date().toISOString(),
        created_at: new Date().toISOString(),
      },
    ]),
    listEligibleAgents: vi.fn().mockResolvedValue({
      count: 1,
      agents: [
        {
          employee_id: 301,
          full_name: 'Karthik Agent',
          employee_code: 'EMP-AG-301',
          display_label: 'Karthik Agent (EMP-AG-301)',
          organization_id: 1,
          company_name: 'Madurai Swift Express',
          branch_id: 1,
          branch_name: 'Madurai West Hub',
          city: 'Madurai',
          availability_status: 'AVAILABLE',
          active_workload: 0,
        },
      ],
    }),
    getSuggestions: vi.fn().mockResolvedValue({
      parcel_id: 101,
      branch_name: 'Madurai West Hub',
      parcel_weight_kg: 3.5,
      summary_recommendation: 'Manual dispatch candidate ready',
      recommended_assignment_type: 'PICKUP',
      suggested_employees: [],
      suggested_vehicles: [],
    }),
  },
  employeeApi: {
    list: vi.fn().mockResolvedValue([]),
  },
  vehicleApi: {
    list: vi.fn().mockResolvedValue([
      {
        id: 401,
        vehicle_number: 'TN59AB3010',
        vehicle_type: 'VAN',
        max_weight_kg: 500,
        status: 'AVAILABLE',
        is_active: true,
        organization_id: 1,
      },
    ]),
  },
  branchApi: {
    list: vi.fn().mockResolvedValue([
      { id: 1, branch_code: 'MDU-01', branch_name: 'Madurai West Hub', organization_id: 1 },
      { id: 2, branch_code: 'CHE-01', branch_name: 'Chennai Guindy Hub', organization_id: 1 },
    ]),
  },
  routeApi: {
    getParcelRoute: vi.fn().mockResolvedValue(null),
  },
  linehaulApi: {
    listManifests: vi.fn().mockResolvedValue([
      {
        id: 501,
        organization_id: 1,
        company_name: 'Madurai Swift Express',
        manifest_number: 'LM-2026-501',
        origin_branch_id: 1,
        dest_branch_id: 2,
        origin_branch_name: 'Madurai West Hub',
        dest_branch_name: 'Chennai Guindy Hub',
        vehicle_id: 401,
        vehicle_number: 'TN59AB3010',
        driver_id: 301,
        driver_name: 'Karthik Agent',
        driver_employee_code: 'EMP-AG-301',
        allocated_by_name: 'Suresh Origin Manager',
        status: 'DRAFT',
        expected_parcel_count: 1,
        received_parcel_count: 0,
        total_weight_kg: 3.5,
        created_at: new Date().toISOString(),
        items: [
          {
            id: 901,
            parcel_id: 101,
            tracking_number: 'LF-2026-MAN001',
            weight_kg: 3.5,
            status: 'MANIFESTED',
            is_active: true,
            loaded_verified: false,
          },
        ],
        bags: [],
        discrepancies: [],
      },
    ]),
    listBags: vi.fn().mockResolvedValue([]),
    listDiscrepancies: vi.fn().mockResolvedValue([]),
    acceptManifest: vi.fn().mockResolvedValue({ id: 501 }),
  },
  lifecycleApi: {
    getWorkflowMode: vi.fn().mockResolvedValue({
      logistics_workflow_mode: 'manual',
      is_manual_mode: true,
    }),
    getOperationsCenter: vi.fn().mockResolvedValue({
      counts: {
        pending_review: 1,
        awaiting_pickup_assignment: 1,
        pickup_declined: 0,
        awaiting_origin_receiving: 0,
        awaiting_sorting: 0,
        awaiting_vehicle_allocation: 0,
        awaiting_loading: 0,
        in_transit_manifests: 0,
        awaiting_dest_receiving: 0,
        awaiting_last_mile_assignment: 0,
        awaiting_receiver_confirmation: 0,
        open_exceptions: 0,
      },
      queues: {},
    }),
    listExceptions: vi.fn().mockResolvedValue({ exceptions: [] }),
    verifyManifestItemLoad: vi.fn().mockResolvedValue({
      tracking_number: 'LF-2026-MAN001',
      verified_count: 1,
      total_expected: 1,
    }),
  },
}));

describe('Manual-First Courier Lifecycle UI Components', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(CompanyContext, 'useCompany').mockReturnValue({
      activeCompany: null,
      authorizedCompanies: [],
      selectedOrganizationId: 1,
      setSelectedOrganizationId: vi.fn(),
      branches: [
        { id: 1, branch_code: 'MDU-01', branch_name: 'Madurai West Hub', organization_id: 1 } as any,
        { id: 2, branch_code: 'CHE-01', branch_name: 'Chennai Guindy Hub', organization_id: 1 } as any,
      ],
      selectedBranchId: null,
      setSelectedBranchId: vi.fn(),
      refreshContext: vi.fn(),
      contextVersion: 0,
      isPlatformWide: true,
    });
  });

  it('displays real company, branch, employee ID, and Operations Center queues on AssignmentsPage', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 10, role: 'BRANCH_MANAGER', full_name: 'Suresh Origin Manager', organization_id: 1 } as any,
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
    });

    render(
      <MemoryRouter>
        <AssignmentsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/MANUAL WORKFLOW MODE \(DEFAULT\)/i)).toBeInTheDocument();
    expect(await screen.findByText(/Manual Operations Center/i)).toBeInTheDocument();
    expect(await screen.findByText(/Karthik Agent \(EMP-AG-301\)/i)).toBeInTheDocument();
    expect(await screen.findByText(/Assigned by: Suresh Origin Manager/i)).toBeInTheDocument();
  });

  it('opens Booking Review & Branch Plan modal cleanly on ParcelDetailPage and submits approval', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 10, role: 'BRANCH_MANAGER', full_name: 'Suresh Origin Manager', organization_id: 1 } as any,
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
    });

    render(
      <MemoryRouter initialEntries={['/parcels/LF-2026-MAN001']}>
        <Routes>
          <Route path="/parcels/:trackingNumber" element={<ParcelDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    const reviewBtn = await screen.findByRole('button', { name: /Review Booking & Plan/i });
    fireEvent.click(reviewBtn);

    expect(await screen.findByText(/Manual Booking Review & Branch Plan/i)).toBeInTheDocument();
    const confirmBtn = screen.getByRole('button', { name: /Approve Booking & Plan/i });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(parcelApi.review).toHaveBeenCalledWith(
        'LF-2026-MAN001',
        expect.objectContaining({
          action: 'APPROVE',
          confirm_shipment_plan: true,
        }),
      );
    });
  });

  it('renders itemized QR loading modal and company/driver identity on LinehaulPage', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 10, role: 'BRANCH_MANAGER', full_name: 'Suresh Origin Manager', organization_id: 1 } as any,
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
    });

    render(
      <MemoryRouter>
        <LinehaulPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('LM-2026-501')).toBeInTheDocument();
    expect(await screen.findByText(/Karthik Agent \(EMP-AG-301\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Verify Item QR \(0\/1\)/i }));
    const verifyLoadBtn = await screen.findByRole('button', { name: /Verify Load QR/i });
    fireEvent.click(verifyLoadBtn);

    await waitFor(() => {
      expect(lifecycleApi.verifyManifestItemLoad).toHaveBeenCalledWith(501, 'LF-2026-MAN001');
    });
  });

  it('allows assigned driver to accept a manifest from LinehaulPage', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 301, role: 'DELIVERY_AGENT', full_name: 'Karthik Agent', organization_id: 1 } as any,
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
    });

    render(
      <MemoryRouter>
        <LinehaulPage />
      </MemoryRouter>,
    );

    const acceptRunBtn = await screen.findByRole('button', { name: /Accept Run/i });
    fireEvent.click(acceptRunBtn);
    await waitFor(() => {
      expect(linehaulApi.acceptManifest).toHaveBeenCalledWith(501);
    });
  });
});
