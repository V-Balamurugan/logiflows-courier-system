import React from 'react';
import { Check } from 'lucide-react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export interface StepItem {
  id: string;
  title: string;
  description?: string;
}

export interface StepperProps {
  steps: StepItem[];
  currentStepIndex: number;
  onStepClick?: (index: number) => void;
  className?: string;
}

export const Stepper: React.FC<StepperProps> = ({
  steps,
  currentStepIndex,
  onStepClick,
  className,
}) => {
  return (
    <div className={twMerge('w-full py-4', className)}>
      <div className="flex items-center justify-between relative">
        <div className="absolute top-1/2 left-0 right-0 h-0.5 bg-[var(--color-line)] -translate-y-1/2 z-0" />
        {steps.map((step, idx) => {
          const isDone = idx < currentStepIndex;
          const isCurrent = idx === currentStepIndex;

          return (
            <div
              key={step.id}
              onClick={() => onStepClick && onStepClick(idx)}
              className={clsx(
                'relative z-10 flex flex-col items-center select-none',
                onStepClick && 'cursor-pointer'
              )}
            >
              <div
                className={clsx(
                  'w-9 h-9 rounded-full flex items-center justify-center font-mono text-xs font-bold transition-all duration-200 border-2',
                  isDone
                    ? 'bg-[var(--color-success)] text-[var(--color-paper)] border-[var(--color-success)]'
                    : isCurrent
                    ? 'bg-[var(--color-accent)] text-[var(--color-paper)] border-[var(--color-accent)] shadow-card'
                    : 'bg-[var(--color-surface)] text-[var(--color-ink-3)] border-[var(--color-line)]'
                )}
              >
                {isDone ? <Check className="w-4 h-4" /> : idx + 1}
              </div>
              <span
                className={clsx(
                  'mt-2 text-[11px] font-heading font-semibold text-center whitespace-nowrap hidden sm:block',
                  isCurrent ? 'text-[var(--color-ink)]' : 'text-[var(--color-ink-2)]'
                )}
              >
                {step.title}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
