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

test.describe('Phase 18 Billing, Dynamic Pricing, Digital Payments, Invoices, COD & Financial Ledger UI', () => {
  test('verifies /billing-intelligence, /book-parcel quotation lock, /driver COD panel across 1440/768/390 viewports', async ({
    page,
  }, testInfo) => {
    test.setTimeout(120_000);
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

    // 1. Billing & Finance Workspace (Desktop 1440px)
    await page.goto('/billing-intelligence');
    await expect(page.getByText(/Financial Operations/i)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/Captured Shipping Revenue/i)).toBeVisible({ timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'Finance Overview Desktop 1440');
    await page.screenshot({ path: testInfo.outputPath('finance_overview_desktop.png'), fullPage: true });

    // Switch across finance tabs cleanly using exact tab button names inside FinanceWorkspacePage
    for (const label of [/^Payments \(/i, /^Invoices \(/i, /^Refunds \(/i, /^Cash & COD$/i, /^Tariffs & Pricing$/i, /^Ledger$/i]) {
      await page.getByRole('button', { name: label }).first().click();
      await page.waitForTimeout(200);
    }

    // Tablet (768px) & Mobile (390px) responsive check
    await page.setViewportSize({ width: 768, height: 1024 });
    await assertNoHorizontalOverflow(page, 'Finance Tablet 768');

    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoHorizontalOverflow(page, 'Finance Mobile 390');
    await page.screenshot({ path: testInfo.outputPath('finance_mobile.png'), fullPage: true });

    // 2. Book Parcel persistent quotation & payment method selector
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/book-parcel');
    await expect(page.getByLabel('Payment Method')).toBeVisible({ timeout: 15_000 });
    await page.getByRole('button', { name: /Lock Official Tax Quotation/i }).click();
    await expect(page.getByText(/Quote #QT-/i)).toBeVisible({ timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'BookParcel Quotation Desktop 1440');

    // 3. Driver Mode mobile Cash & COD Collection panel
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/driver');
    await expect(page.getByText(/Cash & COD Collection \/ Branch Remittance/i)).toBeVisible({ timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'DriverMode COD Mobile 390');
    await page.screenshot({ path: testInfo.outputPath('driver_cod_mobile.png'), fullPage: true });

    expect(serverErrors, `Unexpected 5xx errors: ${serverErrors.join(', ')}`).toHaveLength(0);
  });
});
