import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { IeloeHubBatchPanel } from '../components/IeloeHubBatchPanel';
import { AgentCashCodPanel } from '../components/AgentCashCodPanel';
import { branchApi, financeApi, orchestrationApi, parcelApi } from '../api';

describe('Phase 20 IELOE Frontend Orchestration UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders Hub Inventory, Hash Sort, FFD Batch Pack & Vehicle Reservation cleanly', async () => {
    vi.spyOn(orchestrationApi, 'listHubConnections').mockResolvedValue([{ id: 1, origin_hub_id: 10, dest_hub_id: 11 }]);
    vi.spyOn(orchestrationApi, 'getHubInventory').mockResolvedValue({
      hub_id: 10,
      hub_code: 'VNR-HUB',
      total_active_parcels: 1,
      items: [
        {
          inventory_id: 99,
          parcel_id: 50,
          tracking_number: 'LF-2026-900001',
          weight_kg: 5.0,
          volume_cbm: 0.02,
          sortation_bin: 'BIN-SVK-03',
          staging_zone: 'DIRECT_TRANSFER',
          status: 'RECEIVED',
        },
      ],
    });
    vi.spyOn(orchestrationApi, 'listBatches').mockResolvedValue([
      {
        id: 21,
        batch_code: 'BATCH-VNR-1122',
        status: 'OPEN',
        total_parcel_count: 2,
        total_weight_kg: 18.5,
        total_volume_cbm: 0.14,
        capacity_utilization_pct: 84.0,
        delivery_priority: 'EXPRESS',
      },
    ]);
    const sortSpy = vi.spyOn(orchestrationApi, 'sortAtHub').mockResolvedValue({ status: 'SORTED' });
    const packSpy = vi.spyOn(orchestrationApi, 'packBatchesFfd').mockResolvedValue({ batches_created: [] });

    render(
      <IeloeHubBatchPanel
        branches={[
          {
            id: 10,
            organization_id: 1,
            branch_code: 'VNR-HUB',
            branch_name: 'Virudhunagar Hub',
            is_hub: true,
            city: 'Virudhunagar',
            state: 'Tamil Nadu',
            pincode: '626001',
            address: 'VNR',
            contact_email: 'vnr@demo.example',
            contact_phone: '9876543210',
            operating_status: 'ACTIVE',
            is_active: true,
          } as any,
        ]}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText('LF-2026-900001')).toBeInTheDocument();
      expect(screen.getByText('BATCH-VNR-1122')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Hash Sort/i }));
    await waitFor(() => {
      expect(sortSpy).toHaveBeenCalledWith({ tracking_or_id: 'LF-2026-900001', hub_id: 10 });
    });

    fireEvent.click(screen.getByRole('button', { name: /Pack FFD Batches/i }));
    await waitFor(() => {
      expect(packSpy).toHaveBeenCalledWith({ hub_id: 10 });
    });
  });

  it('uses dropdown parcel & branch selectors inside AgentCashCodPanel instead of raw IDs', async () => {
    vi.spyOn(financeApi, 'getCodSummary').mockResolvedValue({
      cod_collections: [],
      cash_collections: [],
      remittances: [],
    });
    vi.spyOn(parcelApi, 'list').mockResolvedValue([
      { id: 77, tracking_number: 'LF-2026-777777', receiver_city: 'Sivakasi' } as any,
    ]);
    vi.spyOn(branchApi, 'list').mockResolvedValue([
      { id: 12, branch_name: 'Sivakasi Hub', branch_code: 'SVK-HUB' } as any,
    ]);

    render(<AgentCashCodPanel />);
    await waitFor(() => {
      expect(screen.getByLabelText('Select Parcel')).toBeInTheDocument();
      expect(screen.getByText(/LF-2026-777777/)).toBeInTheDocument();
    });
  });
});
