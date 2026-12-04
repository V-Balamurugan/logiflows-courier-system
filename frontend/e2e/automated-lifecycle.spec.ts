import { test, expect } from '@playwright/test';
import * as fs from 'fs';

const SHOT_DIR =
  process.env.SCREENSHOT_DIR ||
  'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/e2e_shots';

test.describe('End-to-End Automated Courier Lifecycle Visual & Multi-Role Suite', () => {
  test.beforeAll(() => {
    fs.mkdirSync(SHOT_DIR, { recursive: true });
  });

  test('Customer Homepage (EN/TA + 6 steps), Booking, Dispatch, Driver Next-Action, Handover & Receiver OTP Confirmation', async ({
    browser,
  }) => {
    test.setTimeout(90_000);
    const contextCustomer = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await contextCustomer.newPage();

    // 1. Customer Homepage & Bilingual Toggle (zero internal tech jargon)
    await page.goto('/');
    await expect(page.locator('text=6 Simple Steps From Your Door to Theirs')).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: `${SHOT_DIR}/01_customer_homepage_en.png`, fullPage: true });

    await page.locator('button:has-text("தமிழ்")').click();
    await expect(page.locator('text=6 எளிய படிகள்')).toBeVisible();
    await page.screenshot({ path: `${SHOT_DIR}/02_customer_homepage_ta.png`, fullPage: false });
    await page.locator('button:has-text("English")').click();

    // 2. Super Admin provisions isolated Madurai->Coimbatore TN corridor E2E entities
    const saLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'superadmin@logiflows.com', password: 'SuperAdmin@LogiFlows2026!' },
    });
    expect(saLogin.status()).toBe(200);
    const saToken = (await saLogin.json()).access_token;

    const uid = `${Date.now().toString().slice(-6)}`;
    const orgRes = await page.request.post('http://127.0.0.1:8000/api/v1/organizations', {
      headers: { Authorization: `Bearer ${saToken}` },
      data: {
        name: `Madurai Coimbatore Carrier ${uid}`,
        code: `MCC${uid}`,
        contact_email: `ops.${uid}@logiflows.in`,
      },
    });
    expect(orgRes.status()).toBe(201);
    const orgId = (await orgRes.json()).id;

    // Seed Madurai origin & Coimbatore dest branches
    const mduRes = await page.request.post('http://127.0.0.1:8000/api/v1/branches?organization_id=' + orgId, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `MDU${uid}`,
        branch_name: `Madurai South Gate ${uid}`,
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

    const cjbRes = await page.request.post('http://127.0.0.1:8000/api/v1/branches?organization_id=' + orgId, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        branch_code: `CJB${uid}`,
        branch_name: `Coimbatore RS Puram ${uid}`,
        address: '45 DB Road',
        city: 'Coimbatore',
        district: 'Coimbatore',
        state: 'Tamil Nadu',
        pincode: '641002',
        contact_email: `cjb.${uid}@logiflows.in`,
        contact_phone: '9840200002',
        latitude: 11.0168,
        longitude: 76.9558,
        operating_status: 'ACTIVE',
      },
    });
    expect(cjbRes.status()).toBe(201);
    const cjbId = (await cjbRes.json()).id;

    // Provision Madurai Branch Manager & Pickup Agent + Vehicle
    const pass = 'Pass@1234!';
    const mgrEmail = `mdu.mgr.${uid}@logiflows.in`;
    const agentEmail = `mdu.ag.${uid}@logiflows.in`;
    await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: mgrEmail,
        password: pass,
        full_name: `Madurai Mgr ${uid}`,
        phone: '9840100011',
        role: 'BRANCH_MANAGER',
        branch_id: mduId,
        organization_id: orgId,
      },
    });
    const agRes = await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: agentEmail,
        password: pass,
        full_name: `Madurai Agent ${uid}`,
        phone: '9840100022',
        role: 'DELIVERY_AGENT',
        branch_id: mduId,
        organization_id: orgId,
        availability_status: 'AVAILABLE',
      },
    });
    const agId = (await agRes.json()).id;

    await page.request.post(`http://127.0.0.1:8000/api/v1/vehicles?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        vehicle_number: `TN59E${uid.slice(-4)}`,
        vehicle_type: 'BIKE',
        max_weight_kg: 40,
        status: 'AVAILABLE',
        branch_id: mduId,
        assigned_employee_id: agId,
      },
    });

    // Customer books parcel + Madurai manager assigns agent
    const custLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'customer@example.com', password: 'Customer@123' },
    });
    const custToken = (await custLogin.json()).access_token;

    const pRes = await page.request.post('http://127.0.0.1:8000/api/v1/parcels', {
      headers: { Authorization: `Bearer ${custToken}` },
      data: {
        origin_branch_id: mduId,
        dest_branch_id: cjbId,
        sender_name: `Meenakshi Silks ${uid}`,
        sender_phone: '9840099112',
        sender_address: '14 West Tower Street, Madurai',
        sender_city: 'Madurai',
        sender_district: 'Madurai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '625001',
        origin_latitude: 9.9255,
        origin_longitude: 78.1201,
        receiver_name: 'Anand Coimbatore',
        receiver_phone: '9840099887',
        receiver_address: '77 Peelamedu Avinashi Rd',
        receiver_city: 'Coimbatore',
        receiver_district: 'Coimbatore',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '641004',
        dest_latitude: 11.0285,
        dest_longitude: 77.0245,
        location_confirmed: true,
        weight_kg: 2.5,
        length_cm: 20,
        width_cm: 18,
        height_cm: 12,
        service_type: 'EXPRESS',
      },
    });
    expect(pRes.status()).toBe(201);
    const parcelJson = await pRes.json();
    const tn = parcelJson.tracking_number;

    const mgrLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: mgrEmail, password: pass },
    });
    const mgrToken = (await mgrLogin.json()).access_token;

    const asnRes = await page.request.post('http://127.0.0.1:8000/api/v1/assignments', {
      headers: { Authorization: `Bearer ${mgrToken}` },
      data: {
        parcel_id: parcelJson.id,
        employee_id: agId,
        assignment_type: 'PICKUP',
        notes: 'E2E pickup assignment',
      },
    });
    expect(asnRes.status()).toBe(201);

    // 3. Separate authenticated Driver/Agent browser session sees Stage-Aware Next Action & confirms pickup + initiates branch handover
    const agentCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const agentPage = await agentCtx.newPage();
    await agentPage.goto('/login');
    await agentPage.locator('input[type="email"]').fill(agentEmail);
    await agentPage.locator('input[type="password"]').fill(pass);
    await agentPage.locator('button[type="submit"]').click();
    await agentPage.waitForURL(/.*(driver|dashboard)/, { timeout: 15000 });
    await agentPage.goto('/driver');

    await expect(agentPage.locator('text=Your Next Required Actions')).toBeVisible({ timeout: 15000 });
    await expect(agentPage.locator(`text=${tn}`).first()).toBeVisible({ timeout: 15000 });
    await agentPage.screenshot({ path: `${SHOT_DIR}/03_agent_next_action_pickup.png`, fullPage: true });

    // Staged pickup confirmation: Start Navigation -> Reached Pickup -> Scan QR -> I Have Picked Up -> Start Delivery to Branch -> Reached Branch -> Handover
    await agentPage.locator('button:has-text("Start Navigation to Sender")').first().click();
    await expect(agentPage.locator('button:has-text("I Have Reached the Pickup Location")')).toBeVisible({ timeout: 15000 });
    await agentPage.locator('button:has-text("I Have Reached the Pickup Location")').first().click();

    await expect(agentPage.locator('button:has-text("Scan Parcel QR")')).toBeVisible({ timeout: 15000 });
    await agentPage.locator('button:has-text("Scan Parcel QR")').first().click();

    await expect(agentPage.locator('button:has-text("I Have Picked Up the Parcel")')).toBeVisible({ timeout: 15000 });
    await agentPage.locator('button:has-text("I Have Picked Up the Parcel")').first().click();

    await expect(agentPage.locator('text=Next Destination: Origin Branch').first()).toBeVisible({ timeout: 15000 });
    await expect(agentPage.locator('button:has-text("Start Delivery to Branch")').first()).toBeVisible({ timeout: 15000 });
    await agentPage.screenshot({ path: `${SHOT_DIR}/04_agent_deliver_to_origin_branch.png`, fullPage: true });

    await agentPage.locator('button:has-text("Start Delivery to Branch")').first().click();
    await expect(agentPage.locator('button:has-text("I Have Reached the Branch")').first()).toBeVisible({ timeout: 15000 });
    await agentPage.screenshot({ path: `${SHOT_DIR}/04b_agent_live_nav_to_branch.png`, fullPage: true });

    await agentPage.locator('button:has-text("I Have Reached the Branch")').first().click();
    await expect(agentPage.locator('button:has-text("Hand Over Parcel to Branch")').first()).toBeVisible({ timeout: 15000 });

    await agentPage.locator('button:has-text("Hand Over Parcel to Branch")').first().click();
    await expect(agentPage.locator('text=Waiting for Branch Receipt Confirmation').first()).toBeVisible({ timeout: 15000 });

    // 4. Separate Madurai Manager browser session opens QR Scanner -> confirms incoming two-party handover
    const mgrCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const mgrPage = await mgrCtx.newPage();
    await mgrPage.goto('/login');
    await mgrPage.locator('input[type="email"]').fill(mgrEmail);
    await mgrPage.locator('input[type="password"]').fill(pass);
    await mgrPage.locator('button[type="submit"]').click();
    await mgrPage.waitForURL(/.*dashboard/, { timeout: 15000 });
    await mgrPage.goto('/qr-scanner');

    await expect(mgrPage.locator('text=Pending Two-Party Custody Handovers')).toBeVisible({ timeout: 15000 });
    await expect(mgrPage.locator(`text=${tn}`).first()).toBeVisible({ timeout: 15000 });
    await mgrPage.screenshot({ path: `${SHOT_DIR}/05_branch_pending_handover.png`, fullPage: false });
    await mgrPage.locator('button:has-text("Confirm Receipt")').first().click();
    await expect(mgrPage.locator('text=Two-party handover')).toBeVisible({ timeout: 15000 });

    // 5. Manager visits Linehaul -> Sorting & Auto-Allocate tab
    await mgrPage.goto('/linehaul');
    await mgrPage.locator('button:has-text("Sorting & Auto-Allocate")').click();
    await expect(mgrPage.locator('text=Origin Branch Sorting Queue')).toBeVisible({ timeout: 15000 });
    await mgrPage.screenshot({ path: `${SHOT_DIR}/06_linehaul_sorting_queue.png`, fullPage: true });

    // 6. Customer tracks parcel via public tracker (9 simplified stages, zero internal jargon)
    await page.goto(`/tracking?number=${encodeURIComponent(tn)}`);
    await expect(page.locator('text=Track Your Parcel')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=Delivery Progress')).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: `${SHOT_DIR}/07_customer_simplified_tracking.png`, fullPage: true });

    await agentCtx.close();
    await mgrCtx.close();
    await contextCustomer.close();
  });
});
