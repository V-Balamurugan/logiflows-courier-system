import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Building2, GitBranch, Menu, Search } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';

interface NavbarProps {
  onMenuClick?: () => void;
}

const ROUTE_TITLES: Record<string, string> = {
  '/dashboard': 'Operations Overview',
  '/parcels': 'Shipments',
  '/route-planner': 'Route Planner',
  '/live-tracking': 'Live Tracking & Navigation',
  '/vehicles': 'Vehicles',
  '/logistics-companies': 'Logistics Companies',
  '/branches': 'Branches',
  '/branch-hubs': 'Branch Hubs & Network',
  '/employees': 'Employees',
  '/route-history': 'Route History',
  '/profile': 'Settings',
  '/book-parcel': 'Book Parcel',
  '/qr-scanner': 'QR Custody Scanner',
  '/linehaul': 'Linehaul Transfers',
  '/assignments': 'Delivery Assignments',
};

export const Navbar: React.FC<NavbarProps> = ({ onMenuClick }) => {
  const { user } = useAuth();
  const {
    authorizedCompanies,
    selectedOrganizationId,
    activeCompany,
    branches,
    selectedBranchId,
    switchCompany,
    switchBranch,
  } = useCompany();
  const location = useLocation();
  const navigate = useNavigate();
  const [trackingQuery, setTrackingQuery] = useState('');

  if (!user) return null;

  const isStaff = user.role !== 'CUSTOMER';
  const canSwitchCompany = user.role === 'SUPER_ADMIN' && authorizedCompanies.length > 0;
  const pageTitle = ROUTE_TITLES[location.pathname] || 'LogiFlows Workspace';

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = trackingQuery.trim();
    if (!cleaned) return;
    if (cleaned.toUpperCase().startsWith('LF-')) {
      navigate(`/parcels/${encodeURIComponent(cleaned.toUpperCase())}`);
    } else {
      navigate(`/parcels?search=${encodeURIComponent(cleaned)}`);
    }
    setTrackingQuery('');
  };

  return (
    <header className="min-h-[64px] px-4 lg:px-6 py-2 bg-white border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-30">
      <div className="flex items-center gap-3 min-w-0">
        {onMenuClick && (
          <button
            type="button"
            onClick={onMenuClick}
            aria-label="Open navigation menu"
            className="lg:hidden p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 cursor-pointer"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div className="min-w-0">
          <h2 className="text-sm sm:text-base font-semibold text-slate-900 truncate">
            {pageTitle}
          </h2>
          <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
            <span className="truncate max-w-[180px] sm:max-w-[260px]">
              {activeCompany
                ? activeCompany.name
                : user.organization_id
                  ? `Company #${user.organization_id}`
                  : 'Tamil Nadu Network'}
            </span>
            {activeCompany?.company_cin && (
              <span className="hidden md:inline font-mono text-[10px] px-1.5 py-0.2 rounded bg-slate-100 text-slate-600">
                {activeCompany.company_cin}
              </span>
            )}
            {activeCompany?.is_demo && (
              <span className="px-1.5 py-0.2 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold">
                DEMO
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Authorized Company & Branch Context Selectors + Quick Search + Profile */}
      <div className="flex items-center gap-2 sm:gap-2.5 flex-wrap">
        {canSwitchCompany && (
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2 py-1">
            <Building2 className="w-3.5 h-3.5 text-blue-600 shrink-0" />
            <select
              aria-label="Authorized company selector"
              value={selectedOrganizationId ?? ''}
              onChange={(e) => {
                const val = Number(e.target.value);
                if (Number.isFinite(val) && val > 0) switchCompany(val);
              }}
              className="bg-transparent text-xs font-medium text-slate-800 max-w-[155px] sm:max-w-[210px] focus:outline-none cursor-pointer"
            >
              {authorizedCompanies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {isStaff && branches.length > 0 && (
          <div className="hidden md:flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2 py-1">
            <GitBranch className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            <select
              aria-label="Active branch selector"
              value={selectedBranchId === 'ALL' ? 'ALL' : String(selectedBranchId)}
              onChange={(e) => {
                const v = e.target.value;
                switchBranch(v === 'ALL' ? 'ALL' : Number(v));
              }}
              className="bg-transparent text-xs text-slate-700 max-w-[160px] focus:outline-none cursor-pointer"
            >
              {user.role !== 'BRANCH_MANAGER' && <option value="ALL">All Branches ({branches.length})</option>}
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.is_hub ? 'Hub: ' : ''}
                  {b.branch_name}
                </option>
              ))}
            </select>
          </div>
        )}

        <form onSubmit={handleSearch} className="hidden xl:block relative w-56">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            aria-label="Quick tracking search"
            value={trackingQuery}
            onChange={(e) => setTrackingQuery(e.target.value)}
            placeholder="Track LF-... or search"
            className="w-full pl-8 pr-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:bg-white focus:border-blue-500 transition-colors duration-150"
          />
        </form>

        <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
          <div className="w-8 h-8 rounded-full bg-blue-50 border border-blue-200 text-blue-700 flex items-center justify-center text-xs font-semibold">
            {user.full_name?.charAt(0).toUpperCase() || 'U'}
          </div>
          <div className="hidden sm:block text-left leading-tight">
            <p className="text-xs font-medium text-slate-900 truncate max-w-[120px]">{user.full_name}</p>
            <p className="text-[10px] font-mono text-slate-500">{user.role.replace(/_/g, ' ')}</p>
          </div>
        </div>
      </div>
    </header>
  );
};
