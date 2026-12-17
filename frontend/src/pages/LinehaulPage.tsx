import React, { useCallback, useEffect, useState } from 'react';
import {
  Boxes,
  Plus,
  Truck,
  ShieldCheck,
  AlertTriangle,
  PackageCheck,
  ArrowRightLeft,
  Lock,
  Unlock,
  CheckCircle2,
  XCircle,
} from 'lucide-react';
import { branchApi, employeeApi, lifecycleApi, linehaulApi, parcelApi, vehicleApi } from '../api';
import {
  Branch,
  ConsolidationBag,
  LinehaulManifest,
  Parcel,
  TransferDiscrepancy,
  User,
  Vehicle,
} from '../types';
import { useAuth } from '../contexts/AuthContext';
import { Badge } from '../components/Badge';
import { Modal } from '../components/Modal';
import { SortingAllocationPanel } from '../components/SortingAllocationPanel';
import { IeloeHubBatchPanel } from '../components/IeloeHubBatchPanel';
import { PageHeader } from '../design-system/layouts/PageHeader';

type TabType = 'manifests' | 'sorting' | 'hub_batches' | 'bags' | 'discrepancies';

export const LinehaulPage: React.FC = () => {
  const { user } = useAuth();
  const isManager =
    user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN' || user?.role === 'BRANCH_MANAGER';

  const [activeTab, setActiveTab] = useState<TabType>('manifests');
  const [manifests, setManifests] = useState<LinehaulManifest[]>([]);
  const [bags, setBags] = useState<ConsolidationBag[]>([]);
  const [discrepancies, setDiscrepancies] = useState<TransferDiscrepancy[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<User[]>([]);
  const [eligibleParcels, setEligibleParcels] = useState<Parcel[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  // Create Manifest Modal
  const [manifestModalOpen, setManifestModalOpen] = useState(false);
  const [manifestForm, setManifestForm] = useState({
    origin_branch_id: '',
    dest_branch_id: '',
    vehicle_id: '',
    driver_id: '',
    seal_number: '',
    planned_departure_at: '',
    bag_ids: [] as number[],
    parcel_ids: [] as number[],
    notes: '',
  });
  const [loadingManifestTarget, setLoadingManifestTarget] = useState<LinehaulManifest | null>(null);
  const [itemLoadScanInput, setItemLoadScanInput] = useState('');
  const [itemLoadBusy, setItemLoadBusy] = useState(false);

  // Create Bag Modal
  const [bagModalOpen, setBagModalOpen] = useState(false);
  const [bagForm, setBagForm] = useState({
    origin_branch_id: '',
    dest_branch_id: '',
    notes: '',
  });

  // Attach Parcels to Bag Modal
  const [attachBagTarget, setAttachBagTarget] = useState<ConsolidationBag | null>(null);
  const [selectedBagParcelIds, setSelectedBagParcelIds] = useState<number[]>([]);

  // Dispatch Modal
  const [dispatchTarget, setDispatchTarget] = useState<LinehaulManifest | null>(null);
  const [dispatchForm, setDispatchForm] = useState({
    vehicle_id: '',
    driver_id: '',
    seal_number: '',
    notes: '',
  });

  // Reconcile Modal
  const [reconcileTarget, setReconcileTarget] = useState<LinehaulManifest | null>(null);
  const [itemOutcomes, setItemOutcomes] = useState<Record<string, 'RECEIVED' | 'DAMAGED' | 'MISSING'>>({});
  const [sealIntact, setSealIntact] = useState(true);
  const [excessInput, setExcessInput] = useState('');
  const [reconcileNotes, setReconcileNotes] = useState('');

  // Report Discrepancy Modal
  const [discModalOpen, setDiscModalOpen] = useState(false);
  const [discForm, setDiscForm] = useState({
    manifest_id: '',
    tracking_number: '',
    discrepancy_type: 'DAMAGED',
    severity: 'HIGH',
    description: '',
  });

  // Resolve Discrepancy Modal
  const [resolveTarget, setResolveTarget] = useState<TransferDiscrepancy | null>(null);
  const [resolveForm, setResolveForm] = useState({
    status: 'RESOLVED',
    resolution_notes: '',
    release_parcel_to_dest: false,
  });

  const loadData = useCallback(async () => {
    try {
      const [manData, branchData, vehData] = await Promise.all([
        linehaulApi.listManifests(),
        branchApi.list({ is_active: true }),
        vehicleApi.list(),
      ]);
      setManifests(manData);
      setBranches(branchData);
      setVehicles(vehData);

      if (isManager) {
        const [bagData, discData, empData, originParcelData, sortedParcelData] = await Promise.all([
          linehaulApi.listBags(),
          linehaulApi.listDiscrepancies(),
          employeeApi.list(),
          parcelApi.list({ status: 'AT_ORIGIN_BRANCH' }),
          parcelApi.list({ status: 'SORTED' }).catch(() => []),
        ]);
        setBags(bagData);
        setDiscrepancies(discData);
        setDrivers(empData.filter((e) => e.role === 'DELIVERY_AGENT' || e.role === 'BRANCH_MANAGER'));
        const merged = [...originParcelData, ...sortedParcelData].filter(
          (p, idx, arr) => arr.findIndex((x) => x.id === p.id) === idx,
        );
        setEligibleParcels(merged);
      }
      setErrorMsg(null);
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to load linehaul operations data');
    } finally {
      setLoading(false);
    }
  }, [isManager]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const showBanner = (msg: string) => {
    setBannerMsg(msg);
    setErrorMsg(null);
  };

  const handleCreateManifest = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await linehaulApi.createManifest({
        origin_branch_id: parseInt(manifestForm.origin_branch_id, 10),
        dest_branch_id: parseInt(manifestForm.dest_branch_id, 10),
        vehicle_id: manifestForm.vehicle_id ? parseInt(manifestForm.vehicle_id, 10) : undefined,
        driver_id: manifestForm.driver_id ? parseInt(manifestForm.driver_id, 10) : undefined,
        seal_number: manifestForm.seal_number || undefined,
        planned_departure_at: manifestForm.planned_departure_at
          ? new Date(manifestForm.planned_departure_at).toISOString()
          : undefined,
        bag_ids: manifestForm.bag_ids,
        parcel_ids: manifestForm.parcel_ids,
        notes: manifestForm.notes || undefined,
      });
      setManifestModalOpen(false);
      setManifestForm({
        origin_branch_id: '',
        dest_branch_id: '',
        vehicle_id: '',
        driver_id: '',
        seal_number: '',
        planned_departure_at: '',
        bag_ids: [],
        parcel_ids: [],
        notes: '',
      });
      showBanner('Linehaul manifest created successfully.');
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to create manifest');
    }
  };

  const handleDispatchManifest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dispatchTarget) return;
    try {
      await linehaulApi.dispatchManifest(dispatchTarget.id, {
        vehicle_id: dispatchForm.vehicle_id ? parseInt(dispatchForm.vehicle_id, 10) : undefined,
        driver_id: dispatchForm.driver_id ? parseInt(dispatchForm.driver_id, 10) : undefined,
        seal_number: dispatchForm.seal_number || undefined,
        notes: dispatchForm.notes || undefined,
      });
      setDispatchTarget(null);
      showBanner(`Manifest ${dispatchTarget.manifest_number} dispatched cleanly (IN_TRANSIT).`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to dispatch manifest');
    }
  };

  const handleArriveManifest = async (manifest: LinehaulManifest) => {
    try {
      await linehaulApi.arriveManifest(manifest.id, { seal_intact: true });
      showBanner(`Manifest ${manifest.manifest_number} marked as ARRIVED.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to mark manifest arrival');
    }
  };

  const openReconcileModal = (manifest: LinehaulManifest) => {
    const initial: Record<string, 'RECEIVED' | 'DAMAGED' | 'MISSING'> = {};
    manifest.items.forEach((item) => {
      initial[item.tracking_number] = 'RECEIVED';
    });
    setItemOutcomes(initial);
    setSealIntact(true);
    setExcessInput('');
    setReconcileNotes('');
    setReconcileTarget(manifest);
  };

  const handleReconcileSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reconcileTarget) return;
    const received: string[] = [];
    const damaged: string[] = [];
    const missing: string[] = [];
    Object.entries(itemOutcomes).forEach(([tn, outcome]) => {
      if (outcome === 'RECEIVED') received.push(tn);
      else if (outcome === 'DAMAGED') damaged.push(tn);
      else missing.push(tn);
    });
    const excess = excessInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    try {
      const res = await linehaulApi.reconcileManifest(reconcileTarget.id, {
        received_tracking_numbers: received,
        damaged_tracking_numbers: damaged,
        missing_tracking_numbers: missing,
        excess_tracking_numbers: excess,
        seal_intact: sealIntact,
        finalize: true,
        notes: reconcileNotes || undefined,
      });
      setReconcileTarget(null);
      showBanner(
        `Reconciled ${res.manifest.manifest_number}: ${res.received_count} intact, ${res.damaged_count} damaged, ${res.missing_count} missing.`
      );
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to reconcile manifest');
    }
  };

  const handleCreateBag = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await linehaulApi.createBag({
        origin_branch_id: parseInt(bagForm.origin_branch_id, 10),
        dest_branch_id: parseInt(bagForm.dest_branch_id, 10),
        notes: bagForm.notes || undefined,
      });
      setBagModalOpen(false);
      setBagForm({ origin_branch_id: '', dest_branch_id: '', notes: '' });
      showBanner('Consolidation bag created.');
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to create consolidation bag');
    }
  };

  const handleAttachParcelsToBag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!attachBagTarget) return;
    try {
      await linehaulApi.attachParcelsToBag(attachBagTarget.id, {
        parcel_ids: selectedBagParcelIds,
      });
      setAttachBagTarget(null);
      setSelectedBagParcelIds([]);
      showBanner(`Parcels loaded into bag ${attachBagTarget.bag_code}.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to add parcels to bag');
    }
  };

  const handleSealBag = async (bag: ConsolidationBag) => {
    try {
      await linehaulApi.sealBag(bag.id);
      showBanner(`Bag ${bag.bag_code} sealed and ready for manifesting.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to seal bag');
    }
  };

  const handleDebag = async (bag: ConsolidationBag) => {
    try {
      await linehaulApi.debagBag(bag.id, 'Debagged at destination sorting hub');
      showBanner(`Bag ${bag.bag_code} opened and de-bagged at destination.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to de-bag');
    }
  };

  const handleReportDiscrepancy = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await linehaulApi.reportDiscrepancy({
        manifest_id: parseInt(discForm.manifest_id, 10),
        tracking_number: discForm.tracking_number || undefined,
        discrepancy_type: discForm.discrepancy_type,
        severity: discForm.severity,
        description: discForm.description,
      });
      setDiscModalOpen(false);
      setDiscForm({
        manifest_id: '',
        tracking_number: '',
        discrepancy_type: 'DAMAGED',
        severity: 'HIGH',
        description: '',
      });
      showBanner('Transfer discrepancy logged cleanly.');
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to report discrepancy');
    }
  };

  const handleResolveDiscrepancy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resolveTarget) return;
    try {
      await linehaulApi.resolveDiscrepancy(resolveTarget.id, resolveForm);
      setResolveTarget(null);
      showBanner(`Discrepancy #${resolveTarget.id} updated.`);
      await loadData();
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to update discrepancy');
    }
  };

  const corridorEligibleParcels = (originIdStr: string, destIdStr: string) => {
    const o = parseInt(originIdStr, 10);
    const d = parseInt(destIdStr, 10);
    if (!o || !d) return [];
    return eligibleParcels.filter((p) => p.origin_branch_id === o && p.dest_branch_id === d);
  };

  const corridorSealedBags = (originIdStr: string, destIdStr: string) => {
    const o = parseInt(originIdStr, 10);
    const d = parseInt(destIdStr, 10);
    if (!o || !d) return [];
    return bags.filter(
      (b) => b.origin_branch_id === o && b.dest_branch_id === d && b.status === 'SEALED' && !b.manifest_id
    );
  };

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      {/* Editorial Header */}
      <PageHeader
        title="Linehaul Transfers & Consolidation"
        badge="CORRIDOR LOGISTICS"
        subtitle="Manage branch-to-branch vehicle manifests, consolidation bags, arrival receiving scans, and shortage/damage discrepancies."
        actions={
          isManager ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setBagModalOpen(true)}
                className="inline-flex items-center gap-2 px-3.5 py-2 bg-[var(--surface)] border border-[var(--border)] hover:border-[var(--accent)] text-[var(--ink)] font-semibold text-xs rounded-xl shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] transition-colors"
              >
                <Plus className="w-4 h-4 text-[var(--accent)]" />
                New Bag
              </button>
              <button
                type="button"
                onClick={() => setManifestModalOpen(true)}
                className="inline-flex items-center gap-2 px-3.5 py-2 bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs rounded-xl shadow-xs transition-transform active:translate-y-0.5"
              >
                <Plus className="w-4 h-4" />
                Create Linehaul Manifest
              </button>
            </div>
          ) : undefined
        }
      />

      {/* Banners */}
      {bannerMsg && (
        <div className="bg-emerald-50/80 border border-emerald-300 text-emerald-800 px-4 py-3 rounded-xl text-xs flex items-center justify-between shadow-[1.5px_2px_0_#A7F3D0]">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            {bannerMsg}
          </span>
          <button onClick={() => setBannerMsg(null)} className="text-emerald-700 hover:underline text-xs font-semibold">
            Dismiss
          </button>
        </div>
      )}
      {errorMsg && (
        <div className="bg-rose-50/80 border border-rose-300 text-rose-800 px-4 py-3 rounded-xl text-xs flex items-center justify-between shadow-[1.5px_2px_0_#FECDD3]">
          <span className="flex items-center gap-2">
            <XCircle className="w-4 h-4 text-rose-600" />
            {errorMsg}
          </span>
          <button onClick={() => setErrorMsg(null)} className="text-rose-700 hover:underline text-xs font-semibold">
            Dismiss
          </button>
        </div>
      )}

      {/* Tabs */}
      <div className="flex border-b border-[var(--border)] gap-6 overflow-x-auto">
        <button
          type="button"
          onClick={() => setActiveTab('manifests')}
          className={`pb-3 text-xs font-mono font-bold border-b-2 transition-colors whitespace-nowrap flex items-center gap-2 ${
            activeTab === 'manifests'
              ? 'border-[var(--accent)] text-[var(--accent)]'
              : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]'
          }`}
        >
          <Truck className="w-4 h-4" />
          Transfer Manifests ({manifests.length})
        </button>
        {isManager && (
          <>
            <button
              type="button"
              onClick={() => setActiveTab('sorting')}
              className={`pb-3 text-xs font-mono font-bold border-b-2 transition-colors whitespace-nowrap flex items-center gap-2 ${
                activeTab === 'sorting'
                  ? 'border-[var(--accent)] text-[var(--accent)]'
                  : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]'
              }`}
            >
              <PackageCheck className="w-4 h-4" />
              Sorting &amp; Auto-Allocate
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('hub_batches')}
              className={`pb-3 text-xs font-mono font-bold border-b-2 transition-colors whitespace-nowrap flex items-center gap-2 ${
                activeTab === 'hub_batches'
                  ? 'border-[var(--accent)] text-[var(--accent)]'
                  : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]'
              }`}
            >
              <Boxes className="w-4 h-4" />
              Hub Inventory &amp; FFD Batches
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('bags')}
              className={`pb-3 text-xs font-mono font-bold border-b-2 transition-colors whitespace-nowrap flex items-center gap-2 ${
                activeTab === 'bags'
                  ? 'border-[var(--accent)] text-[var(--accent)]'
                  : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]'
              }`}
            >
              <Boxes className="w-4 h-4" />
              Consolidation Bags ({bags.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('discrepancies')}
              className={`pb-3 text-xs font-mono font-bold border-b-2 transition-colors whitespace-nowrap flex items-center gap-2 ${
                activeTab === 'discrepancies'
                  ? 'border-[var(--accent)] text-[var(--accent)]'
                  : 'border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]'
              }`}
            >
              <AlertTriangle className="w-4 h-4" />
              Discrepancies ({discrepancies.length})
            </button>
          </>
        )}
      </div>

      {/* Tab Content */}
      {loading ? (
        <div className="p-4 sm:p-12 text-center bg-[var(--surface)] rounded-2xl border border-[var(--border)] text-stone-500 font-mono text-xs shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
          Loading linehaul operations...
        </div>
      ) : activeTab === 'sorting' ? (
        <SortingAllocationPanel branches={branches} onAllocated={loadData} />
      ) : activeTab === 'hub_batches' ? (
        <IeloeHubBatchPanel branches={branches} onRefreshLinehaul={loadData} />
      ) : activeTab === 'manifests' ? (
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
          {manifests.length === 0 ? (
            <div className="p-4 sm:p-12 text-center text-stone-500">
              <Truck className="w-10 h-10 text-stone-400 mx-auto mb-3" />
              <p className="font-bold text-[var(--ink)]">No linehaul manifests found</p>
              <p className="text-xs text-stone-500 mt-1">
                Create a branch-to-branch manifest to consolidate bags and dispatch fleet vehicles.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[var(--bg)] border-b border-[var(--border)] text-xs font-mono font-bold text-[var(--ink-muted)] uppercase tracking-wider">
                    <th className="py-3.5 px-6">Manifest</th>
                    <th className="py-3.5 px-6">Corridor</th>
                    <th className="py-3.5 px-6">Vehicle & Seal</th>
                    <th className="py-3.5 px-6">Load Summary</th>
                    <th className="py-3.5 px-6">Status</th>
                    <th className="py-3.5 px-6 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DDD3C5]/50 text-sm">
                  {manifests.map((m) => (
                    <tr key={m.id} className="hover:bg-[var(--bg)]/40 transition-colors">
                      <td className="py-4 px-6">
                        <p className="font-mono font-bold text-[var(--color-ink)]">{m.manifest_number}</p>
                        {m.company_name && (
                          <p className="text-[11px] font-semibold text-[var(--accent)]">{m.company_name}</p>
                        )}
                        <p className="text-xs text-[var(--color-ink-3)]">
                          {new Date(m.created_at).toLocaleString()}
                          {m.allocated_by_name ? ` · By ${m.allocated_by_name}` : ''}
                        </p>
                      </td>
                      <td className="py-4 px-6">
                        <div className="flex items-center gap-1.5 text-[var(--color-ink)] font-medium">
                          <span>{m.origin_branch_name || `Branch #${m.origin_branch_id}`}</span>
                          <ArrowRightLeft className="w-3.5 h-3.5 text-[var(--color-ink-3)] shrink-0" />
                          <span>{m.dest_branch_name || `Branch #${m.dest_branch_id}`}</span>
                        </div>
                        {m.planned_departure_at && (
                          <p className="text-[11px] text-[var(--color-ink-3)] mt-0.5">
                            Planned ETD: {new Date(m.planned_departure_at).toLocaleString()}
                          </p>
                        )}
                      </td>
                      <td className="py-4 px-6">
                        <p className="font-semibold text-[var(--color-ink)]">{m.vehicle_number || 'Unassigned'}</p>
                        <p className="text-xs text-[var(--color-ink-3)]">
                          {m.seal_number ? `Seal: ${m.seal_number}` : 'Unsealed'}
                          {m.driver_name
                            ? ` • ${m.driver_name}${m.driver_employee_code ? ` (${m.driver_employee_code})` : ''}`
                            : ''}
                        </p>
                        {m.driver_accepted_at && (
                          <span className="inline-block mt-1 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-semibold">
                            Driver Accepted
                          </span>
                        )}
                      </td>
                      <td className="py-4 px-6">
                        <p className="font-semibold text-[var(--color-ink)]">
                          {m.received_parcel_count} / {m.expected_parcel_count} parcels
                        </p>
                        <p className="text-xs text-[var(--color-ink-3)]">
                          {m.bags.length} bag(s) • {m.total_weight_kg.toFixed(1)} kg
                        </p>
                      </td>
                      <td className="py-4 px-6">
                        <Badge status={m.status} />
                      </td>
                      <td className="py-4 px-6 text-right">
                        <div className="flex items-center justify-end gap-2">
                          {(m.status === 'DRAFT' || m.status === 'SEALED') &&
                            m.driver_id === user?.id &&
                            !m.driver_accepted_at && (
                              <button
                                type="button"
                                onClick={async () => {
                                  try {
                                    await linehaulApi.acceptManifest(m.id);
                                    showBanner(`Accepted linehaul run ${m.manifest_number}.`);
                                    await loadData();
                                  } catch (err: any) {
                                    setErrorMsg(err?.response?.data?.detail || 'Failed to accept manifest');
                                  }
                                }}
                                className="px-2.5 py-1.5 rounded-lg bg-[#D4FF24] text-[#030407] hover:brightness-95 text-xs font-bold cursor-pointer"
                              >
                                Accept Run
                              </button>
                            )}
                          {(m.status === 'DRAFT' || m.status === 'SEALED') && m.items?.length > 0 && (
                            <button
                              type="button"
                              onClick={() => {
                                setLoadingManifestTarget(m);
                                setItemLoadScanInput('');
                              }}
                              className="px-2.5 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 text-xs font-semibold cursor-pointer"
                            >
                              Verify Item QR ({m.items.filter((x: any) => x.loaded_verified).length}/{m.items.length})
                            </button>
                          )}
                          {(m.status === 'DRAFT' || m.status === 'SEALED') && isManager && (
                            <button
                              onClick={() => {
                                setDispatchTarget(m);
                                setDispatchForm({
                                  vehicle_id: m.vehicle_id ? m.vehicle_id.toString() : '',
                                  driver_id: m.driver_id ? m.driver_id.toString() : '',
                                  seal_number: m.seal_number || '',
                                  notes: '',
                                });
                              }}
                              className="px-3 py-1.5 rounded-lg bg-[var(--color-accent)] text-white hover:bg-[var(--color-accent-600)] text-xs font-semibold"
                            >
                              Dispatch
                            </button>
                          )}
                          {m.status === 'IN_TRANSIT' && (
                            <button
                              onClick={() => handleArriveManifest(m)}
                              className="px-3 py-1.5 rounded-lg bg-cyan-50 text-cyan-700 hover:bg-cyan-100 text-xs font-semibold"
                            >
                              Mark Arrived
                            </button>
                          )}
                          {(m.status === 'IN_TRANSIT' || m.status === 'ARRIVED') && isManager && (
                            <button
                              onClick={() => openReconcileModal(m)}
                              className="px-3 py-1.5 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-xs font-semibold inline-flex items-center gap-1"
                            >
                              <PackageCheck className="w-3.5 h-3.5" />
                              Reconcile
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : activeTab === 'bags' ? (
        <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
          {bags.length === 0 ? (
            <div className="p-4 sm:p-12 text-center text-stone-500">
              <Boxes className="w-10 h-10 text-stone-400 mx-auto mb-3" />
              <p className="font-bold text-[var(--ink)]">No consolidation bags created</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[var(--bg)] border-b border-[var(--border)] text-xs font-mono font-bold text-[var(--ink-muted)] uppercase tracking-wider">
                    <th className="py-3.5 px-6">Bag Code</th>
                    <th className="py-3.5 px-6">Corridor</th>
                    <th className="py-3.5 px-6">Contents</th>
                    <th className="py-3.5 px-6">Seal</th>
                    <th className="py-3.5 px-6">Status</th>
                    <th className="py-3.5 px-6 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DDD3C5]/50 text-sm">
                  {bags.map((bag) => (
                    <tr key={bag.id} className="hover:bg-[var(--bg)]/40 transition-colors">
                      <td className="py-4 px-6 font-mono font-bold text-[var(--ink)]">{bag.bag_code}</td>
                      <td className="py-4 px-6 text-[var(--ink)]">
                        {bag.origin_branch_name} → {bag.dest_branch_name}
                      </td>
                      <td className="py-4 px-6">
                        <span className="font-semibold text-[var(--ink)]">{bag.parcel_count} parcels</span>
                        <span className="text-xs text-stone-500 ml-2 font-mono">({bag.total_weight_kg.toFixed(1)} kg)</span>
                      </td>
                      <td className="py-4 px-6 font-mono text-xs text-stone-600">{bag.seal_number || '—'}</td>
                      <td className="py-4 px-6">
                        <Badge status={bag.status} />
                      </td>
                      <td className="py-4 px-6 text-right">
                        <div className="flex items-center justify-end gap-2">
                          {bag.status === 'OPEN' && (
                            <>
                              <button
                                onClick={() => {
                                  setAttachBagTarget(bag);
                                  setSelectedBagParcelIds([]);
                                }}
                                className="px-3 py-1.5 rounded-lg bg-blue-50 text-[var(--ink)] hover:border-[var(--accent)] border border-[var(--border)] text-xs font-semibold"
                              >
                                Add Parcels
                              </button>
                              <button
                                onClick={() => handleSealBag(bag)}
                                className="px-3 py-1.5 rounded-lg bg-[var(--bg)] text-[var(--accent)] border border-[var(--border)] hover:border-[var(--accent)] text-xs font-bold inline-flex items-center gap-1"
                              >
                                <Lock className="w-3.5 h-3.5" />
                                Seal Bag
                              </button>
                            </>
                          )}
                          {bag.status === 'RECEIVED' && (
                            <button
                              onClick={() => handleDebag(bag)}
                              className="px-3 py-1.5 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-300 hover:bg-emerald-100 text-xs font-semibold inline-flex items-center gap-1"
                            >
                              <Unlock className="w-3.5 h-3.5" />
                              De-bag at Dest
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              onClick={() => setDiscModalOpen(true)}
              className="inline-flex items-center gap-2 px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs rounded-xl shadow-[1.5px_2px_0_#9F1239]"
            >
              <AlertTriangle className="w-4 h-4" />
              Log Transfer Discrepancy
            </button>
          </div>
          <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
            {discrepancies.length === 0 ? (
              <div className="p-4 sm:p-12 text-center text-stone-500">
                <ShieldCheck className="w-10 h-10 text-emerald-500 mx-auto mb-3" />
                <p className="font-bold text-[var(--ink)]">Zero open transfer discrepancies</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="bg-[var(--bg)] border-b border-[var(--border)] text-xs font-mono font-bold text-[var(--ink-muted)] uppercase tracking-wider">
                      <th className="py-3.5 px-6">Manifest / Parcel</th>
                      <th className="py-3.5 px-6">Type & Severity</th>
                      <th className="py-3.5 px-6">Description</th>
                      <th className="py-3.5 px-6">Status</th>
                      <th className="py-3.5 px-6 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#DDD3C5]/50 text-sm">
                    {discrepancies.map((d) => (
                      <tr key={d.id} className="hover:bg-[var(--bg)]/40 transition-colors">
                        <td className="py-4 px-6">
                          <p className="font-mono font-semibold text-[var(--ink)]">{d.manifest_number || `M#${d.manifest_id}`}</p>
                          <p className="text-xs text-stone-500 font-mono">{d.tracking_number || 'Manifest-level'}</p>
                        </td>
                        <td className="py-4 px-6">
                          <div className="flex items-center gap-2">
                            <Badge status={d.discrepancy_type} />
                            <Badge status={d.severity} />
                          </div>
                        </td>
                        <td className="py-4 px-6 max-w-md text-[var(--ink)]">
                          <p>{d.description}</p>
                          {d.resolution_notes && (
                            <p className="text-xs text-emerald-700 mt-1 font-mono">Resolution: {d.resolution_notes}</p>
                          )}
                        </td>
                        <td className="py-4 px-6">
                          <Badge status={d.status} />
                        </td>
                        <td className="py-4 px-6 text-right">
                          {d.status !== 'RESOLVED' && (
                            <button
                              onClick={() => {
                                setResolveTarget(d);
                                setResolveForm({
                                  status: 'RESOLVED',
                                  resolution_notes: '',
                                  release_parcel_to_dest: false,
                                });
                              }}
                              className="px-3 py-1.5 rounded-lg bg-blue-50 hover:border-[var(--accent)] border border-[var(--border)] text-[var(--ink)] text-xs font-semibold"
                            >
                              Resolve
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Create Manifest Modal */}
      <Modal
        isOpen={manifestModalOpen}
        onClose={() => setManifestModalOpen(false)}
        title="Create Linehaul Transfer Manifest"
        maxWidth="lg"
      >
        <form onSubmit={handleCreateManifest} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Origin Branch *</label>
              <select
                required
                value={manifestForm.origin_branch_id}
                onChange={(e) =>
                  setManifestForm({ ...manifestForm, origin_branch_id: e.target.value, bag_ids: [], parcel_ids: [] })
                }
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="">Select origin hub</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_code} - {b.branch_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Destination Branch *</label>
              <select
                required
                value={manifestForm.dest_branch_id}
                onChange={(e) =>
                  setManifestForm({ ...manifestForm, dest_branch_id: e.target.value, bag_ids: [], parcel_ids: [] })
                }
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="">Select destination hub</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_code} - {b.branch_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Linehaul Vehicle</label>
              <select
                value={manifestForm.vehicle_id}
                onChange={(e) => setManifestForm({ ...manifestForm, vehicle_id: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="">Assign later or select available vehicle</option>
                {vehicles
                  .filter((v) => v.status === 'AVAILABLE' && v.is_active)
                  .map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.vehicle_number} ({v.vehicle_type} - {v.max_weight_kg}kg)
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Driver</label>
              <select
                value={manifestForm.driver_id}
                onChange={(e) => setManifestForm({ ...manifestForm, driver_id: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="">Optional driver</option>
                {drivers.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} {d.employee_code ? `(${d.employee_code})` : `(${d.role})`}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {manifestForm.origin_branch_id && manifestForm.dest_branch_id && (
            <div className="space-y-3 bg-[var(--color-paper-2)] p-4 rounded-xl border border-[var(--color-line)]">
              <div>
                <p className="text-xs font-bold text-[var(--color-ink)] mb-2">
                  Sealed Bags on Corridor ({corridorSealedBags(manifestForm.origin_branch_id, manifestForm.dest_branch_id).length})
                </p>
                <div className="flex flex-wrap gap-2">
                  {corridorSealedBags(manifestForm.origin_branch_id, manifestForm.dest_branch_id).map((bag) => {
                    const checked = manifestForm.bag_ids.includes(bag.id);
                    return (
                      <label key={bag.id} className="inline-flex items-center gap-1.5 text-xs bg-[var(--color-surface)] px-2.5 py-1.5 rounded-lg border border-[var(--color-line)] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...manifestForm.bag_ids, bag.id]
                              : manifestForm.bag_ids.filter((id) => id !== bag.id);
                            setManifestForm({ ...manifestForm, bag_ids: next });
                          }}
                        />
                        <span className="font-mono font-semibold">{bag.bag_code}</span>
                        <span className="text-[var(--color-ink-3)]">({bag.parcel_count}p)</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              <div>
                <p className="text-xs font-bold text-[var(--color-ink)] mb-2">
                  Loose Parcels Ready at Origin ({corridorEligibleParcels(manifestForm.origin_branch_id, manifestForm.dest_branch_id).length})
                </p>
                <div className="flex flex-wrap gap-2 max-h-32 overflow-y-auto">
                  {corridorEligibleParcels(manifestForm.origin_branch_id, manifestForm.dest_branch_id).map((p) => {
                    const checked = manifestForm.parcel_ids.includes(p.id);
                    return (
                      <label key={p.id} className="inline-flex items-center gap-1.5 text-xs bg-[var(--color-surface)] px-2.5 py-1.5 rounded-lg border border-[var(--color-line)] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...manifestForm.parcel_ids, p.id]
                              : manifestForm.parcel_ids.filter((id) => id !== p.id);
                            setManifestForm({ ...manifestForm, parcel_ids: next });
                          }}
                        />
                        <span className="font-mono font-semibold">{p.tracking_number}</span>
                        <span className="text-[var(--color-ink-3)]">({p.weight_kg}kg)</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Seal Number (Optional)</label>
              <input
                type="text"
                placeholder="e.g. SEAL-LH-001"
                value={manifestForm.seal_number}
                onChange={(e) => setManifestForm({ ...manifestForm, seal_number: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Planned Departure (Optional)</label>
              <input
                type="datetime-local"
                value={manifestForm.planned_departure_at}
                onChange={(e) => setManifestForm({ ...manifestForm, planned_departure_at: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              />
            </div>
          </div>

          {/* Itemized Parcel Loading Verification Modal rendered after manifest modal */}

          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setManifestModalOpen(false)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
              Cancel
            </button>
            <button type="submit" className="px-6 py-2 bg-[var(--color-accent)] text-white font-semibold rounded-xl text-sm hover:bg-[var(--color-accent-600)]">
              Create Manifest
            </button>
          </div>
        </form>
      </Modal>

      {/* Create Bag Modal */}
      <Modal isOpen={bagModalOpen} onClose={() => setBagModalOpen(false)} title="Create Consolidation Bag" maxWidth="md">
        <form onSubmit={handleCreateBag} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Origin Branch *</label>
            <select
              required
              value={bagForm.origin_branch_id}
              onChange={(e) => setBagForm({ ...bagForm, origin_branch_id: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            >
              <option value="">Select origin branch</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_code} - {b.branch_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Destination Branch *</label>
            <select
              required
              value={bagForm.dest_branch_id}
              onChange={(e) => setBagForm({ ...bagForm, dest_branch_id: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            >
              <option value="">Select destination branch</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_code} - {b.branch_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Notes</label>
            <input
              type="text"
              value={bagForm.notes}
              onChange={(e) => setBagForm({ ...bagForm, notes: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setBagModalOpen(false)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
              Cancel
            </button>
            <button type="submit" className="px-6 py-2 bg-[var(--color-accent)] text-white font-semibold rounded-xl text-sm hover:bg-[var(--color-accent-600)]">
              Create Bag
            </button>
          </div>
        </form>
      </Modal>

      {/* Attach Parcels to Bag Modal */}
      <Modal
        isOpen={!!attachBagTarget}
        onClose={() => setAttachBagTarget(null)}
        title={`Consolidate Parcels into ${attachBagTarget?.bag_code || ''}`}
        maxWidth="md"
      >
        {attachBagTarget && (
          <form onSubmit={handleAttachParcelsToBag} className="space-y-4">
            <div className="space-y-2 max-h-60 overflow-y-auto bg-[var(--color-paper-2)] p-3 rounded-xl border border-[var(--color-line)]">
              {corridorEligibleParcels(
                attachBagTarget.origin_branch_id.toString(),
                attachBagTarget.dest_branch_id.toString()
              ).length === 0 ? (
                <p className="text-xs text-[var(--color-ink-3)]">No eligible AT_ORIGIN_BRANCH parcels found for this corridor.</p>
              ) : (
                corridorEligibleParcels(
                  attachBagTarget.origin_branch_id.toString(),
                  attachBagTarget.dest_branch_id.toString()
                ).map((p) => (
                  <label key={p.id} className="flex items-center justify-between text-xs bg-[var(--color-surface)] p-2.5 rounded-lg border border-[var(--color-line)] cursor-pointer">
                    <span className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={selectedBagParcelIds.includes(p.id)}
                        onChange={(e) => {
                          setSelectedBagParcelIds(
                            e.target.checked
                              ? [...selectedBagParcelIds, p.id]
                              : selectedBagParcelIds.filter((id) => id !== p.id)
                          );
                        }}
                      />
                      <span className="font-mono font-semibold">{p.tracking_number}</span>
                    </span>
                    <span className="text-[var(--color-ink-3)]">{p.weight_kg} kg</span>
                  </label>
                ))
              )}
            </div>
            <div className="flex justify-end gap-3 pt-2">
              <button type="button" onClick={() => setAttachBagTarget(null)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
                Cancel
              </button>
              <button type="submit" disabled={selectedBagParcelIds.length === 0} className="px-6 py-2 bg-[var(--color-accent)] disabled:opacity-50 text-white font-semibold rounded-xl text-sm">
                Load Selected Parcels
              </button>
            </div>
          </form>
        )}
      </Modal>

      {/* Dispatch Manifest Modal */}
      <Modal
        isOpen={!!dispatchTarget}
        onClose={() => setDispatchTarget(null)}
        title={`Dispatch Manifest ${dispatchTarget?.manifest_number || ''}`}
        maxWidth="md"
      >
        <form onSubmit={handleDispatchManifest} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Assign Vehicle *</label>
            <select
              required
              value={dispatchForm.vehicle_id}
              onChange={(e) => setDispatchForm({ ...dispatchForm, vehicle_id: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            >
              <option value="">Select available vehicle</option>
              {vehicles
                .filter((v) => v.status === 'AVAILABLE' && v.is_active)
                .map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_number} ({v.max_weight_kg} kg max)
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Linehaul Seal Number</label>
            <input
              type="text"
              placeholder="Auto-generated if blank"
              value={dispatchForm.seal_number}
              onChange={(e) => setDispatchForm({ ...dispatchForm, seal_number: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setDispatchTarget(null)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
              Cancel
            </button>
            <button type="submit" className="px-6 py-2 bg-[var(--color-accent)] text-white font-semibold rounded-xl text-sm hover:bg-[var(--color-accent-600)]">
              Confirm Linehaul Dispatch
            </button>
          </div>
        </form>
      </Modal>

      {/* Reconcile Modal */}
      <Modal
        isOpen={!!reconcileTarget}
        onClose={() => setReconcileTarget(null)}
        title={`Inward Reconciliation: ${reconcileTarget?.manifest_number || ''}`}
        maxWidth="lg"
      >
        {reconcileTarget && (
          <form onSubmit={handleReconcileSubmit} className="space-y-4">
            <div className="max-h-64 overflow-y-auto divide-y divide-slate-100 border border-[var(--color-line)] rounded-xl">
              {reconcileTarget.items.map((item) => (
                <div key={item.id} className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-[var(--color-surface)]">
                  <div>
                    <p className="font-mono font-bold text-sm text-[var(--color-ink)]">{item.tracking_number}</p>
                    <p className="text-xs text-[var(--color-ink-3)]">
                      {item.weight_kg} kg {item.bag_code ? `• Bag ${item.bag_code}` : '• Loose'}
                    </p>
                  </div>
                  <select
                    value={itemOutcomes[item.tracking_number] || 'RECEIVED'}
                    onChange={(e) =>
                      setItemOutcomes({
                        ...itemOutcomes,
                        [item.tracking_number]: e.target.value as 'RECEIVED' | 'DAMAGED' | 'MISSING',
                      })
                    }
                    className="px-3 py-1.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-lg text-xs font-semibold"
                  >
                    <option value="RECEIVED">Received Intact</option>
                    <option value="DAMAGED">Damaged</option>
                    <option value="MISSING">Missing / Short</option>
                  </select>
                </div>
              ))}
            </div>

            <label className="flex items-center gap-2 text-sm text-[var(--color-ink)] font-medium">
              <input type="checkbox" checked={sealIntact} onChange={(e) => setSealIntact(e.target.checked)} />
              Linehaul seal intact on arrival ({reconcileTarget.seal_number || 'N/A'})
            </label>

            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">
                Unexpected Excess Tracking Numbers (comma-separated, optional)
              </label>
              <input
                type="text"
                value={excessInput}
                onChange={(e) => setExcessInput(e.target.value)}
                placeholder="e.g. LF-2026-EXCESS1"
                className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Reconciliation Notes</label>
              <input
                type="text"
                value={reconcileNotes}
                onChange={(e) => setReconcileNotes(e.target.value)}
                className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              />
            </div>

            <div className="flex justify-end gap-3 pt-2">
              <button type="button" onClick={() => setReconcileTarget(null)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
                Cancel
              </button>
              <button type="submit" className="px-6 py-2 bg-emerald-600 text-white font-semibold rounded-xl text-sm hover:bg-emerald-700">
                Complete Reconciliation
              </button>
            </div>
          </form>
        )}
      </Modal>

      {/* Report Discrepancy Modal */}
      <Modal isOpen={discModalOpen} onClose={() => setDiscModalOpen(false)} title="Log Transfer Discrepancy" maxWidth="md">
        <form onSubmit={handleReportDiscrepancy} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Manifest *</label>
            <select
              required
              value={discForm.manifest_id}
              onChange={(e) => setDiscForm({ ...discForm, manifest_id: e.target.value })}
              className="w-full px-3.5 py-2.5 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            >
              <option value="">Select dispatched/arrived manifest</option>
              {manifests
                .filter((m) => m.status === 'IN_TRANSIT' || m.status === 'ARRIVED' || m.status === 'RECONCILED')
                .map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.manifest_number} ({m.status})
                  </option>
                ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Type</label>
              <select
                value={discForm.discrepancy_type}
                onChange={(e) => setDiscForm({ ...discForm, discrepancy_type: e.target.value })}
                className="w-full px-3 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="MISSING">MISSING</option>
                <option value="DAMAGED">DAMAGED</option>
                <option value="EXCESS">EXCESS</option>
                <option value="SEAL_BROKEN">SEAL_BROKEN</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Severity</label>
              <select
                value={discForm.severity}
                onChange={(e) => setDiscForm({ ...discForm, severity: e.target.value })}
                className="w-full px-3 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Tracking Number (Optional)</label>
            <input
              type="text"
              value={discForm.tracking_number}
              onChange={(e) => setDiscForm({ ...discForm, tracking_number: e.target.value })}
              className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Incident Description *</label>
            <textarea
              required
              minLength={5}
              rows={3}
              value={discForm.description}
              onChange={(e) => setDiscForm({ ...discForm, description: e.target.value })}
              className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setDiscModalOpen(false)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
              Cancel
            </button>
            <button type="submit" className="px-6 py-2 bg-rose-600 text-white font-semibold rounded-xl text-sm">
              Submit Discrepancy
            </button>
          </div>
        </form>
      </Modal>

      {/* Resolve Discrepancy Modal */}
      <Modal
        isOpen={!!resolveTarget}
        onClose={() => setResolveTarget(null)}
        title={`Resolve Discrepancy #${resolveTarget?.id || ''}`}
        maxWidth="md"
      >
        <form onSubmit={handleResolveDiscrepancy} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Resolution Status</label>
            <select
              value={resolveForm.status}
              onChange={(e) => setResolveForm({ ...resolveForm, status: e.target.value })}
              className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            >
              <option value="INVESTIGATING">INVESTIGATING</option>
              <option value="RESOLVED">RESOLVED</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[var(--color-ink-2)] mb-1">Resolution Notes *</label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={resolveForm.resolution_notes}
              onChange={(e) => setResolveForm({ ...resolveForm, resolution_notes: e.target.value })}
              className="w-full px-3.5 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-sm"
            />
          </div>
          {resolveTarget?.parcel_id && resolveForm.status === 'RESOLVED' && (
            <label className="flex items-center gap-2 text-sm text-[var(--color-ink)] font-medium">
              <input
                type="checkbox"
                checked={resolveForm.release_parcel_to_dest}
                onChange={(e) => setResolveForm({ ...resolveForm, release_parcel_to_dest: e.target.checked })}
              />
              Release parcel from ON_HOLD to AT_DESTINATION_BRANCH
            </label>
          )}
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setResolveTarget(null)} className="px-4 py-2 text-[var(--color-ink-2)] font-semibold text-sm">
              Cancel
            </button>
            <button type="submit" className="px-6 py-2 bg-[var(--color-accent)] text-white font-semibold rounded-xl text-sm">
              Save Resolution
            </button>
          </div>
        </form>
      </Modal>

      {/* Itemized Parcel Loading QR Verification Modal */}
      <Modal
        isOpen={!!loadingManifestTarget}
        onClose={() => setLoadingManifestTarget(null)}
        title={`Itemized Loading Scan: ${loadingManifestTarget?.manifest_number || ''}`}
        maxWidth="lg"
      >
        {loadingManifestTarget && (
          <div className="space-y-4">
            <div className="text-xs text-[var(--color-ink-2)] flex flex-wrap items-center justify-between gap-2 bg-[var(--color-paper-2)] p-3 rounded-xl border border-[var(--color-line)]">
              <span>
                Corridor: <strong>{loadingManifestTarget.origin_branch_name}</strong> →{' '}
                <strong>{loadingManifestTarget.dest_branch_name}</strong>
              </span>
              <span className="font-mono font-bold">
                Verified: {loadingManifestTarget.items.filter((i: any) => i.loaded_verified).length} /{' '}
                {loadingManifestTarget.items.length}
              </span>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!itemLoadScanInput.trim()) return;
                setItemLoadBusy(true);
                try {
                  const res = await lifecycleApi.verifyManifestItemLoad(
                    loadingManifestTarget.id,
                    itemLoadScanInput.trim(),
                  );
                  showBanner(
                    `Loaded item ${res.tracking_number} verified (${res.verified_count}/${res.total_expected}).`,
                  );
                  setItemLoadScanInput('');
                  await loadData();
                  const refreshed = await linehaulApi.listManifests();
                  const updated = refreshed.find((m) => m.id === loadingManifestTarget.id) || null;
                  setLoadingManifestTarget(updated);
                } catch (err: any) {
                  setErrorMsg(err?.response?.data?.detail || 'Item load verification failed');
                } finally {
                  setItemLoadBusy(false);
                }
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={itemLoadScanInput}
                onChange={(e) => setItemLoadScanInput(e.target.value)}
                placeholder="Scan parcel QR or enter tracking number..."
                className="flex-1 px-3 py-2 bg-[var(--color-paper-2)] border border-[var(--color-line)] rounded-xl text-xs font-mono"
              />
              <button
                type="submit"
                disabled={itemLoadBusy || !itemLoadScanInput.trim()}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold disabled:opacity-50 cursor-pointer"
              >
                {itemLoadBusy ? 'Verifying...' : 'Scan & Load'}
              </button>
            </form>

            <div className="max-h-64 overflow-y-auto divide-y divide-slate-100 border border-[var(--color-line)] rounded-xl">
              {loadingManifestTarget.items.map((item: any) => (
                <div
                  key={item.id}
                  className="p-3 flex items-center justify-between gap-2 bg-[var(--color-surface)] text-xs"
                >
                  <div>
                    <p className="font-mono font-bold text-[var(--color-ink)]">{item.tracking_number}</p>
                    <p className="text-[11px] text-[var(--color-ink-3)]">
                      {item.weight_kg} kg {item.bag_code ? `• Bag ${item.bag_code}` : '• Loose'}
                    </p>
                  </div>
                  {item.loaded_verified ? (
                    <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 font-semibold text-[11px]">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Loaded
                    </span>
                  ) : (
                    <button
                      type="button"
                      disabled={itemLoadBusy}
                      onClick={async () => {
                        setItemLoadBusy(true);
                        try {
                          const res = await lifecycleApi.verifyManifestItemLoad(
                            loadingManifestTarget.id,
                            item.tracking_number,
                          );
                          showBanner(
                            `Loaded item ${res.tracking_number} verified (${res.verified_count}/${res.total_expected}).`,
                          );
                          await loadData();
                          const refreshed = await linehaulApi.listManifests();
                          const updated = refreshed.find((m) => m.id === loadingManifestTarget.id) || null;
                          setLoadingManifestTarget(updated);
                        } catch (err: any) {
                          setErrorMsg(err?.response?.data?.detail || 'Item load verification failed');
                        } finally {
                          setItemLoadBusy(false);
                        }
                      }}
                      className="px-3 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-semibold cursor-pointer"
                    >
                      Verify Load QR
                    </button>
                  )}
                </div>
              ))}
            </div>

            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setLoadingManifestTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 cursor-pointer"
              >
                Close
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
