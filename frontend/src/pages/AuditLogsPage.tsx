import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { FileText } from 'lucide-react';
import { centralizedApi } from '../api';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';

export const AuditLogsPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [logs, setLogs] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [resourceFilter, setResourceFilter] = useState(searchParams.get('resource_type') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: '',
    city: '',
  });
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(filters.search);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [filters.search]);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    const nextParams = new URLSearchParams();
    if (debouncedSearch) nextParams.set('search', debouncedSearch);
    if (filters.company_id) nextParams.set('company_id', filters.company_id);
    if (resourceFilter) nextParams.set('resource_type', resourceFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const res = await centralizedApi.listAuditLogs({
        company_id: filters.company_id ? Number(filters.company_id) : undefined,
        resource_type: resourceFilter || undefined,
        search: debouncedSearch || undefined,
        page,
        page_size: pageSize,
      });
      setLogs(res.items || []);
      setTotal(res.total || 0);
    } catch {
      setLogs([]);
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, filters.company_id, resourceFilter, page, pageSize, setSearchParams]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <div className="space-y-5 lf-panel-enter">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2">
          <FileText className="w-5 h-5 text-[#1558C9]" />
          <span>Audit Logs</span>
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Append-only governance, user access revocation, onboarding, transfer, and financial settlement trail.
        </p>
      </div>

      <CentralizedFilterBar
        values={filters}
        onChange={(next) => {
          setFilters(next);
          setPage(1);
        }}
        totalCount={total}
        searchPlaceholder="Search action, actor email, resource ID, or details..."
        onClearExtra={() => setResourceFilter('')}
        extraFilters={
          <select
            aria-label="Filter by resource type"
            value={resourceFilter}
            onChange={(e) => {
              setResourceFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800"
          >
            <option value="">All Resource Types</option>
            <option value="USER">User / Access</option>
            <option value="COMPANY">Company</option>
            <option value="ORGANIZATION">Organization Onboarding</option>
            <option value="PARTNER_AGREEMENT">Partner Agreement</option>
            <option value="PARTNER_SETTLEMENT">Partner Settlement</option>
            <option value="PARCEL">Parcel / Custody</option>
          </select>
        }
      />

      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-12 rounded-xl border border-slate-200 lf-skeleton" />
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Timestamp</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Resource</TableHead>
                <TableHead>Company</TableHead>
                <TableHead>Actor</TableHead>
                <TableHead>Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {logs.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} className="text-center py-8 text-slate-500 text-xs">
                    No audit records matched your current filters.
                  </TableCell>
                </TableRow>
              ) : (
                logs.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell className="font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {row.created_at ? new Date(row.created_at).toLocaleString() : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs font-semibold text-slate-900">
                      {row.action}
                    </TableCell>
                    <TableCell className="text-xs text-slate-700">
                      {row.resource_type} #{row.resource_id || '—'}
                    </TableCell>
                    <TableCell className="text-xs text-slate-600">{row.company_name}</TableCell>
                    <TableCell className="text-xs">
                      <div className="font-mono text-[11px] text-slate-700">{row.actor_email || 'System'}</div>
                      <div className="text-[10px] text-slate-400">{row.actor_role || ''}</div>
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-slate-600 max-w-[260px] truncate">
                      {row.details || '—'}
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>

          <PaginationBar
            page={page}
            pageSize={pageSize}
            total={total}
            onPageChange={setPage}
            onPageSizeChange={(n) => {
              setPageSize(n);
              setPage(1);
            }}
          />
        </div>
      )}
    </div>
  );
};
