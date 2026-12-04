import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Sidebar } from '../components/Sidebar';
import { DashboardPage } from '../pages/DashboardPage';
import { ParcelsPage } from '../pages/ParcelsPage';
import { VehiclesPage } from '../pages/VehiclesPage';
import { LogisticsCompaniesPage } from '../pages/LogisticsCompaniesPage';
import { RouteHistoryPage } from '../pages/RouteHistoryPage';
import { RoutePlannerPage } from '../pages/RoutePlannerPage';
import { LiveTrackingPage } from '../pages/LiveTrackingPage';
import { BranchHubsPage } from '../pages/BranchHubsPage';
import { EmployeesPage } from '../pages/EmployeesPage';
import { ShipmentLifecycle } from '../components/ShipmentLifecycle';
import { Navbar } from '../components/Navbar';
import { CompanyProvider } from '../contexts/CompanyContext';
import * as AuthContext from '../contexts/AuthContext';
import {
  analyticsApi,
  branchApi,
  employeeApi,
  geographyApi,
  organizationApi,
  parcelApi,
  routeApi,
  tnCompaniesApi,
  vehicleApi,
} from '../api';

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
  notificationsApi: {
    list: vi.fn().mockResolvedValue({ unread_count: 0, notifications: [] }),
    markRead: vi.fn(),
    markAllRead: vi.fn(),
  },
  organizationApi: {
    listAuthorized: vi.fn(),
  },
  analyticsApi: { getDashboard: vi.fn() },
  parcelApi: {
    list: vi.fn(),
    downloadLabel: vi.fn(),
    cancel: vi.fn(),
  },
  vehicleApi: {
    list: vi.fn(),
    create: vi.fn(),
    setMaintenance: vi.fn(),
    assignDriver: vi.fn(),
  },
  branchApi: {
    list: vi.fn(),
    listHubs: vi.fn(),
    getDetails: vi.fn(),
    assignHub: vi.fn(),
    suggestHubs: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    deactivate: vi.fn(),
  },
  employeeApi: {
    list: vi.fn(),
    getDashboard: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    deactivate: vi.fn(),
  },
  geographyApi: { getTamilNaduBoundary: vi.fn() },
  routeApi: {
    listActive: vi.fn(),
    listHistory: vi.fn(),
    getHistory: vi.fn(),
    sendTelemetry: vi.fn(),
    reroute: vi.fn(),
    getEta: vi.fn(),
    complete: vi.fn(),
  },
  tnCompaniesApi: {
    getStats: vi.fn(),
    list: vi.fn(),
    getMapPoints: vi.fn(),
    optimizeRoute: vi.fn(),
    simulateDispatch: vi.fn(),
    verifyLocation: vi.fn(),
    findNearest: vi.fn(),
  },
  ecosystemApi: {
    listNotifications: vi.fn().mockResolvedValue({ notifications: [] }),
    updateOnboardingStatus: vi.fn(),
  },
  centralizedApi: {
    getFilterOptions: vi.fn().mockResolvedValue({ companies: [], districts: [], cities: [], branches: [], hubs: [] }),
    listCompanies: vi.fn().mockRejectedValue(new Error('use legacy mock')),
    listBranches: vi.fn().mockRejectedValue(new Error('use legacy mock')),
    listHubs: vi.fn().mockRejectedValue(new Error('use legacy mock')),
    listEmployees: vi.fn().mockRejectedValue(new Error('use legacy mock')),
    listVehicles: vi.fn().mockRejectedValue(new Error('use legacy mock')),
    listShipments: vi.fn().mockRejectedValue(new Error('use legacy mock')),
  },
}));

