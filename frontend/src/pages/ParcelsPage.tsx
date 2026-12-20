import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowRight,
  ClipboardList,
  Download,
  Eye,
  Package,
  PackagePlus,
  QrCode,
  Search,
  Truck,
  XCircle,
} from 'lucide-react';
import { centralizedApi, parcelApi } from '../api';
import { CentralizedFilterBar, CentralizedFilterValues } from '../components/ui/CentralizedFilterBar';
import { PaginationBar } from '../components/ui/PaginationBar';
import { useAuth } from '../contexts/AuthContext';
import { useCompany } from '../contexts/CompanyContext';
import { Parcel } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { Modal } from '../components/Modal';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';
import { ShipmentLifecycle } from '../components/ShipmentLifecycle';

type ShipmentTab = 'ALL' | 'PENDING' | 'IN_TRANSIT' | 'DELIVERED' | 'EXCEPTIONS';

const STATUS_GROUP: Record<ShipmentTab, string[]> = {
  ALL: [],
  PENDING: ['BOOKED', 'PICKUP_SCHEDULED'],
  IN_TRANSIT: [
    'PICKED_UP',
    'AT_ORIGIN_BRANCH',
    'IN_TRANSIT',
    'DISPATCHED',
    'AT_DESTINATION_BRANCH',
    'OUT_FOR_DELIVERY',
  ],
  DELIVERED: ['DELIVERED'],
  EXCEPTIONS: ['DELIVERY_FAILED', 'RETURNED', 'CANCELLED'],
};

