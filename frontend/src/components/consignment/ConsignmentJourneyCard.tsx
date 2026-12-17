import React from 'react';
import {
  ArrowRight,
  GitBranch,
  History,
  RotateCcw,
  Truck,
} from 'lucide-react';
import { Badge } from '../Badge';

interface ConsignmentJourneyCardProps {
  journey: any;
  middleMileApplicable: boolean;
}

const MODEL_LABELS: Record<string, string> = {
  MODEL_A_DIRECT_SAME_HUB: 'Model A — Direct / Same-Hub Fulfillment (No Middle-Mile)',
  MODEL_B_TWO_HUB_DIRECT: 'Model B — Origin Hub to Destination Hub Linehaul',
  MODEL_C_MULTI_HOP: 'Model C — Multi-Hop Regional Hub Relay Corridor',
  UNPLANNED: 'Dynamic Plan Pending Confirmation',
};

export const ConsignmentJourneyCard: React.FC<ConsignmentJourneyCardProps> = ({
  journey,
  middleMileApplicable,
}) => {
  const legs = journey?.legs || [];
  const forwardLegs = legs.filter((l: any) => l.direction !== 'REVERSE_RTO');
  const reverseLegs = legs.filter((l: any) => l.direction === 'REVERSE_RTO');
  const replanHistory = journey?.replanning_history || [];

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="w-4 h-4 text-[#1558C9]" />
              <h3 className="text-sm font-bold text-[var(--ink)]">End-to-End Shipment Journey</h3>
            </div>
            <p className="text-xs text-[var(--ink-muted)] mt-0.5">
              {MODEL_LABELS[journey?.journey_model || 'UNPLANNED'] || journey?.journey_model}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {journey?.journey_status && <Badge status={journey.journey_status} />}
            <span className="font-mono px-2.5 py-0.5 rounded-full bg-[var(--surface-2)] text-[var(--ink-2)]">
              v{journey?.journey_version ?? 1} · {journey?.planned_distance_km != null ? `${Number(journey.planned_distance_km).toFixed(1)} km` : 'Distance pending'}
            </span>
          </div>
        </div>

        {!middleMileApplicable && (
          <div className="rounded-xl border border-blue-200 bg-blue-50/60 px-3.5 py-2.5 text-xs text-blue-900">
            Same-hub / direct routing active — middle-mile inter-hub consolidation stages are skipped automatically.
          </div>
        )}

        {legs.length === 0 ? (
          <div className="py-6 text-center text-xs text-[var(--ink-muted)]">
            No discrete journey legs planned yet. Confirm branch/hub plan during booking review to generate legs.
          </div>
        ) : (
          <div className="space-y-4">
            {/* Forward Corridor Legs */}
            <div className="space-y-2">
              <div className="text-[11px] font-mono uppercase tracking-wider text-[var(--ink-3)]">
                Forward Fulfillment Corridor ({forwardLegs.length} {forwardLegs.length === 1 ? 'Leg' : 'Legs'})
              </div>
              <div className="space-y-2.5">
                {forwardLegs.map((leg: any) => (
                  <div
                    key={leg.id}
                    className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/50 p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="w-6 h-6 rounded-full bg-[#030407] text-[#D4FF24] font-mono font-bold text-[11px] inline-flex items-center justify-center">
                          {leg.sequence_order}
                        </span>
                        <span className="font-mono font-bold text-[#1558C9]">
                          {(leg.leg_type || 'LEG').replace(/_/g, ' ')}
                        </span>
                        <Badge status={leg.status || 'PENDING'} />
                        {leg.leg_version > 1 && (
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-100 text-amber-800">
                            Replanned v{leg.leg_version}
                          </span>
                        )}
                      </div>
                      <div className="font-semibold text-[var(--ink)] flex flex-wrap items-center gap-1.5">
                        <span>{leg.source_label}</span>
                        <ArrowRight className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                        <span>{leg.dest_label}</span>
                      </div>
                      <div className="text-[11px] text-[var(--ink-muted)] flex flex-wrap items-center gap-3">
                        {leg.estimated_distance_km != null && (
                          <span>Est. {Number(leg.estimated_distance_km).toFixed(1)} km</span>
                        )}
                        {leg.estimated_duration_min != null && (
                          <span>~{Math.round(leg.estimated_duration_min)} min</span>
                        )}
                        {leg.assigned_agent && (
                          <span>Agent: {leg.assigned_agent.display}</span>
                        )}
                        {leg.assigned_vehicle && (
                          <span className="inline-flex items-center gap-1">
                            <Truck className="w-3 h-3" /> {leg.assigned_vehicle.vehicle_number}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Reverse Return-to-Origin (RTO) Legs */}
            {reverseLegs.length > 0 && (
              <div className="space-y-2 pt-2 border-t border-[var(--border)]">
                <div className="text-[11px] font-mono uppercase tracking-wider text-rose-700 flex items-center gap-1.5">
                  <RotateCcw className="w-3.5 h-3.5" />
                  Reverse RTO Logistics Corridor ({reverseLegs.length})
                </div>
                <div className="space-y-2">
                  {reverseLegs.map((leg: any) => (
                    <div
                      key={leg.id}
                      className="rounded-xl border border-rose-200 bg-rose-50/50 p-3.5 text-xs space-y-1"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-rose-800">
                          Leg #{leg.sequence_order} · {leg.leg_type}
                        </span>
                        <Badge status={leg.status} />
                      </div>
                      <div className="font-semibold text-[var(--ink)] flex items-center gap-1.5">
                        <span>{leg.source_label}</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                        <span>{leg.dest_label}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {replanHistory.length > 0 && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 shadow-xs space-y-2">
          <div className="flex items-center gap-2 text-xs font-bold text-[var(--ink)]">
            <History className="w-4 h-4 text-[#1558C9]" />
            Dynamic Journey Replanning History ({replanHistory.length})
          </div>
          <div className="space-y-1.5 text-xs">
            {replanHistory.map((rep: any, idx: number) => (
              <div key={idx} className="rounded-lg bg-[var(--surface-2)] p-2.5">
                <div className="font-mono font-semibold">{rep.reason || 'Dynamic Replan'}</div>
                <div className="text-[11px] text-[var(--ink-muted)]">
                  {rep.timestamp || rep.replanned_at || ''} {rep.version ? `· Version ${rep.version}` : ''}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
