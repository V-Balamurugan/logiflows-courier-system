import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Lock,
  PackageCheck,
  PenTool,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import { deliveryConfirmationApi } from '../api';
import { formatApiError } from '../api/client';

export const ReceiverConfirmDeliveryPage: React.FC = () => {
  const { token } = useParams<{ token: string }>();
  const [session, setSession] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);

  const [otpCode, setOtpCode] = useState('');
  const [recipientName, setRecipientName] = useState('');
  const [consentAccepted, setConsentAccepted] = useState(true);
  const [receipt, setReceipt] = useState<any>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const isDrawingRef = useRef(false);
  const [hasSignature, setHasSignature] = useState(false);

  const loadSession = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await deliveryConfirmationApi.getPublicSession(token);
      setSession(data);
      if (data.receiver_name && !recipientName) {
        setRecipientName(data.receiver_name);
      }
    } catch (err: any) {
      setErrorMsg(formatApiError(err, 'Delivery confirmation session not found or expired.'));
    } finally {
      setLoading(false);
    }
  }, [token, recipientName]);

  useEffect(() => {
    loadSession();
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  const getPointerPos = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((e.clientX - rect.left) / rect.width) * canvas.width,
      y: ((e.clientY - rect.top) / rect.height) * canvas.height,
    };
  };

  const startDraw = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    canvas.setPointerCapture(e.pointerId);
    const { x, y } = getPointerPos(e);
    ctx.strokeStyle = '#030407';
    ctx.lineWidth = 2.5;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(x, y);
    isDrawingRef.current = true;
    setHasSignature(true);
  };

  const moveDraw = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!isDrawingRef.current || !canvasRef.current) return;
    const ctx = canvasRef.current.getContext('2d');
    if (!ctx) return;
    const { x, y } = getPointerPos(e);
    ctx.lineTo(x, y);
    ctx.stroke();
  };

  const endDraw = () => {
    isDrawingRef.current = false;
  };

  const clearSignature = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    setHasSignature(false);
  };

  const handleResend = async () => {
    if (!token) return;
    setResending(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await deliveryConfirmationApi.resendOtp(token);
      setSuccessMsg('A new 6-digit verification code has been sent to your registered contact.');
      await loadSession();
    } catch (err: any) {
      setErrorMsg(formatApiError(err, 'Unable to resend OTP yet. Please wait and try again.'));
    } finally {
      setResending(false);
    }
  };

  const handleConfirmSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setErrorMsg(null);
    if (otpCode.trim().length !== 6) {
      setErrorMsg('Please enter the 6-digit OTP verification code.');
      return;
    }
    if (!recipientName.trim()) {
      setErrorMsg('Please enter receiver name.');
      return;
    }
    if (!consentAccepted) {
      setErrorMsg('Please acknowledge physical receipt of the parcel.');
      return;
    }
    if (!hasSignature || !canvasRef.current) {
      setErrorMsg('Please sign in the receiver signature box.');
      return;
    }

    setSubmitting(true);
    try {
      const sigData = canvasRef.current.toDataURL('image/png');
      const res = await deliveryConfirmationApi.verifyAndCompletePublic(token, {
        otp_code: otpCode.trim(),
        recipient_name: recipientName.trim(),
        signature_data: sigData,
      });
      setReceipt(res);
      setSuccessMsg('Delivery confirmed successfully!');
      await loadSession();
    } catch (err: any) {
      setErrorMsg(formatApiError(err, 'OTP verification failed. Check the code and try again.'));
      await loadSession();
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-6">
        <div className="text-center space-y-2">
          <div className="w-8 h-8 border-2 border-[#1558C9] border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs font-medium text-slate-500">Loading delivery confirmation...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-lg mx-auto px-4 py-10 space-y-6">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 space-y-5">
        <div className="flex items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-[#1558C9]/10 flex items-center justify-center">
              <PackageCheck className="w-5 h-5 text-[#1558C9]" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-900">Confirm Parcel Delivery</h1>
              <p className="text-xs text-slate-500">LogiFlows Secure Receiver Verification</p>
            </div>
          </div>
          {session && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-mono font-semibold bg-slate-100 text-slate-700">
              {session.tracking_number}
            </span>
          )}
        </div>

        {errorMsg && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}
        {successMsg && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-start gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{successMsg}</span>
          </div>
        )}

        {session && (
          <div className="grid grid-cols-2 gap-3 p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs">
            <div>
              <span className="text-[10px] uppercase font-bold text-slate-500 block">Route</span>
              <span className="font-semibold text-slate-900">
                {session.sender_city} → {session.receiver_city}
              </span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-bold text-slate-500 block">OTP Sent To</span>
              <span className="font-semibold text-slate-900">{session.sent_to}</span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-bold text-slate-500 block">Weight</span>
              <span className="font-semibold text-slate-900">{session.weight_kg} kg</span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-bold text-slate-500 block">Delivery Partner</span>
              <span className="font-semibold text-slate-900">{session.agent_first_name || 'Assigned Agent'}</span>
            </div>
          </div>
        )}

        {session?.already_completed || receipt ? (
          <div className="p-5 rounded-xl bg-emerald-50 border border-emerald-200 text-center space-y-2">
            <ShieldCheck className="w-10 h-10 text-emerald-600 mx-auto" />
            <h2 className="text-base font-bold text-emerald-900">Delivery Confirmed & Completed</h2>
            <p className="text-xs text-emerald-700">
              Parcel <span className="font-mono font-bold">{session?.tracking_number}</span> was verified via 6-digit OTP and digital acknowledgment signature.
            </p>
            <Link
              to={`/tracking?number=${encodeURIComponent(session?.tracking_number || '')}`}
              className="inline-block mt-2 px-4 py-2 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800"
            >
              View Delivery Status
            </Link>
          </div>
        ) : session?.is_locked ? (
          <div className="p-5 rounded-xl bg-rose-50 border border-rose-200 text-center space-y-2">
            <Lock className="w-8 h-8 text-rose-600 mx-auto" />
            <h2 className="text-sm font-bold text-rose-900">Verification Session Locked</h2>
            <p className="text-xs text-rose-700">
              Too many invalid OTP attempts. Please ask your delivery partner or branch coordinator for assistance.
            </p>
          </div>
        ) : session ? (
          <form onSubmit={handleConfirmSubmit} className="space-y-4">
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-semibold text-slate-700">
                  6-Digit Receiver OTP Verification Code
                </label>
                <button
                  type="button"
                  onClick={handleResend}
                  disabled={resending || (session.resend_available_in_seconds > 0)}
                  className="text-[11px] font-semibold text-[#1558C9] hover:underline disabled:text-slate-400 inline-flex items-center gap-1 cursor-pointer"
                >
                  <RefreshCw className="w-3 h-3" />
                  {session.resend_available_in_seconds > 0
                    ? `Resend in ${session.resend_available_in_seconds}s`
                    : resending
                      ? 'Sending...'
                      : 'Resend OTP'}
                </button>
              </div>
              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="Enter 6-digit OTP"
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 font-mono text-lg tracking-widest text-center focus:outline-none focus:border-[#1558C9]"
                required
              />
              <p className="text-[11px] text-slate-500 mt-1">
                Remaining attempts: {Math.max(0, (session.max_attempts || 5) - (session.failed_attempts || 0))} of {session.max_attempts || 5}
              </p>
            </div>

            <div>
              <label className="text-xs font-semibold text-slate-700 block mb-1">
                Receiver Full Name
              </label>
              <input
                type="text"
                value={recipientName}
                onChange={(e) => setRecipientName(e.target.value)}
                placeholder="Enter receiver full name"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-300 text-sm focus:outline-none focus:border-[#1558C9]"
                required
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
                  <PenTool className="w-3.5 h-3.5 text-[#1558C9]" />
                  Digital Signature (Touchscreen / Mouse / Stylus)
                </label>
                <button
                  type="button"
                  onClick={clearSignature}
                  className="text-[11px] text-slate-600 hover:text-slate-900 inline-flex items-center gap-1 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" /> Clear Signature
                </button>
              </div>
              <div className="border border-slate-300 rounded-xl bg-slate-50 overflow-hidden">
                <canvas
                  ref={canvasRef}
                  width={420}
                  height={160}
                  onPointerDown={startDraw}
                  onPointerMove={moveDraw}
                  onPointerUp={endDraw}
                  onPointerLeave={endDraw}
                  style={{ touchAction: 'none' }}
                  className="w-full h-36 bg-white cursor-crosshair block"
                />
              </div>
            </div>

            <label className="flex items-start gap-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={consentAccepted}
                onChange={(e) => setConsentAccepted(e.target.checked)}
                className="mt-0.5 rounded border-slate-300"
              />
              <span>
                I confirm that I have received parcel{' '}
                <strong className="font-mono text-slate-900">{session.tracking_number}</strong> in good condition.
              </span>
            </label>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-3 rounded-xl bg-[#1558C9] hover:bg-blue-700 text-white font-semibold text-sm transition-colors cursor-pointer disabled:opacity-60"
            >
              {submitting ? 'Verifying & Confirming...' : 'Confirm Receipt'}
            </button>
          </form>
        ) : null}
      </div>
    </div>
  );
};
