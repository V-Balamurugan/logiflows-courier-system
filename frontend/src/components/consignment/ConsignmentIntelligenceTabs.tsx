import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CreditCard,
  Download,
  FileText,
  History,
  MapPin,
  Package,
  Radio,
  ShieldCheck,
  Truck,
  UserCheck,
} from 'lucide-react';
import { Badge } from '../Badge';
import { TamilNaduMap } from '../TamilNaduMap';
import { ConsignmentJourneyCard } from './ConsignmentJourneyCard';

export type ConsignmentTabId =
  | 'overview'
  | 'journey'
  | 'tracking'
  | 'assignments'
  | 'hubs'
  | 'transportation'
  | 'custody'
  | 'activity'
  | 'payments'
  | 'exceptions'
  | 'documents';

interface ConsignmentIntelligenceTabsProps {
  intelligence: any;
  activeTab: ConsignmentTabId;
  onChangeTab: (tab: ConsignmentTabId) => void;
  onVerifyChain: () => void;
  onDownloadLabel: () => void;
  onLoadMoreTimeline: () => void;
  timelineLoading?: boolean;
  onSupervisorOverride?: (action: 'ASSIGN' | 'REASSIGN' | 'CANCEL') => void;
}

const ALL_TABS: { id: ConsignmentTabId; label: string; staffOnly?: boolean }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'journey', label: 'Journey' },
  { id: 'tracking', label: 'Live Tracking' },
  { id: 'assignments', label: 'Assignments', staffOnly: true },
  { id: 'hubs', label: 'Hub Ops', staffOnly: true },
  { id: 'transportation', label: 'Transportation' },
  { id: 'custody', label: 'Custody' },
  { id: 'activity', label: 'Activity' },
  { id: 'payments', label: 'Payments' },
  { id: 'exceptions', label: 'Exceptions', staffOnly: true },
  { id: 'documents', label: 'Documents' },
];

