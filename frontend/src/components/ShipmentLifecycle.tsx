import React, { useMemo } from 'react';
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Package,
  Truck,
  Warehouse,
  XCircle,
} from 'lucide-react';
import { Parcel, ParcelStatus, TrackingEvent } from '../types';

interface ShipmentLifecycleProps {
  parcel: Parcel;
  compact?: boolean;
}

interface StageConfig {
  key: string;
  label: string;
  statuses: ParcelStatus[];
  icon: React.ComponentType<{ className?: string }>;
}

const ORDERED_STAGES: StageConfig[] = [
  {
    key: 'BOOKED',
    label: 'Booked',
    statuses: ['BOOKED', 'PICKUP_SCHEDULED', 'PICKED_UP'],
    icon: Package,
  },
  {
    key: 'ORIGIN_BRANCH',
    label: 'Origin Branch',
    statuses: ['AT_ORIGIN_BRANCH', 'SORTED'],
    icon: Building2,
  },
  {
    key: 'SORTING_HUB',
    label: 'Sorting Hub',
    statuses: ['AT_ORIGIN_HUB', 'AT_DESTINATION_HUB'],
    icon: Warehouse,
  },
  {
    key: 'IN_TRANSIT',
    label: 'In Transit',
    statuses: ['IN_TRANSIT'],
    icon: Truck,
  },
  {
    key: 'DEST_BRANCH',
    label: 'Dest Branch',
    statuses: ['AT_DESTINATION_BRANCH'],
    icon: Building2,
  },
  {
    key: 'OUT_FOR_DELIVERY',
    label: 'Out for Delivery',
    statuses: ['OUT_FOR_DELIVERY'],
    icon: Truck,
  },
  {
    key: 'DELIVERED',
    label: 'Delivered',
    statuses: ['DELIVERED'],
    icon: CheckCircle2,
  },
];

