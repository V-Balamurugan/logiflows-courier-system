import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Building2,
  Crosshair,
  MapPin,
  Navigation,
  Plus,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';
import { geographyApi, tnCompaniesApi } from '../api';
import { TamilNaduMap } from '../components/TamilNaduMap';
import { useAuth } from '../contexts/AuthContext';
import {
  LogisticsCompany,
  PaginatedCompaniesResponse,
  TamilNaduStatsResponse,
} from '../types';

export const LogisticsCompaniesPage: React.FC = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const canVerify =
    user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN' || user?.role === 'BRANCH_MANAGER';

  const [stats, setStats] = useState<TamilNaduStatsResponse | null>(null);
  const [directory, setDirectory] = useState<PaginatedCompaniesResponse | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);

  const [searchText, setSearchText] = useState('');
  const [debouncedQ, setDebouncedQ] = useState('');
  const [cityFilter, setCityFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [page, setPage] = useState(1);

  const [detailCompany, setDetailCompany] = useState<LogisticsCompany | null>(null);
  const [pinPickingMode, setPinPickingMode] = useState(false);
  const [verifyLat, setVerifyLat] = useState('');
  const [verifyLng, setVerifyLng] = useState('');
  const [verifyLabel, setVerifyLabel] = useState('');
  const [savingPin, setSavingPin] = useState(false);

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedQ(searchText);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [searchText]);

  useEffect(() => {
    tnCompaniesApi.getStats().then(setStats).catch(() => {});
    geographyApi.getTamilNaduBoundary?.().then(setBoundaryGeoJson).catch(() => {});
  }, []);

  const fetchCompanies = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const resp = await tnCompaniesApi.list({
        q: debouncedQ || undefined,
        city: cityFilter || undefined,
        service_category: categoryFilter || undefined,
        page,
        page_size: 25,
      });
      setDirectory(resp);
    } catch {
      setErrorMsg('Failed to load Tamil Nadu logistics companies.');
    } finally {
      setLoading(false);
    }
  }, [debouncedQ, cityFilter, categoryFilter, page]);

  useEffect(() => {
    fetchCompanies();
  }, [fetchCompanies]);

  const openDetails = (c: LogisticsCompany) => {
    setDetailCompany(c);
    setVerifyLat(String(c.effective_latitude));
    setVerifyLng(String(c.effective_longitude));
    setVerifyLabel(c.operational_label || '');
    setPinPickingMode(false);
  };

  const handleVerifyPin = async () => {
    if (!detailCompany) return;
    const lat = Number(verifyLat);
    const lng = Number(verifyLng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      setErrorMsg('Provide valid coordinates inside Tamil Nadu.');
      return;
    }
    setSavingPin(true);
    setErrorMsg(null);
    try {
      const updated = await tnCompaniesApi.verifyLocation(detailCompany.cin, {
        latitude: lat,
        longitude: lng,
        operational_label: verifyLabel.trim() || undefined,
        verification_status: 'VERIFIED',
        coordinate_source: 'MANUAL_MAP_PIN',
        confidence: 1.0,
      });
      setDetailCompany(updated);
      setPinPickingMode(false);
      setBannerMsg(`Verified operational location for ${updated.company_name}.`);
      fetchCompanies();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Coordinates rejected outside Tamil Nadu.');
    } finally {
      setSavingPin(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 flex items-center gap-2">
            <Building2 className="w-5 h-5 text-blue-600" />
            Tamil Nadu Logistics Companies
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {stats
              ? `${(stats.total_companies ?? 0).toLocaleString('en-IN')} companies across ${stats.cities_count ?? 0} cities (${stats.verified_gps_count ?? 0} verified · ${(stats.demo_gps_count ?? 0).toLocaleString('en-IN')} regional estimates)`
              : 'Loading dataset summary…'}
          </p>
        </div>
      </div>

      {errorMsg && (
        <div role="alert" className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">
          {errorMsg}
        </div>
      )}
      {bannerMsg && (
        <div className="p-3 rounded-lg bg-green-50 border border-green-200 text-green-700 text-xs flex justify-between">
          <span>{bannerMsg}</span>
          <button type="button" onClick={() => setBannerMsg(null)} className="underline cursor-pointer">
            OK
          </button>
        </div>
      )}

      {/* Search & Filters */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 grid grid-cols-1 md:grid-cols-12 gap-3">
        <div className="md:col-span-6 relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Search company name, CIN, address, district, or PIN"
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-blue-500"
          />
        </div>

        <div className="md:col-span-3">
          <select
            aria-label="Filter by city or district"
            value={cityFilter}
            onChange={(e) => {
              setCityFilter(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs"
          >
            <option value="">All Cities / Districts</option>
            {stats?.cities.map((c) => (
              <option key={c.city} value={c.city}>
                {c.city} ({c.count})
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-3">
          <select
            aria-label="Filter by service category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs"
          >
            <option value="">All Categories</option>
            {stats?.categories.map((cat) => (
              <option key={cat.category} value={cat.category}>
                {cat.category} ({cat.count})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Paginated Directory Table */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 font-medium">
                <th className="py-2.5 px-4">Company Name &amp; CIN</th>
                <th className="py-2.5 px-4">Address</th>
                <th className="py-2.5 px-4">City / PIN</th>
                <th className="py-2.5 px-4">Category</th>
                <th className="py-2.5 px-4">Verification</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    Loading companies…
                  </td>
                </tr>
              ) : !directory || directory.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    No Tamil Nadu logistics companies matched the current filter.
                  </td>
                </tr>
              ) : (
                directory.items.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-4 max-w-[230px]">
                      <p className="font-semibold text-slate-900 truncate">{c.company_name}</p>
                      <p className="font-mono text-[11px] text-slate-500">{c.cin}</p>
                    </td>
                    <td className="py-2.5 px-4 max-w-[260px] text-slate-600 truncate">
                      {c.registered_address}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-slate-700">
                      <div>{c.demo_city}</div>
                      <div className="text-slate-500">PIN {c.pincode}</div>
                    </td>
                    <td className="py-2.5 px-4">
                      <span className="px-2 py-0.5 rounded-full text-[11px] bg-blue-50 text-blue-700 font-medium">
                        {c.service_category}
                      </span>
                    </td>
                    <td className="py-2.5 px-4">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          c.verification_status === 'VERIFIED'
                            ? 'bg-green-50 text-green-700'
                            : c.is_fallback_location
                            ? 'bg-red-50 text-red-700'
                            : 'bg-amber-50 text-amber-700'
                        }`}
                      >
                        {c.verification_status === 'VERIFIED'
                          ? 'Verified'
                          : c.is_fallback_location
                          ? 'Unverified Fallback'
                          : 'Demo GPS Location'}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <div className="inline-flex flex-wrap justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => openDetails(c)}
                          className="px-2.5 py-1 rounded border border-slate-200 hover:bg-slate-100 text-[11px] font-medium cursor-pointer"
                        >
                          <MapPin className="w-3 h-3 inline mr-0.5" />
                          View on Map
                        </button>
                        <button
                          type="button"
                          onClick={() => navigate(`/route-planner?originCin=${c.cin}`)}
                          className="px-2.5 py-1 rounded bg-blue-600 text-white text-[11px] font-medium cursor-pointer"
                        >
                          Origin
                        </button>
                        <button
                          type="button"
                          onClick={() => navigate(`/route-planner?destCin=${c.cin}`)}
                          className="px-2.5 py-1 rounded bg-slate-800 text-white text-[11px] font-medium cursor-pointer"
                        >
                          Dest
                        </button>
                        <button
                          type="button"
                          onClick={() => navigate(`/route-planner?stopCins=${c.cin}`)}
                          className="px-2.5 py-1 rounded bg-green-600 text-white text-[11px] font-medium cursor-pointer"
                        >
                          <Plus className="w-3 h-3 inline" /> Stop
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="px-4 py-3 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
          <span>
            Showing page {directory?.page ?? 1} of {directory?.total_pages ?? 1} (
            {directory?.total.toLocaleString('en-IN') ?? 0} total)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={!directory || directory.page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1 rounded border border-slate-200 disabled:opacity-40 cursor-pointer"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={!directory || directory.page >= directory.total_pages}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1 rounded border border-slate-200 disabled:opacity-40 cursor-pointer"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {/* Company Details & Map Verification Drawer */}
      {detailCompany && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
          <div className="w-full max-w-lg bg-white h-full overflow-y-auto p-5 space-y-4 shadow-xl">
            <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {detailCompany.company_name}
                </h2>
                <p className="font-mono text-xs text-slate-500">{detailCompany.cin}</p>
              </div>
              <button
                type="button"
                aria-label="Close company details"
                onClick={() => {
                  setDetailCompany(null);
                  setPinPickingMode(false);
                }}
                className="p-1.5 rounded-lg hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <TamilNaduMap
              boundaryGeoJson={boundaryGeoJson}
              companies={[detailCompany]}
              selectedCompany={detailCompany}
              pinPickingMode={pinPickingMode}
              onMapClickCoords={(lat, lng) => {
                if (pinPickingMode) {
                  setVerifyLat(lat.toFixed(6));
                  setVerifyLng(lng.toFixed(6));
                  setPinPickingMode(false);
                }
              }}
              heightClassName="h-64"
            />

            <div className="space-y-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div>
                <span className="font-semibold">Address:</span> {detailCompany.registered_address}
              </div>
              <div>
                <span className="font-semibold">District / City / PIN:</span>{' '}
                {detailCompany.district || detailCompany.demo_city} · PIN {detailCompany.pincode}
              </div>
              <div className="font-mono">
                Original Coords: {detailCompany.latitude.toFixed(4)},{' '}
                {detailCompany.longitude.toFixed(4)}
              </div>
              <div className="font-mono">
                Operational Coords:{' '}
                {detailCompany.resolved_latitude != null
                  ? `${detailCompany.resolved_latitude.toFixed(4)}, ${detailCompany.resolved_longitude?.toFixed(4)} (${detailCompany.operational_label || 'Verified'})`
                  : 'Using Regional Estimate'}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => navigate(`/route-planner?originCin=${detailCompany.cin}`)}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium cursor-pointer"
              >
                <Navigation className="w-3.5 h-3.5 inline mr-1" />
                Use as Origin
              </button>
              <button
                type="button"
                onClick={() => navigate(`/route-planner?destCin=${detailCompany.cin}`)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-white text-xs font-medium cursor-pointer"
              >
                Use as Destination
              </button>
            </div>

            {canVerify && (
              <div className="pt-3 border-t border-slate-200 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900 flex items-center gap-1">
                    <ShieldCheck className="w-4 h-4 text-green-600" />
                    Verify Operational Pin
                  </span>
                  <button
                    type="button"
                    onClick={() => setPinPickingMode((v) => !v)}
                    className="px-2.5 py-1 rounded bg-blue-50 text-blue-700 font-medium cursor-pointer"
                  >
                    <Crosshair className="w-3 h-3 inline mr-1" />
                    {pinPickingMode ? 'Cancel Pick' : 'Pick Pin on Map'}
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={verifyLat}
                    onChange={(e) => setVerifyLat(e.target.value)}
                    placeholder="Latitude"
                    className="px-2.5 py-1.5 rounded border border-slate-200 font-mono"
                  />
                  <input
                    type="text"
                    value={verifyLng}
                    onChange={(e) => setVerifyLng(e.target.value)}
                    placeholder="Longitude"
                    className="px-2.5 py-1.5 rounded border border-slate-200 font-mono"
                  />
                </div>
                <input
                  type="text"
                  value={verifyLabel}
                  onChange={(e) => setVerifyLabel(e.target.value)}
                  placeholder="Operational Hub / Warehouse Label"
                  className="w-full px-2.5 py-1.5 rounded border border-slate-200"
                />
                <button
                  type="button"
                  disabled={savingPin}
                  onClick={handleVerifyPin}
                  className="w-full py-2 rounded-lg bg-green-600 hover:bg-green-700 text-white font-semibold cursor-pointer"
                >
                  {savingPin ? 'Saving…' : 'Confirm & Save Verified Location'}
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
