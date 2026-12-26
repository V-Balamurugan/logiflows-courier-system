import React, { useState, useEffect, useCallback } from 'react';
import { Play, Pause, ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react';

export interface DiagramNode {
  id: string;
  label: string;
  sublabel?: string;
  x: number;
  y: number;
  type?: 'hub' | 'truck' | 'parcel' | 'lock' | 'route' | 'user';
}

export interface DiagramEdge {
  id: string;
  from: string;
  to: string;
}

export interface DiagramStep {
  title: string;
  caption: string;
  activeNodeId: string;
  activeEdgeId?: string;
}

interface StepDiagramProps {
  nodes?: DiagramNode[];
  edges?: DiagramEdge[];
  steps?: DiagramStep[];
  className?: string;
  autoPlayIntervalMs?: number;
}

const DEFAULT_NODES: DiagramNode[] = [
  { id: 'node-book', label: '1. Booking', sublabel: 'Digital Consignment', x: 100, y: 120, type: 'parcel' },
  { id: 'node-origin', label: '2. Origin Hub', sublabel: 'Sorting & QR Seal', x: 250, y: 120, type: 'hub' },
  { id: 'node-linehaul', label: '3. Linehaul', sublabel: 'Sealed Corridor Transit', x: 400, y: 120, type: 'truck' },
  { id: 'node-dest', label: '4. Dest Hub', sublabel: 'Inward Scan & Allocation', x: 550, y: 120, type: 'hub' },
  { id: 'node-lastmile', label: '5. Last-Mile', sublabel: 'Optimized Delivery', x: 700, y: 120, type: 'route' },
];

const DEFAULT_EDGES: DiagramEdge[] = [
  { id: 'edge-1', from: 'node-book', to: 'node-origin' },
  { id: 'edge-2', from: 'node-origin', to: 'node-linehaul' },
  { id: 'edge-3', from: 'node-linehaul', to: 'node-dest' },
  { id: 'edge-4', from: 'node-dest', to: 'node-lastmile' },
];

const DEFAULT_STEPS: DiagramStep[] = [
  {
    title: 'Consignment Creation',
    caption: 'Sender registers parcel details; volumetric tariff is locked and digital QR custody manifest generated.',
    activeNodeId: 'node-book',
    activeEdgeId: 'edge-1',
  },
  {
    title: 'Origin Hub Consolidation',
    caption: 'Consignment arrives at local branch; staff verify barcode integrity and bag items into linehaul manifest.',
    activeNodeId: 'node-origin',
    activeEdgeId: 'edge-2',
  },
  {
    title: 'Linehaul Corridor Dispatch',
    caption: 'Sealed consolidation bags are loaded onto linehaul fleet vehicles with cryptographic custody verification.',
    activeNodeId: 'node-linehaul',
    activeEdgeId: 'edge-3',
  },
  {
    title: 'Destination Hub Inward',
    caption: 'Destination hub receives manifest, scans security seals, reconciles discrepancies, and prepares dispatch runs.',
    activeNodeId: 'node-dest',
    activeEdgeId: 'edge-4',
  },
  {
    title: 'Last-Mile Delivery',
    caption: 'Courier dispatched with constraint-optimized 2-opt route; recipient provides digital OTP/signature at doorstep.',
    activeNodeId: 'node-lastmile',
  },
];

export const StepDiagram: React.FC<StepDiagramProps> = ({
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

  // Node position lookup
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));

  return (
    <div
      className={`rounded-[14px] border border-[var(--border)] bg-[var(--surface)] p-6 shadow-[var(--shadow)] ${className}`}
    >
      {/* Top Header & Step Progress Tracker */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-[var(--border)]">
        <div>
          <span className="tag-pill mb-1.5">
            INTERACTIVE STATE MACHINE
          </span>
          <h3 className="text-xl font-heading font-semibold text-[var(--ink)]">
            {currentStep.title}
          </h3>
        </div>

        {/* Step controls styled as pill buttons with progress dots */}
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={handlePrev}
            aria-label="Previous step"
            className="btn-pill btn-pill-secondary py-1 px-3 text-xs"
          >
            <ChevronLeft className="w-4 h-4" />
            <span className="hidden sm:inline">Prev</span>
          </button>

          <button
            type="button"
            onClick={handleTogglePlay}
            aria-label={isPlaying ? 'Pause auto-advance' : 'Play auto-advance'}
            className="btn-pill btn-pill-primary py-1 px-3 text-xs"
          >
            {isPlaying ? <Pause className="w-4 h-4 fill-current" /> : <Play className="w-4 h-4 fill-current" />}
            <span>{isPlaying ? 'Pause' : 'Play'}</span>
          </button>

          <button
            type="button"
            onClick={handleNext}
            aria-label="Next step"
            className="btn-pill btn-pill-secondary py-1 px-3 text-xs"
          >
            <span className="hidden sm:inline">Next</span>
            <ChevronRight className="w-4 h-4" />
          </button>

          <button
            type="button"
            onClick={handleReset}
            aria-label="Reset to step 1"
            className="p-2 rounded-full border border-[var(--border)] text-[var(--ink-muted)] hover:bg-[var(--surface-2)] transition-colors min-h-[44px] min-w-[44px] flex items-center justify-center cursor-pointer"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* SVG Canvas with Isometric Nodes, Connectors and Traveling Packets */}
      <div className="py-6 overflow-x-auto">
        <svg
          viewBox="0 0 800 240"
          className="w-full min-w-[680px] h-auto select-none"
          role="img"
          aria-label="Interactive step-through diagram"
        >
          {/* Ground baseline */}
          <line x1="50" y1="180" x2="750" y2="180" stroke="#e0d2bf" strokeWidth="1" strokeDasharray="4 4" />

          {/* Connectors between nodes: 2px --ink-muted lines */}
          {edges.map((edge) => {
            const fromNode = nodeMap.get(edge.from);
            const toNode = nodeMap.get(edge.to);
            if (!fromNode || !toNode) return null;

            const isActive = currentStep.activeEdgeId === edge.id;

            return (
              <g key={edge.id}>
                {/* Base connector line */}
                <path
                  d={`M ${fromNode.x} ${fromNode.y} L ${toNode.x} ${toNode.y}`}
                  stroke="#6b5d4f"
                  strokeWidth="2"
                  strokeLinecap="round"
                  opacity={isActive ? 1 : 0.35}
                />

                {/* Animated Packet Traveling along active path */}
                {isActive && (
                  <circle r="5" fill="#c8553d">
                    <animateMotion
                      path={`M ${fromNode.x} ${fromNode.y} L ${toNode.x} ${toNode.y}`}
                      dur="1.2s"
                      repeatCount="indefinite"
                    />
                  </circle>
                )}
              </g>
            );
          })}

          {/* Diagram Nodes: Isometric blocks with ink outline; active gets accent outline + soft pulse */}
          {nodes.map((node, index) => {
            const isActive = currentStep.activeNodeId === node.id;

            return (
              <g
                key={node.id}
                onClick={() => setCurrentStepIndex(index)}
                className="cursor-pointer"
                transform={`translate(${node.x - 40}, ${node.y - 45})`}
              >
                {/* Ground Shadow */}
                <ellipse cx="40" cy="80" rx="36" ry="16" fill="#2b2118" fillOpacity={isActive ? 0.12 : 0.05} />

                {/* Isometric 3D Node Block */}
                <g className={isActive ? 'animate-pulse-soft' : ''}>
                  {/* Top face */}
                  <path
                    d="M 40 10 L 75 28 L 40 46 L 5 28 Z"
                    fill={isActive ? '#faebe6' : '#fbf6ee'}
                    stroke={isActive ? '#c8553d' : '#2b2118'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />
                  {/* Left face */}
                  <path
                    d="M 5 28 L 40 46 L 40 68 L 5 50 Z"
                    fill={isActive ? '#efe3d3' : '#efe3d3'}
                    stroke={isActive ? '#c8553d' : '#2b2118'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />
                  {/* Right face */}
                  <path
                    d="M 75 28 L 40 46 L 40 68 L 75 50 Z"
                    fill={isActive ? '#e0d2bf' : '#e0d2bf'}
                    stroke={isActive ? '#c8553d' : '#2b2118'}
                    strokeWidth={isActive ? 2 : 1.5}
                  />

                  {/* Active highlight dot */}
                  <circle
                    cx="40"
                    cy="28"
                    r={isActive ? 6 : 4}
                    fill={isActive ? '#c8553d' : '#6b5d4f'}
                    stroke="#fbf6ee"
                    strokeWidth="1.5"
                  />
                </g>

                {/* Node Text Labels */}
                <text
                  x="40"
                  y="102"
                  textAnchor="middle"
                  fill="#2b2118"
                  fontFamily="Fraunces"
                  fontSize="12"
                  fontWeight={isActive ? '600' : '500'}
                >
                  {node.label}
                </text>
                {node.sublabel && (
                  <text
                    x="40"
                    y="118"
                    textAnchor="middle"
                    fill="#6b5d4f"
                    fontFamily="JetBrains Mono"
                    fontSize="9.5"
                  >
                    {node.sublabel}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Caption Panel: --surface card with mono step indicator & accessible screen-reader live region */}
      <div className="mt-4 p-5 rounded-[10px] bg-[var(--surface-2)]/60 border border-[var(--border)] flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div aria-live="polite" className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="font-mono text-xs font-bold text-[var(--accent)] tracking-wider uppercase">
              Step {currentStepIndex + 1} / {steps.length}
            </span>
            <span className="text-xs font-heading font-semibold text-[var(--ink)]">
              — {currentStep.title}
            </span>
          </div>
          <p className="text-xs sm:text-sm text-[var(--ink-muted)] leading-relaxed">
            {currentStep.caption}
          </p>
        </div>

        {/* Interactive Progress Dots */}
        <div className="flex items-center gap-1.5 shrink-0">
          {steps.map((_, i) => (
            <button
              key={i}
              type="button"
              onClick={() => setCurrentStepIndex(i)}
              aria-label={`Jump to step ${i + 1}`}
              className={`w-3 h-3 rounded-full transition-all cursor-pointer ${
                i === currentStepIndex
                  ? 'bg-[var(--accent)] scale-110'
                  : 'bg-[var(--border)] hover:bg-[var(--ink-muted)]'
              }`}
            />
          ))}
        </div>
      </div>
    </div>
  );
};