const sampleParcels = [
  {
    id: 1,
    tracking_number: 'LF-2026-CHN001',
    origin_branch_id: 1,
    dest_branch_id: 2,
    sender_name: 'Kaveri Logistics',
    sender_phone: '9840011223',
    sender_address: 'Guindy',
    sender_city: 'Chennai',
    sender_state: 'Tamil Nadu',
    sender_pincode: '600032',
    receiver_name: 'Meenakshi Traders',
    receiver_phone: '9840044556',
    receiver_address: 'Anna Nagar',
    receiver_city: 'Madurai',
    receiver_state: 'Tamil Nadu',
    receiver_pincode: '625020',
    weight_kg: 12,
    length_cm: 30,
    width_cm: 20,
    height_cm: 15,
    volumetric_weight_kg: 1.8,
    service_type: 'EXPRESS' as const,
    base_charge: 180,
    weight_charge: 120,
    service_charge: 60,
    tax_amount: 64.8,
    total_charge: 424.8,
    payment_status: 'PAID' as const,
    delivery_status: 'IN_TRANSIT' as const,
    booking_date: new Date().toISOString(),
  },
  {
    id: 2,
    tracking_number: 'LF-2026-CBE002',
    origin_branch_id: 1,
    dest_branch_id: 3,
    sender_name: 'Kongu Textiles',
    sender_phone: '9842211223',
    sender_address: 'Gandhipuram',
    sender_city: 'Coimbatore',
    sender_state: 'Tamil Nadu',
    sender_pincode: '641012',
    receiver_name: 'Trichy Exports',
    receiver_phone: '9843044556',
    receiver_address: 'Thillai Nagar',
    receiver_city: 'Tiruchirappalli',
    receiver_state: 'Tamil Nadu',
    receiver_pincode: '620018',
    weight_kg: 5,
    length_cm: 20,
    width_cm: 20,
    height_cm: 10,
    volumetric_weight_kg: 0.8,
    service_type: 'STANDARD' as const,
    base_charge: 100,
    weight_charge: 50,
    service_charge: 20,
    tax_amount: 30.6,
    total_charge: 200.6,
    payment_status: 'PAID' as const,
    delivery_status: 'DELIVERED' as const,
    booking_date: new Date().toISOString(),
    actual_delivery_date: new Date().toISOString(),
  },
];

const sampleCompanies = [
  {
    id: 101,
    cin: 'U63090TN2010PTC074001',
    company_name: 'Chennai Express Carriers Pvt Ltd',
    company_class: 'Private',
    company_category: 'Company limited by Shares',
    company_status: 'Active',
    registered_address: 'Guindy Industrial Estate, Chennai',
    city: 'Chennai',
    district: 'Chennai',
    state: 'Tamil Nadu',
    pincode: '600032',
    latitude: 13.0068,
    longitude: 80.2206,
    coordinate_source: 'PIN_APPROXIMATE' as const,
    coordinate_confidence: 0.65,
    verification_status: 'UNVERIFIED' as const,
    is_demo_coordinates: true,
    is_fallback_coordinates: false,
    service_category: 'Express Courier',
  },
  {
    id: 102,
    cin: 'U63090TN2015PTC099002',
    company_name: 'Madurai Vaigai Freight Services',
    company_class: 'Private',
    company_category: 'Company limited by Shares',
    company_status: 'Active',
    registered_address: 'Mattuthavani Freight Complex, Madurai',
    city: 'Madurai',
    district: 'Madurai',
    state: 'Tamil Nadu',
    pincode: '625007',
    latitude: 9.9391,
    longitude: 78.1518,
    coordinate_source: 'PIN_APPROXIMATE' as const,
    coordinate_confidence: 0.65,
    verification_status: 'VERIFIED' as const,
    is_demo_coordinates: true,
    is_fallback_coordinates: false,
    service_category: 'Freight & Logistics',
  },
];

