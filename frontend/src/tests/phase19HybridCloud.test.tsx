import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import {
  getApiBaseOrigin,
  getApiV1BaseUrl,
  getAuthProviderMode,
  isFirebaseConfigured,
  resolveApiEndpointUrl,
} from '../lib/firebase';
import {
  BACKEND_STATUS_EVENT,
  emitBackendStatus,
  isIdempotentRequestConfig,
  formatApiError,
  getApiErrorCode,
} from '../api/client';
import { LoginPage } from '../pages/LoginPage';
import { isLiveGpsStale } from '../services/liveLocation';
import { NotificationsPage } from '../pages/NotificationsPage';
import * as AuthContext from '../contexts/AuthContext';
import { CompanyProvider } from '../contexts/CompanyContext';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { branchApi, notificationsApi, organizationApi, routeApi, trackingApi } from '../api';
import * as pushMod from '../services/pushNotifications';

describe('Phase 19 Hybrid Cloud Frontend Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('validates environment-driven auth provider defaults and stale GPS detector', () => {
    expect(getAuthProviderMode()).toBe('jwt');
    expect(typeof getApiBaseOrigin()).toBe('string');
    expect(isFirebaseConfigured()).toBe(false);

    expect(isLiveGpsStale(null)).toBe(true);
    expect(isLiveGpsStale(Date.now() - 300_000, 120)).toBe(true);
    expect(isLiveGpsStale(Date.now() - 10_000, 120)).toBe(false);
  });

  it('allows registering Web Push FCM device inside Notifications Preferences tab', async () => {
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: { id: 5, full_name: 'Cust', email: 'c@demo.example', role: 'CUSTOMER' } as any,
      token: 'tok',
      loading: false,
      authMode: 'jwt',
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => true,
    } as any);
    vi.spyOn(organizationApi, 'list').mockResolvedValue([]);
    vi.spyOn(branchApi, 'list').mockResolvedValue([]);
    vi.spyOn(notificationsApi, 'list').mockResolvedValue({ notifications: [], total: 0, unread_count: 0 });
    vi.spyOn(notificationsApi, 'getPreferences').mockResolvedValue({
      preferred_language: 'en',
      in_app_enabled: true,
      email_enabled: true,
      sms_enabled: true,
      web_push_enabled: false,
      n8n_enabled: false,
    });
    vi.spyOn(notificationsApi, 'getProvidersHealth').mockResolvedValue({ providers: [] });
    vi.spyOn(pushMod, 'requestAndRegisterPushToken').mockResolvedValue({
      supported: true,
      permission: 'granted',
      token: 'fcm-test-token-123456',
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <CompanyProvider>
          <MemoryRouter>
            <NotificationsPage />
          </MemoryRouter>
        </CompanyProvider>
      </QueryClientProvider>,
    );

    const prefTab = await screen.findByRole('button', { name: /Language & Channels/i });
    fireEvent.click(prefTab);

    const regBtn = await screen.findByRole('button', { name: /Register FCM Web Push Device/i });
    fireEvent.click(regBtn);

    await waitFor(() => expect(pushMod.requestAndRegisterPushToken).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByText(/Browser Firebase Cloud Messaging \(FCM\) push notifications registered/i)).toBeInTheDocument(),
    );
  });

  it('allows cold-start retries strictly on idempotent requests and blocks unguarded POST retries', () => {
    expect(isIdempotentRequestConfig({ method: 'get' })).toBe(true);
    expect(isIdempotentRequestConfig({ method: 'HEAD' })).toBe(true);
    expect(isIdempotentRequestConfig({ method: 'options' })).toBe(true);
    expect(isIdempotentRequestConfig({ method: 'post', headers: {} })).toBe(false);
    expect(
      isIdempotentRequestConfig({ method: 'post', headers: { 'Idempotency-Key': 'booking-req-1' } }),
    ).toBe(true);
  });

  it('extracts standardized error codes and formats Pydantic/HTTP error details cleanly', () => {
    const httpErr = {
      response: { data: { detail: 'Parcel not found', error_code: 'HTTP_404', request_id: 'abc123' } },
    };
    expect(getApiErrorCode(httpErr)).toBe('HTTP_404');
    expect(formatApiError(httpErr, 'Fallback')).toBe('Parcel not found');

    const validationErr = {
      response: {
        data: {
          error_code: 'VALIDATION_ERROR',
          detail: [{ loc: ['body', 'weight_kg'], msg: 'Input should be greater than 0' }],
        },
      },
    };
    expect(getApiErrorCode(validationErr)).toBe('VALIDATION_ERROR');
    expect(formatApiError(validationErr, 'Fallback')).toBe('weight_kg: Input should be greater than 0');
    expect(formatApiError(new Error('Request failed with status code 500'), 'Safe fallback')).toBe('Safe fallback');
  });

  it('resolves REST, SSE, and template URLs against hosted Render origin when VITE_API_BASE_URL is set', () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://logiflows-courier-system-1.onrender.com/');
    expect(getApiBaseOrigin()).toBe('https://logiflows-courier-system-1.onrender.com');
    expect(getApiV1BaseUrl()).toBe('https://logiflows-courier-system-1.onrender.com/api/v1');
    expect(resolveApiEndpointUrl('/api/v1/notifications/stream')).toBe(
      'https://logiflows-courier-system-1.onrender.com/api/v1/notifications/stream',
    );
    expect(resolveApiEndpointUrl('/routes/1/stream')).toBe(
      'https://logiflows-courier-system-1.onrender.com/api/v1/routes/1/stream',
    );
    expect(routeApi.getImportTemplateUrl()).toBe(
      'https://logiflows-courier-system-1.onrender.com/api/v1/routes/import-template',
    );
    expect(trackingApi.getLiveEventSourceUrl('LF-2026-001')).toBe(
      'https://logiflows-courier-system-1.onrender.com/api/v1/tracking/live/LF-2026-001',
    );
    vi.unstubAllEnvs();
  });

  it('uses same-origin /api rewrite when hosted on vercel.app without explicit VITE_API_BASE_URL', () => {
    vi.stubEnv('VITE_API_BASE_URL', '');
    vi.stubEnv('VITE_API_URL', '');
    const origLocation = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...origLocation, hostname: 'logiflows-courier-system.vercel.app' },
    });
    try {
      expect(getApiBaseOrigin()).toBe('');
      expect(getApiV1BaseUrl()).toBe('/api/v1');
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: origLocation });
      vi.unstubAllEnvs();
    }
  });

  it('dispatches backend availability events and shows friendly unreachable error on LoginPage', async () => {
    const events: string[] = [];
    const listener = (e: Event) => {
      const d = (e as CustomEvent).detail;
      if (d?.status) events.push(d.status);
    };
    window.addEventListener(BACKEND_STATUS_EVENT, listener);
    emitBackendStatus('waking', { attempt: 1 });
    emitBackendStatus('unavailable', { reason: 'retries_exhausted' });
    emitBackendStatus('ready');
    window.removeEventListener(BACKEND_STATUS_EVENT, listener);
    expect(events).toEqual(['waking', 'unavailable', 'ready']);

    const mockLogin = vi.fn().mockRejectedValue(new Error('Network Error'));
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: null,
      token: null,
      loading: false,
      authMode: 'hybrid',
      login: mockLogin,
      register: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => false,
    });

    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByPlaceholderText('name@logiflows.com'), {
      target: { value: 'superadmin@logiflows.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'Logi@123' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() =>
      expect(screen.getByText(/Unable to reach the LogiFlows backend service/i)).toBeInTheDocument(),
    );
  });
});
