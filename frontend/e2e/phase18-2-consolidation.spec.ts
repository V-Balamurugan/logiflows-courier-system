import { test, expect } from '@playwright/test';

const VIEWPORTS = [
  { name: 'mobile-360', width: 360, height: 800 },
  { name: 'mobile-390', width: 390, height: 844 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'laptop-1024', width: 1024, height: 768 },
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

test.describe('Phase 18.2 Virudhunagar Consolidation & 6-Viewport UI Audit', () => {
  test('verifies Footer corrections, FAQ/partners, 6-step Booking, Dashboard, and zero overflow across 360-1920px', async ({
    page,
  }, testInfo) => {
    test.setTimeout(150_000);
    const serverErrors: string[] = [];
    page.on('response', (resp) => {
      if (resp.status() >= 500) {
        serverErrors.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // 1. Public Homepage + Corrected Footer across all 6 viewports
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await expect(page.getByText(/Reliable courier delivery/i)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/Virudhunagar District Operations Active/i)).toBeVisible();
    await expect(page.getByText(/ISO 9001 & SOC2 Certified/i)).toHaveCount(0);
    await expect(page.getByText(/All Hubs are Operational/i)).toHaveCount(0);

    // Check partner showcase & FAQ accordion
    await expect(page.getByText(/Vaigai Express Cargo/i)).toBeVisible();
    const faqBtn = page.getByRole('button', { name: /Which towns and pincodes are currently supported/i });
    await expect(faqBtn).toBeVisible();
    await faqBtn.click();
    await expect(page.getByText(/11 verified locations in Virudhunagar district/i)).toBeVisible();

    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await assertNoHorizontalOverflow(page, `Landing-${vp.name}`);
      if (vp.name === 'mobile-360' || vp.name === 'desktop-1440') {
        await page.screenshot({ path: testInfo.outputPath(`p18_2_landing_${vp.name}.png`), fullPage: false });
      }
    }

    // 2. Super Admin Login -> Dashboard, Book Parcel 6-step wizard, Finance, SystemHealth
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/login');
    await page.fill('input[type="email"]', 'superadmin@logiflows.com');
    await page.fill('input[type="password"]', 'Logi@123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/dashboard');
    await expect(page.getByText(/Operations Overview/i)).toBeVisible({ timeout: 20_000 });
    await page.screenshot({ path: testInfo.outputPath('p18_2_dashboard_1440.png'), fullPage: false });

    for (const route of ['/book-parcel', '/tracking', '/finance', '/system-health']) {
      await page.goto(route);
      await page.waitForTimeout(500);
      for (const vp of [VIEWPORTS[0], VIEWPORTS[2], VIEWPORTS[4]]) {
        await page.setViewportSize({ width: vp.width, height: vp.height });
        await assertNoHorizontalOverflow(page, `${route}-${vp.name}`);
      }
    }

    // Verify 6-step guided progress bar on Book Parcel
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/book-parcel');
    await expect(page.getByRole('navigation', { name: 'Booking Steps' })).toBeVisible({ timeout: 15_000 });
    await page.screenshot({ path: testInfo.outputPath('p18_2_booking_1440.png'), fullPage: false });

    expect(serverErrors, `Unexpected 5xx responses: ${serverErrors.join(', ')}`).toEqual([]);
  });
});
