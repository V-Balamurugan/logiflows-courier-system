import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Truck, Lock, Mail, User, Phone, Building2, ArrowRight, AlertCircle } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';

export const RegisterPage: React.FC = () => {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [defaultAddress, setDefaultAddress] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const { register } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      await register({
        full_name: fullName,
        email,
        password,
        phone,
        company_name: companyName,
        default_address: defaultAddress,
      });
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Registration failed. Please check inputs.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center py-12 sm:px-6 lg:px-8 bg-[var(--bg)]">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link to="/" className="inline-flex items-center gap-2">
          <div className="w-10 h-10 rounded-xl bg-[#B76E43] flex items-center justify-center text-white shadow-[1.5px_2px_0_#7C3E1D]">
            <Truck className="w-5 h-5" />
          </div>
          <span className="font-extrabold text-2xl text-[var(--ink)] tracking-tight font-mono">LogiFlows</span>
        </Link>
        <h2 className="mt-4 text-2xl font-bold tracking-tight text-[var(--ink)]">Create Customer Account</h2>
        <p className="mt-2 text-sm text-[var(--ink-muted)]">
          Already registered?{' '}
          <Link to="/login" className="font-semibold text-[var(--accent)] hover:underline">
            Sign in here
          </Link>
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-[var(--surface)] py-8 px-6 shadow-[2px_3px_0_var(--border-strong,#DDD3C5)] rounded-2xl sm:px-10 border border-[var(--border)]">
          {error && (
            <div className="mb-6 p-4 rounded-xl bg-rose-50/80 border border-rose-300 flex items-center gap-3 text-sm text-rose-800 shadow-[1px_1px_0_#FECDD3]">
              <AlertCircle className="w-5 h-5 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Full Name *</label>
              <div className="relative">
                <User className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Ramesh Patel"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm focus:ring-2 focus:ring-[var(--color-accent)] focus:border-[var(--color-accent)]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Email Address *</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="ramesh@company.com"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm focus:ring-2 focus:ring-[var(--color-accent)] focus:border-[var(--color-accent)]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Password *</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm focus:ring-2 focus:ring-[var(--color-accent)] focus:border-[var(--color-accent)]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Contact Phone</label>
              <div className="relative">
                <Phone className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91 98765 43210"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Company / Organization (Optional)</label>
              <div className="relative">
                <Building2 className="w-4 h-4 text-[var(--color-ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  placeholder="Acme Retail Goods"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase text-[var(--color-ink)] mb-1">Default Pickup Address</label>
              <textarea
                rows={2}
                value={defaultAddress}
                onChange={(e) => setDefaultAddress(e.target.value)}
                placeholder="Warehouse or office pickup address"
                className="w-full px-4 py-2.5 rounded-xl border border-[var(--color-line)] text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 px-4 rounded-xl bg-[#B76E43] hover:bg-[#A35D35] text-white font-bold text-sm shadow-[1.5px_2px_0_#7C3E1D] transition-transform active:translate-y-0.5 flex items-center justify-center gap-2 mt-4"
            >
              {loading ? 'Creating Account...' : 'Complete Registration'}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

