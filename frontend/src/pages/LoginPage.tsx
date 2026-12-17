import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Truck, Lock, Mail, ArrowRight, AlertCircle, Package } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { formatApiError } from '../api/client';

export const LoginPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');
  const [loading, setLoading] = useState(false);

  const { login, authMode, sendPasswordReset } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setInfoMsg('');
    setLoading(true);
    try {
      await login({ email, password });
      navigate('/dashboard');
    } catch (err: any) {
      if (!err?.response) {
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

  const handleForgotPassword = async () => {
    if (!email.trim()) {
      setError('Enter your email address above first to receive a password reset link.');
      return;
    }
    setError('');
    setInfoMsg('');
    try {
      await sendPasswordReset(email);
      setInfoMsg('Password reset link sent to your email address via Firebase Authentication.');
    } catch (err: any) {
      setError(err?.message || 'Password reset failed.');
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
          <div className="w-10 h-10 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-xs">
            <Truck className="w-5 h-5" />
          </div>
          <span className="font-bold text-2xl text-slate-900 tracking-tight">LogiFlows Global Limited</span>
        </Link>
        <h2 className="mt-4 text-2xl font-bold tracking-tight text-slate-900">Sign in to your account</h2>
        <p className="mt-1.5 text-sm text-slate-500">
          Tamil Nadu Courier &amp; Fleet Operations ·{' '}
          <Link to="/register" className="font-semibold text-blue-600 hover:underline">
            Create customer account
          </Link>
        </p>

        {/* Subtle Tamil Nadu Logistics Network Motif (§15) */}
        <div
          aria-hidden="true"
          className="mt-5 mx-auto max-w-sm bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between gap-2 shadow-2xs"
        >
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
            <span className="w-6 h-6 rounded-md bg-blue-50 text-blue-600 flex items-center justify-center">
              <Package className="w-3.5 h-3.5" />
            </span>
            <span>Chennai</span>
          </div>
          <svg className="flex-1 h-4" viewBox="0 0 140 16" fill="none">
            <path d="M2 8 H138" stroke="#e2e8f0" strokeWidth="2" strokeLinecap="round" />
            <path
              d="M2 8 H138"
              stroke="#2563eb"
              strokeWidth="2"
              strokeLinecap="round"
              className="lf-transfer-flow"
            />
            <circle cx="70" cy="8" r="3" fill="#2563eb" />
          </svg>
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
            <span className="w-6 h-6 rounded-md bg-blue-50 text-blue-600 flex items-center justify-center">
              <Truck className="w-3.5 h-3.5" />
            </span>
            <span>Coimbatore</span>
          </div>
        </div>
      </div>

      <div className="mt-6 sm:mx-auto sm:w-full sm:max-w-md lf-panel-enter">
        <div className="bg-white py-7 px-6 rounded-2xl sm:px-9 border border-slate-200 shadow-xs">
          {error && (
            <div className="mb-5 p-3.5 rounded-xl bg-red-50 border border-red-200 flex items-center gap-2.5 text-xs text-red-700">
              <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
              <span>{error}</span>
            </div>
          )}
          {infoMsg && (
            <div className="mb-5 p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">
              {infoMsg}
            </div>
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
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm text-slate-900 focus:outline-none focus:bg-white focus:border-blue-500 transition-colors duration-150"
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
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm text-slate-900 focus:outline-none focus:bg-white focus:border-blue-500 transition-colors duration-150"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm shadow-xs transition-all duration-150 active:scale-[0.99] flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
            >
              <span>{loading ? 'Authenticating...' : 'Sign In'}</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            {authMode !== 'jwt' && (
              <div className="text-right">
                <button
                  type="button"
                  onClick={handleForgotPassword}
                  className="text-xs text-blue-600 hover:underline font-medium cursor-pointer"
                >
                  Forgot password?
                </button>
              </div>
            )}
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
    </div>
  );
};
