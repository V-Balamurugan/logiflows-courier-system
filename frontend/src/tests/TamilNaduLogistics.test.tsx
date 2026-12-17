import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { TamilNaduLogisticsPage } from '../pages/TamilNaduLogisticsPage';
import * as AuthContext from '../contexts/AuthContext';
import { geographyApi, routeApi, tnCompaniesApi } from '../api';
import { LogisticsCompany, TamilNaduStatsResponse } from '../types';

vi.mock('leaflet', () => {
  const mapMock = {
    setView: vi.fn().mockReturnThis(),
    fitBounds: vi.fn().mockReturnThis(),
    zoomIn: vi.fn(),
    zoomOut: vi.fn(),
    getZoom: vi.fn(() => 9),
    remove: vi.fn(),
    removeLayer: vi.fn(),
    on: vi.fn(),
  };
  const layerMock = {
    clearLayers: vi.fn(),
    addLayer: vi.fn(),
    addLayers: vi.fn(),
    addTo: vi.fn().mockReturnThis(),
  };
  const polylineMock = {
    addTo: vi.fn().mockReturnThis(),
    getBounds: vi.fn(() => ({})),
    on: vi.fn(),
    remove: vi.fn(),
  };
  const markerMock = {
    addTo: vi.fn().mockReturnThis(),
    bindPopup: vi.fn().mockReturnThis(),
    bindTooltip: vi.fn().mockReturnThis(),
    setIcon: vi.fn().mockReturnThis(),
    setLatLng: vi.fn().mockReturnThis(),
    on: vi.fn().mockReturnThis(),
  };

  return {
    default: {
      map: vi.fn(() => mapMock),
      tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
      layerGroup: vi.fn(() => layerMock),
      markerClusterGroup: vi.fn(() => layerMock),
      geoJSON: vi.fn(() => layerMock),
      circle: vi.fn(() => ({ addTo: vi.fn(), setLatLng: vi.fn(), setRadius: vi.fn() })),
      polyline: vi.fn(() => polylineMock),
      marker: vi.fn(() => markerMock),
      divIcon: vi.fn(() => ({})),
      latLngBounds: vi.fn(() => ({ extend: vi.fn() })),
    },
  };
});

vi.mock('leaflet.markercluster', () => ({}));

vi.mock('../api', () => ({
  geographyApi: {
    getTamilNaduBoundary: vi.fn(),
  },
  routeApi: {
    listActive: vi.fn(),
    listHistory: vi.fn(),
    getHistory: vi.fn(),
    sendTelemetry: vi.fn(),
  },
  tnCompaniesApi: {
    getStats: vi.fn(),
    list: vi.fn(),
    getMapPoints: vi.fn(),
    findNearest: vi.fn(),
    optimizeRoute: vi.fn(),
    simulateDispatch: vi.fn(),
    verifyLocation: vi.fn(),
  },
}));

const sampleChennai: LogisticsCompany = {
  id: 1,
  cin: 'U63030TN2021PLC140653',
  company_name: '1RIDE INDUSTRIAL AND LOGISTICS LIMITED',
  service_category: 'Logistics',
  cin_activity_code: '63030',
  registration_date: '2021-01-09',
  registered_address: 'No-6B, Ganapathipuram, Chennai, Tamil Nadu, 600044-India',
  pincode: '600044',
  is_valid_pincode: true,
  state: 'Tamil Nadu',
  district: 'Chennai',
  status: 'Active',
  roc: 'ROC Chennai',
  authorized_capital_inr: 1000000,
  paidup_capital_inr: 10000,
  data_source: 'uploaded_company_master',
  classification_method: 'name_keyword_candidate',
  location_verification: 'not_geocoded',
  demo_city: 'Chennai',
  latitude: 13.0827,
  longitude: 80.2707,
  effective_latitude: 13.0827,
  effective_longitude: 80.2707,
  verification_status: 'APPROXIMATE',
  gps_accuracy: 'regional_demo_only',
  gps_is_synthetic: true,
  gps_method: 'registered_address_region_demo_center',
  is_demo: true,
  is_fallback_location: false,
  gps_label: 'Demo GPS Location',
};

