import React, { useState, useEffect } from 'react';
import { 
  Users, 
  UserPlus, 
  Search, 
  Phone, 
  Mail, 
  GitBranch, 
  KeyRound, 
  Copy, 
  Check, 
  ShieldCheck,
  Activity,
  CheckCircle2
} from 'lucide-react';
import { employeeApi, branchApi } from '../api';
import { User, Branch, EmployeeInviteResponse } from '../types';
import { Modal } from '../components/Modal';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { MetricCard } from '../design-system/components/MetricCard';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { EmptyState } from '../design-system/components/EmptyState';
import { TabNav } from '../design-system/components/TabNav';

export const EmployeesPage: React.FC = () => {
  const [employees, setEmployees] = useState<User[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteDetails, setInviteDetails] = useState<EmployeeInviteResponse | null>(null);
  const [inviteLoading, setInviteLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const [formData, setFormData] = useState({
    full_name: '',
    email: '',
    password: '',
    phone: '',
    role: 'DELIVERY_AGENT',
    branch_id: '',
  });

  const loadData = async () => {
    setLoading(true);
    try {
      const [empList, branchList] = await Promise.all([
        employeeApi.list(),
        branchApi.list(),
      ]);
      setEmployees(empList);
      setBranches(branchList);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleGenerateInvite = async (empId: number) => {
    setInviteLoading(true);
    setInviteModalOpen(true);
    setCopied(false);
    try {
      const res = await employeeApi.invite(empId);
      setInviteDetails(res);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to generate one-time invite token');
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await employeeApi.create({
        ...formData,
        branch_id: formData.branch_id ? parseInt(formData.branch_id) : undefined,
      });
      setIsModalOpen(false);
      setFormData({
        full_name: '',
        email: '',
        password: '',
        phone: '',
        role: 'DELIVERY_AGENT',
        branch_id: '',
      });
      loadData();
    } catch (err) {
      alert('Error creating employee. Verify email is unique.');
    }
  };

  const filteredEmployees = employees.filter((e) => {
    const matchesSearch =
      e.full_name.toLowerCase().includes(search.toLowerCase()) ||
      e.email.toLowerCase().includes(search.toLowerCase()) ||
      (e.phone && e.phone.includes(search));
    const matchesRole = roleFilter === 'ALL' || e.role === roleFilter;
    return matchesSearch && matchesRole;
  });

  const deliveryAgentsCount = employees.filter((e) => e.role === 'DELIVERY_AGENT').length;
  const branchManagersCount = employees.filter((e) => e.role === 'BRANCH_MANAGER').length;

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title="Workforce & Personnel Roster"
        subtitle="Manage courier personnel, station managers, system administrators, and dispatch credentials."
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Workforce Roster' },
        ]}
        actions={
          <button
            type="button"
            onClick={() => setIsModalOpen(true)}
            className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors cursor-pointer"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            <UserPlus className="w-4 h-4" />
            <span>Add Workforce Member</span>
          </button>
        }
      />

      {/* Workforce Metrics Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MetricCard
          title="Total Personnel"
          value={employees.length}
          subtitle="Registered across all branches"
          icon={Users}
          color="rust"
        />
        <MetricCard
          title="Delivery Couriers"
          value={deliveryAgentsCount}
          subtitle="Field personnel for route dispatches"
          icon={Activity}
          color="blue"
        />
        <MetricCard
          title="Branch Managers"
          value={branchManagersCount}
          subtitle="Station operations coordinators"
          icon={ShieldCheck}
          color="emerald"
        />
      </div>

      {/* Filters Toolbar */}
      <div
        className="rounded-xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-4 flex flex-col sm:flex-row items-center justify-between gap-3"
        style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
      >
        <div className="relative w-full sm:max-w-xs">
          <Search className="w-4 h-4 text-[#A29B90] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, email, phone..."
            className="w-full pl-9 pr-4 py-1.5 bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] rounded-lg text-xs font-mono text-[#25231F] dark:text-[#EFE6D6] placeholder:text-[#A29B90] focus:outline-hidden focus:border-[#B76E43]"
          />
        </div>

        <TabNav
          tabs={[
            { id: 'ALL', label: 'All Staff', count: employees.length },
            { id: 'DELIVERY_AGENT', label: 'Couriers', count: deliveryAgentsCount },
            { id: 'BRANCH_MANAGER', label: 'Managers', count: branchManagersCount },
            { id: 'ORG_ADMIN', label: 'Admins' },
          ]}
          activeTabId={roleFilter}
          onTabChange={setRoleFilter}
        />
      </div>

      {/* Employee List Table */}
      {loading ? (
        <div className="flex items-center justify-center h-48">
          <div className="w-6 h-6 border-2 border-[#B76E43] border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : filteredEmployees.length === 0 ? (
        <EmptyState
          title="No Personnel Found"
          description="No employee records match the active role filter and search query."
          action={{
            label: 'Add New Employee',
            onClick: () => setIsModalOpen(true),
            icon: UserPlus,
          }}
        />
      ) : (
        <div
          className="rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 overflow-hidden"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#DDD3C5] dark:border-[#342F28] text-[#777168] dark:text-[#A3998B] uppercase font-semibold">
                  <th className="pb-3">Name & Email</th>
                  <th className="pb-3">Role</th>
                  <th className="pb-3">Assigned Branch</th>
                  <th className="pb-3">Contact Phone</th>
                  <th className="pb-3">Account Status</th>
                  <th className="pb-3 text-right">Credentials</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DDD3C5]/60 dark:divide-[#342F28]/60 font-medium">
                {filteredEmployees.map((emp) => {
                  const branch = branches.find((b) => b.id === emp.branch_id);
                  return (
                    <tr
                      key={emp.id}
                      className="hover:bg-[#F4EFE7]/80 dark:hover:bg-[#2D302A]/50 transition-colors"
                    >
                      <td className="py-3">
                        <p className="font-bold text-[#25231F] dark:text-[#EFE6D6]">{emp.full_name}</p>
                        <p className="text-[11px] text-[#777168] dark:text-[#A3998B]">{emp.email}</p>
                      </td>
                      <td className="py-3">
                        <StatusBadge status={emp.role} variant="role" size="sm" />
                      </td>
                      <td className="py-3">
                        {branch ? (
                          <span className="flex items-center gap-1.5 text-[#25231F] dark:text-[#EFE6D6]">
                            <GitBranch className="w-3.5 h-3.5 text-[#B76E43] dark:text-[#D07A4F]" />
                            <span>{branch.branch_name} ({branch.branch_code})</span>
                          </span>
                        ) : (
                          <span className="text-[#A29B90]">Enterprise / Global</span>
                        )}
                      </td>
                      <td className="py-3 text-[#777168] dark:text-[#A3998B]">
                        {emp.phone || '—'}
                      </td>
                      <td className="py-3">
                        <StatusBadge status={emp.is_active ? 'AVAILABLE' : 'RETIRED'} size="sm" />
                      </td>
                      <td className="py-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleGenerateInvite(emp.id)}
                          className="px-2.5 py-1.5 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#1E201C] hover:bg-[#EAE2D6] dark:hover:bg-[#2D302A] text-xs font-mono font-semibold text-[#B76E43] dark:text-[#D07A4F] inline-flex items-center gap-1 transition-colors cursor-pointer"
                        >
                          <KeyRound className="w-3.5 h-3.5" />
                          <span>Generate Invite</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Modal: Create Employee */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Add Personnel to Roster"
      >
        <form onSubmit={handleSubmit} className="space-y-4 text-xs font-mono">
          <div>
            <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
              Full Legal Name *
            </label>
            <input
              type="text"
              required
              value={formData.full_name}
              onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Corporate Email *
              </label>
              <input
                type="email"
                required
                value={formData.email}
                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              />
            </div>
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Phone Number
              </label>
              <input
                type="tel"
                value={formData.phone}
                onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Access Role *
              </label>
              <select
                value={formData.role}
                onChange={(e) => setFormData({ ...formData, role: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              >
                <option value="DELIVERY_AGENT">Delivery Courier (Field Agent)</option>
                <option value="BRANCH_MANAGER">Branch Hub Manager</option>
                <option value="ORG_ADMIN">Organization Administrator</option>
              </select>
            </div>
            <div>
              <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
                Assigned Branch Hub
              </label>
              <select
                value={formData.branch_id}
                onChange={(e) => setFormData({ ...formData, branch_id: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
              >
                <option value="">None (Global / HQ)</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_name} ({b.branch_code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
              Temporary Password *
            </label>
            <input
              type="password"
              required
              value={formData.password}
              onChange={(e) => setFormData({ ...formData, password: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
            />
          </div>

          <div className="pt-4 border-t border-[#DDD3C5] dark:border-[#342F28] flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] text-[#777168] dark:text-[#A3998B]"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[#B76E43] hover:bg-[#9E5B33] text-white font-semibold"
            >
              Save Member
            </button>
          </div>
        </form>
      </Modal>

      {/* Modal: Invite Link Generation */}
      <Modal
        isOpen={inviteModalOpen}
        onClose={() => setInviteModalOpen(false)}
        title="One-Time Credential Activation Token"
      >
        {inviteLoading ? (
          <div className="flex items-center justify-center h-40">
            <div className="w-6 h-6 border-2 border-[#B76E43] border-t-transparent rounded-full animate-spin"></div>
          </div>
        ) : inviteDetails ? (
          <div className="space-y-4 text-xs font-mono">
            <p className="text-[#777168] dark:text-[#A3998B] leading-relaxed">
              Send this single-use cryptographic invitation link to the workforce member to activate their account and set their password:
            </p>

            <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] flex items-center justify-between gap-3">
              <span className="truncate text-[#B76E43] dark:text-[#D07A4F] font-bold">
                {inviteDetails.invite_url}
              </span>
              <button
                type="button"
                onClick={handleCopyInvite}
                className="px-3 py-1.5 rounded-lg bg-[#B76E43] hover:bg-[#9E5B33] text-white font-semibold flex items-center gap-1 shrink-0"
              >
                {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>
            </div>

            <div className="p-3 rounded-lg bg-[#FAF3E6] dark:bg-[#2B2317] border border-[#EAD5B0] dark:border-[#4B3B24] text-[#C18A36] dark:text-[#D49D4A] text-[11px]">
              Valid for: {inviteDetails.expires_in_hours} hours from generation
            </div>
          </div>
        ) : (
          <p className="text-xs text-[#777168]">Failed to load invite token.</p>
        )}
      </Modal>
    </div>
  );
};
