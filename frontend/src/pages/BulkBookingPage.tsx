import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Download, FileSpreadsheet, Printer, Upload } from 'lucide-react';
import { bulkBookingApi } from '../api';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const BulkBookingPage: React.FC = () => {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [jobs, setJobs] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    try {
      const list = await bulkBookingApi.listJobs();
      setJobs(list || []);
    } catch {
      setJobs([]);
    }
  }, []);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const handlePreview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await bulkBookingApi.previewUpload(file);
      setPreview(res);
      setBanner(`Validated ${res.total_rows} rows: ${res.valid_rows} ready, ${res.invalid_rows} failed validation.`);
      await loadJobs();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to validate bulk upload.');
    } finally {
      setBusy(false);
    }
  };

  const handleCommit = async () => {
    if (!preview?.job_code) return;
    setBusy(true);
    setError(null);
    try {
      const res = await bulkBookingApi.commitJob(preview.job_code);
      setPreview(res);
      setBanner(`Booked ${res.created_count} parcels cleanly (${res.failed_count} failed rows isolated).`);
      await loadJobs();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to commit bulk parcel job.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bulk CSV & Excel Parcel Booking"
        subtitle="Download verified templates, validate Virudhunagar serviceability and quotes per row before booking, and print consolidated shipping labels."
        actions={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => bulkBookingApi.downloadTemplate('csv')}
              className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              CSV Template
            </button>
            <button
              type="button"
              onClick={() => bulkBookingApi.downloadTemplate('xlsx')}
              className="px-3.5 py-2 rounded-xl bg-[#030407] text-[#D4FF24] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              Excel (.xlsx) Template
            </button>
          </div>
        }
      />

      {banner && <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">{banner}</div>}
      {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>}

      <form onSubmit={handlePreview} className="bg-white border border-slate-200 rounded-2xl p-5 flex flex-wrap items-center gap-4 text-xs">
        <input
          type="file"
          accept=".csv,.xlsx"
          onChange={(e) => setFile(e.target.files?.[0] || null)}
          className="text-xs"
        />
        <button
          type="submit"
          disabled={!file || busy}
          className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
        >
          <Upload className="w-3.5 h-3.5" />
          {busy ? 'Processing...' : 'Validate & Quote Preview'}
        </button>
        {preview?.job_code && preview.valid_rows > 0 && preview.status === 'PREVIEWED' && (
          <button
            type="button"
            disabled={busy}
            onClick={handleCommit}
            className="px-4 py-2 rounded-xl bg-emerald-600 text-white font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            Commit {preview.valid_rows} Valid Bookings
          </button>
        )}
      </form>

      {preview?.rows && (
        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2 text-xs">
          <div className="flex justify-between items-center">
            <h2 className="text-sm font-bold text-slate-900">Job Preview: {preview.job_code} ({preview.status})</h2>
            {preview.created_count > 0 && (
              <button
                type="button"
                onClick={() => bulkBookingApi.downloadJobLabels(preview.job_code, 'a4')}
                className="px-3 py-1.5 rounded-lg bg-[#030407] text-[#D4FF24] font-semibold inline-flex items-center gap-1.5 cursor-pointer"
              >
                <Printer className="w-3.5 h-3.5" />
                Download All Labels (PDF)
              </button>
            )}
          </div>
          {preview.rows.map((r: any) => (
            <div key={r.row_number} className="p-2.5 rounded-lg border border-slate-100 bg-slate-50 flex justify-between gap-2">
              <span>
                Row #{r.row_number} · <strong>{r.status}</strong> {r.tracking_number ? `(${r.tracking_number})` : ''}
              </span>
              <span className={r.error_message ? 'text-rose-700' : 'text-slate-600'}>
                {r.error_message || `Quoted INR ${r.quoted_total_inr}`}
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2 text-xs">
        <h2 className="text-sm font-bold text-slate-900">Bulk Import History ({jobs.length})</h2>
        {jobs.map((j) => (
          <div key={j.job_code} className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex flex-wrap justify-between items-center gap-2">
            <span>
              <strong className="font-mono">{j.job_code}</strong> · {j.file_name} · Created {j.created_count}/{j.total_rows} ({j.status})
            </span>
            {j.created_count > 0 && (
              <button
                type="button"
                onClick={() => bulkBookingApi.downloadJobLabels(j.job_code, 'thermal')}
                className="px-3 py-1 rounded bg-white border border-slate-200 font-semibold cursor-pointer"
              >
                4x6 Thermal Labels
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
