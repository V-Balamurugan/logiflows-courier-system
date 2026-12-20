import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Bell, Building2, Menu, Search } from 'lucide-react';
import { notificationsApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { useEventStream } from '../hooks/useEventStream';

interface NavbarProps {
  onMenuClick?: () => void;
}

const ROUTE_TITLES: Record<string, string> = {
  '/dashboard': 'Operations Overview',
  '/parcels': 'Shipments',
  '/route-planner': 'Route Planner',
  '/live-tracking': 'Live Tracking & Navigation',
  '/logistics-companies': 'Companies',
  '/branch-organizations': 'Branch Organizations',
  '/branches': 'Branches',
  '/branch-hubs': 'Branch Hubs',
  '/employees': 'Employees',
  '/vehicles': 'Vehicles',
  '/customers': 'Customers',
  '/assignments': 'Pickups and Deliveries',
  '/linehaul': 'Transfers and Manifests',
  '/partner-network': 'Partner Network',
  '/billing-intelligence': 'Billing and Payments',
  '/route-history': 'Reports and Analytics',
  '/users-access': 'Users and Access',
  '/audit-logs': 'Audit Logs',
  '/profile': 'Settings',
  '/book-parcel': 'Book Shipment',
  '/qr-scanner': 'QR Custody Scanner',
  '/notifications': 'Notification Center',
  '/exceptions': 'Operational Exceptions',
  '/system-health': 'System Health & Reliability',
  '/driver': 'Agent Operations & Navigation',
  '/routes': 'Fleet Route Optimization',
  '/live': 'Fleet Live Map',
  '/tn-logistics': 'Virudhunagar & TN Corridor Network',
};

export const Navbar: React.FC<NavbarProps> = ({ onMenuClick }) => {
  const { user } = useAuth();
  const {
    activeCompany,
    authorizedCompanies,
    selectedOrganizationId,
    switchCompany,
    branches,
    selectedBranchId,
    switchBranch,
  } = useCompany();
  const location = useLocation();
  const navigate = useNavigate();
  const [trackingQuery, setTrackingQuery] = useState('');
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifLoading, setNotifLoading] = useState(false);

  useEffect(() => {
    if (!user) return;
    notificationsApi
      ?.list?.({ limit: 20 })
      ?.then((res) => {
        setNotifications(res.notifications || []);
        setUnreadCount(Number(res.unread_count || 0));
      })
      .catch(() => {});
  }, [user]);

  useEventStream('/notifications/stream', {
    enabled: Boolean(user && typeof EventSource !== 'undefined'),
    useStreamToken: true,
    onMessage: (evt) => {
      if (evt.type === 'NOTIFICATION_CREATED' && evt.data?.id) {
        setNotifications((prev) => {
          if (prev.some((x) => x.id === evt.data.id)) return prev;
          setUnreadCount((c) => c + 1);
          return [{ ...evt.data, is_read: false }, ...prev].slice(0, 20);
        });
      }
    },
  });

  if (!user) return null;

  const pageTitle = ROUTE_TITLES[location.pathname] || 'LogiFlows Global Limited';
  const scopeSubtitle =
    user.role === 'SUPER_ADMIN'
      ? 'LogiFlows Global Limited · Centralized Network'
      : activeCompany?.name || (user.organization_id ? `Company #${user.organization_id}` : 'LogiFlows Global Limited');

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

  const toggleNotifications = async () => {
    const next = !notifOpen;
    setNotifOpen(next);
    if (next) {
      setNotifLoading(true);
      try {
        const res = await notificationsApi.list({ limit: 20 });
        setNotifications(res.notifications || []);
        setUnreadCount(Number(res.unread_count || 0));
      } catch {
        setNotifications([]);
      } finally {
        setNotifLoading(false);
      }
    }
  };

  const handleNotificationClick = async (n: any) => {
    if (!n.is_read && n.id) {
      try {
        await notificationsApi.markRead(n.id);
        setNotifications((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
        setUnreadCount((c) => Math.max(0, c - 1));
      } catch {
        // ignore read sync error
      }
    }
    if (n.action_url) {
      setNotifOpen(false);
      navigate(n.action_url);
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await notificationsApi.markAllRead();
      setNotifications((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    }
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
            <Building2 className="w-3 h-3 text-[#1558C9] shrink-0" />
            <span className="truncate max-w-[240px] sm:max-w-[360px]">
              {scopeSubtitle}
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
            {user.role === 'SUPER_ADMIN' && authorizedCompanies.length > 0 && (
              <select
                aria-label="Active company scope"
                value={selectedOrganizationId ?? ''}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  if (val) switchCompany(val);
                }}
                className="ml-1 px-1.5 py-0.5 rounded border border-slate-200 bg-slate-50 text-[11px] text-slate-700 max-w-[160px]"
              >
                <option value="">All Companies</option>
                {authorizedCompanies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            )}
            {user.role !== 'CUSTOMER' && branches.length > 1 && (
              <select
                aria-label="Active branch scope"
                value={selectedBranchId}
                onChange={(e) => {
                  const raw = e.target.value;
                  switchBranch(raw === 'ALL' ? 'ALL' : Number(raw));
                }}
                className="px-1.5 py-0.5 rounded border border-slate-200 bg-slate-50 text-[11px] text-slate-700 max-w-[160px]"
              >
                <option value="ALL">All Hubs &amp; Branches</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.branch_name}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>
      </div>

      {/* Global Search, Notifications, and User Profile */}
      <div className="flex items-center gap-2 sm:gap-3">
        <form onSubmit={handleSearch} className="hidden md:block relative w-56 lg:w-64">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            aria-label="Quick tracking search"
            value={trackingQuery}
            onChange={(e) => setTrackingQuery(e.target.value)}
            placeholder="Track LF-... or search"
            className="w-full pl-8 pr-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:bg-white focus:border-[#1558C9] transition-colors duration-150"
          />
        </form>

        <div className="relative">
          <button
            type="button"
            onClick={toggleNotifications}
            aria-label="Notifications"
            className="p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 relative cursor-pointer"
          >
            <Bell className="w-4 h-4" />
            {unreadCount > 0 && (
              <span className="min-w-[16px] h-4 px-1 rounded-full bg-[#1558C9] text-white text-[9px] font-bold flex items-center justify-center absolute -top-1 -right-1">
                {unreadCount > 9 ? '9+' : unreadCount}
              </span>
            )}
          </button>
          {notifOpen && (
            <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-white border border-slate-200 rounded-xl shadow-lg p-3 z-50 space-y-2">
              <div className="flex items-center justify-between pb-1.5 border-b border-slate-100">
                <span className="text-xs font-semibold text-slate-900">
                  Notifications {unreadCount > 0 ? `(${unreadCount} unread)` : ''}
                </span>
                <div className="flex items-center gap-2">
                  <Link
                    to="/notifications"
                    onClick={() => setNotifOpen(false)}
                    className="text-[11px] font-semibold text-slate-700 hover:text-[#1558C9] hover:underline"
                  >
                    View all
                  </Link>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={handleMarkAllRead}
                      className="text-[11px] font-medium text-[#1558C9] hover:underline cursor-pointer"
                    >
                      Mark all read
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setNotifOpen(false)}
                    className="text-[11px] text-slate-400 hover:text-slate-700 cursor-pointer"
                  >
                    Close
                  </button>
                </div>
              </div>
              {notifLoading ? (
                <p className="text-xs text-slate-500 py-3 text-center">Loading alerts...</p>
              ) : notifications.length === 0 ? (
                <p className="text-xs text-slate-500 py-3 text-center">No notifications yet.</p>
              ) : (
                <div className="max-h-72 overflow-y-auto space-y-1.5">
                  {notifications.slice(0, 12).map((n: any, idx: number) => (
                    <button
                      key={n.id || idx}
                      type="button"
                      onClick={() => handleNotificationClick(n)}
                      className={`w-full text-left p-2.5 rounded-lg border text-xs transition-colors cursor-pointer ${
                        n.is_read
                          ? 'bg-slate-50 border-slate-100 text-slate-600'
                          : 'bg-blue-50/70 border-blue-200 text-slate-900'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold truncate">{n.title || n.category || 'Update'}</span>
                        {n.severity === 'CRITICAL' && (
                          <span className="px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 text-[9px] font-bold">
                            ACTION NEEDED
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-600 mt-0.5 line-clamp-2">
                        {n.message_body || n.message}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <Link
          to="/profile"
          className="flex items-center gap-2 pl-2 border-l border-slate-200 hover:opacity-80 transition-opacity"
        >
          <div className="w-8 h-8 rounded-full bg-[#030407] text-[#D4FF24] flex items-center justify-center text-xs font-bold">
            {user.full_name?.charAt(0).toUpperCase() || 'U'}
          </div>
          <div className="hidden sm:block text-left leading-tight">
            <p className="text-xs font-medium text-slate-900 truncate max-w-[130px]">{user.full_name}</p>
            <p className="text-[10px] font-mono text-slate-500">{user.role.replace(/_/g, ' ')}</p>
          </div>
        </Link>
      </div>
    </header>
  );
};
