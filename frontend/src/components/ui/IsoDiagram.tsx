import React, { useState, useEffect, useCallback } from 'react';
import { Play, Pause, ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react';
import { Button } from './Button';

export interface IsoNode {
  id: string;
  label: string;
  sublabel?: string;
  x: number;
  y: number;
}

export interface IsoEdge {
  id: string;
  from: string;
  to: string;
}

export interface IsoStep {
  title: string;
  caption: string;
  activeNodeId: string;
  activeEdgeId?: string;
}

export interface IsoDiagramProps {
  nodes?: IsoNode[];
  edges?: IsoEdge[];
  steps?: IsoStep[];
  className?: string;
  autoPlayIntervalMs?: number;
}

const DEFAULT_NODES: IsoNode[] = [
  { id: 'node-book', label: '1. Booking', sublabel: 'Digital Consignment', x: 100, y: 110 },
  { id: 'node-origin', label: '2. Origin Hub', sublabel: 'Sorting & QR Seal', x: 250, y: 110 },
  { id: 'node-linehaul', label: '3. Linehaul', sublabel: 'Sealed Corridor Transit', x: 400, y: 110 },
  { id: 'node-dest', label: '4. Dest Hub', sublabel: 'Inward Scan & Intake', x: 550, y: 110 },
  { id: 'node-lastmile', label: '5. Last-Mile', sublabel: '2-Opt Delivery Route', x: 700, y: 110 },
];

const DEFAULT_EDGES: IsoEdge[] = [
  { id: 'edge-1', from: 'node-book', to: 'node-origin' },
  { id: 'edge-2', from: 'node-origin', to: 'node-linehaul' },
  { id: 'edge-3', from: 'node-linehaul', to: 'node-dest' },
  { id: 'edge-4', from: 'node-dest', to: 'node-lastmile' },
];

const DEFAULT_STEPS: IsoStep[] = [
  {
    title: 'Consignment Creation',
    caption: 'Consignment registered with volumetric tariff and cryptographic QR custody token.',
    activeNodeId: 'node-book',
    activeEdgeId: 'edge-1',
  },
  {
    title: 'Origin Hub Sorting',
    caption: 'Inward scan at local branch; automated barcode verification and linehaul consolidation.',
    activeNodeId: 'node-origin',
    activeEdgeId: 'edge-2',
  },
  {
    title: 'Linehaul Transit',
    caption: 'Inter-hub corridor transit via sealed bags with SHA-256 custody chain checks.',
    activeNodeId: 'node-linehaul',
    activeEdgeId: 'edge-3',
  },
  {
    title: 'Destination Hub Inward',
    caption: 'Intake reconciliation at destination branch and automated courier run allocation.',
    activeNodeId: 'node-dest',
    activeEdgeId: 'edge-4',
  },
  {
    title: 'Last-Mile Delivery',
    caption: 'Driver dispatched on optimized 2-opt route with doorstep OTP/signature proof.',
    activeNodeId: 'node-lastmile',
  },
];

export const IsoDiagram: React.FC<IsoDiagramProps> = ({
  nodes = DEFAULT_NODES,
  edges = DEFAULT_EDGES,
  steps = DEFAULT_STEPS,
  className = '',
  autoPlayIntervalMs = 2400,
}) => {
  const [currentStepIndex, setCurrentStepIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);

  const currentStep = steps[currentStepIndex] || steps[0];

  const handleNext = useCallback(() => {
    setCurrentStepIndex((prev) => (prev < steps.length - 1 ? prev + 1 : 0));
  }, [steps.length]);

  const handlePrev = useCallback(() => {
    setCurrentStepIndex((prev) => (prev > 0 ? prev - 1 : steps.length - 1));
  }, [steps.length]);

  const handleReset = () => {
    setCurrentStepIndex(0);
    setIsPlaying(false);
  };

  const handleTogglePlay = () => {
    setIsPlaying((prev) => !prev);
  };

  // Keyboard navigation: Left/Right arrows, Space for play/pause
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;

      if (e.key === 'ArrowRight') {
        e.preventDefault();
        handleNext();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        handlePrev();
      } else if (e.key === ' ' || e.code === 'Space') {
        e.preventDefault();
        handleTogglePlay();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [handleNext, handlePrev]);

  // Autoplay loop
  useEffect(() => {
    if (!isPlaying) return;

    const interval = setInterval(() => {
      setCurrentStepIndex((prev) => {
        if (prev >= steps.length - 1) {
          setIsPlaying(false);
          return 0;
        }
        return prev + 1;
      });
    }, autoPlayIntervalMs);

    return () => clearInterval(interval);
  }, [isPlaying, steps.length, autoPlayIntervalMs]);

  const nodeMap = new Map(nodes.map((n) => [n.id, n]));

  return (
    <div className={`rounded-[16px] border border-[var(--color-line)] bg-[var(--color-surface)] p-6 shadow-card ${className}`}>
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-[var(--color-line)]">
        <div>
          <span className="tag-pill mb-1">INTERACTIVE STATE MACHINE</span>
          <h3 className="text-xl font-heading font-semibold text-[var(--color-ink)]">
            {currentStep.title}
          </h3>
        </div>

        {/* Pill Controls */}
        <div className="flex items-center gap-2 flex-wrap">
          <Button variant="secondary" size="sm" onClick={handlePrev} aria-label="Previous step">
            <ChevronLeft className="w-4 h-4" />
            <span className="hidden sm:inline">Prev</span>
          </Button>
          <Button variant="primary" size="sm" onClick={handleTogglePlay} aria-label={isPlaying ? 'Pause' : 'Play'}>
            {isPlaying ? <Pause className="w-4 h-4 fill-current" /> : <Play className="w-4 h-4 fill-current" />}
            <span>{isPlaying ? 'Pause' : 'Play'}</span>
          </Button>
          <Button variant="secondary" size="sm" onClick={handleNext} aria-label="Next step">
            <span className="hidden sm:inline">Next</span>
            <ChevronRight className="w-4 h-4" />
          </Button>
          <button
            type="button"
            onClick={handleReset}
            aria-label="Reset to step 1"
            className="p-2 rounded-full border border-[var(--color-line)] text-[var(--color-ink-2)] hover:bg-[var(--color-paper-2)] min-h-[44px] min-w-[44px] flex items-center justify-center cursor-pointer"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* SVG Isometric Canvas */}
      <div className="py-6 overflow-x-auto">
        <svg viewBox="0 0 800 220" className="w-full min-w-[680px] h-auto select-none" role="img" aria-label="Interactive step-through diagram">
          <line x1="50" y1="170" x2="750" y2="170" stroke="#e6d9c6" strokeWidth="1" strokeDasharray="4 4" />

          {/* Connectors */}
          {edges.map((edge) => {
            const from = nodeMap.get(edge.from);
            const to = nodeMap.get(edge.to);
            if (!from || !to) return null;
            const isActive = currentStep.activeEdgeId === edge.id;

            return (
              <g key={edge.id}>
                <path
                  d={`M ${from.x} ${from.y} L ${to.x} ${to.y}`}
                  stroke="#5f5446"
                  strokeWidth="2"
                  strokeLinecap="round"
                  opacity={isActive ? 1 : 0.35}
                />
                {isActive && (
                  <circle r="5" fill="#c4532d">
                    <animateMotion
                      path={`M ${from.x} ${from.y} L ${to.x} ${to.y}`}
                      dur="1.2s"
                      repeatCount="indefinite"
                    />
                  </circle>
                )}
              </g>
            );
          })}

          {/* Isometric Nodes */}
          {nodes.map((node, index) => {
            const isActive = currentStep.activeNodeId === node.id;

            return (
              <g
                key={node.id}
                onClick={() => setCurrentStepIndex(index)}
                className="cursor-pointer"
                transform={`translate(${node.x - 40}, ${node.y - 45})`}
              >
                <ellipse cx="40" cy="80" rx="36" ry="16" fill="#231c14" fillOpacity={isActive ? 0.12 : 0.05} />

                <g className={isActive ? 'animate-pulse-soft' : ''}>
                  <path
                    d="M 40 10 L 75 28 L 40 46 L 5 28 Z"
                    fill={isActive ? '#fbece5' : '#fffdf8'}
                    stroke={isActive ? '#c4532d' : '#231c14'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />
                  <path
                    d="M 5 28 L 40 46 L 40 68 L 5 50 Z"
                    fill="#faf4ea"
                    stroke={isActive ? '#c4532d' : '#231c14'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />
                  <path
                    d="M 75 28 L 40 46 L 40 68 L 75 50 Z"
                    fill="#e6d9c6"
                    stroke={isActive ? '#c4532d' : '#231c14'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />
                  <circle
                    cx="40"
                    cy="28"
                    r={isActive ? 6 : 4}
                    fill={isActive ? '#c4532d' : '#5f5446'}
                    stroke="#fffdf8"
                    strokeWidth="1.5"
                  />
                </g>

                <text x="40" y="102" textAnchor="middle" fill="#231c14" fontFamily="Fraunces" fontSize="12" fontWeight={isActive ? '600' : '500'}>
                  {node.label}
                </text>
                {node.sublabel && (
                  <text x="40" y="118" textAnchor="middle" fill="#5f5446" fontFamily="JetBrains Mono" fontSize="9.5">
                    {node.sublabel}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Caption Card */}
      <div className="mt-4 p-5 rounded-[10px] bg-[var(--color-paper-2)] border border-[var(--color-line)] flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div aria-live="polite" className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="font-mono text-xs font-bold text-[var(--color-accent)] tracking-wider uppercase">
              Step {currentStepIndex + 1} / {steps.length}
            </span>
            <span className="text-xs font-heading font-semibold text-[var(--color-ink)]">
              — {currentStep.title}
            </span>
          </div>
          <p className="text-xs sm:text-sm text-[var(--color-ink-2)] leading-relaxed">
            {currentStep.caption}
          </p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {steps.map((_, i) => (
            <button
              key={i}
              type="button"
              onClick={() => setCurrentStepIndex(i)}
              aria-label={`Jump to step ${i + 1}`}
              className={`w-3 h-3 rounded-full transition-all cursor-pointer ${
                i === currentStepIndex ? 'bg-[var(--color-accent)] scale-110' : 'bg-[var(--color-line)] hover:bg-[var(--color-ink-2)]'
              }`}
            />
          ))}
        </div>
      </div>
    </div>
  );
};
