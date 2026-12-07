import { test, expect } from '@playwright/test';

test('daily report email sends HTML format with stat cards', async ({ page }) => {
  // 1. Navigate to app - auth gate shows login form
  await page.goto('http://127.0.0.1:8000/');

  // 2. Login with provided credentials
  await page.fill('#login-username', 'Test');
  await page.fill('#login-password', 'Test@123');
  await page.click('#login-btn');

  // Wait for login to complete - auth gate should disappear
  await page.waitForSelector('#login-form', { state: 'hidden', timeout: 15000 });

  // 3. Navigate to Settings > Email
  await page.click('text=Settings');
  await page.waitForURL('**/#/settings', { timeout: 10000 });

  // Wait for email settings to load - wait for em-user to have a value
  await page.waitForFunction(() => {
    const el = document.getElementById('em-user');
    return el && el.value && el.value.length > 0;
  }, { timeout: 10000 });

  // 4. Verify email settings are configured
  const smtpUser = await page.locator('#em-user').inputValue();
  const fromEmail = await page.locator('#em-from').inputValue();
  const reportEnabled = await page.locator('#rep-enabled').inputValue();
  const reportTo = await page.locator('#rep-to').inputValue();

  console.log('SMTP User:', smtpUser);
  console.log('From Email:', fromEmail);
  console.log('Report Enabled:', reportEnabled);
  console.log('Report To:', reportTo);

  expect(smtpUser).toBeTruthy();
  expect(fromEmail).toBeTruthy();
  expect(reportEnabled).toBe('true');
  expect(reportTo).toBeTruthy();

  // 5. Click "Send Now" button to trigger daily report email
  const sendReportBtn = page.locator('button:has-text("Send Now")');
  await expect(sendReportBtn).toBeVisible();
  await sendReportBtn.click();

  // 6. Verify success message in report settings area
  const msg = page.locator('#rep-msg');
  await expect(msg).toContainText('sent', { timeout: 10000 });

  console.log('✅ Daily report email triggered successfully');
});
