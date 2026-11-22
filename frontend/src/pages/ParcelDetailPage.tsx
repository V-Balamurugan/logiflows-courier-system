import React, { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { 
  ArrowLeft, 
  Download, 
  ShieldCheck, 
  CheckCircle2, 
  AlertTriangle, 
  X, 
  Hash, 
  Package, 
  Send, 
  GitBranch, 
  Truck, 
  Box, 
  Navigation,
  Clock,
  Compass
} from 'lucide-react';
import { parcelApi, custodyApi } from '../api';
import { Parcel, CustodyChainVerification } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { Modal } from '../components/Modal';

export const ParcelDetailPage: React.FC = () => {
  const { trackingNumber } = useParams<{ trackingNumber: string }>();
  const [parcel, setParcel] = useState<Parcel | null>(null);
  const [_custodyLogs, setCustodyLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Custody Chain Verification State
  const [chainData, setChainData] = useState<CustodyChainVerification | null>(null);
  const [showChainModal, setShowChainModal] = useState(false);
  const [verifyingChain, setVerifyingChain] = useState(false);
  const [chainError, setChainError] = useState<string | null>(null);

  useEffect(() => {
    const loadParcel = async () => {
      if (!trackingNumber) return;
      setLoading(true);
      try {
        const pData = await parcelApi.get(trackingNumber);
        setParcel(pData);
        try {
          const cData = await custodyApi.getHistory(trackingNumber);
          setCustodyLogs(cData);
        } catch {
          // Internal custody logs are staff-only; graceful fallback for customers
          setCustodyLogs([]);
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
      await parcelApi.downloadLabel(trackingNumber);
    } catch (err) {
      alert('Error downloading PDF label');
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
        <div className="w-8 h-8 border-3 border-[#B76E43] border-t-transparent rounded-full animate-spin"></div>
        <p className="text-xs font-mono text-[#777168] dark:text-[#A3998B] uppercase">Loading Consignment Audit Record...</p>
      </div>
    );
  }

  if (!parcel) {
    return (
      <div className="text-center py-16 space-y-4 font-mono">
        <h2 className="text-lg font-bold text-[#25231F] dark:text-[#EFE6D6]">Shipment Consignment Not Found</h2>
        <Link to="/parcels" className="text-xs text-[#B76E43] dark:text-[#D07A4F] font-semibold underline">
          ← Back to Consignments Registry
        </Link>
      </div>
    );
  }

  // 8-stage parcel lifecycle definition
  const LIFECYCLE_STAGES = [
    { key: 'BOOKED', label: 'Booked', icon: Package },
    { key: 'PICKUP_SCHEDULED', label: 'Pickup Assigned', icon: Clock },
    { key: 'PICKED_UP', label: 'Picked Up', icon: Send },
    { key: 'AT_ORIGIN_BRANCH', label: 'Origin Hub', icon: GitBranch },
    { key: 'IN_TRANSIT', label: 'In Transit', icon: Truck },
    { key: 'AT_DESTINATION_BRANCH', label: 'Dest Hub', icon: Box },
    { key: 'OUT_FOR_DELIVERY', label: 'Out for Delivery', icon: Navigation },
    { key: 'DELIVERED', label: 'Delivered', icon: CheckCircle2 },
  ];

  const currentStatusIndex = LIFECYCLE_STAGES.findIndex((s) => s.key === parcel.delivery_status);

  return (
    <div className="max-w-5xl mx-auto space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title={parcel.tracking_number}
        subtitle={`Manifested on ${new Date(parcel.booking_date).toLocaleDateString()} · ${parcel.service_type} Service Tier`}
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Parcels', path: '/parcels' },
          { label: parcel.tracking_number },
        ]}
        badge={<StatusBadge status={parcel.delivery_status} size="sm" />}
        actions={
          <>
            <button
              type="button"
              onClick={handleVerifyChain}
              disabled={verifyingChain}
              className="px-3.5 py-2 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] bg-[#FBF8F2] dark:bg-[#232521] hover:bg-[#F4EFE7] dark:hover:bg-[#2D302A] text-xs font-mono font-semibold text-[#25231F] dark:text-[#EFE6D6] flex items-center gap-1.5 transition-colors cursor-pointer"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <ShieldCheck className="w-4 h-4 text-[#558A59] dark:text-[#6CA570]" />
              <span>{verifyingChain ? 'Verifying Chain...' : 'Verify Hash Chain'}</span>
            </button>

            <button
              type="button"
              onClick={handleDownloadPdf}
              className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <Download className="w-4 h-4" />
              <span>Download Label (PDF)</span>
            </button>
          </>
        }
      />

      {/* Interactive Parcel Lifecycle Diagram */}
      <div
        className="rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 sm:p-6"
        style={{ boxShadow: 'var(--shadow-editorial)' }}
      >
        <div className="flex items-center justify-between pb-4 border-b border-[#DDD3C5] dark:border-[#342F28] text-xs font-mono">
          <span className="font-bold text-[#25231F] dark:text-[#EFE6D6] uppercase tracking-wider">
            Operational Lifecycle Progression
          </span>
          <span className="text-[#777168] dark:text-[#A3998B]">
            Current State: <strong className="text-[#B76E43] dark:text-[#D07A4F]">{parcel.delivery_status.replace(/_/g, ' ')}</strong>
          </span>
        </div>

        {/* Horizontal scrubbable timeline */}
        <div className="pt-6 overflow-x-auto pb-2">
          <div className="grid grid-cols-4 sm:grid-cols-8 gap-2 min-w-[650px] sm:min-w-0">
            {LIFECYCLE_STAGES.map((stage, idx) => {
              const Icon = stage.icon;
              const isPast = currentStatusIndex !== -1 && idx < currentStatusIndex;
              const isCurrent = stage.key === parcel.delivery_status;
              const isFuture = currentStatusIndex !== -1 && idx > currentStatusIndex;

              return (
                <div
                  key={stage.key}
                  className={`rounded-xl border p-3 text-center flex flex-col items-center justify-between transition-all select-none ${
                    isCurrent
                      ? 'bg-[#F6EDE6] dark:bg-[#31251E] border-[#B76E43] dark:border-[#D07A4F] ring-1 ring-[#B76E43]'
                      : isPast
                      ? 'bg-[#EDF5EE] dark:bg-[#1A261B] border-[#C4DFC6] dark:border-[#2C402E] text-[#558A59] dark:text-[#6CA570]'
                      : 'bg-[#F4EFE7]/40 dark:bg-[#1E201C] border-[#DDD3C5]/60 dark:border-[#342F28]/60 text-[#A29B90]'
                  }`}
                  style={{ boxShadow: isCurrent ? 'var(--shadow-editorial-sm)' : undefined }}
                >
                  <span className="font-mono text-[9px] font-bold text-[#777168] dark:text-[#A3998B]">
                    0{idx + 1}
                  </span>

                  <div className={`p-2 rounded-lg my-1.5 ${
                    isCurrent
                      ? 'bg-[#B76E43] text-white'
                      : isPast
                      ? 'bg-[#558A59] text-white'
                      : 'bg-[#EAE2D6] dark:bg-[#2D302A] text-[#777168]'
                  }`}>
                    <Icon className="w-4 h-4" />
                  </div>

                  <p className="font-mono text-[10px] font-bold tracking-tight line-clamp-1 text-[#25231F] dark:text-[#EFE6D6]">
                    {stage.label}
                  </p>

                  <span className="font-mono text-[9px] mt-1 text-[#777168] dark:text-[#A3998B]">
                    {isCurrent ? 'ACTIVE' : isPast ? 'PASSED' : 'PENDING'}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Shipper, Consignee & QR Code Card */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        {/* QR Code and Key specs */}
        <div
          className="md:col-span-4 rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 flex flex-col justify-between"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div>
            <span className="font-mono text-[10px] uppercase font-bold text-[#777168] dark:text-[#A3998B] tracking-wider">
              Cryptographic Barcode
            </span>
            <div className="mt-3 flex items-center justify-center p-3 rounded-xl bg-white border border-[#DDD3C5]">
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
            <p className="font-mono text-[11px] text-center text-[#777168] dark:text-[#A3998B] mt-2">
              Scan with mobile terminal at each custody handover
            </p>
          </div>

          <div className="mt-4 pt-3 border-t border-[#DDD3C5] dark:border-[#342F28] space-y-1.5 text-xs font-mono">
            <div className="flex justify-between">
              <span className="text-[#777168]">Total Fee:</span>
              <span className="font-bold text-[#558A59] dark:text-[#6CA570]">₹{parcel.total_charge}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#777168]">Payment:</span>
              <span className="font-semibold text-[#25231F] dark:text-[#EFE6D6]">{parcel.payment_status}</span>
            </div>
          </div>
        </div>

        {/* Sender and Receiver */}
        <div
          className="md:col-span-8 rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 space-y-4"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Origin Sender */}
            <div className="p-4 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] space-y-1 text-xs font-mono">
              <span className="text-[10px] uppercase font-bold text-[#B76E43] dark:text-[#D07A4F]">Shipper (Origin)</span>
              <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] text-sm">{parcel.sender_name}</p>
              <p className="text-[#777168] dark:text-[#A3998B] leading-snug">{parcel.sender_address}</p>
              <p className="text-[#25231F] dark:text-[#EFE6D6]">{parcel.sender_city}, {parcel.sender_state} - {parcel.sender_pincode}</p>
              <p className="text-[#A29B90] pt-1">Tel: {parcel.sender_phone}</p>
            </div>

            {/* Consignee Destination */}
            <div className="p-4 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] space-y-1 text-xs font-mono">
              <span className="text-[10px] uppercase font-bold text-[#6686A3] dark:text-[#7899B8]">Consignee (Destination)</span>
              <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] text-sm">{parcel.receiver_name}</p>
              <p className="text-[#777168] dark:text-[#A3998B] leading-snug">{parcel.receiver_address}</p>
              <p className="text-[#25231F] dark:text-[#EFE6D6]">{parcel.receiver_city}, {parcel.receiver_state} - {parcel.receiver_pincode}</p>
              <p className="text-[#A29B90] pt-1">Tel: {parcel.receiver_phone}</p>
            </div>
          </div>

          {/* Consignment Dimension Specs */}
          <div className="grid grid-cols-3 gap-3 text-xs font-mono">
            <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
              <span className="text-[10px] uppercase text-[#777168]">Dead Weight</span>
              <p className="text-sm font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{parcel.weight_kg} kg</p>
            </div>
            <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
              <span className="text-[10px] uppercase text-[#777168]">Volumetric</span>
              <p className="text-sm font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{parcel.volumetric_weight_kg} kg</p>
            </div>
            <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
              <span className="text-[10px] uppercase text-[#777168]">Dimensions</span>
              <p className="text-sm font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">
                {parcel.length_cm}x{parcel.width_cm}x{parcel.height_cm} cm
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Custody Chain & Milestone Timeline */}
      <div
        className="rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-6 space-y-4"
        style={{ boxShadow: 'var(--shadow-editorial)' }}
      >
        <div className="flex items-center justify-between pb-3 border-b border-[#DDD3C5] dark:border-[#342F28]">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[#558A59] dark:text-[#6CA570]" />
            <h3 className="text-sm font-bold font-mono uppercase tracking-wider text-[#25231F] dark:text-[#EFE6D6]">
              Chain of Custody Audit Log
            </h3>
          </div>
          <span className="text-xs font-mono text-[#777168] dark:text-[#A3998B]">
            {parcel.tracking_history?.length || 0} custody milestones recorded
          </span>
        </div>

        <div className="space-y-3 relative before:absolute before:inset-0 before:left-3 before:w-0.5 before:bg-[#DDD3C5] dark:before:bg-[#342F28]">
          {parcel.tracking_history && parcel.tracking_history.length > 0 ? (
            parcel.tracking_history.map((h) => (
              <div key={h.id} className="relative flex items-start gap-4 pl-7 text-xs font-mono">
                <div className="absolute left-1.5 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[#FBF8F2] dark:bg-[#232521] border-3 border-[#B76E43] dark:border-[#D07A4F] shrink-0"></div>
                <div className="p-3.5 rounded-xl border border-[#DDD3C5]/80 dark:border-[#342F28]/80 bg-[#F4EFE7]/60 dark:bg-[#1E201C]/60 flex-1 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={h.status} size="sm" />
                      {h.location_name && (
                        <span className="font-bold text-[#25231F] dark:text-[#EFE6D6]">@ {h.location_name}</span>
                      )}
                    </div>
                    {h.remarks && <p className="text-[#777168] dark:text-[#A3998B] mt-1">{h.remarks}</p>}
                  </div>
                  <span className="text-[11px] text-[#A29B90] shrink-0 font-mono">
                    {new Date(h.created_at).toLocaleString()}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <p className="text-xs font-mono text-[#777168] py-4 pl-6">No historical custody scans recorded yet.</p>
          )}
        </div>
      </div>

      {/* Modal: Cryptographic Hash Verification Result */}
      <Modal
        isOpen={showChainModal}
        onClose={() => setShowChainModal(false)}
        title="Cryptographic Custody Chain Audit"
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
              <span className="text-[10px] uppercase font-bold text-[#777168]">Verified Merkle/SHA-256 Hashes:</span>
              <div className="space-y-1.5 max-h-56 overflow-y-auto">
                {chainData.chain.map((ev, i) => (
                  <div key={i} className="p-2.5 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
                    <div className="flex justify-between items-center text-[10px]">
                      <span className="font-bold text-[#B76E43]">{ev.scan_type}</span>
                      <span className="text-[#A29B90]">{new Date(ev.created_at).toLocaleTimeString()}</span>
                    </div>
                    <p className="text-[9px] text-[#777168] dark:text-[#A3998B] truncate mt-1">
                      Hash: {ev.record_hash}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
};
