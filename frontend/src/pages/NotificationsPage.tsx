import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Bell,
  CheckCheck,
  ExternalLink,
  Filter,
  Globe2,
  RefreshCw,
  Search,
  Settings2,
} from 'lucide-react';
import { notificationsApi } from '../api';
import { requestAndRegisterPushToken } from '../services/pushNotifications';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { PageHeader } from '../components/ui/PageHeader';
import { EmptyState } from '../components/ui/EmptyState';

export const NotificationsPage: React.FC = () => {
  const { user } = useAuth();
  const { selectedOrganizationId } = useCompany();
  const navigate = useNavigate();

  const [tab, setTab] = useState<'inbox' | 'preferences' | 'providers'>('inbox');
  const [items, setItems] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [filters, setFilters] = useState({
    page: 1,
    page_size: 20,
    unread_only: false,
    category: '',
    severity: '',
    status: '',
    search: '',
  });

  const [prefs, setPrefs] = useState({
    preferred_language: 'en' as 'en' | 'ta',
    in_app_enabled: true,
    email_enabled: true,
    sms_enabled: true,
    web_push_enabled: false,
    n8n_enabled: false,
    quiet_hours_start: '',
    quiet_hours_end: '',
  });
  const [providers, setProviders] = useState<any[]>([]);
  const [savingPrefs, setSavingPrefs] = useState(false);

  const isAdmin = user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN';

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await notificationsApi.list({
        page: filters.page,
        page_size: filters.page_size,
        unread_only: filters.unread_only || undefined,
        category: filters.category || undefined,
        severity: filters.severity || undefined,
        status: filters.status || undefined,
        search: filters.search.trim() || undefined,
        company_id: selectedOrganizationId || undefined,
      });
      setItems(res.notifications || []);
      setTotal(Number(res.total ?? (res.notifications || []).length));
      setUnreadCount(Number(res.unread_count || 0));
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load notifications.');
    } finally {
      setLoading(false);
    }
  }, [filters, selectedOrganizationId]);

  const loadPrefsAndProviders = useCallback(async () => {
    try {
      const p = await notificationsApi.getPreferences();
      setPrefs({
        preferred_language: p.preferred_language === 'ta' ? 'ta' : 'en',
        in_app_enabled: Boolean(p.in_app_enabled),
        email_enabled: Boolean(p.email_enabled),
        sms_enabled: Boolean(p.sms_enabled),
        web_push_enabled: Boolean(p.web_push_enabled),
        n8n_enabled: Boolean(p.n8n_enabled),
        quiet_hours_start: p.quiet_hours_start || '',
        quiet_hours_end: p.quiet_hours_end || '',
      });
      if (isAdmin) {
        const prov = await notificationsApi.getProvidersHealth();
        setProviders(prov.providers || []);
      }
    } catch {
      // ignore if preferences unavailable
    }
  }, [isAdmin]);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  useEffect(() => {
    loadPrefsAndProviders();
  }, [loadPrefsAndProviders]);

  const handleMarkRead = async (n: any) => {
    try {
      if (!n.is_read) {
        await notificationsApi.markRead(n.id);
      }
      await loadNotifications();
      if (n.action_url) {
        navigate(n.action_url);
      }
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    await notificationsApi.markAllRead();
    setBanner('All visible notifications marked as read.');
    await loadNotifications();
  };

  const handleSavePrefs = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPrefs(true);
    setBanner(null);
    setError(null);
    try {
      await notificationsApi.updatePreferences({
        preferred_language: prefs.preferred_language,
        in_app_enabled: prefs.in_app_enabled,
        email_enabled: prefs.email_enabled,
        sms_enabled: prefs.sms_enabled,
        web_push_enabled: prefs.web_push_enabled,
        n8n_enabled: prefs.n8n_enabled,
        quiet_hours_start: prefs.quiet_hours_start || undefined,
        quiet_hours_end: prefs.quiet_hours_end || undefined,
      });
      setBanner(
        prefs.preferred_language === 'ta'
          ? 'அறிவிப்பு விருப்பங்கள் (தமிழ்) சேமிக்கப்பட்டன.'
          : 'Notification language and channel preferences saved.',
      );
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to save preferences.');
    } finally {
      setSavingPrefs(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / filters.page_size));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Notification Center"
        subtitle="Real-time bilingual alerts, delivery receipts, preferences, and provider circuit diagnostics."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={handleMarkAllRead}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#1558C9] text-white text-xs font-semibold hover:bg-blue-700 cursor-pointer min-h-[40px]"
              >
                <CheckCheck className="w-3.5 h-3.5" />
                Mark All Read ({unreadCount})
              </button>
            )}
            <button
              type="button"
              onClick={loadNotifications}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 bg-white text-slate-700 text-xs font-medium hover:bg-slate-50 cursor-pointer min-h-[40px]"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Refresh
            </button>
          </div>
        }
      />

      {banner && (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center justify-between">
          <span>{banner}</span>
          <button type="button" onClick={() => setBanner(null)} className="font-semibold underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}
      {error && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">{error}</div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setTab('inbox')}
          className={`px-3.5 py-2 rounded-lg text-xs font-semibold border cursor-pointer min-h-[40px] flex items-center gap-1.5 ${
            tab === 'inbox'
              ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          <Bell className="w-3.5 h-3.5" />
          Inbox ({total})
        </button>
        <button
          type="button"
          onClick={() => setTab('preferences')}
          className={`px-3.5 py-2 rounded-lg text-xs font-semibold border cursor-pointer min-h-[40px] flex items-center gap-1.5 ${
            tab === 'preferences'
              ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          <Globe2 className="w-3.5 h-3.5" />
          Language & Channels (EN / தமிழ்)
        </button>
        {isAdmin && (
          <button
            type="button"
            onClick={() => setTab('providers')}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold border cursor-pointer min-h-[40px] flex items-center gap-1.5 ${
              tab === 'providers'
                ? 'bg-[#030407] text-[#D4FF24] border-[#030407]'
                : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
            }`}
          >
            <Settings2 className="w-3.5 h-3.5" />
            Provider Health ({providers.length})
          </button>
        )}
      </div>

      {tab === 'inbox' && (
        <div className="space-y-4">
          {/* Server-side Filter Bar */}
          <div className="bg-white border border-slate-200 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="relative lg:col-span-2">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value, page: 1 }))}
                placeholder="Search title, tracking code, message..."
                className="w-full pl-8 pr-3 py-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-[#1558C9]"
              />
            </div>
            <select
              value={filters.category}
              onChange={(e) => setFilters((f) => ({ ...f, category: e.target.value, page: 1 }))}
              aria-label="Filter by category"
              className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
            >
              <option value="">All Categories</option>
              <option value="BOOKING">Booking</option>
              <option value="DISPATCH">Dispatch</option>
              <option value="ASSIGNMENT">Assignment</option>
              <option value="ESCALATION">Escalation</option>
              <option value="CUSTODY">Custody</option>
              <option value="DELIVERY">Delivery</option>
              <option value="DELAY_RISK">Delay Risk</option>
              <option value="ETA_UPDATE">ETA Update</option>
              <option value="EXCEPTION">Exception</option>
            </select>
            <select
              value={filters.severity}
              onChange={(e) => setFilters((f) => ({ ...f, severity: e.target.value, page: 1 }))}
              aria-label="Filter by severity"
              className="px-3 py-2 rounded-lg border border-slate-200 text-xs bg-white"
            >
              <option value="">All Severities</option>
              <option value="INFO">Info</option>
              <option value="WARNING">Warning</option>
              <option value="CRITICAL">Critical</option>
            </select>
            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer px-2">
              <input
                type="checkbox"
                checked={filters.unread_only}
                onChange={(e) => setFilters((f) => ({ ...f, unread_only: e.target.checked, page: 1 }))}
              />
              <Filter className="w-3.5 h-3.5 text-slate-400" />
              Unread only
            </label>
          </div>

          {loading ? (
            <div className="p-8 bg-white border border-slate-200 rounded-xl text-center text-xs text-slate-500">
              Loading persisted notifications...
            </div>
          ) : items.length === 0 ? (
            <EmptyState
              icon={Bell}
              title="No matching notifications"
              description="Try clearing your filters or check back when shipment milestones trigger."
            />
          ) : (
            <div className="space-y-2">
              {items.map((n) => (
                <div
                  key={n.id}
                  className={`bg-white rounded-xl border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                    n.is_read ? 'border-slate-200' : 'border-blue-300 bg-blue-50/40'
                  }`}
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold text-slate-900">{n.title || n.category}</span>
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono text-[10px]">
                        {n.category}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          n.severity === 'CRITICAL'
                            ? 'bg-rose-100 text-rose-800'
                            : n.severity === 'WARNING'
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-sky-50 text-sky-700'
                        }`}
                      >
                        {n.severity}
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-mono text-[10px]">
                        {String(n.language || 'en').toUpperCase()} · {n.status}
                      </span>
                    </div>
                    <p className="text-xs text-slate-700 break-words">{n.message_body}</p>
                    <p className="text-[11px] text-slate-400">
                      Channel: {n.channel} · Created:{' '}
                      {n.created_at ? new Date(n.created_at).toLocaleString() : '-'}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleMarkRead(n)}
                      className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs font-medium text-[#1558C9] hover:bg-blue-50 cursor-pointer min-h-[38px]"
                    >
                      {n.action_url ? (
                        <>
                          <span>Open</span>
                          <ExternalLink className="w-3.5 h-3.5" />
                        </>
                      ) : n.is_read ? (
                        'Read'
                      ) : (
                        'Mark Read'
                      )}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Pagination */}
          <div className="flex items-center justify-between pt-2 text-xs text-slate-600">
            <span>
              Page {filters.page} of {totalPages} ({total} total)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={filters.page <= 1}
                onClick={() => setFilters((f) => ({ ...f, page: Math.max(1, f.page - 1) }))}
                className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={filters.page >= totalPages}
                onClick={() => setFilters((f) => ({ ...f, page: f.page + 1 }))}
                className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === 'preferences' && (
        <form onSubmit={handleSavePrefs} className="bg-white border border-slate-200 rounded-xl p-5 max-w-2xl space-y-4">
          <div>
            <h3 className="text-sm font-bold text-slate-900">Preferred Notification Language</h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Human-readable alerts adapt to your selected language while keeping tracking codes, employee IDs, and
              vehicle numbers intact. Customer timestamps display in IST (Asia/Kolkata).
            </p>
            <div className="mt-3 flex flex-wrap gap-3">
              <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-200 text-xs cursor-pointer">
                <input
                  type="radio"
                  name="preferred_language"
                  checked={prefs.preferred_language === 'en'}
                  onChange={() => setPrefs((p) => ({ ...p, preferred_language: 'en' }))}
                />
                English (EN)
              </label>
              <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-200 text-xs cursor-pointer">
                <input
                  type="radio"
                  name="preferred_language"
                  checked={prefs.preferred_language === 'ta'}
                  onChange={() => setPrefs((p) => ({ ...p, preferred_language: 'ta' }))}
                />
                தமிழ் (TA)
              </label>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-100">
            {[
              ['in_app_enabled', 'In-App Notification Bell (Always Recommended)'],
              ['email_enabled', 'Email Updates (When SMTP configured)'],
              ['sms_enabled', 'SMS Alerts (When authorized gateway enabled)'],
              ['web_push_enabled', 'Web Push Browser Notifications'],
              ['n8n_enabled', 'n8n External Workflow Alerts'],
            ].map(([field, label]) => (
              <label key={field} className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean((prefs as any)[field])}
                  onChange={(e) => setPrefs((p) => ({ ...p, [field]: e.target.checked }))}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={async () => {
                setBanner(null);
                setError(null);
                const res = await requestAndRegisterPushToken('LogiFlows Web Browser');
                if (res.token) {
                  setPrefs((p) => ({ ...p, web_push_enabled: true }));
                  setBanner('Browser Firebase Cloud Messaging (FCM) push notifications registered.');
                } else {
                  setBanner(res.error || 'Push notifications remain in-app only in this browser context.');
                }
              }}
              className="px-3.5 py-2.5 rounded-lg border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-800 cursor-pointer min-h-[42px]"
            >
              Register FCM Web Push Device
            </button>
            <button
              type="submit"
              disabled={savingPrefs}
              className="px-4 py-2.5 rounded-lg bg-[#1558C9] text-white text-xs font-semibold hover:bg-blue-700 disabled:opacity-50 cursor-pointer min-h-[42px]"
            >
              {savingPrefs ? 'Saving...' : 'Save Preferences'}
            </button>
          </div>
        </form>
      )}

      {tab === 'providers' && isAdmin && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-slate-900">External Provider Circuit Breaker Telemetry</h3>
          {providers.length === 0 ? (
            <p className="text-xs text-slate-500">
              No external provider traffic recorded yet. In-app notifications work independently without external SMS/SMTP credentials.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {providers.map((p) => (
                <div key={p.provider_name} className="p-3 rounded-lg border border-slate-200 text-xs space-y-1">
                  <div className="flex items-center justify-between font-bold">
                    <span>{p.provider_name}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] ${
                        p.circuit_state === 'CLOSED'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-rose-100 text-rose-800'
                      }`}
                    >
                      {p.circuit_state}
                    </span>
                  </div>
                  <p className="text-slate-600">
                    Sent: {p.total_sent} · Confirmed Delivered: {p.total_delivered} · Failed: {p.total_failed}
                  </p>
                  {p.last_error && <p className="text-rose-700 text-[11px]">{p.last_error}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
