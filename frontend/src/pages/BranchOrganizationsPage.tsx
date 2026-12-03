import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Building2,
  Edit3,
  Landmark,
  Plus,
  Power,
  Search,
  Trash2,
} from 'lucide-react';
import { centralizedApi, organizationApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';

export const BranchOrganizationsPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';
  const canEdit = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const [orgs, setOrgs] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [debouncedSearch, setDebouncedSearch] = useState(search);
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '');
  const [loading, setLoading] = useState(true);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [editOrg, setEditOrg] = useState<any | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<any | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [formState, setFormState] = useState({
    name: '',
    code: '',
    company_cin: '',
    contact_email: '',
    contact_phone: '',
    address: '',
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [search]);

  const loadOrganizations = useCallback(async () => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (statusFilter) nextParams.set('status', statusFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const res = await centralizedApi.listOrganizations({
        search: debouncedSearch || undefined,
        is_active: statusFilter === '' ? undefined : statusFilter === 'ACTIVE',
        page,
        page_size: pageSize,
      });
      setOrgs(res.items || []);
      setTotal(res.total || 0);
    } catch {
      try {
        const list = await organizationApi.list();
        setOrgs(list);
        setTotal(list.length);
      } catch (err: any) {
        setErrorMsg(err?.response?.data?.detail || 'Failed to load organizations.');
      }
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, statusFilter, page, pageSize, setSearchParams]);

  useEffect(() => {
    loadOrganizations();
  }, [loadOrganizations]);

  const openCreateModal = () => {
    setFormState({ name: '', code: '', company_cin: '', contact_email: '', contact_phone: '', address: '' });
    setErrorMsg(null);
    setCreateOpen(true);
  };

  const openEditModal = (org: any) => {
    setEditOrg(org);
    setFormState({
      name: org.name || '',
      code: org.code || '',
      company_cin: org.company_cin || '',
      contact_email: org.contact_email || '',
      contact_phone: org.contact_phone || '',
      address: org.address || '',
    });
    setErrorMsg(null);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const created = await organizationApi.create({
        name: formState.name,
        code: formState.code,
        company_cin: formState.company_cin || undefined,
        contact_email: formState.contact_email,
        contact_phone: formState.contact_phone || undefined,
        address: formState.address || undefined,
      });
      setBannerMsg(`Created organization ${created.name} (${created.code}).`);
      setCreateOpen(false);
      loadOrganizations();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to create organization.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editOrg) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await organizationApi.update(editOrg.id, {
        name: formState.name,
        company_cin: formState.company_cin || undefined,
        contact_email: formState.contact_email,
        contact_phone: formState.contact_phone || undefined,
        address: formState.address || undefined,
      });
      setBannerMsg(`Updated organization ${updated.name}.`);
      setEditOrg(null);
      loadOrganizations();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update organization.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (org: any) => {
    setErrorMsg(null);
    try {
      await organizationApi.setStatus(org.id, !org.is_active);
      setBannerMsg(`${org.name} ${org.is_active ? 'suspended' : 'activated'}.`);
      loadOrganizations();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to change organization status.');
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await organizationApi.delete(deleteTarget.id);
      setBannerMsg(res.message || `Deleted organization ${deleteTarget.name}.`);
      setDeleteTarget(null);
      loadOrganizations();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Cannot delete organization with active dependencies.');
      setDeleteTarget(null);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 flex items-center gap-2">
            <Landmark className="w-5 h-5 text-[#1558C9]" />
            Branch Organizations
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            LogiFlows Global Limited · {total.toLocaleString('en-IN')} authorized operating organizations with hierarchy links.
          </p>
        </div>
        {isSuperAdmin && (
          <button
            type="button"
            onClick={openCreateModal}
            className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer self-start sm:self-auto"
          >
            <Plus className="w-4 h-4" />
            Add Organization
          </button>
        )}
      </div>

      {bannerMsg && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between items-center">
          <span>{bannerMsg}</span>
          <button type="button" onClick={() => setBannerMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}

      {errorMsg && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs">
          {errorMsg}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search organization name, code, CIN, or contact email..."
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-200 text-xs"
          />
        </div>
        <select
          aria-label="Filter organizations by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="px-3 py-2 rounded-lg border border-slate-200 bg-slate-50 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="ACTIVE">Active Only</option>
          <option value="SUSPENDED">Suspended Only</option>
        </select>
      </div>

      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-14 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : orgs.length === 0 ? (
        <EmptyState
          icon={Building2}
          title="No Organizations Found"
          description="Try clearing search filters or add a new operating organization."
        />
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Organization &amp; Code</TableHead>
                <TableHead>CIN / Contact</TableHead>
                <TableHead>Managed Footprint</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {orgs.map((org) => (
                <TableRow key={org.id}>
                  <TableCell>
                    <div className="font-semibold text-slate-900 text-xs flex items-center gap-1.5">
                      <span>{org.name}</span>
                      {org.is_demo && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9px] font-mono">
                          DEMO
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500">{org.code}</div>
                  </TableCell>
                  <TableCell className="text-xs text-slate-600">
                    <div className="font-mono text-[11px]">{org.company_cin || '—'}</div>
                    <div className="text-[11px] text-slate-500">{org.contact_email}</div>
                  </TableCell>
                  <TableCell className="text-xs">
                    <div className="flex flex-wrap gap-2">
                      <Link to={`/branches?company_id=${org.id}`} className="text-[#1558C9] hover:underline font-medium">
                        {org.branch_count ?? 0} Branches
                      </Link>
                      <Link to={`/branch-hubs?company_id=${org.id}`} className="text-[#1558C9] hover:underline font-medium">
                        {org.hub_count ?? 0} Hubs
                      </Link>
                      <span className="text-slate-500">{org.employee_count ?? 0} Staff</span>
                      <span className="text-slate-500">{org.vehicle_count ?? 0} Fleet</span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={org.is_active ? 'ACTIVE' : 'SUSPENDED'} />
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end items-center gap-1.5">
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => openEditModal(org)}
                          className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Edit3 className="w-3 h-3 text-[#1558C9]" />
                          Edit
                        </button>
                      )}
                      {isSuperAdmin && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleToggleStatus(org)}
                            className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                          >
                            <Power className="w-3 h-3" />
                            {org.is_active ? 'Suspend' : 'Activate'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(org)}
                            aria-label={`Delete organization ${org.name}`}
                            className="p-1.5 rounded border border-rose-200 text-rose-600 hover:bg-rose-50 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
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

      <Modal isOpen={createOpen} onClose={() => setCreateOpen(false)} title="Create Operating Organization">
        <form onSubmit={handleCreate} className="space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Organization Name *</label>
              <input
                required
                value={formState.name}
                onChange={(e) => setFormState({ ...formState, name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Unique Code *</label>
              <input
                required
                value={formState.code}
                onChange={(e) => setFormState({ ...formState, code: e.target.value.toUpperCase() })}
                placeholder="TN-SOUTH-OPS"
                className="w-full px-3 py-2 rounded-lg border border-slate-200 font-mono"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Official Email *</label>
              <input
                type="email"
                required
                value={formState.contact_email}
                onChange={(e) => setFormState({ ...formState, contact_email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Contact Phone</label>
              <input
                value={formState.contact_phone}
                onChange={(e) => setFormState({ ...formState, contact_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Registered Address</label>
            <input
              value={formState.address}
              onChange={(e) => setFormState({ ...formState, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCreateOpen(false)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold disabled:opacity-50"
            >
              {submitting ? 'Saving...' : 'Create Organization'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(editOrg)} onClose={() => setEditOrg(null)} title="Edit Organization">
        <form onSubmit={handleUpdate} className="space-y-3 text-xs">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Organization Name *</label>
            <input
              required
              value={formState.name}
              onChange={(e) => setFormState({ ...formState, name: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Official Email *</label>
              <input
                type="email"
                required
                value={formState.contact_email}
                onChange={(e) => setFormState({ ...formState, contact_email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Contact Phone</label>
              <input
                value={formState.contact_phone}
                onChange={(e) => setFormState({ ...formState, contact_phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Registered Address</label>
            <input
              value={formState.address}
              onChange={(e) => setFormState({ ...formState, address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEditOrg(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold disabled:opacity-50"
            >
              {submitting ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(deleteTarget)} onClose={() => setDeleteTarget(null)} title="Confirm Safe Organization Delete">
        <div className="space-y-3 text-xs text-slate-700">
          <p>
            Are you sure you want to delete <strong>{deleteTarget?.name}</strong>?
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Organizations with existing branches, staff, vehicles, or financial history cannot be hard-deleted and must be suspended instead to preserve audit integrity.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeleteTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button
              type="button"
              onClick={handleDelete}
              disabled={submitting}
              className="px-4 py-2 rounded-lg bg-rose-600 text-white font-semibold disabled:opacity-50"
            >
              {submitting ? 'Deleting...' : 'Confirm Delete'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
