import React, { useState } from 'react';
import {
  QrCode,
  CheckCircle2,
  AlertCircle,
  ArrowRight,
  ShieldCheck,
  Hash,
  Scan,
  Package,
  Building,
  Truck,
  MapPin,
  Bike,
  CheckCheck,
  Copy,
  Check,
} from 'lucide-react';
import { custodyApi } from '../api';
import { Badge } from '../components/Badge';
import { PageHeader } from '../design-system/layouts/PageHeader';

interface CheckpointStep {
  id: string;
  label: string;
  sublabel: string;
  icon: React.ComponentType<{ className?: string }>;
  resultingStatus: string;
}

const CHECKPOINTS: CheckpointStep[] = [
  {
    id: 'PICKUP_VERIFICATION',
    label: 'Doorstep Pickup',
    sublabel: 'Customer Handover',
    icon: Package,
    resultingStatus: 'PICKED_UP',
  },
  {
    id: 'ORIGIN_INWARD',
    label: 'Origin Inward',
    sublabel: 'Hub Receiving',
    icon: Building,
    resultingStatus: 'AT_ORIGIN_BRANCH',
  },
  {
    id: 'HUB_OUTWARD',
    label: 'Linehaul Outward',
    sublabel: 'Freight Dispatch',
    icon: Truck,
    resultingStatus: 'IN_TRANSIT',
  },
  {
    id: 'DEST_INWARD',
    label: 'Destination Inward',
    sublabel: 'Hub Arrival',
    icon: MapPin,
    resultingStatus: 'AT_DESTINATION_BRANCH',
  },
  {
    id: 'OUT_FOR_DELIVERY',
    label: 'Last-Mile Dispatch',
    sublabel: 'Courier En-Route',
    icon: Bike,
    resultingStatus: 'OUT_FOR_DELIVERY',
  },
  {
    id: 'DELIVERY_CONFIRMATION',
    label: 'Proof of Delivery',
    sublabel: 'Consignee Received',
    icon: CheckCheck,
    resultingStatus: 'DELIVERED',
  },
];

