import React, { useCallback, useEffect, useState } from 'react';
import { Calendar, Clock, RefreshCw, ShieldAlert, Truck, Wrench } from 'lucide-react';
import { fleetApi, slaApi, vehicleApi, workforceApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const WorkforceFleetSlaPage: React.FC = () => {
  const { user } = useAuth();
  const isManager = ['SUPER_ADMIN', 'ORG_ADMIN', 'BRANCH_MANAGER'].includes(user?.role || '');

  const [tab, setTab] = useState<'workforce' | 'fleet' | 'sla'>('workforce');
  const [shifts, setShifts] = useState<any[]>([]);
  const [leaves, setLeaves] = useState<any[]>([]);
  const [maintenance, setMaintenance] = useState<any[]>([]);
  const [breakdowns, setBreakdowns] = useState<any[]>([]);
  const [vehicles, setVehicles] = useState<any[]>([]);
  const [slaPerf, setSlaPerf] = useState<any>(null);
  const [violations, setViolations] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [leaveForm, setLeaveForm] = useState({
    leave_type: 'CASUAL' as 'CASUAL' | 'SICK' | 'EMERGENCY' | 'ANNUAL',
    start_date: new Date().toISOString().slice(0, 10),
    end_date: new Date().toISOString().slice(0, 10),
    reason: '',
  });
  const [maintForm, setMaintForm] = useState({
    vehicle_id: '',
    maintenance_type: 'ROUTINE_SERVICE',
    scheduled_date: new Date().toISOString().slice(0, 10),
    status: 'IN_PROGRESS',
    notes: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [shRes, lvRes, mRes, bRes, vRes, perfRes, violRes] = await Promise.all([
        workforceApi.listShifts().catch(() => []),
        workforceApi.listLeaves().catch(() => []),
        fleetApi.listMaintenance().catch(() => []),
        fleetApi.listBreakdowns().catch(() => []),
        vehicleApi.list().catch(() => []),
        slaApi.getPerformance().catch(() => null),
        slaApi.listViolations().catch(() => []),
      ]);
      setShifts(shRes || []);
      setLeaves(lvRes || []);
      setMaintenance(mRes || []);
      setBreakdowns(bRes || []);
      setVehicles(vRes || []);
      setSlaPerf(perfRes);
      setViolations(violRes || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load workforce/fleet/SLA data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleRequestLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);
    try {
      await workforceApi.requestLeave(leaveForm);
      setBanner('Leave request submitted.');
      setLeaveForm((f) => ({ ...f, reason: '' }));
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit leave request.');
    }
  };

  const handleScheduleMaintenance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!maintForm.vehicle_id) return;
    setError(null);
    setBanner(null);
    try {
      await fleetApi.scheduleMaintenance({
        vehicle_id: Number(maintForm.vehicle_id),
        maintenance_type: maintForm.maintenance_type,
        scheduled_date: maintForm.scheduled_date,
        status: maintForm.status,
        notes: maintForm.notes || undefined,
      });
      setBanner('Vehicle maintenance record saved.');
      setMaintForm((f) => ({ ...f, notes: '' }));
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to save maintenance record.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Workforce Shifts, Fleet Maintenance & SLA Compliance"
        subtitle="Manage employee leaves & working shifts, vehicle preventative maintenance & emergency breakdown replacement, and SLA compliance metrics."
        actions={
          <button
            type="button"
            onClick={() => loadData()}
            className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      {banner && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{banner}</div>}
      {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>}

      <div className="flex flex-wrap gap-2">
        {[
          { id: 'workforce', label: `Shifts & Leaves (${leaves.length})`, icon: Calendar },
          { id: 'fleet', label: `Vehicle Maintenance & Breakdowns (${maintenance.length})`, icon: Wrench },
          { id: 'sla', label: `SLA Monitoring (${violations.length})`, icon: ShieldAlert },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer ${
              tab === t.id ? 'bg-[#030407] text-[#D4FF24]' : 'bg-white border border-slate-200 text-slate-700'
            }`}
          >
            <t.icon className="w-3.5 h-3.5" />
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'workforce' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
          <form onSubmit={handleRequestLeave} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#1558C9]" />
              Apply for Leave
            </h2>
            <p className="text-slate-500">Approved leaves automatically exclude the employee from automatic &amp; manual dispatch assignments.</p>
            <div className="grid grid-cols-3 gap-2">
              <select
                value={leaveForm.leave_type}
                onChange={(e) => setLeaveForm({ ...leaveForm, leave_type: e.target.value as any })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              >
                <option value="CASUAL">Casual</option>
                <option value="SICK">Sick</option>
                <option value="EMERGENCY">Emergency</option>
                <option value="ANNUAL">Annual</option>
              </select>
              <input
                type="date"
                required
                value={leaveForm.start_date}
                onChange={(e) => setLeaveForm({ ...leaveForm, start_date: e.target.value })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              />
              <input
                type="date"
                required
                value={leaveForm.end_date}
                onChange={(e) => setLeaveForm({ ...leaveForm, end_date: e.target.value })}
                className="px-2.5 py-2 rounded-xl border border-slate-200"
              />
            </div>
            <textarea
              required
              minLength={3}
              rows={2}
              value={leaveForm.reason}
              onChange={(e) => setLeaveForm({ ...leaveForm, reason: e.target.value })}
              placeholder="Leave reason"
              className="w-full px-3 py-2 rounded-xl border border-slate-200"
            />
            <button type="submit" className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold cursor-pointer">
              Submit Leave Application
            </button>

            <div className="pt-3 border-t border-slate-100 space-y-1.5">
              <p className="font-bold text-slate-800">Active Shifts ({shifts.length})</p>
              {shifts.slice(0, 6).map((s) => (
                <div key={s.id} className="px-3 py-1.5 rounded-lg bg-slate-50 flex justify-between">
                  <span>Emp #{s.employee_id} · {s.shift_date} ({s.shift_name})</span>
                  <span className="font-mono">{s.start_time} - {s.end_time}</span>
                </div>
              ))}
            </div>
          </form>

          <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5">
            <h2 className="text-sm font-bold text-slate-900">Leave Requests</h2>
            {leaves.map((lv) => (
              <div key={lv.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50 flex items-center justify-between gap-2">
                <div>
                  <p className="font-bold text-slate-900">
                    Emp #{lv.employee_id} · {lv.leave_type} ({lv.start_date} to {lv.end_date})
                  </p>
                  <p className="text-slate-600">{lv.reason} · Status: <strong>{lv.status}</strong></p>
                </div>
                {isManager && lv.status === 'PENDING' && (
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => workforceApi.reviewLeave(lv.id, { decision: 'APPROVE' }).then(loadData)}
                      className="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold cursor-pointer"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => workforceApi.reviewLeave(lv.id, { decision: 'REJECT' }).then(loadData)}
                      className="px-2.5 py-1 rounded bg-rose-600 text-white font-semibold cursor-pointer"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'fleet' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
          {isManager && (
            <form onSubmit={handleScheduleMaintenance} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <Truck className="w-4 h-4 text-[#1558C9]" />
                Schedule / Log Vehicle Maintenance
              </h2>
              <select
                required
                value={maintForm.vehicle_id}
                onChange={(e) => setMaintForm({ ...maintForm, vehicle_id: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-200"
              >
                <option value="">Select vehicle...</option>
                {vehicles.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_number} · {v.vehicle_type} ({v.status})
                  </option>
                ))}
              </select>
              <div className="grid grid-cols-3 gap-2">
                <select
                  value={maintForm.maintenance_type}
                  onChange={(e) => setMaintForm({ ...maintForm, maintenance_type: e.target.value })}
                  className="px-2.5 py-2 rounded-xl border border-slate-200"
                >
                  <option value="ROUTINE_SERVICE">Routine Service</option>
                  <option value="BRAKE_INSPECTION">Brake Inspection</option>
                  <option value="TIRE_CHANGE">Tire Change</option>
                  <option value="ENGINE_REPAIR">Engine Repair</option>
                </select>
                <input
                  type="date"
                  value={maintForm.scheduled_date}
                  onChange={(e) => setMaintForm({ ...maintForm, scheduled_date: e.target.value })}
                  className="px-2.5 py-2 rounded-xl border border-slate-200"
                />
                <select
                  value={maintForm.status}
                  onChange={(e) => setMaintForm({ ...maintForm, status: e.target.value })}
                  className="px-2.5 py-2 rounded-xl border border-slate-200"
                >
                  <option value="SCHEDULED">Scheduled</option>
                  <option value="IN_PROGRESS">In Maintenance Now</option>
                  <option value="COMPLETED">Completed</option>
                </select>
              </div>
              <input
                value={maintForm.notes}
                onChange={(e) => setMaintForm({ ...maintForm, notes: e.target.value })}
                placeholder="Workshop notes"
                className="w-full px-3 py-2 rounded-xl border border-slate-200"
              />
              <button type="submit" className="px-4 py-2 rounded-xl bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer">
                Save Maintenance Record
              </button>
            </form>
          )}

          <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5">
            <h2 className="text-sm font-bold text-slate-900">Maintenance &amp; Breakdown Logs</h2>
            {maintenance.map((m) => (
              <div key={m.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50 flex justify-between items-center gap-2">
                <div>
                  <p className="font-mono font-bold text-slate-900">{m.vehicle_number || `Veh #${m.vehicle_id}`} · {m.maintenance_type}</p>
                  <p className="text-slate-600">{m.scheduled_date} · Status: <strong>{m.status}</strong></p>
                </div>
                {isManager && m.status !== 'COMPLETED' && (
                  <button
                    type="button"
                    onClick={() => fleetApi.updateMaintenanceStatus(m.id, 'COMPLETED').then(loadData)}
                    className="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold cursor-pointer"
                  >
                    Mark Completed
                  </button>
                )}
              </div>
            ))}
            {breakdowns.map((b) => (
              <div key={b.id} className="p-3 rounded-xl border border-rose-200 bg-rose-50/50">
                <p className="font-bold text-rose-900">Breakdown Veh #{b.vehicle_id} ({b.status})</p>
                <p className="text-rose-800">{b.description}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'sla' && (
        <div className="space-y-4 text-xs">
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="bg-white border border-slate-200 rounded-xl p-3">
              <p className="text-slate-500">Total Shipments</p>
              <p className="text-lg font-bold text-slate-900">{slaPerf?.total_shipments ?? 0}</p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-3">
              <p className="text-slate-500">On-Time Delivery Rate</p>
              <p className="text-lg font-bold text-emerald-700">
                {slaPerf?.on_time_delivery_rate_pct != null ? `${slaPerf.on_time_delivery_rate_pct}%` : 'N/A'}
              </p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-3">
              <p className="text-slate-500">Avg Duration</p>
              <p className="text-lg font-bold text-slate-900">
                {slaPerf?.avg_delivery_duration_hours != null ? `${slaPerf.avg_delivery_duration_hours} hrs` : 'N/A'}
              </p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-3">
              <p className="text-slate-500">Failed Delivery Rate</p>
              <p className="text-lg font-bold text-rose-700">{slaPerf?.failed_delivery_rate_pct ?? 0}%</p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-3">
              <p className="text-slate-500">Open SLA Violations</p>
              <p className="text-lg font-bold text-rose-700">{slaPerf?.open_sla_violations ?? 0}</p>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
            <div className="flex justify-between items-center">
              <h2 className="text-sm font-bold text-slate-900">SLA Breaches &amp; Escalations</h2>
              {isManager && (
                <button
                  type="button"
                  onClick={() => slaApi.evaluate().then(loadData)}
                  className="px-3.5 py-2 rounded-xl bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer"
                >
                  Run Live SLA Breach Scan
                </button>
              )}
            </div>
            {violations.map((v) => (
              <div key={v.id} className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex justify-between items-center gap-2">
                <div>
                  <p className="font-bold text-slate-900">
                    Stage: {v.stage_name} · Delay {v.delay_minutes} min ({v.severity})
                  </p>
                  <p className="text-slate-600">{v.delay_reason} · Status: <strong>{v.status}</strong></p>
                </div>
                {isManager && v.status !== 'RESOLVED' && (
                  <button
                    type="button"
                    onClick={() => slaApi.resolveViolation(v.id, 'Reviewed by dispatch supervisor').then(loadData)}
                    className="px-3 py-1.5 rounded-lg bg-[#1558C9] text-white font-semibold cursor-pointer"
                  >
                    Resolve
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