export const ConsignmentIntelligenceTabs: React.FC<ConsignmentIntelligenceTabsProps> = ({
  intelligence,
  activeTab,
  onChangeTab,
  onVerifyChain,
  onDownloadLabel,
  onLoadMoreTimeline,
  timelineLoading = false,
  onSupervisorOverride,
}) => {
  const [activityCategory, setActivityCategory] = useState<string>('ALL');
  const [activitySearch, setActivitySearch] = useState<string>('');

  const viewerRole = intelligence?.viewer_role || 'CUSTOMER';
  const isStaff = viewerRole !== 'CUSTOMER';
  const isSupervisor = ['BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'].includes(viewerRole);

  const visibleTabs = useMemo(
    () => ALL_TABS.filter((t) => !t.staffOnly || isStaff),
    [isStaff],
  );

  const summary = intelligence?.summary || {};
  const statuses = intelligence?.statuses || {};
  const holder = intelligence?.custody_holder || {};
  const trackingSrc = intelligence?.tracking_source || {};
  const sender = intelligence?.sender_and_receiver?.sender || {};
  const receiver = intelligence?.sender_and_receiver?.receiver || {};
  const specs = intelligence?.parcel_specs || {};
  const hubs = intelligence?.hubs || {};
  const journey = intelligence?.journey || {};
  const middleMile = intelligence?.middle_mile || {};
  const firstMile = intelligence?.first_mile || {};
  const originHubOps = intelligence?.origin_hub_ops || {};
  const destHubOps = intelligence?.dest_hub_ops || {};
  const lastMile = intelligence?.last_mile || {};
  const assignments = intelligence?.assignments || [];
  const custodyChain = intelligence?.custody_chain || {};
  const timeline = intelligence?.activity_timeline || { items: [], total_count: 0, has_more: false };
  const finance = intelligence?.financial_summary || {};
  const excReturns = intelligence?.exceptions_and_returns || {};
  const docs = intelligence?.documents || {};
  const actions = intelligence?.next_allowed_actions?.actions || [];

  const filteredTimeline = useMemo(() => {
    return (timeline.items || []).filter((item: any) => {
      if (activityCategory !== 'ALL' && item.category !== activityCategory) return false;
      if (activitySearch.trim()) {
        const q = activitySearch.trim().toLowerCase();
        const hay = `${item.title || ''} ${item.description || ''} ${item.actor_name || ''} ${item.location || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [timeline.items, activityCategory, activitySearch]);

  const liveMapVehicle = useMemo(() => {
    if (trackingSrc.latitude == null || trackingSrc.longitude == null) return null;
    return {
      latitude: Number(trackingSrc.latitude),
      longitude: Number(trackingSrc.longitude),
      label: `${trackingSrc.source_label} (${trackingSrc.freshness?.label || ''})`,
      isSimulated: false,
      lastUpdated: trackingSrc.freshness?.label,
    };
  }, [trackingSrc]);

  return (
    <div className="space-y-4">
      {/* Scrollable Horizontal Tab Navigation */}
      <div className="flex items-center gap-1.5 overflow-x-auto pb-1 border-b border-[var(--border)]">
        {visibleTabs.map((tab) => {
          const isAct = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChangeTab(tab.id)}
              className={`shrink-0 px-3.5 py-2 rounded-t-xl text-xs font-bold border-b-2 transition cursor-pointer ${
                isAct
                  ? 'border-[#1558C9] text-[#1558C9] bg-[#EFF6FF]/60'
                  : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)]'
              }`}
            >
              {tab.label}
              {tab.id === 'exceptions' && (excReturns.open_exception_count || 0) > 0 && (
                <span className="ml-1.5 px-1.5 py-0.2 rounded-full bg-red-600 text-white text-[10px]">
                  {excReturns.open_exception_count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* OVERVIEW TAB */}
      {activeTab === 'overview' && (
        <div className="space-y-4">
          {/* Status Matrix + Custody Holder */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
              <h3 className="text-sm font-bold text-[var(--ink)]">Live Consignment State Matrix</h3>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                {[
                  { k: 'Overall Status', v: statuses.overall },
                  { k: 'Current Leg', v: statuses.current_leg_status || 'UNPLANNED' },
                  { k: 'Assignment', v: statuses.assignment_status || 'NONE' },
                  { k: 'Linehaul Trip', v: statuses.trip_status || (hubs.middle_mile_applicable ? 'PENDING' : 'SKIPPED_DIRECT') },
                  { k: 'Custody Integrity', v: statuses.custody_status || 'VERIFIED' },
                  { k: 'Payment / SLA', v: `${statuses.payment_status || 'PENDING'} · ${summary.delay_indicator || 'NO_SLA'}` },
                ].map((cell) => (
                  <div key={cell.k} className="rounded-xl bg-[var(--surface-2)]/70 p-3">
                    <div className="text-[11px] text-[var(--ink-muted)]">{cell.k}</div>
                    <div className="mt-1 font-mono font-bold text-[var(--ink)]">{cell.v}</div>
                  </div>
                ))}
              </div>
              {summary.ml_risk && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 px-3.5 py-2.5 text-xs text-indigo-950 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <strong>AI ETA Intelligence:</strong> Risk {summary.ml_risk.risk_level} · Delay Prob{' '}
                    {summary.ml_risk.delay_probability != null
                      ? `${Math.round(Number(summary.ml_risk.delay_probability) * 100)}%`
                      : 'N/A'}
                  </span>
                  {summary.ml_risk.predicted_delivery_at && (
                    <span className="font-mono text-[11px]">
                      Predicted Delivery: {new Date(summary.ml_risk.predicted_delivery_at).toLocaleString()}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
              <div className="flex items-center gap-2 text-sm font-bold text-[var(--ink)]">
                <UserCheck className="w-4 h-4 text-[#1558C9]" />
                Current Physical Custody Holder
              </div>
              <div className="rounded-xl bg-[#030407] text-white p-3.5 space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-[#D4FF24]">
                  {holder.holder_type || 'UNSPECIFIED'}
                </div>
                <div className="text-sm font-bold">{holder.label || 'Awaiting Scan'}</div>
                {holder.branch && (
                  <div className="text-xs text-slate-300">Facility: {holder.branch.label}</div>
                )}
                {holder.vehicle && (
                  <div className="text-xs font-mono text-slate-300">Vehicle: {holder.vehicle.vehicle_number}</div>
                )}
              </div>

              {actions.length > 0 && (
                <div className="space-y-1.5 pt-1">
                  <div className="text-[11px] font-bold text-[var(--ink-muted)] uppercase">Next Operational Actions</div>
                  {actions.map((act: any) => (
                    <div
                      key={act.action_code}
                      title={act.blocked_reason || undefined}
                      className={`rounded-lg border px-2.5 py-2 text-xs flex items-center justify-between gap-2 ${
                        act.enabled ? 'border-emerald-200 bg-emerald-50/50' : 'border-slate-200 bg-slate-50 text-slate-500'
                      }`}
                    >
                      <span className="font-semibold">{act.label}</span>
                      {act.enabled ? (
                        isSupervisor && act.kind === 'SUPERVISOR_OVERRIDE' && onSupervisorOverride ? (
                          <button
                            type="button"
                            onClick={() => onSupervisorOverride(act.action_code)}
                            className="px-2 py-0.5 rounded bg-[#1558C9] text-white text-[11px] font-semibold cursor-pointer"
                          >
                            Execute
                          </button>
                        ) : (
                          <span className="text-[10px] font-mono text-emerald-700 font-bold">READY</span>
                        )
                      ) : (
                        <span className="text-[10px] text-amber-800">{act.blocked_reason}</span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Sender / Receiver + Weight & Dimension Specs */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[
              { title: 'Sender Details', data: sender },
              { title: 'Receiver Details', data: receiver },
            ].map((party) => (
              <div key={party.title} className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 shadow-xs space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <h4 className="font-bold text-[var(--ink)]">{party.title}</h4>
                  {party.data.contact_masked && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                      Contact Masked
                    </span>
                  )}
                </div>
                <div className="font-semibold text-sm text-[var(--ink)]">{party.data.name}</div>
                <div className="font-mono text-[var(--ink-2)]">{party.data.phone || 'Phone N/A'}</div>
                <div className="text-[var(--ink-muted)]">{party.data.address}</div>
                <div className="font-mono text-[11px] text-[var(--ink-3)]">
                  {party.data.city}, {party.data.district ? `${party.data.district}, ` : ''}{party.data.state} — {party.data.pincode}
                </div>
              </div>
            ))}

            <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 shadow-xs space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <h4 className="font-bold text-[var(--ink)] flex items-center gap-1.5">
                  <Package className="w-4 h-4 text-[#1558C9]" />
                  Parcel Weight &amp; Dimensions
                </h4>
                {specs.weight_mismatch && <Badge status="WEIGHT_MISMATCH" />}
              </div>
              <div className="grid grid-cols-2 gap-2 pt-1">
                <div>
                  <span className="text-[var(--ink-muted)]">Declared:</span>{' '}
                  <strong className="font-mono">{specs.declared_weight_kg} kg</strong>
                </div>
                <div>
                  <span className="text-[var(--ink-muted)]">Verified:</span>{' '}
                  <strong className="font-mono">
                    {specs.pickup_verified_weight_kg != null ? `${specs.pickup_verified_weight_kg} kg` : 'Pending Scan'}
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--ink-muted)]">Volumetric:</span>{' '}
                  <strong className="font-mono">{specs.volumetric_weight_kg} kg</strong>
                </div>
                <div>
                  <span className="text-[var(--ink-muted)]">Chargeable:</span>{' '}
                  <strong className="font-mono text-[#1558C9]">{specs.chargeable_weight_kg} kg</strong>
                </div>
              </div>
              <div className="text-[11px] font-mono text-[var(--ink-muted)] pt-1 border-t border-[var(--border)]">
                Dimensions: {specs.length_cm} × {specs.width_cm} × {specs.height_cm} cm
              </div>
              {specs.pickup_condition_notes && (
                <div className="text-[11px] text-amber-800 bg-amber-50 rounded p-2">
                  Condition: {specs.pickup_condition_notes}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* JOURNEY TAB */}
      {activeTab === 'journey' && (
        <ConsignmentJourneyCard
          journey={journey}
          middleMileApplicable={Boolean(hubs.middle_mile_applicable)}
        />
      )}

      {/* STAGE-AWARE LIVE TRACKING TAB */}
      {activeTab === 'tracking' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
                <Radio className="w-4 h-4 text-[#1558C9]" />
                Stage-Authoritative Live Custody Tracking
              </h3>
              <p className="text-xs text-[var(--ink-muted)]">
                Source: <strong>{trackingSrc.source_label || trackingSrc.source_type}</strong>
              </p>
            </div>
            <span
              className={`px-3 py-1 rounded-full text-xs font-mono font-bold border ${
                trackingSrc.freshness?.status === 'LIVE'
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-300'
                  : trackingSrc.freshness?.status === 'STALE'
                    ? 'bg-amber-50 text-amber-800 border-amber-300'
                    : 'bg-slate-100 text-slate-700 border-slate-200'
              }`}
            >
              {trackingSrc.freshness?.label || 'UNAVAILABLE'}
            </span>
          </div>

          {trackingSrc.latitude != null && trackingSrc.longitude != null ? (
            <div className="rounded-xl overflow-hidden border border-[var(--border)]">
              <TamilNaduMap
                pickupPin={
                  sender.latitude != null && sender.longitude != null
                    ? { latitude: Number(sender.latitude), longitude: Number(sender.longitude), label: `Sender: ${sender.city}` }
                    : null
                }
                dropPin={
                  receiver.latitude != null && receiver.longitude != null
                    ? { latitude: Number(receiver.latitude), longitude: Number(receiver.longitude), label: `Receiver: ${receiver.city}` }
                    : null
                }
                activeVehicle={liveMapVehicle}
                heightClassName="h-[420px]"
              />
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border)] p-8 text-center text-xs text-[var(--ink-muted)]">
              Real-time GPS coordinates are currently UNAVAILABLE for this stage ({trackingSrc.source_type}). No simulated coordinates are shown.
            </div>
          )}
        </div>
      )}

      {/* ASSIGNMENTS TAB (STAFF) */}
      {activeTab === 'assignments' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-[var(--ink)]">First-Mile &amp; Last-Mile Assignment Audit ({assignments.length})</h3>
          {assignments.length === 0 ? (
            <p className="text-xs text-[var(--ink-muted)]">No delivery agent assignments created yet.</p>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {assignments.map((a: any) => (
                <div key={a.id} className="py-3 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-[#1558C9]">{a.assignment_type}</span>
                      <Badge status={a.status} />
                      <span className="font-mono text-[11px] bg-[var(--surface-2)] px-2 py-0.5 rounded">
                        {a.assignment_source} · {a.workflow_stage || 'ASSIGNED'}
                      </span>
                    </div>
                    <span className="text-[11px] text-[var(--ink-muted)]">
                      {a.assigned_at ? new Date(a.assigned_at).toLocaleString() : ''}
                    </span>
                  </div>
                  <div>
                    Agent: <strong>{a.agent?.display || 'Unassigned'}</strong>
                    {a.vehicle ? ` · Vehicle: ${a.vehicle.vehicle_number}` : ''}
                    {a.next_destination_label ? ` · Next Dest: ${a.next_destination_label}` : ''}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* HUB OPERATIONS TAB (STAFF) */}
      {activeTab === 'hubs' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <div className="flex items-center gap-2">
            <Building2 className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">Origin &amp; Destination Hub Operations</h3>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {[
              { label: 'Origin Branch', data: hubs.origin_branch },
              { label: 'Origin Hub', data: hubs.origin_hub },
              { label: 'Destination Hub', data: hubs.dest_hub },
              { label: 'Destination Branch', data: hubs.dest_branch },
            ].map((h) => (
              <div key={h.label} className="rounded-xl border border-[var(--border)] p-3 bg-[var(--surface-2)]/40">
                <div className="text-[11px] text-[var(--ink-muted)]">{h.label}</div>
                <div className="font-bold mt-0.5">{h.data?.label || 'Not routed via hub'}</div>
                <div className="font-mono text-[11px] text-[var(--ink-3)]">{h.data?.branch_code || '—'}</div>
              </div>
            ))}
          </div>

          {hubs.hub_inventory && (
            <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-3 space-y-1">
              <div className="font-bold text-[#1558C9]">Active Hub Inventory Allocation</div>
              <div className="font-mono">
                Bin: <strong>{hubs.hub_inventory.sortation_bin}</strong> · Zone: <strong>{hubs.hub_inventory.staging_zone}</strong> · Status: {hubs.hub_inventory.status}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="rounded-xl border border-[var(--border)] p-3 space-y-1">
              <div className="font-bold">Origin Receiving &amp; Sorting</div>
              <div>Received: {originHubOps.origin_received_at ? new Date(originHubOps.origin_received_at).toLocaleString() : 'Pending'}</div>
              <div>Sorted: {originHubOps.sorted_at ? new Date(originHubOps.sorted_at).toLocaleString() : 'Pending'}</div>
            </div>
            <div className="rounded-xl border border-[var(--border)] p-3 space-y-1">
              <div className="font-bold">Destination Hub Reconciliation &amp; Last-Mile</div>
              <div>Dest Received: {destHubOps.dest_received_at ? new Date(destHubOps.dest_received_at).toLocaleString() : 'Pending'}</div>
              <div>Delivery Attempts: {lastMile.attempts?.length || 0}</div>
            </div>
          </div>
        </div>
      )}

      {/* TRANSPORTATION / LINEHAUL TAB */}
      {activeTab === 'transportation' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <div className="flex items-center gap-2">
            <Truck className="w-4 h-4 text-[#1558C9]" />
            <h3 className="text-sm font-bold text-[var(--ink)]">Middle-Mile Linehaul &amp; Manifest Transportation</h3>
          </div>
          {!middleMile.applicable ? (
            <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-4 text-blue-950">
              <strong>N/A — Direct Fulfillment:</strong> {middleMile.reason}
            </div>
          ) : (
            <div className="space-y-3">
              {middleMile.batch && (
                <div className="rounded-xl border border-[var(--border)] p-3.5">
                  <div className="font-mono font-bold text-[#1558C9]">
                    Batch {middleMile.batch.batch_code} · <Badge status={middleMile.batch.status} />
                  </div>
                  <div className="text-[var(--ink-muted)] mt-1">
                    {middleMile.batch.total_parcel_count} parcels · {middleMile.batch.total_weight_kg} kg ({middleMile.batch.capacity_utilization_pct}% capacity)
                  </div>
                </div>
              )}
              {middleMile.manifest ? (
                <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/40 p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-bold text-sm text-[#1558C9]">{middleMile.manifest.manifest_number}</span>
                    <Badge status={middleMile.manifest.status} />
                  </div>
                  <div>
                    Route: <strong>{middleMile.manifest.origin_branch}</strong> → <strong>{middleMile.manifest.dest_branch}</strong>
                  </div>
                  <div>
                    Driver: <strong>{middleMile.manifest.driver?.display || 'Pending'}</strong> · Vehicle:{' '}
                    <strong>{middleMile.manifest.vehicle?.vehicle_number || 'Pending'}</strong>
                  </div>
                  <div className="font-mono text-[11px]">
                    Loaded Verified: {middleMile.manifest.loaded_verified ? 'YES' : 'NO'} · Item Status: {middleMile.manifest.item_status || 'EXPECTED'}
                  </div>
                </div>
              ) : (
                <p className="text-[var(--ink-muted)]">Not yet dispatched on a linehaul manifest.</p>
              )}
            </div>
          )}
        </div>
      )}

      {/* CUSTODY TAB */}
      {activeTab === 'custody' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#1558C9]" />
              <h3 className="text-sm font-bold text-[var(--ink)]">Cryptographic QR Custody Ledger ({custodyChain.scan_count || 0})</h3>
              <Badge status={custodyChain.is_chain_valid && !custodyChain.tamper_detected ? 'VERIFIED' : 'CRITICAL'} />
            </div>
            <button
              type="button"
              onClick={onVerifyChain}
              className="px-3 py-1.5 rounded-xl bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer"
            >
              Verify SHA-256 Audit Chain
            </button>
          </div>
          {(custodyChain.scans || []).length === 0 ? (
            <p className="text-[var(--ink-muted)]">No custody scans recorded yet.</p>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {custodyChain.scans.map((s: any) => (
                <div key={s.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-mono font-bold">
                      {s.scan_type} · {s.is_successful ? 'Verified' : `Rejected (${s.failure_reason})`}
                    </div>
                    <div className="text-[var(--ink-muted)]">
                      By: {s.scanned_by?.display || 'Staff'} · {s.new_location || ''}
                    </div>
                  </div>
                  <span className="font-mono text-[11px] text-[var(--ink-3)]">
                    {s.created_at ? new Date(s.created_at).toLocaleString() : ''}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ACTIVITY TIMELINE TAB */}
      {activeTab === 'activity' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
              <History className="w-4 h-4 text-[#1558C9]" />
              Unified Deduplicated Activity Timeline ({timeline.total_count || filteredTimeline.length})
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={activitySearch}
                onChange={(e) => setActivitySearch(e.target.value)}
                placeholder="Search timeline..."
                className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs"
              />
              <select
                value={activityCategory}
                onChange={(e) => setActivityCategory(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs"
              >
                <option value="ALL">All Categories</option>
                {(timeline.available_categories || []).map((c: string) => (
                  <option key={c} value={c}>{c.replace(/_/g, ' ')}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="divide-y divide-[var(--border)]">
            {filteredTimeline.map((ev: any) => (
              <div key={ev.id} className="py-2.5 flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-[var(--surface-2)] font-bold">
                      {ev.category}
                    </span>
                    <span className="font-bold text-[var(--ink)]">{ev.title}</span>
                  </div>
                  <div className="text-[var(--ink-muted)]">{ev.description}</div>
                  {ev.actor_name && (
                    <div className="text-[11px] font-mono text-[var(--ink-3)]">Actor: {ev.actor_name}</div>
                  )}
                </div>
                <span className="font-mono text-[11px] text-[var(--ink-3)]">
                  {ev.timestamp ? new Date(ev.timestamp).toLocaleString() : ''}
                </span>
              </div>
            ))}
          </div>

          {timeline.has_more && (
            <button
              type="button"
              disabled={timelineLoading}
              onClick={onLoadMoreTimeline}
              className="w-full py-2 rounded-xl border border-[var(--border)] font-semibold hover:bg-[var(--surface-2)] cursor-pointer"
            >
              {timelineLoading ? 'Loading earlier activity...' : 'Load Earlier Activity'}
            </button>
          )}
        </div>
      )}

      {/* PAYMENTS & BILLING TAB */}
      {activeTab === 'payments' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
              <CreditCard className="w-4 h-4 text-[#1558C9]" />
              Financial Breakdown &amp; Settlement Summary
            </h3>
            <Badge status={finance.payment_status || 'PENDING'} />
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 font-mono">
            <div className="rounded-xl bg-[var(--surface-2)] p-3">
              <div className="text-[11px] text-[var(--ink-muted)]">Total Charge</div>
              <div className="text-base font-bold">₹{Number(finance.total_charge || 0).toFixed(2)}</div>
            </div>
            <div className="rounded-xl bg-emerald-50 p-3 text-emerald-900">
              <div className="text-[11px]">Paid Amount</div>
              <div className="text-base font-bold">₹{Number(finance.paid_amount || 0).toFixed(2)}</div>
            </div>
            <div className="rounded-xl bg-amber-50 p-3 text-amber-900">
              <div className="text-[11px]">Outstanding</div>
              <div className="text-base font-bold">₹{Number(finance.outstanding_amount || 0).toFixed(2)}</div>
            </div>
            <div className="rounded-xl bg-blue-50 p-3 text-blue-900">
              <div className="text-[11px]">COD Goods</div>
              <div className="text-base font-bold">
                {finance.is_cod ? `₹${Number(finance.cod_amount || 0).toFixed(2)}` : 'Non-COD'}
              </div>
            </div>
          </div>
          <div className="rounded-xl border border-[var(--border)] p-3 grid grid-cols-2 sm:grid-cols-5 gap-2">
            <div>Base: <strong>₹{Number(finance.base_charge || 0).toFixed(2)}</strong></div>
            <div>Weight: <strong>₹{Number(finance.weight_charge || 0).toFixed(2)}</strong></div>
            <div>Service: <strong>₹{Number(finance.service_charge || 0).toFixed(2)}</strong></div>
            <div>Tax (GST): <strong>₹{Number(finance.tax_amount || 0).toFixed(2)}</strong></div>
            <div>Discount: <strong>-₹{Number(finance.discount_amount || 0).toFixed(2)}</strong></div>
          </div>
          {finance.invoice && (
            <div className="rounded-xl border border-[var(--border)] p-3 flex items-center justify-between">
              <span>Invoice <strong>{finance.invoice.invoice_number}</strong> · {finance.invoice.status}</span>
              <span className="font-mono font-bold">₹{Number(finance.invoice.total_inr || 0).toFixed(2)}</span>
            </div>
          )}
        </div>
      )}

      {/* EXCEPTIONS & RETURNS TAB (STAFF) */}
      {activeTab === 'exceptions' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              Exceptions, Discrepancies &amp; RTO ({(excReturns.exceptions || []).length})
            </h3>
            {excReturns.rto_active && <Badge status="RETURN_TO_ORIGIN" />}
          </div>
          {(excReturns.exceptions || []).length === 0 && (excReturns.discrepancies || []).length === 0 ? (
            <p className="text-[var(--ink-muted)]">No operational exceptions or transfer discrepancies reported.</p>
          ) : (
            <div className="space-y-2">
              {(excReturns.exceptions || []).map((ex: any) => (
                <div key={ex.id} className="rounded-xl border border-amber-200 bg-amber-50/50 p-3 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold">{ex.title}</span>
                    <Badge status={ex.status} />
                  </div>
                  <div className="text-[var(--ink-2)]">{ex.description}</div>
                  {ex.resolution_notes && <div className="text-emerald-800">Resolution: {ex.resolution_notes}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* DOCUMENTS & PROOF TAB */}
      {activeTab === 'documents' && (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 sm:p-5 shadow-xs space-y-4 text-xs">
          <h3 className="text-sm font-bold text-[var(--ink)] flex items-center gap-2">
            <FileText className="w-4 h-4 text-[#1558C9]" />
            Authorized Consignment Documents &amp; Proofs
          </h3>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={onDownloadLabel}
              className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold flex items-center gap-1.5 hover:bg-[#1044A3] cursor-pointer"
            >
              <Download className="w-4 h-4" />
              Download Shipping Label (PDF)
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 font-mono">
            <div className="rounded-xl bg-[var(--surface-2)] p-3">
              QR Code: <strong>{docs.qr_code_available ? 'ISSUED' : 'MISSING'}</strong>
            </div>
            <div className="rounded-xl bg-[var(--surface-2)] p-3">
              Invoice: <strong>{docs.invoice_number || 'Not Issued'}</strong>
            </div>
            <div className="rounded-xl bg-[var(--surface-2)] p-3">
              Manifest: <strong>{docs.manifest_number || 'N/A'}</strong>
            </div>
            <div className="rounded-xl bg-[var(--surface-2)] p-3">
              POD / Signature: <strong>{docs.pod_available ? 'CAPTURED' : 'PENDING'}</strong>
            </div>
          </div>
          {lastMile.proof_of_delivery && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 space-y-1">
              <div className="font-bold text-emerald-900">Proof of Delivery Verification</div>
              <div>
                Recipient: <strong>{lastMile.proof_of_delivery.recipient_name}</strong> · Method:{' '}
                {lastMile.proof_of_delivery.confirmation_method} · OTP Verified:{' '}
                {lastMile.proof_of_delivery.otp_verified ? 'YES' : 'NO'}
              </div>
              {lastMile.proof_of_delivery.delivered_at && (
                <div className="font-mono text-[11px]">
                  Delivered at: {new Date(lastMile.proof_of_delivery.delivered_at).toLocaleString()}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
