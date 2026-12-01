import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Search, Menu, User as UserIcon } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';

interface NavbarProps {
  onMenuClick?: () => void;
}

const ROUTE_TITLES: Record<string, string> = {
  '/dashboard': 'Operations Overview',
  '/parcels': 'Shipments',
  '/book-parcel': 'Book Shipment',
  '/route-planner': 'Route Planner',
  '/routes': 'Route Planner',
  '/live-tracking': 'Live Tracking & Navigation',
  '/live': 'Live Tracking & Navigation',
  '/driver': 'Driver Navigation',
  '/vehicles': 'Vehicles',
  '/logistics-companies': 'Logistics Companies',
  '/tn-logistics': 'Route Planner',
  '/branches': 'Branches',
  '/route-history': 'Route History',
  '/employees': 'Employees',
  '/profile': 'Settings',
  '/qr-scanner': 'QR Custody Scan',
  '/linehaul': 'Linehaul Transfers',
  '/assignments': 'Assignments',
};

export const Navbar: React.FC<NavbarProps> = ({ onMenuClick }) => {
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [quickSearch, setQuickSearch] = useState('');

  const pageTitle =
    ROUTE_TITLES[location.pathname] ||
    (location.pathname.startsWith('/parcels/') ? 'Shipment Details' : 'LogiFlows');

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const term = quickSearch.trim();
    if (!term) return;
    if (/^LF-/i.test(term)) {
      navigate(`/parcels/${encodeURIComponent(term.toUpperCase())}`);
    } else {
      navigate(`/parcels?search=${encodeURIComponent(term)}`);
    }
    setQuickSearch('');
  };

  return (
    <header className="h-16 bg-white border-b border-slate-200 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-0 z-30">
      <div className="flex items-center gap-3 min-w-0">
        {onMenuClick && (
          <button
            type="button"
            aria-label="Open navigation menu"
            onClick={onMenuClick}
            className="lg:hidden p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 shrink-0 min-w-[40px] min-h-[40px] flex items-center justify-center cursor-pointer"
          >
            <Menu className="w-5 h-5" />
          </button>
        )}

        <div className="min-w-0">
          <h2 className="text-sm sm:text-base font-semibold text-slate-900 truncate">
            {pageTitle}
          </h2>
          {user?.organization_id && (
            <p className="text-[11px] font-mono text-slate-500 hidden sm:block">
              Org #{user.organization_id}
              {user.branch_id ? ` · Branch #${user.branch_id}` : ''}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3 shrink-0">
        {/* Functional Shipment / Tracking Search */}
        <form onSubmit={handleSearchSubmit} className="hidden md:flex relative w-64">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={quickSearch}
            onChange={(e) => setQuickSearch(e.target.value)}
            placeholder="Track LF-... or search shipments"
            className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500 focus:bg-white"
          />
        </form>

        {/* User Profile */}
        <Link
          to="/profile"
          className="flex items-center gap-2 px-2 py-1 rounded-lg hover:bg-slate-100 transition-colors"
        >
          <div className="w-8 h-8 rounded-full bg-blue-50 border border-blue-200 flex items-center justify-center text-blue-700 font-semibold text-xs">
            {user?.full_name?.charAt(0) || <UserIcon className="w-4 h-4" />}
          </div>
          <div className="text-left hidden sm:block">
            <p className="text-xs font-semibold text-slate-900 leading-tight truncate max-w-[130px]">
              {user?.full_name}
            </p>
            <p className="text-[10px] font-mono text-slate-500 truncate max-w-[130px]">
              {user?.role?.replace(/_/g, ' ')}
            </p>
          </div>
        </Link>
      </div>
    </header>
  );
};
