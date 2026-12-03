import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowRightLeft,
  Building2,
  Edit3,
  GitBranch,
  MapPin,
  Network,
  Plus,
  Sparkles,
  Trash2,
  Truck,
  Warehouse,
} from 'lucide-react';
import { branchApi, centralizedApi, geographyApi, organizationApi } from '../api';
import { formatApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { BranchDetailResponse, HubSuggestionItem } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { TamilNaduMap } from '../components/TamilNaduMap';

export const BranchHubsPage: React.FC = () => {
  const { user } = useAuth();
  const { activeCompany, contextVersion } = useCompany();
  const [searchParams, setSearchParams] = useSearchParams();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';
  const isOrgAdmin = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const [hubs, setHubs] = useState<any[]>([]);
  const [branches, setBranches] = useState<any[]>([]);
  const [companyOptions, setCompanyOptions] = useState<any[]>([]);
  const [totalHubs, setTotalHubs] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [hubTypeFilter, setHubTypeFilter] = useState(searchParams.get('hub_type') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [selectedHub, setSelectedHub] = useState<any | null>(null);
  const [hubDetails, setHubDetails] = useState<BranchDetailResponse | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [viewMode, setViewMode] = useState<'network' | 'map'>('network');
  const [loading, setLoading] = useState(true);

  // Add Hub Modal
  const [hubModalOpen, setHubModalOpen] = useState(false);
  const [hubForm, setHubForm] = useState({
    organization_id: '',
    branch_code: '',
    branch_name: '',
    hub_type: 'REGIONAL_HUB',
    handling_capacity_kg: '5000',
    address: '',
    pincode: '600032',
    city: 'Chennai',
    district: 'Chennai',
    state: 'Tamil Nadu',
    country: 'India',
    contact_email: '',
    contact_phone: '',
    latitude: '13.0068',
    longitude: '80.2206',
  });
  const [formError, setFormError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Assign Branch to Hub Modal
  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const [targetBranchId, setTargetBranchId] = useState<string>('');
  const [targetHubId, setTargetHubId] = useState<string>('');
  const [suggestions, setSuggestions] = useState<HubSuggestionItem[]>([]);
  const [loadingSuggest, setLoadingSuggest] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [editingHub, setEditingHub] = useState<any | null>(null);
  const [deactivateHubTarget, setDeactivateHubTarget] = useState<any | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadData = useCallback(async (recentCreatedHub?: any) => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (filters.district) nextParams.set('district', filters.district);
    if (filters.city) nextParams.set('city', filters.city);
    if (hubTypeFilter) nextParams.set('hub_type', hubTypeFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const boundaryPromise = geographyApi.getTamilNaduBoundary?.().catch(() => null) ?? Promise.resolve(null);
      try {
        const [hubPage, brPage, boundary] = await Promise.all([
          centralizedApi.listHubs({
            company_id: filters.company_id ? Number(filters.company_id) : undefined,
            district: filters.district || undefined,
            city: filters.city || undefined,
            hub_type: hubTypeFilter || undefined,
            search: debouncedSearch || undefined,
            page,
            page_size: pageSize,
          }),
          centralizedApi.listBranches({
            company_id: filters.company_id ? Number(filters.company_id) : undefined,
            district: filters.district || undefined,
            city: filters.city || undefined,
            page: 1,
            page_size: 25,
          }).catch(() => ({ items: [], total: 0 })),
          boundaryPromise,
        ]);
        let hubRows = hubPage.items || [];
        let hubTotalCount = hubPage.total || 0;
        if (recentCreatedHub && !hubRows.some((h: any) => h.id === recentCreatedHub.id)) {
          const companyName =
            companyOptions.find((c) => Number(c.id) === Number(recentCreatedHub.organization_id))?.name ||
            activeCompany?.name;
          hubRows = [
            { ...recentCreatedHub, company_name: recentCreatedHub.company_name || companyName },
            ...hubRows,
          ];
          hubTotalCount = Math.max(hubTotalCount, hubRows.length);
        }
        setHubs(hubRows);
        setTotalHubs(hubTotalCount);
        setBranches(brPage.items || []);
        if (boundary) setBoundaryGeoJson(boundary);
        if (recentCreatedHub) {
          setSelectedHub(
            hubRows.find((h: any) => h.id === recentCreatedHub.id) || recentCreatedHub,
          );
        } else {
          setSelectedHub((prev: any) =>
            prev && hubRows.some((h: any) => h.id === prev.id)
              ? hubRows.find((h: any) => h.id === prev.id)
              : hubRows[0] || null,
          );
        }
      } catch {
        const [allFacilities, boundary] = await Promise.all([
          branchApi.list(),
          boundaryPromise,
        ]);
        const hubRows = allFacilities.filter((f) => f.is_hub);
        const localRows = allFacilities.filter((f) => !f.is_hub);
        setHubs(hubRows);
        setTotalHubs(hubRows.length);
        setBranches(localRows);
        if (boundary) setBoundaryGeoJson(boundary);
        if (recentCreatedHub) {
          setSelectedHub(recentCreatedHub);
        } else if (hubRows.length > 0) {
          setSelectedHub((prev: any) =>
            prev && hubRows.some((h: any) => h.id === prev.id)
              ? hubRows.find((h: any) => h.id === prev.id)
              : hubRows[0],
          );
        }
      }
    } catch (err) {
      console.error('Failed to load hubs network', err);
    } finally {
      setLoading(false);
    }
  }, [contextVersion, debouncedSearch, filters.company_id, filters.district, filters.city, hubTypeFilter, page, pageSize, setSearchParams, companyOptions, activeCompany?.name]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!isSuperAdmin) return;
    let cancelled = false;
    centralizedApi
      .getFilterOptions({})
      .then(async (res) => {
        if (cancelled) return;
        const list = res.companies || [];
        if (filters.company_id && !list.some((c: any) => String(c.id) === filters.company_id)) {
          try {
            const org = await organizationApi.get(Number(filters.company_id));
            if (!cancelled && org) list.unshift(org);
          } catch {
            // ignore missing custom org id
          }
        }
        setCompanyOptions(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [isSuperAdmin, filters.company_id]);

  useEffect(() => {
    if (!selectedHub) {
      setHubDetails(null);
      return;
    }
    branchApi
      .getDetails(selectedHub.id)
      .then((det) => setHubDetails(det))
      .catch(() => setHubDetails(null));
  }, [selectedHub]);

  const openAddHubModal = () => {
    const defaultOrgId =
      filters.company_id ||
      (activeCompany?.id ? String(activeCompany.id) : '') ||
      (companyOptions[0]?.id ? String(companyOptions[0].id) : '1');
    setFormError(null);
    setActionError(null);
    setHubForm({
      organization_id: isSuperAdmin ? defaultOrgId : '',
      branch_code: '',
      branch_name: '',
      hub_type: 'REGIONAL_HUB',
      handling_capacity_kg: '5000',
      address: '',
      pincode: '600032',
      city: 'Chennai',
      district: 'Chennai',
      state: 'Tamil Nadu',
      country: 'India',
      contact_email: '',
      contact_phone: '',
      latitude: '13.0068',
      longitude: '80.2206',
    });
    setHubModalOpen(true);
  };

  const handleCreateHub = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setActionError(null);
    const parsedCap = hubForm.handling_capacity_kg.trim()
      ? Number(hubForm.handling_capacity_kg)
      : undefined;
    const parsedLat = hubForm.latitude.trim() ? Number(hubForm.latitude) : undefined;
    const parsedLng = hubForm.longitude.trim() ? Number(hubForm.longitude) : undefined;
    if (parsedCap !== undefined && (!Number.isFinite(parsedCap) || parsedCap <= 0)) {
      setFormError('Handling capacity must be a positive number in kg.');
      return;
    }
    if (parsedLat !== undefined && !Number.isFinite(parsedLat)) {
      setFormError('Latitude must be a valid number.');
      return;
    }
    if (parsedLng !== undefined && !Number.isFinite(parsedLng)) {
      setFormError('Longitude must be a valid number.');
      return;
    }

    try {
      const targetOrg =
        isSuperAdmin && hubForm.organization_id ? Number(hubForm.organization_id) : undefined;
      const created = await branchApi.create({
        ...(targetOrg ? { organization_id: targetOrg } : {}),
        branch_code: hubForm.branch_code.trim().toUpperCase(),
        branch_name: hubForm.branch_name.trim(),
        hub_type: hubForm.hub_type,
        is_hub: true,
        handling_capacity_kg: parsedCap,
        address: hubForm.address.trim(),
        pincode: hubForm.pincode.trim(),
        city: hubForm.city.trim(),
        district: hubForm.district.trim() || hubForm.city.trim() || undefined,
        state: hubForm.state.trim() || 'Tamil Nadu',
        country: hubForm.country.trim() || 'India',
        contact_email: hubForm.contact_email.trim(),
        contact_phone: hubForm.contact_phone.trim(),
        latitude: parsedLat,
        longitude: parsedLng,
      } as any);
      setHubModalOpen(false);
      setActionMsg(`Created hub ${created.branch_name} (${created.branch_code}).`);
      setSelectedHub(created);
      setHubForm({
        organization_id: isSuperAdmin ? (filters.company_id || String(created.organization_id || '1')) : '',
        branch_code: '',
        branch_name: '',
        hub_type: 'REGIONAL_HUB',
        handling_capacity_kg: '5000',
        address: '',
        pincode: '600032',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        country: 'India',
        contact_email: '',
        contact_phone: '',
        latitude: '13.0068',
        longitude: '80.2206',
      });
      if (isSuperAdmin && filters.company_id && Number(filters.company_id) !== created.organization_id) {
        setFilters((prev) => ({
          ...prev,
          company_id: String(created.organization_id),
          district: '',
          city: '',
        }));
        setHubTypeFilter('');
        setPage(1);
      } else {
        loadData(created);
      }
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to create hub. Verify Tamil Nadu coordinates and unique code.'));
    }
  };

  const handleSaveEditHub = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingHub) return;
    setFormError(null);
    try {
      await branchApi.update(editingHub.id, {
        branch_name: editingHub.branch_name,
        hub_type: editingHub.hub_type,
        handling_capacity_kg: editingHub.handling_capacity_kg ? parseFloat(editingHub.handling_capacity_kg) : undefined,
        address: editingHub.address,
        city: editingHub.city,
        district: editingHub.district || undefined,
        pincode: editingHub.pincode,
        contact_email: editingHub.contact_email,
        contact_phone: editingHub.contact_phone,
      } as any);
      setActionMsg(`Updated sorting hub ${editingHub.branch_name}.`);
      setEditingHub(null);
      loadData();
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to update hub details.'));
    }
  };

  const handleConfirmDeactivateHub = async () => {
    if (!deactivateHubTarget) return;
    setActionError(null);
    setFormError(null);
    try {
      await branchApi.delete(deactivateHubTarget.id);
      setActionMsg(`Deactivated hub ${deactivateHubTarget.branch_name}.`);
      setDeactivateHubTarget(null);
      loadData();
    } catch (err: any) {
      setActionError(formatApiError(err, 'Cannot deactivate hub with active shipments or connected branches.'));
      setDeactivateHubTarget(null);
    }
  };

  const handleFetchSuggestions = async (branchId: number) => {
    setLoadingSuggest(true);
    setSuggestions([]);
    try {
      const res = await branchApi.suggestHubs(branchId);
      setSuggestions(res);
      if (res.length > 0 && !targetHubId) {
        setTargetHubId(String(res[0].hub_id));
      }
    } catch {
      setSuggestions([]);
    } finally {
      setLoadingSuggest(false);
    }
  };

  const handleAssignSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetBranchId) return;
    setActionMsg(null);
    try {
      const updated = await branchApi.assignHub(
        Number(targetBranchId),
        targetHubId ? Number(targetHubId) : null,
      );
      setAssignModalOpen(false);
      setActionMsg(`Branch ${updated.branch_name} connected cleanly.`);
      loadData();
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to assign branch to hub.'));
    }
  };

  const validFacilityStops = useMemo(() => {
    return [...hubs, ...branches]
      .filter((f) => f.latitude != null && f.longitude != null)
      .map((f, idx) => ({
        sequence: idx + 1,
        role: f.is_hub ? 'ORIGIN' : 'WAYPOINT',
        label: `${f.is_hub ? 'HUB' : 'BR'}: ${f.branch_name}`,
        sublabel: `${f.city}${f.is_demo ? ' · Demo/Approx' : ''}`,
        latitude: Number(f.latitude),
        longitude: Number(f.longitude),
      }));
  }, [hubs, branches]);

  return (
    <div className="space-y-5 lf-panel-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2">
            <Warehouse className="w-5 h-5 text-blue-600" />
            <span>Branch Hubs &amp; Sorting Network</span>
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            LogiFlows Global Limited · Centralized sorting hubs, connected local branches, and active linehaul transfers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
            <button
              type="button"
              onClick={() => setViewMode('network')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                viewMode === 'network' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Network className="w-3.5 h-3.5" /> Network View
            </button>
            <button
              type="button"
              onClick={() => setViewMode('map')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                viewMode === 'map' ? 'bg-blue-600 text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <MapPin className="w-3.5 h-3.5" /> Tamil Nadu Map
            </button>
          </div>

          <Link
            to="/linehaul"
            className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium inline-flex items-center gap-1.5"
          >
            <ArrowRightLeft className="w-3.5 h-3.5 text-blue-600" /> Linehaul Transfers
          </Link>

          {isOrgAdmin && (
            <>
              <button
                type="button"
                onClick={() => {
                  setFormError(null);
                  setSuggestions([]);
                  setAssignModalOpen(true);
                }}
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-800 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
              >
                <GitBranch className="w-3.5 h-3.5 text-blue-600" /> Connect Branch
              </button>
              <button
                type="button"
                onClick={openAddHubModal}
                className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-xs cursor-pointer"
              >
                <Plus className="w-4 h-4" /> Add Hub
              </button>
            </>
          )}
        </div>
      </div>

      {actionMsg && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex justify-between">
          <span>{actionMsg}</span>
          <button type="button" onClick={() => setActionMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}
      {actionError && (
        <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs flex justify-between">
          <span>{actionError}</span>
          <button type="button" onClick={() => setActionError(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={totalHubs}
        searchPlaceholder="Search hub name, code, company, or city..."
        onClearExtra={() => setHubTypeFilter('')}
        extraFilters={
          <select
            aria-label="Filter by hub type"
            value={hubTypeFilter}
            onChange={(e) => {
              setHubTypeFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
          >
            <option value="">All Hub Types</option>
            <option value="CENTRAL_HUB">Central Hub</option>
            <option value="REGIONAL_HUB">Regional Hub</option>
            <option value="DISTRICT_HUB">District Hub</option>
            <option value="SORTING_CENTER">Sorting Center</option>
            <option value="LOCAL_DISTRIBUTION_CENTER">Local Distribution Center</option>
          </select>
        }
      />

      {loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 h-72 rounded-xl border border-slate-200 lf-skeleton" />
          <div className="lg:col-span-7 h-72 rounded-xl border border-slate-200 lf-skeleton" />
        </div>
      ) : hubs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center space-y-3">
          <Warehouse className="w-8 h-8 text-slate-400 mx-auto" />
          <h2 className="text-base font-semibold text-slate-900">Direct Branch Topology (No Regional Hubs)</h2>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            This company operates {branches.length} local branch(es) directly without intermediate sorting hubs.
            {isOrgAdmin ? ' Add a regional or sorting hub anytime to enable hub-and-spoke linehaul transfers.' : ''}
          </p>
          {isOrgAdmin && (
            <button
              type="button"
              onClick={openAddHubModal}
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-xs cursor-pointer"
            >
              <Plus className="w-4 h-4" /> Add Hub
            </button>
          )}
        </div>
      ) : viewMode === 'map' ? (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <TamilNaduMap
            boundaryGeoJson={boundaryGeoJson}
            stops={validFacilityStops}
            heightClass="h-[520px]"
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Hub Directory */}
          <div className="lg:col-span-5 space-y-3">
            {hubs.map((hub) => {
              const isSelected = selectedHub?.id === hub.id;
              return (
                <button
                  key={hub.id}
                  type="button"
                  onClick={() => setSelectedHub(hub)}
                  className={`w-full text-left rounded-xl border p-4 transition-all duration-150 cursor-pointer ${
                    isSelected
                      ? 'bg-blue-50/60 border-blue-400 ring-2 ring-blue-100'
                      : 'bg-white border-slate-200 hover:border-slate-300'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-sm text-slate-900">{hub.branch_name}</span>
                        {hub.is_demo && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                            DEMO HUB
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-mono text-slate-500 mt-0.5">
                        {hub.branch_code} · {(hub.hub_type || 'REGIONAL_HUB').replace(/_/g, ' ')}
                        {hub.company_name ? ` · ${hub.company_name}` : ''}
                      </p>
                    </div>
                    <StatusBadge status={hub.operating_status} size="sm" />
                  </div>

                  <div className="grid grid-cols-4 gap-2 mt-3 pt-3 border-t border-slate-200/70 text-[11px]">
                    <div>
                      <span className="text-slate-500 block">Branches</span>
                      <span className="font-semibold text-slate-900">{hub.connected_branches_count ?? 0}</span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Staff</span>
                      <span className="font-semibold text-slate-900">{hub.employee_count ?? 0}</span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Fleet</span>
                      <span className="font-semibold text-slate-900">{hub.vehicle_count ?? 0}</span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Shipments</span>
                      <span className="font-semibold text-[#1558C9]">
                        {(hub.incoming_shipments_count ?? 0) + (hub.outgoing_shipments_count ?? 0) || (hub.active_shipment_count ?? 0)}
                      </span>
                    </div>
                  </div>
                </button>
              );
            })}
            <PaginationBar
              page={page}
              pageSize={pageSize}
              total={totalHubs}
              onPageChange={setPage}
              onPageSizeChange={(n) => {
                setPageSize(n);
                setPage(1);
              }}
            />
          </div>

          {/* Hub & Connected Spoke Visualization (§19) */}
          <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 space-y-5 lf-panel-enter">
            {selectedHub && hubDetails ? (
              <>
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">{selectedHub.branch_name}</h2>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {selectedHub.address}, {selectedHub.city} ({selectedHub.pincode})
                      {selectedHub.handling_capacity_kg ? ` · Capacity ${selectedHub.handling_capacity_kg} kg` : ''}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {isOrgAdmin && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            setEditingHub({
                              id: selectedHub.id,
                              branch_name: selectedHub.branch_name || '',
                              hub_type: selectedHub.hub_type || 'REGIONAL_HUB',
                              handling_capacity_kg: String(selectedHub.handling_capacity_kg || 5000),
                              address: selectedHub.address || '',
                              city: selectedHub.city || '',
                              district: selectedHub.district || '',
                              pincode: selectedHub.pincode || '',
                              contact_email: selectedHub.contact_email || '',
                              contact_phone: selectedHub.contact_phone || '',
                            })
                          }
                          className="px-2.5 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Edit3 className="w-3.5 h-3.5 text-[#1558C9]" />
                          Edit Hub
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeactivateHubTarget(selectedHub)}
                          className="px-2.5 py-1.5 rounded-lg border border-rose-200 hover:bg-rose-50 text-rose-700 text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          Deactivate
                        </button>
                      </>
                    )}
                    <Link
                      to="/route-planner"
                      className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium"
                    >
                      Plan Hub Route
                    </Link>
                  </div>
                </div>

                {/* Connected Local Branches + Active Transfers Flow (§19) */}
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
                    Connected Local Branches ({hubDetails.connected_branches.length})
                  </h3>

                  {hubDetails.connected_branches.length === 0 ? (
                    <p className="text-xs text-slate-500 py-4 bg-slate-50 rounded-lg text-center border border-slate-200">
                      No local branches currently attached to this hub.
                    </p>
                  ) : (
                    <div className="space-y-2.5">
                      {hubDetails.connected_branches.map((br) => {
                        const activeTransfer = hubDetails.active_transfers.find(
                          (t) =>
                            (t.origin_branch_id === br.id || t.dest_branch_id === br.id) &&
                            ['SEALED', 'IN_TRANSIT', 'ARRIVED'].includes(t.status),
                        );

                        return (
                          <div
                            key={br.id}
                            className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-lg border border-slate-200 bg-slate-50/70"
                          >
                            <div className="flex items-center gap-3 min-w-0">
                              <Building2 className="w-4 h-4 text-blue-600 shrink-0" />
                              <div className="min-w-0">
                                <p className="text-xs font-semibold text-slate-900 truncate">{br.branch_name}</p>
                                <p className="text-[11px] font-mono text-slate-500">
                                  {br.branch_code} · {br.city} · {br.employee_count ?? 0} staff · {br.vehicle_count ?? 0} vehicles
                                </p>
                              </div>
                            </div>

                            <div className="flex items-center gap-3 shrink-0">
                              {activeTransfer ? (
                                <div className="flex items-center gap-1.5 text-[11px] font-mono text-blue-700 bg-blue-50 border border-blue-200 px-2.5 py-1 rounded-full">
                                  <svg className="w-8 h-3" viewBox="0 0 36 10" aria-hidden="true">
                                    <path
                                      d="M2 5 H34"
                                      stroke="#2563eb"
                                      strokeWidth="2"
                                      strokeLinecap="round"
                                      className="lf-transfer-flow"
                                    />
                                  </svg>
                                  <span>{activeTransfer.manifest_number}</span>
                                </div>
                              ) : (
                                <span className="text-[11px] text-slate-400">Standby Link</span>
                              )}
                              <Link
                                to="/branches"
                                className="text-xs font-medium text-blue-600 hover:underline"
                              >
                                Inspect
                              </Link>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Assigned Vehicles & Active Transfers Summary */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-slate-200">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                      Stationed Fleet ({hubDetails.vehicles.length})
                    </h3>
                    {hubDetails.vehicles.length === 0 ? (
                      <p className="text-xs text-slate-400">No fleet stationed at hub.</p>
                    ) : (
                      <ul className="space-y-1.5 text-xs">
                        {hubDetails.vehicles.slice(0, 5).map((v) => (
                          <li key={v.id} className="flex items-center justify-between p-2 rounded bg-slate-50 border border-slate-200">
                            <span className="font-mono font-medium text-slate-800 inline-flex items-center gap-1.5">
                              <Truck className="w-3.5 h-3.5 text-slate-500" /> {v.vehicle_number}
                            </span>
                            <span className="text-[11px] text-slate-600">{v.status}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                      Linehaul Manifests ({hubDetails.active_transfers.length})
                    </h3>
                    {hubDetails.active_transfers.length === 0 ? (
                      <p className="text-xs text-slate-400">No linehaul transfers recorded.</p>
                    ) : (
                      <ul className="space-y-1.5 text-xs">
                        {hubDetails.active_transfers.slice(0, 5).map((t) => (
                          <li key={t.id} className="flex items-center justify-between p-2 rounded bg-slate-50 border border-slate-200">
                            <span className="font-mono font-medium text-slate-800">{t.manifest_number}</span>
                            <span className="text-[11px] font-medium text-blue-700">{t.status}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <p className="text-xs text-slate-500">Select a hub to inspect its connected branches and transfers.</p>
            )}
          </div>
        </div>
      )}

      {/* Standalone / Hub-Optional Direct Branches (§20) */}
      {viewMode === 'network' &&
        hubs.length > 0 &&
        branches.some((b) => !b.parent_hub_id) && (
          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Standalone / Direct Branches (No Intermediate Hub)
              </h3>
              <span className="text-xs text-slate-500">
                {branches.filter((b) => !b.parent_hub_id).length} direct branch(es)
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {branches
                .filter((b) => !b.parent_hub_id)
                .map((b) => (
                  <div
                    key={b.id}
                    className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-900 truncate">{b.branch_name}</p>
                      <p className="text-[11px] font-mono text-slate-500">
                        {b.branch_code} · {b.city}
                      </p>
                    </div>
                    <Link to="/branches" className="text-[11px] font-medium text-blue-600 hover:underline shrink-0">
                      Details
                    </Link>
                  </div>
                ))}
            </div>
          </div>
        )}

      {/* Modal: Create Regional Hub */}
      <Modal isOpen={hubModalOpen} onClose={() => setHubModalOpen(false)} title="Create Regional Sorting Hub">
        <form onSubmit={handleCreateHub} className="space-y-3 text-xs">
          {formError && (
            <div role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
          )}
          {isSuperAdmin && companyOptions.length > 0 && (
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Parent Organization *</label>
              <select
                required
                aria-label="Parent Organization"
                value={hubForm.organization_id}
                onChange={(e) => setHubForm({ ...hubForm, organization_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white"
              >
                {companyOptions.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </select>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Hub Code *</label>
              <input
                type="text"
                required
                minLength={2}
                maxLength={50}
                placeholder="e.g. TNHUB-CHN-02"
                value={hubForm.branch_code}
                onChange={(e) => setHubForm({ ...hubForm, branch_code: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono uppercase"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Hub Type *</label>
              <select
                value={hubForm.hub_type}
                onChange={(e) => setHubForm({ ...hubForm, hub_type: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="CENTRAL_HUB">Central Distribution Hub</option>
                <option value="REGIONAL_HUB">Regional Hub</option>
                <option value="DISTRICT_HUB">District Hub</option>
                <option value="SORTING_CENTER">Sorting Center</option>
                <option value="LOCAL_DISTRIBUTION_CENTER">Local Distribution Center</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Hub Name *</label>
            <input
              type="text"
              required
              minLength={2}
              maxLength={255}
              placeholder="e.g. Sriperumbudur Regional Hub"
              value={hubForm.branch_name}
              onChange={(e) => setHubForm({ ...hubForm, branch_name: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">City *</label>
              <input
                type="text"
                required
                minLength={2}
                value={hubForm.city}
                onChange={(e) => setHubForm({ ...hubForm, city: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">District</label>
              <input
                type="text"
                value={hubForm.district}
                onChange={(e) => setHubForm({ ...hubForm, district: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">PIN Code *</label>
              <input
                type="text"
                required
                minLength={3}
                value={hubForm.pincode}
                onChange={(e) => setHubForm({ ...hubForm, pincode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Capacity (kg)</label>
              <input
                type="number"
                min={1}
                value={hubForm.handling_capacity_kg}
                onChange={(e) => setHubForm({ ...hubForm, handling_capacity_kg: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Address *</label>
            <input
              type="text"
              required
              minLength={5}
              placeholder="SIPCOT Industrial Park, GST Road (min 5 chars)"
              value={hubForm.address}
              onChange={(e) => setHubForm({ ...hubForm, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Email *</label>
              <input
                type="email"
                required
                value={hubForm.contact_email}
                onChange={(e) => setHubForm({ ...hubForm, contact_email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Phone *</label>
              <input
                type="text"
                required
                minLength={5}
                value={hubForm.contact_phone}
                onChange={(e) => setHubForm({ ...hubForm, contact_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Latitude (Tamil Nadu)</label>
              <input
                type="number"
                step="0.0001"
                value={hubForm.latitude}
                onChange={(e) => setHubForm({ ...hubForm, latitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Longitude (Tamil Nadu)</label>
              <input
                type="number"
                step="0.0001"
                value={hubForm.longitude}
                onChange={(e) => setHubForm({ ...hubForm, longitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
          </div>

          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setHubModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold"
            >
              Create Hub
            </button>
          </div>
        </form>
      </Modal>

      {/* Modal: Connect Local Branch to Hub with Road-Matrix Suggestion */}
      <Modal isOpen={assignModalOpen} onClose={() => setAssignModalOpen(false)} title="Connect Branch to Regional Hub">
        <form onSubmit={handleAssignSubmit} className="space-y-3 text-xs">
          {formError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
          )}

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Local Branch *</label>
            <select
              required
              value={targetBranchId}
              onChange={(e) => {
                setTargetBranchId(e.target.value);
                setSuggestions([]);
                if (e.target.value) handleFetchSuggestions(Number(e.target.value));
              }}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            >
              <option value="">Select branch...</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.branch_name} ({b.city})
                </option>
              ))}
            </select>
          </div>

          {loadingSuggest && (
            <p className="text-[11px] text-blue-600 inline-flex items-center gap-1">
              <Sparkles className="w-3.5 h-3.5" /> Evaluating road distance &amp; hub capacity...
            </p>
          )}

          {suggestions.length > 0 && (
            <div className="p-3 rounded-lg bg-blue-50/70 border border-blue-200 space-y-1.5">
              <p className="text-[11px] font-semibold text-blue-900">Recommended Hubs (Road + Capacity)</p>
              {suggestions.slice(0, 2).map((s) => (
                <button
                  key={s.hub_id}
                  type="button"
                  onClick={() => setTargetHubId(String(s.hub_id))}
                  className="w-full text-left p-2 rounded bg-white border border-blue-200 hover:border-blue-400 text-[11px] cursor-pointer"
                >
                  <span className="font-semibold text-slate-900">{s.hub_name}</span>
                  <span className="block text-slate-500">{s.reason}</span>
                </button>
              ))}
            </div>
          )}

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Target Regional Hub</label>
            <select
              value={targetHubId}
              onChange={(e) => setTargetHubId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            >
              <option value="">Detach from Regional Hub (Direct Operations)</option>
              {hubs.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.branch_name} ({h.city})
                </option>
              ))}
            </select>
          </div>

          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAssignModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold"
            >
              Save Connection
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(editingHub)} onClose={() => setEditingHub(null)} title="Edit Regional Hub">
        {editingHub && (
          <form onSubmit={handleSaveEditHub} className="space-y-3 text-xs">
            {formError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Hub Name *</label>
                <input
                  type="text"
                  required
                  value={editingHub.branch_name}
                  onChange={(e) => setEditingHub({ ...editingHub, branch_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Capacity (kg)</label>
                <input
                  type="number"
                  min="100"
                  value={editingHub.handling_capacity_kg}
                  onChange={(e) => setEditingHub({ ...editingHub, handling_capacity_kg: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
                />
              </div>
            </div>
            <input
              type="text"
              required
              placeholder="Address"
              value={editingHub.address}
              onChange={(e) => setEditingHub({ ...editingHub, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
            <div className="grid grid-cols-3 gap-2">
              <input
                type="text"
                required
                placeholder="City"
                value={editingHub.city}
                onChange={(e) => setEditingHub({ ...editingHub, city: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
              <input
                type="text"
                placeholder="District"
                value={editingHub.district}
                onChange={(e) => setEditingHub({ ...editingHub, district: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
              <input
                type="text"
                required
                placeholder="PIN"
                value={editingHub.pincode}
                onChange={(e) => setEditingHub({ ...editingHub, pincode: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setEditingHub(null)} className="px-4 py-2 rounded-lg border border-slate-200">
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold">
                Save Changes
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal isOpen={Boolean(deactivateHubTarget)} onClose={() => setDeactivateHubTarget(null)} title="Confirm Hub Deactivation">
        <div className="space-y-3 text-xs text-slate-700">
          <p>
            Deactivate <strong>{deactivateHubTarget?.branch_name}</strong> ({deactivateHubTarget?.branch_code})?
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Hubs with active linehaul manifests, shipments, or connected branches cannot be deactivated until unresolved responsibilities are transferred.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeactivateHubTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="button" onClick={handleConfirmDeactivateHub} className="px-4 py-2 rounded-lg bg-rose-600 text-white font-semibold">
              Confirm Deactivate
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
