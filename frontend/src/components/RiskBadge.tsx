import React from 'react';
import { AlertOctagon, AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import { MLRiskLevel } from '../types';

interface RiskBadgeProps {
  level?: MLRiskLevel | string | null;
  probability?: number | null;
}

export const RiskBadge: React.FC<RiskBadgeProps> = ({ level, probability }) => {
  const norm = (level || 'LOW').toUpperCase();
  const pct = probability != null ? ` (${Math.round(probability * 100)}%)` : '';

  if (norm === 'CRITICAL') {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-100 text-rose-900 border border-rose-300">
        <AlertOctagon className="w-3.5 h-3.5 text-rose-700 shrink-0" aria-hidden="true" />
        <span>CRITICAL RISK{pct}</span>
      </span>
    );
  }
  if (norm === 'HIGH') {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-orange-100 text-orange-900 border border-orange-300">
        <ShieldAlert className="w-3.5 h-3.5 text-orange-700 shrink-0" aria-hidden="true" />
        <span>HIGH RISK{pct}</span>
      </span>
    );
  }
  if (norm === 'MEDIUM') {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-amber-100 text-amber-900 border border-amber-300">
        <AlertTriangle className="w-3.5 h-3.5 text-amber-700 shrink-0" aria-hidden="true" />
        <span>MEDIUM RISK{pct}</span>
      </span>
    );
  }
  if (norm === 'NO_SLA') {
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-slate-100 text-slate-700 border border-slate-300">
        <Info className="w-3.5 h-3.5 text-slate-600 shrink-0" aria-hidden="true" />
        <span>NO PROMISED SLA</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-emerald-100 text-emerald-900 border border-emerald-300">
      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700 shrink-0" aria-hidden="true" />
      <span>LOW RISK{pct}</span>
    </span>
  );
};
