import { test, expect } from '@playwright/test';

test.describe('Phase 16 AI Delay Prediction & Intelligent ETA E2E', () => {
  test('Super Admin trains, activates ML model, inspects Madurai->Coimbatore delay risk, and Customer sees sanitized ETA window', async ({
    page,
  }, testInfo) => {
    test.setTimeout(150_000);

    const saLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'superadmin@logiflows.com', password: 'Logi@123' },
    });
    expect(saLogin.status()).toBe(200);
    const saToken = (await saLogin.json()).access_token;

    // 1. Trigger a quick 500-shipment synthetic training run & activate ETA + Delay models via API
    const trRes = await page.request.post('http://127.0.0.1:8000/api/v1/ml/training-runs', {
      headers: { Authorization: `Bearer ${saToken}` },
      data: {
        task_type: 'FULL_SUITE',
        allow_synthetic_fallback: true,
        synthetic_shipment_count: 550,
        allow_cross_company: true,
        random_seed: 42,
        run_async: false,
      },
    });
    expect(trRes.status()).toBe(202);
    const runJson = await trRes.json();
    expect(runJson.training_run.status).toBe('COMPLETED');

    const modRes = await page.request.get('http://127.0.0.1:8000/api/v1/ml/models', {
      headers: { Authorization: `Bearer ${saToken}` },
    });
    expect(modRes.status()).toBe(200);
    const models = (await modRes.json()).models || [];
    const candEta = models.find((m: any) => m.task_type === 'END_TO_END_ETA' && m.status === 'CANDIDATE');
    if (candEta) {
      const act = await page.request.post(`http://127.0.0.1:8000/api/v1/ml/models/${candEta.id}/activate`, {
        headers: { Authorization: `Bearer ${saToken}` },
      });
      expect(act.status()).toBe(200);
    }

    // 2. Book an operational Madurai -> Coimbatore parcel under tight deadline
    const uid = `${Date.now().toString().slice(-6)}`;
    const orgRes = await page.request.post('http://127.0.0.1:8000/api/v1/organizations', {
      headers: { Authorization: `Bearer ${saToken}` },
      data: { name: `Phase16 AI Carrier ${uid}`, code: `P16${uid}`, contact_email: `ai.${uid}@logiflows.in` },
    });
    expect(orgRes.status()).toBe(201);
    const orgId = (await orgRes.json()).id;

    const brMdu = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `P16M${uid}`,
        branch_name: `Madurai AI Hub ${uid}`,
        address: 'Anna Nagar',
        city: 'Madurai',
        district: 'Madurai',
        state: 'Tamil Nadu',
        pincode: '625020',
        contact_email: `mdu.${uid}@logiflows.in`,
        contact_phone: '9840100111',
        latitude: 9.9252,
        longitude: 78.1198,
        operating_status: 'ACTIVE',
      },
    });
    expect(brMdu.status()).toBe(201);
    const mduId = (await brMdu.json()).id;

    const brCbe = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `P16C${uid}`,
        branch_name: `Coimbatore AI Hub ${uid}`,
        address: 'RS Puram',
        city: 'Coimbatore',
        district: 'Coimbatore',
        state: 'Tamil Nadu',
        pincode: '641002',
        contact_email: `cbe.${uid}@logiflows.in`,
        contact_phone: '9840100112',
        latitude: 11.0168,
        longitude: 76.9558,
        operating_status: 'ACTIVE',
      },
    });
    expect(brCbe.status()).toBe(201);
    const cbeId = (await brCbe.json()).id;

    const parcelRes = await page.request.post('http://127.0.0.1:8000/api/v1/parcels', {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        origin_branch_id: mduId,
        dest_branch_id: cbeId,
        sender_name: 'Meenakshi Stores',
        sender_phone: '9876540001',
        sender_address: 'Anna Nagar Main Rd',
        sender_city: 'Madurai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '625020',
        receiver_name: 'Kovai Traders',
        receiver_phone: '9876540002',
        receiver_address: 'DB Road RS Puram',
        receiver_city: 'Coimbatore',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '641002',
        weight_kg: 4.5,
        length_cm: 25,
        width_cm: 20,
        height_cm: 15,
        service_type: 'EXPRESS',
      },
    });
    expect(parcelRes.status()).toBe(201);
    const trackingNumber = (await parcelRes.json()).tracking_number;

    // 3. Log in via UI & inspect /ai-intelligence
    await page.goto('/login');
    await page.fill('input[type="email"]', 'superadmin@logiflows.com');
    await page.fill('input[type="password"]', 'Logi@123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/dashboard');

    await page.goto('/ai-intelligence');
    await expect(page.getByText('AI Delay Prediction & Intelligent ETA')).toBeVisible({ timeout: 20_000 });
    await page.fill('input[placeholder*="Search tracking"]', trackingNumber);
    await expect(page.getByText(trackingNumber)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('Unable to load Predictive Logistics intelligence workspace.')).toBeHidden();

    await page.getByRole('button', { name: 'Inspect' }).first().click();
    await expect(page.getByText(`Prediction Breakdown: ${trackingNumber}`)).toBeVisible();
    await expect(page.getByText('Stage Breakdown')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByText(`Prediction Breakdown: ${trackingNumber}`)).toBeHidden();

    await page.getByRole('button', { name: /Models & Training/i }).click();
    await expect(page.getByText('Governed Model Registry')).toBeVisible();
    await expect(page.getByText('Unable to load Predictive Logistics intelligence workspace.')).toBeHidden();
    await page.screenshot({
      path: testInfo.outputPath('ai_intelligence_models.png'),
      fullPage: true,
    });

    // 4. Verify sanitized customer public tracking view shows Estimated Delivery Window
    await page.goto(`/tracking?number=${encodeURIComponent(trackingNumber)}`);
    await expect(page.getByText(trackingNumber)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('Estimated Delivery Window', { exact: true })).toBeVisible({ timeout: 15_000 });
    await page.screenshot({
      path: testInfo.outputPath('public_tracking_eta.png'),
      fullPage: true,
    });
  });
});
