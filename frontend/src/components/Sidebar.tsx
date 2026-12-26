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
  BarChart3,
  ShieldCheck,
  FileText,
  Settings,
  LogOut,
  Navigation,
  Radio,
  ArrowRightLeft,
  ClipboardCheck,
  X,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Landmark,
  UserCircle,
  Cpu,
  Bell,
  AlertTriangle,
  Activity,
  RotateCcw,
  MessageSquare,
  Wrench,
  FileSpreadsheet,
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

type GroupKey = 'workspace' | 'orgMgmt' | 'resourceMgmt' | 'logisticsOps' | 'business' | 'admin';

export const Sidebar: React.FC<SidebarProps> = ({ mobileOpen = false, onClose }) => {
  const { user, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [openGroups, setOpenGroups] = useState<Record<GroupKey, boolean>>({
    workspace: true,
    orgMgmt: true,
    resourceMgmt: true,
    logisticsOps: true,
    business: true,
    admin: true,
  });

  if (!user) return null;

  const role = user.role;

  const groups: Array<{ key: GroupKey; title: string; items: NavItem[] }> = [
    {
      key: 'workspace',
      title: 'Workspace',
      items: [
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
          label: 'Control Tower',
          path: '/control-tower',
          icon: Activity,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'Book Shipment',
          path: '/book-parcel',
          icon: Package,
          roles: ['CUSTOMER', 'BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'],
        },
        {
          label: 'Bulk Booking',
          path: '/bulk-booking',
          icon: FileSpreadsheet,
          roles: ['CUSTOMER', 'BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'],
        },
        {
          label: 'Agent Operations',
          path: '/driver',
          icon: Truck,
          roles: ['DELIVERY_AGENT', 'BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'],
        },
        {
          label: 'QR Scanner',
          path: '/qr-scanner',
          icon: ClipboardCheck,
          roles: ['DELIVERY_AGENT', 'BRANCH_MANAGER', 'ORG_ADMIN', 'SUPER_ADMIN'],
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
          label: 'Notifications',
          path: '/notifications',
          icon: Bell,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
        },
      ],
    },
    {
      key: 'orgMgmt',
      title: 'Organization Management',
      items: [
        {
          label: 'Companies',
          path: '/logistics-companies',
          icon: Building2,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'Branch Organizations',
          path: '/branch-organizations',
          icon: Landmark,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN'],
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
      ],
    },
    {
      key: 'resourceMgmt',
      title: 'Resource Management',
      items: [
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
          label: 'Customers',
          path: '/customers',
          icon: UserCircle,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
      ],
    },
    {
      key: 'logisticsOps',
      title: 'Logistics Operations',
      items: [
        {
          label: 'Pickups and Deliveries',
          path: '/assignments',
          icon: ClipboardCheck,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'],
        },
        {
          label: 'Transfers and Manifests',
          path: '/linehaul',
          icon: ArrowRightLeft,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'],
        },
        {
          label: 'Warehouse Inventory',
          path: '/warehouse',
          icon: Warehouse,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'NDR & Returns',
          path: '/returns-ndr',
          icon: RotateCcw,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
        },
        {
          label: 'Workforce, Fleet & SLA',
          path: '/workforce-fleet',
          icon: Wrench,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'],
        },
        {
          label: 'TN Corridor Network',
          path: '/tn-logistics',
          icon: Network,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'Partner Network',
          path: '/partner-network',
          icon: Network,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
      ],
    },
    {
      key: 'business',
      title: 'Business',
      items: [
        {
          label: 'Billing and Payments',
          path: '/billing-intelligence',
          icon: Receipt,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
        },
        {
          label: 'Reports and Analytics',
          path: '/reports',
          icon: BarChart3,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'AI & Delay Intelligence',
          path: '/ai-intelligence',
          icon: Cpu,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'Exceptions',
          path: '/exceptions',
          icon: AlertTriangle,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'],
        },
        {
          label: 'Support & Feedback',
          path: '/support',
          icon: MessageSquare,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
        },
      ],
    },
    {
      key: 'admin',
      title: 'Administration',
      items: [
        {
          label: 'Users and Access',
          path: '/users-access',
          icon: ShieldCheck,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN'],
        },
        {
          label: 'Audit Logs',
          path: '/audit-logs',
          icon: FileText,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN'],
        },
        {
          label: 'System Health',
          path: '/system-health',
          icon: Activity,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN'],
        },
        {
          label: 'Settings',
          path: '/profile',
          icon: Settings,
          roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'],
        },
      ],
    },
  ];

  const renderLink = (item: NavItem) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.path}
        to={item.path}
        onClick={onClose}
        title={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          `group flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium min-h-[38px] transition-all duration-150 ${
            isActive
              ? 'bg-blue-50 text-[#1558C9] font-semibold border border-blue-200 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`
        }
      >
        <Icon className="w-4 h-4 shrink-0 transition-transform duration-150 group-hover:scale-105" />
        {!collapsed && <span className="truncate">{item.label}</span>}
      </NavLink>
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
            <div className="w-9 h-9 rounded-lg bg-[#030407] text-[#D4FF24] flex items-center justify-center shadow-xs shrink-0">
              <Truck className="w-4 h-4" />
            </div>
            {!collapsed && (
              <div className="leading-tight truncate">
                <span className="font-semibold text-sm tracking-tight text-slate-900 block">
                  LogiFlows Global
                </span>
                <span className="text-[10px] font-mono uppercase tracking-wider text-[#1558C9] block">
                  Global Limited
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
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-4">
          {groups.map((grp) => {
            const visibleItems = grp.items.filter((item) => item.roles.includes(role));
            if (visibleItems.length === 0) return null;
            const isOpen = openGroups[grp.key];
            return (
              <div key={grp.key}>
                {!collapsed && (
                  <button
                    type="button"
                    onClick={() => setOpenGroups((prev) => ({ ...prev, [grp.key]: !prev[grp.key] }))}
                    className="w-full flex items-center justify-between px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-600 transition-colors cursor-pointer"
                  >
                    <span>{grp.title}</span>
                    <ChevronDown
                      className={`w-3.5 h-3.5 transition-transform duration-200 ${isOpen ? 'rotate-0' : '-rotate-90'}`}
                    />
                  </button>
                )}
                {(collapsed || isOpen) && (
                  <div className="space-y-0.5">{visibleItems.map(renderLink)}</div>
                )}
              </div>
            );
          })}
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
