import React, { useEffect, useState } from 'react';
import { Filter, Search, X } from 'lucide-react';
import { centralizedApi } from '../../api';
import { useAuth } from '../../contexts/AuthContext';

export interface CentralizedFilterValues {
  search: string;
  company_id: string;
  district: string;
  city: string;
  branch_id?: string;
  hub_id?: string;
}

interface CentralizedFilterBarProps {
  values: CentralizedFilterValues;
  onChange: (next: CentralizedFilterValues) => void;
  totalCount?: number;
  searchPlaceholder?: string;
  showBranch?: boolean;
  showHub?: boolean;
  extraFilters?: React.ReactNode;
  onClearExtra?: () => void;
}

export const CentralizedFilterBar: React.FC<CentralizedFilterBarProps> = ({
  values,
  onChange,
  totalCount,
  searchPlaceholder = 'Search records...',
  showBranch = false,
  showHub = false,
  extraFilters,
  onClearExtra,
}) => {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';
  const [options, setOptions] = useState<{
    companies: any[];
    districts: Array<{ name: string; branch_count: number; hub_count: number }>;
    cities: string[];
    branches: any[];
    hubs: any[];
  }>({
    companies: [],
    districts: [],
    cities: [],
    branches: [],
    hubs: [],
  });

  useEffect(() => {
    let cancelled = false;
    centralizedApi
      .getFilterOptions({
        company_id: values.company_id ? Number(values.company_id) : undefined,
        district: values.district || undefined,
        city: values.city || undefined,
      })
      .then((res) => {
        if (!cancelled) {
          setOptions({
            companies: res.companies || [],
            districts: res.districts || [],
            cities: res.cities || [],
            branches: res.branches || [],
            hubs: res.hubs || [],
          });
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [values.company_id, values.district, values.city]);

  const handleCompanyChange = (company_id: string) => {
    onChange({
      ...values,
      company_id,
      city: '',
      branch_id: '',
      hub_id: '',
    });
  };

  const handleDistrictChange = (district: string) => {
    onChange({
      ...values,
      district,
      city: '',
      branch_id: '',
      hub_id: '',
    });
  };

  const handleCityChange = (city: string) => {
    onChange({
      ...values,
      city,
      branch_id: '',
      hub_id: '',
    });
  };

  const hasFilters = Boolean(
    values.search ||
      values.company_id ||
      values.district ||
      values.city ||
      values.branch_id ||
      values.hub_id,
  );

  return (
    <div className="bg-white p-4 rounded-2xl border border-slate-200 shadow-2xs space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-700">
          <Filter className="w-3.5 h-3.5 text-[#1558C9]" />
          <span>Centralized Filters</span>
          {typeof totalCount === 'number' && (
            <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono text-[11px]">
              {totalCount.toLocaleString()} authorized
            </span>
          )}
        </div>
        {hasFilters && (
          <button
            type="button"
            onClick={() => {
              onChange({
                search: '',
                company_id: '',
                district: '',
                city: '',
                branch_id: '',
                hub_id: '',
              });
              onClearExtra?.();
            }}
            className="text-xs font-medium text-[#1558C9] hover:underline flex items-center gap-1 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
            Clear Filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6 gap-2.5">
        <div className="relative sm:col-span-2">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            aria-label="Filter search input"
            value={values.search}
            onChange={(e) => onChange({ ...values, search: e.target.value })}
            placeholder={searchPlaceholder}
            className="w-full pl-8 pr-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:bg-white focus:border-[#1558C9]"
          />
        </div>

        {isSuperAdmin && (
          <select
            aria-label="Filter by company"
            value={values.company_id}
            onChange={(e) => handleCompanyChange(e.target.value)}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 focus:outline-none focus:border-[#1558C9]"
          >
            <option value="">All Companies</option>
            {options.companies.map((c) => (
              <option key={c.id} value={String(c.id)}>
                {c.name}
              </option>
            ))}
          </select>
        )}

        <select
          aria-label="Filter by district"
          value={values.district}
          onChange={(e) => handleDistrictChange(e.target.value)}
          className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 focus:outline-none focus:border-[#1558C9]"
        >
          <option value="">All 38 Districts</option>
          {options.districts.map((d) => (
            <option key={d.name} value={d.name}>
              {d.name}
              {d.branch_count + d.hub_count > 0 ? ` (${d.branch_count + d.hub_count})` : ''}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by city"
          value={values.city}
          onChange={(e) => handleCityChange(e.target.value)}
          className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 focus:outline-none focus:border-[#1558C9]"
        >
          <option value="">All Cities</option>
          {options.cities.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        {showHub && (
          <select
            aria-label="Filter by hub"
            value={values.hub_id || ''}
            onChange={(e) => onChange({ ...values, hub_id: e.target.value })}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 focus:outline-none focus:border-[#1558C9]"
          >
            <option value="">All Branch Hubs</option>
            {options.hubs.map((h) => (
              <option key={h.id} value={String(h.id)}>
                {h.branch_name}
              </option>
            ))}
          </select>
        )}

        {showBranch && (
          <select
            aria-label="Filter by branch"
            value={values.branch_id || ''}
            onChange={(e) => onChange({ ...values, branch_id: e.target.value })}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 focus:outline-none focus:border-[#1558C9]"
          >
            <option value="">All Branches</option>
            {options.branches.map((b) => (
              <option key={b.id} value={String(b.id)}>
                {b.branch_name} ({b.city})
              </option>
            ))}
          </select>
        )}

        {extraFilters}
      </div>
    </div>
  );
};
