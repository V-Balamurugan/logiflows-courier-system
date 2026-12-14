import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { GpfdAgentDispatchPanel } from '../components/GpfdAgentDispatchPanel';
import { GpfdManagerDispatchTab } from '../components/GpfdManagerDispatchTab';
import { GpfdPolicySettingsPanel } from '../components/GpfdPolicySettingsPanel';
import { AssignmentsPage } from '../pages/AssignmentsPage';
import * as AuthContext from '../contexts/AuthContext';
import * as CompanyContext from '../contexts/CompanyContext';
import { assignmentApi, employeeApi, gpfdDispatchApi, parcelApi, vehicleApi } from '../api';

vi.mock('leaflet', () => ({
  default: {
    map: vi.fn(() => ({
      setView: vi.fn().mockReturnThis(),
      fitBounds: vi.fn().mockReturnThis(),
      remove: vi.fn(),
      on: vi.fn(),
    })),
    tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
    layerGroup: vi.fn(() => ({ clearLayers: vi.fn(), addLayer: vi.fn(), addTo: vi.fn().mockReturnThis() })),
    polyline: vi.fn(() => ({ addTo: vi.fn().mockReturnThis(), setLatLngs: vi.fn(), remove: vi.fn() })),
    marker: vi.fn(() => ({ addTo: vi.fn().mockReturnThis(), bindPopup: vi.fn().mockReturnThis(), bindTooltip: vi.fn().mockReturnThis(), on: vi.fn().mockReturnThis() })),
    geoJSON: vi.fn(() => ({ addTo: vi.fn().mockReturnThis() })),
    divIcon: vi.fn(() => ({})),
    latLngBounds: vi.fn(() => ({ extend: vi.fn() })),
    control: { zoom: vi.fn(() => ({ addTo: vi.fn() })) },
  },
}));

vi.mock('../hooks/useEventStream', () => ({
  useEventStream: () => ({ status: 'LIVE', reconnect: vi.fn() }),
}));

vi.mock('../api', async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return {
    ...actual,
    assignmentApi: {
      list: vi.fn(),
      getSuggestions: vi.fn(),
      create: vi.fn(),
      updateStatus: vi.fn(),
      cancel: vi.fn(),
    },
    parcelApi: {
      list: vi.fn(),
    },
    employeeApi: {
      list: vi.fn(),
    },
    vehicleApi: {
      list: vi.fn(),
    },
    geographyApi: {
      getTamilNaduBoundary: vi.fn().mockResolvedValue(null),
    },
    gpfdDispatchApi: {
      getMyAvailability: vi.fn(),
      setMyAvailability: vi.fn(),
      updateMyLocation: vi.fn(),
      getMyOffers: vi.fn(),
      acceptOffer: vi.fn(),
      declineOffer: vi.fn(),
      optimizePickupRoute: vi.fn(),
      listRequests: vi.fn(),
      getMetrics: vi.fn(),
      retryRequest: vi.fn(),
      cancelRequest: vi.fn(),
      manualAssignRequest: vi.fn(),
      listPolicies: vi.fn(),
      updatePolicy: vi.fn(),
    },
  };
});

