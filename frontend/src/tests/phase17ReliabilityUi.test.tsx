import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, renderHook, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { NotificationsPage } from '../pages/NotificationsPage';
import { ExceptionsPage } from '../pages/ExceptionsPage';
import { SystemHealthPage } from '../pages/SystemHealthPage';
import { loadPendingOps, savePendingOps, useNetworkResilience } from '../utils/offlineQueue';
import { notificationsApi, systemReliabilityApi } from '../api';
import api from '../api/client';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, full_name: 'Platform Owner', email: 'owner@logiflows.in', role: 'SUPER_ADMIN' },
  }),
}));

vi.mock('../contexts/CompanyContext', () => ({
  useCompany: () => ({
    selectedOrganizationId: null,
  }),
}));

vi.mock('../api/client', () => ({
  default: {
    request: vi.fn().mockResolvedValue({ data: { ok: true } }),
  },
}));

vi.mock('../api', () => ({
  notificationsApi: {
    list: vi.fn().mockResolvedValue({
      notifications: [
        {
          id: 101,
          title: 'Parcel Booked',
          category: 'PARCEL_BOOKED',
          severity: 'INFO',
          language: 'en',
          status: 'DELIVERED',
          channel: 'IN_APP',
          message_body: 'Booking LF-2026-880101 confirmed for Chennai Hub at 10:30 AM IST.',
          is_read: false,
          created_at: '2026-12-08T05:00:00Z',
          action_url: '/parcels/LF-2026-880101',
        },
        {
          id: 102,
          title: 'விநியோகம் தாமதம்',
          category: 'DELAY_PREDICTED',
          severity: 'WARNING',
          language: 'ta',
          status: 'SENT',
          channel: 'SMS',
          message_body: 'LF-2026-880102 பார்சல் 35 நிமிடம் தாமதம் ஆகலாம்.',
          is_read: true,
          created_at: '2026-12-08T04:45:00Z',
        },
      ],
      total: 2,
      unread_count: 1,
    }),
    getPreferences: vi.fn().mockResolvedValue({
      preferred_language: 'en',
      in_app_enabled: true,
      email_enabled: true,
      sms_enabled: false,
      web_push_enabled: false,
      n8n_enabled: false,
      quiet_hours_start: '',
      quiet_hours_end: '',
    }),
    getProvidersHealth: vi.fn().mockResolvedValue({
      providers: [
        { channel: 'IN_APP', provider_name: 'in_app_db', circuit_state: 'CLOSED', consecutive_failures: 0 },
        { channel: 'EMAIL', provider_name: 'smtp', circuit_state: 'HALF_OPEN', consecutive_failures: 2 },
      ],
    }),
    markRead: vi.fn().mockResolvedValue({ ok: true }),
    markAllRead: vi.fn().mockResolvedValue({ updated: 1 }),
    updatePreferences: vi.fn().mockResolvedValue({ ok: true, preferred_language: 'ta' }),
  },
  systemReliabilityApi: {
    listExceptions: vi.fn().mockResolvedValue({
      exceptions: [
        {
          id: 501,
          exception_type: 'OFFER_ESCALATION',
          severity: 'CRITICAL',
          status: 'OPEN',
          tracking_number: 'LF-2026-770011',
          branch_name: 'Madurai South Branch',
          description: 'No driver accepted pickup offer within 900s SLA.',
          created_at: '2026-12-08T05:10:00Z',
        },
      ],
      total: 1,
    }),
    sweepExceptions: vi.fn().mockResolvedValue({ exceptions_created: 1 }),
    resolveException: vi.fn().mockResolvedValue({ id: 501, status: 'RESOLVED' }),
    getHealthMetrics: vi.fn().mockResolvedValue({
      database: { connected: true, database_latency_ms: 4.2 },
      workflow_mode: 'manual',
      workers: { alive_last_60s: 2, list: [{ worker_id: 'worker-1', status: 'HEALTHY', queue_name: 'default' }] },
      queues: {
        platform_jobs_queued: 3,
        oldest_pending_job_age_seconds: 12,
        outbox_pending_or_retry: 1,
        outbox_dead_lettered: 0,
      },
      notifications: { delivered: 42, failed_or_dead_lettered: 1 },
      sse: { active_local_connections: 4 },
      redis: { status: 'connected' },
      ml: { eta_engine: 'gbr_v2' },
    }),
    listOutbox: vi.fn().mockResolvedValue({
      events: [
        { id: 88, event_type: 'PARCEL_BOOKED', aggregate_id: 'LF-2026-880101', status: 'DEAD_LETTERED', attempts: 5 },
      ],
    }),
    listJobs: vi.fn().mockResolvedValue({
      jobs: [{ id: 99, job_type: 'NOTIFICATION_DISPATCH', status: 'FAILED', attempts: 3 }],
    }),
    runWorkerOnce: vi.fn().mockResolvedValue({ jobs_processed: 2, outbox: { published: 1 } }),
    replayOutbox: vi.fn().mockResolvedValue({ ok: true }),
    retryJob: vi.fn().mockResolvedValue({ ok: true }),
  },
}));