const sampleMadurai: LogisticsCompany = {
  ...sampleChennai,
  id: 2,
  cin: 'U63090TN2018PTC123456',
  company_name: 'MADURAI EXPRESS FREIGHT PRIVATE LIMITED',
  service_category: 'Freight',
  registered_address: '14 Anna Nagar, Madurai, Tamil Nadu, 625020-India',
  pincode: '625020',
  demo_city: 'Madurai',
  district: 'Madurai',
  latitude: 9.9252,
  longitude: 78.1198,
  effective_latitude: 9.9252,
  effective_longitude: 78.1198,
};

const sampleStats: TamilNaduStatsResponse = {
  total_companies: 2238,
  active_companies: 2238,
  demo_gps_count: 2238,
  verified_gps_count: 0,
  approximate_count: 2216,
  unverified_count: 22,
  failed_verification_count: 0,
  invalid_pincode_count: 22,
  fallback_location_count: 22,
  address_matched_count: 2216,
  unique_coordinate_hubs: 29,
  cities_count: 29,
  bounds: {
    min_lat: 8.0,
    max_lat: 13.65,
    min_lng: 76.15,
    max_lng: 80.45,
    center_lat: 11.1271,
    center_lng: 78.6569,
  },
  cities: [
    { city: 'Chennai', count: 1461, fallback_count: 22, verified_count: 0 },
    { city: 'Madurai', count: 27, fallback_count: 0, verified_count: 0 },
  ],
  categories: [
    { category: 'Logistics', count: 1250 },
    { category: 'Freight', count: 314 },
  ],
};

