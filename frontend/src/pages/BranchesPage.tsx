import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Building2,
  Edit3,
  GitBranch,
  Mail,
  MapPin,
  Package,
  Phone,
  Plus,
  Power,
  Trash2,
  Truck,
  Users,
  Warehouse,
} from 'lucide-react';
import { branchApi, centralizedApi, organizationApi } from '../api';
import { formatApiError } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { BranchDetailResponse } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';

type BranchDetailTab = 'overview' | 'employees' | 'vehicles' | 'shipments' | 'hub';

export const BranchesPage: React.FC = () => {
  const { user } = useAuth();
  const { activeCompany } = useCompany();
  const [searchParams, setSearchParams] = useSearchParams();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';
  const canManage = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const [branches, setBranches] = useState<any[]>([]);
  const [modalHubs, setModalHubs] = useState<any[]>([]);
  const [companyOptions, setCompanyOptions] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
    hub_id: searchParams.get('hub_id') || '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingBranch, setEditingBranch] = useState<any | null>(null);
  const [deactivateTarget, setDeactivateTarget] = useState<any | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailData, setDetailData] = useState<BranchDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<BranchDetailTab>('overview');

  const [formData, setFormData] = useState({
    organization_id: '',
    branch_code: '',
    branch_name: '',
    parent_hub_id: '',
    address: '',
    pincode: '',
    city: '',
    district: '',
    state: 'Tamil Nadu',
    country: 'India',
    contact_email: '',
    contact_phone: '',
    latitude: '',
    longitude: '',
    operating_status: 'ACTIVE' as const,
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadBranches = useCallback(async (recentCreated?: any) => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (filters.district) nextParams.set('district', filters.district);
    if (filters.city) nextParams.set('city', filters.city);
    if (filters.hub_id) nextParams.set('hub_id', filters.hub_id);
    if (statusFilter) nextParams.set('status', statusFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const res = await centralizedApi.listBranches({
        company_id: filters.company_id ? Number(filters.company_id) : undefined,
        district: filters.district || undefined,
        city: filters.city || undefined,
        hub_id: filters.hub_id ? Number(filters.hub_id) : undefined,
        operating_status: statusFilter || undefined,
        search: debouncedSearch || undefined,
        page,
        page_size: pageSize,
      });
      let items = res.items || [];
      let totalCount = res.total || 0;
      if (recentCreated && !items.some((b: any) => b.id === recentCreated.id)) {
        const companyName =
          companyOptions.find((c) => Number(c.id) === Number(recentCreated.organization_id))?.name ||
          activeCompany?.name;
        items = [
          { ...recentCreated, company_name: recentCreated.company_name || companyName },
          ...items,
        ];
        totalCount = Math.max(totalCount, items.length);
      }
      setBranches(items);
      setTotal(totalCount);
    } catch {
      try {
        const data = await branchApi.list({ search: debouncedSearch || undefined });
        setBranches(data);
        setTotal(data.length);
      } catch (err) {
        console.error('Failed to load branches', err);
      }
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, filters.company_id, filters.district, filters.city, filters.hub_id, statusFilter, page, pageSize, setSearchParams, companyOptions, activeCompany?.name]);

  useEffect(() => {
    loadBranches();
  }, [loadBranches]);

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
            // ignore missing custom company id
          }
        }
        setCompanyOptions(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [isSuperAdmin, filters.company_id]);

  const targetModalOrgId = isModalOpen
    ? (formData.organization_id ? Number(formData.organization_id) : undefined)
    : editingBranch?.organization_id
      ? Number(editingBranch.organization_id)
      : undefined;

  useEffect(() => {
    if (!isModalOpen && !editingBranch) return;
    let cancelled = false;
    const fetchModalHubs = async () => {
      try {
        if (isSuperAdmin) {
          const res = await centralizedApi.listHubs({
            company_id: targetModalOrgId,
            page: 1,
            page_size: 100,
          });
          if (!cancelled) setModalHubs(res.items || []);
        } else {
          const rows = await branchApi.listHubs();
          if (!cancelled) setModalHubs(rows || []);
        }
      } catch {
        try {
          const fallback = await branchApi.listHubs();
          if (!cancelled) setModalHubs(fallback || []);
        } catch {
          if (!cancelled) setModalHubs([]);
        }
      }
    };
    fetchModalHubs();
    return () => {
      cancelled = true;
    };
  }, [isModalOpen, editingBranch, isSuperAdmin, targetModalOrgId]);

  const openAddBranchModal = () => {
    const defaultOrgId =
      filters.company_id ||
      (activeCompany?.id ? String(activeCompany.id) : '') ||
      (companyOptions[0]?.id ? String(companyOptions[0].id) : '1');
    setFormError(null);
    setActionError(null);
    setFormData({
      organization_id: isSuperAdmin ? defaultOrgId : '',
      branch_code: '',
      branch_name: '',
      parent_hub_id: '',
      address: '',
      pincode: '',
      city: '',
      district: '',
      state: 'Tamil Nadu',
      country: 'India',
      contact_email: '',
      contact_phone: '',
      latitude: '',
      longitude: '',
      operating_status: 'ACTIVE',
    });
    setIsModalOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setActionError(null);
    const parsedLat = formData.latitude.trim() ? Number(formData.latitude) : undefined;
    const parsedLng = formData.longitude.trim() ? Number(formData.longitude) : undefined;
    if (parsedLat !== undefined && !Number.isFinite(parsedLat)) {
      setFormError('Latitude must be a valid number.');
      return;
    }
    if (parsedLng !== undefined && !Number.isFinite(parsedLng)) {
      setFormError('Longitude must be a valid number.');
      return;
    }

    try {
      const targetOrg = isSuperAdmin && formData.organization_id ? Number(formData.organization_id) : undefined;
      const created = await branchApi.create({
        ...(targetOrg ? { organization_id: targetOrg } : {}),
        branch_code: formData.branch_code.trim().toUpperCase(),
        branch_name: formData.branch_name.trim(),
        is_hub: false,
        parent_hub_id: formData.parent_hub_id ? Number(formData.parent_hub_id) : undefined,
        address: formData.address.trim(),
        pincode: formData.pincode.trim(),
        city: formData.city.trim(),
        district: formData.district.trim() || undefined,
        state: formData.state.trim() || 'Tamil Nadu',
        country: formData.country.trim() || 'India',
        contact_email: formData.contact_email.trim(),
        contact_phone: formData.contact_phone.trim(),
        latitude: parsedLat,
        longitude: parsedLng,
        operating_status: formData.operating_status,
      } as any);
      setIsModalOpen(false);
      setActionMsg(`Created branch ${created.branch_name} (${created.branch_code}).`);
      setFormData({
        organization_id: isSuperAdmin ? (filters.company_id || String(created.organization_id || '1')) : '',
        branch_code: '',
        branch_name: '',
        parent_hub_id: '',
        address: '',
        pincode: '',
        city: '',
        district: '',
        state: 'Tamil Nadu',
        country: 'India',
        contact_email: '',
        contact_phone: '',
        latitude: '',
        longitude: '',
        operating_status: 'ACTIVE',
      });
      if (isSuperAdmin && filters.company_id && Number(filters.company_id) !== created.organization_id) {
        setFilters((prev) => ({
          ...prev,
          company_id: String(created.organization_id),
          district: '',
          city: '',
          hub_id: '',
        }));
        setPage(1);
      } else {
        loadBranches(created);
      }
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to create branch. Ensure unique code & valid Tamil Nadu coordinates.'));
    }
  };

  const handleConfirmDeactivate = async () => {
    if (!deactivateTarget) return;
    setActionError(null);
    try {
      await branchApi.delete(deactivateTarget.id);
      setActionMsg(`Deactivated branch ${deactivateTarget.branch_name}.`);
      setDeactivateTarget(null);
      loadBranches();
    } catch (err: any) {
      setActionError(formatApiError(err, 'Cannot deactivate branch while active shipments or routes exist.'));
      setDeactivateTarget(null);
    }
  };

  const handleActivateBranch = async (branch: any) => {
    setActionError(null);
    try {
      await branchApi.activate(branch.id);
      setActionMsg(`Reactivated branch ${branch.branch_name}.`);
      loadBranches();
    } catch (err: any) {
      setActionError(formatApiError(err, 'Failed to reactivate branch.'));
    }
  };

  const openEditBranch = (branch: any) => {
    setFormError(null);
    setEditingBranch({
      id: branch.id,
      organization_id: branch.organization_id,
      branch_name: branch.branch_name || '',
      parent_hub_id: branch.parent_hub_id ? String(branch.parent_hub_id) : '',
      address: branch.address || '',
      city: branch.city || '',
      district: branch.district || '',
      pincode: branch.pincode || '',
      contact_email: branch.contact_email || '',
      contact_phone: branch.contact_phone || '',
      operating_status: branch.operating_status || 'ACTIVE',
      latitude: branch.latitude != null ? String(branch.latitude) : '',
      longitude: branch.longitude != null ? String(branch.longitude) : '',
    });
  };

  const handleSaveEditBranch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingBranch) return;
    setFormError(null);
    try {
      const updatePayload = {
        branch_name: editingBranch.branch_name,
        parent_hub_id: editingBranch.parent_hub_id ? Number(editingBranch.parent_hub_id) : null,
        address: editingBranch.address,
        city: editingBranch.city,
        district: editingBranch.district || undefined,
        pincode: editingBranch.pincode,
        contact_email: editingBranch.contact_email,
        contact_phone: editingBranch.contact_phone,
        operating_status: editingBranch.operating_status,
        latitude: editingBranch.latitude ? Number(editingBranch.latitude) : undefined,
        longitude: editingBranch.longitude ? Number(editingBranch.longitude) : undefined,
      } as any;
      if (canManage) {
        await branchApi.update(editingBranch.id, updatePayload);
      } else {
        await branchApi.updateOperations(editingBranch.id, {
          address: updatePayload.address,
          contact_email: updatePayload.contact_email,
          contact_phone: updatePayload.contact_phone,
          operating_status: updatePayload.operating_status,
        });
      }
      setActionMsg(`Updated branch ${editingBranch.branch_name}.`);
      setEditingBranch(null);
      loadBranches();
    } catch (err: any) {
      setFormError(formatApiError(err, 'Failed to update branch details.'));
    }
  };

  const handleOpenDetails = async (branchId: number) => {
    setDetailOpen(true);
    setDetailLoading(true);
    setActiveTab('overview');
    setDetailData(null);
    try {
      const det = await branchApi.getDetails(branchId);
      setDetailData(det);
    } catch {
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-5 lf-panel-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Branches</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            LogiFlows Global Limited · Centralized branches, parent companies, regional hub links, and facility metrics.
          </p>
        </div>

        {canManage && (
          <button
            type="button"
            onClick={openAddBranchModal}
            className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-semibold text-xs inline-flex items-center gap-1.5 shadow-xs self-start sm:self-auto cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Add Branch</span>
          </button>
        )}
      </div>

      {actionMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between">
          <span>{actionMsg}</span>
          <button type="button" onClick={() => setActionMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}
      {actionError && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs">
          {actionError}
        </div>
      )}

      {/* Cascading Centralized Filters */}
      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={total}
        showHub
        searchPlaceholder="Search branch name, code, company, city, or PIN..."
        onClearExtra={() => setStatusFilter('')}
        extraFilters={
          <select
            aria-label="Filter by branch status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="INACTIVE">Inactive</option>
            <option value="UNDER_MAINTENANCE">Maintenance</option>
          </select>
        }
      />

      {/* Centralized Paginated Branches Table */}
      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-14 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : branches.length === 0 ? (
        <EmptyState
          title="No Branches Registered"
          description="No branches match your active company, district, city, or hub filters."
          icon={GitBranch}
          action={
            canManage
              ? {
                  label: 'Add Branch',
                  onClick: openAddBranchModal,
                  icon: Plus,
                }
              : undefined
          }
        />
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Branch &amp; Code</TableHead>
                <TableHead>Parent Company</TableHead>
                <TableHead>District / City / PIN</TableHead>
                <TableHead>Hub &amp; Manager</TableHead>
                <TableHead>Resources</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {branches.map((branch) => (
                <TableRow key={branch.id}>
                  <TableCell>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-semibold text-slate-900 text-xs">{branch.branch_name}</span>
                      {branch.is_hub && (
                        <span className="px-1.5 py-0.5 rounded bg-blue-50 text-[#1558C9] border border-blue-200 text-[10px] font-semibold">
                          HUB
                        </span>
                      )}
                      {branch.is_demo && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                          DEMO
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] font-mono text-slate-500">{branch.branch_code}</div>
                  </TableCell>
                  <TableCell className="text-xs text-slate-700 max-w-[180px] truncate">
                    {branch.company_name || `Org #${branch.organization_id}`}
                  </TableCell>
                  <TableCell className="text-xs text-slate-600">
                    <div>{branch.district || branch.city}</div>
                    <div className="text-[11px] font-mono text-slate-500">
                      {branch.city} · PIN {branch.pincode}
                    </div>
                  </TableCell>
                  <TableCell className="text-xs text-slate-600">
                    <div>{branch.parent_hub_name || 'Direct Branch'}</div>
                    <div className="text-[11px] text-slate-500">{branch.manager_name || 'Unassigned'}</div>
                  </TableCell>
                  <TableCell className="text-[11px] font-mono text-slate-700">
                    {branch.employee_count ?? 0} staff · {branch.vehicle_count ?? 0} veh
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={branch.operating_status} size="sm" />
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleOpenDetails(branch.id)}
                        className="text-xs font-semibold text-[#1558C9] hover:underline cursor-pointer"
                      >
                        View Details
                      </button>
                      {(canManage || user?.role === 'BRANCH_MANAGER') && (
                        <button
                          type="button"
                          onClick={() => openEditBranch(branch)}
                          aria-label={`Edit ${branch.branch_name}`}
                          className="p-1.5 rounded-md text-slate-600 hover:text-[#1558C9] hover:bg-blue-50 transition-colors cursor-pointer"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                      )}
                      {canManage && branch.is_active && (
                        <button
                          type="button"
                          onClick={() => {
                            setActionError(null);
                            setDeactivateTarget(branch);
                          }}
                          aria-label={`Deactivate ${branch.branch_name}`}
                          className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                      {canManage && !branch.is_active && (
                        <button
                          type="button"
                          onClick={() => handleActivateBranch(branch)}
                          aria-label={`Activate ${branch.branch_name}`}
                          className="p-1.5 rounded-md text-emerald-600 hover:bg-emerald-50 transition-colors cursor-pointer"
                        >
                          <Power className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>

          <PaginationBar
            page={page}
            pageSize={pageSize}
            total={total}
            onPageChange={setPage}
            onPageSizeChange={(n) => {
              setPageSize(n);
              setPage(1);
            }}
          />
        </div>
      )}

      {/* 5-Tab Branch Details Drawer (§9) */}
      <DetailDrawer
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={detailData?.branch.branch_name || 'Branch Details'}
        subtitle={
          detailData
            ? `${detailData.branch.branch_code} · ${detailData.branch.city}, ${detailData.branch.state}`
            : ''
        }
        badge={
          detailData ? <StatusBadge status={detailData.branch.operating_status} size="sm" /> : undefined
        }
      >
        {detailLoading || !detailData ? (
          <div className="space-y-3">
            <div className="h-10 rounded-lg lf-skeleton" />
            <div className="h-32 rounded-lg lf-skeleton" />
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap gap-1 border-b border-slate-200 pb-2">
              {(
                [
                  { id: 'overview', label: 'Overview', icon: Building2 },
                  { id: 'employees', label: `Employees (${detailData.employees.length})`, icon: Users },
                  { id: 'vehicles', label: `Vehicles (${detailData.vehicles.length})`, icon: Truck },
                  { id: 'shipments', label: `Shipments (${detailData.shipments.length})`, icon: Package },
                  { id: 'hub', label: 'Connected Hub', icon: Warehouse },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
                    className={`px-2.5 py-1.5 rounded-lg text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer transition-colors ${
                      active ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    <Icon className="w-3 h-3" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </div>

            {activeTab === 'overview' && (
              <div className="space-y-3">
                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
                  <p className="font-semibold text-slate-900">Address &amp; Verification</p>
                  <p className="text-slate-600">{detailData.branch.address}</p>
                  <p className="text-slate-600">
                    {detailData.branch.city}, {detailData.branch.state} - {detailData.branch.pincode}
                  </p>
                  <p className="font-mono text-[11px] text-slate-500">
                    Coords:{' '}
                    {detailData.branch.latitude != null
                      ? `${detailData.branch.latitude}, ${detailData.branch.longitude}`
                      : 'Not set'}{' '}
                    · {detailData.branch.verification_status || 'VERIFIED'}
                    {detailData.branch.is_demo ? ' (Demonstration Facility)' : ''}
                  </p>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                  <p className="font-semibold text-slate-900">Contact</p>
                  <p className="text-slate-600 inline-flex items-center gap-1.5">
                    <Mail className="w-3.5 h-3.5" /> {detailData.branch.contact_email}
                  </p>
                  <p className="text-slate-600 inline-flex items-center gap-1.5 block">
                    <Phone className="w-3.5 h-3.5" /> {detailData.branch.contact_phone}
                  </p>
                </div>
              </div>
            )}

            {activeTab === 'employees' && (
              <div className="space-y-2">
                {detailData.employees.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No staff assigned to this branch.</p>
                ) : (
                  detailData.employees.map((e) => (
                    <div key={e.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-semibold text-slate-900">{e.full_name}</p>
                        <p className="text-slate-500">{e.designation} · {e.employee_code || e.role}</p>
                      </div>
                      <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] self-center">
                        {e.availability_status}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'vehicles' && (
              <div className="space-y-2">
                {detailData.vehicles.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No vehicles stationed here.</p>
                ) : (
                  detailData.vehicles.map((v) => (
                    <div key={v.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-mono font-semibold text-slate-900">{v.vehicle_number}</p>
                        <p className="text-slate-500">{v.vehicle_type} · {v.max_weight_kg} kg</p>
                      </div>
                      <StatusBadge status={v.status} size="sm" />
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'shipments' && (
              <div className="space-y-2">
                {detailData.shipments.length === 0 ? (
                  <p className="text-slate-500 py-4 text-center">No active or recent shipments at branch.</p>
                ) : (
                  detailData.shipments.map((s) => (
                    <div key={s.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 flex justify-between">
                      <div>
                        <p className="font-mono font-semibold text-blue-600">{s.tracking_number}</p>
                        <p className="text-slate-500">
                          {s.direction} · {s.receiver_city} · {s.weight_kg} kg
                        </p>
                      </div>
                      <StatusBadge status={s.delivery_status} size="sm" />
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === 'hub' && (
              <div>
                {detailData.connected_hub ? (
                  <div className="p-4 rounded-xl bg-blue-50/70 border border-blue-200 space-y-1.5">
                    <p className="font-semibold text-slate-900">{detailData.connected_hub.branch_name}</p>
                    <p className="font-mono text-slate-600">
                      {detailData.connected_hub.branch_code} · {detailData.connected_hub.city}
                    </p>
                    <p className="text-slate-600">
                      Capacity: {detailData.connected_hub.handling_capacity_kg || 5000} kg
                    </p>
                  </div>
                ) : (
                  <p className="text-slate-500 py-4 text-center">
                    Direct branch operations (not linked to an intermediate regional hub).
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </DetailDrawer>

      {/* Add Branch Modal */}
      <Modal isOpen={isModalOpen} onClose={() => setIsModalOpen(false)} title="Add Operational Branch">
        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          {formError && (
            <div role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
          )}
          {isSuperAdmin && companyOptions.length > 0 && (
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Parent Organization *</label>
              <select
                required
                aria-label="Parent Organization"
                value={formData.organization_id}
                onChange={(e) =>
                  setFormData({
                    ...formData,
                    organization_id: e.target.value,
                    parent_hub_id: '',
                  })
                }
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
              <label className="block text-slate-600 font-semibold mb-1">Branch Code *</label>
              <input
                type="text"
                required
                minLength={2}
                maxLength={50}
                placeholder="e.g. TNBR-CHN-05"
                value={formData.branch_code}
                onChange={(e) => setFormData({ ...formData, branch_code: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono uppercase"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Branch Name *</label>
              <input
                type="text"
                required
                minLength={2}
                maxLength={255}
                placeholder="e.g. Velachery Local Depot"
                value={formData.branch_name}
                onChange={(e) => setFormData({ ...formData, branch_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          {modalHubs.length > 0 && (
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Assigned Regional Hub</label>
              <select
                aria-label="Assigned Regional Hub"
                value={formData.parent_hub_id}
                onChange={(e) => setFormData({ ...formData, parent_hub_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">None (Direct Dispatch Branch)</option>
                {modalHubs.map((h) => (
                  <option key={h.id} value={String(h.id)}>
                    {h.branch_name} ({h.city})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="block text-slate-600 font-semibold mb-1">Address *</label>
            <input
              type="text"
              required
              minLength={5}
              placeholder="Street address, area or industrial estate (min 5 chars)"
              value={formData.address}
              onChange={(e) => setFormData({ ...formData, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300"
            />
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">City *</label>
              <input
                type="text"
                required
                minLength={2}
                value={formData.city}
                onChange={(e) => setFormData({ ...formData, city: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">District</label>
              <input
                type="text"
                value={formData.district}
                onChange={(e) => setFormData({ ...formData, district: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">PIN Code *</label>
              <input
                type="text"
                required
                minLength={3}
                value={formData.pincode}
                onChange={(e) => setFormData({ ...formData, pincode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Contact Email *</label>
              <input
                type="email"
                required
                value={formData.contact_email}
                onChange={(e) => setFormData({ ...formData, contact_email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Contact Phone *</label>
              <input
                type="text"
                required
                minLength={5}
                value={formData.contact_phone}
                onChange={(e) => setFormData({ ...formData, contact_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Latitude (TN)</label>
              <input
                type="number"
                step="0.0001"
                placeholder="13.0068"
                value={formData.latitude}
                onChange={(e) => setFormData({ ...formData, latitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Longitude (TN)</label>
              <input
                type="number"
                step="0.0001"
                placeholder="80.2206"
                value={formData.longitude}
                onChange={(e) => setFormData({ ...formData, longitude: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
          </div>

          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold"
            >
              Save Branch
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(editingBranch)} onClose={() => setEditingBranch(null)} title="Edit Branch Facility">
        {editingBranch && (
          <form onSubmit={handleSaveEditBranch} className="space-y-3 text-xs">
            {formError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
            )}
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Branch Name *</label>
              <input
                type="text"
                required
                value={editingBranch.branch_name}
                onChange={(e) => setEditingBranch({ ...editingBranch, branch_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Address *</label>
              <input
                type="text"
                required
                value={editingBranch.address}
                onChange={(e) => setEditingBranch({ ...editingBranch, address: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <input
                type="text"
                required
                placeholder="City"
                value={editingBranch.city}
                onChange={(e) => setEditingBranch({ ...editingBranch, city: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
              <input
                type="text"
                placeholder="District"
                value={editingBranch.district}
                onChange={(e) => setEditingBranch({ ...editingBranch, district: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
              <input
                type="text"
                required
                placeholder="PIN"
                value={editingBranch.pincode}
                onChange={(e) => setEditingBranch({ ...editingBranch, pincode: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300 font-mono"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="email"
                required
                placeholder="Official Email"
                value={editingBranch.contact_email}
                onChange={(e) => setEditingBranch({ ...editingBranch, contact_email: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
              <input
                type="text"
                required
                placeholder="Contact Phone"
                value={editingBranch.contact_phone}
                onChange={(e) => setEditingBranch({ ...editingBranch, contact_phone: e.target.value })}
                className="px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setEditingBranch(null)} className="px-4 py-2 rounded-lg border border-slate-200">
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold">
                Save Changes
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal isOpen={Boolean(deactivateTarget)} onClose={() => setDeactivateTarget(null)} title="Confirm Branch Deactivation">
        <div className="space-y-3 text-xs text-slate-700">
          <p>
            Are you sure you want to deactivate <strong>{deactivateTarget?.branch_name}</strong> ({deactivateTarget?.branch_code})?
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Branches with active shipments, open assignments, linehaul manifests, or active routes cannot be deactivated until resolved. Historical records are preserved.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeactivateTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="button" onClick={handleConfirmDeactivate} className="px-4 py-2 rounded-lg bg-rose-600 text-white font-semibold">
              Confirm Deactivate
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
