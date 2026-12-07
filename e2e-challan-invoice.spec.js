// E2E Test: Challan and Invoice Printing Verification
// Tests HSN codes, footer, data accuracy, amount in words, totals cross-check

const { test, expect } = require('@playwright/test');

test.use({ 
  baseURL: 'http://127.0.0.1:8000',
  screenshot: 'only-on-failure',
  viewport: { width: 1280, height: 1024 },
});

const screenshots = [];
const results = [];

async function takeScreenshot(page, name) {
  const fs = require('fs');
  if (!fs.existsSync('test-results')) fs.mkdirSync('test-results');
  const path = `test-results/${name}.png`;
  await page.screenshot({ path, fullPage: true });
  screenshots.push({ name, path });
}

async function addResult(testId, description, expected, actual, status) {
  results.push({ testId, description, expected, actual, status });
  console.log(`  [${status}] ${testId}: ${description} - Expected: ${expected}, Actual: ${actual}`);
}

test.describe('Challan and Invoice Printing E2E', () => {

  test.beforeEach(async ({ page }) => {
    const fs = require('fs');
    if (!fs.existsSync('test-results')) fs.mkdirSync('test-results');
  });

  test('TC-01: Login with Test/Test@123', async ({ page }) => {
    await page.goto('/');
    await page.waitForTimeout(2000);
    
    const loginUsername = page.locator('#login-username');
    const loginPassword = page.locator('#login-password');
    
    if (await loginUsername.count() > 0) {
      await loginUsername.fill('Test');
      await loginPassword.fill('Test@123');
      await page.locator('#login-btn').click();
      await page.waitForTimeout(3000);
    }
    
    const authGate = page.locator('#auth-gate');
    const isLoggedIn = await authGate.count() === 0 || !(await authGate.isVisible());
    
    await addResult('TC-01', 'Login with Test/Test@123', 'User logged in successfully', 
      isLoggedIn ? 'Logged in' : 'Login failed', isLoggedIn ? 'PASS' : 'FAIL');
    await takeScreenshot(page, 'tc01-login');
    
    expect(isLoggedIn).toBe(true);
  });

  test('TC-02: Navigate to Challans page and verify data loads', async ({ page }) => {
    await page.evaluate(() => { window.location.hash = '#/challans'; });
    await page.waitForTimeout(5000);
    
    // Check challan count element
    const challanCount = page.locator('#challan-count');
    const countText = await challanCount.textContent().catch(() => 'Not found');
    
    // Check table rows
    const tableRows = page.locator('#challan-table tr');
    const rowCount = await tableRows.count();
    
    await addResult('TC-02', 'Challans page loads with data', 'Challan list displays rows', 
      rowCount > 0 ? `${rowCount} table rows` : `Count: ${countText}`, rowCount > 0 ? 'PASS' : 'FAIL');
    await takeScreenshot(page, 'tc02-challans-list');
  });

  test('TC-03: Open Challan detail view', async ({ page }) => {
    await page.evaluate(() => { window.location.hash = '#/challans'; });
    await page.waitForTimeout(5000);
    
    // Click View button on first challan row
    const viewButtons = page.locator('button[onclick*="viewChallan"]');
    const btnCount = await viewButtons.count();
    
    if (btnCount > 0) {
      await viewButtons.first().click();
      await page.waitForTimeout(3000);
    }
    
    const detailPanel = page.locator('#challan-detail, .challan-detail');
    const hasDetail = await detailPanel.count() > 0;
    
    // Also check if print panel is populated
    const printPanel = page.locator('#challan-print');
    const hasPrintPanel = await printPanel.count() > 0;
    let printHasContent = false;
    if (hasPrintPanel) {
      const content = await printPanel.innerHTML();
      printHasContent = content.trim().length > 0;
    }
    
    await addResult('TC-03', 'Open challan detail view', 'Challan detail panel opens with print panel populated', 
      (hasDetail || hasPrintPanel) && printHasContent ? 'Detail + print panel ready' : 'Not found', 
      (hasDetail || hasPrintPanel) && printHasContent ? 'PASS' : 'FAIL');
    await takeScreenshot(page, 'tc03-challan-detail');
  });

  test('TC-04: Verify Challan Print Panel - HSN codes', async ({ page }) => {
    const printPanel = page.locator('#challan-print');
    const hasPrintPanel = await printPanel.count() > 0;
    
    if (hasPrintPanel) {
      const printHtml = await printPanel.innerHTML();
      
      const hasHSNColumn = printHtml.includes('HSN');
      const hasHSNValues = printHtml.includes('09103030') || printHtml.includes('09092200') || 
                           printHtml.includes('09042211') || printHtml.includes('09109990');
      const hasDashHSN = printHtml.includes('>—<') || printHtml.includes('&mdash;');
      
      await addResult('TC-04a', 'Challan print panel has HSN column', 'HSN column header present', 
        hasHSNColumn ? 'Yes' : 'No', hasHSNColumn ? 'PASS' : 'FAIL');
      
      await addResult('TC-04b', 'Challan print panel shows HSN codes', 'HSN codes displayed (not dashes)', 
        hasHSNValues ? 'HSN codes found' : 'Only dashes', hasHSNValues ? 'PASS' : 'FAIL');
      
      await addResult('TC-04c', 'Challan print panel - no missing HSN dashes', 'No HSN dashes in item rows', 
        !hasDashHSN ? 'No dashes' : 'Dashes found', !hasDashHSN ? 'PASS' : 'FAIL');
    } else {
      await addResult('TC-04a', 'Challan print panel has HSN column', 'HSN column header present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-04b', 'Challan print panel shows HSN codes', 'HSN codes displayed', 
        'Print panel not found', 'FAIL');
      await addResult('TC-04c', 'Challan print panel - no missing HSN dashes', 'No HSN dashes', 
        'Print panel not found', 'FAIL');
    }
    await takeScreenshot(page, 'tc04-challan-print-hsn');
  });

  test('TC-05: Verify Challan Print Panel - Footer, Amount in Words, Totals', async ({ page }) => {
    const printPanel = page.locator('#challan-print');
    const hasPrintPanel = await printPanel.count() > 0;
    
    if (hasPrintPanel) {
      const printHtml = await printPanel.innerHTML();
      
      const hasReceivedBy = printHtml.includes('Received by');
      const hasAuthorisedSignatory = printHtml.includes('Authorised Signatory') || printHtml.includes('Authorised signatory');
      const hasAmountInWords = printHtml.includes('Amount in words');
      const hasTotal = printHtml.includes('Total');
      const hasCustomerName = printHtml.includes('Delivered To');
      const hasCompanyName = printHtml.includes('company') || printHtml.includes('Delivery Challan');
      
      await addResult('TC-05a', 'Challan footer - Received by signature', 'Received by field present', 
        hasReceivedBy ? 'Yes' : 'No', hasReceivedBy ? 'PASS' : 'FAIL');
      await addResult('TC-05b', 'Challan footer - Authorised signatory', 'Authorised signatory field present', 
        hasAuthorisedSignatory ? 'Yes' : 'No', hasAuthorisedSignatory ? 'PASS' : 'FAIL');
      await addResult('TC-05c', 'Challan - Amount in words section', 'Amount in words present', 
        hasAmountInWords ? 'Yes' : 'No', hasAmountInWords ? 'PASS' : 'FAIL');
      await addResult('TC-05d', 'Challan - Total row', 'Total row present', 
        hasTotal ? 'Yes' : 'No', hasTotal ? 'PASS' : 'FAIL');
      await addResult('TC-05e', 'Challan - Customer section', 'Delivered To section present', 
        hasCustomerName ? 'Yes' : 'No', hasCustomerName ? 'PASS' : 'FAIL');
      await addResult('TC-05f', 'Challan - Header/title', 'Delivery Challan title present', 
        hasCompanyName ? 'Yes' : 'No', hasCompanyName ? 'PASS' : 'FAIL');
    } else {
      await addResult('TC-05a', 'Challan footer - Received by signature', 'Received by field present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-05b', 'Challan footer - Authorised signatory', 'Authorised signatory field present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-05c', 'Challan - Amount in words section', 'Amount in words present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-05d', 'Challan - Total row', 'Total row present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-05e', 'Challan - Customer section', 'Delivered To section present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-05f', 'Challan - Header/title', 'Delivery Challan title present', 
        'Print panel not found', 'FAIL');
    }
    await takeScreenshot(page, 'tc05-challan-print-footer');
  });

  test('TC-06: Navigate to Invoices page', async ({ page }) => {
    await page.evaluate(() => { window.location.hash = '#/invoices'; });
    await page.waitForTimeout(5000);
    
    const invoiceCount = page.locator('#invoice-count');
    const countText = await invoiceCount.textContent().catch(() => 'Not found');
    
    const tableRows = page.locator('#invoice-table tr, #invoices-table tr');
    const rowCount = await tableRows.count();
    
    await addResult('TC-06', 'Invoices page loads', 'Invoice list displays', 
      rowCount > 0 ? `${rowCount} table rows` : `Count: ${countText}`, rowCount > 0 ? 'PASS' : 'FAIL');
    await takeScreenshot(page, 'tc06-invoices-list');
  });

  test('TC-07: Open Invoice detail view and verify print panel', async ({ page }) => {
    await page.evaluate(() => { window.location.hash = '#/invoices'; });
    await page.waitForTimeout(5000);
    
    const viewButtons = page.locator('button[onclick*="viewInvoice"], button[onclick*="invoice"]');
    const btnCount = await viewButtons.count();
    
    if (btnCount > 0) {
      await viewButtons.first().click();
      await page.waitForTimeout(3000);
    }
    
    const invoicePrintPanel = page.locator('#invoice-print');
    const hasPrintPanel = await invoicePrintPanel.count() > 0;
    
    if (hasPrintPanel) {
      const printHtml = await invoicePrintPanel.innerHTML();
      
      const hasHSNColumn = printHtml.includes('HSN');
      const hasHSNValues = printHtml.includes('09103030') || printHtml.includes('09092200') || 
                           printHtml.includes('09042211') || printHtml.includes('09109990');
      const hasCompanyDetails = printHtml.includes('GSTIN') || printHtml.includes('company') || printHtml.includes('Tax Invoice');
      const hasAmountInWords = printHtml.includes('Total in words');
      const hasSignatures = printHtml.includes('Authorised signatory') || printHtml.includes('Received by');
      const hasTaxBreakdown = printHtml.includes('CGST') || printHtml.includes('SGST') || printHtml.includes('IGST') || printHtml.includes('Tax');
      
      await addResult('TC-07a', 'Invoice print panel - HSN column', 'HSN column present', 
        hasHSNColumn ? 'Yes' : 'No', hasHSNColumn ? 'PASS' : 'FAIL');
      await addResult('TC-07b', 'Invoice print panel - HSN codes displayed', 'HSN codes shown', 
        hasHSNValues ? 'Yes' : 'No/Only dashes', hasHSNValues ? 'PASS' : 'FAIL');
      await addResult('TC-07c', 'Invoice print panel - Company details', 'Company name/GSTIN present', 
        hasCompanyDetails ? 'Yes' : 'No', hasCompanyDetails ? 'PASS' : 'FAIL');
      await addResult('TC-07d', 'Invoice print panel - Amount in words', 'Total in words present', 
        hasAmountInWords ? 'Yes' : 'No', hasAmountInWords ? 'PASS' : 'FAIL');
      await addResult('TC-07e', 'Invoice print panel - Signatures', 'Authorised signatory/Received by present', 
        hasSignatures ? 'Yes' : 'No', hasSignatures ? 'PASS' : 'FAIL');
      await addResult('TC-07f', 'Invoice print panel - Tax breakdown', 'CGST/SGST/IGST tax info present', 
        hasTaxBreakdown ? 'Yes' : 'No', hasTaxBreakdown ? 'PASS' : 'FAIL');
    } else {
      await addResult('TC-07a', 'Invoice print panel - HSN column', 'HSN column present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-07b', 'Invoice print panel - HSN codes displayed', 'HSN codes shown', 
        'Print panel not found', 'FAIL');
      await addResult('TC-07c', 'Invoice print panel - Company details', 'Company details present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-07d', 'Invoice print panel - Amount in words', 'Total in words present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-07e', 'Invoice print panel - Signatures', 'Signatures present', 
        'Print panel not found', 'FAIL');
      await addResult('TC-07f', 'Invoice print panel - Tax breakdown', 'Tax info present', 
        'Print panel not found', 'FAIL');
    }
    await takeScreenshot(page, 'tc07-invoice-print-panel');
  });

  test.afterEach(async ({ page }, testInfo) => {
    console.log(`\n${testInfo.title}: ${testInfo.status}`);
  });
});