describe('Phase 17 Reliability, Notifications & Offline Queue UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    savePendingOps([]);
  });

  it('NotificationsPage renders bilingual inbox, toggles Tamil preferences, and marks notifications read', async () => {
    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/LF-2026-880101 confirmed for Chennai Hub/i)).toBeInTheDocument();
    expect(screen.getByText(/LF-2026-880102 பார்சல் 35 நிமிடம் தாமதம்/i)).toBeInTheDocument();
    expect(screen.getByText(/TA · SENT/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Mark All Read/i }));
    await waitFor(() => expect(notificationsApi.markAllRead).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole('button', { name: /Language & Channels/i }));
    const taRadio = await screen.findByLabelText(/தமிழ் \(TA\)/i);
    fireEvent.click(taRadio);

    const saveBtn = screen.getByRole('button', { name: /Save Preferences/i });
    fireEvent.click(saveBtn);

    await waitFor(() =>
      expect(notificationsApi.updatePreferences).toHaveBeenCalledWith(
        expect.objectContaining({ preferred_language: 'ta' }),
      ),
    );
    expect(await screen.findByText(/அறிவிப்பு விருப்பங்கள் \(தமிழ்\) சேமிக்கப்பட்டன/i)).toBeInTheDocument();
  });

  it('ExceptionsPage lists escalation alerts and submits resolution modal', async () => {
    render(
      <MemoryRouter>
        <ExceptionsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/OFFER_ESCALATION/i)).toBeInTheDocument();
    expect(screen.getByText(/#LF-2026-770011/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Resolve Exception/i }));
    expect(await screen.findByText(/Resolve Exception #501/i)).toBeInTheDocument();

    const notesInput = screen.getByPlaceholderText(/Describe corrective action taken cleanly/i);
    fireEvent.change(notesInput, { target: { value: 'Reassigned manually to backup driver TN-58-AB-1122.' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit Resolution/i }));

    await waitFor(() =>
      expect(systemReliabilityApi.resolveException).toHaveBeenCalledWith(
        501,
        expect.objectContaining({
          status: 'RESOLVED',
          resolution_notes: 'Reassigned manually to backup driver TN-58-AB-1122.',
        }),
      ),
    );
  });

  it('SystemHealthPage displays database/worker metrics and triggers Tick Platform Worker', async () => {
    render(
      <MemoryRouter>
        <SystemHealthPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('CONNECTED')).toBeInTheDocument();
    expect(screen.getByText(/2 Alive/i)).toBeInTheDocument();
    expect(screen.getByText(/42 Delivered/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Tick Platform Worker/i }));
    await waitFor(() => expect(systemReliabilityApi.runWorkerOnce).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/2 jobs processed, 1 outbox published/i)).toBeInTheDocument();
  });

  it('useNetworkResilience strips sensitive fields, buffers weak-network actions, and flushes with Idempotency-Key', async () => {
    const { result } = renderHook(() => useNetworkResilience());

    let queued: ReturnType<typeof result.current.queueNonSensitiveAction> | undefined;
    act(() => {
      queued = result.current.queueNonSensitiveAction('Custody Scan', 'POST', '/api/v1/custody/scan', {
        tracking_number: 'LF-2026-900001',
        otp_code: '123456',
      });
    });

    expect(queued?.idempotencyKey).toMatch(/^lf-idem-req-/);
    expect(loadPendingOps()).toHaveLength(1);
    expect(loadPendingOps()[0].payload).not.toHaveProperty('otp_code');

    let flushRes: { synced: number; remaining: number } | undefined;
    await act(async () => {
      flushRes = await result.current.flushQueue();
    });

    expect(flushRes).toEqual({ synced: 1, remaining: 0 });
    expect(api.request).toHaveBeenCalledWith(
      expect.objectContaining({
        url: '/api/v1/custody/scan',
        method: 'POST',
        headers: { 'Idempotency-Key': queued?.idempotencyKey },
      }),
    );
  });
});
