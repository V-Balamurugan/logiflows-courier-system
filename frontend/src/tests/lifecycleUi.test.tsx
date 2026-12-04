import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { LandingPage } from '../pages/LandingPage';
import { ReceiverConfirmDeliveryPage } from '../pages/ReceiverConfirmDeliveryPage';
import { deliveryConfirmationApi } from '../api';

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
});
