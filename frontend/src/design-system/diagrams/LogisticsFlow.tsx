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
      className={`rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 sm:p-6 transition-all ${className}`}
      style={{ boxShadow: 'var(--shadow-editorial)' }}
    >
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-5 border-b border-[#DDD3C5] dark:border-[#342F28]">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-[10px] font-bold tracking-wider uppercase px-2 py-0.5 rounded bg-[#EAE2D6] dark:bg-[#2D302A] text-[#777168] dark:text-[#A3998B]">
              OPERATIONAL LIFECYCLE
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-[#558A59] dark:bg-[#6CA570] animate-pulse" />
            <span className="text-xs font-mono text-[#777168] dark:text-[#A3998B]">Real-Time State Machine</span>
          </div>
          <h3 className="text-lg font-bold tracking-tight text-[#25231F] dark:text-[#EFE6D6] mt-1">
            End-to-End Logistics Custody Flow
          </h3>
          <p className="text-xs text-[#777168] dark:text-[#A3998B] mt-0.5">
            Click any stage to filter active shipments or inspect custody milestones.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleSimulateCycle}
            disabled={animatingIndex !== null}
            className="px-3 py-1.5 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#20221E] hover:bg-[#EAE2D6] dark:hover:bg-[#2D302A] text-xs font-mono font-semibold text-[#25231F] dark:text-[#EFE6D6] flex items-center gap-1.5 transition-colors cursor-pointer"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            <Play className="w-3 h-3 fill-current text-[#B76E43] dark:text-[#D07A4F]" />
            <span>Trace Flow</span>
          </button>

          {selectedStageId && (
            <button
              type="button"
              onClick={() => onSelectStage && onSelectStage('', [])}
              className="px-2.5 py-1.5 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#20221E] hover:bg-[#EAE2D6] text-xs font-mono text-[#777168] dark:text-[#A3998B] flex items-center gap-1"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Reset Filter</span>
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
                className={`relative rounded-xl border p-3.5 transition-all cursor-pointer select-none text-left flex flex-col justify-between ${
                  isSelected
                    ? 'bg-[#F6EDE6] dark:bg-[#31251E] border-[#B76E43] dark:border-[#D07A4F] ring-1 ring-[#B76E43] scale-[1.02]'
                    : isSimulating
                    ? 'bg-[#EEF3F8] dark:bg-[#1C242C] border-[#6686A3] dark:border-[#7899B8] ring-2 ring-[#6686A3]'
                    : 'bg-[#FBF8F2] dark:bg-[#252823] border-[#DDD3C5] dark:border-[#342F28] hover:border-[#B76E43] dark:hover:border-[#D07A4F] hover:bg-[#F4EFE7] dark:hover:bg-[#2A2E28]'
                }`}
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                {/* Step sequence & active pill */}
                <div className="flex items-center justify-between mb-2">
                  <span className="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-[#EAE2D6] dark:bg-[#2D302A] text-[#777168] dark:text-[#A3998B]">
                    {stage.sequence}
                  </span>

                  {/* Flow Arrow indicator to next step */}
                  {idx < LOGISTICS_STAGES.length - 1 && (
                    <ArrowRight className="w-3 h-3 text-[#A29B90] hidden lg:block" />
                  )}
                </div>

                {/* Icon & Live Count */}
                <div className="flex items-center justify-between my-2">
                  <div className={`p-2 rounded-lg border ${
                    isSelected
                      ? 'bg-[#B76E43] text-white border-[#9E5B33]'
                      : 'bg-[#F4EFE7] dark:bg-[#2D302A] border-[#DDD3C5] dark:border-[#342F28] text-[#B76E43] dark:text-[#D07A4F]'
                  }`}>
                    <Icon className="w-4 h-4" />
                  </div>

                  <span className="font-mono text-base font-bold text-[#25231F] dark:text-[#EFE6D6]">
                    {count}
                  </span>
                </div>

                {/* Stage Name & Summary */}
                <div>
                  <h4 className="font-bold text-xs text-[#25231F] dark:text-[#EFE6D6] tracking-tight leading-snug">
                    {stage.name}
                  </h4>
                  <p className="text-[10px] text-[#777168] dark:text-[#A3998B] mt-1 line-clamp-2 leading-tight">
                    {stage.description}
                  </p>
                </div>

                {/* Active marker dot */}
                {count > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-[#DDD3C5]/60 dark:border-[#342F28]/60 flex items-center justify-between text-[10px] font-mono text-[#558A59] dark:text-[#6CA570] font-semibold">
                    <span>Active Queue</span>
                    <span className="w-1.5 h-1.5 rounded-full bg-[#558A59] dark:bg-[#6CA570]" />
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
