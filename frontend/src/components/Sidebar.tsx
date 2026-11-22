import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Package,
  PackagePlus,
  GitBranch,
  Users,
  UserCheck,
  Truck,
  QrCode,
  FileSpreadsheet,
  User,
  LogOut,
  SendHorizontal,
  Boxes,
  Navigation,
  X,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { Badge } from './Badge';

interface SidebarProps {
  mobileOpen?: boolean;
  onClose?: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ mobileOpen = false, onClose }) => {
  const { user, logout } = useAuth();
  const [collapsed, setCollapsed] = useState<boolean>(false);

  if (!user) return null;

  const role = user.role;

  const navItems = [
    { label: 'Dashboard', path: '/dashboard', icon: LayoutDashboard, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'] },
    { label: 'Book Shipment', path: '/book-parcel', icon: PackagePlus, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'CUSTOMER'] },
    { label: 'All Parcels', path: '/parcels', icon: Package, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'CUSTOMER', 'DELIVERY_AGENT'] },
    { label: 'Assignments', path: '/assignments', icon: SendHorizontal, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Route Optimizer', path: '/routes', icon: Navigation, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Linehaul Transfers', path: '/linehaul', icon: Boxes, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'QR Custody Scan', path: '/qr-scanner', icon: QrCode, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Branches', path: '/branches', icon: GitBranch, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
    { label: 'Employees', path: '/employees', icon: Users, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
    { label: 'Customers', path: '/customers', icon: UserCheck, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
    { label: 'Fleet & Vehicles', path: '/vehicles', icon: Truck, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
    { label: 'Reports & Export', path: '/reports', icon: FileSpreadsheet, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
    { label: 'My Profile', path: '/profile', icon: User, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'] },
  ];

  const filteredNav = navItems.filter((item) => item.roles.includes(role));

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-[#1D1B18]/50 dark:bg-black/70 z-40 md:hidden backdrop-blur-2xs"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`${
          collapsed ? 'w-20' : 'w-64'
        } bg-[#FBF8F2] dark:bg-[#1E201C] text-[#25231F] dark:text-[#EFE6D6] min-h-screen flex-col justify-between border-r border-[#DDD3C5] dark:border-[#342F28] shrink-0 transition-all duration-200 ${
          mobileOpen ? 'fixed inset-y-0 left-0 z-50 flex shadow-2xl md:static md:shadow-none' : 'hidden md:flex'
        }`}
      >
        <div className="flex-1 flex flex-col min-h-0">
          {/* Brand header */}
          <div className="h-16 flex items-center justify-between gap-3 px-5 border-b border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#191A18]">
            <div className="flex items-center gap-3 overflow-hidden">
              <div className="w-8 h-8 rounded-lg bg-[#B76E43] dark:bg-[#D07A4F] flex items-center justify-center text-white shrink-0 shadow-xs">
                <Truck className="w-4 h-4" />
              </div>
              {!collapsed && (
                <div className="truncate">
                  <h1 className="font-bold font-mono text-[#25231F] dark:text-[#EFE6D6] text-base tracking-tight leading-none">
                    LogiFlows
                  </h1>
                  <p className="text-[9px] font-mono text-[#777168] dark:text-[#A3998B] tracking-wider mt-1 uppercase font-semibold">
                    OPERATIONS DESK
                  </p>
                </div>
              )}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setCollapsed(!collapsed)}
                aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                className="hidden md:flex p-1 rounded-md text-[#777168] hover:text-[#25231F] dark:hover:text-[#EFE6D6] hover:bg-[#EAE2D6] dark:hover:bg-[#2D302A]"
              >
                {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
              </button>
              {onClose && (
                <button
                  type="button"
                  aria-label="Close navigation menu"
                  onClick={onClose}
                  className="md:hidden p-1.5 rounded-lg text-[#777168] hover:text-[#25231F] hover:bg-[#EAE2D6]"
                >
                  <X className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>

          {/* User profile card */}
          {!collapsed && (
            <div className="px-5 py-3.5 border-b border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/50 dark:bg-[#191A18]/50">
              <p className="text-[10px] font-mono uppercase text-[#777168] dark:text-[#A3998B] font-semibold">
                Operator
              </p>
              <p className="text-xs font-bold text-[#25231F] dark:text-[#EFE6D6] truncate mt-0.5">
                {user.full_name}
              </p>
              <div className="mt-1.5">
                <Badge status={user.role} variant="role" />
              </div>
            </div>
          )}

          {/* Navigation links */}
          <nav className="p-3 space-y-1 overflow-y-auto flex-1">
            {filteredNav.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  onClick={onClose}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition-all ${
                      isActive
                        ? 'bg-[#EAE2D6] dark:bg-[#2D302A] text-[#B76E43] dark:text-[#D07A4F] font-semibold border-l-2 border-[#B76E43] dark:border-[#D07A4F]'
                        : 'text-[#777168] dark:text-[#A3998B] hover:text-[#25231F] dark:hover:text-[#EFE6D6] hover:bg-[#F4EFE7] dark:hover:bg-[#252823]'
                    }`
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Footer with logout */}
        <div className="p-3 border-t border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7]/60 dark:bg-[#191A18]/60">
          <button
            type="button"
            onClick={logout}
            title={collapsed ? 'Sign Out' : undefined}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-semibold text-[#B65349] dark:text-[#C9665B] hover:bg-[#F9ECEB] dark:hover:bg-[#2B1D1C] transition-colors"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>
    </>
  );
};
