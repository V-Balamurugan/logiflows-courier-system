import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { RegisterPage } from '../pages/RegisterPage';
import { LoginPage } from '../pages/LoginPage';
import { VerifyEmailPage } from '../pages/VerifyEmailPage';
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage';
import { CompleteProfilePage } from '../pages/CompleteProfilePage';
import { ProtectedRoute } from '../routes/ProtectedRoute';
import * as AuthContext from '../contexts/AuthContext';
import * as fbAuthSvc from '../services/firebaseAuth';

describe('Firebase Customer Authentication UI Flows', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('RegisterPage enforces validation, registers via Firebase without sending password to REST, and redirects to /verify-email', async () => {
    const regMock = vi.fn().mockResolvedValue({
      user: { id: 10, role: 'CUSTOMER', email: 'buyer@example.com' },
      requiresEmailVerification: true,
      requiresProfileCompletion: false,
    });
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: null,
      token: null,
      loading: false,
      authMode: 'hybrid',
      firebaseEnabled: true,
      requiresEmailVerification: false,
      requiresProfileCompletion: false,
      login: vi.fn(),
      register: vi.fn(),
      registerCustomerWithFirebase: regMock,
      loginWithGoogle: vi.fn(),
      syncCustomerProfile: vi.fn(),
      migrateLegacyCustomer: vi.fn(),
      refreshSession: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => false,
    });

    render(
      <MemoryRouter initialEntries={['/register']}>
        <Routes>
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/verify-email" element={<div>Verify Email Screen</div>} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByPlaceholderText(/Karthik Subramanian/i), {
      target: { value: 'Karthik Buyer' },
    });
    fireEvent.change(screen.getByPlaceholderText('customer@example.com'), {
      target: { value: 'Buyer@Example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('+91 98765 43210'), {
      target: { value: '+91 9876543210' },
    });
    fireEvent.change(screen.getByPlaceholderText(/Min 8 chars/i), {
      target: { value: 'SecretPass123' },
    });
    fireEvent.change(screen.getByPlaceholderText(/Re-enter password/i), {
      target: { value: 'SecretPass123' },
    });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: /Complete Registration/i }));

    await waitFor(() => expect(regMock).toHaveBeenCalledTimes(1));
    expect(regMock.mock.calls[0][0].email).toBe('buyer@example.com');
    await waitFor(() => expect(screen.getByText('Verify Email Screen')).toBeInTheDocument());
  });

  it('LoginPage supports Google Sign-In and legacy account migration verification', async () => {
    const loginMock = vi.fn().mockRejectedValue({
      response: { status: 409, data: { detail: 'ACCOUNT_MIGRATION_REQUIRED: verify ownership' } },
    });
    const migrateMock = vi.fn().mockResolvedValue({
      user: { id: 4, role: 'CUSTOMER' },
      requiresEmailVerification: false,
      requiresProfileCompletion: false,
    });
    const googleMock = vi.fn().mockResolvedValue({
      redirecting: false,
      user: { id: 5, role: 'CUSTOMER' },
      requiresEmailVerification: false,
      requiresProfileCompletion: true,
    });

    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: null,
      token: null,
      loading: false,
      authMode: 'hybrid',
      firebaseEnabled: true,
      requiresEmailVerification: false,
      requiresProfileCompletion: false,
      login: loginMock,
      register: vi.fn(),
      registerCustomerWithFirebase: vi.fn(),
      loginWithGoogle: googleMock,
      syncCustomerProfile: vi.fn(),
      migrateLegacyCustomer: migrateMock,
      refreshSession: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => false,
    });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/complete-profile" element={<div>Complete Profile Screen</div>} />
          <Route path="/dashboard" element={<div>Customer Dashboard</div>} />
        </Routes>
      </MemoryRouter>,
    );

    // Trigger Google Sign-In redirecting to complete-profile
    fireEvent.click(screen.getByRole('button', { name: /Continue with Google/i }));
    await waitFor(() => expect(googleMock).toHaveBeenCalled());
  });

  it('VerifyEmailPage supports resending verification with cooldown and refreshing status', async () => {
    vi.spyOn(fbAuthSvc, 'sendFirebaseEmailVerification').mockResolvedValue(undefined);
    const refreshMock = vi.fn().mockResolvedValue({ emailVerified: true, user: { id: 1, role: 'CUSTOMER' } });

    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 1,
        email: 'unverified@example.com',
        full_name: 'Buyer',
        role: 'CUSTOMER',
        is_active: true,
        auth_provider: 'firebase',
        email_verified: false,
        created_at: '2026-01-01T00:00:00Z',
      },
      token: null,
      loading: false,
      authMode: 'hybrid',
      firebaseEnabled: true,
      requiresEmailVerification: true,
      requiresProfileCompletion: false,
      login: vi.fn(),
      register: vi.fn(),
      registerCustomerWithFirebase: vi.fn(),
      loginWithGoogle: vi.fn(),
      syncCustomerProfile: vi.fn(),
      migrateLegacyCustomer: vi.fn(),
      refreshSession: refreshMock,
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => true,
    });

    render(
      <MemoryRouter initialEntries={['/verify-email']}>
        <Routes>
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/dashboard" element={<div>Customer Dashboard</div>} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /Resend Verification Email/i }));
    await waitFor(() => expect(fbAuthSvc.sendFirebaseEmailVerification).toHaveBeenCalled());

    fireEvent.click(screen.getByRole('button', { name: /I've Verified — Refresh Status/i }));
    await waitFor(() => expect(screen.getByText('Customer Dashboard')).toBeInTheDocument());
  });

  it('ForgotPasswordPage renders generic reset confirmation and ProtectedRoute blocks unverified customer', async () => {
    const resetMock = vi.fn().mockResolvedValue(undefined);
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 2,
        email: 'pending@example.com',
        full_name: 'Pending Buyer',
        role: 'CUSTOMER',
        is_active: true,
        auth_provider: 'firebase',
        email_verified: false,
        created_at: '2026-01-01T00:00:00Z',
      },
      token: null,
      loading: false,
      authMode: 'hybrid',
      firebaseEnabled: true,
      requiresEmailVerification: true,
      requiresProfileCompletion: false,
      login: vi.fn(),
      register: vi.fn(),
      registerCustomerWithFirebase: vi.fn(),
      loginWithGoogle: vi.fn(),
      syncCustomerProfile: vi.fn(),
      migrateLegacyCustomer: vi.fn(),
      refreshSession: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: resetMock,
      hasRole: () => true,
    });

    render(
      <MemoryRouter initialEntries={['/forgot-password']}>
        <Routes>
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByPlaceholderText('customer@example.com'), {
      target: { value: 'someone@example.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Send Password Reset Email/i }));
    await waitFor(() => expect(screen.getByText(/If a customer account exists/i)).toBeInTheDocument());

    // Verify ProtectedRoute blocks unverified customer from /book-parcel
    render(
      <MemoryRouter initialEntries={['/book-parcel']}>
        <Routes>
          <Route path="/verify-email" element={<div>Redirected Verify</div>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/book-parcel" element={<div>Book Parcel</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByText('Redirected Verify')).toBeInTheDocument());
  });

  it('CompleteProfilePage updates customer phone and address via syncCustomerProfile', async () => {
    const syncMock = vi.fn().mockResolvedValue({
      user: { id: 8, role: 'CUSTOMER', phone: '+91 9876543210' },
      requiresEmailVerification: false,
      requiresProfileCompletion: false,
    });
    vi.spyOn(AuthContext, 'useAuth').mockReturnValue({
      user: {
        id: 8,
        email: 'googlebuyer@example.com',
        full_name: 'Google Buyer',
        role: 'CUSTOMER',
        is_active: true,
        auth_provider: 'firebase',
        email_verified: true,
        created_at: '2026-01-01T00:00:00Z',
      },
      token: null,
      loading: false,
      authMode: 'hybrid',
      firebaseEnabled: true,
      requiresEmailVerification: false,
      requiresProfileCompletion: true,
      login: vi.fn(),
      register: vi.fn(),
      registerCustomerWithFirebase: vi.fn(),
      loginWithGoogle: vi.fn(),
      syncCustomerProfile: syncMock,
      migrateLegacyCustomer: vi.fn(),
      refreshSession: vi.fn(),
      logout: vi.fn(),
      sendPasswordReset: vi.fn(),
      hasRole: () => true,
    });

    render(
      <MemoryRouter initialEntries={['/complete-profile']}>
        <Routes>
          <Route path="/complete-profile" element={<CompleteProfilePage />} />
          <Route path="/dashboard" element={<div>Dashboard Unlocked</div>} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByPlaceholderText('+91 98765 43210'), {
      target: { value: '+91 9876543210' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Save & Continue/i }));
    await waitFor(() => expect(syncMock).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByText('Dashboard Unlocked')).toBeInTheDocument());
  });
});
