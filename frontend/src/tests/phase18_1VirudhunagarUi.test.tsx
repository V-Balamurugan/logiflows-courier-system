import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { LandingPage } from '../pages/LandingPage';
import { SystemHealthPage } from '../pages/SystemHealthPage';
import { TamilNaduMap } from '../components/TamilNaduMap';
import { regionsApi } from '../api/regions';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, full_name: 'Super Admin', email: 'superadmin@logiflows.com', role: 'SUPER_ADMIN', organization_id: 1 },
  }),
}));

vi.mock('../api', () => ({
  parcelApi: {
    quote: vi.fn().mockResolvedValue({
      chargeable_weight_kg: 2,
      base_charge: 50,
      weight_charge: 40,
      tax_amount: 16.2,
      total_charge: 106.2,
      estimated_delivery_days: 2,
    }),
  },
  systemReliabilityApi: {
    getHealthMetrics: vi.fn().mockResolvedValue({
      database: 'CONNECTED',
      dispatch: { active_requests: 0, escalated_manual_fallback_count: 0 },
      workers: { total_registered: 1, alive_count: 1 },
      outbox: { delivered: 12, pending: 0, retry_scheduled: 0, dead_lettered: 0 },
      jobs: { queued: 0, running: 0, completed: 5, dead_lettered: 0 },
      gps: { fresh_gps_agents: 4, online_agents: 4 },
      providers: [],
    }),
    listOutbox: vi.fn().mockResolvedValue({ events: [] }),
    listJobs: vi.fn().mockResolvedValue({ jobs: [] }),
    runWorkerOnce: vi.fn().mockResolvedValue({ jobs_processed: 0, outbox: { published: 0 } }),
  },
}));

vi.mock('../api/regions', () => ({
  regionsApi: {
    getActive: vi.fn().mockResolvedValue({
      deployment_profile: 'virudhunagar_prototype',
      active_districts: ['VIRUDHUNAGAR'],
      enforcement_enabled: true,
      supported_localities: [
        { name: 'Virudhunagar', postcode: '626001' },
        { name: 'Sivakasi', postcode: '626123' },
        { name: 'Rajapalayam', postcode: '626117' },
        { name: 'Srivilliputhur', postcode: '626125' },
        { name: 'Sattur', postcode: '626203' },
        { name: 'Aruppukkottai', postcode: '626101' },
        { name: 'Kariapatti', postcode: '626106' },
        { name: 'Tiruchuli', postcode: '626129' },
        { name: 'Watrap', postcode: '626132' },
        { name: 'Vembakottai', postcode: '626128' },
        { name: 'Narikudi', postcode: '626607' },
      ],
    }),
    checkServiceability: vi.fn().mockImplementation(async ({ city, pincode }: any) => {
      if ((city || '').toLowerCase() === 'madurai' || pincode === '625001') {
        return {
          serviceable: false,
          district_name: 'Madurai',
          message_en:
            'LogiFlows currently provides courier services within Virudhunagar district. Additional districts will be introduced in future releases.',
        };
      }
      return {
        serviceable: true,
        district_name: 'Virudhunagar',
        resolved_locality: city || 'Sivakasi',
        resolved_pincode: pincode || '626123',
      };
    }),
    getOverview: vi.fn().mockResolvedValue({
      policy: {
        deployment_profile: 'virudhunagar_prototype',
        active_districts: ['VIRUDHUNAGAR'],
        workflow_mode: 'manual',
        allow_inter_district_shipments: false,
      },
      active_regions: [
        {
          code: 'VIRUDHUNAGAR',
          name: 'Virudhunagar',
          activation_status: 'ACTIVE',
          crs: 'EPSG:4326',
          vertex_count: 2185,
          license_info: 'Open Database License (ODbL)',
          zones_count: 4,
          localities_count: 11,
        },
      ],
      inactive_expansion_districts: [
        {
          code: 'MADURAI',
          name: 'Madurai',
          has_verified_polygon: true,
          vertex_count: 2000,
          crs: 'EPSG:4326',
        },
      ],
    }),
    activateDistrict: vi.fn().mockResolvedValue({ district_code: 'MADURAI', activation_status: 'ACTIVE' }),
    deactivateDistrict: vi.fn().mockResolvedValue({ district_code: 'MADURAI', activation_status: 'DRAINING' }),
    updatePolicy: vi.fn().mockResolvedValue({ allow_inter_district_shipments: true }),
  },
}));

describe('Phase 18.1 Virudhunagar District Prototype UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('LandingPage shows Virudhunagar service scope, 11 towns, and checks serviceability cleanly', async () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    expect(screen.getByText(/CURRENTLY SERVING VIRUDHUNAGAR DISTRICT, TAMIL NADU/i)).toBeInTheDocument();
    expect(screen.getByText(/Virudhunagar District Courier Network/i)).toBeInTheDocument();
    expect(screen.getByText(/Sivakasi/i)).toBeInTheDocument();
    expect(screen.getByText(/Narikudi/i)).toBeInTheDocument();

    const input = screen.getByPlaceholderText(/Enter PIN/i);
    fireEvent.change(input, { target: { value: 'Madurai' } });
    fireEvent.submit(input.closest('form')!);

    await waitFor(() => {
      expect(
        screen.getByText(/LogiFlows currently provides courier services within Virudhunagar district/i),
      ).toBeInTheDocument();
    });
    expect(regionsApi.checkServiceability).toHaveBeenCalledWith({ city: 'Madurai' });
  });

  it('TamilNaduMap renders active_district_boundary polygon GeoJSON cleanly', () => {
    const geoJson = {
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          properties: { kind: 'active_district_boundary', code: 'VIRUDHUNAGAR', name: 'Virudhunagar', is_operational: true },
          geometry: {
            type: 'Polygon',
            coordinates: [[[77.4, 9.2], [78.4, 9.2], [78.4, 9.7], [77.4, 9.7], [77.4, 9.2]]],
          },
        },
      ],
    };

    const { getByTestId } = render(<TamilNaduMap boundaryGeoJson={geoJson} />);
    expect(getByTestId('tn-logistics-map')).toBeInTheDocument();
  });

  it('SystemHealthPage displays Regional Activation Governance and allows activating Madurai expansion', async () => {
    render(
      <MemoryRouter>
        <SystemHealthPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Regional Activation & Prototype Scope/i)).toBeInTheDocument();
    expect(screen.getByText(/Virudhunagar \(VIRUDHUNAGAR\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Madurai \(MADURAI\) — Ready for Expansion/i)).toBeInTheDocument();

    const actBtn = screen.getByRole('button', { name: /Activate Madurai/i });
    fireEvent.click(actBtn);

    await waitFor(() => {
      expect(regionsApi.activateDistrict).toHaveBeenCalledWith('MADURAI');
    });
  });
});
