import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Truck, Lock, Mail, ArrowRight, AlertCircle } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';

export const LoginPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      await login({ email, password });
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Invalid email or password. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const setDemoCredentials = (demoEmail: string, demoPass: string) => {
    setEmail(demoEmail);
    setPassword(demoPass);
    setError('');
  };

  return (
    <div className="min-h-screen flex flex-col justify-center py-12 sm:px-6 lg:px-8 bg-[#F4EFE7] dark:bg-[#191A18]">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link to="/" className="inline-flex items-center gap-2">
          <div className="w-10 h-10 rounded-xl bg-[#B76E43] flex items-center justify-center text-white shadow-[1.5px_2px_0_#7C3E1D]">
            <Truck className="w-5 h-5" />
          </div>
          <span className="font-extrabold text-2xl text-[#25231F] dark:text-[#EFE6D6] tracking-tight font-mono">LogiFlows</span>
        </Link>
        <h2 className="mt-4 text-2xl font-bold tracking-tight text-[#25231F] dark:text-[#EFE6D6]">Sign in to your account</h2>
        <p className="mt-2 text-sm text-[#777168] dark:text-[#A3998B]">
          Or{' '}
          <Link to="/register" className="font-semibold text-[#B76E43] dark:text-[#D07A4F] hover:underline">
            create a new customer account
          </Link>
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-[#FBF8F2] dark:bg-[#232521] py-8 px-6 shadow-[2px_3px_0_var(--border-strong,#DDD3C5)] rounded-2xl sm:px-10 border border-[#DDD3C5] dark:border-[#342F28]">
          {error && (
            <div className="mb-6 p-4 rounded-xl bg-rose-50/80 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-800 flex items-center gap-3 text-sm text-rose-800 dark:text-rose-300 shadow-[1px_1px_0_#FECDD3]">
              <AlertCircle className="w-5 h-5 shrink-0 text-rose-600 dark:text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label className="block text-xs font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] mb-1">
                Email Address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#777168] dark:text-[#A3998B] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@logiflows.com"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] text-sm font-mono text-[#25231F] dark:text-[#EFE6D6] focus:outline-none focus:border-[#B76E43]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] mb-1">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#777168] dark:text-[#A3998B] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] text-sm font-mono text-[#25231F] dark:text-[#EFE6D6] focus:outline-none focus:border-[#B76E43]"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 px-4 rounded-xl bg-[#B76E43] hover:bg-[#A35D35] text-white font-bold text-sm shadow-[1.5px_2px_0_#7C3E1D] transition-transform active:translate-y-0.5 flex items-center justify-center gap-2"
            >
              {loading ? 'Authenticating...' : 'Sign In'}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          {/* 1-Click Role Presets */}
          <div className="mt-8 pt-6 border-t border-[#DDD3C5]/60 dark:border-[#342F28]">
            <p className="text-xs font-mono font-bold text-[#777168] dark:text-[#A3998B] uppercase tracking-wider mb-3 text-center">
              Quick 1-Click Demo Login:
            </p>
            <div className="grid grid-cols-2 gap-2 text-xs font-mono">
              <button
                type="button"
                onClick={() => setDemoCredentials('superadmin@logiflows.com', 'SuperAdmin@LogiFlows2026!')}
                className="p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] hover:border-red-400 font-medium text-[#25231F] dark:text-[#EFE6D6] bg-[#F4EFE7]/40 dark:bg-[#1D1F1B] transition-colors text-left"
              >
                👑 Super Admin
              </button>
              <button
                type="button"
                onClick={() => setDemoCredentials('orgadmin@logiflows.com', 'OrgAdmin@123')}
                className="p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] hover:border-[#B76E43] font-medium text-[#25231F] dark:text-[#EFE6D6] bg-[#F4EFE7]/40 dark:bg-[#1D1F1B] transition-colors text-left"
              >
                🏢 Org Admin
              </button>
              <button
                type="button"
                onClick={() => setDemoCredentials('manager.mumbai@logiflows.com', 'Manager@123')}
                className="p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] hover:border-cyan-400 font-medium text-[#25231F] dark:text-[#EFE6D6] bg-[#F4EFE7]/40 dark:bg-[#1D1F1B] transition-colors text-left"
              >
                📍 Branch Manager
              </button>
              <button
                type="button"
                onClick={() => setDemoCredentials('agent.rahul@logiflows.com', 'Agent@123')}
                className="p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] hover:border-teal-400 font-medium text-[#25231F] dark:text-[#EFE6D6] bg-[#F4EFE7]/40 dark:bg-[#1D1F1B] transition-colors text-left"
              >
                🛵 Delivery Agent
              </button>
              <button
                type="button"
                onClick={() => setDemoCredentials('customer@example.com', 'Customer@123')}
                className="col-span-2 p-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] hover:border-emerald-400 font-medium text-[#25231F] dark:text-[#EFE6D6] bg-[#F4EFE7]/40 dark:bg-[#1D1F1B] transition-colors text-center"
              >
                📦 Customer (Retail / Business)
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

