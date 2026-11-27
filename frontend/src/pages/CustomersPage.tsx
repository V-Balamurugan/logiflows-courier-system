import React, { useState, useEffect } from 'react';
import { UserCheck, Search, Mail, Phone, Building2, Package, MapPin } from 'lucide-react';
import { customerApi } from '../api';
import { User, Parcel } from '../types';
import { Modal } from '../components/Modal';
import { Badge } from '../components/Badge';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const CustomersPage: React.FC = () => {
  const [customers, setCustomers] = useState<User[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [selectedCustomer, setSelectedCustomer] = useState<User | null>(null);
  const [customerParcels, setCustomerParcels] = useState<Parcel[]>([]);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const loadCustomers = async () => {
    setLoading(true);
    try {
      const data = await customerApi.list(search);
      setCustomers(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCustomers();
  }, [search]);

  const handleViewParcels = async (cust: User) => {
    setSelectedCustomer(cust);
    try {
      const parcels = await customerApi.getParcels(cust.id);
      setCustomerParcels(parcels);
      setIsModalOpen(true);
    } catch (err) {
      console.error(err);
    }
  };

  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Customer Registry & Shippers"
        badge="CLIENT ROSTER"
        subtitle="Registered corporate clients, eCommerce merchants, and retail shippers."
      />

      <div className="flex items-center gap-4 bg-[var(--surface)] p-4 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)]">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-[var(--ink-muted)] absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search customer by name, email, phone..."
            className="w-full pl-10 pr-4 py-2 bg-[var(--bg)]/50 border border-[var(--border)] rounded-xl text-xs font-mono text-[var(--ink)] focus:outline-none focus:border-[var(--accent)]"
          />
        </div>
      </div>

      <div className="bg-[var(--surface)] rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] uppercase font-mono font-bold tracking-wider">
                <th className="py-3.5 px-6">Customer</th>
                <th className="py-3.5 px-4">Contact</th>
                <th className="py-3.5 px-4">Company & GST</th>
                <th className="py-3.5 px-4">Default Address</th>
                <th className="py-3.5 px-6 text-right">Shipment History</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DDD3C5]/50 font-medium">
              {customers.map((c) => (
                <tr key={c.id} className="hover:bg-[var(--color-paper-2)]/80">
                  <td className="py-4 px-6">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-[var(--color-accent-50)] text-[var(--color-accent)] flex items-center justify-center font-bold">
                        {c.full_name.charAt(0)}
                      </div>
                      <div>
                        <p className="font-bold text-[var(--color-ink)]">{c.full_name}</p>
                        <p className="text-[11px] text-[var(--color-ink-3)]">Registered {c.created_at.slice(0, 10)}</p>
                      </div>
                    </div>
                  </td>
                  <td className="py-4 px-4 text-[var(--color-ink-2)] space-y-0.5">
                    <p className="flex items-center gap-1.5 text-[11px]">
                      <Mail className="w-3 h-3 text-[var(--color-ink-3)]" /> {c.email}
                    </p>
                    <p className="flex items-center gap-1.5 text-[11px]">
                      <Phone className="w-3 h-3 text-[var(--color-ink-3)]" /> {c.phone || 'N/A'}
                    </p>
                  </td>
                  <td className="py-4 px-4 text-[var(--color-ink-2)]">
                    <p className="font-semibold text-[var(--color-ink)]">{c.customer_profile?.company_name || 'Individual'}</p>
                    {c.customer_profile?.gst_number && (
                      <p className="text-[10px] text-[var(--color-ink-3)] font-mono">GST: {c.customer_profile.gst_number}</p>
                    )}
                  </td>
                  <td className="py-4 px-4 text-[var(--color-ink-3)] max-w-xs truncate text-[11px]">
                    {c.customer_profile?.default_pickup_address || 'No default specified'}
                  </td>
                  <td className="py-4 px-6 text-right">
                    <button
                      onClick={() => handleViewParcels(c)}
                      className="px-3 py-1.5 rounded-lg bg-[var(--color-accent-50)] hover:bg-indigo-100 text-[var(--color-accent)] font-semibold text-xs flex items-center gap-1.5 ml-auto transition-colors"
                    >
                      <Package className="w-3.5 h-3.5" />
                      <span>View Parcels</span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Customer Parcels Modal */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title={`Shipments for ${selectedCustomer?.full_name}`}
        maxWidth="xl"
      >
        <div className="space-y-4">
          {customerParcels.length === 0 ? (
            <p className="text-xs text-[var(--color-ink-3)] text-center py-6">No shipments booked by this customer yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--color-line)] text-[var(--color-ink-3)] uppercase font-semibold">
                    <th className="pb-2">Tracking #</th>
                    <th className="pb-2">Destination</th>
                    <th className="pb-2">Date</th>
                    <th className="pb-2">Status</th>
                    <th className="pb-2 text-right">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-medium">
                  {customerParcels.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 font-bold text-[var(--color-accent)]">{p.tracking_number}</td>
                      <td className="py-2.5 text-[var(--color-ink-2)]">{p.receiver_city}</td>
                      <td className="py-2.5 text-[var(--color-ink-3)]">{p.booking_date.slice(0, 10)}</td>
                      <td className="py-2.5"><Badge status={p.delivery_status} /></td>
                      <td className="py-2.5 text-right font-bold text-[var(--color-ink)]">₹{p.total_charge}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
};

