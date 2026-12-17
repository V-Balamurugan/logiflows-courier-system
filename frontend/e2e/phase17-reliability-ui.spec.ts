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

test.describe('Phase 17 Real-Time Notifications, Exceptions, System Health & Responsive UI', () => {
  test('verifies /notifications, /exceptions, /system-health, and /driver across Desktop (1440), Tablet (768), and Mobile (390/320)', async ({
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

    // 1. Notifications Center: Desktop 1440px -> language preference toggle -> mobile 390px & 320px
    await page.goto('/notifications');
    await expect(page.getByRole('heading', { level: 1, name: 'Notification Center' })).toBeVisible({
      timeout: 20_000,
    });
    await assertNoHorizontalOverflow(page, 'Notifications Desktop 1440');

    await page.getByRole('button', { name: /Language & Channels/i }).click();
    await expect(page.getByLabel(/English \(EN\)/i)).toBeVisible();
    await page.waitForTimeout(300);
    await page.getByLabel(/தமிழ் \(TA\)/i).click();
    await expect(page.getByLabel(/தமிழ் \(TA\)/i)).toBeChecked();
    await page.getByRole('button', { name: /Save Preferences/i }).click();
    await expect(page.getByText(/அறிவிப்பு விருப்பங்கள்/i)).toBeVisible({ timeout: 10_000 });

    // Restore English preference so demo seed user remains clean for other tests
    await page.getByLabel(/English \(EN\)/i).click();
    await expect(page.getByLabel(/English \(EN\)/i)).toBeChecked();
    await page.getByRole('button', { name: /Save Preferences/i }).click();
    await expect(page.getByText(/Notification language and channel preferences saved/i)).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole('button', { name: /Inbox/i }).click();
    await page.screenshot({ path: testInfo.outputPath('notifications_desktop.png'), fullPage: true });

    await page.setViewportSize({ width: 768, height: 1024 });
    await assertNoHorizontalOverflow(page, 'Notifications Tablet 768');

    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoHorizontalOverflow(page, 'Notifications Mobile 390');

    await page.setViewportSize({ width: 320, height: 568 });
    await assertNoHorizontalOverflow(page, 'Notifications Mobile 320');

    // 2. Operational Exceptions Center across Mobile 390 & Desktop 1440
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/exceptions');
    await expect(page.getByRole('heading', { level: 1, name: 'Operational Exceptions Center' })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByRole('button', { name: /Run Exception Sweep/i }).click();
    await expect(page.getByText(/Exception scan completed/i)).toBeVisible({ timeout: 10_000 });
    await assertNoHorizontalOverflow(page, 'Exceptions Mobile 390');
    await page.screenshot({ path: testInfo.outputPath('exceptions_mobile.png'), fullPage: true });

    // 3. System Health & Reliability Console: Desktop 1440 & Worker Tick
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/system-health');
    await expect(page.getByRole('heading', { level: 1, name: 'System Health & Reliability Console' })).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible({ timeout: 10_000 });
    await page.getByRole('button', { name: /Tick Platform Worker/i }).click();
    await expect(page.getByText(/Worker sweep executed/i)).toBeVisible({ timeout: 10_000 });
    await assertNoHorizontalOverflow(page, 'System Health Desktop 1440');
    await page.screenshot({ path: testInfo.outputPath('system_health_desktop.png'), fullPage: true });

    // 4. Mobile Driver Mode connectivity badge & layout integrity (390px)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/driver');
    await assertNoHorizontalOverflow(page, 'Driver Mode Mobile 390');

    expect(serverErrors, `Unexpected 5xx responses: ${serverErrors.join(', ')}`).toEqual([]);
  });
});
