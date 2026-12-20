import React, { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { 
  Download, 
  ShieldCheck, 
  CheckCircle2, 
  AlertTriangle, 
  Compass,
  Edit3
} from 'lucide-react';
import { parcelApi, custodyApi, financeApi, gpfdDispatchApi, mlApi, orchestrationApi } from '../api';
import { formatApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { Parcel, CustodyChainVerification, MLShipmentPrediction } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { RiskBadge } from '../components/RiskBadge';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { Modal } from '../components/Modal';
import { ShipmentLifecycle } from '../components/ShipmentLifecycle';
import { ShipmentJourneyCard } from '../components/ShipmentJourneyCard';
import { ConsignmentIntelligenceTabs, ConsignmentTabId } from '../components/consignment/ConsignmentIntelligenceTabs';

export const ParcelDetailPage: React.FC = () => {
  const { trackingNumber } = useParams<{ trackingNumber: string }>();
  const { user } = useAuth();
  const canManageDispatch = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(user?.role || '');
  const [parcel, setParcel] = useState<Parcel | null>(null);
  const [pickupStatus, setPickupStatus] = useState<any>(null);
  const [mlPrediction, setMlPrediction] = useState<MLShipmentPrediction | null>(null);
  const [recalcBusy, setRecalcBusy] = useState(false);
  const [financeMsg, setFinanceMsg] = useState<string | null>(null);
  const [financeBusy, setFinanceBusy] = useState(false);
  const [issuedPickupOtp, setIssuedPickupOtp] = useState<string | null>(null);
  const [ieloeBusy, setIeloeBusy] = useState(false);
  const [labelFormat, setLabelFormat] = useState<'a4' | 'thermal'>('a4');
  const [intelligence, setIntelligence] = useState<any>(null);
  const [intelTab, setIntelTab] = useState<ConsignmentTabId>('overview');
  const [_custodyLogs, setCustodyLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Custody Chain Verification State
  const [chainData, setChainData] = useState<CustodyChainVerification | null>(null);
  const [showChainModal, setShowChainModal] = useState(false);
  const [verifyingChain, setVerifyingChain] = useState(false);
  const [chainError, setChainError] = useState<string | null>(null);

  // Manual Booking Review & Branch Plan State
  const [reviewOpen, setReviewOpen] = useState(false);
  const [reviewRecs, setReviewRecs] = useState<any>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewSaving, setReviewSaving] = useState(false);
  const [reviewForm, setReviewForm] = useState({
    origin_branch_id: '',
    dest_branch_id: '',
    origin_hub_id: '',
    dest_hub_id: '',
    notes: '',
  });

  // Eligible Pre-Pickup Order Edit Modal State
  const [editOrderOpen, setEditOrderOpen] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editSuccess, setEditSuccess] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({
    receiver_name: '',
    receiver_phone: '',
    receiver_address: '',
    receiver_city: '',
    receiver_state: '',
    receiver_pincode: '',
    notes: '',
  });

  useEffect(() => {
    const loadParcel = async () => {
      if (!trackingNumber) return;
      setLoading(true);
      try {
        const pData = await parcelApi.get(trackingNumber);
        setParcel(pData);
        parcelApi
          .getIntelligence?.(trackingNumber)
          .then((intel) => setIntelligence(intel))
          .catch(() => setIntelligence(null));
        gpfdDispatchApi
          .getParcelPickupStatus(trackingNumber)
          .then((ps) => setPickupStatus(ps))
          .catch(() => setPickupStatus(null));
        try {
          const cData = await custodyApi.getHistory(trackingNumber);
          setCustodyLogs(cData);
        } catch {
          // Internal custody logs are staff-only; graceful fallback for customers
          setCustodyLogs([]);
        }
        if (user?.role && user.role !== 'CUSTOMER' && mlApi?.getShipmentPrediction) {
          mlApi
            .getShipmentPrediction(trackingNumber)
            .then((pr) => setMlPrediction(pr))
            .catch(() => setMlPrediction(null));
        }
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    loadParcel();
  }, [trackingNumber]);

  const handleDownloadPdf = async () => {
    if (!trackingNumber) return;
    try {
      await parcelApi.downloadLabel(trackingNumber, labelFormat);
    } catch {
      alert('Error downloading PDF label');
    }
  };

  const openReviewModal = async () => {
    if (!parcel || !trackingNumber) return;
    setReviewError(null);
    setReviewForm({
      origin_branch_id: String(parcel.origin_branch_id || ''),
      dest_branch_id: String(parcel.dest_branch_id || ''),
      origin_hub_id: parcel.origin_hub_id ? String(parcel.origin_hub_id) : '',
      dest_hub_id: parcel.dest_hub_id ? String(parcel.dest_hub_id) : '',
      notes: parcel.review_notes || '',
    });
    setReviewOpen(true);
    try {
      const recs = await parcelApi.getBranchRecommendations(trackingNumber);
      setReviewRecs(recs);
    } catch {
      setReviewRecs(null);
    }
  };

  const handleSubmitReview = async (action: 'APPROVE' | 'REQUEST_CORRECTION' | 'REJECT') => {
    if (!trackingNumber) return;
    setReviewSaving(true);
    setReviewError(null);
    try {
      const updated = await parcelApi.review(trackingNumber, {
        action,
        origin_branch_id: reviewForm.origin_branch_id ? Number(reviewForm.origin_branch_id) : undefined,
        dest_branch_id: reviewForm.dest_branch_id ? Number(reviewForm.dest_branch_id) : undefined,
        origin_hub_id: reviewForm.origin_hub_id ? Number(reviewForm.origin_hub_id) : undefined,
        dest_hub_id: reviewForm.dest_hub_id ? Number(reviewForm.dest_hub_id) : undefined,
        confirm_shipment_plan: action === 'APPROVE',
        notes: reviewForm.notes || undefined,
      });
      setParcel(updated);
      setReviewOpen(false);
      setEditSuccess(`Booking review (${action}) saved cleanly by ${updated.approved_by_name || updated.reviewed_by_name || 'Manager'}.`);
    } catch (err: any) {
      setReviewError(formatApiError(err, 'Failed to submit booking review.'));
    } finally {
      setReviewSaving(false);
    }
  };

  const openEditOrderModal = () => {
    if (!parcel) return;
    setEditError(null);
    setEditForm({
      receiver_name: parcel.receiver_name || '',
      receiver_phone: parcel.receiver_phone || '',
      receiver_address: parcel.receiver_address || '',
      receiver_city: parcel.receiver_city || '',
      receiver_state: parcel.receiver_state || 'Tamil Nadu',
      receiver_pincode: parcel.receiver_pincode || '',
      notes: parcel.notes || '',
    });
    setEditOrderOpen(true);
  };

  const handleSaveOrderEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trackingNumber) return;
    setEditError(null);
    try {
      const updated = await parcelApi.update(trackingNumber, editForm);
      setParcel(updated);
      setEditOrderOpen(false);
      setEditSuccess('Consignment delivery details updated cleanly before pickup.');
    } catch (err: any) {
      setEditError(err?.response?.data?.detail || 'Order cannot be modified after pickup or dispatch.');
    }
  };

  const handleVerifyChain = async () => {
    if (!trackingNumber) return;
    setVerifyingChain(true);
    setChainError(null);
    try {
      const res = await custodyApi.verifyChain(trackingNumber);
      setChainData(res);
      setShowChainModal(true);
    } catch (err: any) {
      setChainError(err.response?.data?.detail || 'Failed to verify cryptographic custody chain.');
      setShowChainModal(true);
    } finally {
      setVerifyingChain(false);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-80 space-y-3">
        <div className="w-8 h-8 border-3 border-[var(--accent)] border-t-transparent rounded-full animate-spin"></div>
        <p className="text-xs font-mono text-[var(--ink-muted)] uppercase">Loading Consignment Audit Record...</p>
      </div>
    );
  }

  if (!parcel) {
    return (
      <div className="text-center py-16 space-y-4 font-mono">
        <h2 className="text-lg font-bold text-[var(--ink)]">Shipment Consignment Not Found</h2>
        <Link to="/parcels" className="text-xs text-[var(--accent)] font-semibold underline">
          ← Back to Consignments Registry
        </Link>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title={parcel.tracking_number}
        subtitle={`${parcel.company_name || 'LogiFlows Carrier'} · Manifested on ${new Date(parcel.booking_date).toLocaleDateString()} · ${parcel.service_type} Service Tier`}
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Parcels', path: '/parcels' },
          { label: 'Consignment Detail' },
        ]}
        badge={<StatusBadge status={parcel.delivery_status} size="sm" />}
        actions={
          <>
            {canManageDispatch && ['BOOKED', 'PICKUP_SCHEDULED', 'PICKUP_FAILED'].includes(parcel.delivery_status) && (
              <button
                type="button"
                onClick={openReviewModal}
                className="px-3.5 py-2 rounded-xl bg-[#030407] hover:bg-slate-900 text-[#D4FF24] text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>Review Booking &amp; Plan</span>
              </button>
            )}
            {(parcel.delivery_status === 'BOOKED' || parcel.delivery_status === 'PICKUP_SCHEDULED') && (
              <button
                type="button"
                onClick={openEditOrderModal}
                className="px-3.5 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-xs font-mono font-semibold text-[#1558C9] flex items-center gap-1.5 transition-colors cursor-pointer"
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                <Edit3 className="w-4 h-4" />
                <span>Edit Order</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleVerifyChain}
              disabled={verifyingChain}
              className="px-3.5 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-xs font-mono font-semibold text-[var(--ink)] flex items-center gap-1.5 transition-colors cursor-pointer"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <ShieldCheck className="w-4 h-4 text-[var(--accent-2)]" />
              <span>{verifyingChain ? 'Verifying Chain...' : 'Verify Custody Chain'}</span>
            </button>

            <div className="inline-flex items-center gap-1.5">
              <select
                aria-label="Shipping Label Format"
                value={labelFormat}
                onChange={(e) => setLabelFormat(e.target.value as 'a4' | 'thermal')}
                className="px-2.5 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-xs font-mono"
              >
                <option value="a4">A4 PDF</option>
                <option value="thermal">4x6 Thermal</option>
              </select>
              <button
                type="button"
                onClick={handleDownloadPdf}
                className="px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                <Download className="w-4 h-4" />
                <span>Download Label (PDF)</span>
              </button>
            </div>
          </>
        }
      />

      {/* Animated Shipment Lifecycle (§18) */}
      {editSuccess && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between">
          <span>{editSuccess}</span>
          <button type="button" onClick={() => setEditSuccess(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}
      <ShipmentLifecycle parcel={parcel} />

      {/* Company, Branches, Approver & Assigned Personnel Identification (§5, §10) */}
      <div className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <div>
          <span className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Courier Company</span>
          <p className="font-semibold text-[var(--ink)]">{parcel.company_name || 'Assigned Carrier'}</p>
          <p className="text-[11px] font-mono text-[var(--ink-muted)]">Review: {parcel.review_status || 'PENDING_REVIEW'}</p>
        </div>
        <div>
          <span className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Confirmed Branch Plan</span>
          <p className="font-semibold text-[var(--ink)]">
            {parcel.origin_branch_name || `Origin #${parcel.origin_branch_id}`} →{' '}
            {parcel.dest_branch_name || `Dest #${parcel.dest_branch_id}`}
          </p>
          <p className="text-[11px] text-[var(--ink-muted)]">
            {parcel.shipment_plan_confirmed ? 'Plan Confirmed' : 'Awaiting Plan Confirmation'}
          </p>
        </div>
        <div>
          <span className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Assigned Agent &amp; Vehicle</span>
          <p className="font-semibold text-[var(--ink)]">
            {parcel.assigned_agent_name
              ? `${parcel.assigned_agent_name}${parcel.assigned_agent_employee_code ? ` (${parcel.assigned_agent_employee_code})` : ''}`
              : 'Unassigned'}
          </p>
          <p className="text-[11px] font-mono text-[var(--ink-muted)]">
            {parcel.assigned_vehicle_number ? `Vehicle: ${parcel.assigned_vehicle_number}` : 'No vehicle bound'}
          </p>
        </div>
        <div>
          <span className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Approved / Reviewed By</span>
          <p className="font-semibold text-[var(--ink)]">
            {parcel.approved_by_name || parcel.reviewed_by_name
              ? `${parcel.approved_by_name || parcel.reviewed_by_name}${
                  parcel.approved_by_employee_code || parcel.reviewed_by_employee_code
                    ? ` (${parcel.approved_by_employee_code || parcel.reviewed_by_employee_code})`
                    : ''
                }`
              : 'Pending Manager Review'}
          </p>
        </div>
      </div>

      {pickupStatus && (
        <div
          className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-4 sm:p-5 space-y-2.5 text-xs"
          style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-mono font-bold text-[#1558C9]">
              <Compass className="w-4 h-4" />
              <span>Pickup Progress: {pickupStatus.customer_message}</span>
            </div>
            {pickupStatus.dispatch_status && (
              <StatusBadge status={pickupStatus.dispatch_status} size="sm" />
            )}
          </div>
          {pickupStatus.assigned_agent && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-[var(--border)] text-slate-700 font-mono">
              <span>Agent: {pickupStatus.assigned_agent.agent_name}</span>
              <span>Contact: {pickupStatus.assigned_agent.agent_phone || 'Unavailable'}</span>
              <span>
                Last GPS:{' '}
                {pickupStatus.assigned_agent.last_location_update_ist || 'Awaiting live location'}
                {pickupStatus.assigned_agent.gps_stale ? ' (Stale)' : ''}
              </span>
            </div>
          )}
          {['BOOKED', 'PICKUP_SCHEDULED'].includes(parcel.delivery_status) && (
            <div className="pt-2 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] font-mono text-slate-700">
                Sender Pickup OTP:{' '}
                {issuedPickupOtp ? (
                  <strong className="px-2 py-0.5 rounded bg-[#030407] text-[#D4FF24] tracking-widest">
                    {issuedPickupOtp}
                  </strong>
                ) : (
                  <span>Issued privately to sender upon booking</span>
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                {(user?.role === 'CUSTOMER' || canManageDispatch) && (
                  <button
                    type="button"
                    disabled={ieloeBusy}
                    onClick={async () => {
                      setIeloeBusy(true);
                      try {
                        const res = await orchestrationApi.issuePickupOtp(parcel.tracking_number);
                        if (res.pickup_otp) setIssuedPickupOtp(res.pickup_otp);
                      } finally {
                        setIeloeBusy(false);
                      }
                    }}
                    className="px-3 py-1 rounded-lg bg-[#030407] text-[#D4FF24] text-[11px] font-semibold cursor-pointer"
                  >
                    {ieloeBusy ? 'Generating...' : 'Reveal / Re-issue Pickup OTP'}
                  </button>
                )}
                {canManageDispatch && (
                  <button
                    type="button"
                    disabled={ieloeBusy}
                    onClick={async () => {
                      setIeloeBusy(true);
                      try {
                        await orchestrationApi.replanJourney(parcel.tracking_number, {
                          reason: 'Manager triggered remaining journey optimization',
                          objective: 'EARLIEST_ARRIVAL',
                        });
                        setEditSuccess('Remaining shipment journey replanned with preserved custody history.');
                      } finally {
                        setIeloeBusy(false);
                      }
                    }}
                    className="px-3 py-1 rounded-lg border border-blue-300 bg-blue-50 text-blue-800 text-[11px] font-semibold cursor-pointer"
                  >
                    Replan Remaining Route
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {mlPrediction && user?.role !== 'CUSTOMER' && (
        <div
          className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-4 sm:p-5 space-y-3 text-xs"
          style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-mono font-bold uppercase text-[#1558C9]">
                Intelligent ETA &amp; Delay Assessment
              </span>
              <RiskBadge level={mlPrediction.risk_level} probability={mlPrediction.delay_probability} />
              <span className="font-mono text-[10px] text-[var(--ink-muted)]">
                {mlPrediction.prediction_source} ({mlPrediction.model_version})
              </span>
            </div>
            <button
              type="button"
              disabled={recalcBusy}
              onClick={async () => {
                if (!trackingNumber) return;
                setRecalcBusy(true);
                try {
                  setMlPrediction(await mlApi.recalculateShipmentPrediction(trackingNumber));
                } finally {
                  setRecalcBusy(false);
                }
              }}
              className="px-2.5 py-1 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] hover:bg-slate-100 font-mono text-[11px] font-semibold cursor-pointer disabled:opacity-50"
            >
              {recalcBusy ? 'Updating...' : 'Recalculate ETA'}
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 font-mono">
            <div>
              <span className="text-[10px] text-[var(--ink-muted)] uppercase block">Remaining Duration</span>
              <strong>~{Math.round(mlPrediction.predicted_duration_minutes)} min</strong>
            </div>
            <div>
              <span className="text-[10px] text-[var(--ink-muted)] uppercase block">
                {Math.round(mlPrediction.confidence_level * 100)}% Delivery Window
              </span>
              <strong>
                {mlPrediction.uncertainty_low_at
                  ? `${new Date(mlPrediction.uncertainty_low_at).toLocaleTimeString()} – ${new Date(mlPrediction.uncertainty_high_at || mlPrediction.uncertainty_low_at).toLocaleTimeString()}`
                  : 'Completed'}
              </strong>
            </div>
            <div>
              <span className="text-[10px] text-[var(--ink-muted)] uppercase block">Recommended Action</span>
              <span>{mlPrediction.recommended_action || 'Monitor normal corridor progression.'}</span>
            </div>
          </div>
        </div>
      )}

      {/* Shipper, Consignee & QR Code Card */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* QR Code and Key specs */}
        <div
          className="md:col-span-4 rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-5 flex flex-col justify-between"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div>
            <span className="font-mono text-[10px] uppercase font-bold text-[var(--ink-muted)] tracking-wider">
              Cryptographic Barcode
            </span>
            <div className="mt-3 flex items-center justify-center p-3 rounded-xl bg-[var(--color-surface)] border border-[var(--border)]">
              {parcel.qr_code_data ? (
                <img
                  src={parcel.qr_code_data}
                  alt={`QR Code ${parcel.tracking_number}`}
                  className="w-32 h-32 rounded-lg"
                />
              ) : (
                <div className="w-32 h-32 rounded-lg bg-gray-100 flex items-center justify-center text-xs text-gray-400 font-mono">
                  No Barcode
                </div>
              )}
            </div>
            <p className="font-mono text-[11px] text-center text-[var(--ink-muted)] mt-2">
              Scan with mobile terminal at each custody handover
            </p>
          </div>

          <div className="mt-4 pt-3 border-t border-[var(--border)] space-y-2 text-xs font-mono">
            <div className="flex justify-between">
              <span className="text-[var(--ink-muted)]">Total Fee:</span>
              <span className="font-bold text-[var(--accent-2)]">₹{parcel.total_charge}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[var(--ink-muted)]">GST (CGST+SGST/IGST):</span>
              <span>₹{parcel.tax_amount}</span>
            </div>
            {parcel.is_cod && Number(parcel.cod_amount || 0) > 0 && (
              <div className="flex justify-between text-amber-800">
                <span>Merchant COD Due:</span>
                <span className="font-bold">₹{parcel.cod_amount}</span>
              </div>
            )}
            <div className="flex justify-between">
              <span className="text-[var(--ink-muted)]">Payment:</span>
              <span className="font-semibold text-[var(--ink)]">
                {parcel.payment_status} ({parcel.payment_method || parcel.payment_method_preference || 'ONLINE'})
              </span>
            </div>
            {financeMsg && (
              <div className="p-2 rounded-lg bg-blue-50 text-blue-900 text-[11px]">{financeMsg}</div>
            )}
            <div className="pt-1 flex flex-wrap gap-1.5">
              {parcel.payment_status !== 'PAID' && parcel.payment_status !== 'REFUNDED' && (
                <button
                  type="button"
                  disabled={financeBusy}
                  onClick={async () => {
                    setFinanceBusy(true);
                    setFinanceMsg(null);
                    try {
                      const ord = await financeApi.createPaymentOrder({
                        parcel_id: parcel.id,
                        quotation_id: parcel.quotation_id,
                        payment_method: parcel.payment_method_preference || 'UPI',
                      });
                      const cap = await financeApi.verifyPayment(ord.id, { simulate_outcome: 'CAPTURED' });
                      setFinanceMsg(`Payment ${cap.payment_ref} captured.`);
                      setParcel(await parcelApi.get(parcel.tracking_number));
                    } catch (err: any) {
                      setFinanceMsg(formatApiError(err, 'Sandbox payment verification failed.'));
                    } finally {
                      setFinanceBusy(false);
                    }
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-[#1558C9] text-white font-semibold cursor-pointer disabled:opacity-50"
                >
                  Pay Now (Sandbox)
                </button>
              )}
              <button
                type="button"
                disabled={financeBusy}
                onClick={async () => {
                  setFinanceBusy(true);
                  try {
                    const inv = await financeApi.ensureInvoiceForParcel(parcel.id);
                    await financeApi.downloadInvoicePdf(inv.id, inv.invoice_number);
                    setFinanceMsg(`Downloaded ${inv.invoice_number}.pdf`);
                  } catch (err: any) {
                    setFinanceMsg(formatApiError(err, 'Failed to download GST invoice PDF.'));
                  } finally {
                    setFinanceBusy(false);
                  }
                }}
                className="px-2.5 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
              >
                <Download className="w-3 h-3" />
                Invoice PDF
              </button>
              {parcel.payment_status === 'PAID' && (
                <button
                  type="button"
                  disabled={financeBusy}
                  onClick={async () => {
                    setFinanceBusy(true);
                    try {
                      const rfd = await financeApi.requestRefund({
                        parcel_id: parcel.id,
                        requested_amount: Number(parcel.total_charge),
                        reason: 'Customer requested refund review',
                        trigger_type: 'MANUAL',
                      });
                      setFinanceMsg(`Refund ${rfd.refund_ref} (${rfd.status}) submitted.`);
                    } catch (err: any) {
                      setFinanceMsg(formatApiError(err, 'Refund request failed.'));
                    } finally {
                      setFinanceBusy(false);
                    }
                  }}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-slate-700 font-semibold cursor-pointer disabled:opacity-50"
                >
                  Request Refund
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Sender and Receiver */}
        <div
          className="md:col-span-8 rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-5 space-y-4"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Origin Sender */}
            <div className="p-4 rounded-xl bg-[var(--bg)] border border-[var(--border)] space-y-1 text-xs font-mono">
              <span className="text-[10px] uppercase font-bold text-[var(--accent)]">Shipper (Origin)</span>
              <p className="font-bold text-[var(--ink)] text-sm">{parcel.sender_name}</p>
              <p className="text-[var(--ink-muted)] leading-snug">{parcel.sender_address}</p>
              <p className="text-[var(--ink)]">{parcel.sender_city}, {parcel.sender_state} - {parcel.sender_pincode}</p>
              <p className="text-[var(--ink-subtle)] pt-1">Tel: {parcel.sender_phone}</p>
            </div>

            {/* Consignee Destination */}
            <div className="p-4 rounded-xl bg-[var(--bg)] border border-[var(--border)] space-y-1 text-xs font-mono">
              <span className="text-[10px] uppercase font-bold text-[var(--status-info)]">Consignee (Destination)</span>
              <p className="font-bold text-[var(--ink)] text-sm">{parcel.receiver_name}</p>
              <p className="text-[var(--ink-muted)] leading-snug">{parcel.receiver_address}</p>
              <p className="text-[var(--ink)]">{parcel.receiver_city}, {parcel.receiver_state} - {parcel.receiver_pincode}</p>
              <p className="text-[var(--ink-subtle)] pt-1">Tel: {parcel.receiver_phone}</p>
            </div>
          </div>

          {/* Consignment Dimension Specs */}
          <div>
            <span className="font-mono text-[10px] uppercase font-bold text-[var(--ink-muted)] tracking-wider">
              Consignment Specs
            </span>
            <div className="grid grid-cols-3 gap-3 text-xs font-mono mt-1.5">
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <span className="text-[10px] uppercase text-[var(--ink-muted)]">Dead Weight</span>
                <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{parcel.weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <span className="text-[10px] uppercase text-[var(--ink-muted)]">Volumetric</span>
                <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{parcel.volumetric_weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <span className="text-[10px] uppercase text-[var(--ink-muted)]">Dimensions</span>
                <p className="text-sm font-bold text-[var(--ink)] mt-0.5">
                  {parcel.length_cm}x{parcel.width_cm}x{parcel.height_cm} cm
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Multi-Leg ShipmentJourney & Dispatcher Progression */}
      {trackingNumber && (
        <ShipmentJourneyCard
          trackingNumber={trackingNumber}
          isPublic={false}
          canManageDispatch={canManageDispatch}
          onStatusChanged={() => {
            parcelApi.get(trackingNumber).then(setParcel).catch(() => {});
          }}
        />
      )}

      {/* Consignment Intelligence Tabs & Extended Operations Links */}
      {intelligence && (
        <ConsignmentIntelligenceTabs
          intelligence={intelligence}
          activeTab={intelTab}
          onChangeTab={setIntelTab}
          onVerifyChain={handleVerifyChain}
          onDownloadLabel={handleDownloadPdf}
          onLoadMoreTimeline={() => {
            if (!trackingNumber) return;
            parcelApi.getIntelligence?.(trackingNumber, { timeline_limit: 100 }).then(setIntelligence).catch(() => {});
          }}
        />
      )}

      <div className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
        <span className="font-mono text-[var(--ink-muted)]">
          Need rescheduling, returns, incident claims, or shipment support?
        </span>
        <div className="flex flex-wrap gap-2">
          <Link to="/returns-ndr" className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white font-semibold hover:bg-slate-50">
            Reschedule / Return
          </Link>
          <Link to="/support" className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] font-semibold">
            Support &amp; Feedback
          </Link>
        </div>
      </div>

      {/* Custody Chain & Milestone Timeline */}
      <div
        className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-6 space-y-4"
        style={{ boxShadow: 'var(--shadow-editorial)' }}
      >
        <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[var(--accent-2)]" />
            <h3 className="text-sm font-bold font-mono uppercase tracking-wider text-[var(--ink)]">
              Chain of Custody Audit Log
            </h3>
          </div>
          <span className="text-xs font-mono text-[var(--ink-muted)]">
            {parcel.tracking_history?.length || 0} custody milestones recorded
          </span>
        </div>

        <div className="space-y-3 relative before:absolute before:inset-0 before:left-3 before:w-0.5 before:bg-[#DDD3C5]">
          {parcel.tracking_history && parcel.tracking_history.length > 0 ? (
            parcel.tracking_history.map((h) => (
              <div key={h.id} className="relative flex items-start gap-4 pl-7 text-xs font-mono">
                <div className="absolute left-1.5 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[var(--surface)] border-3 border-[var(--accent)] shrink-0"></div>
                <div className="p-3.5 rounded-xl border border-[var(--border)]/80 bg-[var(--bg)]/60 flex-1 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={h.status} size="sm" />
                      {h.location_name && (
                        <span className="font-bold text-[var(--ink)]">@ {h.location_name}</span>
                      )}
                    </div>
                    {h.remarks && <p className="text-[var(--ink-muted)] mt-1">{h.remarks}</p>}
                  </div>
                  <span className="text-[11px] text-[var(--ink-subtle)] shrink-0 font-mono">
                    {new Date(h.created_at).toLocaleString()}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <p className="text-xs font-mono text-[var(--ink-muted)] py-4 pl-6">No historical custody scans recorded yet.</p>
          )}
        </div>
      </div>

      {/* Modal: Cryptographic Hash Verification Result */}
      <Modal
        isOpen={showChainModal}
        onClose={() => setShowChainModal(false)}
        title="Cryptographic Chain of Custody"
      >
        {chainError ? (
          <div className="p-4 rounded-xl border border-[#E6BCB8] bg-[#F9ECEB] text-[#B65349] text-xs font-mono">
            {chainError}
          </div>
        ) : chainData ? (
          <div className="space-y-4 text-xs font-mono">
            <div className={`p-4 rounded-xl border flex items-center gap-3 ${
              chainData.is_valid
                ? 'bg-[#EDF5EE] border-[#C4DFC6] text-[#558A59]'
                : 'bg-[#F9ECEB] border-[#E6BCB8] text-[#B65349]'
            }`}>
              {chainData.is_valid ? <CheckCircle2 className="w-5 h-5 shrink-0" /> : <AlertTriangle className="w-5 h-5 shrink-0" />}
              <div>
                <p className="font-bold text-sm">
                  {chainData.is_valid ? 'Chain Integrity Verified (Valid)' : 'Tampering or Broken Chain Detected'}
                </p>
                <p className="text-[11px] mt-0.5">
                  Verified {chainData.total_scans} consecutive hash-linked custody records.
                </p>
              </div>
            </div>

            <div className="space-y-2">
              <span className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Verified Merkle/SHA-256 Hashes:</span>
              <div className="space-y-1.5 max-h-56 overflow-y-auto">
                {chainData.chain.map((ev, i) => (
                  <div key={i} className="p-2.5 rounded-lg bg-[var(--bg)] border border-[var(--border)]">
                    <div className="flex justify-between items-center text-[10px]">
                      <span className="font-bold text-[var(--accent)]">{ev.scan_type}</span>
                      <span className="text-[var(--ink-subtle)]">{new Date(ev.created_at).toLocaleTimeString()}</span>
                    </div>
                    <p className="text-[9px] text-[var(--ink-muted)] truncate mt-1">
                      Hash: {ev.record_hash}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            <div className="pt-3 border-t border-[var(--border)] flex justify-end">
              <button
                type="button"
                onClick={() => setShowChainModal(false)}
                className="px-4 py-2 rounded-xl bg-[var(--surface-2)] hover:bg-[var(--line)] text-xs font-mono font-semibold text-[var(--ink)] cursor-pointer"
              >
                Close Audit
              </button>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal isOpen={editOrderOpen} onClose={() => setEditOrderOpen(false)} title="Update Eligible Order Details">
        <form onSubmit={handleSaveOrderEdit} className="space-y-3 text-xs">
          {editError && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{editError}</div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Receiver Name *</label>
              <input
                required
                value={editForm.receiver_name}
                onChange={(e) => setEditForm({ ...editForm, receiver_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Receiver Phone *</label>
              <input
                required
                value={editForm.receiver_phone}
                onChange={(e) => setEditForm({ ...editForm, receiver_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div>
            <label className="block font-semibold text-slate-700 mb-1">Delivery Address *</label>
            <input
              required
              value={editForm.receiver_address}
              onChange={(e) => setEditForm({ ...editForm, receiver_address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              required
              placeholder="City"
              value={editForm.receiver_city}
              onChange={(e) => setEditForm({ ...editForm, receiver_city: e.target.value })}
              className="px-3 py-2 rounded-lg border border-slate-200"
            />
            <input
              required
              placeholder="State"
              value={editForm.receiver_state}
              onChange={(e) => setEditForm({ ...editForm, receiver_state: e.target.value })}
              className="px-3 py-2 rounded-lg border border-slate-200"
            />
            <input
              required
              placeholder="PIN"
              value={editForm.receiver_pincode}
              onChange={(e) => setEditForm({ ...editForm, receiver_pincode: e.target.value })}
              className="px-3 py-2 rounded-lg border border-slate-200 font-mono"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-700 mb-1">Delivery Notes</label>
            <input
              value={editForm.notes}
              onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEditOrderOpen(false)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold">
              Save Order Changes
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={reviewOpen} onClose={() => setReviewOpen(false)} title="Manual Booking Review & Branch Plan">
        <div className="space-y-3 text-xs">
          {reviewError && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{reviewError}</div>
          )}
          <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
            <div>Company: <strong>{parcel.company_name || 'Assigned Carrier'}</strong></div>
            <div>Sender: {parcel.sender_name} ({parcel.sender_city}) → Receiver: {parcel.receiver_name} ({parcel.receiver_city})</div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Origin Branch *</label>
              <select
                value={reviewForm.origin_branch_id}
                onChange={(e) => setReviewForm({ ...reviewForm, origin_branch_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              >
                <option value={parcel.origin_branch_id}>{parcel.origin_branch_name || `Origin #${parcel.origin_branch_id}`}</option>
                {(reviewRecs?.recommended_origin_branches || [])
                  .filter((b: any) => String(b.id) !== String(parcel.origin_branch_id))
                  .map((b: any) => (
                    <option key={b.id} value={b.id}>
                      {b.branch_code} · {b.branch_name} ({b.city}{b.distance_km != null ? ` · ${b.distance_km} km` : ''})
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Destination Branch *</label>
              <select
                value={reviewForm.dest_branch_id}
                onChange={(e) => setReviewForm({ ...reviewForm, dest_branch_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              >
                <option value={parcel.dest_branch_id}>{parcel.dest_branch_name || `Dest #${parcel.dest_branch_id}`}</option>
                {(reviewRecs?.recommended_dest_branches || [])
                  .filter((b: any) => String(b.id) !== String(parcel.dest_branch_id))
                  .map((b: any) => (
                    <option key={b.id} value={b.id}>
                      {b.branch_code} · {b.branch_name} ({b.city}{b.distance_km != null ? ` · ${b.distance_km} km` : ''})
                    </option>
                  ))}
              </select>
            </div>
          </div>
          {(reviewRecs?.available_hubs || []).length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Origin Hub (Optional)</label>
                <select
                  value={reviewForm.origin_hub_id}
                  onChange={(e) => setReviewForm({ ...reviewForm, origin_hub_id: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-200"
                >
                  <option value="">Direct via Origin Branch</option>
                  {(reviewRecs?.available_hubs || []).map((h: any) => (
                    <option key={h.id} value={h.id}>{h.branch_code} · {h.branch_name} ({h.city})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Destination Hub (Optional)</label>
                <select
                  value={reviewForm.dest_hub_id}
                  onChange={(e) => setReviewForm({ ...reviewForm, dest_hub_id: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-200"
                >
                  <option value="">Direct via Destination Branch</option>
                  {(reviewRecs?.available_hubs || []).map((h: any) => (
                    <option key={h.id} value={h.id}>{h.branch_code} · {h.branch_name} ({h.city})</option>
                  ))}
                </select>
              </div>
            </div>
          )}
          <div>
            <label className="block font-semibold text-slate-700 mb-1">Review Notes / Instructions</label>
            <textarea
              rows={2}
              value={reviewForm.notes}
              onChange={(e) => setReviewForm({ ...reviewForm, notes: e.target.value })}
              placeholder="Optional verification notes or correction instructions..."
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={reviewSaving}
              onClick={() => handleSubmitReview('REJECT')}
              className="px-3 py-2 rounded-lg border border-rose-300 text-rose-700 font-semibold cursor-pointer"
            >
              Reject Booking
            </button>
            <button
              type="button"
              disabled={reviewSaving}
              onClick={() => handleSubmitReview('REQUEST_CORRECTION')}
              className="px-3 py-2 rounded-lg border border-amber-300 text-amber-800 font-semibold cursor-pointer"
            >
              Request Correction
            </button>
            <button
              type="button"
              disabled={reviewSaving}
              onClick={() => handleSubmitReview('APPROVE')}
              className="px-4 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-bold cursor-pointer"
            >
              {reviewSaving ? 'Confirming...' : 'Approve Booking & Plan'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