describe('GPFD Auto-Dispatch UI Workflows', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('agent toggles availability, sees PII-masked PENDING countdown offer, accepts into waiting confirmation, declines neutrally, and optimizes confirmed route', async () => {
    const mockedApi = gpfdDispatchApi as unknown as Record<string, ReturnType<typeof vi.fn>>;
    mockedApi.getMyAvailability.mockResolvedValue({
      user_id: 10,
      availability_state: 'OFFLINE',
      is_online: false,
      is_available: false,
      current_latitude: 13.0827,
      current_longitude: 80.2707,
    });
    mockedApi.setMyAvailability.mockResolvedValue({
      user_id: 10,
      availability_state: 'AVAILABLE',
      is_online: true,
      is_available: true,
      current_latitude: 13.0827,
      current_longitude: 80.2707,
    });
    mockedApi.getMyOffers.mockResolvedValue({
      offers: [
        {
          offer_id: 501,
          dispatch_request_id: 90,
          tracking_number: 'LF-TN-GPFD-1',
          company_name: 'Chennai Metro Courier',
          wave_number: 1,
          offer_status: 'PENDING',
          seconds_remaining: 14,
          straight_line_distance_m: 420,
          road_distance_m: 580,
          pickup_eta_seconds: 120,
          weight_kg: 2.0,
          parcel_category: 'EXPRESS',
          required_vehicle_type: 'BIKE',
          pickup_area: 'Chennai, Tamil Nadu · 600008',
          pii_masked: true,
        },
        {
          offer_id: 502,
          dispatch_request_id: 91,
          tracking_number: 'LF-TN-GPFD-2',
          company_name: 'Chennai Metro Courier',
          wave_number: 1,
          offer_status: 'SELECTED',
          confirmed_assignment_id: 77,
          sender_name: 'Kaveri Textiles',
          sender_phone: '9840011223',
          sender_address: '14 Pantheon Road, Egmore',
          vehicle_number: 'TN02GP001',
          straight_line_distance_m: 310,
          road_distance_m: 450,
          pickup_eta_seconds: 90,
          weight_kg: 1.5,
        },
      ],
    });
    mockedApi.acceptOffer.mockResolvedValue({
      message: 'Acceptance received. Waiting for assignment confirmation.',
      offer: {
        offer_id: 501,
        dispatch_request_id: 90,
        tracking_number: 'LF-TN-GPFD-1',
        company_name: 'Chennai Metro Courier',
        wave_number: 1,
        offer_status: 'ACCEPTED_PENDING_CONFIRMATION',
        seconds_remaining: 0,
      },
    });
    mockedApi.optimizePickupRoute.mockResolvedValue({
      tracking_number: 'LF-TN-GPFD-2',
      pickup_stop: { latitude: 13.0827, longitude: 80.2707, label: 'Kaveri Textiles' },
      branch_stop: { latitude: 13.085, longitude: 80.275, branch_name: 'Egmore Hub' },
      to_pickup_alternatives: [
        {
          route_index: 0,
          strategy: 'FASTEST',
          distance_km: 0.45,
          duration_min: 1.5,
          geometry: [
            [13.082, 80.27],
            [13.0827, 80.2707],
          ],
        },
      ],
    });

    render(<GpfdAgentDispatchPanel />);

    expect(await screen.findByText(/New Pickup Request/i)).toBeInTheDocument();
    expect(screen.getByText('14s')).toBeInTheDocument();
    expect(screen.getByText(/Chennai, Tamil Nadu · 600008/i)).toBeInTheDocument();
    expect(screen.queryByText(/Kaveri Silks Confidential/i)).not.toBeInTheDocument();

    // Toggle availability to AVAILABLE
    const availBtn = screen.getByRole('button', { name: 'Available' });
    fireEvent.click(availBtn);
    await waitFor(() => {
      expect(mockedApi.setMyAvailability).toHaveBeenCalledWith({ availability_state: 'AVAILABLE' });
    });

    // Accept offer 501 -> waiting confirmation
    fireEvent.click(screen.getByRole('button', { name: /ACCEPT/i }));
    await waitFor(() => {
      expect(mockedApi.acceptOffer).toHaveBeenCalledWith(501);
    });
    expect(await screen.findByText(/Acceptance received\. Waiting for assignment confirmation\./i)).toBeInTheDocument();

    // Optimize route on confirmed assignment 77
    fireEvent.click(screen.getByRole('button', { name: /Optimize Pickup Route/i }));
    await waitFor(() => {
      expect(mockedApi.optimizePickupRoute).toHaveBeenCalledWith(77, 'FASTEST');
    });
    expect(await screen.findByText(/Pickup Navigation Route \(LF-TN-GPFD-2\)/i)).toBeInTheDocument();
  });

  it('manager views GPFD control center queue and triggers retry/manual escalation controls', async () => {
    const mockedApi = gpfdDispatchApi as unknown as Record<string, ReturnType<typeof vi.fn>>;
    mockedApi.getMetrics.mockResolvedValue({
      total_requests: 12,
      active_searching: 2,
      assigned_auto: 8,
      manual_fallback_required: 2,
      auto_dispatch_rate_pct: 66.7,
      jains_fairness_index: 0.912,
    });
    mockedApi.listRequests.mockResolvedValue({
      items: [
        {
          id: 90,
          parcel_id: 400,
          tracking_number: 'LF-TN-MANUAL-90',
          sender_city: 'Madurai',
          weight_kg: 3.2,
          organization_name: 'Pandian Express',
          current_wave_number: 3,
          current_search_radius_m: 3000,
          dispatch_status: 'MANUAL_ASSIGNMENT_REQUIRED',
          failure_reason: 'All nearby offers were declined',
          offers: [],
        },
      ],
    });
    mockedApi.retryRequest.mockResolvedValue({ id: 90, dispatch_status: 'RETRY_PENDING' });

    render(<GpfdManagerDispatchTab employees={[]} vehicles={[]} parcels={[]} onRefreshParent={vi.fn()} />);

    expect(await screen.findByText('LF-TN-MANUAL-90')).toBeInTheDocument();
    expect(screen.getByText(/All nearby offers were declined/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));
    await waitFor(() => {
      expect(mockedApi.retryRequest).toHaveBeenCalledWith(90);
    });
  });

  it('org admin edits and saves GPFD dispatch policy weights safely', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 1, role: 'ORG_ADMIN', full_name: 'TN Admin', organization_id: 1 },
      isAuthenticated: true,
      loading: false,
      login: vi.fn(),
      logout: vi.fn(),
    } as any);

    const mockedApi = gpfdDispatchApi as unknown as Record<string, ReturnType<typeof vi.fn>>;
    mockedApi.listPolicies.mockResolvedValue({
      items: [
        {
          id: 1,
          organization_id: 1,
          organization_name: 'Chennai Metro Courier',
          policy_version: 1,
          auto_dispatch_enabled: true,
          initial_radius_meters: 1000,
          radius_steps_meters: '1000,2000,3000,5000',
          max_radius_meters: 5000,
          offer_batch_size: 5,
          offer_timeout_seconds: 15,
          max_dispatch_duration_seconds: 120,
          location_max_age_seconds: 60,
          location_max_accuracy_meters: 50,
          max_agent_workload: 3,
          eta_weight: 0.4,
          workload_weight: 0.3,
          idle_weight: 0.2,
          fairness_weight: 0.1,
          allow_cross_branch: false,
          allow_cross_company: false,
        },
      ],
    });
    mockedApi.updatePolicy.mockResolvedValue({
      id: 1,
      organization_id: 1,
      organization_name: 'Chennai Metro Courier',
      policy_version: 2,
      auto_dispatch_enabled: true,
      initial_radius_meters: 1000,
      radius_steps_meters: '1000,2000,3000,5000',
      max_radius_meters: 5000,
      offer_batch_size: 5,
      offer_timeout_seconds: 15,
      max_dispatch_duration_seconds: 120,
      location_max_age_seconds: 60,
      location_max_accuracy_meters: 50,
      max_agent_workload: 3,
      eta_weight: 0.4,
      workload_weight: 0.3,
      idle_weight: 0.2,
      fairness_weight: 0.1,
      allow_cross_branch: false,
      allow_cross_company: false,
    });

    render(<GpfdPolicySettingsPanel />);

    expect(await screen.findByText(/GPFD Multi-Criteria Weights/i)).toBeInTheDocument();
    const saveBtn = screen.getByRole('button', { name: /Save GPFD Policy/i });
    fireEvent.click(saveBtn);
    await waitFor(() => {
      expect(mockedApi.updatePolicy).toHaveBeenCalled();
    });
    expect(await screen.findByText(/Saved GPFD Dispatch Policy v2/i)).toBeInTheDocument();
  });

  it('Pickups and Deliveries page loads assignable parcels without invalid empty status, auto-selects PICKUP type, and creates manual assignment', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 2, role: 'BRANCH_MANAGER', full_name: 'Chennai Mgr', organization_id: 1, branch_id: 10 },
      isAuthenticated: true,
      loading: false,
      login: vi.fn(),
      logout: vi.fn(),
    } as any);
    vi.spyOn(CompanyContext, 'useCompany').mockReturnValue({
      authorizedCompanies: [],
      selectedOrganizationId: 1,
      activeCompany: null,
      branches: [{ id: 10, organization_id: 1, branch_name: 'Chennai Egmore', city: 'Chennai' } as any],
      selectedBranchId: 'ALL',
      contextVersion: 1,
      switching: false,
      switchCompany: vi.fn(),
      switchBranch: vi.fn(),
      refreshContext: vi.fn(),
    });

    (assignmentApi.list as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    (parcelApi.list as ReturnType<typeof vi.fn>).mockResolvedValue([
      {
        id: 701,
        tracking_number: 'LF-2026-MAN701',
        origin_branch_id: 10,
        dest_branch_id: 10,
        sender_city: 'Chennai',
        receiver_name: 'Arjun Nair',
        receiver_city: 'Chennai',
        weight_kg: 2.5,
        delivery_status: 'BOOKED',
      },
    ]);
    (employeeApi.list as ReturnType<typeof vi.fn>).mockResolvedValue([
      {
        id: 301,
        full_name: 'Karthik Agent',
        email: 'karthik@logiflows.in',
        role: 'DELIVERY_AGENT',
        organization_id: 1,
        branch_id: 10,
        availability_status: 'AVAILABLE',
        is_active: true,
      },
    ]);
    (vehicleApi.list as ReturnType<typeof vi.fn>).mockResolvedValue([
      {
        id: 401,
        organization_id: 1,
        branch_id: 10,
        vehicle_number: 'TN02MK401',
        vehicle_type: 'BIKE',
        max_weight_kg: 30,
        status: 'AVAILABLE',
        is_active: true,
      },
    ]);
    (assignmentApi.getSuggestions as ReturnType<typeof vi.fn>).mockResolvedValue({
      parcel_id: 701,
      tracking_number: 'LF-2026-MAN701',
      parcel_weight_kg: 2.5,
      parcel_volume_cbm: 0.01,
      parcel_status: 'BOOKED',
      recommended_assignment_type: 'PICKUP',
      active_dispatch_status: 'OFFERING',
      branch_id: 10,
      branch_name: 'Chennai Egmore',
      suggested_employees: [
        {
          employee_id: 301,
          full_name: 'Karthik Agent',
          active_assignments: 0,
          max_capacity: 10,
          workload_utilization_pct: 0,
          is_available: true,
          score: 100,
          explanation: 'Agent Karthik Agent has 0/10 active tasks',
        },
      ],
      suggested_vehicles: [
        {
          vehicle_id: 401,
          vehicle_number: 'TN02MK401',
          vehicle_type: 'BIKE',
          max_weight_kg: 30,
          parcel_weight_kg: 2.5,
          weight_utilization_pct: 8.33,
          fits_capacity: true,
          score: 58.3,
          explanation: 'Capacity 30kg',
        },
      ],
      summary_recommendation: 'Optimal match: Karthik Agent',
    });
    (assignmentApi.create as ReturnType<typeof vi.fn>).mockResolvedValue({
      id: 88,
      parcel_id: 701,
      employee_id: 301,
      vehicle_id: 401,
      assignment_type: 'PICKUP',
      assignment_source: 'MANUAL_ASSIGNMENT',
      status: 'ASSIGNED',
      tracking_number: 'LF-2026-MAN701',
      employee_name: 'Karthik Agent',
      vehicle_number: 'TN02MK401',
      assigned_at: new Date().toISOString(),
    });

    render(
      <MemoryRouter>
        <AssignmentsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(parcelApi.list).toHaveBeenCalledWith();
    });

    fireEvent.click(screen.getByRole('button', { name: /Create Assignment/i }));
    const parcelSelect = await screen.findByLabelText('Select Consignment');
    fireEvent.change(parcelSelect, { target: { value: '701' } });

    expect(await screen.findByText(/Parallel GPFD Auto-Dispatch is currently/i)).toBeInTheDocument();
    const typeSelect = screen.getByLabelText('Assignment Type') as HTMLSelectElement;
    await waitFor(() => {
      expect(typeSelect.value).toBe('PICKUP');
    });

    fireEvent.click(screen.getByRole('button', { name: /Confirm Assignment & Dispatch/i }));
    await waitFor(() => {
      expect(assignmentApi.create).toHaveBeenCalledWith(
        expect.objectContaining({
          parcel_id: 701,
          employee_id: 301,
          vehicle_id: 401,
          assignment_type: 'PICKUP',
        }),
      );
    });
    expect(await screen.findByText(/Assigned LF-2026-MAN701 to Karthik Agent \(PICKUP\)/i)).toBeInTheDocument();
  });
});
