import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CheckCircle2, LogOut, MailCheck, RefreshCw, ShieldCheck, Truck } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { sendFirebaseEmailVerification, formatFirebaseAuthError } from '../services/firebaseAuth';

export const VerifyEmailPage: React.FC = () => {
  const { user, requiresEmailVerification, requiresProfileCompletion, refreshSession, logout } = useAuth();
  const navigate = useNavigate();

  const [cooldown, setCooldown] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!user) {
      navigate('/login', { replace: true });
      return;
    }
    if (!requiresEmailVerification) {
      navigate(requiresProfileCompletion ? '/complete-profile' : '/dashboard', { replace: true });
    }
  }, [user, requiresEmailVerification, requiresProfileCompletion, navigate]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [cooldown]);

  const handleResend = async () => {
    if (cooldown > 0 || busy) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await sendFirebaseEmailVerification();
      setCooldown(60);
      setMessage('A verification link has been sent to your email inbox. Check your spam folder if needed.');
    } catch (err: any) {
      setError(formatFirebaseAuthError(err, 'Unable to resend verification email right now.'));
    } finally {
      setBusy(false);
    }
  };

  const handleRefreshStatus = async () => {
    if (busy) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await refreshSession();
      if (res.emailVerified) {
        setMessage('Email verified! Redirecting to your customer workspace...');
        navigate(requiresProfileCompletion ? '/complete-profile' : '/dashboard', { replace: true });
      } else {
        setError('Email is not verified yet. Please click the verification link in your inbox first.');
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Could not refresh verification status.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center py-10 px-4 sm:px-6 bg-slate-50">
      <div className="sm:mx-auto sm:w-full sm:max-w-md space-y-6">
        <div className="text-center">
          <Link to="/" className="inline-flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-[#030407] text-[#D4FF24] flex items-center justify-center shadow-xs">
              <Truck className="w-5 h-5" />
            </div>
            <span className="font-bold text-2xl text-slate-900 tracking-tight">LogiFlows Global Limited</span>
          </Link>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-6 sm:p-8 shadow-xs space-y-5">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#EFF6FF] text-[#1558C9] flex items-center justify-center shrink-0">
              <MailCheck className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-900">Verify Your Email Address</h1>
              <p className="text-xs text-slate-600 mt-1">
                Signed in as <strong className="font-mono text-slate-900">{user?.email}</strong>. Verify your email before booking parcels or initiating payments.
              </p>
            </div>
          </div>

          {message && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
              <span>{message}</span>
            </div>
          )}

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
              {error}
            </div>
          )}

          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 text-xs text-slate-600 space-y-1">
            <div className="flex items-center gap-1.5 font-semibold text-slate-800">
              <ShieldCheck className="w-4 h-4 text-[#1558C9]" />
              Account Security Policy
            </div>
            <p>
              Parcel booking, billing invoices, and payment actions unlock automatically once your email verification is confirmed.
            </p>
          </div>

          <div className="space-y-2.5">
            <button
              type="button"
              disabled={busy}
              onClick={handleRefreshStatus}
              className="w-full py-2.5 px-4 rounded-xl bg-[#1558C9] hover:bg-[#1044A3] text-white text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-60 cursor-pointer"
            >
              <RefreshCw className={`w-4 h-4 ${busy ? 'animate-spin' : ''}`} />
              I&apos;ve Verified — Refresh Status
            </button>

            <button
              type="button"
              disabled={busy || cooldown > 0}
              onClick={handleResend}
              className="w-full py-2.5 px-4 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-800 text-xs font-semibold disabled:opacity-50 cursor-pointer"
            >
              {cooldown > 0 ? `Resend Available in ${cooldown}s` : 'Resend Verification Email'}
            </button>
          </div>

          <div className="pt-3 border-t border-slate-200 flex items-center justify-between text-xs">
            <button
              type="button"
              onClick={() => {
                logout();
                navigate('/login');
              }}
              className="text-slate-600 hover:text-slate-900 font-medium inline-flex items-center gap-1.5 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sign out / Switch account
            </button>
            <Link to="/tracking" className="text-[#1558C9] font-semibold hover:underline">
              Public Tracking →
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};
