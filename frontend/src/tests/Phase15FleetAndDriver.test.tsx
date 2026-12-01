import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { FleetLiveMapPage } from '../pages/FleetLiveMapPage';
import { DriverModePage } from '../pages/DriverModePage';
import * as AuthContext from '../contexts/AuthContext';
import { routeApi, branchApi } from '../api';
import { DeliveryRoute, Branch, User } from '../types';

vi.mock('leaflet', () => {
  const mapMock = {
    setView: vi.fn().mockReturnThis(),
    fitBounds: vi.fn().mockReturnThis(),
    remove: vi.fn(),
    on: vi.fn(),
  };
  const layerGroupMock = {
    clearLayers: vi.fn(),
    addLayer: vi.fn(),
    addTo: vi.fn().mockReturnThis(),
  };
  const polylineMock = {
    addTo: vi.fn().mockReturnThis(),
    setLatLngs: vi.fn(),
    remove: vi.fn(),
  };
  const markerMock = {
    addTo: vi.fn().mockReturnThis(),
    bindPopup: vi.fn().mockReturnThis(),
    on: vi.fn().mockReturnThis(),
  };

  return {
    default: {
      map: vi.fn(() => mapMock),
      tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
      layerGroup: vi.fn(() => layerGroupMock),
      polyline: vi.fn(() => polylineMock),
      marker: vi.fn(() => markerMock),
      divIcon: vi.fn(() => ({})),
      latLngBounds: vi.fn(() => ({ extend: vi.fn() })),
      control: {
        zoom: vi.fn(() => ({ addTo: vi.fn() })),
      },
    },
  };
});

vi.mock('../hooks/useEventStream', () => ({
  useEventStream: () => ({
    status: 'LIVE',
    reconnect: vi.fn(),
  }),
}));

vi.mock('../api', async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return {
    ...actual,
    routeApi: {
      list: vi.fn(),
      getRoutes: vi.fn(),
      getRouteAlerts: vi.fn(),
      resolveRouteAlert: vi.fn(),
      getDriverTrail: vi.fn(),
      startRoute: vi.fn(),
      updateStopStatus: vi.fn(),
      submitPod: vi.fn(),
    },
    branchApi: {
      list: vi.fn(),
      getBranches: vi.fn(),
    },
    geographyApi: {
      getTamilNaduBoundary: vi.fn().mockResolvedValue(null),
      validatePoint: vi.fn().mockResolvedValue({ inside_tamil_nadu: true }),
    },
    pickupApi: {
      getMyAvailability: vi.fn().mockResolvedValue({
        is_online: false,
        is_available: false,
        auto_accept_dedicated: false,
        active_task_count: 0,
        max_concurrent_tasks: 5,
        reliability_score: 0.9,
      }),
      getMyOffers: vi.fn().mockResolvedValue({ offers: [] }),
      setAvailability: vi.fn(),
    },
  };
});

describe('Phase 15: FleetLiveMapPage', () => {
  const mockBranches: Branch[] = [
    {
      id: 1,
      name: 'Mumbai Central Hub',
      code: 'BOM01',
      city: 'Mumbai',
      state: 'Maharashtra',
      pincode: '400001',
      latitude: 18.9696,
      longitude: 72.8193,
      is_active: true,
      created_at: '2026-11-01T00:00:00Z',
    },
  ];

  const mockActiveRoute: DeliveryRoute = {
    id: 99,
    route_code: 'RTE-BOM01-20261130-LIVE',
    organization_id: 1,
    branch_id: 1,
    branch_name: 'Mumbai Central Hub',
    vehicle_id: 10,
    vehicle_number: 'MH-01-AB-1234',
    vehicle_type: 'BIKE',
    vehicle_max_weight_kg: 50,
    driver_id: 5,
    driver_name: 'Vikram Singh',
    status: 'IN_PROGRESS',
    is_active_dispatch: true,
    optimization_objective: 'SHORTEST',
    provider_used: 'local_fallback',
    is_fallback: false,
    return_to_hub: true,
    start_latitude: 18.9696,
    start_longitude: 72.8193,
    total_distance_km: 8.5,
    baseline_distance_km: 11.2,
    distance_saved_km: 2.7,
    distance_saved_pct: 24.1,
    estimated_duration_min: 25.0,
    total_weight_kg: 10.0,
    utilization_pct: 20.0,
    total_stops: 2,
    completed_stops: 1,
    current_latitude: 18.975,
    current_longitude: 72.825,
    last_telemetry_lat: 18.975,
    last_telemetry_lng: 72.825,
    last_telemetry_at: new Date().toISOString(),
    version_id: 2,
    created_at: '2026-11-30T09:00:00Z',
    stops: [
      {
        id: 101,
        route_id: 99,
        sequence_order: 1,
        stop_type: 'DELIVERY',
        status: 'COMPLETED',
        is_active: false,
        location_name: 'Stop 1 Delivered',
        address: 'Colaba, Mumbai',
        latitude: 18.97,
        longitude: 72.82,
        coords_source: 'EXPLICIT',
      },
      {
        id: 102,
        route_id: 99,
        sequence_order: 2,
        stop_type: 'DELIVERY',
        status: 'PENDING',
        is_active: true,
        location_name: 'Stop 2 Pending',
        address: 'Nariman Point, Mumbai',
        latitude: 18.975,
        longitude: 72.825,
        coords_source: 'EXPLICIT',
      },
    ],
  };

  beforeEach(() => {
    vi.clearAllMocks();
    (branchApi.list as any).mockResolvedValue(mockBranches);
    (routeApi.list as any).mockResolvedValue([mockActiveRoute]);
    (routeApi.getRouteAlerts as any).mockResolvedValue([]);
    (routeApi.getDriverTrail as any).mockResolvedValue({
      route_id: 99,
      driver_id: 5,
      driver_name: 'Vikram Singh',
      breadcrumbs: [],
    });
  });

  it('renders fleet live map layout, search input, and filter tabs', async () => {
    render(<FleetLiveMapPage />);

    expect(screen.getByText(/Fleet Live Operations/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Search driver, vehicle, or route/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^All/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^En Route/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Vikram Singh/i)).toBeInTheDocument();
      expect(screen.getByText(/MH-01-AB-1234/i)).toBeInTheDocument();
    });
  });
});

