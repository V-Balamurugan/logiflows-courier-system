import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { 
  Package, 
  Search, 
  Filter, 
  Download, 
  Eye, 
  XCircle, 
  ArrowRight,
  PackagePlus,
  Compass,
  ArrowUpRight
} from 'lucide-react';
import { parcelApi } from '../api';
import { Parcel } from '../types';
import { StatusBadge } from '../design-system/components/StatusBadge';
import { MetricCard } from '../design-system/components/MetricCard';
import { Modal } from '../components/Modal';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { EmptyState } from '../design-system/components/EmptyState';
import { DetailDrawer } from '../design-system/components/DetailDrawer';

export const ParcelsPage: React.FC = () => {
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);

  // Cancellation modal state
  const [cancelModalOpen, setCancelModalOpen] = useState(false);
  const [selectedParcel, setSelectedParcel] = useState<Parcel | null>(null);
  const [cancellationReason, setCancellationReason] = useState('');

  // Slide-over inspection drawer
  const [drawerParcel, setDrawerParcel] = useState<Parcel | null>(null);

  const loadParcels = async () => {
    setLoading(true);
    try {
      const data = await parcelApi.list({
        search,
        status: statusFilter || undefined,
      });
      setParcels(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadParcels();
  }, [search, statusFilter]);

  const handleDownloadLabel = async (trackingNo: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    try {
      await parcelApi.downloadLabel(trackingNo);
    } catch (err) {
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
      loadParcels();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to cancel parcel');
    }
  };

  // Metrics
  const deliveredCount = parcels.filter((p) => p.delivery_status === 'DELIVERED').length;
  const inTransitCount = parcels.filter((p) => ['IN_TRANSIT', 'OUT_FOR_DELIVERY', 'PICKED_UP', 'DISPATCHED'].includes(p.delivery_status)).length;
  const bookedCount = parcels.filter((p) => p.delivery_status === 'BOOKED').length;

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      <PageHeader
        title="Shipment & Consignment Registry"
        subtitle="Master ledger of all booked, manifested, in-transit, and delivered customer shipments across hub networks."
        breadcrumbs={[
          { label: 'LogiFlows', path: '/dashboard' },
          { label: 'Consignment Registry' },
        ]}
        actions={
          <Link
            to="/book-parcel"
            className="px-3.5 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
            style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
          >
            <PackagePlus className="w-4 h-4" />
            <span>Book New Shipment</span>
          </Link>
        }
      />

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <MetricCard
          title="Total Shipments"
          value={parcels.length}
          subtitle="All recorded consignments"
          icon={Package}
          color="rust"
        />
        <MetricCard
          title="In Transit"
          value={inTransitCount}
          subtitle="Under active transport"
          icon={Compass}
          color="blue"
        />
        <MetricCard
          title="Awaiting Dispatch"
          value={bookedCount}
          subtitle="At origin sortation depots"
          icon={Filter}
          color="amber"
        />
        <MetricCard
          title="Completed Deliveries"
          value={deliveredCount}
          subtitle="Handover confirmed"
          icon={Download}
          color="emerald"
        />
      </div>

      {/* Filter and Search Toolbar */}
      <div
        className="rounded-xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-4 flex flex-col sm:flex-row items-center justify-between gap-3"
        style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
      >
        <div className="relative w-full sm:max-w-md">
          <Search className="w-4 h-4 text-[#A29B90] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search tracking #, sender, recipient, destination city..."
            className="w-full pl-9 pr-4 py-1.5 bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] rounded-lg text-xs font-mono text-[#25231F] dark:text-[#EFE6D6] placeholder:text-[#A29B90] focus:outline-hidden focus:border-[#B76E43]"
          />
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto">
          <span className="text-xs font-mono text-[#777168] dark:text-[#A3998B]">Filter:</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] rounded-lg text-xs font-mono text-[#25231F] dark:text-[#EFE6D6]"
          >
            <option value="">All Statuses</option>
            <option value="BOOKED">Booked</option>
            <option value="PICKED_UP">Picked Up</option>
            <option value="AT_ORIGIN_BRANCH">At Origin Branch</option>
            <option value="IN_TRANSIT">In Transit</option>
            <option value="AT_DESTINATION_BRANCH">At Destination Branch</option>
            <option value="OUT_FOR_DELIVERY">Out for Delivery</option>
            <option value="DELIVERED">Delivered</option>
            <option value="DELIVERY_FAILED">Delivery Failed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        </div>
      </div>

      {/* Main Ledger Table */}
      {loading ? (
        <div className="flex items-center justify-center h-48">
          <div className="w-6 h-6 border-2 border-[#B76E43] border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : parcels.length === 0 ? (
        <EmptyState
          title="No Consignments Found"
          description="No shipment records matched your active filter or search criteria."
          action={{
            label: 'Book New Parcel',
            onClick: () => {},
            icon: PackagePlus,
          }}
        />
      ) : (
        <div
          className="rounded-2xl border bg-[#FBF8F2] dark:bg-[#232521] border-[#DDD3C5] dark:border-[#342F28] p-5 overflow-hidden"
          style={{ boxShadow: 'var(--shadow-editorial)' }}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#DDD3C5] dark:border-[#342F28] text-[#777168] dark:text-[#A3998B] uppercase font-semibold">
                  <th className="pb-3">Tracking #</th>
                  <th className="pb-3">Customer / Shipper</th>
                  <th className="pb-3">Destination</th>
                  <th className="pb-3">Service</th>
                  <th className="pb-3">Status</th>
                  <th className="pb-3">Payload</th>
                  <th className="pb-3 text-right">Fee</th>
                  <th className="pb-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DDD3C5]/60 dark:divide-[#342F28]/60 font-medium">
                {parcels.map((parcel) => (
                  <tr
                    key={parcel.id}
                    onClick={() => setDrawerParcel(parcel)}
                    className="hover:bg-[#F4EFE7]/80 dark:hover:bg-[#2D302A]/50 transition-colors cursor-pointer group"
                  >
                    <td className="py-3 font-bold text-[#25231F] dark:text-[#EFE6D6]">
                      <span className="text-[#B76E43] dark:text-[#D07A4F] group-hover:underline">
                        {parcel.tracking_number}
                      </span>
                    </td>
                    <td className="py-3 text-[#777168] dark:text-[#A3998B] truncate max-w-[150px]">
                      {parcel.sender_name}
                    </td>
                    <td className="py-3 text-[#25231F] dark:text-[#EFE6D6]">
                      {parcel.receiver_city}
                    </td>
                    <td className="py-3">
                      <span className="px-1.5 py-0.5 rounded text-[10px] uppercase font-bold bg-[#EAE2D6] dark:bg-[#2D302A] text-[#777168] dark:text-[#A3998B]">
                        {parcel.service_type}
                      </span>
                    </td>
                    <td className="py-3">
                      <StatusBadge status={parcel.delivery_status} size="sm" />
                    </td>
                    <td className="py-3 text-[#777168] dark:text-[#A3998B]">
                      {parcel.weight_kg} kg
                    </td>
                    <td className="py-3 text-right font-bold text-[#25231F] dark:text-[#EFE6D6]">
                      ₹{parcel.total_charge}
                    </td>
                    <td className="py-3 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={(e) => handleDownloadLabel(parcel.tracking_number, e)}
                          className="p-1 rounded text-[#777168] hover:text-[#B76E43] transition-colors"
                          title="Download Shipping Label PDF"
                        >
                          <Download className="w-3.5 h-3.5" />
                        </button>

                        <Link
                          to={`/parcels/${parcel.tracking_number}`}
                          onClick={(e) => e.stopPropagation()}
                          className="p-1 rounded text-[#777168] hover:text-[#B76E43] transition-colors"
                          title="View Full Journey Timeline"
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
                            className="p-1 rounded text-[#B65349] hover:bg-[#F9ECEB] transition-colors"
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
        </div>
      )}

      {/* Slide-over Inspection Drawer */}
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
              className="px-4 py-2 rounded-xl bg-[#B76E43] hover:bg-[#9E5B33] text-white font-mono font-semibold text-xs flex items-center gap-1.5 transition-colors"
              style={{ boxShadow: 'var(--shadow-editorial-sm)' }}
            >
              <span>Inspect Full Lifecycle & Custody</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          )
        }
      >
        {drawerParcel && (
          <div className="space-y-6 text-xs font-mono">
            {/* Sender / Receiver Overview */}
            <div className="grid grid-cols-2 gap-3 p-4 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
              <div>
                <p className="text-[10px] uppercase font-bold text-[#777168] dark:text-[#A3998B]">Sender</p>
                <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{drawerParcel.sender_name}</p>
                <p className="text-[#777168] dark:text-[#A3998B] mt-0.5">{drawerParcel.sender_city}, {drawerParcel.sender_pincode}</p>
                <p className="text-[#A29B90] text-[11px] mt-0.5">{drawerParcel.sender_phone}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase font-bold text-[#777168] dark:text-[#A3998B]">Recipient</p>
                <p className="font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{drawerParcel.receiver_name}</p>
                <p className="text-[#777168] dark:text-[#A3998B] mt-0.5">{drawerParcel.receiver_city}, {drawerParcel.receiver_pincode}</p>
                <p className="text-[#A29B90] text-[11px] mt-0.5">{drawerParcel.receiver_phone}</p>
              </div>
            </div>

            {/* Specifications */}
            <div className="grid grid-cols-3 gap-3">
              <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
                <p className="text-[10px] uppercase text-[#777168]">Dead Weight</p>
                <p className="text-sm font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{drawerParcel.weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
                <p className="text-[10px] uppercase text-[#777168]">Volumetric</p>
                <p className="text-sm font-bold text-[#25231F] dark:text-[#EFE6D6] mt-0.5">{drawerParcel.volumetric_weight_kg} kg</p>
              </div>
              <div className="p-3 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
                <p className="text-[10px] uppercase text-[#777168]">Fare Charged</p>
                <p className="text-sm font-bold text-[#558A59] dark:text-[#6CA570] mt-0.5">₹{drawerParcel.total_charge}</p>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28]">
              <p className="text-[10px] uppercase font-bold text-[#777168] dark:text-[#A3998B]">Shipping Destination Address</p>
              <p className="text-[#25231F] dark:text-[#EFE6D6] mt-1">{drawerParcel.receiver_address}</p>
            </div>
          </div>
        )}
      </DetailDrawer>

      {/* Modal: Cancel Shipment */}
      <Modal
        isOpen={cancelModalOpen}
        onClose={() => setCancelModalOpen(false)}
        title="Cancel Shipment Consignment"
      >
        <form onSubmit={handleCancelSubmit} className="space-y-4 text-xs font-mono">
          <p className="text-[#777168] dark:text-[#A3998B]">
            Are you sure you want to cancel consignment <strong className="text-[#25231F] dark:text-[#EFE6D6]">{selectedParcel?.tracking_number}</strong>? This action is permanent and recorded in the custody audit log.
          </p>

          <div>
            <label className="block text-[#777168] dark:text-[#A3998B] uppercase font-semibold mb-1">
              Cancellation Reason *
            </label>
            <textarea
              required
              rows={3}
              value={cancellationReason}
              onChange={(e) => setCancellationReason(e.target.value)}
              placeholder="e.g. Shipper requested cancellation before dispatch / damaged packaging"
              className="w-full px-3 py-2 rounded-lg bg-[#F4EFE7] dark:bg-[#1E201C] border border-[#DDD3C5] dark:border-[#342F28] text-[#25231F] dark:text-[#EFE6D6]"
            />
          </div>

          <div className="pt-4 border-t border-[#DDD3C5] dark:border-[#342F28] flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCancelModalOpen(false)}
              className="px-4 py-2 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] text-[#777168]"
            >
              Close
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[#B65349] hover:bg-[#9E3E34] text-white font-semibold"
            >
              Confirm Cancellation
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