describe('TamilNaduLogisticsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 1,
        email: 'admin@logiflows.in',
        full_name: 'Super Admin',
        role: 'SUPER_ADMIN',
        is_active: true,
        created_at: '2026-01-01T00:00:00Z',
      },
      isAuthenticated: true,
      loading: false,
      login: vi.fn(),
      logout: vi.fn(),
    } as any);
    vi.mocked(geographyApi.getTamilNaduBoundary).mockResolvedValue({
      type: 'FeatureCollection',
      features: [],
    });
    vi.mocked(routeApi.listActive).mockResolvedValue([]);
    vi.mocked(routeApi.listHistory).mockResolvedValue([
      {
        id: 77,
        route_code: 'TN-HIST-77',
        organization_id: 1,
        branch_id: 1,
        status: 'COMPLETED',
        optimization_objective: 'FASTEST',
        provider_used: 'osrm',
        is_fallback: false,
        return_to_hub: true,
        total_distance_km: 450,
        baseline_distance_km: 510,
        distance_saved_km: 60,
        estimated_duration_min: 480,
        total_weight_kg: 120,
        total_stops: 3,
        completed_stops: 3,
        stops: [],
        created_at: '2026-11-30T10:00:00Z',
      },
    ]);
    vi.mocked(tnCompaniesApi.getStats).mockResolvedValue(sampleStats);
    vi.mocked(tnCompaniesApi.list).mockResolvedValue({
      items: [sampleChennai, sampleMadurai],
      total: 2,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    vi.mocked(tnCompaniesApi.getMapPoints).mockResolvedValue([sampleChennai, sampleMadurai]);
  });

  it('renders dynamic DB stats, Demo GPS Location labels, and 3 workspace mode tabs', async () => {
    render(<TamilNaduLogisticsPage />);

    await waitFor(() => {
      expect(screen.getByTestId('kpi-total-companies')).toHaveTextContent('2,238');
    });
    expect(screen.getByTestId('kpi-cities-count')).toHaveTextContent('29 Cities');
    expect(screen.getByTestId('kpi-demo-gps')).toHaveTextContent('2,238 Demo GPS');
    expect(screen.getByTestId('kpi-fallback-count')).toHaveTextContent('22 Unmatched');
    expect(screen.getAllByText('Demo GPS Location').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole('tab', { name: /Route Planner/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Live Tracking & Navigation/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Route History/i })).toBeInTheDocument();
  });

  it('selects source & destination companies, optimizes route, runs live simulation, and switches to History tab', async () => {
    const mockRoute = {
      source_company: sampleChennai,
      destination_company: sampleMadurai,
      ordered_stops: [
        { sequence: 1, role: 'SOURCE', company: sampleChennai },
        { sequence: 2, role: 'DESTINATION', company: sampleMadurai },
      ],
      distance_km: 462.5,
      estimated_travel_time_min: 520.0,
      cost_breakdown: {
        vehicle_type: 'VAN' as const,
        base_dispatch_inr: 250,
        distance_charge_inr: 11100,
        per_km_rate_inr: 24,
        estimated_toll_inr: 647.5,
        fuel_surcharge_inr: 908,
        total_cost_inr: 12905.5,
        currency: 'INR',
      },
      provider_used: 'osrm',
      distance_basis: 'PROVIDER_ROAD',
      fallback_used: false,
      fallback_reason: null,
      uses_fallback_locations: false,
      is_demo_coordinates: true,
      geometry: [
        [13.0827, 80.2707],
        [9.9252, 78.1198],
      ],
      geometry_is_straight_line_estimate: false,
      steps: [
        {
          instruction: 'Depart onto Anna Salai',
          maneuver_type: 'depart',
          road_name: 'Anna Salai',
          distance_m: 1200,
          duration_s: 120,
        },
      ],
      alternatives: [
        {
          route_index: 0,
          distance_m: 462500,
          duration_s: 31200,
          geometry: [
            [13.0827, 80.2707],
            [9.9252, 78.1198],
          ],
          road_names: ['NH45', 'NH38'],
          steps: [],
          label: 'Route 1: via NH45',
        },
      ],
      warnings: ['Endpoints use approximate Demo GPS Location coordinates.'],
    };

    vi.mocked(tnCompaniesApi.optimizeRoute).mockResolvedValue(mockRoute);
    vi.mocked(tnCompaniesApi.simulateDispatch).mockResolvedValue({
      simulation_id: 'TNSIM-12345678',
      is_simulation: true,
      telemetry_source: 'SIMULATED_ROUTE_PLAYBACK',
      position_disclaimer: 'Simulated vehicle allocation and trajectory playback only.',
      allocated_vehicle: {
        vehicle_id: 10,
        vehicle_number: 'TN-01-SIM-99',
        vehicle_type: 'VAN',
        model: 'Tata Ace Gold',
        max_weight_kg: 750,
        capacity_utilization_pct: 20,
        allocation_source: 'FLEET_CANDIDATE_SIMULATION',
        is_simulated_allocation: true,
      },
      route: mockRoute,
      checkpoints: [
        {
          step_index: 1,
          progress_pct: 0,
          latitude: 13.0827,
          longitude: 80.2707,
          status: 'SIMULATED_ALLOCATION',
          location_label: 'Allocated at Chennai',
          distance_covered_km: 0,
          eta_remaining_min: 520,
          is_live_gps: false,
        },
        {
          step_index: 2,
          progress_pct: 100,
          latitude: 9.9252,
          longitude: 78.1198,
          status: 'SIMULATED_ARRIVAL',
          location_label: 'Reached Madurai',
          distance_covered_km: 462.5,
          eta_remaining_min: 0,
          is_live_gps: false,
        },
      ],
    });

    render(<TamilNaduLogisticsPage />);
    await waitFor(() => {
      expect(screen.getByText('1RIDE INDUSTRIAL AND LOGISTICS LIMITED')).toBeInTheDocument();
    });

    const sourceBtns = screen.getAllByRole('button', { name: /^Source$/i });
    const destBtns = screen.getAllByRole('button', { name: /^Dest$/i });
    fireEvent.click(sourceBtns[0]);
    fireEvent.click(destBtns[1]);

    fireEvent.click(screen.getByRole('button', { name: /Optimize Road Route/i }));
    await waitFor(() => {
      expect(screen.getByTestId('route-summary-panel')).toHaveTextContent('462.5 km');
    });
    expect(screen.getByTestId('route-summary-panel')).toHaveTextContent('Route 1: via NH45');

    fireEvent.click(screen.getByRole('button', { name: /Simulate Dispatch/i }));
    await waitFor(() => {
      expect(screen.getByTestId('simulation-tracking-panel')).toHaveTextContent('TN-01-SIM-99');
    });
    expect(screen.getByText(/DEMO MODE \(SIMULATED\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Route History/i }));
    await waitFor(() => {
      expect(screen.getByTestId('route-history-panel')).toHaveTextContent('TN-HIST-77');
    });
  }, 15000);
});