export const QRScannerPage: React.FC = () => {
  const [trackingNumber, setTrackingNumber] = useState('');
  const [scanType, setScanType] = useState('PICKUP_VERIFICATION');
  const [notes, setNotes] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState('');
  const [copiedHash, setCopiedHash] = useState(false);

  const handleScanSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trackingNumber.trim()) return;
    setLoading(true);
    setError('');
    setResult(null);

    try {
      const res = await custodyApi.scan({
        tracking_number: trackingNumber.trim(),
        scan_type: scanType,
        notes: notes || undefined,
      });
      setResult(res);
      setTrackingNumber('');
      setNotes('');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Scan processing failed. Please verify tracking code.');
    } finally {
      setLoading(false);
    }
  };

  const handleCopyHash = (hash: string) => {
    navigator.clipboard?.writeText(hash);
    setCopiedHash(true);
    setTimeout(() => setCopiedHash(false), 2000);
  };

  const activeIndex = CHECKPOINTS.findIndex((c) => c.id === scanType);

  return (
    <div className="max-w-4xl mx-auto space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="QR Custody & Handover Scanner"
        badge="IMMUTABLE CHAIN"
        subtitle="Cryptographic physical custody tracking with instant SHA-256 chain verification and custody state transitions."
      />

      {/* Interactive Handover Checkpoint Flow Pipeline */}
      <div className="p-4 sm:p-5 rounded-2xl bg-[#FBF8F2] dark:bg-[#232521] border border-[#DDD3C5] dark:border-[#342F28] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B]">
            Interactive Handover Pipeline (Click to select event)
          </span>
          <span className="text-[10px] font-mono text-[#B76E43] font-bold">
            STEP {activeIndex + 1} OF {CHECKPOINTS.length}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          {CHECKPOINTS.map((cp, idx) => {
            const Icon = cp.icon;
            const isSelected = cp.id === scanType;
            return (
              <button
                key={cp.id}
                type="button"
                onClick={() => setScanType(cp.id)}
                className={`p-3 rounded-xl border text-left transition-all ${
                  isSelected
                    ? 'bg-[#EFE6D6] dark:bg-[#2E312B] border-[#B76E43] shadow-[1.5px_2px_0_#B76E43]'
                    : 'bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] border-[#DDD3C5] dark:border-[#342F28] hover:border-[#B76E43]'
                }`}
              >
                <div className="flex items-center justify-between mb-2">
                  <div
                    className={`w-6 h-6 rounded-lg flex items-center justify-center ${
                      isSelected
                        ? 'bg-[#B76E43] text-white'
                        : 'bg-[#EFE6D6] dark:bg-[#2E312B] text-[#777168] dark:text-[#A3998B]'
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                  </div>
                  <span className="font-mono text-[10px] font-bold text-[#777168] dark:text-[#A3998B]">
                    0{idx + 1}
                  </span>
                </div>
                <div className="font-bold text-xs text-[#25231F] dark:text-[#EFE6D6] truncate">
                  {cp.label}
                </div>
                <div className="font-mono text-[10px] text-[#777168] dark:text-[#A3998B] truncate mt-0.5">
                  {cp.resultingStatus}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Main Workspace Split: Reticle Viewfinder & Scanner Form */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-start">
        {/* Left: Viewfinder Graphic */}
        <div className="md:col-span-5 p-6 rounded-2xl bg-[#FBF8F2] dark:bg-[#232521] border border-[#DDD3C5] dark:border-[#342F28] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] flex flex-col items-center justify-center text-center space-y-4">
          <div className="relative w-48 h-48 rounded-2xl bg-[#F4EFE7] dark:bg-[#1D1F1B] border-2 border-dashed border-[#DDD3C5] dark:border-[#342F28] flex items-center justify-center overflow-hidden">
            {/* Viewfinder corner brackets */}
            <div className="absolute top-2 left-2 w-4 h-4 border-t-2 border-l-2 border-[#B76E43]" />
            <div className="absolute top-2 right-2 w-4 h-4 border-t-2 border-r-2 border-[#B76E43]" />
            <div className="absolute bottom-2 left-2 w-4 h-4 border-b-2 border-l-2 border-[#B76E43]" />
            <div className="absolute bottom-2 right-2 w-4 h-4 border-b-2 border-r-2 border-[#B76E43]" />

            {/* Sweep laser line animation */}
            <div className="absolute inset-x-0 h-0.5 bg-gradient-to-r from-transparent via-[#B76E43] to-transparent animate-bounce opacity-75" />

            <div className="flex flex-col items-center gap-2">
              <Scan className="w-12 h-12 text-[#B76E43] opacity-80" />
              <span className="font-mono text-[10px] font-bold text-[#777168] dark:text-[#A3998B] tracking-wider uppercase">
                Ready for barcode
              </span>
            </div>
          </div>

          <div className="space-y-1">
            <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-[#25231F] dark:text-[#EFE6D6]">
              Handheld & Web Laser Emulation
            </h3>
            <p className="text-[11px] text-[#777168] dark:text-[#A3998B] max-w-xs">
              Connect any standard USB/Bluetooth 2D barcode scanner or type tracking identifiers directly.
            </p>
          </div>
        </div>

        {/* Right: Scanner Form and Scan Result */}
        <div className="md:col-span-7 space-y-4">
          <div className="bg-[#FBF8F2] dark:bg-[#232521] p-6 rounded-2xl border border-[#DDD3C5] dark:border-[#342F28] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-5">
            {error && (
              <div className="p-3.5 rounded-xl bg-rose-50/80 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-800 flex items-center gap-3 text-xs text-rose-800 dark:text-rose-300 shadow-[1px_1px_0_#FECDD3]">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-600 dark:text-rose-400" />
                <span className="font-medium">{error}</span>
              </div>
            )}

            {result && (
              <div className="p-4 rounded-xl bg-emerald-50/80 dark:bg-emerald-950/40 border border-emerald-300 dark:border-emerald-800 space-y-3 text-xs shadow-[1.5px_2px_0_#A7F3D0]">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-emerald-800 dark:text-emerald-300 font-bold">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                    <span>Custody Verified & Recorded Cleanly</span>
                  </div>
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-emerald-100 dark:bg-emerald-900/60 text-emerald-800 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-700">
                    <ShieldCheck className="w-3 h-3 text-emerald-600 dark:text-emerald-400" />
                    Hash Chained
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-[#25231F] dark:text-[#EFE6D6]">
                  <p>
                    Parcel: <span className="font-mono font-bold">{result.tracking_number}</span>
                  </p>
                  <p>
                    New Status: <Badge status={result.new_parcel_status} />
                  </p>
                </div>
                <p className="text-[#777168] dark:text-[#A3998B] text-[11px] font-mono">
                  Scanned by: {result.scanned_by_name} at {new Date(result.created_at).toLocaleTimeString()}
                </p>
                {result.record_hash && (
                  <div className="pt-2 border-t border-emerald-300/60 dark:border-emerald-800 font-mono text-[10px] text-emerald-900 dark:text-emerald-200 space-y-1">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1 font-semibold">
                        <Hash className="w-3 h-3" />
                        <span>Immutable Ledger Record</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleCopyHash(result.record_hash)}
                        className="inline-flex items-center gap-1 text-[10px] text-emerald-800 dark:text-emerald-300 hover:underline"
                      >
                        {copiedHash ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                        {copiedHash ? 'Copied' : 'Copy Hash'}
                      </button>
                    </div>
                    <p className="truncate text-stone-600 dark:text-stone-400 break-all">
                      SHA-256: <span className="font-bold text-[#25231F] dark:text-[#EFE6D6]">{result.record_hash}</span>
                    </p>
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleScanSubmit} className="space-y-4">
              <div>
                <label className="block text-[11px] font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] mb-1.5">
                  Tracking Number / Scanned Barcode *
                </label>
                <div className="relative">
                  <QrCode className="w-4 h-4 text-[#777168] dark:text-[#A3998B] absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    required
                    value={trackingNumber}
                    onChange={(e) => setTrackingNumber(e.target.value)}
                    placeholder="Scan or enter LF-2026-..."
                    className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] text-sm font-mono text-[#25231F] dark:text-[#EFE6D6] focus:outline-none focus:border-[#B76E43] focus:ring-1 focus:ring-[#B76E43]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] mb-1.5">
                  Custody Scan Event *
                </label>
                <select
                  value={scanType}
                  onChange={(e) => setScanType(e.target.value)}
                  className="w-full px-3 py-2.5 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] text-xs font-mono bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] text-[#25231F] dark:text-[#EFE6D6]"
                >
                  <option value="PICKUP_VERIFICATION">📦 Doorstep Pickup Verification (Status -&gt; PICKED_UP)</option>
                  <option value="ORIGIN_INWARD">🏢 Origin Hub Inward Receiving (Status -&gt; AT_ORIGIN_BRANCH)</option>
                  <option value="HUB_OUTWARD">🚛 Linehaul Hub Outward Dispatch (Status -&gt; IN_TRANSIT)</option>
                  <option value="DEST_INWARD">📍 Destination Hub Arrival Inward (Status -&gt; AT_DESTINATION_BRANCH)</option>
                  <option value="OUT_FOR_DELIVERY">🛵 Dispatch for Last-Mile Delivery (Status -&gt; OUT_FOR_DELIVERY)</option>
                  <option value="DELIVERY_CONFIRMATION">✅ Proof of Delivery Confirmation (Status -&gt; DELIVERED)</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-mono font-bold uppercase tracking-wider text-[#777168] dark:text-[#A3998B] mb-1.5">
                  Audit Notes / Signature OTP
                </label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g. Scanned at Bay 4 / Received by consignee personally"
                  className="w-full px-3 py-2 rounded-xl border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/50 dark:bg-[#1D1F1B] text-xs text-[#25231F] dark:text-[#EFE6D6]"
                />
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 px-4 rounded-xl bg-[#B76E43] hover:bg-[#A35D35] text-white font-bold text-xs shadow-[1.5px_2px_0_#7C3E1D] transition-transform active:translate-y-0.5 flex items-center justify-center gap-2 mt-4"
              >
                {loading ? 'Validating Barcode Scan...' : 'Confirm Custody Scan'}
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
};

