import React, { useCallback, useEffect, useState } from 'react';
import { MessageSquare, RefreshCw, Send, Star } from 'lucide-react';
import { supportApi } from '../api';
import { useAuth } from '../contexts/AuthContext';
import { PageHeader } from '../design-system/layouts/PageHeader';

export const SupportCenterPage: React.FC = () => {
  const { user } = useAuth();
  const isStaff = user?.role !== 'CUSTOMER';
  const [tickets, setTickets] = useState<any[]>([]);
  const [feedbacks, setFeedbacks] = useState<any[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<any | null>(null);
  const [replyText, setReplyText] = useState('');
  const [isInternal, setIsInternal] = useState(false);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [newTkt, setNewTkt] = useState({
    tracking_number: '',
    category: 'DELAYED_DELIVERY',
    priority: 'MEDIUM' as 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT',
    subject: '',
    description: '',
  });
  const [fbForm, setFbForm] = useState({
    tracking_number: '',
    delivery_rating: 5,
    service_rating: 5,
    comments: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [tList, fbList] = await Promise.all([
        supportApi.listTickets().catch(() => []),
        supportApi.listFeedback().catch(() => []),
      ]);
      setTickets(tList || []);
      setFeedbacks(fbList || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load support center.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleOpenTicket = async (ticketCode: string) => {
    try {
      const detail = await supportApi.getTicket(ticketCode);
      setSelectedTicket(detail);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to load ticket thread.');
    }
  };

  const handleCreateTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);
    try {
      const created = await supportApi.createTicket({
        category: newTkt.category,
        priority: newTkt.priority,
        subject: newTkt.subject,
        description: newTkt.description,
        tracking_number: newTkt.tracking_number.trim() || undefined,
      });
      setBanner(`Support ticket ${created.ticket_code} opened.`);
      setNewTkt({ tracking_number: '', category: 'DELAYED_DELIVERY', priority: 'MEDIUM', subject: '', description: '' });
      await loadData();
      await handleOpenTicket(created.ticket_code);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to create support ticket.');
    }
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTicket || !replyText.trim()) return;
    try {
      const updated = await supportApi.addMessage(selectedTicket.ticket_code, {
        message_body: replyText,
        is_internal_note: isStaff ? isInternal : false,
      });
      setSelectedTicket(updated);
      setReplyText('');
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to post reply.');
    }
  };

  const handleSubmitFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);
    try {
      await supportApi.submitFeedback(fbForm);
      setBanner(`Feedback recorded for ${fbForm.tracking_number}.`);
      setFbForm({ tracking_number: '', delivery_rating: 5, service_rating: 5, comments: '' });
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to submit feedback.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Customer Support & Delivery Feedback"
        subtitle="Shipment-linked support tickets, role-isolated internal escalations, and verified post-delivery ratings."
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

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <form onSubmit={handleCreateTicket} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3 text-xs">
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-[#1558C9]" />
            Open Support Ticket
          </h2>
          <input
            value={newTkt.tracking_number}
            onChange={(e) => setNewTkt({ ...newTkt, tracking_number: e.target.value })}
            placeholder="Optional Tracking # (e.g. LF-VNR-2026-01001)"
            className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
          />
          <div className="grid grid-cols-2 gap-2">
            <select
              value={newTkt.category}
              onChange={(e) => setNewTkt({ ...newTkt, category: e.target.value })}
              className="px-2.5 py-2 rounded-xl border border-slate-200"
            >
              <option value="DELAYED_DELIVERY">Delayed Delivery</option>
              <option value="DAMAGED_PARCEL">Damaged Parcel</option>
              <option value="LOST_PARCEL">Lost Parcel</option>
              <option value="PAYMENT_ISSUE">Payment Issue</option>
              <option value="REFUND_ISSUE">Refund Issue</option>
              <option value="ADDRESS_CORRECTION">Address Correction</option>
              <option value="DELIVERY_RESCHEDULING">Rescheduling</option>
              <option value="GENERAL">General Inquiry</option>
            </select>
            <select
              value={newTkt.priority}
              onChange={(e) => setNewTkt({ ...newTkt, priority: e.target.value as any })}
              className="px-2.5 py-2 rounded-xl border border-slate-200"
            >
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="URGENT">Urgent</option>
            </select>
          </div>
          <input
            required
            value={newTkt.subject}
            onChange={(e) => setNewTkt({ ...newTkt, subject: e.target.value })}
            placeholder="Ticket subject"
            className="w-full px-3 py-2 rounded-xl border border-slate-200"
          />
          <textarea
            required
            rows={3}
            value={newTkt.description}
            onChange={(e) => setNewTkt({ ...newTkt, description: e.target.value })}
            placeholder="Describe issue details"
            className="w-full px-3 py-2 rounded-xl border border-slate-200"
          />
          <button type="submit" className="w-full py-2.5 rounded-xl bg-[#030407] text-[#D4FF24] font-semibold cursor-pointer">
            Create Ticket
          </button>
        </form>

        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5 text-xs">
          <h2 className="text-sm font-bold text-slate-900">Tickets ({tickets.length})</h2>
          <div className="space-y-2 max-h-96 overflow-y-auto">
            {tickets.map((t) => (
              <button
                key={t.ticket_code}
                type="button"
                onClick={() => handleOpenTicket(t.ticket_code)}
                className={`w-full text-left p-3 rounded-xl border transition-colors cursor-pointer ${
                  selectedTicket?.ticket_code === t.ticket_code
                    ? 'border-[#1558C9] bg-blue-50/40'
                    : 'border-slate-200 hover:bg-slate-50'
                }`}
              >
                <div className="flex justify-between font-mono font-bold">
                  <span>{t.ticket_code}</span>
                  <span>{t.status}</span>
                </div>
                <p className="font-semibold text-slate-900 mt-1">{t.subject}</p>
                <p className="text-slate-500">{t.category} · {t.priority}</p>
              </button>
            ))}
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3 text-xs">
          <h2 className="text-sm font-bold text-slate-900">
            {selectedTicket ? `Thread: ${selectedTicket.ticket_code}` : 'Select a Ticket'}
          </h2>
          {selectedTicket ? (
            <>
              <div className="space-y-2 max-h-56 overflow-y-auto">
                {(selectedTicket.messages || []).map((m: any) => (
                  <div
                    key={m.id}
                    className={`p-2.5 rounded-xl border ${
                      m.is_internal_note ? 'bg-amber-50 border-amber-200' : 'bg-slate-50 border-slate-200'
                    }`}
                  >
                    <p className="text-slate-900">{m.message_body}</p>
                    <p className="text-[10px] text-slate-500 mt-1">
                      {m.is_internal_note ? 'Internal Staff Note · ' : ''}{m.created_at}
                    </p>
                  </div>
                ))}
              </div>
              <form onSubmit={handleSendReply} className="space-y-2">
                <textarea
                  rows={2}
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Write reply..."
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
                {isStaff && (
                  <label className="flex items-center gap-1.5 text-slate-600 cursor-pointer">
                    <input type="checkbox" checked={isInternal} onChange={(e) => setIsInternal(e.target.checked)} />
                    Internal staff note (hidden from customer)
                  </label>
                )}
                <div className="flex flex-wrap gap-2">
                  <button type="submit" className="px-3.5 py-2 rounded-xl bg-[#1558C9] text-white font-semibold inline-flex items-center gap-1.5 cursor-pointer">
                    <Send className="w-3.5 h-3.5" />
                    Reply
                  </button>
                  {isStaff && selectedTicket.status !== 'RESOLVED' && (
                    <button
                      type="button"
                      onClick={() => supportApi.updateStatus(selectedTicket.ticket_code, { status: 'RESOLVED' }).then(setSelectedTicket)}
                      className="px-3.5 py-2 rounded-xl bg-emerald-600 text-white font-semibold cursor-pointer"
                    >
                      Mark Resolved
                    </button>
                  )}
                </div>
              </form>
            </>
          ) : (
            <p className="text-slate-500">Pick a ticket on the left to inspect messages and reply.</p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {!isStaff && (
          <form onSubmit={handleSubmitFeedback} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Star className="w-4 h-4 text-amber-500" />
              Rate Completed Delivery
            </h2>
            <input
              required
              value={fbForm.tracking_number}
              onChange={(e) => setFbForm({ ...fbForm, tracking_number: e.target.value })}
              placeholder="Delivered tracking number"
              className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
            />
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                Delivery Rating (1-5)
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={fbForm.delivery_rating}
                  onChange={(e) => setFbForm({ ...fbForm, delivery_rating: Number(e.target.value) })}
                  className="w-full mt-1 px-3 py-2 rounded-xl border border-slate-200"
                />
              </label>
              <label className="block">
                Service Rating (1-5)
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={fbForm.service_rating}
                  onChange={(e) => setFbForm({ ...fbForm, service_rating: Number(e.target.value) })}
                  className="w-full mt-1 px-3 py-2 rounded-xl border border-slate-200"
                />
              </label>
            </div>
            <textarea
              rows={2}
              value={fbForm.comments}
              onChange={(e) => setFbForm({ ...fbForm, comments: e.target.value })}
              placeholder="Share delivery feedback"
              className="w-full px-3 py-2 rounded-xl border border-slate-200"
            />
            <button type="submit" className="px-4 py-2 rounded-xl bg-[#1558C9] text-white font-semibold cursor-pointer">
              Submit Feedback
            </button>
          </form>
        )}

        <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2.5 text-xs">
          <h2 className="text-sm font-bold text-slate-900">Customer Delivery Feedback ({feedbacks.length})</h2>
          {feedbacks.map((fb) => (
            <div key={fb.id} className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex justify-between gap-2">
              <div>
                <p className="font-mono font-bold text-slate-900">
                  {fb.tracking_number} · Delivery {fb.delivery_rating}/5 · Service {fb.service_rating}/5
                </p>
                <p className="text-slate-600">{fb.comments || 'No comment'}</p>
              </div>
              <span className="text-[11px] font-mono text-slate-500">{fb.moderation_status}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