describe('Dashboard Simplification & Redesign Suite', () => {
  beforeEach(() => {
    vi.clearAllMocks();

    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 1,
        email: 'orgadmin@logiflows.com',
        full_name: 'Balaji Ops Lead',
        role: 'ORG_ADMIN',
        is_active: true,
        organization_id: 1,
      },
      token: 'test-token',
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      updateUser: vi.fn(),
    });

    vi.mocked(analyticsApi.getDashboard).mockResolvedValue({
      total_parcels: 2,
      active_parcels: 1,
      delivered_parcels: 1,
      total_revenue: 625.4,
      parcels_by_status: { IN_TRANSIT: 1, DELIVERED: 1 },
      parcels_by_service: { EXPRESS: 1, STANDARD: 1 },
      branch_performance: [],
    });
    vi.mocked(parcelApi.list).mockResolvedValue(sampleParcels);
    vi.mocked(geographyApi.getTamilNaduBoundary).mockResolvedValue({ type: 'FeatureCollection', features: [] });
    vi.mocked(routeApi.listActive).mockResolvedValue([
      {
        id: 11,
        route_code: 'RTE-TN-011',
        organization_id: 1,
        branch_id: 1,
        vehicle_id: 5,
        vehicle_number: 'TN-01-CD-4411',
        driver_name: 'Suresh Kumar',
        status: 'IN_PROGRESS',
        is_active_dispatch: true,
        optimization_objective: 'FASTEST',
        provider_used: 'osrm',
        is_fallback: false,
        return_to_hub: false,
        total_distance_km: 462.5,
        baseline_distance_km: 510.2,
        distance_saved_km: 47.7,
        distance_saved_pct: 9.3,
        estimated_duration_min: 430,
        total_weight_kg: 120,
        total_stops: 4,
        completed_stops: 1,
        geometry_points: [
          [13.0068, 80.2206],
          [9.9391, 78.1518],
        ],
        current_latitude: 11.9,
        current_longitude: 79.4,
      },
    ]);
    vi.mocked(routeApi.listHistory).mockResolvedValue([
      {
        id: 9,
        route_code: 'RTE-TN-009',
        organization_id: 1,
        branch_id: 1,
        vehicle_number: 'TN-01-AA-9001',
        status: 'COMPLETED',
        is_active_dispatch: false,
        optimization_objective: 'FASTEST',
        provider_used: 'osrm',
        is_fallback: false,
        return_to_hub: false,
        total_distance_km: 315,
        baseline_distance_km: 350,
        distance_saved_km: 35,
        distance_saved_pct: 10,
        estimated_duration_min: 280,
        total_weight_kg: 90,
        total_stops: 3,
        completed_stops: 3,
        geometry_points: [
          [13.0068, 80.2206],
          [11.0168, 76.9558],
        ],
      },
    ]);
    vi.mocked(routeApi.getHistory).mockResolvedValue({
      route_id: 9,
      route_code: 'RTE-TN-009',
      status: 'COMPLETED',
      total_distance_km: 315,
      baseline_distance_km: 350,
      distance_saved_km: 35,
      estimated_duration_min: 280,
      completed_stops: 3,
      total_stops: 3,
      revisions: [],
      telemetry_points_count: 18,
    });
    vi.mocked(vehicleApi.list).mockResolvedValue([
      {
        id: 5,
        organization_id: 1,
        branch_id: 1,
        vehicle_number: 'TN-01-CD-4411',
        vehicle_type: 'VAN',
        model: 'Tata Ace EV',
        max_weight_kg: 750,
        max_volume_cbm: 6.5,
        status: 'IN_TRANSIT',
        is_active: true,
        created_at: new Date().toISOString(),
      },
    ]);
    vi.mocked(organizationApi.listAuthorized).mockResolvedValue([
      {
        id: 1,
        name: 'A.R.C. PARCEL SERVICE PRIVATE LIMITED',
        code: 'TN-DEMO-01',
        company_cin: 'U63090TN2010PTC074001',
        source_type: 'COMPANY_MASTER_DEMO',
        is_demo: true,
        is_active: true,
      },
      {
        id: 2,
        name: 'Southern Express Demo Co',
        code: 'TN-DEMO-02',
        company_cin: 'U63090TN2015PTC099002',
        source_type: 'COMPANY_MASTER_DEMO',
        is_demo: true,
        is_active: true,
      },
    ]);
    vi.mocked(branchApi.list).mockResolvedValue([
      {
        id: 1,
        organization_id: 1,
        branch_code: 'CHN-HUB-01',
        branch_name: '[DEMO HUB] Chennai Regional Hub',
        address: 'Guindy',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        pincode: '600032',
        latitude: 13.0068,
        longitude: 80.2206,
        is_hub: true,
        hub_type: 'REGIONAL_HUB',
        handling_capacity_kg: 12000,
        operating_status: 'ACTIVE',
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
      {
        id: 2,
        organization_id: 1,
        branch_code: 'CHN-BR-01',
        branch_name: '[DEMO BRANCH] Guindy Local Office',
        address: 'Guindy Industrial Estate',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        pincode: '600032',
        latitude: 13.01,
        longitude: 80.225,
        is_hub: false,
        parent_hub_id: 1,
        parent_hub_name: '[DEMO HUB] Chennai Regional Hub',
        operating_status: 'ACTIVE',
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
      {
        id: 3,
        organization_id: 1,
        branch_code: 'MDU-BR-99',
        branch_name: '[DEMO BRANCH] Madurai Direct Office',
        address: 'Mattuthavani',
        city: 'Madurai',
        district: 'Madurai',
        state: 'Tamil Nadu',
        pincode: '625007',
        latitude: 9.9391,
        longitude: 78.1518,
        is_hub: false,
        parent_hub_id: null,
        operating_status: 'ACTIVE',
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
    ]);
    vi.mocked(branchApi.listHubs).mockResolvedValue([
      {
        id: 1,
        organization_id: 1,
        branch_code: 'CHN-HUB-01',
        branch_name: '[DEMO HUB] Chennai Regional Hub',
        address: 'Guindy',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        pincode: '600032',
        latitude: 13.0068,
        longitude: 80.2206,
        is_hub: true,
        hub_type: 'REGIONAL_HUB',
        handling_capacity_kg: 12000,
        operating_status: 'ACTIVE',
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
    ]);
    vi.mocked(branchApi.getDetails).mockResolvedValue({
      branch: {
        id: 1,
        organization_id: 1,
        branch_code: 'CHN-HUB-01',
        branch_name: '[DEMO HUB] Chennai Regional Hub',
        address: 'Guindy',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        pincode: '600032',
        latitude: 13.0068,
        longitude: 80.2206,
        is_hub: true,
        hub_type: 'REGIONAL_HUB',
        handling_capacity_kg: 12000,
        operating_status: 'ACTIVE',
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
      employees_count: 1,
      vehicles_count: 1,
      shipments_count: 1,
      employees: [],
      vehicles: [],
      shipments: [],
      connected_branches: [
        {
          id: 2,
          organization_id: 1,
          branch_code: 'CHN-BR-01',
          branch_name: '[DEMO BRANCH] Guindy Local Office',
          address: 'Guindy Industrial Estate',
          city: 'Chennai',
          state: 'Tamil Nadu',
          pincode: '600032',
          is_hub: false,
          parent_hub_id: 1,
          is_active: true,
          created_at: new Date().toISOString(),
        },
      ],
      active_transfers: [],
    });
    vi.mocked(employeeApi.list).mockResolvedValue([
      {
        id: 7,
        email: 'suresh.driver@logiflows.demo',
        full_name: 'Suresh Kumar',
        phone: '9840098400',
        role: 'DELIVERY_AGENT',
        designation: 'Senior Route Driver',
        department: 'Fleet Operations',
        availability_status: 'AVAILABLE',
        employee_code: 'EMP-TN-007',
        organization_id: 1,
        branch_id: 2,
        is_active: true,
        is_demo: true,
        created_at: new Date().toISOString(),
      },
    ]);
    vi.mocked(tnCompaniesApi.getStats).mockResolvedValue({
      total_companies: 2238,
      active_companies: 2238,
      verified_gps_count: 120,
      demo_gps_count: 2050,
      fallback_location_count: 68,
      address_matched_count: 2170,
      unique_coordinate_hubs: 380,
      cities_count: 38,
      bounds: {
        min_lat: 8.08,
        max_lat: 13.56,
        min_lng: 76.23,
        max_lng: 80.35,
        center_lat: 11.12,
        center_lng: 78.65,
      },
      cities: [
        { city: 'Chennai', count: 800, fallback_count: 10 },
        { city: 'Madurai', count: 200, fallback_count: 5 },
      ],
      categories: [{ category: 'Express Courier', count: 1200 }],
    });
    vi.mocked(tnCompaniesApi.list).mockResolvedValue({
      total: 2238,
      page: 1,
      page_size: 20,
      total_pages: 112,
      items: sampleCompanies,
    });
  });

  it('Sidebar enforces simplified role-based groups including Branch Hubs, Branch Organizations, and Customers', () => {
    const { rerender } = render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );

    expect(screen.getByText('Overview')).toBeInTheDocument();
    expect(screen.getByText('Shipments')).toBeInTheDocument();
    expect(screen.getByText('Route Planner')).toBeInTheDocument();
    expect(screen.getByText('Live Tracking')).toBeInTheDocument();
    expect(screen.getByText('Vehicles')).toBeInTheDocument();
    expect(screen.getByText('Companies')).toBeInTheDocument();
    expect(screen.getByText('Branch Organizations')).toBeInTheDocument();
    expect(screen.getByText('Branches')).toBeInTheDocument();
    expect(screen.getByText('Branch Hubs')).toBeInTheDocument();
    expect(screen.getByText('Employees')).toBeInTheDocument();
    expect(screen.getByText('Customers')).toBeInTheDocument();
    expect(screen.getByText('Partner Network')).toBeInTheDocument();
    expect(screen.getByText('Billing and Payments')).toBeInTheDocument();
    expect(screen.getByText('Reports and Analytics')).toBeInTheDocument();
    expect(screen.getByText('Users and Access')).toBeInTheDocument();
    expect(screen.getByText('Audit Logs')).toBeInTheDocument();
    expect(screen.getByText('Settings')).toBeInTheDocument();
    expect(screen.queryByText('Reports & Export')).not.toBeInTheDocument();

    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 2,
        email: 'driver@logiflows.com',
        full_name: 'Suresh Driver',
        role: 'DELIVERY_AGENT',
        is_active: true,
      },
      token: 'driver-token',
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      updateUser: vi.fn(),
    });

    rerender(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );

    expect(screen.getByText('Overview')).toBeInTheDocument();
    expect(screen.getByText('Live Tracking')).toBeInTheDocument();
    expect(screen.queryByText('Route Planner')).not.toBeInTheDocument();
    expect(screen.queryByText('Branches')).not.toBeInTheDocument();
  });

  it('Overview displays 4 real metrics, TN Fleet Map, 4 Quick Actions, and Active Deliveries', async () => {
    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Operations Overview')).toBeInTheDocument();
    });

    expect(screen.getByText('Active Shipments')).toBeInTheDocument();
    expect(screen.getByText('Vehicles on Route')).toBeInTheDocument();
    expect(screen.getByText('Pending Deliveries')).toBeInTheDocument();
    expect(screen.getByText('Delivered Today')).toBeInTheDocument();

    expect(screen.getByText('Live Tamil Nadu Fleet Map')).toBeInTheDocument();
    expect(screen.getByText('Plan Route')).toBeInTheDocument();
    expect(screen.getByText('Track Vehicle')).toBeInTheDocument();
    expect(screen.getByText('Book Parcel')).toBeInTheDocument();
    expect(screen.getByText('Find Logistics Company')).toBeInTheDocument();

    expect(screen.getByText('Active Deliveries')).toBeInTheDocument();
    expect(screen.getByText('LF-2026-CHN001')).toBeInTheDocument();
  });

  it('ParcelsPage renders status filter tabs and consolidated Shipment action links', async () => {
    render(
      <MemoryRouter>
        <ParcelsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('LF-2026-CHN001')).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: /In Transit/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Delivered/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Exceptions/i })).toBeInTheDocument();
    expect(screen.getByText('QR Custody')).toBeInTheDocument();
    expect(screen.getByText('Linehaul Transfers')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Delivered/i }));
    expect(screen.getByText('LF-2026-CBE002')).toBeInTheDocument();
    expect(screen.queryByText('LF-2026-CHN001')).not.toBeInTheDocument();
  });

  it('VehiclesPage displays registration, driver, active route link, and operational status', async () => {
    render(
      <MemoryRouter>
        <VehiclesPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('TN-01-CD-4411')).toBeInTheDocument();
    });

    expect(screen.getByText('Suresh Kumar')).toBeInTheDocument();
    expect(screen.getByText('RTE-TN-011')).toBeInTheDocument();
    expect(screen.getByText('750 kg')).toBeInTheDocument();
  });

  it('LogisticsCompaniesPage renders paginated directory of 2,238 companies and View on Map trigger', async () => {
    render(
      <MemoryRouter>
        <LogisticsCompaniesPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Chennai Express Carriers Pvt Ltd')).toBeInTheDocument();
    });

    expect(screen.getByText(/2,238 companies across 38 cities/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Demo GPS Location/i).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: /View on Map/i }).length).toBeGreaterThan(0);
  });

  it('RouteHistoryPage & RoutePlannerPage & LiveTrackingPage render focused workspaces cleanly', async () => {
    render(
      <MemoryRouter>
        <RouteHistoryPage />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByText('RTE-TN-009')).toBeInTheDocument();
    });

    render(
      <MemoryRouter>
        <RoutePlannerPage />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByText('Route Planner')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Optimize Route/i })).toBeInTheDocument();
    });

    render(
      <MemoryRouter>
        <LiveTrackingPage />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Switch to Demo Mode/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Start Authorized GPS Tracking/i })).toBeInTheDocument();
    });
  });

  it('CompanyProvider & Navbar render LogiFlows Global Limited centralized workspace without mandatory company switcher for SUPER_ADMIN', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 1,
        email: 'superadmin@logiflows.com',
        full_name: 'Vikram Super Admin',
        role: 'SUPER_ADMIN',
        is_active: true,
        organization_id: 1,
      },
      token: 'sa-token',
      loading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      updateUser: vi.fn(),
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <CompanyProvider>
            <Navbar onMenuClick={vi.fn()} />
          </CompanyProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/LogiFlows Global Limited · Centralized Network/i)).toBeInTheDocument();
    });

    expect(screen.queryByLabelText('Authorized company selector')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Active branch selector')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Notifications')).toBeInTheDocument();
  });

  it('BranchHubsPage shows connected regional hubs and standalone hub-optional direct branches', async () => {
    render(
      <MemoryRouter>
        <BranchHubsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getAllByText('[DEMO HUB] Chennai Regional Hub').length).toBeGreaterThan(0);
    });

    expect(screen.getByText(/Branch Hubs & Sorting Network/i)).toBeInTheDocument();
    expect(screen.getByText(/Standalone \/ Direct Branches/i)).toBeInTheDocument();
    expect(screen.getByText('[DEMO BRANCH] Madurai Direct Office')).toBeInTheDocument();
  });

  it('EmployeesPage filters and renders role, designation, and availability status', async () => {
    render(
      <MemoryRouter>
        <EmployeesPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Suresh Kumar')).toBeInTheDocument();
    });

    expect(screen.getByText(/Senior Route Driver/i)).toBeInTheDocument();
    expect(screen.getByText(/EMP-TN-007/)).toBeInTheDocument();
  });

  it('ShipmentLifecycle renders 7 stages with hub or omits Sorting Hub for same-branch shipments', () => {
    const { rerender } = render(<ShipmentLifecycle parcel={sampleParcels[0]} />);
    expect(screen.getByText('Sorting Hub')).toBeInTheDocument();
    expect(screen.getByText('In Transit')).toBeInTheDocument();

    rerender(
      <ShipmentLifecycle
        parcel={{
          ...sampleParcels[1],
          origin_branch_id: 2,
          dest_branch_id: 2,
          tracking_history: [],
        }}
      />,
    );
    expect(screen.queryByText('Sorting Hub')).not.toBeInTheDocument();
    expect(screen.getByText('Delivered')).toBeInTheDocument();
  });
});
