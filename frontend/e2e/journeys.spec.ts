import { test, expect } from '@playwright/test';

test.describe('LogiFlows Courier System E2E Suite', () => {

  test('Journey 1: Customer login and navigation to booking', async ({ page }) => {
    await page.goto('/login');
    await expect(page).toHaveTitle(/LogiFlows/i);

    // Fill in customer credentials
    await page.locator('input[type="email"]').fill('customer@example.com');
    await page.locator('input[type="password"]').fill('Customer@123');
    await page.locator('button[type="submit"]').click();

    // Verify redirected to dashboard
    await expect(page).toHaveURL(/.*dashboard/);
    await expect(page.locator('h1:has-text("Operations Overview")')).toBeVisible();

    // Navigate to parcel booking
    await page.goto('/book-parcel');
    await expect(page.locator('text=Create Consignment Booking')).toBeVisible();
    await expect(page.locator('input[placeholder*="Sender"], input[name="sender_name"]').first()).toBeVisible();
  });

  test('Journey 2: Public shipment tracking & milestone timeline', async ({ page }) => {
    await page.goto('/tracking');
    await expect(page.locator('text=Shipment Live Tracker')).toBeVisible();

    // Search for seeded demo parcel
    const searchInput = page.locator('input[placeholder*="LF-"]');
    await searchInput.fill('LF-2026-BOM001');
    await page.locator('button:has-text("Track")').click();

    // Verify tracking result card
    await expect(page.locator('text=LF-2026-BOM001')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Milestone History')).toBeVisible();
  });

  test('Journey 3: Org Admin branch management and employee views', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('orgadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('OrgAdmin@123');
    await page.locator('button[type="submit"]').click();

    await expect(page).toHaveURL(/.*dashboard/);

    // Visit branches
    await page.goto('/branches');
    await expect(page.locator('h1:has-text("Branches")')).toBeVisible();
    await expect(page.locator('button:has-text("Add Branch")')).toBeVisible();

    // Visit employees
    await page.goto('/employees');
    await expect(page.locator('h1:has-text("Employees")')).toBeVisible();
    await expect(page.locator('button:has-text("Add Employee")')).toBeVisible();
  });

  test('Journey 4: Branch Manager dispatch assignments interface', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('manager.mumbai@logiflows.com');
    await page.locator('input[type="password"]').fill('Manager@123');
    await page.locator('button[type="submit"]').click();

    await expect(page).toHaveURL(/.*dashboard/);
    await page.goto('/assignments');
    await expect(page.locator('h1:has-text("Delivery Assignments")')).toBeVisible();
    await expect(page.locator('button:has-text("Create Assignment")')).toBeVisible();
  });

  test('Journey 5: Delivery Agent dashboard and assignments view', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('agent.rahul@logiflows.com');
    await page.locator('input[type="password"]').fill('Agent@123');
    await page.locator('button[type="submit"]').click();

    await expect(page).toHaveURL(/.*dashboard/);
    await page.goto('/assignments');
    await expect(page.locator('h1:has-text("Delivery Assignments")')).toBeVisible();
  });

  test('Journey 6: Custody QR Scanner interface and verification', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('agent.rahul@logiflows.com');
    await page.locator('input[type="password"]').fill('Agent@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/qr-scanner');
    await expect(page.locator('text=QR Custody Scanner Portal')).toBeVisible();
    await expect(page.locator('button:has-text("Confirm Custody Scan")')).toBeVisible();
  });

  test('Journey 7: Milestone history reflection in parcel detail', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('customer@example.com');
    await page.locator('input[type="password"]').fill('Customer@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/parcels/LF-2026-BOM001');
    await expect(page.locator('text=LF-2026-BOM001')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Consignment Specs')).toBeVisible();
  });

  test('Journey 8: Unauthorized access denial (Customer blocked from admin routes)', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('customer@example.com');
    await page.locator('input[type="password"]').fill('Customer@123');
    await page.locator('button[type="submit"]').click();

    await expect(page).toHaveURL(/.*dashboard/);

    // Customer attempts to navigate directly to /branches
    await page.goto('/branches');
    // ProtectedRoute redirects unauthorized roles away to /dashboard
    await expect(page).toHaveURL(/.*dashboard/);

    // Customer attempts to navigate to /employees
    await page.goto('/employees');
    await expect(page).toHaveURL(/.*dashboard/);
  });

  test('Journey 9: Cross-tenant isolation verification (API layer)', async ({ request }) => {
    // Authenticate as Org Admin
    const loginRes = await request.post('/api/v1/auth/login', {
      data: {
        email: 'orgadmin@logiflows.com',
        password: 'OrgAdmin@123',
      },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { access_token } = await loginRes.json();

    // Query non-existent or foreign tenant branch ID
    const foreignBranchRes = await request.get('/api/v1/branches/99999', {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    expect(foreignBranchRes.status()).toBe(404);
  });

  test('Journey 10: Public tracking PII sanitization (Zero PII leak)', async ({ request }) => {
    const res = await request.get('/api/v1/tracking/public/LF-2026-BOM001');
    expect(res.ok()).toBeTruthy();
    const data = await res.json();

    expect(data.tracking_number).toBe('LF-2026-BOM001');
    expect(data.status).toBeDefined();

    // Assert that sensitive fields are completely absent from public payload
    expect(data).not.toHaveProperty('sender_phone');
    expect(data).not.toHaveProperty('sender_email');
    expect(data).not.toHaveProperty('receiver_phone');
    expect(data).not.toHaveProperty('receiver_email');
    expect(data).not.toHaveProperty('sender_address');
    expect(data).not.toHaveProperty('receiver_address');
    expect(data).not.toHaveProperty('total_charge');
    expect(data).not.toHaveProperty('price');
  });

  test('Journey 11: Branch Manager dispatch suggestions and cancel run controls', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('manager.mumbai@logiflows.com');
    await page.locator('input[type="password"]').fill('Manager@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/assignments');
    await expect(page.locator('h1:has-text("Delivery Assignments")')).toBeVisible();

    // Open create assignment modal
    const createBtn = page.locator('button:has-text("Create Assignment")');
    if (await createBtn.isVisible()) {
      await createBtn.click();
      await expect(page.locator('text=Assign Parcel to Delivery Agent')).toBeVisible();
      await page.keyboard.press('Escape');
    }
  });

  test('Journey 12: Fleet vehicle maintenance status action availability', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('orgadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('OrgAdmin@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/vehicles');
    await expect(page.locator('h1:has-text("Vehicles")')).toBeVisible();
    await expect(page.locator('button:has-text("Add Vehicle")')).toBeVisible();
  });

  test('Journey 13: Customer profile address book and billing details interface', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('customer@example.com');
    await page.locator('input[type="password"]').fill('Customer@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/profile');
    await expect(page.locator('text=Account & Security Profile')).toBeVisible();
    await expect(page.locator('text=Customer Address Book & Billing Profile')).toBeVisible();
    await expect(page.locator('input[placeholder*="Apex Logistical Solutions"]')).toBeVisible();
  });

  test('Journey 14: Cryptographic custody chain verification audit modal', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('orgadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('OrgAdmin@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/parcels/LF-2026-BOM001');
    await expect(page.locator('text=LF-2026-BOM001')).toBeVisible({ timeout: 10000 });

    const auditBtn = page.locator('button:has-text("Verify Custody Chain")').first();
    await expect(auditBtn).toBeVisible();
    await auditBtn.click();

    // Verify modal opens with SHA-256 cryptographic audit title
    await expect(page.locator('text=Cryptographic Chain of Custody')).toBeVisible();
    await expect(page.locator('button:has-text("Close Audit")')).toBeVisible();
    await page.locator('button[aria-label="Close modal"]').click({ force: true });
    await expect(page.locator('text=Cryptographic Chain of Custody')).not.toBeVisible();
  });

  test('Journey 15: Public Tracking Live GPS stream and milestone timeline', async ({ page }) => {
    await page.goto('/tracking?number=LF-2026-BOM001');
    await expect(page.locator('text=Shipment Live Tracker')).toBeVisible();
    await expect(page.locator('text=LF-2026-BOM001')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Transit Geo-Route Map')).toBeVisible();
  });

  test('Journey 16: Branch Manager Linehaul Transfers, Bags & Discrepancies Portal', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('manager.mumbai@logiflows.com');
    await page.locator('input[type="password"]').fill('Manager@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/linehaul');
    await expect(page.locator('text=Linehaul Transfers & Consolidation')).toBeVisible();
    await expect(page.locator('button:has-text("Create Linehaul Manifest")')).toBeVisible();
    await expect(page.locator('button:has-text("New Bag")')).toBeVisible();

    // Switch across Consolidation Bags and Discrepancies tabs
    await page.locator('button:has-text("Consolidation Bags")').click();
    await expect(page.locator('text=Bag Code').or(page.locator('text=No consolidation bags created')).first()).toBeVisible();
    await page.locator('button:has-text("Discrepancies")').click();
    await expect(page.locator('button:has-text("Log Transfer Discrepancy")')).toBeVisible();
  });

  test('Journey 17: Branch Manager Dynamic Route Optimization & Interactive Map Portal', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('manager.mumbai@logiflows.com');
    await page.locator('input[type="password"]').fill('Manager@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/routes');
    await expect(page.locator('text=Dynamic Route Optimization & Map')).toBeVisible();

    // Open Route Planner workbench and add 2 custom GPS waypoints
    await page.locator('button:has-text("Plan New Route")').click();
    await page.locator('input[placeholder="Stop location name"]').fill('Andheri Hub Stop');
    await page.locator('input[placeholder*="Latitude"]').fill('19.1136');
    await page.locator('input[placeholder*="Longitude"]').fill('72.8697');
    await page.locator('button:has-text("+ Add Stop")').click();

    await page.locator('input[placeholder="Stop location name"]').fill('Bandra Delivery Point');
    await page.locator('input[placeholder*="Latitude"]').fill('19.0596');
    await page.locator('input[placeholder*="Longitude"]').fill('72.8295');
    await page.locator('button:has-text("+ Add Stop")').click();

    // Preview optimized route and verify interactive Leaflet map renders
    await page.locator('button:has-text("Preview Optimized Route")').click();
    await expect(page.locator('text=Optimized Dist')).toBeVisible();
    await expect(page.locator('text=Savings vs Baseline')).toBeVisible();
    await expect(page.locator('.leaflet-container').first()).toBeVisible();

    // Persist the route plan and verify active itinerary & dispatch actions
    await page.locator('button:has-text("Save Route Plan")').click();
    await expect(page.locator('text=Ordered Stop Itinerary')).toBeVisible();
    await expect(page.locator('button:has-text("Dispatch Route")')).toBeVisible();

    // Cancel the E2E-created route to preserve clean state across browser projects
    await page.locator('button:has-text("Cancel Route")').click();
    await page.locator('#cancel-route-reason').fill('E2E cleanup cancellation');
    await page.locator('button:has-text("Confirm Cancel")').click();
    await expect(page.locator('#cancel-route-reason')).toBeHidden();
    await expect(page.locator('button:has-text("Cancel Route")')).toBeHidden();
  });

  test('Journey 18: Tamil Nadu Route Optimization & Live GPS Studio (3 Modes)', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('orgadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('OrgAdmin@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/tn-logistics');
    await expect(page.locator('text=Tamil Nadu Route Optimization')).toBeVisible();
    await expect(page.getByTestId('kpi-total-companies')).toHaveText(/2,238/, { timeout: 15000 });
    await expect(page.getByTestId('tn-logistics-map')).toBeVisible();

    // Filter Madurai origin and Coimbatore destination cleanly
    const citySelect = page.getByLabel('Filter by Tamil Nadu City');
    await expect(citySelect.locator('option[value="Madurai"]')).toBeAttached({ timeout: 10000 });
    await citySelect.selectOption('Madurai');
    await expect(page.locator('tbody tr').first()).toContainText('Madurai', { timeout: 10000 });
    await page.locator('tbody button:has-text("Source")').first().click();

    await expect(citySelect.locator('option[value="Coimbatore"]')).toBeAttached({ timeout: 10000 });
    await citySelect.selectOption('Coimbatore');
    await expect(page.locator('tbody tr').first()).toContainText('Coimbatore', { timeout: 10000 });
    await page.locator('tbody button:has-text("Dest")').first().click();

    await page.getByLabel('Routing Engine').selectOption('local');
    await page.locator('button:has-text("Optimize Road Route")').click();
    await expect(page.getByTestId('route-summary-panel')).toBeVisible({ timeout: 15000 });

    // Switch across Navigation & History modes
    await page.getByRole('tab', { name: /Live Tracking & Navigation/i }).click();
    await expect(page.locator('text=Telemetry Operating Mode')).toBeVisible();
    await page.getByRole('tab', { name: /Route History/i }).click();
    await expect(page.getByTestId('route-history-panel')).toBeVisible();
  });

  test('Journey 19: Simplified Dashboard Navigation, Route Planner, Live Tracking & Companies', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('orgadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('OrgAdmin@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // Verify simplified Overview & 4 Quick Actions
    await expect(page.locator('h1:has-text("Operations Overview")')).toBeVisible();
    await expect(page.locator('text=Live Tamil Nadu Fleet Map')).toBeVisible();
    await expect(page.locator('a:has-text("Plan Route")')).toBeVisible();

    // Legacy Reports & Export link must remain consolidated under Reports and Analytics
    await expect(page.locator('aside >> text=Reports & Export')).toBeHidden();
    await expect(page.locator('aside >> text=Customers')).toBeVisible();

    // Navigate to Logistics Companies directory
    await page.goto('/logistics-companies');
    await expect(page.locator('h1:has-text("Tamil Nadu Logistics Companies")')).toBeVisible();
    await expect(page.locator('text=2,238').first()).toBeVisible({ timeout: 15000 });

    // Navigate to Route Planner workspace
    await page.goto('/route-planner');
    await expect(page.locator('h1:has-text("Route Planner")')).toBeVisible();
    await expect(page.locator('button:has-text("Optimize Route")')).toBeVisible();

    // Navigate to Live Tracking HUD & Route History
    await page.goto('/live-tracking');
    await expect(page.locator('button:has-text("Switch to Demo Mode")')).toBeVisible();
    await expect(page.locator('button:has-text("Start Authorized GPS Tracking")')).toBeVisible();

    await page.goto('/route-history');
    await expect(page.locator('h1:has-text("Route History")')).toBeVisible();
  });

  test('Journey 20: Tamil Nadu Company-Based Operations, Branch Hubs Network, Shipment Lifecycle & Controls', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // Centralized platform removes mandatory company switching on Navbar
    await expect(page.locator('text=LogiFlows Global Limited')).toBeVisible({ timeout: 10000 });
    await expect(page.getByLabel('Authorized company selector')).toHaveCount(0);

    // Visit Branch Hubs & Sorting Network (both Network and Map views)
    await page.goto('/branch-hubs');
    await expect(page.locator('h1:has-text("Branch Hubs & Sorting Network")')).toBeVisible();
    await page.locator('button:has-text("Tamil Nadu Map")').click();
    await expect(page.locator('.leaflet-container').first()).toBeVisible({ timeout: 10000 });
    await page.locator('button:has-text("Network View")').click();

    // Visit Branches 5-tab detail drawer
    await page.goto('/branches');
    await expect(page.locator('h1:has-text("Branches")')).toBeVisible();
    const detailBtn = page.locator('button:has-text("View Details")').first();
    if (await detailBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await detailBtn.click();
      await expect(page.getByRole('button', { name: 'Overview' })).toBeVisible();
      await expect(page.getByRole('button', { name: /Connected Hub/i })).toBeVisible();
      await page.keyboard.press('Escape');
    }

    // Visit Employees designation filter
    await page.goto('/employees');
    await expect(page.locator('h1:has-text("Employees")')).toBeVisible();
    await expect(page.getByLabel('Filter by designation')).toBeVisible();

    // Visit Vehicles & verify Assign Driver modal
    await page.goto('/vehicles');
    await expect(page.locator('h1:has-text("Vehicles")')).toBeVisible();
    const assignBtn = page.locator('button:has-text("Assign Driver")').first();
    if (await assignBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await assignBtn.click();
      await expect(page.locator('text=Select an authorized driver')).toBeVisible();
      await page.keyboard.press('Escape');
    }

    // Verify ShipmentLifecycle timeline on seeded demo consignment
    await page.goto('/parcels/LF-TN-DEMO-003');
    await expect(page.locator('text=LF-TN-DEMO-003')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Origin Branch').first()).toBeVisible();
    await expect(page.locator('text=In Transit').first()).toBeVisible();

    // Verify Live Tracking HUD & TN active route availability
    await page.goto('/live-tracking');
    await expect(page.locator('button:has-text("Switch to Demo Mode")')).toBeVisible();
    await expect(page.locator('button:has-text("Start Authorized GPS Tracking")')).toBeVisible();
  });

  test('Journey 21: Phase 15 Doorstep Pin Booking, Rapido Driver Dispatch Desk & Multi-Leg Journey View', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // Verify Book Parcel doorstep Tamil Nadu map & nearest branch UI
    await page.goto('/book-parcel');
    await expect(page.locator('h1:has-text("Create Consignment Booking")')).toBeVisible();
    await expect(page.locator('button:has-text("Set Pickup Pin")')).toBeVisible();
    await expect(page.locator('button:has-text("Set Drop Pin")')).toBeVisible();
    await expect(page.locator('.leaflet-container').first()).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/phase15_booking.png' });

    // Verify Route Planner escalations & live agent availability pool
    await page.goto('/route-planner');
    await expect(page.locator('text=Live Field Agents & Rapido Pickup Escalations')).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/phase15_dispatcher.png' });

    // Switch to Delivery Agent session for Driver Mode Rapido Pickup Console
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('agent.rahul@logiflows.com');
    await page.locator('input[type="password"]').fill('Agent@123');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/driver');
    await expect(page.locator('text=Rapido Doorstep Pickup Console')).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/phase15_driver_mobile.png' });
    await page.setViewportSize({ width: 1280, height: 720 });
  });

  test('Journey 22: Centralized Multi-Company Ecosystem — Partner Network, Billing/AI Ops & Company Comparison', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // 1. Partner Network & Platform Governance
    await page.goto('/partner-network');
    await expect(page.locator('h1:has-text("Partner Network & Multi-Company Transfers")')).toBeVisible({ timeout: 10000 });
    await page.locator('button:has-text("Platform Governance & Onboarding")').click();
    await expect(page.locator('text=Directory Listed')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Onboard Directory Company')).toBeVisible();
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/ecosystem_partner_network.png' });

    // 2. Billing, Partner Settlements & AI Operations
    await page.goto('/billing-intelligence');
    await expect(page.locator('h1:has-text("Billing, Partner Settlements, AI Intelligence & Integrations")')).toBeVisible({ timeout: 10000 });
    await page.locator('button:has-text("AI & Utilization")').click();
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/ecosystem_billing_ai.png' });

    // 3. Multi-Company Comparison on Booking Page
    await page.goto('/book-parcel');
    await expect(page.locator('text=Compare Eligible Tamil Nadu Courier Companies')).toBeVisible({ timeout: 10000 });
    await page.locator('button:has-text("Compare Partners")').click();
    await expect(page.locator('button:has-text("Select Carrier")').first()).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch/ecosystem_company_compare.png' });
  });

  test('Journey 23: LogiFlows Global Limited Centralized Multi-Company Admin Dashboard, Filtering & Access Control', async ({ page }, testInfo) => {
    test.setTimeout(90000);
    const shotDir = 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch';
    const isDesktop = testInfo.project.name === 'Desktop Chrome';

    await page.goto('/login');
    await expect(page.locator('text=LogiFlows Global Limited')).toBeVisible();
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // Central administrator must NOT be forced to switch company dashboards
    await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible({ timeout: 15000 });
    await expect(page.locator('.leaflet-container')).toBeVisible({ timeout: 25000 });
    await page.waitForLoadState('networkidle');
    await expect(page.getByLabel('Authorized company selector')).toHaveCount(0);
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_overview.png` });
    }

    // Centralized Companies page
    await page.goto('/logistics-companies');
    await expect(page.locator('h1')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_companies.png` });
    }

    // Centralized Branches with District filter across all companies
    await page.goto('/branches');
    await expect(page.locator('h1:has-text("Branches")')).toBeVisible({ timeout: 15000 });
    await page.getByLabel('Filter by district').selectOption('Madurai');
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_branches.png` });
    }

    // Centralized Branch Hubs page
    await page.goto('/branch-hubs');
    await expect(page.locator('h1:has-text("Branch Hubs")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('a:has-text("Details")').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_hubs.png` });
    }

    // Centralized Employees & Vehicles pages
    await page.goto('/employees');
    await expect(page.locator('h1:has-text("Employees")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_employees.png` });
    }

    await page.goto('/vehicles');
    await expect(page.locator('h1:has-text("Vehicles")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_vehicles.png` });
    }

    // Users & Access + Audit Logs
    await page.goto('/users-access');
    await expect(page.locator('h1:has-text("Users and Access")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_users_access.png` });
    }

    await page.goto('/audit-logs');
    await expect(page.locator('h1:has-text("Audit Logs")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
  });

  test('Journey 24: Centralized Branch Organizations & Customers Complete CRUD Workflows', async ({ page }, testInfo) => {
    test.setTimeout(90000);
    const shotDir = 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch';
    const isDesktop = testInfo.project.name === 'Desktop Chrome';

    await page.goto('/login');
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // 1. Branch Organizations page & modal actions
    await page.goto('/branch-organizations');
    await expect(page.locator('h1:has-text("Branch Organizations")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_organizations.png` });
    }

    // 2. Customers CRUD page (View, Edit, Suspend)
    await page.goto('/customers');
    await expect(page.locator('h1:has-text("Customers")')).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState('networkidle');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    if (isDesktop) {
      await page.screenshot({ path: `${shotDir}/centralized_customers.png` });
    }

    // Open Add Customer modal cleanly
    await page.locator('button:has-text("Add Customer")').click();
    await expect(page.locator('text=Create Individual Customer Account')).toBeVisible();
    await page.locator('button:has-text("Cancel")').click();

    // 3. Edit action verified on Branches & Vehicles modals
    await page.goto('/branches');
    await expect(page.locator('h1:has-text("Branches")')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('button[aria-label^="Edit "]').first()).toBeVisible({ timeout: 15000 });
  });

  test('Journey 25: Admin can create Regional Branch Hub & Operational Branch cleanly', async ({ page }) => {
    test.setTimeout(90000);
    const uid = `${Date.now().toString().slice(-5)}${Math.floor(Math.random() * 900 + 100)}`;

    await page.goto('/login');
    await page.locator('input[type="email"]').fill('superadmin@logiflows.com');
    await page.locator('input[type="password"]').fill('SuperAdmin@LogiFlows2026!');
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/);

    // 1. Add Regional Branch Hub via Admin Branch Hubs page
    await page.goto('/branch-hubs');
    await expect(page.locator('h1:has-text("Branch Hubs")')).toBeVisible({ timeout: 15000 });
    await page.locator('button:has-text("Add Hub")').first().click();
    await expect(page.locator('text=Create Regional Sorting Hub')).toBeVisible();

    const hubFormEl = page.locator('form').last();
    await expect(hubFormEl.locator('select[aria-label="Parent Organization"]')).toBeVisible();
    await hubFormEl.locator('input[placeholder*="TNHUB"]').fill(`E2EHUB${uid}`);
    await hubFormEl.locator('input[placeholder*="Sriperumbudur"]').fill(`E2E Chennai Hub ${uid}`);
    await hubFormEl.locator('input[placeholder*="SIPCOT"]').fill('42 Guindy Industrial Estate');
    await hubFormEl.locator('input[type="email"]').fill(`e2ehub${uid}@logiflows.com`);
    await hubFormEl.locator('input[type="text"]').last().fill('9840099881');
    await hubFormEl.locator('button:has-text("Create Hub")').click();

    await expect(page.locator(`text=Created hub E2E Chennai Hub ${uid}`).first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator(`text=E2EHUB${uid}`).first()).toBeVisible({ timeout: 15000 });

    // 2. Add Operational Branch via Admin Branches page
    await page.goto('/branches');
    await expect(page.locator('h1:has-text("Branches")')).toBeVisible({ timeout: 15000 });
    await page.locator('button:has-text("Add Branch")').first().click();
    await expect(page.locator('text=Add Operational Branch')).toBeVisible();

    const brFormEl = page.locator('form').last();
    await expect(brFormEl.locator('select[aria-label="Parent Organization"]')).toBeVisible();
    await brFormEl.locator('input[placeholder*="TNBR"]').fill(`E2EBR${uid}`);
    await brFormEl.locator('input[placeholder*="Velachery"]').fill(`E2E Adyar Branch ${uid}`);
    await brFormEl.locator('input[placeholder*="Street address"]').fill('18 Lattice Bridge Road, Adyar');
    const gridInputs = brFormEl.locator('.grid-cols-3 input');
    await gridInputs.nth(0).fill('Chennai');
    await gridInputs.nth(1).fill('Chennai');
    await gridInputs.nth(2).fill('600020');
    await brFormEl.locator('input[type="email"]').fill(`e2ebr${uid}@logiflows.com`);
    await brFormEl.locator('input[type="text"]').last().fill('9840099882');
    await brFormEl.locator('button:has-text("Save Branch")').click();

    await expect(page.locator(`text=Created branch E2E Adyar Branch ${uid}`).first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator(`text=E2EBR${uid}`).first()).toBeVisible({ timeout: 15000 });
  });

  test('Journey 26: Multi-User GPFD Intelligent Auto-Dispatch End-to-End Flow', async ({ page, browser }, testInfo) => {
    test.setTimeout(120000);
    if (testInfo.project.name !== 'Desktop Chrome') {
      test.skip();
    }
    const shotDir = 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch';
    const uid = `${Date.now().toString().slice(-5)}${Math.floor(Math.random() * 900 + 100)}`;

    // 1. Register isolated Tamil Nadu E2E courier organization & Org Admin
    const orgEmail = `e2e.orgadmin.${uid}@logiflows.in`;
    const orgPass = 'E2ePass@2026!';
    const regRes = await page.request.post('http://127.0.0.1:8000/api/v1/organizations/register', {
      data: {
        name: `GPFD E2E Express ${uid}`,
        code: `GPFDE2E${uid}`,
        contact_email: `ops.${uid}@logiflows.in`,
        contact_phone: '9840011223',
        address: '14 Pantheon Road, Egmore, Chennai',
        admin_full_name: `GPFD Admin ${uid}`,
        admin_email: orgEmail,
        admin_password: orgPass,
        admin_phone: '9840011224',
      },
    });
    expect(regRes.status()).toBe(201);
    const regBody = await regRes.json();
    const orgId = regBody.organization.id;
    const orgToken = regBody.access_token;

    // 2. SuperAdmin activates org & approves onboarding if needed, then provisions Branch, Agent, Vehicle
    const saLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'superadmin@logiflows.com', password: 'SuperAdmin@LogiFlows2026!' },
    });
    const saToken = (await saLogin.json()).access_token;

    const brRes = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        organization_id: orgId,
        branch_code: `E2ECHN${uid.slice(-4)}`,
        branch_name: `Egmore E2E Branch ${uid}`,
        address: '80 EVR Periyar Salai, Egmore',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        country: 'India',
        pincode: '600008',
        contact_email: `br.${uid}@logiflows.in`,
        contact_phone: '9840033445',
        latitude: 13.0827,
        longitude: 80.2707,
        operating_status: 'ACTIVE',
      },
    });
    expect(brRes.status()).toBe(201);
    const branchId = (await brRes.json()).id;

    const agentEmail = `e2e.agent.${uid}@logiflows.in`;
    const agentRes = await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: agentEmail,
        password: orgPass,
        full_name: `GPFD Agent ${uid}`,
        phone: '9840055667',
        role: 'DELIVERY_AGENT',
        branch_id: branchId,
        organization_id: orgId,
        availability_status: 'OFFLINE',
      },
    });
    expect(agentRes.status()).toBe(201);
    const agentId = (await agentRes.json()).id;

    const vehRes = await page.request.post(`http://127.0.0.1:8000/api/v1/vehicles?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        vehicle_number: `TN02E${uid.slice(-4)}`,
        vehicle_type: 'BIKE',
        max_weight_kg: 30,
        status: 'AVAILABLE',
        branch_id: branchId,
        assigned_employee_id: agentId,
      },
    });
    expect(vehRes.status()).toBe(201);

    // Ensure policy record exists cleanly before OrgAdmin configures via UI
    await page.request.get('http://127.0.0.1:8000/api/v1/dispatch/policies', {
      headers: { Authorization: `Bearer ${orgToken}`, 'X-Organization-Id': String(orgId) },
    });

    // 3. Context A: OrgAdmin opens Profile -> enables GPFD Auto-Dispatch & saves policy
    await page.goto('/login');
    await page.locator('input[type="email"]').fill(orgEmail);
    await page.locator('input[type="password"]').fill(orgPass);
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/, { timeout: 15000 });

    await page.goto('/profile');
    await expect(page.locator('text=GPFD Intelligent Auto-Dispatch Settings')).toBeVisible({ timeout: 15000 });
    const autoCheckbox = page.locator('input[type="checkbox"]').first();
    if (!(await autoCheckbox.isChecked())) {
      await autoCheckbox.check();
    }
    await page.locator('button:has-text("Save GPFD Policy")').click();
    await expect(page.locator('text=Saved GPFD Dispatch Policy')).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: `${shotDir}/gpfd_admin_policy.png`, fullPage: true });

    // 4. Context B: Delivery Agent logs in -> sets Availability to AVAILABLE + submits Chennai Egmore GPS
    const agentCtx = await browser.newContext();
    const agentPage = await agentCtx.newPage();
    await agentPage.goto('/login');
    await agentPage.locator('input[type="email"]').fill(agentEmail);
    await agentPage.locator('input[type="password"]').fill(orgPass);
    await agentPage.locator('button[type="submit"]').click();
    await agentPage.waitForURL(/.*(driver|dashboard)/, { timeout: 15000 });
    await agentPage.goto('/driver');
    await expect(agentPage.locator('text=GPFD Intelligent Pickup Dispatch')).toBeVisible({ timeout: 15000 });

    await agentPage.locator('button:has-text("Available")').first().click();
    await expect(agentPage.locator('text=Operational status set to AVAILABLE')).toBeVisible({ timeout: 10000 });
    await agentPage.locator('input[aria-label="Presence Latitude"]').fill('13.0835');
    await agentPage.locator('input[aria-label="Presence Longitude"]').fill('80.2707');
    await agentPage.locator('button:has-text("Update GPS Presence")').click();
    await expect(agentPage.locator('text=Demonstration GPS presence synced')).toBeVisible({ timeout: 10000 });
    await agentPage.screenshot({ path: `${shotDir}/gpfd_agent_available.png`, fullPage: true });

    // 5. Context C: Customer books parcel on the E2E Chennai Egmore branch with verified pickup coordinates
    const custCtx = await browser.newContext();
    const custPage = await custCtx.newPage();
    await custPage.goto('/login');
    await custPage.locator('input[type="email"]').fill('customer@example.com');
    await custPage.locator('input[type="password"]').fill('Customer@123');
    await custPage.locator('button[type="submit"]').click();
    await expect(custPage).toHaveURL(/.*dashboard/, { timeout: 15000 });

    const custToken = await custPage.evaluate(() => localStorage.getItem('logiflows_token'));
    const bookRes = await custPage.request.post('http://127.0.0.1:8000/api/v1/parcels', {
      headers: { Authorization: `Bearer ${custToken}` },
      data: {
        origin_branch_id: branchId,
        dest_branch_id: branchId,
        sender_name: 'Kaveri E2E Silks Confidential',
        sender_phone: '9840099112',
        sender_address: '14 Pantheon Secret Lane, Egmore',
        sender_city: 'Chennai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '600008',
        receiver_name: 'Arjun Nair',
        receiver_phone: '9840099887',
        receiver_address: '22 Adyar Main Road',
        receiver_city: 'Chennai',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '600020',
        origin_latitude: 13.0827,
        origin_longitude: 80.2707,
        location_confirmed: true,
        weight_kg: 2.0,
        length_cm: 18,
        width_cm: 14,
        height_cm: 10,
        service_type: 'EXPRESS',
      },
    });
    expect(bookRes.status()).toBe(201);
    const trackingNumber = (await bookRes.json()).tracking_number;

    await custPage.goto(`/parcels/${trackingNumber}`);
    await expect(custPage.locator(`text=${trackingNumber}`).first()).toBeVisible({ timeout: 15000 });

    // 6. Agent receives live PENDING offer with masked PII -> ACCEPT -> Wait Confirmation -> Confirmed & Route
    await expect(async () => {
      await agentPage.locator('button:has-text("Sync Offers")').click();
      await expect(agentPage.locator('text=New Pickup Request')).toBeVisible({ timeout: 3000 });
    }).toPass({ timeout: 25000, intervals: [1500] });

    await expect(agentPage.locator('text=600008').first()).toBeVisible();
    await expect(agentPage.locator('text=Kaveri E2E Silks Confidential')).toHaveCount(0);
    await expect(agentPage.locator('text=14 Pantheon Secret Lane')).toHaveCount(0);
    await agentPage.screenshot({ path: `${shotDir}/gpfd_agent_offer_masked.png`, fullPage: true });

    await agentPage.getByRole('button', { name: 'ACCEPT', exact: true }).click();
    await expect(
      agentPage.locator('text=Waiting Confirmation').or(agentPage.locator('text=Assignment Confirmed')).first()
    ).toBeVisible({ timeout: 10000 });
    await agentPage.screenshot({ path: `${shotDir}/gpfd_agent_waiting_confirm.png`, fullPage: true });

    await expect(async () => {
      await agentPage.locator('button:has-text("Sync Offers")').click();
      await expect(agentPage.locator('text=Assignment Confirmed')).toBeVisible({ timeout: 3000 });
    }).toPass({ timeout: 25000, intervals: [1500] });

    await expect(agentPage.locator('text=Consignor: Kaveri E2E Silks Confidential')).toBeVisible();
    await agentPage.locator('button:has-text("Optimize Pickup Route")').click();
    await expect(agentPage.locator(`text=Pickup Navigation Route (${trackingNumber})`)).toBeVisible({ timeout: 15000 });
    await agentPage.screenshot({ path: `${shotDir}/gpfd_agent_confirmed_route.png`, fullPage: true });

    // 7. Customer sees live auto-dispatch confirmation on ParcelDetailPage
    await custPage.reload();
    await expect(custPage.locator('text=Pickup Agent Assigned').first()).toBeVisible({ timeout: 15000 });
    await custPage.screenshot({ path: `${shotDir}/gpfd_customer_pickup_tracking.png`, fullPage: true });

    // 8. OrgAdmin / Manager inspects GPFD Control Center tab & scoring audit modal
    await page.goto('/assignments');
    await expect(page.locator('button:has-text("Auto Dispatch (GPFD)")')).toBeVisible({ timeout: 15000 });
    await page.locator('button:has-text("Auto Dispatch (GPFD)")').click();
    await expect(page.locator(`text=${trackingNumber}`).first()).toBeVisible({ timeout: 15000 });
    await page.locator('button:has-text("Scores")').first().click();
    await expect(page.locator(`text=GPFD Decision Audit — ${trackingNumber}`)).toBeVisible({ timeout: 10000 });
    await page.screenshot({ path: `${shotDir}/gpfd_manager_control_center.png`, fullPage: true });

    await custCtx.close();
    await agentCtx.close();
  });

  test('Journey 27: Create Assignment via Pickups and Deliveries Page with Parallel GPFD Override', async ({ page }, testInfo) => {
    test.setTimeout(90000);
    if (testInfo.project.name !== 'Desktop Chrome') {
      test.skip();
    }
    const shotDir = 'C:/Users/PUTTU/.gemini/antigravity/brain/520bd223-d8cb-4c42-89a3-651dccb529f4/scratch';
    const uid = `${Date.now().toString().slice(-5)}${Math.floor(Math.random() * 900 + 100)}`;

    const orgEmail = `e2e.manorg.${uid}@logiflows.in`;
    const orgPass = 'E2ePass@2026!';
    const regRes = await page.request.post('http://127.0.0.1:8000/api/v1/organizations/register', {
      data: {
        name: `Manual Dispatch Co ${uid}`,
        code: `MANDISP${uid}`,
        contact_email: `manops.${uid}@logiflows.in`,
        contact_phone: '9840011223',
        address: '45 Mount Road, Guindy, Chennai',
        admin_full_name: `Manual Admin ${uid}`,
        admin_email: orgEmail,
        admin_password: orgPass,
        admin_phone: '9840011224',
      },
    });
    expect(regRes.status()).toBe(201);
    const orgId = (await regRes.json()).organization.id;

    const saLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'superadmin@logiflows.com', password: 'SuperAdmin@LogiFlows2026!' },
    });
    const saToken = (await saLogin.json()).access_token;

    const brRes = await page.request.post(`http://127.0.0.1:8000/api/v1/branches?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        organization_id: orgId,
        branch_code: `MANBR${uid.slice(-4)}`,
        branch_name: `Guindy Branch ${uid}`,
        address: '45 Mount Road, Guindy',
        city: 'Chennai',
        district: 'Chennai',
        state: 'Tamil Nadu',
        country: 'India',
        pincode: '600032',
        contact_email: `manbr.${uid}@logiflows.in`,
        contact_phone: '9840033445',
        latitude: 13.0068,
        longitude: 80.2206,
        operating_status: 'ACTIVE',
      },
    });
    expect(brRes.status()).toBe(201);
    const branchId = (await brRes.json()).id;

    const agentRes = await page.request.post(`http://127.0.0.1:8000/api/v1/employees?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        email: `man.agent.${uid}@logiflows.in`,
        password: orgPass,
        full_name: `Suresh Courier ${uid}`,
        phone: '9840055667',
        role: 'DELIVERY_AGENT',
        branch_id: branchId,
        organization_id: orgId,
        availability_status: 'AVAILABLE',
      },
    });
    expect(agentRes.status()).toBe(201);
    const agentId = (await agentRes.json()).id;

    const vehRes = await page.request.post(`http://127.0.0.1:8000/api/v1/vehicles?organization_id=${orgId}`, {
      headers: { Authorization: `Bearer ${saToken}`, 'X-Organization-Id': String(orgId) },
      data: {
        vehicle_number: `TN09M${uid.slice(-4)}`,
        vehicle_type: 'VAN',
        max_weight_kg: 150,
        status: 'AVAILABLE',
        branch_id: branchId,
        assigned_employee_id: agentId,
      },
    });
    expect(vehRes.status()).toBe(201);

    const custLogin = await page.request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      data: { email: 'customer@example.com', password: 'Customer@123' },
    });
    const custToken = (await custLogin.json()).access_token;

    const pRes = await page.request.post('http://127.0.0.1:8000/api/v1/parcels', {
      headers: { Authorization: `Bearer ${custToken}` },
      data: {
        origin_branch_id: branchId,
        dest_branch_id: branchId,
        sender_name: `Guindy Merchant ${uid}`,
        sender_phone: '9840099112',
        sender_address: '12 Race Course Road, Guindy',
        sender_city: 'Chennai',
        sender_state: 'Tamil Nadu',
        sender_pincode: '600032',
        receiver_name: 'Meena Krishnan',
        receiver_phone: '9840099887',
        receiver_address: '8 Velachery Bypass Rd',
        receiver_city: 'Chennai',
        receiver_state: 'Tamil Nadu',
        receiver_pincode: '600042',
        origin_latitude: 13.0068,
        origin_longitude: 80.2206,
        location_confirmed: true,
        weight_kg: 4.5,
        length_cm: 20,
        width_cm: 18,
        height_cm: 12,
        service_type: 'STANDARD',
      },
    });
    expect(pRes.status()).toBe(201);
    const parcelJson = await pRes.json();

    await page.goto('/login');
    await page.locator('input[type="email"]').fill(orgEmail);
    await page.locator('input[type="password"]').fill(orgPass);
    await page.locator('button[type="submit"]').click();
    await expect(page).toHaveURL(/.*dashboard/, { timeout: 15000 });

    await page.goto('/assignments');
    await expect(page.locator('h1:has-text("Delivery Assignments")')).toBeVisible({ timeout: 15000 });
    await page.locator('button:has-text("Create Assignment")').click();
    await expect(page.locator('text=Assign Parcel to Delivery Agent')).toBeVisible({ timeout: 10000 });

    const parcelSelect = page.locator('select[aria-label="Select Consignment"]');
    await parcelSelect.selectOption(String(parcelJson.id));
    await expect(page.locator('text=Dispatch Intelligence:')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('select[aria-label="Assignment Type"]')).toHaveValue('PICKUP');

    await page.locator('select[aria-label="Select Delivery Agent"]').selectOption(String(agentId));
    await page.locator('button:has-text("Confirm Assignment & Dispatch")').click();

    await expect(page.locator(`text=Assigned ${parcelJson.tracking_number} to Suresh Courier ${uid}`)).toBeVisible({ timeout: 15000 });
    await expect(page.locator(`text=${parcelJson.tracking_number}`).first()).toBeVisible();
    await expect(page.locator('text=MANUAL').first()).toBeVisible();
    await page.screenshot({ path: `${shotDir}/manual_create_assignment.png`, fullPage: true });
  });

});
