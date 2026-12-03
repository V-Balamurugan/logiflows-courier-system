import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { CheckCircle2, KeyRound, Truck } from 'lucide-react';
import { employeeApi } from '../api';

export const AcceptInvitePage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const initialToken = searchParams.get('token') || '';

  const [token, setToken] = useState(initialToken);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await employeeApi.acceptInvite({ invite_token: token.trim(), new_password: password });
      setStatusMsg(res.message || 'Password configured cleanly. You may now sign in.');
      setTimeout(() => navigate('/login'), 1800);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Invalid or expired invitation link.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center py-10 px-4 bg-slate-50">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center space-y-2">
        <Link to="/" className="inline-flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-xl bg-[#030407] text-[#D4FF24] flex items-center justify-center">
            <Truck className="w-5 h-5" />
          </div>
          <span className="font-bold text-xl text-slate-900">LogiFlows Global Limited</span>
        </Link>
        <h1 className="text-xl font-bold text-slate-900">Complete Account Activation</h1>
        <p className="text-xs text-slate-500">Set your individual password to verify your email and activate access.</p>
      </div>

      <div className="mt-6 sm:mx-auto sm:w-full sm:max-w-md bg-white p-6 rounded-2xl border border-slate-200 shadow-xs space-y-4">
        {statusMsg && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>{statusMsg}</span>
          </div>
        )}
        {error && (
          <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          <div>
            <label className="block font-semibold text-slate-600 mb-1">One-Time Invitation Token</label>
            <input
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste invitation token"
              className="w-full px-3 py-2 border rounded-xl font-mono"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">New Password (min 8 characters)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 border rounded-xl"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-600 mb-1">Confirm Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              className="w-full px-3 py-2 border rounded-xl"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white font-semibold flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <KeyRound className="w-4 h-4" />
            {submitting ? 'Activating Account...' : 'Activate Account & Set Password'}
          </button>
        </form>
      </div>
    </div>
  );
};
