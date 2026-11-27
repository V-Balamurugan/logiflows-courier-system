import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Package,
  Truck,
  CheckCircle2,
  Clock,
  AlertTriangle,
  Users,
  TrendingUp,
  PackagePlus,
  QrCode,
  ArrowRight,
  GitBranch,
  Navigation,
  RefreshCw,
  Eye,
  Activity,
  Layers,
  ChevronRight
} from 'lucide-react';
import { analyticsApi, parcelApi, routeApi, branchApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { DashboardStats, Parcel, DeliveryRoute, Branch } from '../types';
import { MetricCard } from '../design-system/components/MetricCard';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { LogisticsFlow, LOGISTICS_STAGES } from '../design-system/diagrams/LogisticsFlow';
import { DetailDrawer } from '../design-system/components/DetailDrawer';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { EmptyState } from '../design-system/components/EmptyState';

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [recentParcels, setRecentParcels] = useState<Parcel[]>([]);
  const [activeRoutes, setActiveRoutes] = useState<DeliveryRoute[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Interactive Flow filter
  const [selectedStageId, setSelectedStageId] = useState<string | null>(null);
  const [filterStatusKeys, setFilterStatusKeys] = useState<string[]>([]);

  // Selected Parcel for Detail Drawer
  const [selectedParcel, setSelectedParcel] = useState<Parcel | null>(null);

  const loadData = async (isManualRefresh = false) => {
    if (isManualRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);

    try {
      const [statsData, parcelsData, routesData, branchesData] = await Promise.all([
        analyticsApi.getDashboard().catch(() => null),
        parcelApi.list({ search: '' }).catch(() => []),
        routeApi.list().catch(() => []),
        branchApi.list().catch(() => []),
      ]);

      setStats(statsData);
      setRecentParcels(parcelsData);
      setActiveRoutes(routesData);
      setBranches(branchesData);
    } catch (err: any) {
      console.error('Failed to load dashboard metrics', err);
      setError('Unable to load real-time operational telemetry. Please check API connection.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const role = user?.role;

  // Compute status counts map from stats.status_breakdown or parcels
  const statusCountsMap: Record<string, number> = {};
  if (stats?.status_breakdown) {
    stats.status_breakdown.forEach((item) => {
      statusCountsMap[item.status] = item.count;
    });
  } else if (recentParcels.length > 0) {
    recentParcels.forEach((p) => {
      statusCountsMap[p.delivery_status] = (statusCountsMap[p.delivery_status] || 0) + 1;
    });
  }

  // Handle stage selection in the interactive logistics flow
  const handleSelectStage = (stageId: string, statusKeys: string[]) => {
    if (!stageId || selectedStageId === stageId) {
      setSelectedStageId(null);
      setFilterStatusKeys([]);
    } else {
      setSelectedStageId(stageId);
      setFilterStatusKeys(statusKeys);
    }
  };

  // Filtered parcels based on interactive stage selection
  const filteredParcels = filterStatusKeys.length > 0
    ? recentParcels.filter((p) => filterStatusKeys.includes(p.delivery_status))
    : recentParcels;

  // Active routes summary
  const inProgressRoutes = activeRoutes.filter((r) => r.status === 'IN_PROGRESS');
  const dispatchedRoutes = activeRoutes.filter((r) => r.status === 'DISPATCHED');
  const plannedRoutes = activeRoutes.filter((r) => r.status === 'PLANNED');

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-80 space-y-3">
        <div className="w-8 h-8 border-3 border-[var(--accent)] border-t-transparent rounded-full animate-spin"></div>
        <p className="text-xs font-mono text-[var(--ink-muted)] tracking-wider uppercase">
          Initializing Logistics Command Center...
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-8 animate-in fade-in duration-200">
      {/* Editorial Page Header */}
      <PageHeader
        title="Operations Command Center"
        subtitle="Real-time multi-branch dispatch telemetry, animated parcel lifecycle tracking, and route progression."
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Control Room' },
        ]}
        badge={
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-[var(--accent-2-subtle)] text-[var(--accent-2)] border border-[#C4DFC6]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#558A59] animate-ping" />
            TELEMETRY LIVE
          </span>
        }
        actions={
          <>
            <button
              type="button"
              onClick={() => loadData(true)}
              disabled={refreshing}
              className="p-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)] transition-colors cursor-pointer"
              title="Refresh Telemetry"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin text-[var(--accent)]' : ''}`} />
            </button>

            {role !== 'DELIVERY_AGENT' && (
              <Link
                to="/book-parcel"
                className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                <PackagePlus className="w-3.5 h-3.5" />
                <span>Book Consignment</span>
              </Link>
            )}

            {role !== 'CUSTOMER' && (
              <Link
                to="/routes"
                className="px-3.5 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-[var(--ink)] font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                <Navigation className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span>Route Workbench</span>
              </Link>
            )}

            {role !== 'CUSTOMER' && (
              <Link
                to="/qr-scanner"
                className="px-3.5 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-[var(--ink)] font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
                style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
              >
                <QrCode className="w-3.5 h-3.5" />
                <span>Custody Scan</span>
              </Link>
            )}
          </>
        }
      />

      {error && (
        <div className="p-4 rounded-xl border border-[#E6BCB8] bg-[var(--accent-subtle)] text-[var(--accent)] text-xs font-mono flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => loadData(true)} className="underline font-bold">Retry</button>
        </div>
      )}

      {/* Primary KPI Metrics Grid */}
      {stats && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <MetricCard
            title="Total Consignments"
            value={stats.total_parcels}
            subtitle="Authoritative volume processed"
            icon={Package}
            color="rust"
            badge="ALL HUBS"
          />
          <MetricCard
            title="Delivered Successfully"
            value={stats.delivered_parcels}
            subtitle={`${stats.delivery_success_rate}% verified success`}
            icon={CheckCircle2}
            color="emerald"
            trend={`${stats.delivery_success_rate}%`}
            trendPositive={true}
          />
          <MetricCard
            title="In-Transit / Active"
            value={stats.pending_deliveries}
            subtitle="Pipeline undergoing custody movements"
            icon={Clock}
            color="amber"
            badge="IN MOTION"
          />
          {role === 'CUSTOMER' ? (
            <MetricCard
              title="Exceptions / Failed"
              value={stats.failed_deliveries}
              subtitle="Requires dispatcher investigation"
              icon={AlertTriangle}
              color="rose"
            />
          ) : (
            <MetricCard
              title="Ready Fleet Vehicles"
              value={stats.available_vehicles}
              subtitle="Ready for dispatch assignment"
              icon={Truck}
              color="blue"
              badge="FLEET"
            />
          )}
        </div>
      )}

      {/* Centerpiece: Interactive Logistics Lifecycle Flow */}
      <LogisticsFlow
        statusCounts={statusCountsMap}
        selectedStageId={selectedStageId}
        onSelectStage={handleSelectStage}
      />

      {/* Middle Row: Active Routes Monitor & Branch Throughput */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Active Routes & Dispatch Status */}
        <div
          className="lg:col-span-5 rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-6 space-y-4"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
            <div className="flex items-center gap-2">
              <Navigation className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-sm font-bold font-mono uppercase tracking-wider text-[var(--ink)]">
                Route Dispatch Monitor
              </h3>
            </div>
            <Link
              to="/routes"
              className="text-xs font-mono font-semibold text-[var(--accent)] hover:underline flex items-center gap-1"
            >
              <span>Planner</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="grid grid-cols-3 gap-2.5 text-center">
            <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <p className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">In Transit</p>
              <p className="text-xl font-bold font-mono text-[var(--status-info)] mt-0.5">
                {inProgressRoutes.length}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <p className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Dispatched</p>
              <p className="text-xl font-bold font-mono text-[var(--status-warning)] mt-0.5">
                {dispatchedRoutes.length}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <p className="text-[10px] font-mono uppercase text-[var(--ink-muted)]">Planned</p>
              <p className="text-xl font-bold font-mono text-[var(--ink-muted)] mt-0.5">
                {plannedRoutes.length}
              </p>
            </div>
          </div>

          {/* Active routes preview list */}
          <div className="space-y-2 pt-2">
            {activeRoutes.length === 0 ? (
              <p className="text-xs font-mono text-[var(--ink-muted)] py-6 text-center">
                No active routes running. Click Route Workbench to plan.
              </p>
            ) : (
              activeRoutes.slice(0, 3).map((r) => (
                <div
                  key={r.id}
                  onClick={() => navigate('/routes')}
                  className="p-3 rounded-xl border border-[var(--border)]/80 bg-[var(--bg)]/50 hover:bg-[var(--surface-2)]/60 cursor-pointer transition-colors flex items-center justify-between text-xs"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-[var(--ink)]">{r.route_code}</span>
                      <StatusBadge status={r.status} size="sm" />
                    </div>
                    <p className="text-[11px] font-mono text-[var(--ink-muted)] mt-1">
                      {r.total_stops} stops · {r.total_distance_km ? `${r.total_distance_km} km` : 'Pending calculation'}
                    </p>
                  </div>
                  <ChevronRight className="w-4 h-4 text-[var(--ink-subtle)]" />
                </div>
              ))
            )}
          </div>
        </div>

        {/* Branch Network Throughput */}
        <div
          className="lg:col-span-7 rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-6 space-y-4"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
            <div className="flex items-center gap-2">
              <GitBranch className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-sm font-bold font-mono uppercase tracking-wider text-[var(--ink)]">
                Operating Branch Throughput & Completion
              </h3>
            </div>
            <Link
              to="/branches"
              className="text-xs font-mono font-semibold text-[var(--accent)] hover:underline flex items-center gap-1"
            >
              <span>All Branches</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[var(--border)] text-[var(--ink-muted)] uppercase font-semibold">
                  <th className="pb-2.5">Branch Hub</th>
                  <th className="pb-2.5">Code</th>
                  <th className="pb-2.5">Handled</th>
                  <th className="pb-2.5">Delivered</th>
                  <th className="pb-2.5 text-right">Completion</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DDD3C5]/60 font-medium">
                {stats?.branch_performance && stats.branch_performance.length > 0 ? (
                  stats.branch_performance.map((b) => {
                    const compRate = b.parcels_handled > 0 ? Math.round((b.deliveries_completed / b.parcels_handled) * 100) : 100;
                    return (
                      <tr key={b.branch_id} className="hover:bg-[var(--bg)]/50 transition-colors">
                        <td className="py-2.5 font-bold text-[var(--ink)]">
                          {b.branch_name}
                        </td>
                        <td className="py-2.5 text-[var(--ink-muted)]">{b.branch_code}</td>
                        <td className="py-2.5 text-[var(--ink)]">{b.parcels_handled}</td>
                        <td className="py-2.5 text-[var(--accent-2)] font-bold">{b.deliveries_completed}</td>
                        <td className="py-2.5 text-right font-bold text-[var(--ink)]">{compRate}%</td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-[var(--ink-muted)]">
                      No branch performance records available.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Operational Parcel Ledger Table */}
      <div
        className="rounded-2xl border bg-[var(--surface)] border-[var(--border)] p-6 space-y-4"
        style={{ boxShadow: 'var(--shadow-editorial)' }}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[var(--border)]">
          <div>
            <div className="flex items-center gap-2">
              <Package className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-sm font-bold font-mono uppercase tracking-wider text-[var(--ink)]">
                Operational Parcel Ledger
              </h3>
              {filterStatusKeys.length > 0 && (
                <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-[#B76E43] text-white">
                  Filtered by Stage ({filteredParcels.length})
                </span>
              )}
            </div>
            <p className="text-xs text-[var(--ink-muted)] mt-0.5">
              Click any parcel row for quick inspection drawer or tracking timeline.
            </p>
          </div>

          <Link
            to="/parcels"
            className="text-xs font-mono font-semibold text-[var(--accent)] hover:underline flex items-center gap-1 shrink-0"
          >
            <span>View Full Ledger</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {filteredParcels.length === 0 ? (
          <EmptyState
            title="No Matching Shipments Found"
            description="There are currently no parcels in this lifecycle stage."
            action={{
              label: 'View All Parcels',
              onClick: () => {
                setSelectedStageId(null);
                setFilterStatusKeys([]);
              },
            }}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[var(--border)] text-[var(--ink-muted)] uppercase font-semibold">
                  <th className="pb-3">Tracking #</th>
                  <th className="pb-3">Sender</th>
                  <th className="pb-3">Destination City</th>
                  <th className="pb-3">Service</th>
                  <th className="pb-3">Status</th>
                  <th className="pb-3 text-right">Fee</th>
                  <th className="pb-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DDD3C5]/60 font-medium">
                {filteredParcels.slice(0, 8).map((parcel) => (
                  <tr
                    key={parcel.id}
                    onClick={() => setSelectedParcel(parcel)}
                    className="hover:bg-[var(--bg)]/80 transition-colors cursor-pointer group"
                  >
                    <td className="py-3 font-bold text-[var(--ink)] flex items-center gap-2">
                      <span className="text-[var(--accent)] group-hover:underline">
                        {parcel.tracking_number}
                      </span>
                    </td>
                    <td className="py-3 text-[var(--ink-muted)] truncate max-w-[140px]">
                      {parcel.sender_name}
                    </td>
                    <td className="py-3 text-[var(--ink)]">
                      {parcel.receiver_city}
                    </td>
                    <td className="py-3">
                      <span className="px-1.5 py-0.5 rounded text-[10px] uppercase font-bold bg-[var(--surface-2)] text-[var(--ink-muted)]">
                        {parcel.service_type}
                      </span>
                    </td>
                    <td className="py-3">
                      <StatusBadge status={parcel.delivery_status} size="sm" />
                    </td>
                    <td className="py-3 text-right font-bold text-[var(--ink)]">
                      ₹{parcel.total_charge}
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        to={`/parcels/${parcel.tracking_number}`}
                        onClick={(e) => e.stopPropagation()}
                        className="p-1 rounded-md text-[var(--ink-muted)] hover:text-[var(--accent)] inline-block"
                        title="View Full Detail"
                      >
                        <Eye className="w-3.5 h-3.5" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Quick Inspection Slide-Over Drawer */}
      <DetailDrawer
        isOpen={selectedParcel !== null}
        onClose={() => setSelectedParcel(null)}
        title={selectedParcel?.tracking_number || 'Parcel Details'}
        subtitle={`Booked on ${selectedParcel ? new Date(selectedParcel.booking_date).toLocaleDateString() : ''}`}
        badge={selectedParcel ? <StatusBadge status={selectedParcel.delivery_status} size="sm" /> : undefined}
        footer={
          selectedParcel && (
            <Link
              to={`/parcels/${selectedParcel.tracking_number}`}
              className="px-4 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <span>Open Detailed Journey & QR Custody</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          )
        }
      >
        {selectedParcel && (
          <div className="space-y-6 text-xs font-mono">
            {/* Sender & Receiver Card */}
            <div className="grid grid-cols-2 gap-3 p-4 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <div>
                <p className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Shipper (Origin)</p>
                <p className="font-bold text-[var(--ink)] mt-0.5">{selectedParcel.sender_name}</p>
                <p className="text-[var(--ink-muted)] mt-0.5">{selectedParcel.sender_city}, {selectedParcel.sender_pincode}</p>
                <p className="text-[var(--ink-subtle)] text-[11px] mt-0.5">{selectedParcel.sender_phone}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Consignee (Dest)</p>
                <p className="font-bold text-[var(--ink)] mt-0.5">{selectedParcel.receiver_name}</p>
                <p className="text-[var(--ink-muted)] mt-0.5">{selectedParcel.receiver_city}, {selectedParcel.receiver_pincode}</p>
                <p className="text-[var(--ink-subtle)] text-[11px] mt-0.5">{selectedParcel.receiver_phone}</p>
              </div>
            </div>

            {/* Dimensions & Rates */}
            <div className="grid grid-cols-3 gap-3">
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <p className="text-[10px] uppercase text-[var(--ink-muted)]">Dead Weight</p>
                <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{selectedParcel.weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <p className="text-[10px] uppercase text-[var(--ink-muted)]">Service Type</p>
                <p className="text-sm font-bold text-[var(--ink)] mt-0.5">{selectedParcel.service_type}</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
                <p className="text-[10px] uppercase text-[var(--ink-muted)]">Total Charge</p>
                <p className="text-sm font-bold text-[var(--accent-2)] mt-0.5">₹{selectedParcel.total_charge}</p>
              </div>
            </div>

            {/* Address */}
            <div className="p-4 rounded-xl bg-[var(--bg)] border border-[var(--border)]">
              <p className="text-[10px] uppercase font-bold text-[var(--ink-muted)]">Delivery Address</p>
              <p className="text-[var(--ink)] mt-1">{selectedParcel.receiver_address}</p>
            </div>
          </div>
        )}
      </DetailDrawer>
    </div>
  );
};
