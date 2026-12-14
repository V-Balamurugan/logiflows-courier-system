import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  Copy,
  KeyRound,
  LogOut,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  UserPlus,
  UserX,
} from 'lucide-react';
import { centralizedApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { Modal } from '../components/Modal';

export const UsersAccessPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';

  const [users, setUsers] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [roleFilter, setRoleFilter] = useState(searchParams.get('role') || '');
  const [verifiedFilter, setVerifiedFilter] = useState(searchParams.get('email_verified') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
    branch_id: searchParams.get('branch_id') || '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteForm, setInviteForm] = useState({
    full_name: '',
    email: '',
    role: 'DELIVERY_AGENT',
    organization_id: '',
    branch_id: '',
    designation: 'Delivery Agent',
    phone: '',
    licensed_vehicle_types: 'BIKE,VAN',
  });
  const [generatedLink, setGeneratedLink] = useState<{ url: string; email: string } | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (filters.branch_id) nextParams.set('branch_id', filters.branch_id);
    if (roleFilter) nextParams.set('role', roleFilter);
    if (verifiedFilter) nextParams.set('email_verified', verifiedFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const res = await centralizedApi.listUsers({
        company_id: filters.company_id ? Number(filters.company_id) : undefined,
        branch_id: filters.branch_id ? Number(filters.branch_id) : undefined,
        role: roleFilter || undefined,
        email_verified: verifiedFilter === '' ? undefined : verifiedFilter === 'true',
        search: debouncedSearch || undefined,
        page,
        page_size: pageSize,
      });
      setUsers(res.items || []);
      setTotal(res.total || 0);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load Users & Access registry.');
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, filters.company_id, filters.branch_id, roleFilter, verifiedFilter, page, pageSize, setSearchParams]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const handleInviteSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await centralizedApi.inviteUser({
        email: inviteForm.email,
        full_name: inviteForm.full_name,
        role: inviteForm.role,
        organization_id: inviteForm.organization_id ? Number(inviteForm.organization_id) : undefined,
        branch_id: inviteForm.branch_id ? Number(inviteForm.branch_id) : undefined,
        designation: inviteForm.designation || undefined,
        phone: inviteForm.phone || undefined,
        licensed_vehicle_types: inviteForm.licensed_vehicle_types || undefined,
      });
      setGeneratedLink({ url: `${window.location.origin}${res.invite_url}`, email: res.email });
      setBanner(`Invited ${res.email} with expiring 24h setup link.`);
      setInviteForm({
        full_name: '',
        email: '',
        role: 'DELIVERY_AGENT',
        organization_id: '',
        branch_id: '',
        designation: 'Delivery Agent',
        phone: '',
        licensed_vehicle_types: 'BIKE,VAN',
      });
      loadUsers();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Account invitation failed.');
    }
  };

  const handleToggleActive = async (u: any) => {
    try {
      await centralizedApi.updateUserAccess(u.id, { is_active: !u.is_active });
      setBanner(`${u.email} ${u.is_active ? 'suspended' : 'reactivated'}.`);
      loadUsers();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to change account status.');
    }
  };

  const handleRevokeSessions = async (u: any) => {
    try {
      await centralizedApi.revokeUserSessions(u.id);
      setBanner(`All active JWT sessions revoked for ${u.email}.`);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to revoke sessions.');
    }
  };

  const handleResetPassword = async (u: any) => {
    try {
      const res = await centralizedApi.resetUserPassword(u.id);
      setGeneratedLink({ url: `${window.location.origin}${res.reset_url}`, email: u.email });
      setBanner(`Generated password reset link for ${u.email}.`);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to initiate password reset.');
    }
  };

  return (
    <div className="space-y-5 lf-panel-enter">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-[#1558C9]" />
            <span>Users and Access</span>
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Individual authentication accounts, role-scoped permissions, email verification, invitations, and session revocation.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setInviteOpen(true)}
          className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer self-start sm:self-auto"
        >
          <UserPlus className="w-4 h-4" />
          Invite User Account
        </button>
      </div>

      {banner && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs flex justify-between items-center">
          <span className="flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            {banner}
          </span>
          <button type="button" onClick={() => setBanner(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      {generatedLink && (
        <div className="p-3.5 rounded-xl bg-[#030407] text-white border border-slate-800 space-y-1.5 text-xs">
          <div className="font-mono text-[#D4FF24] font-semibold">
            One-Time Account Setup Link ({generatedLink.email})
          </div>
          <div className="flex items-center justify-between gap-2 bg-slate-900 px-3 py-2 rounded-lg font-mono text-[11px] break-all">
            <span>{generatedLink.url}</span>
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(generatedLink.url)}
              className="px-2 py-1 rounded bg-[#1558C9] text-white shrink-0 inline-flex items-center gap-1 cursor-pointer"
            >
              <Copy className="w-3 h-3" />
              Copy
            </button>
          </div>
        </div>
      )}

      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={total}
        showBranch
        searchPlaceholder="Search individual user name, email, company, or branch..."
        onClearExtra={() => {
          setRoleFilter('');
          setVerifiedFilter('');
        }}
        extraFilters={
          <>
            <select
              aria-label="Filter users by role"
              value={roleFilter}
              onChange={(e) => {
                setRoleFilter(e.target.value);
                setPage(1);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
            >
              <option value="">All Roles</option>
              <option value="SUPER_ADMIN">Super Admin</option>
              <option value="ORG_ADMIN">Org / Company Admin</option>
              <option value="BRANCH_MANAGER">Branch Manager</option>
              <option value="DELIVERY_AGENT">Delivery / Pickup Agent</option>
              <option value="CUSTOMER">Customer</option>
            </select>
            <select
              aria-label="Filter by verification status"
              value={verifiedFilter}
              onChange={(e) => {
                setVerifiedFilter(e.target.value);
                setPage(1);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
            >
              <option value="">All Email States</option>
              <option value="true">Email Verified</option>
              <option value="false">Pending Verification</option>
            </select>
          </>
        }
      />

      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-14 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>User &amp; Individual Email</TableHead>
                <TableHead>Role &amp; Account Type</TableHead>
                <TableHead>Company / Branch Scope</TableHead>
                <TableHead>Verification &amp; Last Login</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Security Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {users.map((u) => (
                <TableRow key={u.id}>
                  <TableCell>
                    <div className="font-semibold text-slate-900 text-xs max-w-[200px] leading-snug">{u.full_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{u.email}</div>
                  </TableCell>
                  <TableCell className="text-xs">
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="px-2 py-0.5 rounded-full bg-blue-50 text-[#1558C9] font-mono text-[10px] font-semibold">
                        {u.role}
                      </span>
                      {u.is_demo_branch_login && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 text-[10px] font-mono">
                          DESK DEMO
                        </span>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="text-xs text-slate-600">
                    <div className="truncate max-w-[145px]">{u.company_name}</div>
                    <div className="text-[11px] text-slate-500 truncate max-w-[145px]">{u.branch_name || 'Organization-Wide'}</div>
                  </TableCell>
                  <TableCell className="text-[11px] font-mono text-slate-600 whitespace-nowrap">
                    <div>{u.email_verified ? 'Verified' : 'Pending Invite'}</div>
                    <div className="text-slate-400 text-[10px]">
                      {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'Never signed in'}
                    </div>
                  </TableCell>
                  <TableCell>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold ${
                        u.is_active ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
                      }`}
                    >
                      {u.is_active ? 'ACTIVE' : 'SUSPENDED'}
                    </span>
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex flex-wrap justify-end items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleResetPassword(u)}
                        title="Initiate Password Reset"
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <KeyRound className="w-3 h-3 text-[#1558C9]" />
                        Reset
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRevokeSessions(u)}
                        title="Revoke All Sessions"
                        className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <LogOut className="w-3 h-3 text-amber-600" />
                        Revoke
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleActive(u)}
                        className={`px-2 py-1 rounded text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer ${
                          u.is_active
                            ? 'bg-rose-50 text-rose-700 border border-rose-200'
                            : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                        }`}
                      >
                        {u.is_active ? <UserX className="w-3 h-3" /> : <UserCheck className="w-3 h-3" />}
                        {u.is_active ? 'Suspend' : 'Activate'}
                      </button>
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

      <Modal isOpen={inviteOpen} onClose={() => setInviteOpen(false)} title="Invite Individual User Account">
        <form onSubmit={handleInviteSubmit} className="space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              required
              placeholder="Full Name"
              value={inviteForm.full_name}
              onChange={(e) => setInviteForm({ ...inviteForm, full_name: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            <input
              type="email"
              required
              placeholder="Unique Individual Email"
              value={inviteForm.email}
              onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            <select
              value={inviteForm.role}
              onChange={(e) => setInviteForm({ ...inviteForm, role: e.target.value })}
              className="px-3 py-2 border rounded-lg bg-white"
            >
              {isSuperAdmin && <option value="ORG_ADMIN">Company / Org Admin</option>}
              <option value="BRANCH_MANAGER">Branch / Hub Manager</option>
              <option value="DELIVERY_AGENT">Driver / Pickup / Delivery Agent</option>
            </select>
            <input
              type="text"
              placeholder="Designation (e.g. Hub Manager)"
              value={inviteForm.designation}
              onChange={(e) => setInviteForm({ ...inviteForm, designation: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            {isSuperAdmin && (
              <input
                type="number"
                placeholder="Company Org ID (optional)"
                value={inviteForm.organization_id}
                onChange={(e) => setInviteForm({ ...inviteForm, organization_id: e.target.value })}
                className="px-3 py-2 border rounded-lg font-mono"
              />
            )}
            <input
              type="number"
              placeholder="Assigned Branch / Hub ID (optional)"
              value={inviteForm.branch_id}
              onChange={(e) => setInviteForm({ ...inviteForm, branch_id: e.target.value })}
              className="px-3 py-2 border rounded-lg font-mono"
            />
          </div>
          <input
            type="text"
            placeholder="Licensed Vehicle Types (comma-separated, e.g. BIKE,VAN,TRUCK)"
            value={inviteForm.licensed_vehicle_types}
            onChange={(e) => setInviteForm({ ...inviteForm, licensed_vehicle_types: e.target.value })}
            className="w-full px-3 py-2 border rounded-lg font-mono"
          />
          <button type="submit" className="w-full py-2.5 rounded-lg bg-[#1558C9] text-white font-semibold cursor-pointer">
            Create Pending Account &amp; Generate Invite Link
          </button>
        </form>
      </Modal>
    </div>
  );
};
