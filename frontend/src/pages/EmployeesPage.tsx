import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Check,
  Clock,
  Copy,
  GitBranch,
  KeyRound,
  Mail,
  Phone,
  Power,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react';
import { branchApi, centralizedApi, employeeApi } from '../api';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Branch, EmployeeDashboard, EmployeeInviteResponse, User, UserRole } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';

const DESIGNATION_OPTIONS = [
  'Company Administrator',
  'Branch Manager',
  'Hub Manager',
  'Dispatcher',
  'Sorting Employee',
  'Pickup Employee',
  'Delivery Employee',
  'Driver',
];

const AVAILABILITY_OPTIONS = ['AVAILABLE', 'ON_ROUTE', 'ON_SHIFT', 'OFF_DUTY', 'ON_LEAVE'];

export const EmployeesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [employees, setEmployees] = useState<any[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [designationFilter, setDesignationFilter] = useState(searchParams.get('designation') || 'ALL');
  const [roleFilter, setRoleFilter] = useState(searchParams.get('role') || 'ALL');
  const [availabilityFilter, setAvailabilityFilter] = useState(searchParams.get('availability') || 'ALL');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
    branch_id: searchParams.get('branch_id') || '',
    hub_id: searchParams.get('hub_id') || '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [loading, setLoading] = useState(true);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingEmp, setEditingEmp] = useState<User | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteDetails, setInviteDetails] = useState<EmployeeInviteResponse | null>(null);
  const [inviteLoading, setInviteLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const [drawerEmp, setDrawerEmp] = useState<User | null>(null);
  const [drawerStats, setDrawerStats] = useState<EmployeeDashboard | null>(null);
  const [empActionTarget, setEmpActionTarget] = useState<User | null>(null);
  const [actionBanner, setActionBanner] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const [formData, setFormData] = useState({
    full_name: '',
    email: '',
    password: '',
    phone: '',
    role: 'DELIVERY_AGENT' as UserRole,
    employee_code: '',
    designation: 'Driver',
    department: 'Fleet Operations',
    availability_status: 'AVAILABLE',
    shift_start: '09:00:00',
    shift_end: '18:00:00',
    branch_id: '',
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadData = useCallback(async () => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (filters.district) nextParams.set('district', filters.district);
    if (filters.city) nextParams.set('city', filters.city);
    if (filters.branch_id) nextParams.set('branch_id', filters.branch_id);
    if (filters.hub_id) nextParams.set('hub_id', filters.hub_id);
    if (roleFilter !== 'ALL') nextParams.set('role', roleFilter);
    if (designationFilter !== 'ALL') nextParams.set('designation', designationFilter);
    if (availabilityFilter !== 'ALL') nextParams.set('availability', availabilityFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const [empPage, branchList] = await Promise.all([
        centralizedApi.listEmployees({
          company_id: filters.company_id ? Number(filters.company_id) : undefined,
          district: filters.district || undefined,
          city: filters.city || undefined,
          branch_id: filters.branch_id ? Number(filters.branch_id) : undefined,
          hub_id: filters.hub_id ? Number(filters.hub_id) : undefined,
          role: roleFilter !== 'ALL' ? roleFilter : undefined,
          designation: designationFilter !== 'ALL' ? designationFilter : undefined,
          availability: availabilityFilter !== 'ALL' ? availabilityFilter : undefined,
          search: debouncedSearch || undefined,
          page,
          page_size: pageSize,
        }),
        branchApi.list().catch(() => []),
      ]);
      setEmployees(empPage.items || []);
      setTotal(empPage.total || 0);
      setBranches(branchList);
    } catch {
      try {
        const [empList, branchList] = await Promise.all([employeeApi.list(), branchApi.list().catch(() => [])]);
        const filtered = empList.filter((e) => {
          const q = debouncedSearch.toLowerCase();
          const matchQ =
            !q ||
            e.full_name.toLowerCase().includes(q) ||
            e.email.toLowerCase().includes(q) ||
            (e.designation && e.designation.toLowerCase().includes(q));
          const matchD =
            designationFilter === 'ALL' ||
            (e.designation || e.role.replace(/_/g, ' ')).toLowerCase().includes(designationFilter.toLowerCase());
          const matchA = availabilityFilter === 'ALL' || (e.availability_status || 'AVAILABLE') === availabilityFilter;
          return matchQ && matchD && matchA;
        });
        setEmployees(filtered);
        setTotal(filtered.length);
        setBranches(branchList);
      } catch (err) {
        console.error(err);
      }
    } finally {
      setLoading(false);
    }
  }, [
    debouncedSearch,
    filters.company_id,
    filters.district,
    filters.city,
    filters.branch_id,
    filters.hub_id,
    roleFilter,
    designationFilter,
    availabilityFilter,
    page,
    pageSize,
    setSearchParams,
  ]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openAddModal = () => {
    setEditingEmp(null);
    setFormError(null);
    setFormData({
      full_name: '',
      email: '',
      password: '',
      phone: '',
      role: 'DELIVERY_AGENT',
      employee_code: '',
      designation: 'Driver',
      department: 'Fleet Operations',
      availability_status: 'AVAILABLE',
      shift_start: '09:00:00',
      shift_end: '18:00:00',
      branch_id: branches[0]?.id ? String(branches[0].id) : '',
    });
    setIsModalOpen(true);
  };

  const openEditModal = (emp: User) => {
    setEditingEmp(emp);
    setFormError(null);
    setFormData({
      full_name: emp.full_name,
      email: emp.email,
      password: '',
      phone: emp.phone || '',
      role: emp.role,
      employee_code: emp.employee_code || '',
      designation: emp.designation || 'Delivery Employee',
      department: emp.department || '',
      availability_status: emp.availability_status || 'AVAILABLE',
      shift_start: emp.shift_start || '09:00:00',
      shift_end: emp.shift_end || '18:00:00',
      branch_id: emp.branch_id ? String(emp.branch_id) : '',
    });
    setIsModalOpen(true);
  };

  const openDetailsDrawer = async (emp: User) => {
    setDrawerEmp(emp);
    setDrawerStats(null);
    try {
      const d = await employeeApi.getDashboard(emp.id);
      setDrawerStats(d);
    } catch {
      setDrawerStats(null);
    }
  };

  const handleGenerateInvite = async (empId: number) => {
    setInviteLoading(true);
    setInviteModalOpen(true);
    setCopied(false);
    try {
      const res = await employeeApi.invite(empId);
      setInviteDetails(res);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to generate invite link');
      setInviteModalOpen(false);
    } finally {
      setInviteLoading(false);
    }
  };

  const handleCopyInvite = () => {
    if (inviteDetails?.invite_url) {
      navigator.clipboard.writeText(inviteDetails.invite_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    }
  };

  const handleEmployeeRetentionAction = async (mode: 'deactivate' | 'activate' | 'delete') => {
    if (!empActionTarget) return;
    setActionErr(null);
    try {
      if (mode === 'deactivate') {
        await employeeApi.deactivate(empActionTarget.id);
        setActionBanner(`Suspended and revoked sessions for ${empActionTarget.full_name}.`);
      } else if (mode === 'activate') {
        await employeeApi.activate(empActionTarget.id);
        setActionBanner(`Reactivated ${empActionTarget.full_name}.`);
      } else {
        const res = await employeeApi.delete(empActionTarget.id);
        setActionBanner(res.message || `Deleted employee ${empActionTarget.full_name}.`);
      }
      setEmpActionTarget(null);
      loadData();
    } catch (err: any) {
      setActionErr(err.response?.data?.detail || 'Employee lifecycle action rejected.');
      setEmpActionTarget(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    try {
      if (editingEmp) {
        await employeeApi.update(editingEmp.id, {
          full_name: formData.full_name,
          phone: formData.phone || undefined,
          role: formData.role,
          employee_code: formData.employee_code || undefined,
          designation: formData.designation,
          department: formData.department || undefined,
          availability_status: formData.availability_status,
          shift_start: formData.shift_start || undefined,
          shift_end: formData.shift_end || undefined,
          branch_id: formData.branch_id ? parseInt(formData.branch_id, 10) : undefined,
        });
      } else {
        await employeeApi.create({
          ...formData,
          password: formData.password || undefined,
          employee_code: formData.employee_code || undefined,
          branch_id: formData.branch_id ? parseInt(formData.branch_id, 10) : undefined,
        });
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      setFormError(err.response?.data?.detail || 'Failed to save employee record.');
    }
  };

  const filteredEmployees = employees;

  return (
    <div className="space-y-5 lf-panel-enter">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Employees</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            LogiFlows Global Limited · Centralized employee registry across all companies, branches, hubs, and field fleets.
          </p>
        </div>

        <button
          type="button"
          onClick={openAddModal}
          className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white font-semibold text-xs inline-flex items-center gap-1.5 shadow-xs self-start sm:self-auto cursor-pointer"
        >
          <UserPlus className="w-4 h-4" />
          <span>Add Employee</span>
        </button>
      </div>

      {/* Cascading Centralized Filters */}
      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={total}
        showBranch
        showHub
        searchPlaceholder="Search name, email, employee code, company, or branch..."
        onClearExtra={() => {
          setRoleFilter('ALL');
          setDesignationFilter('ALL');
          setAvailabilityFilter('ALL');
        }}
        extraFilters={
          <>
            <select
              aria-label="Filter by role"
              value={roleFilter}
              onChange={(e) => {
                setRoleFilter(e.target.value);
                setPage(1);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
            >
              <option value="ALL">All Roles</option>
              <option value="ORG_ADMIN">Org Admin</option>
              <option value="BRANCH_MANAGER">Branch Manager</option>
              <option value="DELIVERY_AGENT">Agent / Driver</option>
            </select>
            <select
              aria-label="Filter by designation"
              value={designationFilter}
              onChange={(e) => {
                setDesignationFilter(e.target.value);
                setPage(1);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
            >
              <option value="ALL">All Designations</option>
              {DESIGNATION_OPTIONS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by availability"
              value={availabilityFilter}
              onChange={(e) => {
                setAvailabilityFilter(e.target.value);
                setPage(1);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
            >
              <option value="ALL">Any Status</option>
              {AVAILABILITY_OPTIONS.map((a) => (
                <option key={a} value={a}>
                  {a.replace(/_/g, ' ')}
                </option>
              ))}
            </select>
          </>
        }
      />

      {/* Directory */}
      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 space-y-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-12 rounded-lg lf-skeleton" />
          ))}
        </div>
      ) : filteredEmployees.length === 0 ? (
        <EmptyState
          title="No Employees Matched"
          description="No personnel matched your active company or filter criteria."
          icon={Users}
          action={{ label: 'Add Employee', onClick: openAddModal, icon: UserPlus }}
        />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase font-semibold">
                  <th className="px-4 py-3">Employee &amp; ID</th>
                  <th className="px-4 py-3">Designation</th>
                  <th className="px-4 py-3">Branch / Hub</th>
                  <th className="px-4 py-3">Shift</th>
                  <th className="px-4 py-3">Availability</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredEmployees.map((emp) => {
                  const branch = branches.find((b) => b.id === emp.branch_id);
                  const avail = emp.availability_status || 'AVAILABLE';
                  return (
                    <tr key={emp.id} className="hover:bg-slate-50 transition-colors">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-900">{emp.full_name}</span>
                          {emp.is_demo && (
                            <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                              DEMO
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] font-mono text-slate-500">
                          {emp.employee_code || `#EMP-${emp.id}`} · {emp.email}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-800">
                          {emp.designation || emp.role.replace(/_/g, ' ')}
                        </div>
                        <div className="text-[11px] text-slate-500">{emp.department || emp.role}</div>
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        <div className="inline-flex items-center gap-1">
                          <GitBranch className="w-3 h-3 text-slate-400" />
                          <span>{emp.branch_name || (branch ? branch.branch_name : 'Company HQ / Regional')}</span>
                        </div>
                        {emp.company_name && (
                          <div className="text-[10px] text-slate-500 truncate max-w-[170px]">{emp.company_name}</div>
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-600">
                        {emp.shift_start && emp.shift_end
                          ? `${emp.shift_start.slice(0, 5)}–${emp.shift_end.slice(0, 5)}`
                          : '09:00–18:00'}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium ${
                            avail === 'AVAILABLE'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : avail === 'ON_ROUTE' || avail === 'ON_SHIFT'
                                ? 'bg-blue-50 text-blue-700 border border-blue-200'
                                : 'bg-slate-100 text-slate-600 border border-slate-200'
                          }`}
                        >
                          {avail.replace(/_/g, ' ')}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => openDetailsDrawer(emp)}
                            className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium cursor-pointer"
                          >
                            View
                          </button>
                          <button
                            type="button"
                            onClick={() => openEditModal(emp)}
                            className="px-2 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium cursor-pointer"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => handleGenerateInvite(emp.id)}
                            title="Generate Invite Token"
                            className="p-1.5 rounded border border-slate-200 text-slate-600 hover:text-blue-600 hover:bg-blue-50 cursor-pointer"
                          >
                            <KeyRound className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setActionErr(null);
                              setEmpActionTarget(emp);
                            }}
                            title="Suspend or Delete Employee"
                            aria-label={`Manage status for ${emp.full_name}`}
                            className="p-1.5 rounded border border-rose-200 text-rose-600 hover:bg-rose-50 cursor-pointer"
                          >
                            {emp.is_active ? <Trash2 className="w-3 h-3" /> : <Power className="w-3 h-3 text-emerald-600" />}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="p-3 border-t border-slate-200">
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
        </div>
      )}

      {/* Employee Details Drawer (§8) */}
      <DetailDrawer
        isOpen={drawerEmp !== null}
        onClose={() => setDrawerEmp(null)}
        title={drawerEmp?.full_name || ''}
        subtitle={`${drawerEmp?.designation || drawerEmp?.role || ''} · ${drawerEmp?.employee_code || ''}`}
        badge={drawerEmp ? <StatusBadge status={drawerEmp.is_active ? 'ACTIVE' : 'INACTIVE'} size="sm" /> : undefined}
      >
        {drawerEmp && (
          <div className="space-y-4 text-xs">
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
              <p className="inline-flex items-center gap-1.5 text-slate-700">
                <Mail className="w-3.5 h-3.5 text-slate-400" /> {drawerEmp.email}
              </p>
              <p className="inline-flex items-center gap-1.5 text-slate-700 block">
                <Phone className="w-3.5 h-3.5 text-slate-400" /> {drawerEmp.phone || 'Not listed'}
              </p>
              <p className="inline-flex items-center gap-1.5 text-slate-700 block">
                <Clock className="w-3.5 h-3.5 text-slate-400" /> Shift:{' '}
                {drawerEmp.shift_start ? `${drawerEmp.shift_start.slice(0, 5)}–${drawerEmp.shift_end?.slice(0, 5)}` : '09:00–18:00'}
              </p>
            </div>
            {drawerStats && (
              <div className="grid grid-cols-3 gap-2">
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Active</span>
                  <span className="text-base font-bold text-blue-600">{drawerStats.active_assignments}</span>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Completed</span>
                  <span className="text-base font-bold text-emerald-600">{drawerStats.completed_assignments}</span>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Total Parcels</span>
                  <span className="text-base font-bold text-slate-900">{drawerStats.total_assigned_parcels}</span>
                </div>
              </div>
            )}
          </div>
        )}
      </DetailDrawer>

      {/* Add / Edit Employee Modal */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title={editingEmp ? `Edit Employee: ${editingEmp.full_name}` : 'Add Employee'}
      >
        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          {formError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{formError}</div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Full Name *</label>
              <input
                type="text"
                required
                value={formData.full_name}
                onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Employee Code</label>
              <input
                type="text"
                placeholder="e.g. EMP-TN-105"
                value={formData.employee_code}
                onChange={(e) => setFormData({ ...formData, employee_code: e.target.value.toUpperCase() })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono uppercase"
              />
            </div>
          </div>

          {!editingEmp && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Email *</label>
                <input
                  type="email"
                  required
                  value={formData.email}
                  onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
              <div>
                <label className="block text-slate-600 font-semibold mb-1">Password (optional)</label>
                <input
                  type="password"
                  placeholder="Blank for invite flow"
                  value={formData.password}
                  onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300"
                />
              </div>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Designation *</label>
              <select
                value={formData.designation}
                onChange={(e) => setFormData({ ...formData, designation: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                {DESIGNATION_OPTIONS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">System RBAC Role *</label>
              <select
                value={formData.role}
                onChange={(e) => setFormData({ ...formData, role: e.target.value as UserRole })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="DELIVERY_AGENT">Delivery Agent / Driver</option>
                <option value="BRANCH_MANAGER">Branch / Hub Manager</option>
                <option value="ORG_ADMIN">Company Administrator</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Assigned Branch / Hub</label>
              <select
                value={formData.branch_id}
                onChange={(e) => setFormData({ ...formData, branch_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                <option value="">Company Wide</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_name} ({b.city})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Availability</label>
              <select
                value={formData.availability_status}
                onChange={(e) => setFormData({ ...formData, availability_status: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              >
                {AVAILABILITY_OPTIONS.map((a) => (
                  <option key={a} value={a}>
                    {a.replace(/_/g, ' ')}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Phone</label>
              <input
                type="text"
                value={formData.phone}
                onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Department</label>
              <input
                type="text"
                value={formData.department}
                onChange={(e) => setFormData({ ...formData, department: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300"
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
              {editingEmp ? 'Save Changes' : 'Add Employee'}
            </button>
          </div>
        </form>
      </Modal>

      {/* One-time Invite Modal */}
      <Modal
        isOpen={inviteModalOpen}
        onClose={() => setInviteModalOpen(false)}
        title="One-Time Invitation Link"
      >
        <div className="space-y-3 text-xs">
          {inviteLoading ? (
            <p className="text-slate-500 py-4 text-center">Generating invitation link...</p>
          ) : inviteDetails ? (
            <>
              <p className="text-slate-600">
                Single-use onboarding link for <strong>{inviteDetails.email}</strong>:
              </p>
              <div className="flex items-center gap-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200 font-mono">
                <span className="truncate flex-1">{inviteDetails.invite_url}</span>
                <button
                  type="button"
                  onClick={handleCopyInvite}
                  className="px-2.5 py-1 rounded bg-blue-600 text-white font-medium inline-flex items-center gap-1 shrink-0 cursor-pointer"
                >
                  {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
            </>
          ) : null}
        </div>
      </Modal>

      <Modal
        isOpen={Boolean(empActionTarget)}
        onClose={() => setEmpActionTarget(null)}
        title="Employee Retention & Access Action"
      >
        <div className="space-y-3 text-xs text-slate-700">
          {actionErr && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{actionErr}</div>
          )}
          <p>
            Manage account for <strong>{empActionTarget?.full_name}</strong> ({empActionTarget?.email}):
          </p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Employees with past assignments, routes, custody scans, or managed branches cannot be hard-deleted; suspend them to revoke access while preserving delivery history.
          </p>
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEmpActionTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            {empActionTarget?.is_active ? (
              <button type="button" onClick={() => handleEmployeeRetentionAction('deactivate')} className="px-3 py-2 rounded-lg bg-amber-600 text-white font-semibold">
                Deactivate &amp; Revoke Access
              </button>
            ) : (
              <button type="button" onClick={() => handleEmployeeRetentionAction('activate')} className="px-3 py-2 rounded-lg bg-emerald-600 text-white font-semibold">
                Reactivate Account
              </button>
            )}
            <button type="button" onClick={() => handleEmployeeRetentionAction('delete')} className="px-3 py-2 rounded-lg bg-rose-600 text-white font-semibold">
              Delete Unused
            </button>
          </div>
          {actionBanner && <p className="text-emerald-700">{actionBanner}</p>}
        </div>
      </Modal>
    </div>
  );
};
