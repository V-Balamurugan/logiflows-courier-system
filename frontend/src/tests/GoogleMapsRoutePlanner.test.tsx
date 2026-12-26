import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { RoutePlannerPage } from '../pages/RoutePlannerPage';
import { geographyApi, locationApi, routeApi, tnCompaniesApi, vehicleApi } from '../api';

vi.mock('../api', () => ({
  geographyApi: {
    getRegionalBoundary: vi.fn(),
    getTamilNaduBoundary: vi.fn(),
  },
  locationApi: {
    listLocalities: vi.fn(),
    geocode: vi.fn(),
    reverseGeocode: vi.fn(),
  },
  routeApi: {
    getGoogleDirections: vi.fn(),
  },
  tnCompaniesApi: {
    list: vi.fn(),
    getByCin: vi.fn(),
    findNearest: vi.fn(),
    optimizeRoute: vi.fn(),
  },
  vehicleApi: {
    list: vi.fn(),
  },
}));

vi.mock('../contexts/CompanyContext', () => ({
  useCompany: () => ({
    contextVersion: 1,
    activeCompany: { id: 1, name: 'LogiFlows Virudhunagar Express' },
  }),
}));

vi.mock('../components/DispatcherPickupQueueCard', () => ({
  DispatcherPickupQueueCard: () => <div data-testid="dispatcher-queue-mock" />,
}));

vi.mock('../components/TamilNaduMap', () => ({
  TamilNaduMap: (props: any) => (
    <div data-testid="tn-map-mock">
      <span>alts:{props.alternatives?.length || 0}</span>
      <span>stops:{props.stopPins?.length || 0}</span>
    </div>
  ),
}));

describe('Google Maps RoutePlannerPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(geographyApi.getRegionalBoundary).mockResolvedValue({ features: [] });
    vi.mocked(vehicleApi.list).mockResolvedValue([]);
    vi.mocked(tnCompaniesApi.list).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 6, total_pages: 1 });
    vi.mocked(locationApi.listLocalities).mockResolvedValue({
      district: 'VIRUDHUNAGAR',
      count: 3,
      localities: [
        { name: 'Virudhunagar', lat: 9.568, lng: 77.9624, postcode: '626001' },
        { name: 'Sivakasi', lat: 9.4533, lng: 77.798, postcode: '626123' },
        { name: 'Sattur', lat: 9.3547, lng: 77.9178, postcode: '626203' },
      ],
    });
    vi.mocked(routeApi.getGoogleDirections).mockResolvedValue({
      ordered_stops: [
        { sequence: 1, original_index: 0, role: 'ORIGIN', label: 'Virudhunagar', latitude: 9.568, longitude: 77.9624, distance_from_prev_km: 0, duration_from_prev_min: 0, cumulative_eta_min: 0 },
        { sequence: 2, original_index: 1, role: 'DESTINATION', label: 'Sivakasi', latitude: 9.4533, longitude: 77.798, distance_from_prev_km: 22.4, duration_from_prev_min: 31.0, cumulative_eta_min: 31.0 },
      ],
      comparison: {
        original_stop_order: [0, 1],
        optimized_stop_order: [0, 1],
        reordered: false,
        original_distance_km: 22.4,
        optimized_distance_km: 22.4,
        distance_saved_km: 0,
        original_duration_min: 31.0,
        optimized_duration_min: 31.0,
        time_saved_min: 0,
        fuel_saved_liters: 0,
        cost_saved_inr: 0,
        matrix_source: 'LOCAL_ROAD_ESTIMATE',
        optimization_runtime_ms: 4.2,
      },
      alternatives_count: 2,
      selected_alternative_id: 'alt-1',
      provider_used: 'VIRUDHUNAGAR_CORRIDOR_GRAPH',
      fallback_used: false,
      fallback_reason: null,
      traffic_available: false,
      traffic_mode: 'STATIC_POSTED_SPEEDS',
      boundary_policy_enforced: true,
      allowed_districts: ['VIRUDHUNAGAR'],
      boundary_violation_detected: false,
      boundary_note: null,
      alternatives: [
        {
          route_index: 0,
          alternative_id: 'alt-1',
          label: 'Fastest Corridor',
          is_selected: true,
          is_fastest: true,
          is_shortest: true,
          delta_badge: 'Best route',
          stroke_color: '#2563EB',
          distance_km: 22.4,
          duration_min: 31.0,
          estimated_fuel_liters: 1.4,
          estimated_fuel_cost_inr: 144,
          road_names: ['NH 44', 'Sivakasi Main Rd'],
          steps: [
            { instruction: 'Depart origin onto NH 44', maneuver_type: 'depart', road_name: 'NH 44', distance_m: 12000, duration_s: 960, location: [9.568, 77.9624] },
            { instruction: 'Arrive at destination', maneuver_type: 'arrive', road_name: 'Sivakasi', distance_m: 0, duration_s: 0, location: [9.4533, 77.798] },
          ],
          geometry: [[9.568, 77.9624], [9.4533, 77.798]],
          live_traffic_aware: false,
        },
        {
          route_index: 1,
          alternative_id: 'alt-2',
          label: 'Alternate via Sattur',
          is_selected: false,
          delta_badge: '+6 min',
          stroke_color: '#64748B',
          distance_km: 26.8,
          duration_min: 37.0,
          estimated_fuel_liters: 1.7,
          estimated_fuel_cost_inr: 175,
          road_names: ['Sattur Bypass'],
          steps: [],
          geometry: [[9.568, 77.9624], [9.3547, 77.9178], [9.4533, 77.798]],
          live_traffic_aware: false,
        },
      ],
    });
  });

  it('picks localities, swaps endpoints, computes routes, and displays alternatives + turn-by-turn steps', async () => {
    render(
      <MemoryRouter>
        <RoutePlannerPage />
      </MemoryRouter>,
    );

    const originInput = screen.getByLabelText(/Search origin/i);
    fireEvent.change(originInput, { target: { value: 'Virudhu' } });
    await waitFor(() => expect(screen.getByText('Virudhunagar')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Virudhunagar'));

    const destInput = screen.getByLabelText(/Search destination/i);
    fireEvent.change(destInput, { target: { value: 'Siva' } });
    await waitFor(() => expect(screen.getByText('Sivakasi')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Sivakasi'));

    fireEvent.click(screen.getByRole('button', { name: /Optimize Route/i }));

    await waitFor(() => expect(routeApi.getGoogleDirections).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByTestId('planner-route-comparison')).toBeInTheDocument());

    expect(screen.getByText('Fastest Corridor')).toBeInTheDocument();
    expect(screen.getByText('Alternate via Sattur')).toBeInTheDocument();
    expect(screen.getByText(/Turn-by-Turn Directions \(2 steps\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Depart origin onto NH 44/i)).toBeInTheDocument();
  });
});
