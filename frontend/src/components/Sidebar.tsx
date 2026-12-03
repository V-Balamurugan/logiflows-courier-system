import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Package,
  GitBranch,
  Warehouse,
  Users,
  Truck,
  Building2,
  Network,
  Receipt,
  History,
  Settings,
  LogOut,
  Navigation,
  Radio,
  X,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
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
  const [openGroups, setOpenGroups] = useState<{ workspace: boolean; companyOps: boolean; admin: boolean }>({
    workspace: true,
    companyOps: true,
    admin: true,
  });

  if (!user) return null;

  const role = user.role;

  // Navigation structure (§7)
  const workspaceItems: NavItem[] = [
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
      label: 'Route History',
      path: '/route-history',
      icon: History,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
  ];

  const companyOpsItems: NavItem[] = [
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
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Branch Hubs',
      path: '/branch-hubs',
      icon: Warehouse,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Employees',
      path: '/employees',
      icon: Users,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Vehicles',
      path: '/vehicles',
      icon: Truck,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Partner Network',
      path: '/partner-network',
      icon: Network,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
    {
      label: 'Billing & AI Ops',
      path: '/billing-intelligence',
      icon: Receipt,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
    },
  ];

  const adminItems: NavItem[] = [
    {
      label: 'Settings',
      path: '/profile',
      icon: Settings,
      roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
    },
  ];

  const visibleWorkspace = workspaceItems.filter((item) => item.roles.includes(role));
  const visibleCompanyOps = companyOpsItems.filter((item) => item.roles.includes(role));
  const visibleAdmin = adminItems.filter((item) => item.roles.includes(role));

  const renderLink = (item: NavItem) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.path}
        to={item.path}
        onClick={onClose}
        title={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          `group flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium min-h-[40px] transition-all duration-150 ${
            isActive
              ? 'bg-blue-50 text-blue-700 font-semibold border border-blue-200 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`
        }
      >
        <Icon className="w-4 h-4 shrink-0 transition-transform duration-150 group-hover:scale-105" />
        {!collapsed && <span className="truncate">{item.label}</span>}
      </NavLink>
    );
  };

  const renderGroupHeader = (
    key: 'workspace' | 'companyOps' | 'admin',
    title: string,
  ) => {
    if (collapsed) return null;
    const isOpen = openGroups[key];
    return (
      <button
        type="button"
        onClick={() => setOpenGroups((prev) => ({ ...prev, [key]: !prev[key] }))}
        className="w-full flex items-center justify-between px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-600 transition-colors cursor-pointer"
      >
        <span>{title}</span>
        <ChevronDown
          className={`w-3.5 h-3.5 transition-transform duration-200 ${isOpen ? 'rotate-0' : '-rotate-90'}`}
        />
      </button>
    );
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-slate-900/35 z-40 lg:hidden backdrop-blur-xs transition-opacity duration-200"
          onClick={onClose}
        />
      )}

      <aside
        aria-label="Workspace navigation"
        className={`fixed inset-y-0 left-0 z-50 flex flex-col bg-white border-r border-slate-200 transition-all duration-200 ease-out lg:static lg:translate-x-0 ${
          collapsed ? 'w-[74px]' : 'w-64'
        } ${mobileOpen ? 'translate-x-0' : '-translate-x-full'}`}
      >
        {/* Brand Header */}
        <div className="h-16 px-4 flex items-center justify-between border-b border-slate-200 shrink-0">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="w-9 h-9 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow-xs shrink-0">
              <Truck className="w-4 h-4" />
            </div>
            {!collapsed && (
              <div className="leading-tight truncate">
                <span className="font-semibold text-base tracking-tight text-slate-900 block">
                  LogiFlows
                </span>
                <span className="text-[10px] font-mono uppercase tracking-wider text-slate-500 block">
                  Tamil Nadu Ops
                </span>
              </div>
            )}
          </div>

          <div className="flex items-center gap-1">
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                aria-label="Close navigation menu"
                className="lg:hidden p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            )}
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="hidden lg:inline-flex p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
            >
              {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* User Badge */}
        {!collapsed && (
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50/70">
            <p className="text-xs font-semibold text-slate-900 truncate">{user.full_name}</p>
            <div className="flex items-center gap-1.5 mt-1">
              <Badge status={role} variant="role" />
            </div>
          </div>
        )}

        {/* Navigation Sections */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
          {visibleWorkspace.length > 0 && (
            <div>
              {renderGroupHeader('workspace', 'Workspace')}
              {(collapsed || openGroups.workspace) && (
                <div className="space-y-1">{visibleWorkspace.map(renderLink)}</div>
              )}
            </div>
          )}

          {visibleCompanyOps.length > 0 && (
            <div>
              {renderGroupHeader('companyOps', 'Company Operations')}
              {(collapsed || openGroups.companyOps) && (
                <div className="space-y-1">{visibleCompanyOps.map(renderLink)}</div>
              )}
            </div>
          )}

          {visibleAdmin.length > 0 && (
            <div>
              {renderGroupHeader('admin', 'Administration')}
              {(collapsed || openGroups.admin) && (
                <div className="space-y-1">{visibleAdmin.map(renderLink)}</div>
              )}
            </div>
          )}
        </nav>

        {/* Sign Out */}
        <div className="p-3 border-t border-slate-200 shrink-0">
          <button
            type="button"
            onClick={logout}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-red-600 hover:bg-red-50 transition-colors duration-150 cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>
    </>
  );
};