export const ShipmentLifecycle: React.FC<ShipmentLifecycleProps> = ({ parcel, compact = false }) => {
  const history = parcel.tracking_history || [];
  const status = parcel.delivery_status;

  // Omit Sorting Hub stage cleanly when origin and destination branch match and no hub event occurred (§17)
  const applicableStages = useMemo(() => {
    const hasHubEvent = history.some(
      (ev) =>
        ev.status === 'IN_TRANSIT' ||
        (ev.location_name && ev.location_name.toLowerCase().includes('hub')),
    );
    const includeHub = parcel.origin_branch_id !== parcel.dest_branch_id || hasHubEvent;
    return includeHub ? ORDERED_STAGES : ORDERED_STAGES.filter((s) => s.key !== 'SORTING_HUB');
  }, [parcel.origin_branch_id, parcel.dest_branch_id, history]);

  const isFailed =
    status === 'DELIVERY_FAILED' ||
    status === 'PICKUP_FAILED' ||
    status === 'CANCELLED' ||
    status === 'RETURN_TO_ORIGIN' ||
    status === 'RETURN_IN_TRANSIT' ||
    status === 'RETURNED_TO_SENDER';
  const isDelayed = status === 'ON_HOLD';

  const currentStageIndex = useMemo(() => {
    if (status === 'DELIVERED') return applicableStages.length - 1;
    if (status === 'OUT_FOR_DELIVERY') {
      return applicableStages.findIndex((s) => s.key === 'OUT_FOR_DELIVERY');
    }
    if (status === 'AT_DESTINATION_BRANCH' || status === 'AT_DESTINATION_HUB') {
      return applicableStages.findIndex((s) => s.key === 'DEST_BRANCH');
    }
    if (status === 'IN_TRANSIT') {
      return applicableStages.findIndex((s) => s.key === 'IN_TRANSIT');
    }
    if (status === 'AT_ORIGIN_HUB') {
      return applicableStages.findIndex((s) => s.key === 'SORTING_HUB');
    }
    if (status === 'AT_ORIGIN_BRANCH' || status === 'SORTED') {
      return applicableStages.findIndex((s) => s.key === 'ORIGIN_BRANCH');
    }
    if (isDelayed || isFailed) {
      // Anchor at furthest milestone achieved in backend history
      for (let i = applicableStages.length - 1; i >= 0; i--) {
        const s = applicableStages[i];
        if (history.some((ev) => s.statuses.includes(ev.status))) return i;
      }
      return 0;
    }
    return 0;
  }, [status, applicableStages, history, isDelayed, isFailed]);

  const progressPct = useMemo(() => {
    if (applicableStages.length <= 1) return 100;
    return Math.round((Math.max(0, currentStageIndex) / (applicableStages.length - 1)) * 100);
  }, [currentStageIndex, applicableStages.length]);

  const latestEventForStage = (stage: StageConfig): TrackingEvent | undefined => {
    const matches = history.filter((ev) => stage.statuses.includes(ev.status));
    return matches.length > 0 ? matches[matches.length - 1] : undefined;
  };

  return (
    <div
      aria-label="Shipment lifecycle progress"
      className={`rounded-xl border border-slate-200 bg-white ${compact ? 'p-3.5' : 'p-5'} space-y-4`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Shipment Lifecycle</h3>
          <p className="text-xs text-slate-500">
            Status: <span className="font-mono font-semibold text-slate-800">{status.replace(/_/g, ' ')}</span>
            {parcel.current_location ? ` · ${parcel.current_location}` : ''}
          </p>
        </div>

        {isDelayed && (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
            <AlertTriangle className="w-3.5 h-3.5" /> Hold / Exception
          </span>
        )}
        {isFailed && (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-red-50 text-red-700 border border-red-200">
            <XCircle className="w-3.5 h-3.5" /> {status.replace(/_/g, ' ')}
          </span>
        )}
      </div>

      {/* Stage Stepper */}
      <div className="relative pt-2">
        {/* Background track */}
        <div className="hidden md:block absolute top-6 left-5 right-5 h-1 bg-slate-200 rounded-full overflow-hidden">
          <div
            className={`h-full transition-all duration-300 ease-out rounded-full ${
              isFailed ? 'bg-red-500' : isDelayed ? 'bg-amber-500' : 'bg-emerald-500'
            }`}
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-3 relative">
          {applicableStages.map((stage, idx) => {
            const Icon = stage.icon;
            const isCompleted = status === 'DELIVERED' || idx < currentStageIndex;
            const isCurrent = !isCompleted && idx === currentStageIndex;
            const ev = latestEventForStage(stage);

            let badgeClasses = 'bg-slate-100 text-slate-400 border-slate-200';
            let textClass = 'text-slate-400';

            if (isCompleted) {
              badgeClasses = 'bg-emerald-50 text-emerald-600 border-emerald-300';
              textClass = 'text-slate-900 font-semibold';
            } else if (isCurrent) {
              if (isFailed) {
                badgeClasses = 'bg-red-50 text-red-600 border-red-300 ring-2 ring-red-100';
                textClass = 'text-red-700 font-semibold';
              } else if (isDelayed) {
                badgeClasses = 'bg-amber-50 text-amber-600 border-amber-300 ring-2 ring-amber-100';
                textClass = 'text-amber-700 font-semibold';
              } else {
                badgeClasses = 'bg-blue-600 text-white border-blue-600 ring-4 ring-blue-50';
                textClass = 'text-blue-700 font-semibold';
              }
            }

            return (
              <div key={stage.key} className="flex flex-col items-start md:items-center text-left md:text-center gap-1.5">
                <div
                  className={`w-8 h-8 rounded-full border flex items-center justify-center transition-all duration-200 ${badgeClasses}`}
                >
                  <Icon className="w-4 h-4" />
                </div>
                <span className={`text-[11px] leading-tight ${textClass}`}>{stage.label}</span>
                {!compact && ev && (
                  <span className="text-[10px] font-mono text-slate-500">
                    {new Date(ev.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                  </span>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
