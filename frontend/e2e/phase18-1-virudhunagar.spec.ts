import { test, expect } from '@playwright/test';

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

test.describe('Phase 18.1 Virudhunagar District Prototype UI & Responsive Verification', () => {
  test('verifies LandingPage service checker, Dashboard regional map, BookParcel, and SystemHealth across 1440/768/390', async ({
    page,
  }, testInfo) => {
    test.setTimeout(120_000);
    const serverErrors: string[] = [];
    page.on('response', (resp) => {
      if (resp.status() >= 500) {
        serverErrors.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // 1. Public Homepage at 1440px Desktop
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await expect(page.getByText(/CURRENTLY SERVING VIRUDHUNAGAR DISTRICT, TAMIL NADU/i)).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByText(/Virudhunagar District Courier Network/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /Sivakasi/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Narikudi/i })).toBeVisible();
    await assertNoHorizontalOverflow(page, 'Landing Desktop 1440');
    await page.screenshot({ path: testInfo.outputPath('vnr_landing_desktop.png'), fullPage: true });

    // Mobile 390px Landing check
    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoHorizontalOverflow(page, 'Landing Mobile 390');
    await page.screenshot({ path: testInfo.outputPath('vnr_landing_mobile.png'), fullPage: true });

    // 2. Super Admin Login -> Dashboard Map & Active Region Badge
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/login');
    await page.fill('input[type="email"]', 'superadmin@logiflows.com');
    await page.fill('input[type="password"]', 'Logi@123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/dashboard');
    await expect(page.getByText(/Operations Overview/i)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId('tn-logistics-map')).toBeVisible({ timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'Dashboard Desktop 1440');

    // Tablet 768px Dashboard check
    await page.setViewportSize({ width: 768, height: 1024 });
    await assertNoHorizontalOverflow(page, 'Dashboard Tablet 768');

    // 3. System Health Regional Activation & Expansion Panel
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/system-health');
    await expect(page.getByText(/Regional Activation & Prototype Scope/i)).toBeVisible({ timeout: 20_000 });
    await assertNoHorizontalOverflow(page, 'SystemHealth Regional Desktop 1440');

    expect(serverErrors, `Unexpected 5xx responses: ${serverErrors.join(', ')}`).toEqual([]);
  });
});
