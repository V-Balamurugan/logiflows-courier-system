import { test, expect } from '@playwright/test';
import * as fs from 'fs';

const SHOT_DIR =
  process.env.SCREENSHOT_DIR ||
  'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/manual_e2e_shots';

test.describe('Manual-First Courier Workflow Multi-Role E2E Suite', () => {
  test.beforeAll(() => {
    fs.mkdirSync(SHOT_DIR, { recursive: true });
  });

  test('Logi@123 Login, Manual Booking Review, Eligible-Agent Manual Assignment, Agent Accept, Pickup QR & Linehaul Manifest UI', async ({
    browser,
  }) => {
    test.setTimeout(120_000);
    const consoleErrors: string[] = [];

    const ctx = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const page = await ctx.newPage();
    page.on('pageerror', (err) => consoleErrors.push(err.message));

    // 1. Verify Manual Workflow Mode & Logi@123 Baseline Login
    const wfRes = await page.request.get('http://127.0.0.1:8000/api/v1/lifecycle/workflow-mode');
    expect(wfRes.status()).toBe(200);
    const wfJson = await wfRes.json();
    expect(wfJson.is_manual_mode).toBe(true);
    expect(wfJson.logistics_workflow_mode).toBe('manual');

    const saLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'superadmin@logiflows.com', password: 'Logi@123' },
    });
    expect(saLogin.status()).toBe(200);
    const saToken = (await saLogin.json()).access_token;

    const uid = `${Date.now().toString().slice(-6)}`;
    const pass = 'Logi@123';

    // 2. Provision isolated TN Company, Origin/Dest Hubs, Manager, Agents, Driver & Fleet Vehicle
    const orgRes = await page.request.post('http://127.0.0.1:8000/api/v1/organizations', {
      headers: { Authorization: `Bearer ${saToken}` },
      data: {
        name: `Manual TN Logistics ${uid}`,
        code: `MTL${uid}`,
        contact_email: `ops.${uid}@logiflows.in`,
      },
    });
    expect(orgRes.status()).toBe(201);
    const orgId = (await orgRes.json()).id;

    const mduRes = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `MDU${uid}`,
        branch_name: `Madurai Central Hub ${uid}`,
        address: '10 West Tower St',
        city: 'Madurai',
        district: 'Madurai',
        state: 'Tamil Nadu',
        pincode: '625001',
        contact_email: `mdu.${uid}@logiflows.in`,
        contact_phone: '9840100001',
        latitude: 9.9252,
        longitude: 78.1198,
        operating_status: 'ACTIVE',
      },
    });
    expect(mduRes.status()).toBe(201);
    const mduId = (await mduRes.json()).id;

    const cheRes = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `CHE${uid}`,
        branch_name: `Chennai Guindy Hub ${uid}`,
        address: '88 Anna Salai',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        pincode: '600032',
        contact_email: `che.${uid}@logiflows.in`,
        contact_phone: '9840200002',
        latitude: 13.0067,
        longitude: 80.2206,
        operating_status: 'ACTIVE',
      },
    });
    expect(cheRes.status()).toBe(201);
    const cheId = (await cheRes.json()).id;

    const mgrEmail = `mgr.${uid}@logiflows.in`;
    const agEmail = `ag.${uid}@logiflows.in`;
    const empMgrRes = await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: mgrEmail,
        password: pass,
        full_name: `Suresh Manager ${uid}`,
        phone: '9840100011',
        role: 'BRANCH_MANAGER',
        branch_id: mduId,
      },
    });
    expect(empMgrRes.status()).toBe(201);

    const empAgRes = await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: agEmail,
        password: pass,
        full_name: `Karthik Pickup ${uid}`,
        phone: '9840100022',
        role: 'DELIVERY_AGENT',
        branch_id: mduId,
        licensed_vehicle_types: 'BIKE,VAN,TRUCK',
      },
    });
    expect(empAgRes.status()).toBe(201);
    const agentId = (await empAgRes.json()).id;

    const vehRes = await page.request.post(`http://127.0.0.1:8000/api/v1/vehicles?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_id: mduId,
        vehicle_number: `TN59M${uid.slice(-4)}`,
        vehicle_type: 'VAN',
        model: 'Tata Ace Gold',
        max_weight_kg: 800,
        assigned_employee_id: agentId,
      },
    });
    expect(vehRes.status()).toBe(201);
    const vehicleId = (await vehRes.json()).id;

    // 3. Customer logs in with Logi@123 and creates parcel via API
    const custLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'customer@example.com', password: 'Logi@123' },
    });
    expect(custLogin.status()).toBe(200);
    const custToken = (await custLogin.json()).access_token;

    const bookRes = await page.request.post('http://127.0.0.1:8000/api/v1/parcels', {
      headers: { Authorization: `Bearer ${custToken}` },
      data: {
        origin_branch_id: mduId,
        dest_branch_id: cheId,
        sender_name: 'Arun Customer',
        sender_phone: '9840111222',
        sender_address: '44 West Masi St',
        sender_city: 'Madurai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '625001',
        receiver_name: 'Lakshmi Chennai',
        receiver_phone: '9840998877',
        receiver_address: '18 Guindy Industrial Estate',
        receiver_city: 'Chennai',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '600032',
        weight_kg: 4.5,
        length_cm: 24,
        width_cm: 18,
        height_cm: 12,
        parcel_type: 'ELECTRONICS',
        service_type: 'EXPRESS',
        payment_method: 'UPI',
      },
    });
    expect(bookRes.status()).toBe(201);
    const parcel = await bookRes.json();
    const tn = parcel.tracking_number;
    expect(parcel.review_status).toBe('PENDING_REVIEW');

    // 4. Branch Manager logs into UI with Logi@123, inspects Parcel Detail, approves Booking Review & Branch Plan
    await page.goto('/login');
    await page.locator('input[type="email"]').fill(mgrEmail);
    await page.locator('input[type="password"]').fill(pass);
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/, { timeout: 15000 });

    await page.goto(`/parcels/${tn}`);
    await expect(page.locator(`text=Manual TN Logistics ${uid}`)).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: /Review Booking & Plan/i }).click();
    await expect(page.locator('text=Manual Booking Review & Branch Plan')).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: `${SHOT_DIR}/manual_01_booking_review.png`, fullPage: false });
    await page.getByRole('button', { name: /Approve Booking & Plan/i }).click();
    await expect(page.locator('text=APPROVED').first()).toBeVisible({ timeout: 10000 });

    // 5. Branch Manager opens AssignmentsPage, checks Manual Operations Center, and manually assigns agent
    await page.goto('/assignments');
    await expect(page.locator('text=MANUAL WORKFLOW MODE (DEFAULT)')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=Manual Operations Center')).toBeVisible();
    await page.getByRole('button', { name: /Create Assignment/i }).click();
    await expect(page.locator('select[aria-label="Select Consignment"]')).toBeVisible({ timeout: 10000 });
    await page.locator('select[aria-label="Select Consignment"]').selectOption(String(parcel.id));
    await page.locator('select[aria-label="Select Delivery Agent"]').selectOption(String(agentId));
    await page.locator('select[aria-label="Select Fleet Vehicle"]').selectOption(String(vehicleId));
    await page.getByRole('button', { name: /Confirm Assignment & Dispatch/i }).click();
    await expect(page.locator('table').getByText(tn).first()).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: `${SHOT_DIR}/manual_02_assignments_center.png`, fullPage: false });

    // 6. Delivery Agent logs in via UI with Logi@123, opens Driver Mode, clicks Accept Assignment
    const agCtx = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const agPage = await agCtx.newPage();
    agPage.on('pageerror', (err) => consoleErrors.push(err.message));

    await agPage.goto('/login');
    await agPage.locator('input[type="email"]').fill(agEmail);
    await agPage.locator('input[type="password"]').fill(pass);
    await agPage.locator('button[type="submit"]').click();
    await agPage.waitForURL(/.*(driver|dashboard)/, { timeout: 15000 });

    await agPage.goto('/driver');
    await expect(agPage.getByText(tn).first()).toBeVisible({ timeout: 15000 });
    await expect(agPage.getByText(`Manual TN Logistics ${uid}`).first()).toBeVisible();
    const acceptBtn = agPage.getByRole('button', { name: /Accept Assignment/i });
    await expect(acceptBtn).toBeVisible({ timeout: 10000 });
    await agPage.screenshot({ path: `${SHOT_DIR}/manual_03_driver_accept_task.png`, fullPage: false });
    await acceptBtn.click();
    await expect(agPage.getByRole('button', { name: /Start Navigation to Sender/i })).toBeVisible({ timeout: 15000 });

    // 7. Complete pickup + origin handover + sort via API cleanly, then verify Linehaul Itemized QR Loading modal in UI
    const agLoginRes = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: agEmail, password: pass },
    });
    const agToken = (await agLoginRes.json()).access_token;

    const mgrLoginRes = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: mgrEmail, password: pass },
    });
    const mgrToken = (await mgrLoginRes.json()).access_token;

    await page.request.post(`http://127.0.0.1:8000/api/v1/lifecycle/parcels/${tn}/confirm-pickup`, {
      headers: { Authorization: `Bearer ${agToken}` },
      data: { qr_payload: tn, latitude: 9.9255, longitude: 78.1201, confirmed_acknowledgment: true },
    });
    await page.request.post(`http://127.0.0.1:8000/api/v1/lifecycle/parcels/${tn}/start-transportation`, {
      headers: { Authorization: `Bearer ${agToken}` },
      data: { latitude: 9.9255, longitude: 78.1201, confirmed_acknowledgment: true },
    });
    await page.request.post(`http://127.0.0.1:8000/api/v1/lifecycle/parcels/${tn}/confirm-branch-arrival`, {
      headers: { Authorization: `Bearer ${agToken}` },
      data: { latitude: 9.9252, longitude: 78.1198 },
    });
    const hoInit = await page.request.post('http://127.0.0.1:8000/api/v1/lifecycle/handovers/initiate', {
      headers: { Authorization: `Bearer ${agToken}` },
      data: { tracking_number: tn, handover_type: 'PICKUP_TO_ORIGIN_BRANCH', qr_payload: tn },
    });
    const hoId = (await hoInit.json()).handover_id;
    await page.request.post(`http://127.0.0.1:8000/api/v1/lifecycle/handovers/${hoId}/confirm`, {
      headers: { Authorization: `Bearer ${mgrToken}` },
      data: { qr_payload: tn },
    });
    await page.request.post(`http://127.0.0.1:8000/api/v1/lifecycle/parcels/${tn}/sort`, {
      headers: { Authorization: `Bearer ${mgrToken}` },
      data: { qr_payload: tn },
    });

    const manRes = await page.request.post('http://127.0.0.1:8000/api/v1/linehaul/manifests', {
      headers: { Authorization: `Bearer ${mgrToken}` },
      data: {
        origin_branch_id: mduId,
        dest_branch_id: cheId,
        vehicle_id: vehicleId,
        driver_id: agentId,
        parcel_ids: [parcel.id],
      },
    });
    expect(manRes.status()).toBe(201);
    const manNumber = (await manRes.json()).manifest_number;

    await page.goto('/linehaul');
    await expect(page.locator('table').getByText(manNumber).first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator('table').getByText(`Manual TN Logistics ${uid}`).first()).toBeVisible();
    await page.getByRole('button', { name: /Verify Item QR/i }).first().click();
    await expect(page.locator(`text=Itemized Loading Scan: ${manNumber}`)).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: `${SHOT_DIR}/manual_04_linehaul_manifest_qr.png`, fullPage: false });
    await page.getByRole('button', { name: /Verify Load QR/i }).click();
    await expect(page.getByText('Loaded', { exact: true }).first()).toBeVisible({ timeout: 10000 });

    expect(consoleErrors).toEqual([]);
    await agCtx.close();
    await ctx.close();
  });
});
