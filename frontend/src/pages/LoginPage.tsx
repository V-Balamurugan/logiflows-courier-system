import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Package,
  ShieldCheck,
  Truck,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { formatApiError } from '../api/client';
import { formatFirebaseAuthError } from '../services/firebaseAuth';

export const LoginPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');
  const [loading, setLoading] = useState(false);

  // Legacy customer migration verification modal state
  const [migrationOpen, setMigrationOpen] = useState(false);
  const [legacyPassword, setLegacyPassword] = useState('');
  const [migrationBusy, setMigrationBusy] = useState(false);

  const { login, loginWithGoogle, migrateLegacyCustomer, authMode, firebaseEnabled } = useAuth();
  const navigate = useNavigate();

  const navigateAfterLogin = (res: any) => {
    if (res?.requiresEmailVerification) {
      navigate('/verify-email', { replace: true });
    } else if (res?.requiresProfileCompletion) {
      navigate('/complete-profile', { replace: true });
    } else {
      navigate('/dashboard', { replace: true });
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loading) return;
    setError('');
    setInfoMsg('');
    setLoading(true);
    try {
      const res = await login({ email, password });
      navigateAfterLogin(res);
    } catch (err: any) {
      const detailText = String(err?.response?.data?.detail || '');
      if (err?.response?.status === 409 && detailText.includes('ACCOUNT_MIGRATION_REQUIRED')) {
        setMigrationOpen(true);
        setInfoMsg('Existing customer account detected. Verify your previous LogiFlows password once to preserve your shipment history.');
      } else if (err?.code) {
        setError(formatFirebaseAuthError(err, 'Invalid email or password.'));
      } else if (!err?.response) {
        setError(
          'Unable to reach the LogiFlows backend service. If it just woke up on Render Free, wait a few seconds and retry.',
        );
      } else {
        setError(formatApiError(err, 'Invalid email or password. Please try again.'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleSignIn = async () => {
    if (loading) return;
    setError('');
    setInfoMsg('');
    setLoading(true);
    try {
      const res = await loginWithGoogle();
      if (res.redirecting) return;
      navigateAfterLogin(res);
    } catch (err: any) {
      const detailText = String(err?.response?.data?.detail || '');
      if (err?.response?.status === 409 && detailText.includes('ACCOUNT_MIGRATION_REQUIRED')) {
        setMigrationOpen(true);
        setInfoMsg('An existing customer account matches this Google email. Verify your previous password once to link safely.');
      } else {
        setError(formatFirebaseAuthError(err, formatApiError(err, 'Google Sign-In failed.')));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleCompleteMigration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (migrationBusy || !legacyPassword) return;
    setMigrationBusy(true);
    setError('');
    try {
      const res = await migrateLegacyCustomer(legacyPassword);
      setMigrationOpen(false);
      navigateAfterLogin(res);
    } catch (err: any) {
      setError(formatApiError(err, 'Legacy password verification failed.'));
    } finally {
      setMigrationBusy(false);
    }
  };

  const setDemoCredentials = (demoEmail: string, demoPass: string) => {
    setEmail(demoEmail);
    setPassword(demoPass);
    setError('');
  };

  return (
    <div className="min-h-screen flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8 bg-slate-50">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link to="/" className="inline-flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-xl bg-[#030407] text-[#D4FF24] flex items-center justify-center shadow-xs">
            <Truck className="w-5 h-5" />
          </div>
          <span className="font-bold text-2xl text-slate-900 tracking-tight">LogiFlows Global Limited</span>
        </Link>
        <h2 className="mt-4 text-2xl font-bold tracking-tight text-slate-900">Sign in to your account</h2>
        <p className="mt-1.5 text-sm text-slate-500">
          Tamil Nadu Courier &amp; Fleet Operations ·{' '}
          <Link to="/register" className="font-semibold text-[#1558C9] hover:underline">
            Create customer account
          </Link>
        </p>

        {/* Subtle Tamil Nadu Logistics Network Motif */}
        <div
          aria-hidden="true"
          className="mt-5 mx-auto max-w-sm bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between gap-2 shadow-2xs"
        >
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
            <span className="w-6 h-6 rounded-md bg-blue-50 text-[#1558C9] flex items-center justify-center">
              <Package className="w-3.5 h-3.5" />
            </span>
            <span>Sivakasi</span>
          </div>
          <svg className="flex-1 h-4" viewBox="0 0 140 16" fill="none">
            <path d="M2 8 H138" stroke="#e2e8f0" strokeWidth="2" strokeLinecap="round" />
            <path
              d="M2 8 H138"
              stroke="#1558C9"
              strokeWidth="2"
              strokeLinecap="round"
              className="lf-transfer-flow"
            />
            <circle cx="70" cy="8" r="3" fill="#1558C9" />
          </svg>
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
            <span className="w-6 h-6 rounded-md bg-blue-50 text-[#1558C9] flex items-center justify-center">
              <Truck className="w-3.5 h-3.5" />
            </span>
            <span>Rajapalayam</span>
          </div>
        </div>
      </div>

      <div className="mt-6 sm:mx-auto sm:w-full sm:max-w-md lf-panel-enter">
        <div className="bg-white py-7 px-6 rounded-2xl sm:px-9 border border-slate-200 shadow-xs space-y-5">
          {error && (
            <div role="alert" className="p-3.5 rounded-xl bg-red-50 border border-red-200 flex items-center gap-2.5 text-xs text-red-700">
              <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
              <span>{error}</span>
            </div>
          )}
          {infoMsg && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">
              {infoMsg}
            </div>
          )}

          {firebaseEnabled && (
            <>
              <button
                type="button"
                disabled={loading}
                onClick={handleGoogleSignIn}
                className="w-full py-2.5 px-4 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-800 text-sm font-semibold flex items-center justify-center gap-2.5 transition cursor-pointer disabled:opacity-60"
              >
                <span className="w-5 h-5 rounded-full bg-[#EFF6FF] text-[#1558C9] font-bold text-xs flex items-center justify-center">G</span>
                <span>Continue with Google (Customers)</span>
              </button>

              <div className="relative flex items-center justify-center text-[11px] text-slate-400">
                <span className="h-px w-full bg-slate-200" />
                <span className="px-3 bg-white shrink-0 uppercase font-mono">or sign in with email</span>
                <span className="h-px w-full bg-slate-200" />
              </div>
            </>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
                Email Address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@logiflows.com"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm text-slate-900 focus:outline-none focus:bg-white focus:border-[#1558C9] transition-colors duration-150"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm text-slate-900 focus:outline-none focus:bg-white focus:border-[#1558C9] transition-colors duration-150"
                />
                <button
                  type="button"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 cursor-pointer"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-4 rounded-xl bg-[#1558C9] hover:bg-[#1044A3] text-white font-semibold text-sm shadow-xs transition-all duration-150 active:scale-[0.99] flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
            >
              <span>{loading ? 'Authenticating...' : 'Sign In'}</span>
              <ArrowRight className="w-4 h-4" />
            </button>

            <div className="flex items-center justify-between text-xs pt-0.5">
              <span className="text-slate-500">
                Customers via Firebase · Staff via Corporate Login
              </span>
              {authMode !== 'jwt' && (
                <Link to="/forgot-password" className="text-[#1558C9] hover:underline font-medium">
                  Forgot password?
                </Link>
              )}
            </div>
          </form>

          {/* 1-Click Role Presets (strictly excluded from production builds) */}
          {!import.meta.env.PROD && (import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEMO_CREDENTIALS === 'true') && (
            <div className="mt-6 pt-5 border-t border-slate-200">
              <p className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2.5 text-center">
                Quick Demo Credentials
              </p>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setDemoCredentials('superadmin@logiflows.com', 'Logi@123')}
                  className="p-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 font-medium text-slate-800 bg-slate-50 transition-colors text-left cursor-pointer"
                >
                  Super Admin
                </button>
                <button
                  type="button"
                  onClick={() => setDemoCredentials('orgadmin@logiflows.com', 'Logi@123')}
                  className="p-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 font-medium text-slate-800 bg-slate-50 transition-colors text-left cursor-pointer"
                >
                  Org Admin
                </button>
                <button
                  type="button"
                  onClick={() => setDemoCredentials('manager.mumbai@logiflows.com', 'Logi@123')}
                  className="p-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 font-medium text-slate-800 bg-slate-50 transition-colors text-left cursor-pointer"
                >
                  Branch Manager
                </button>
                <button
                  type="button"
                  onClick={() => setDemoCredentials('agent.rahul@logiflows.com', 'Logi@123')}
                  className="p-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 font-medium text-slate-800 bg-slate-50 transition-colors text-left cursor-pointer"
                >
                  Delivery Agent
                </button>
                <button
                  type="button"
                  onClick={() => setDemoCredentials('customer@example.com', 'Logi@123')}
                  className="col-span-2 p-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50/40 font-medium text-slate-800 bg-slate-50 transition-colors text-center cursor-pointer"
                >
                  Customer (Retail / Business)
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Ownership Verification Modal for Existing Legacy Customer Migration */}
      {migrationOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <form
            onSubmit={handleCompleteMigration}
            className="w-full max-w-md rounded-2xl bg-white border border-slate-200 p-6 shadow-xl space-y-4 text-xs"
          >
            <div className="flex items-center gap-2 text-[#1558C9] font-bold text-sm">
              <ShieldCheck className="w-5 h-5" />
              Verify Ownership to Link Existing Customer Account
            </div>
            <p className="text-slate-600">
              An existing customer account matches <strong>{email}</strong>. Enter your previous LogiFlows account password once to securely link Firebase Authentication while preserving your parcels and invoices.
            </p>
            <input
              type="password"
              required
              minLength={6}
              value={legacyPassword}
              onChange={(e) => setLegacyPassword(e.target.value)}
              placeholder="Previous LogiFlows account password"
              className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setMigrationOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={migrationBusy}
                className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold hover:bg-[#1044A3] disabled:opacity-50"
              >
                {migrationBusy ? 'Linking...' : 'Verify & Link Account'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
