import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  Building2,
  Crosshair,
  Edit3,
  MapPin,
  Navigation,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { centralizedApi, ecosystemApi, geographyApi, tnCompaniesApi } from '../api';
import { PaginationBar } from '../components/ui/PaginationBar';
import { Modal } from '../components/Modal';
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
  const [searchParams, setSearchParams] = useSearchParams();
  const canVerify =
    user?.role === 'SUPER_ADMIN' || user?.role === 'ORG_ADMIN' || user?.role === 'BRANCH_MANAGER';
  const isSuperAdmin = user?.role === 'SUPER_ADMIN';

  const [stats, setStats] = useState<TamilNaduStatsResponse | null>(null);
  const [directory, setDirectory] = useState<PaginatedCompaniesResponse | any | null>(null);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);

  const [searchText, setSearchText] = useState(searchParams.get('q') || '');
  const [debouncedQ, setDebouncedQ] = useState(searchParams.get('q') || '');
  const [cityFilter, setCityFilter] = useState(searchParams.get('city') || '');
  const [categoryFilter, setCategoryFilter] = useState(searchParams.get('category') || '');
  const [onboardingFilter, setOnboardingFilter] = useState(searchParams.get('onboarding_status') || '');
  const [verificationFilter, setVerificationFilter] = useState(searchParams.get('verification_status') || '');
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));

  const [addModalOpen, setAddModalOpen] = useState(false);
  const [editCompany, setEditCompany] = useState<any | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<any | null>(null);
  const [newCompany, setNewCompany] = useState({
    cin: '',
    company_name: '',
    service_category: 'Courier',
    registered_address: '',
    pincode: '600001',
    city: 'Chennai',
    district: 'Chennai',
    contact_email: '',
    contact_phone: '',
  });

  const [detailCompany, setDetailCompany] = useState<any | null>(null);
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
    const nextParams = new URLSearchParams();
    if (debouncedQ) nextParams.set('q', debouncedQ);
    if (cityFilter) nextParams.set('city', cityFilter);
    if (categoryFilter) nextParams.set('category', categoryFilter);
    if (onboardingFilter) nextParams.set('onboarding_status', onboardingFilter);
    if (verificationFilter) nextParams.set('verification_status', verificationFilter);
    if (page > 1) nextParams.set('page', String(page));
    setSearchParams(nextParams, { replace: true });

    try {
      const resp = await centralizedApi.listCompanies({
        q: debouncedQ || undefined,
        city: cityFilter || undefined,
        service_category: categoryFilter || undefined,
        onboarding_status: onboardingFilter || undefined,
        verification_status: verificationFilter || undefined,
        page,
        page_size: 25,
      });
      setDirectory(resp);
    } catch {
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
      }
    } finally {
      setLoading(false);
    }
  }, [debouncedQ, cityFilter, categoryFilter, onboardingFilter, verificationFilter, page, setSearchParams]);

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

  const handleCreateCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      const res = await centralizedApi.createCompany(newCompany);
      setBannerMsg(`Registered verified courier company ${res.company_name} (${res.cin}).`);
      setAddModalOpen(false);
      fetchCompanies();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to add company.');
    }
  };

  const handleCompanyStatus = async (orgId: number, statusVal: 'ACTIVE' | 'SUSPENDED') => {
    try {
      await ecosystemApi.updateOnboardingStatus(orgId, statusVal, statusVal === 'ACTIVE');
      setBannerMsg(`Updated company status to ${statusVal}.`);
      setDetailCompany((prev: any) => (prev ? { ...prev, onboarding_status: statusVal, operational_status: statusVal } : prev));
      fetchCompanies();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Status update failed.');
    }
  };

  const openEditCompanyModal = (c: any) => {
    setEditCompany({
      id: c.id,
      cin: c.cin,
      company_name: c.company_name || '',
      service_category: c.service_category || 'Courier',
      city: c.demo_city || c.city || '',
      district: c.district || c.demo_city || '',
      pincode: c.pincode || '',
      registered_address: c.registered_address || '',
      contact_email: c.contact_email || '',
      contact_phone: c.contact_phone || '',
    });
  };

  const handleSaveCompanyEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editCompany) return;
    setErrorMsg(null);
    try {
      await centralizedApi.updateCompany(editCompany.id, {
        company_name: editCompany.company_name,
        service_category: editCompany.service_category,
        city: editCompany.city,
        district: editCompany.district,
        pincode: editCompany.pincode,
        registered_address: editCompany.registered_address,
        contact_email: editCompany.contact_email || undefined,
        contact_phone: editCompany.contact_phone || undefined,
      });
      setBannerMsg(`Updated company ${editCompany.company_name}.`);
      setEditCompany(null);
      setDetailCompany(null);
      fetchCompanies();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to update company details.');
    }
  };

  const handleDeleteCompany = async () => {
    if (!deleteTarget) return;
    setErrorMsg(null);
    try {
      const res = await centralizedApi.deleteCompany(deleteTarget.id);
      setBannerMsg(res.message || `Deleted company ${deleteTarget.company_name}.`);
      setDeleteTarget(null);
      setDetailCompany(null);
      fetchCompanies();
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || 'Cannot delete company with active dependencies.');
      setDeleteTarget(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 flex items-center gap-2">
            <Building2 className="w-5 h-5 text-[#1558C9]" />
            Tamil Nadu Logistics Companies
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {stats
              ? `${(stats.total_companies ?? 0).toLocaleString('en-IN')} companies across ${stats.cities_count ?? 0} cities (${stats.verified_gps_count ?? 0} verified · ${(stats.demo_gps_count ?? 0).toLocaleString('en-IN')} regional estimates)`
              : 'Loading dataset summary…'}
          </p>
        </div>
        {isSuperAdmin && (
          <button
            type="button"
            onClick={() => setAddModalOpen(true)}
            className="px-3.5 py-2 rounded-lg bg-[#1558C9] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer self-start sm:self-auto"
          >
            <Plus className="w-4 h-4" />
            Add Company
          </button>
        )}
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
        <div className="md:col-span-4 relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Search company name, CIN, address, district, or PIN"
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-200 text-xs focus:outline-none focus:border-[#1558C9]"
          />
        </div>

        <div className="md:col-span-2">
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

        <div className="md:col-span-2">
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

        <div className="md:col-span-2">
          <select
            aria-label="Filter by platform participation"
            value={onboardingFilter}
            onChange={(e) => {
              setOnboardingFilter(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs"
          >
            <option value="">All Participation States</option>
            <option value="ACTIVE">Active Verified</option>
            <option value="DEMO_ONLY">Demo Only</option>
            <option value="VERIFICATION_PENDING">Verification Pending</option>
            <option value="DIRECTORY_LISTED">Directory Listed</option>
            <option value="SUSPENDED">Suspended</option>
          </select>
        </div>

        <div className="md:col-span-2">
          <select
            aria-label="Filter by verification status"
            value={verificationFilter}
            onChange={(e) => {
              setVerificationFilter(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 bg-white text-xs"
          >
            <option value="">All Verification</option>
            <option value="VERIFIED">Verified Pin</option>
            <option value="APPROXIMATE">Approximate</option>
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
                <th className="py-2.5 px-4">District / City / PIN</th>
                <th className="py-2.5 px-4">Category &amp; Participation</th>
                <th className="py-2.5 px-4">Linked Resources</th>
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
                directory.items.map((c: any) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-4 max-w-[240px]">
                      <p className="font-semibold text-slate-900 truncate">{c.company_name}</p>
                      <p className="font-mono text-[11px] text-slate-500">{c.cin}</p>
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-slate-700">
                      <div>{c.district || c.city || c.demo_city}</div>
                      <div className="text-slate-500">
                        {c.city || c.demo_city} · PIN {c.pincode}
                      </div>
                    </td>
                    <td className="py-2.5 px-4 space-y-1">
                      <span className="px-2 py-0.5 rounded-full text-[10px] bg-blue-50 text-[#1558C9] font-medium block w-fit">
                        {c.service_category}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-slate-100 text-slate-700 block w-fit">
                        {c.onboarding_status || 'DIRECTORY_LISTED'}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-[11px]">
                      {c.organization_id ? (
                        <div className="flex flex-wrap gap-1.5">
                          <Link to={`/branches?company_id=${c.organization_id}`} className="text-[#1558C9] hover:underline font-medium">
                            {c.branch_count ?? 0} Branches
                          </Link>
                          <Link to={`/branch-hubs?company_id=${c.organization_id}`} className="text-slate-700 hover:underline">
                            {c.hub_count ?? 0} Hubs
                          </Link>
                          <Link to={`/employees?company_id=${c.organization_id}`} className="text-slate-700 hover:underline">
                            {c.employee_count ?? 0} Staff
                          </Link>
                          <Link to={`/vehicles?company_id=${c.organization_id}`} className="text-slate-700 hover:underline">
                            {c.vehicle_count ?? 0} Fleet
                          </Link>
                        </div>
                      ) : (
                        <span className="text-slate-400 font-mono text-[10px]">Directory only</span>
                      )}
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
                          className="px-2.5 py-1 rounded bg-[#1558C9] text-white text-[11px] font-medium cursor-pointer"
                        >
                          Origin
                        </button>
                        <button
                          type="button"
                          onClick={() => navigate(`/route-planner?destCin=${c.cin}`)}
                          className="px-2.5 py-1 rounded bg-[#030407] text-white text-[11px] font-medium cursor-pointer"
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
        <div className="px-4 py-3 border-t border-slate-200">
          <PaginationBar
            page={directory?.page ?? page}
            pageSize={directory?.page_size ?? 25}
            total={directory?.total ?? 0}
            onPageChange={setPage}
          />
        </div>
      </div>

      {/* Add Company Modal */}
      <Modal isOpen={addModalOpen} onClose={() => setAddModalOpen(false)} title="Register Logistics Company (Verified)">
        <form onSubmit={handleCreateCompany} className="space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              required
              placeholder="CIN (e.g. U63030TN2026PTC999999)"
              value={newCompany.cin}
              onChange={(e) => setNewCompany({ ...newCompany, cin: e.target.value })}
              className="px-3 py-2 border rounded-lg font-mono"
            />
            <input
              type="text"
              required
              placeholder="Official Company Name"
              value={newCompany.company_name}
              onChange={(e) => setNewCompany({ ...newCompany, company_name: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            <input
              type="text"
              required
              placeholder="City"
              value={newCompany.city}
              onChange={(e) => setNewCompany({ ...newCompany, city: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            <input
              type="text"
              required
              placeholder="District"
              value={newCompany.district}
              onChange={(e) => setNewCompany({ ...newCompany, district: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
            <input
              type="text"
              required
              placeholder="PIN Code"
              value={newCompany.pincode}
              onChange={(e) => setNewCompany({ ...newCompany, pincode: e.target.value })}
              className="px-3 py-2 border rounded-lg font-mono"
            />
            <input
              type="email"
              required
              placeholder="Company Official Email"
              value={newCompany.contact_email}
              onChange={(e) => setNewCompany({ ...newCompany, contact_email: e.target.value })}
              className="px-3 py-2 border rounded-lg"
            />
          </div>
          <input
            type="text"
            required
            placeholder="Registered Address in Tamil Nadu"
            value={newCompany.registered_address}
            onChange={(e) => setNewCompany({ ...newCompany, registered_address: e.target.value })}
            className="w-full px-3 py-2 border rounded-lg"
          />
          <button type="submit" className="w-full py-2.5 rounded-lg bg-[#1558C9] text-white font-semibold cursor-pointer">
            Register Company &amp; Create Operational Org
          </button>
        </form>
      </Modal>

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

            {isSuperAdmin && (
              <div className="pt-3 border-t border-slate-200 space-y-2 text-xs">
                <span className="font-semibold text-slate-900 block">Central Governance Actions</span>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => openEditCompanyModal(detailCompany)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 font-semibold inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Edit3 className="w-3.5 h-3.5 text-[#1558C9]" />
                    Edit Company
                  </button>
                  {detailCompany.organization_id && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleCompanyStatus(detailCompany.organization_id, 'ACTIVE')}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold cursor-pointer"
                      >
                        Activate Company
                      </button>
                      <button
                        type="button"
                        onClick={() => handleCompanyStatus(detailCompany.organization_id, 'SUSPENDED')}
                        className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold cursor-pointer"
                      >
                        Suspend Company
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(detailCompany)}
                    className="px-3 py-1.5 rounded-lg border border-rose-200 text-rose-700 hover:bg-rose-50 font-semibold inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete Unused
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <Modal isOpen={Boolean(editCompany)} onClose={() => setEditCompany(null)} title="Edit Logistics Company">
        {editCompany && (
          <form onSubmit={handleSaveCompanyEdit} className="space-y-3 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                placeholder="Company Name"
                value={editCompany.company_name}
                onChange={(e) => setEditCompany({ ...editCompany, company_name: e.target.value })}
                className="px-3 py-2 border rounded-lg"
              />
              <input
                type="text"
                required
                placeholder="Category"
                value={editCompany.service_category}
                onChange={(e) => setEditCompany({ ...editCompany, service_category: e.target.value })}
                className="px-3 py-2 border rounded-lg"
              />
              <input
                type="text"
                required
                placeholder="District"
                value={editCompany.district}
                onChange={(e) => setEditCompany({ ...editCompany, district: e.target.value })}
                className="px-3 py-2 border rounded-lg"
              />
              <input
                type="text"
                required
                placeholder="City"
                value={editCompany.city}
                onChange={(e) => setEditCompany({ ...editCompany, city: e.target.value })}
                className="px-3 py-2 border rounded-lg"
              />
              <input
                type="text"
                required
                placeholder="PIN Code"
                value={editCompany.pincode}
                onChange={(e) => setEditCompany({ ...editCompany, pincode: e.target.value })}
                className="px-3 py-2 border rounded-lg font-mono"
              />
              <input
                type="email"
                placeholder="Official Email"
                value={editCompany.contact_email}
                onChange={(e) => setEditCompany({ ...editCompany, contact_email: e.target.value })}
                className="px-3 py-2 border rounded-lg"
              />
            </div>
            <input
              type="text"
              required
              placeholder="Registered Address"
              value={editCompany.registered_address}
              onChange={(e) => setEditCompany({ ...editCompany, registered_address: e.target.value })}
              className="w-full px-3 py-2 border rounded-lg"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditCompany(null)} className="px-3 py-2 rounded-lg border border-slate-200">
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-lg bg-[#1558C9] text-white font-semibold">
                Save Changes
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal isOpen={Boolean(deleteTarget)} onClose={() => setDeleteTarget(null)} title="Confirm Safe Company Delete">
        <div className="space-y-3 text-xs text-slate-700">
          <p>Delete unused company directory entry <strong>{deleteTarget?.company_name}</strong> ({deleteTarget?.cin})?</p>
          <p className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
            Companies with existing branches, staff, or fleet records cannot be hard-deleted and must be suspended instead.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDeleteTarget(null)} className="px-3 py-2 rounded-lg border border-slate-200">
              Cancel
            </button>
            <button type="button" onClick={handleDeleteCompany} className="px-4 py-2 rounded-lg bg-rose-600 text-white font-semibold">
              Confirm Delete
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
