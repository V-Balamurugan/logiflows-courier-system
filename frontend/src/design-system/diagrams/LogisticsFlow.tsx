import React, { useState } from 'react';
import { 
  PackagePlus, 
  Send, 
  GitBranch, 
  Truck, 
  Box, 
  Navigation, 
  CheckCircle2, 
  ArrowRight,
  Play,
  RotateCcw
} from 'lucide-react';

export interface FlowStage {
  id: string;
  sequence: string;
  name: string;
  shortLabel: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  statusKeys: string[];
}

export const LOGISTICS_STAGES: FlowStage[] = [
  {
    id: 'stage-booked',
    sequence: '01',
    name: 'Order Booking',
    shortLabel: 'Booked',
    description: 'Consignment created & digital manifest generated',
    icon: PackagePlus,
    statusKeys: ['BOOKED', 'DRAFT'],
  },
  {
    id: 'stage-pickup',
    sequence: '02',
    name: 'First-Mile Pickup',
    shortLabel: 'Pickup',
    description: 'Assigned courier in route to shipper location',
    icon: Send,
    statusKeys: ['PICKUP_SCHEDULED', 'PICKED_UP'],
  },
  {
    id: 'stage-origin',
    sequence: '03',
    name: 'Origin Hub',
    shortLabel: 'Origin Hub',
    description: 'Inbound barcode scan, sorting & consolidation',
    icon: GitBranch,
    statusKeys: ['AT_ORIGIN_BRANCH'],
  },
  {
    id: 'stage-linehaul',
    sequence: '04',
    name: 'Linehaul Transfer',
    shortLabel: 'Linehaul',
    description: 'Inter-hub transit via sealed consolidation bags',
    icon: Truck,
    statusKeys: ['IN_TRANSIT', 'SEALED'],
  },
  {
    id: 'stage-dest',
    sequence: '05',
    name: 'Destination Hub',
    shortLabel: 'Dest Hub',
    description: 'Debagging, intake scan & route allocation',
    icon: Box,
    statusKeys: ['AT_DESTINATION_BRANCH', 'ARRIVED'],
  },
  {
    id: 'stage-lastmile',
    sequence: '06',
    name: 'Last-Mile Delivery',
    shortLabel: 'Out for Delivery',
    description: 'Dispatched with agent on optimized route',
    icon: Navigation,
    statusKeys: ['OUT_FOR_DELIVERY', 'IN_PROGRESS'],
  },
  {
    id: 'stage-delivered',
    sequence: '07',
    name: 'Completed',
    shortLabel: 'Delivered',
    description: 'Customer signature / QR custody verification verified',
    icon: CheckCircle2,
    statusKeys: ['DELIVERED', 'COMPLETED'],
  },
];

interface LogisticsFlowProps {
  statusCounts?: Record<string, number>;
  selectedStageId?: string | null;
  onSelectStage?: (stageId: string, statusKeys: string[]) => void;
  className?: string;
}