export const ParcelsPage: React.FC = () => {
  const { user } = useAuth();
  const { contextVersion, selectedBranchId } = useCompany();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [parcels, setParcels] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(Number(searchParams.get('page') || 1));
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [filters, setFilters] = useState<CentralizedFilterValues>({
    search: searchParams.get('search') || '',
    company_id: searchParams.get('company_id') || '',
    district: searchParams.get('district') || '',
    city: searchParams.get('city') || '',
    branch_id: searchParams.get('branch_id') || '',
  });
  const [activeTab, setActiveTab] = useState<ShipmentTab>('ALL');
  const [loading, setLoading] = useState(true);

  const [cancelModalOpen, setCancelModalOpen] = useState(false);
  const [selectedParcel, setSelectedParcel] = useState<Parcel | null>(null);
  const [cancellationReason, setCancellationReason] = useState('');
  const [drawerParcel, setDrawerParcel] = useState<Parcel | null>(null);

  useEffect(() => {
    const paramSearch = searchParams.get('search') || '';
    setSearch(paramSearch);
    setFilters((prev) => ({ ...prev, search: paramSearch }));
  }, [searchParams]);

  const loadParcels = async (q: string) => {
    setLoading(true);
    try {
      if (user?.role === 'CUSTOMER') {
        const data = await parcelApi.list({
          search: q || undefined,
        });
        setParcels(data);
        setTotal(data.length);
        return;
      }
      try {
        const res = await centralizedApi.listShipments({
          company_id: filters.company_id ? Number(filters.company_id) : undefined,
          district: filters.district || undefined,
          city: filters.city || undefined,
          branch_id: filters.branch_id ? Number(filters.branch_id) : undefined,
          search: q || undefined,
          page,
          page_size: pageSize,
        });
        setParcels(res.items || []);
        setTotal(res.total || 0);
      } catch {
        const data = await parcelApi.list({
          search: q || undefined,
          branch_id: selectedBranchId !== 'ALL' ? selectedBranchId : undefined,
        });
        setParcels(data);
        setTotal(data.length);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadParcels(filters.search);
  }, [filters.search, filters.company_id, filters.district, filters.city, filters.branch_id, page, pageSize, contextVersion, selectedBranchId]);

  const handleSearchChange = (value: string) => {
    setSearch(value);
    setFilters((prev) => ({ ...prev, search: value }));
    if (value.trim()) {
      setSearchParams({ search: value }, { replace: true });
    } else {
      setSearchParams({}, { replace: true });
    }
  };

  const handleDownloadLabel = async (trackingNo: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    try {
      await parcelApi.downloadLabel(trackingNo);
    } catch {
      alert('Failed to download shipping label PDF.');
    }
  };

  const handleCancelSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedParcel) return;
    try {
      await parcelApi.cancel(selectedParcel.tracking_number, cancellationReason);
      setCancelModalOpen(false);
      setCancellationReason('');
      loadParcels(search);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to cancel parcel');
    }
  };

  const tabCounts = useMemo(
    () => ({
      ALL: parcels.length,
      PENDING: parcels.filter((p) => STATUS_GROUP.PENDING.includes(p.delivery_status)).length,
      IN_TRANSIT: parcels.filter((p) => STATUS_GROUP.IN_TRANSIT.includes(p.delivery_status)).length,
      DELIVERED: parcels.filter((p) => STATUS_GROUP.DELIVERED.includes(p.delivery_status)).length,
      EXCEPTIONS: parcels.filter((p) => STATUS_GROUP.EXCEPTIONS.includes(p.delivery_status)).length,
    }),
    [parcels],
  );

  const visibleParcels = useMemo(() => {
    if (activeTab === 'ALL') return parcels;
    return parcels.filter((p) => STATUS_GROUP[activeTab].includes(p.delivery_status));
  }, [parcels, activeTab]);

  const canBook =
    user?.role === 'SUPER_ADMIN' ||
    user?.role === 'ORG_ADMIN' ||
    user?.role === 'BRANCH_MANAGER' ||
    user?.role === 'CUSTOMER';
  const isOpsStaff =
    user?.role === 'SUPER_ADMIN' ||
    user?.role === 'ORG_ADMIN' ||
    user?.role === 'BRANCH_MANAGER' ||
    user?.role === 'DELIVERY_AGENT';

  const tabs: { id: ShipmentTab; label: string; count: number }[] = [
    { id: 'ALL', label: 'All', count: tabCounts.ALL },
    { id: 'PENDING', label: 'Pending', count: tabCounts.PENDING },
    { id: 'IN_TRANSIT', label: 'In Transit', count: tabCounts.IN_TRANSIT },
    { id: 'DELIVERED', label: 'Delivered', count: tabCounts.DELIVERED },
    { id: 'EXCEPTIONS', label: 'Exceptions', count: tabCounts.EXCEPTIONS },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header & Consolidated Shipment Actions */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Shipments</h1>
          <p className="text-sm text-slate-500 mt-1">
            Manage courier bookings, status progression, QR custody scans, linehaul transfers, and proof of delivery.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isOpsStaff && (
            <>
              <Link
                to="/assignments"
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium flex items-center gap-1.5"
              >
                <ClipboardList className="w-3.5 h-3.5 text-slate-500" />
                <span>Assignments</span>
              </Link>
              <Link
                to="/qr-scanner"
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium flex items-center gap-1.5"
              >
                <QrCode className="w-3.5 h-3.5 text-slate-500" />
                <span>QR Custody</span>
              </Link>
              <Link
                to="/linehaul"
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium flex items-center gap-1.5"
              >
                <Truck className="w-3.5 h-3.5 text-slate-500" />
                <span>Linehaul Transfers</span>
              </Link>
            </>
          )}
          {canBook && (
            <Link
              to="/book-parcel"
              className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1.5 shadow-xs"
            >
              <PackagePlus className="w-4 h-4" />
              <span>Book Parcel</span>
            </Link>
          )}
        </div>
      </div>

      {isOpsStaff && (
        <CentralizedFilterBar
          values={filters}
          onChange={(next) => {
            setFilters(next);
            setSearch(next.search);
            setPage(1);
          }}
          totalCount={total}
          showBranch
          searchPlaceholder="Filter shipments by tracking #, customer, company, city..."
        />
      )}

      {/* Status Tabs & Search Toolbar */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {tabs.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5 cursor-pointer ${
                    active
                      ? 'bg-blue-600 text-white'
                      : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                  }`}
                >
                  <span>{tab.label}</span>
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
                      active ? 'bg-blue-500 text-white' : 'bg-white text-slate-600'
                    }`}
                  >
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="relative w-full sm:w-80">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => handleSearchChange(e.target.value)}
              placeholder="Search tracking #, customer, city..."
              className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-900 placeholder:text-slate-400 focus:outline-hidden focus:border-blue-500 focus:bg-white"
            />
          </div>
        </div>
      </div>

      {/* Consignments Table */}
      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-12 flex items-center justify-center">
          <div className="w-6 h-6 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
        </div>
      ) : visibleParcels.length === 0 ? (
        <EmptyState
          title="No Shipments Found"
          description="No consignments matched your selected status tab or search filter."
          icon={Package}
          action={
            canBook
              ? {
                  label: 'Book Parcel',
                  onClick: () => navigate('/book-parcel'),
                  icon: PackagePlus,
                }
              : undefined
          }
        />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase font-semibold">
                  <th className="px-4 py-3">Tracking &amp; Company</th>
                  <th className="px-4 py-3">Route &amp; Plan</th>
                  <th className="px-4 py-3">Review</th>
                  <th className="px-4 py-3">Service</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Agent / Weight</th>
                  <th className="px-4 py-3 text-right">Fee</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {visibleParcels.map((parcel) => (
                  <tr
                    key={parcel.id}
                    onClick={() => setDrawerParcel(parcel)}
                    className="hover:bg-slate-50 transition-colors cursor-pointer group"
                  >
                    <td className="px-4 py-3 font-mono font-semibold text-blue-600 group-hover:underline">
                      <div>{parcel.tracking_number}</div>
                      {(parcel.company_name || parcel.booking_company_name) && (
                        <div className="text-[10px] font-sans font-normal text-slate-500 truncate max-w-[190px]">
                          {parcel.company_name || parcel.booking_company_name}
                          {parcel.current_owner_company_name &&
                          parcel.current_owner_company_name !== (parcel.company_name || parcel.booking_company_name)
                            ? ` → ${parcel.current_owner_company_name}`
                            : ''}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700 max-w-[200px]">
                      <div className="truncate font-medium">
                        {parcel.sender_city || parcel.sender_name} → {parcel.receiver_city}
                      </div>
                      {(parcel.origin_branch_name || parcel.dest_branch_name) && (
                        <div className="text-[10px] text-slate-500 truncate">
                          {parcel.origin_branch_name || 'Origin'} → {parcel.dest_branch_name || 'Dest'}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono font-semibold uppercase ${
                          parcel.review_status === 'APPROVED'
                            ? 'bg-emerald-100 text-emerald-800'
                            : parcel.review_status === 'REJECTED'
                              ? 'bg-rose-100 text-rose-800'
                              : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {parcel.review_status || 'PENDING_REVIEW'}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-semibold uppercase">
                        {parcel.service_type}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={parcel.delivery_status} size="sm" />
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      <div>{parcel.weight_kg} kg</div>
                      {parcel.assigned_agent_name && (
                        <div className="text-[10px] text-slate-500 truncate max-w-[150px]">
                          {parcel.assigned_agent_name}
                          {parcel.assigned_agent_employee_code ? ` (${parcel.assigned_agent_employee_code})` : ''}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold text-slate-900">₹{parcel.total_charge}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={(e) => handleDownloadLabel(parcel.tracking_number, e)}
                          className="p-1.5 rounded-md text-slate-500 hover:text-blue-600 hover:bg-blue-50 transition-colors"
                          title="Download Shipping Label PDF"
                        >
                          <Download className="w-3.5 h-3.5" />
                        </button>
                        <Link
                          to={`/parcels/${parcel.tracking_number}`}
                          onClick={(e) => e.stopPropagation()}
                          className="p-1.5 rounded-md text-slate-500 hover:text-blue-600 hover:bg-blue-50 transition-colors"
                          title="Inspect Timeline & POD"
                        >
                          <Eye className="w-3.5 h-3.5" />
                        </Link>
                        {['BOOKED', 'PICKUP_SCHEDULED'].includes(parcel.delivery_status) && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedParcel(parcel);
                              setCancelModalOpen(true);
                            }}
                            className="p-1.5 rounded-md text-red-600 hover:bg-red-50 transition-colors"
                            title="Cancel Shipment"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="p-3 border-t border-slate-200">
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
        </div>
      )}

      {/* Inspection Drawer */}
      <DetailDrawer
        isOpen={drawerParcel !== null}
        onClose={() => setDrawerParcel(null)}
        title={drawerParcel?.tracking_number || ''}
        subtitle={`Booked on ${drawerParcel ? new Date(drawerParcel.booking_date).toLocaleDateString() : ''}`}
        badge={drawerParcel ? <StatusBadge status={drawerParcel.delivery_status} size="sm" /> : undefined}
        footer={
          drawerParcel && (
            <Link
              to={`/parcels/${drawerParcel.tracking_number}`}
              className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs flex items-center gap-1.5"
            >
              <span>View Lifecycle & POD</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          )
        }
      >
        {drawerParcel && (
          <div className="space-y-4 text-xs">
            <ShipmentLifecycle parcel={drawerParcel} compact />
            <div className="grid grid-cols-2 gap-3 p-4 rounded-xl bg-slate-50 border border-slate-200">
              <div>
                <p className="text-[10px] uppercase font-semibold text-slate-500">Sender</p>
                <p className="font-semibold text-slate-900 mt-0.5">{drawerParcel.sender_name}</p>
                <p className="text-slate-600 mt-0.5">
                  {drawerParcel.sender_city}, {drawerParcel.sender_pincode}
                </p>
                <p className="text-slate-500 mt-0.5">{drawerParcel.sender_phone}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase font-semibold text-slate-500">Recipient</p>
                <p className="font-semibold text-slate-900 mt-0.5">{drawerParcel.receiver_name}</p>
                <p className="text-slate-600 mt-0.5">
                  {drawerParcel.receiver_city}, {drawerParcel.receiver_pincode}
                </p>
                <p className="text-slate-500 mt-0.5">{drawerParcel.receiver_phone}</p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[10px] uppercase text-slate-500">Dead Weight</p>
                <p className="text-sm font-bold text-slate-900 mt-0.5">{drawerParcel.weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[10px] uppercase text-slate-500">Volumetric</p>
                <p className="text-sm font-bold text-slate-900 mt-0.5">{drawerParcel.volumetric_weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[10px] uppercase text-slate-500">Charge</p>
                <p className="text-sm font-bold text-blue-600 mt-0.5">₹{drawerParcel.total_charge}</p>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
              <p className="text-[10px] uppercase font-semibold text-slate-500">Delivery Address</p>
              <p className="text-slate-800 mt-1">{drawerParcel.receiver_address}</p>
            </div>
          </div>
        )}
      </DetailDrawer>

      {/* Cancel Modal */}
      <Modal
        isOpen={cancelModalOpen}
        onClose={() => setCancelModalOpen(false)}
        title="Cancel Shipment"
      >
        <form onSubmit={handleCancelSubmit} className="space-y-4 text-xs">
          <p className="text-slate-600">
            Confirm cancellation of consignment{' '}
            <strong className="text-slate-900 font-mono">{selectedParcel?.tracking_number}</strong>.
          </p>
          <div>
            <label className="block text-slate-600 uppercase font-semibold mb-1">
              Cancellation Reason *
            </label>
            <textarea
              required
              rows={3}
              value={cancellationReason}
              onChange={(e) => setCancellationReason(e.target.value)}
              placeholder="e.g. Sender requested cancellation prior to dispatch"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-slate-900"
            />
          </div>
          <div className="pt-3 border-t border-slate-200 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCancelModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50"
            >
              Close
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white font-semibold"
            >
              Confirm Cancellation
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
