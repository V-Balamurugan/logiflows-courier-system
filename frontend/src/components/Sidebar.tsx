import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Package,
  GitBranch,
  Users,
  Truck,
  Building2,
  History,
  Settings,
  LogOut,
  Navigation,
  Radio,
  X,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { Badge } from './Badge';
import { UserRole } from '../types';

interface SidebarProps {
  mobileOpen?: boolean;
  onClose?: () => void;
}

interface NavItem {
  label: string;
  path: string;
  icon: React.ComponentType<{ className?: string }>;
  roles: UserRole[];
}

export const Sidebar: React.FC<SidebarProps> = ({ mobileOpen = false, onClose }) => {
  const { user, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);

  if (!user) return null;

  const role = user.role;

  // Clean role-based workspace navigation matching §3 & §12
  const mainNavItems: NavItem[] = [
    {
      label: 'Overview',
      path: '/dashboard',
      icon: LayoutDashboard,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
    },
    {
      label: 'Shipments',
      path: '/parcels',
      icon: Package,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
    },
    {
      label: 'Route Planner',
      path: '/route-planner',
      icon: Navigation,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Live Tracking',
      path: '/live-tracking',
      icon: Radio,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'],
    },
    {
      label: 'Vehicles',
      path: '/vehicles',
      icon: Truck,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Logistics Companies',
      path: '/logistics-companies',
      icon: Building2,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Branches',
      path: '/branches',
      icon: GitBranch,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN'],
    },
    {
      label: 'Route History',
      path: '/route-history',
      icon: History,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
  ];

  const adminNavItems: NavItem[] = [
    {
      label: 'Employees',
      path: '/employees',
      icon: Users,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Settings',
      path: '/profile',
      icon: Settings,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
    },
  ];

  const visibleMain = mainNavItems.filter((item) => item.roles.includes(role));
  const visibleAdmin = adminNavItems.filter((item) => item.roles.includes(role));

  const renderLink = (item: NavItem) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.path}
        to={item.path}
        onClick={onClose}
        title={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium min-h-[40px] transition-colors ${
            isActive
              ? 'bg-blue-50 text-blue-700 font-semibold border border-blue-200'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`
        }
      >
        <Icon className="w-4 h-4 shrink-0" />
        {!collapsed && <span className="truncate">{item.label}</span>}
      </NavLink>
    );
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-slate-900/35 z-40 lg:hidden backdrop-blur-xs"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`${
          collapsed ? 'w-20' : 'w-68 lg:w-64'
        } bg-white text-slate-900 min-h-screen lg:h-screen lg:sticky lg:top-0 flex flex-col justify-between border-r border-slate-200 shrink-0 transition-all duration-200 z-50 ${
          mobileOpen ? 'fixed inset-y-0 left-0 shadow-xl flex' : 'hidden lg:flex'
        }`}
      >
        <div className="flex-1 flex flex-col min-h-0">
          {/* Brand Header */}
          <div className="h-16 flex items-center justify-between gap-2 px-4 border-b border-slate-200">
            <div className="flex items-center gap-2.5 overflow-hidden">
              <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center text-white shrink-0">
                <Truck className="w-4 h-4" />
              </div>
              {!collapsed && (
                <div className="truncate">
                  <span className="font-semibold text-slate-900 text-base tracking-tight block leading-none">
                    LogiFlows
                  </span>
                  <span className="text-[10px] font-mono text-slate-500 uppercase tracking-wider">
                    Tamil Nadu GIS
                  </span>
                </div>
              )}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setCollapsed(!collapsed)}
                aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                className="hidden lg:flex p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 cursor-pointer"
              >
                {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
              </button>
              {onClose && (
                <button
                  type="button"
                  aria-label="Close navigation menu"
                  onClick={onClose}
                  className="lg:hidden p-2 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 min-w-[40px] min-h-[40px] flex items-center justify-center cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              )}
            </div>
          </div>

          {/* Operator Profile */}
          {!collapsed && (
            <div className="px-4 py-3 border-b border-slate-200 bg-slate-50/70">
              <p className="text-xs font-semibold text-slate-900 truncate">{user.full_name}</p>
              <div className="mt-1">
                <Badge status={user.role} variant="role" />
              </div>
            </div>
          )}

          {/* Main Workspace & Administration Sections */}
          <nav className="p-3 space-y-5 overflow-y-auto flex-1" aria-label="Sidebar Navigation">
            <div className="space-y-1">
              {!collapsed && (
                <p className="px-3 text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-400">
                  Main Workspace
                </p>
              )}
              {visibleMain.map(renderLink)}
            </div>

            <div className="space-y-1">
              {!collapsed && (
                <p className="px-3 text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-400">
                  Administration
                </p>
              )}
              {visibleAdmin.map(renderLink)}
            </div>
          </nav>
        </div>

        {/* Sign Out */}
        <div className="p-3 border-t border-slate-200">
          <button
            type="button"
            onClick={logout}
            title={collapsed ? 'Sign Out' : undefined}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium text-red-600 hover:bg-red-50 transition-colors min-h-[40px] cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>
    </>
  );
};