export const LogisticsFlow: React.FC<LogisticsFlowProps> = ({
  statusCounts = {},
  selectedStageId,
  onSelectStage,
  className = '',
}) => {
  const [animatingIndex, setAnimatingIndex] = useState<number | null>(null);

  const getStageCount = (stage: FlowStage): number => {
    return stage.statusKeys.reduce((acc, key) => acc + (statusCounts[key] || 0), 0);
  };

  const handleSimulateCycle = () => {
    let step = 0;
    setAnimatingIndex(0);
    const interval = setInterval(() => {
      step += 1;
      if (step >= LOGISTICS_STAGES.length) {
        clearInterval(interval);
        setTimeout(() => setAnimatingIndex(null), 1000);
      } else {
        setAnimatingIndex(step);
      }
    }, 700);
  };

  return (
    <div
      className={`rounded-[14px] border border-[var(--border)] bg-[var(--surface)] p-6 shadow-[var(--shadow)] ${className}`}
    >
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-5 border-b border-[var(--border)]">
        <div>
          <div className="flex items-center gap-2">
            <span className="tag-pill">
              OPERATIONAL LIFECYCLE
            </span>
            <span className="w-2 h-2 rounded-full bg-[var(--accent-2)] animate-pulse" />
            <span className="text-xs font-mono text-[var(--ink-muted)]">Real-Time State Machine</span>
          </div>
          <h3 className="text-lg font-heading font-semibold tracking-tight text-[var(--ink)] mt-1.5">
            End-to-End Logistics Custody Flow
          </h3>
          <p className="text-xs text-[var(--ink-muted)] mt-0.5">
            Click any stage to filter active shipments or inspect custody milestones.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleSimulateCycle}
            disabled={animatingIndex !== null}
            className="btn-pill btn-pill-secondary py-1 px-3 text-xs"
          >
            <Play className="w-3.5 h-3.5 fill-current text-[var(--accent)]" />
            <span>Trace Flow</span>
          </button>

          {selectedStageId && (
            <button
              type="button"
              onClick={() => onSelectStage && onSelectStage('', [])}
              className="p-2 rounded-full border border-[var(--border)] text-[var(--ink-muted)] hover:bg-[var(--surface-2)] text-xs font-mono flex items-center gap-1 cursor-pointer min-h-[44px]"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span className="text-xs">Reset</span>
            </button>
          )}
        </div>
      </div>

      {/* Interactive Horizontal Flow Grid */}
      <div className="pt-6 overflow-x-auto pb-2">
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 min-w-[700px] lg:min-w-0">
          {LOGISTICS_STAGES.map((stage, idx) => {
            const Icon = stage.icon;
            const count = getStageCount(stage);
            const isSelected = selectedStageId === stage.id;
            const isSimulating = animatingIndex === idx;

            return (
              <div
                key={stage.id}
                onClick={() => onSelectStage && onSelectStage(stage.id, stage.statusKeys)}
                className={`relative rounded-[12px] border p-3.5 transition-all cursor-pointer select-none text-left flex flex-col justify-between ${
                  isSelected
                    ? 'bg-[var(--accent-subtle)] border-[var(--accent)] ring-2 ring-[var(--accent)] scale-[1.02]'
                    : isSimulating
                    ? 'bg-[#eef3f8] border-[var(--status-info)] ring-2 ring-[var(--status-info)]'
                    : 'bg-[var(--surface-2)]/40 border-[var(--border)] hover:border-[var(--accent)] hover:bg-[var(--surface-2)]'
                }`}
                style={{ boxShadow: 'var(--shadow-sm)' }}
              >
                {/* Step sequence & active pill */}
                <div className="flex items-center justify-between mb-2">
                  <span className="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-muted)] border border-[var(--border)]">
                    {stage.sequence}
                  </span>

                  {/* Flow Arrow indicator to next step */}
                  {idx < LOGISTICS_STAGES.length - 1 && (
                    <ArrowRight className="w-3 h-3 text-[var(--ink-subtle)] hidden lg:block" />
                  )}
                </div>

                {/* Icon & Live Count */}
                <div className="flex items-center justify-between my-2">
                  <div className={`p-2 rounded-full border ${
                    isSelected
                      ? 'bg-[var(--accent)] text-[#fbf6ee] border-transparent'
                      : 'bg-[var(--surface)] border-[var(--border)] text-[var(--accent)]'
                  }`}>
                    <Icon className="w-4 h-4" />
                  </div>

                  <span className="font-mono text-base font-bold text-[var(--ink)]">
                    {count}
                  </span>
                </div>

                {/* Stage Name & Summary */}
                <div>
                  <h4 className="font-heading font-semibold text-xs text-[var(--ink)] tracking-tight leading-snug">
                    {stage.name}
                  </h4>
                  <p className="text-[10px] text-[var(--ink-muted)] mt-1 line-clamp-2 leading-tight">
                    {stage.description}
                  </p>
                </div>

                {/* Active marker dot */}
                {count > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-[var(--border)] flex items-center justify-between text-[10px] font-mono text-[var(--accent-2)] font-semibold">
                    <span>Active Queue</span>
                    <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent-2)]" />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
