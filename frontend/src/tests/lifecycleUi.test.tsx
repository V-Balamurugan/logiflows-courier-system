import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { LandingPage } from '../pages/LandingPage';
import { ReceiverConfirmDeliveryPage } from '../pages/ReceiverConfirmDeliveryPage';
import { StageNextActionWorkspace } from '../components/StageNextActionWorkspace';
import { deliveryConfirmationApi, lifecycleApi } from '../api';

vi.mock('../components/LeafletMap', () => ({
  LeafletMap: () => <div data-testid="mock-leaflet-map">Map</div>,
}));

vi.mock('../api', () => ({
  parcelApi: {
    quote: vi.fn().mockResolvedValue({
      total_charge: 120,
      base_charge: 50,
      weight_charge: 30,
      service_charge: 22,
      tax_amount: 18,
      chargeable_weight_kg: 2,
      estimated_days: 2,
    }),
  },
  routeApi: {
    reroute: vi.fn().mockResolvedValue({}),
  },
  lifecycleApi: {
    getMyTasks: vi.fn().mockResolvedValue({
      parcel_tasks: [
        {
          tracking_number: 'LF-2026-991001',
          parcel_status: 'PICKED_UP',
          workflow_stage: 'READY_FOR_TRANSPORT',
          action_code: 'START_DELIVERY_TO_BRANCH',
          title: 'Next Destination: Origin Branch',
          subtitle: 'Drop off at Madurai West Branch',
          primary_cta: 'Start Delivery to Branch',
          confirmation_statement: 'I confirm that I am transporting the collected parcel to the assigned branch.',
          parcel_info: {
            parcel_type: 'ELECTRONICS',
            weight_kg: 3.5,
            service_type: 'EXPRESS',
            sender_name: 'Meenakshi',
            sender_address: '14 West Tower St',
            sender_city: 'Madurai',
          },
          next_destination: {
            next_destination_type: 'ORIGIN_BRANCH',
            heading: 'Next Destination: Origin Branch',
            branch_name: 'Madurai West Branch',
            company_name: 'TN Express',
            address: '10 West Tower Rd',
            city: 'Madurai',
            district: 'Madurai',
            latitude: 9.9252,
            longitude: 78.1198,
            estimated_distance_km: 4.2,
            estimated_duration_min: 11,
            branch_receiving_available: true,
          },
          multi_parcel_pickup: { additional_pending_pickups_count: 0 },
        },
      ],
      linehaul_tasks: [],
    }),
    startTransportation: vi.fn().mockResolvedValue({ workflow_stage: 'IN_TRANSIT_TO_BRANCH' }),
  },
  deliveryConfirmationApi: {
    getPublicSession: vi.fn().mockResolvedValue({
      session_token: 'tok-test-123',
      tracking_number: 'LF-2026-888111',
      parcel_status: 'OUT_FOR_DELIVERY',
      session_status: 'OTP_SENT',
      receiver_name: 'Anand Kumar',
      sent_to: '******9988',
      sender_city: 'Madurai',
      receiver_city: 'Coimbatore',
      weight_kg: 2.5,
      agent_first_name: 'Karthik',
      otp_expires_at: new Date(Date.now() + 240000).toISOString(),
      otp_expired: false,
      resend_available_in_seconds: 0,
      failed_attempts: 0,
      max_attempts: 5,
      is_locked: false,
      already_completed: false,
    }),
    resendOtp: vi.fn().mockResolvedValue({ status: 'OTP_SENT' }),
    verifyAndCompletePublic: vi.fn().mockResolvedValue({ parcel_status: 'DELIVERED', otp_verified: true }),
  },
}));

describe('Customer & Receiver Lifecycle UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders plain-language customer LandingPage with 6 steps and EN/TA toggle without internal tech jargon', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    expect(screen.getByText(/6 Simple Steps From Your Door to Theirs/i)).toBeTruthy();
    expect(screen.getByText(/Book your parcel online/i)).toBeTruthy();
    expect(screen.getByText(/Receiver securely confirms delivery/i)).toBeTruthy();
    expect(screen.queryByText(/2-opt route optimization/i)).toBeNull();
    expect(screen.queryByText(/Logistics State Machine/i)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /தமிழ்/i }));
    expect(screen.getByText(/6 எளிய படிகள்/i)).toBeTruthy();
  });

  it('renders ReceiverConfirmDeliveryPage OTP form and signature pad cleanly', async () => {
    render(
      <MemoryRouter initialEntries={['/confirm-delivery/tok-test-123']}>
        <Routes>
          <Route path="/confirm-delivery/:token" element={<ReceiverConfirmDeliveryPage />} />
        </Routes>
      </MemoryRouter>,
    );

    const matches = await screen.findAllByText('LF-2026-888111');
    expect(matches.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/\*\*\*\*\*\*9988/)).toBeTruthy();
    expect(screen.getByPlaceholderText('Enter 6-digit OTP')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Confirm Receipt/i })).toBeTruthy();
    expect(deliveryConfirmationApi.getPublicSession).toHaveBeenCalledWith('tok-test-123');
  });

  it('renders StageNextActionWorkspace Next Destination card and Start Delivery to Branch control', async () => {
    render(<StageNextActionWorkspace />);
    const destMatches = await screen.findAllByText(/Next Destination: Origin Branch/i);
    expect(destMatches.length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Madurai West Branch/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Branch Receiving Open/i)).toBeTruthy();
    const startBtn = screen.getByRole('button', { name: /Start Delivery to Branch/i });
    fireEvent.click(startBtn);
    await waitFor(() =>
      expect(lifecycleApi.startTransportation).toHaveBeenCalledWith(
        'LF-2026-991001',
        expect.objectContaining({ confirmed_acknowledgment: true }),
      ),
    );
  });
});
