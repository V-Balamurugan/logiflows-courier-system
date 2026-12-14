import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { FinanceWorkspacePage } from '../pages/FinanceWorkspacePage';
import { BillingAndIntelligencePage } from '../pages/BillingAndIntelligencePage';
import { AgentCashCodPanel } from '../components/AgentCashCodPanel';
import { financeApi } from '../api';

vi.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 1, full_name: 'Platform Admin', email: 'admin@logiflows.in', role: 'ORG_ADMIN', organization_id: 1 },
  }),
}));

vi.mock('../api', () => ({
  ecosystemApi: {
    listInvoices: vi.fn().mockResolvedValue({ invoices: [] }),
    listSettlements: vi.fn().mockResolvedValue({ settlements: [] }),
    listAiModels: vi.fn().mockResolvedValue({ models: [] }),
    getUtilization: vi.fn().mockResolvedValue({ fleet_utilization_pct: 72, total_active_vehicles: 8, delivery_success_rate_pct: 96, exception_count: 1 }),
    listNotifications: vi.fn().mockResolvedValue({ notifications: [] }),
    listIntegrations: vi.fn().mockResolvedValue({ integrations: [] }),
  },
  financeApi: {
    getOverview: vi.fn().mockResolvedValue({
      captured_payments_inr: '12450.00',
      pending_payments_inr: '850.00',
      cod_collected_liability_inr: '3200.00',
      cod_pending_remittance_inr: '1200.00',
      refunded_inr: '350.00',
      approved_expenses_inr: '1400.00',
      net_shipping_margin_inr: '10700.00',
      pending_refunds_count: 1,
      open_reconciliation_discrepancies: 0,
    }),
    listTariffs: vi.fn().mockResolvedValue([
      {
        id: 1,
        code: 'TN-STD-01',
        name: 'TN Standard Tariff',
        service_type: 'STANDARD',
        is_demo: true,
        active_version: { version_number: 2, base_charge: '50.00', per_km_rate: '1.50', per_kg_rate: '25.00' },
      },
    ]),
    listPayments: vi.fn().mockResolvedValue([
      {
        id: 11,
        payment_ref: 'PAY-20261210-100001',
        parcel_id: 42,
        payment_method: 'UPI',
        provider: 'DEMO',
        expected_amount: '245.50',
        refunded_amount: '0.00',
        status: 'PENDING',
      },
    ]),
    listInvoices: vi.fn().mockResolvedValue([
      {
        id: 5,
        invoice_number: 'INV-DEMO-2026-27-00001',
        invoice_type: 'TAX_INVOICE',
        subtotal_inr: 208.05,
        cgst_amount: '18.72',
        sgst_amount: '18.73',
        igst_amount: '0.00',
        total_inr: 245.5,
        status: 'PAID',
      },
    ]),
    listRefunds: vi.fn().mockResolvedValue([
      {
        id: 9,
        refund_ref: 'RFD-20261210-445566',
        parcel_id: 42,
        trigger_type: 'CANCELLATION',
        requested_amount: '245.50',
        reason: 'Customer cancelled booking',
        requires_maker_checker: false,
        status: 'REQUESTED',
      },
    ]),
    getCodSummary: vi.fn().mockResolvedValue({
      cod_collections: [
        {
          id: 3,
          cod_ref: 'COD-20261210-991122',
          receipt_number: 'COD-RCPT-123456',
          collected_merchant_cod_amount: '1500.00',
          collected_shipping_amount: '0.00',
          status: 'COLLECTED',
          remittance_id: null,
        },
      ],
      cash_collections: [],
      remittances: [
        {
          id: 7,
          remittance_ref: 'REM-20261210-334455',
          branch_id: 2,
          declared_total: '1500.00',
          variance_amount: '0.00',
          status: 'SUBMITTED',
        },
      ],
    }),
    listExpenses: vi.fn().mockResolvedValue([]),
    listSettlements: vi.fn().mockResolvedValue([]),
    listReconciliations: vi.fn().mockResolvedValue([]),
    getLedgerAccounts: vi.fn().mockResolvedValue([
      { organization_id: 1, account_code: '2300', account_name: 'Merchant COD Liabilities', account_type: 'LIABILITY', balance: '3200.00' },
      { organization_id: 1, account_code: '4010', account_name: 'Courier Shipping Revenue', account_type: 'REVENUE', balance: '12450.00' },
    ]),
    listLedgerEntries: vi.fn().mockResolvedValue([]),
    verifyPayment: vi.fn().mockResolvedValue({ id: 11, status: 'CAPTURED' }),
    downloadInvoicePdf: vi.fn().mockResolvedValue(undefined),
    actOnRefund: vi.fn().mockResolvedValue({ id: 9, status: 'APPROVED' }),
    recordCodCollection: vi.fn().mockResolvedValue({ receipt_number: 'COD-RCPT-999999' }),
    submitRemittance: vi.fn().mockResolvedValue({ remittance_ref: 'REM-20261210-777777', declared_total: '1500.00' }),
  },
}));

describe('Phase 18 Financial Management UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders FinanceWorkspacePage overview with separated COD liability and shipping revenue', async () => {
    render(
      <MemoryRouter>
        <FinanceWorkspacePage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/₹12450.00/)).toBeInTheDocument();
    expect(screen.getByText(/₹3200.00/)).toBeInTheDocument();
    expect(screen.getByText(/2300 MERCHANT_COD_LIABILITIES/)).toBeInTheDocument();
  });

  it('triggers sandbox payment verification and invoice PDF download from tabs', async () => {
    render(
      <MemoryRouter>
        <FinanceWorkspacePage />
      </MemoryRouter>,
    );

    const paymentsTab = await screen.findByRole('button', { name: /Payments \(1\)/i });
    fireEvent.click(paymentsTab);

    const captureBtn = await screen.findByRole('button', { name: /Sandbox Capture/i });
    fireEvent.click(captureBtn);
    await waitFor(() => expect(financeApi.verifyPayment).toHaveBeenCalledWith(11, { simulate_outcome: 'CAPTURED' }));

    const invTab = screen.getByRole('button', { name: /Invoices \(1\)/i });
    fireEvent.click(invTab);
    const pdfBtn = await screen.findByRole('button', { name: /PDF/i });
    fireEvent.click(pdfBtn);
    await waitFor(() => expect(financeApi.downloadInvoicePdf).toHaveBeenCalledWith(5, 'INV-DEMO-2026-27-00001'));
  });

  it('renders BillingAndIntelligencePage with integrated Phase 18 Operations', async () => {
    render(
      <MemoryRouter>
        <BillingAndIntelligencePage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Financial Operations/i)).toBeInTheDocument();
    expect(await screen.findByText(/₹10700.00/)).toBeInTheDocument();
  });

  it('allows delivery agents to record COD collections and submit branch remittances', async () => {
    render(
      <MemoryRouter>
        <AgentCashCodPanel />
      </MemoryRouter>,
    );

    const pidInput = await screen.findByPlaceholderText(/Parcel ID/i);
    fireEvent.change(pidInput, { target: { value: '42' } });
    fireEvent.click(screen.getByRole('button', { name: /Record/i }));

    await waitFor(() => expect(financeApi.recordCodCollection).toHaveBeenCalled());
  });
});
