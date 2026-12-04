import React, { useState } from 'react';
import { Lock, Mail, Phone, Building2, ShieldCheck, CheckCircle2, AlertCircle, MapPin, Save } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { authApi, customerApi } from '../api';
import { Badge } from '../components/Badge';
import { GpfdPolicySettingsPanel } from '../components/GpfdPolicySettingsPanel';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const ProfilePage: React.FC = () => {
  const { user } = useAuth();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [success, setSuccess] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const [profileData, setProfileData] = useState({
    company_name: user?.customer_profile?.company_name || '',
    gst_number: user?.customer_profile?.gst_number || '',
    default_pickup_address: user?.customer_profile?.default_pickup_address || '',
    default_delivery_address: user?.customer_profile?.default_delivery_address || '',
  });
  const [profileSuccess, setProfileSuccess] = useState('');
  const [profileError, setProfileError] = useState('');
  const [profileLoading, setProfileLoading] = useState(false);

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (newPassword !== confirmPassword) {
      setError('New passwords do not match');
      return;
    }

    setLoading(true);
    try {
      await authApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setSuccess('Password updated successfully!');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to update password');
    } finally {
      setLoading(false);
    }
  };

  const handleProfileSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileError('');
    setProfileSuccess('');
    setProfileLoading(true);
    try {
      await customerApi.updateMyProfile(profileData);
      setProfileSuccess('Saved addresses & corporate details updated successfully!');
    } catch (err: any) {
      setProfileError(err.response?.data?.detail || 'Failed to update customer details');
    } finally {
      setProfileLoading(false);
    }
  };

  if (!user) return null;

  return (
    <div className="max-w-4xl mx-auto space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Account & Security Profile"
        badge="AUTHENTICATED SESSION"
        subtitle="Review credentials, assigned logistical roles, and change passwords."
      />

      <div className="grid grid-cols-1 md:grid-cols-12 gap-8 items-start">
        {/* User Card */}
        <div className="md:col-span-5 bg-[var(--surface)] p-6 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-6">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 rounded-2xl bg-blue-600 text-white font-extrabold text-xl flex items-center justify-center shadow-xs font-mono">
              {user.full_name.charAt(0)}
            </div>
            <div>
              <h3 className="font-bold text-[var(--ink)] text-base">{user.full_name}</h3>
              <p className="text-xs text-[var(--ink-muted)] font-mono">{user.email}</p>
              <div className="mt-1.5">
                <Badge status={user.role} variant="role" />
              </div>
            </div>
          </div>

          <div className="space-y-3 pt-4 border-t border-[var(--color-line)] text-xs text-[var(--color-ink-2)]">
            <div className="flex items-center gap-2">
              <Mail className="w-4 h-4 text-[var(--color-ink-3)]" />
              <span>{user.email}</span>
            </div>
            <div className="flex items-center gap-2">
              <Phone className="w-4 h-4 text-[var(--color-ink-3)]" />
              <span>{user.phone || 'No phone registered'}</span>
            </div>
            {user.customer_profile?.company_name && (
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-[var(--color-ink-3)]" />
                <span>{user.customer_profile.company_name}</span>
              </div>
            )}
            <div className="flex items-center gap-2 text-emerald-600 font-semibold pt-1">
              <ShieldCheck className="w-4 h-4" />
              <span>Active Account Session</span>
            </div>
          </div>
        </div>

        {/* Change Password Form */}
        <div className="md:col-span-7 bg-[var(--surface)] p-6 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-4">
          <div className="flex items-center gap-2 pb-2 border-b border-[var(--border)]/60">
            <Lock className="w-4 h-4 text-[var(--accent)]" />
            <h3 className="font-mono font-bold text-[var(--ink)] text-xs uppercase tracking-wider">Update Password</h3>
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-rose-50/80 border border-rose-300 flex items-center gap-2 text-xs text-rose-800">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          {success && (
            <div className="p-3 rounded-xl bg-emerald-50/80 border border-emerald-300 flex items-center gap-2 text-xs text-emerald-800">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
              <span>{success}</span>
            </div>
          )}

          <form onSubmit={handlePasswordSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Current Password *</label>
              <input
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs font-mono text-[var(--ink)]"
              />
            </div>

            <div>
              <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">New Password *</label>
              <input
                type="password"
                required
                minLength={6}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs font-mono text-[var(--ink)]"
              />
            </div>

            <div>
              <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Confirm New Password *</label>
              <input
                type="password"
                required
                minLength={6}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs font-mono text-[var(--ink)]"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs shadow-xs transition-transform active:translate-y-0.5 mt-2"
            >
              {loading ? 'Updating Password...' : 'Save New Password'}
            </button>
          </form>
        </div>

        {/* Customer Address Book & Corporate Settings */}
        {user.role === 'CUSTOMER' && (
          <div className="md:col-span-12 bg-[var(--surface)] p-6 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-4">
            <div className="flex items-center gap-2 pb-2 border-b border-[var(--border)]/60">
              <MapPin className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="font-mono font-bold text-[var(--ink)] text-xs uppercase tracking-wider">Customer Address Book & Billing Profile</h3>
            </div>

            {profileError && (
              <div className="p-3 rounded-xl bg-rose-50/80 border border-rose-300 flex items-center gap-2 text-xs text-rose-800">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                <span>{profileError}</span>
              </div>
            )}

            {profileSuccess && (
              <div className="p-3 rounded-xl bg-emerald-50/80 border border-emerald-300 flex items-center gap-2 text-xs text-emerald-800">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                <span>{profileSuccess}</span>
              </div>
            )}

            <form onSubmit={handleProfileSubmit} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Company / Business Name</label>
                  <input
                    type="text"
                    value={profileData.company_name}
                    onChange={(e) => setProfileData({ ...profileData, company_name: e.target.value })}
                    placeholder="e.g. Apex Logistical Solutions LLP"
                    className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs text-[var(--ink)]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">GST Identification Number (GSTIN)</label>
                  <input
                    type="text"
                    value={profileData.gst_number}
                    onChange={(e) => setProfileData({ ...profileData, gst_number: e.target.value })}
                    placeholder="e.g. 27AAAAA0000A1Z5"
                    className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs font-mono uppercase text-[var(--ink)]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Default Pickup Address</label>
                <textarea
                  rows={2}
                  value={profileData.default_pickup_address}
                  onChange={(e) => setProfileData({ ...profileData, default_pickup_address: e.target.value })}
                  placeholder="Primary warehouse or doorstep pickup address for pre-filling booking forms..."
                  className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs text-[var(--ink)]"
                />
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Default Delivery / Return Address</label>
                <textarea
                  rows={2}
                  value={profileData.default_delivery_address}
                  onChange={(e) => setProfileData({ ...profileData, default_delivery_address: e.target.value })}
                  placeholder="Primary destination or return address..."
                  className="w-full px-3 py-2 border border-[var(--border)] bg-[var(--bg)]/50 rounded-xl text-xs text-[var(--ink)]"
                />
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="submit"
                  disabled={profileLoading}
                  className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs shadow-xs transition-transform active:translate-y-0.5 inline-flex items-center gap-2"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{profileLoading ? 'Saving Address Book...' : 'Save Customer Details'}</span>
                </button>
              </div>
            </form>
          </div>
        )}
      </div>

      <GpfdPolicySettingsPanel />
    </div>
  );
};