describe('Phase 15: DriverModePage', () => {
  const mockDriverUser: User = {
    id: 5,
    email: 'driver.vikram@logiflows.com',
    full_name: 'Vikram Singh',
    role: 'DELIVERY_AGENT',
    is_active: true,
    organization_id: 1,
    branch_id: 1,
    created_at: '2026-11-01T00:00:00Z',
  };

  const mockAssignedRoute: DeliveryRoute = {
    id: 99,
    route_code: 'RTE-BOM01-20261130-LIVE',
    organization_id: 1,
    branch_id: 1,
    branch_name: 'Mumbai Central Hub',
    vehicle_id: 10,
    vehicle_number: 'MH-01-AB-1234',
    vehicle_type: 'BIKE',
    vehicle_max_weight_kg: 50,
    driver_id: 5,
    driver_name: 'Vikram Singh',
    status: 'DISPATCHED',
    is_active_dispatch: true,
    optimization_objective: 'SHORTEST',
    provider_used: 'local_fallback',
    is_fallback: false,
    return_to_hub: true,
    start_latitude: 18.9696,
    start_longitude: 72.8193,
    total_distance_km: 8.5,
    baseline_distance_km: 11.2,
    distance_saved_km: 2.7,
    distance_saved_pct: 24.1,
    estimated_duration_min: 25.0,
    total_weight_kg: 10.0,
    utilization_pct: 20.0,
    total_stops: 1,
    completed_stops: 0,
    version_id: 1,
    created_at: '2026-11-30T09:00:00Z',
    stops: [
      {
        id: 102,
        route_id: 99,
        sequence_order: 1,
        stop_type: 'DELIVERY',
        status: 'PENDING',
        is_active: true,
        location_name: 'Marine Drive Consignee',
        address: '12 Marine Drive, Mumbai 400020',
        latitude: 18.9438,
        longitude: 72.8232,
        coords_source: 'EXPLICIT',
      },
    ],
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: mockDriverUser,
      token: 'mock-jwt-token',
      loading: false,
      login: vi.fn(),
      logout: vi.fn(),
    });
  });

  it('renders empty state when no active route is assigned to the driver', async () => {
    (routeApi.list as any).mockResolvedValue([]);
    render(<DriverModePage />);

    await waitFor(() => {
      expect(screen.getByText('No Active Assigned Route')).toBeInTheDocument();
    });
  });

  it('renders driver HUD with route code, vehicle info, and Start Route button when route is dispatched', async () => {
    (routeApi.list as any).mockResolvedValue([mockAssignedRoute]);
    render(<DriverModePage />);

    await waitFor(() => {
      expect(screen.getByText('RTE-BOM01-20261130-LIVE')).toBeInTheDocument();
      expect(screen.getAllByText(/MH-01-AB-1234/).length).toBeGreaterThan(0);
      expect(screen.getByRole('button', { name: /Start Route/i })).toBeInTheDocument();
    });
  });
});
