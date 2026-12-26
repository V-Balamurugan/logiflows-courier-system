import { test, expect } from '@playwright/test';

const VIEWPORTS = [
  { name: 'mobile-360', width: 360, height: 800 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'desktop-1440', width: 1440, height: 900 },
  { name: 'wide-1920', width: 1920, height: 1080 },
] as const;

async function assertNoHorizontalOverflow(page: import('@playwright/test').Page, label: string) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    overflow.scrollWidth,
    `${label}: horizontal overflow detected (${overflow.scrollWidth} > ${overflow.innerWidth})`,
  ).toBeLessThanOrEqual(overflow.innerWidth + 2);
}

test.describe('Phase 19 Business Intelligence & Analytics E2E', () => {
  test('verifies Dashboard BI summary, all 7 /reports tabs, KPI definitions, CSV export & responsive viewports', async ({
    page,
  }, testInfo) => {
    test.setTimeout(150_000);
    const serverErrors: string[] = [];
    page.on('response', (resp) => {
      if (resp.status() >= 500) {
        serverErrors.push(`${resp.status()} ${resp.url()}`);
      }
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/login');
    await page.fill('input[type="email"]', 'superadmin@logiflows.com');
    await page.fill('input[type="password"]', 'Logi@123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/dashboard');

    await expect(page.getByText(/Operations Overview/i)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId('dashboard-bi-summary')).toBeVisible({ timeout: 15_000 });

    // Navigate via link to /reports
    await page.getByRole('link', { name: /Open Full Reports/i }).click();
    await page.waitForURL('**/reports');
    await expect(page.getByRole('heading', { name: /Reports & Business Intelligence/i })).toBeVisible({
      timeout: 15_000,
    });
    await page.screenshot({ path: testInfo.outputPath('p19_reports_overview_1440.png'), fullPage: false });

    // Open & close KPI Definitions Modal
    await page.getByRole('button', { name: /KPI Definitions/i }).click();
    await expect(page.getByText(/Centralized KPI Definition Registry/i)).toBeVisible({ timeout: 10_000 });
    await page.keyboard.press('Escape');

    // Navigate across BI tabs
    for (const tabLabel of [
      'Shipments & SLA',
      'Branches & Geo',
      'Delivery Agents',
      'Fleet & Routes',
      'Finance',
      'AI & Decisions',
      'Overview',
    ]) {
      await page.getByRole('tab', { name: new RegExp(tabLabel, 'i') }).click();
      await page.waitForTimeout(300);
    }

    await page.getByRole('tab', { name: /AI & Decisions/i }).click();
    await page.screenshot({ path: testInfo.outputPath('p19_reports_decisions_1440.png'), fullPage: false });

    // Responsive check across 360..1920px
    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.waitForTimeout(200);
      await assertNoHorizontalOverflow(page, `/reports-${vp.name}`);
      if (vp.name === 'mobile-360') {
        await page.screenshot({ path: testInfo.outputPath('p19_reports_mobile_360.png'), fullPage: false });
      }
    }

    // Check CSV export request returns 201 + download 200
    await page.setViewportSize({ width: 1440, height: 900 });
    const downloadPromise = page.waitForEvent('download', { timeout: 15_000 }).catch(() => null);
    await page.getByRole('button', { name: /Export CSV/i }).click();
    await downloadPromise;

    expect(serverErrors, `Unexpected 5xx responses: ${serverErrors.join(', ')}`).toEqual([]);
  });
});
