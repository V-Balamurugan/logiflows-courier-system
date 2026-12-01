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
  Radio,
  X,
  ChevronLeft,
  ChevronRight,
  MapPin,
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
    { label: 'Tamil Nadu Network', path: '/tn-logistics', icon: MapPin, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT', 'CUSTOMER'] },
    { label: 'Book Shipment', path: '/book-parcel', icon: PackagePlus, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'CUSTOMER'] },
    { label: 'All Parcels', path: '/parcels', icon: Package, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'CUSTOMER', 'DELIVERY_AGENT'] },
    { label: 'Assignments', path: '/assignments', icon: SendHorizontal, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Driver App', path: '/driver', icon: Navigation, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Route Optimizer', path: '/routes', icon: Navigation, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER', 'DELIVERY_AGENT'] },
    { label: 'Fleet Live Map', path: '/live', icon: Radio, roles: ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'] },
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
      {/* Light Warm Mobile & Tablet Scrim Overlay */}
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-[rgba(60,40,20,0.28)] z-40 lg:hidden backdrop-blur-xs transition-opacity"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      {/* Light Sidebar: 280px on desktop (lg:w-[280px]), Paper-2 surface (#faf4ea), Ink typography */}
      <aside
        className={`${
          collapsed ? 'w-20' : 'w-72 lg:w-[280px]'
        } bg-[var(--color-paper-2)] text-[var(--color-ink)] min-h-screen lg:h-screen lg:sticky lg:top-0 flex flex-col justify-between border-r border-[var(--color-line)] shrink-0 transition-all duration-200 z-50 ${
          mobileOpen ? 'fixed inset-y-0 left-0 shadow-pop flex' : 'hidden lg:flex'
        }`}
      >
        <div className="flex-1 flex flex-col min-h-0">
          {/* Brand header */}
          <div className="h-16 flex items-center justify-between gap-3 px-5 border-b border-[var(--color-line)] bg-[var(--color-paper)]">
            <div className="flex items-center gap-3 overflow-hidden">
              <div className="w-9 h-9 rounded-full bg-[var(--color-accent)] flex items-center justify-center text-[var(--color-paper)] shrink-0 shadow-card">
                <Truck className="w-4 h-4" />
              </div>
              {!collapsed && (
                <div className="truncate">
                  <h1 className="font-heading font-semibold text-[var(--color-ink)] text-lg tracking-tight leading-none">
                    LogiFlows
                  </h1>
                  <p className="text-[9px] font-mono text-[var(--color-ink-2)] tracking-wider mt-1 uppercase font-semibold">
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
                className="hidden lg:flex p-1.5 rounded-full text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-surface)] transition-colors min-h-[36px] min-w-[36px] items-center justify-center cursor-pointer"
              >
                {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
              </button>
              {onClose && (
                <button
                  type="button"
                  aria-label="Close navigation menu"
                  onClick={onClose}
                  className="lg:hidden p-2 rounded-full text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-surface)] transition-colors min-w-[44px] min-h-[44px] flex items-center justify-center cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              )}
            </div>
          </div>

          {/* User profile card */}
          {!collapsed && (
            <div className="px-5 py-3.5 border-b border-[var(--color-line)] bg-[var(--color-surface)]/60">
              <p className="text-[10px] font-mono uppercase text-[var(--color-ink-2)] font-semibold">
                OPERATOR
              </p>
              <p className="text-xs font-bold text-[var(--color-ink)] truncate mt-0.5">
                {user.full_name}
              </p>
              <div className="mt-1.5">
                <Badge status={user.role} variant="role" />
              </div>
            </div>
          )}

          {/* Navigation links: active item = accent text + 3px accent left bar */}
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
                    `flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-xs font-medium min-h-[44px] transition-all ${
                      isActive
                        ? 'bg-[var(--color-surface)] text-[var(--color-accent)] font-semibold border-l-[3px] border-[var(--color-accent)] shadow-card'
                        : 'text-[var(--color-ink-2)] hover:text-[var(--color-ink)] hover:bg-[var(--color-surface)]/60'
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

        {/* Footer with logout: 44px tap target */}
        <div className="p-3 border-t border-[var(--color-line)] bg-[var(--color-surface)]/40">
          <button
            type="button"
            onClick={logout}
            title={collapsed ? 'Sign Out' : undefined}
            className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-full text-xs font-semibold text-[var(--color-danger)] hover:bg-[var(--color-danger-50)] transition-colors min-h-[44px] cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>
    </>
  );
};
