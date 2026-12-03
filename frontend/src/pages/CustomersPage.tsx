import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Edit3,
  Eye,
  Plus,
  Search,
  Trash2,
  UserCheck,
  UserCircle,
  UserX,
} from 'lucide-react';
import { centralizedApi, customerApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';
import { Parcel } from '../types';

export const CustomersPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const canDelete = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const [customers, setCustomers] = useState<any[]>([]);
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
  const [editCustomer, setEditCustomer] = useState<any | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<any | null>(null);
  const [drawerCustomer, setDrawerCustomer] = useState<any | null>(null);
  const [drawerParcels, setDrawerParcels] = useState<Parcel[]>([]);
  const [submitting, setSubmitting] = useState(false);

  const [formState, setFormState] = useState({
    full_name: '',
    email: '',
    password: '',
    phone: '',
    company_name: '',
    gst_number: '',
    default_pickup_address: '',
    default_delivery_address: '',
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [search]);

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (statusFilter) nextParams.set('status', statusFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const res = await centralizedApi.listCustomers({
        search: debouncedSearch || undefined,
        is_active: statusFilter === '' ? undefined : statusFilter === 'ACTIVE',
        page,
        page_size: pageSize,
      });
      setCustomers(res.items || []);
      setTotal(res.total || 0);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to load customers.');
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, statusFilter, page, pageSize, setSearchParams]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  const openDrawer = async (c: any) => {
    setDrawerCustomer(c);
    try {
      const parcels = await customerApi.getParcels(c.id);
      setDrawerParcels(parcels);
    } catch {
      setDrawerParcels([]);
    }
  };

  const openCreateModal = () => {
    setFormState({
      full_name: '',
      email: '',
      password: '',
      phone: '',
      company_name: '',
      gst_number: '',
      default_pickup_address: '',
      default_delivery_address: '',
    });
    setErrorMsg(null);
    setCreateOpen(true);
  };

  const openEditModal = (c: any) => {
    setEditCustomer(c);
    setFormState({
      full_name: c.full_name || '',
      email: c.email || '',
      password: '',
      phone: c.phone || '',
      company_name: c.company_name || '',
      gst_number: c.gst_number || '',
      default_pickup_address: c.default_pickup_address || '',
      default_delivery_address: c.default_delivery_address || '',
    });
    setErrorMsg(null);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const created = await customerApi.create({
        full_name: formState.full_name,
        email: formState.email,
        password: formState.password || undefined,
        phone: formState.phone || undefined,
        company_name: formState.company_name || undefined,
        gst_number: formState.gst_number || undefined,
        default_pickup_address: formState.default_pickup_address || undefined,
        default_delivery_address: formState.default_delivery_address || undefined,
      });
      setBannerMsg(`Created individual customer account for ${created.email}.`);
      setCreateOpen(false);
      loadCustomers();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to create customer account.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editCustomer) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await customerApi.update(editCustomer.id, {
        full_name: formState.full_name,
        phone: formState.phone || undefined,
        company_name: formState.company_name || undefined,
        gst_number: formState.gst_number || undefined,
        default_pickup_address: formState.default_pickup_address || undefined,
        default_delivery_address: formState.default_delivery_address || undefined,
      });
      setBannerMsg(`Updated customer ${updated.full_name}.`);
      setEditCustomer(null);
      loadCustomers();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update customer.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (c: any) => {
    setErrorMsg(null);
    try {
      await customerApi.update(c.id, { is_active: !c.is_active });
      setBannerMsg(`${c.full_name} account ${c.is_active ? 'suspended' : 'activated'}.`);
      loadCustomers();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update customer status.');
    }
  };

  const handleDeleteOrAnonymize = async () => {
    if (!deleteTarget) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await customerApi.delete(deleteTarget.id);
      setBannerMsg(res.message || 'Customer retention action completed.');
      setDeleteTarget(null);
      loadCustomers();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Customer deletion failed.');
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
            <UserCircle className="w-5 h-5 text-[#1558C9]" />
            Customers
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            LogiFlows Global Limited · {total.toLocaleString('en-IN')} individual customer accounts, saved addresses, and retention-safe management.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          Add Customer
        </button>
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
            placeholder="Search customer name, email, or phone..."
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-200 text-xs"
          />
        </div>
        <select
          aria-label="Filter customers by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="px-3 py-2 rounded-lg border border-slate-200 bg-slate-50 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="ACTIVE">Active Accounts</option>
          <option value="SUSPENDED">Suspended / Anonymized</option>
        </select>
      </div>

      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-14 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : customers.length === 0 ? (
        <EmptyState
          icon={UserCircle}
          title="No Customers Found"
          description="Try clearing search filters or register a new customer."
        />
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Customer &amp; Email</TableHead>
                <TableHead>Company / GST</TableHead>
                <TableHead>Shipments</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {customers.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>
                    <div className="font-semibold text-slate-900 text-xs">{c.full_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{c.email}</div>
                    {c.phone && <div className="text-[11px] text-slate-500">{c.phone}</div>}
                  </TableCell>
                  <TableCell className="text-xs text-slate-600">
                    <div>{c.company_name || 'Retail Customer'}</div>
                    {c.gst_number && <div className="font-mono text-[10px] text-slate-500">GST: {c.gst_number}</div>}
                  </TableCell>
                  <TableCell className="text-xs font-mono text-slate-700">
                    {c.parcel_count ?? 0} orders
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={c.is_active ? 'ACTIVE' : 'SUSPENDED'} />
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex flex-wrap justify-end items-center gap-1">
                      <button
                        type="button"
                        onClick={() => openDrawer(c)}
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <Eye className="w-3 h-3 text-[#1558C9]" />
                        View
                      </button>
                      <button
                        type="button"
                        onClick={() => openEditModal(c)}
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <Edit3 className="w-3 h-3 text-[#1558C9]" />
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleActive(c)}
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        {c.is_active ? <UserX className="w-3 h-3 text-rose-600" /> : <UserCheck className="w-3 h-3 text-emerald-600" />}
                        {c.is_active ? 'Suspend' : 'Activate'}
                      </button>
                      {canDelete && (
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(c)}
                          aria-label={`Delete or anonymize ${c.full_name}`}
                          className="p-1.5 rounded border border-rose-200 text-rose-600 hover:bg-rose-50 cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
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

      <Modal isOpen={createOpen} onClose={() => setCreateOpen(false)} title="Create Individual Customer Account">
        <form onSubmit={handleCreate} className="space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Full Name *</label>
              <input
                required
                value={formState.full_name}
                onChange={(e) => setFormState({ ...formState, full_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Email Address *</label>
              <input
                type="email"
                required
                value={formState.email}
                onChange={(e) => setFormState({ ...formState, email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Password (optional)</label>
              <input
                type="password"
                value={formState.password}
                onChange={(e) => setFormState({ ...formState, password: e.target.value })}
                placeholder="Min 6 chars or leave blank"
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Phone</label>
              <input
                value={formState.phone}
                onChange={(e) => setFormState({ ...formState, phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Company / Business Name</label>
              <input
                value={formState.company_name}
                onChange={(e) => setFormState({ ...formState, company_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">GST Number</label>
              <input
                value={formState.gst_number}
                onChange={(e) => setFormState({ ...formState, gst_number: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 font-mono"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Default Pickup Address</label>
            <input
              value={formState.default_pickup_address}
              onChange={(e) => setFormState({ ...formState, default_pickup_address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCreateOpen(false)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold disabled:opacity-50">
              {submitting ? 'Creating...' : 'Create Customer'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(editCustomer)} onClose={() => setEditCustomer(null)} title="Edit Customer Profile">
        <form onSubmit={handleUpdate} className="space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Full Name *</label>
              <input
                required
                value={formState.full_name}
                onChange={(e) => setFormState({ ...formState, full_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Phone</label>
              <input
                value={formState.phone}
                onChange={(e) => setFormState({ ...formState, phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Company Name</label>
              <input
                value={formState.company_name}
                onChange={(e) => setFormState({ ...formState, company_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">GST Number</label>
              <input
                value={formState.gst_number}
                onChange={(e) => setFormState({ ...formState, gst_number: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 font-mono"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Default Pickup Address</label>
            <input
              value={formState.default_pickup_address}
              onChange={(e) => setFormState({ ...formState, default_pickup_address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Default Delivery Address</label>
            <input
              value={formState.default_delivery_address}
              onChange={(e) => setFormState({ ...formState, default_delivery_address: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEditCustomer(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold disabled:opacity-50">
              {submitting ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={Boolean(deleteTarget)} onClose={() => setDeleteTarget(null)} title="Confirm Customer Retention / Delete">
        <div className="space-y-3 text-xs text-slate-700">
          <p>
            Proceed with removing or anonymizing <strong>{deleteTarget?.full_name}</strong> ({deleteTarget?.email})?
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Unused customer accounts are deleted permanently. If shipments or invoices exist, PII is anonymized while preserving required financial and shipment records.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeleteTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="button" onClick={handleDeleteOrAnonymize} disabled={submitting} className="px-4 py-2 rounded-lg bg-rose-600 text-white font-semibold disabled:opacity-50">
              {submitting ? 'Processing...' : 'Confirm'}
            </button>
          </div>
        </div>
      </Modal>

      <DetailDrawer
        isOpen={Boolean(drawerCustomer)}
        onClose={() => setDrawerCustomer(null)}
        title={drawerCustomer?.full_name || 'Customer Details'}
        subtitle={drawerCustomer?.email || ''}
      >
        <div className="space-y-4 text-xs">
          <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
            <div><span className="text-slate-500">Phone:</span> {drawerCustomer?.phone || '—'}</div>
            <div><span className="text-slate-500">Company:</span> {drawerCustomer?.company_name || 'Retail'}</div>
            <div><span className="text-slate-500">Pickup Address:</span> {drawerCustomer?.default_pickup_address || '—'}</div>
            <div><span className="text-slate-500">Delivery Address:</span> {drawerCustomer?.default_delivery_address || '—'}</div>
          </div>
          <div>
            <h4 className="font-semibold text-slate-900 mb-2">Authorized Shipment History ({drawerParcels.length})</h4>
            {drawerParcels.length === 0 ? (
              <p className="text-slate-500">No shipments recorded.</p>
            ) : (
              <div className="space-y-1.5">
                {drawerParcels.map((p) => (
                  <Link
                    key={p.id}
                    to={`/parcels/${p.tracking_number}`}
                    className="block p-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 flex justify-between items-center"
                  >
                    <div>
                      <div className="font-mono font-semibold text-[#1558C9]">{p.tracking_number}</div>
                      <div className="text-[11px] text-slate-500">{p.sender_city} → {p.receiver_city}</div>
                    </div>
                    <StatusBadge status={p.delivery_status} />
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>
      </DetailDrawer>
    </div>
  );
};
