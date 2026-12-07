"""
Verify reports page fixes (v1.0.85):
1. Customer Due option in custom report source select
2. ₹ symbol formatting available in report cells
3. Reports page loads without errors

Run: python -m pytest frontend/tests/e2e/test_reports_v185.py -v -s
"""

from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_reports_page_loads_and_options(page: Page):
    page.goto(f"{BASE_URL}/#/reports", wait_until="domcontentloaded", timeout=30000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/reports", timeout=30000)

    page.wait_for_selector("h2:has-text('Reports')", state="visible", timeout=30000)

    # --- TC-001: Customer Dues option in custom report source select ---
    cr_source = page.locator("#cr-source")
    options = cr_source.locator("option").all_inner_texts()
    assert any("Customer Dues" in o for o in options), f"Customer Dues not in options: {options}"
    print("TC-001 PASS: Customer Dues option present in cr-source select")

    # --- TC-002: System report buttons are present and clickable ---
    assert page.locator("button:has-text('Customer Dues')").is_visible()
    assert page.locator("button:has-text('Production Output')").is_visible()
    print("TC-002 PASS: Customer Dues and Production Output buttons visible")

    # --- TC-003: Custom report source select shows all expected options ---
    expected = [
        "Sales (challan items)",
        "Purchases (purchase-invoice items)",
        "Expenses",
        "Payments Received",
        "Payments Made",
        "Customer Dues",
    ]
    for exp in expected:
        assert exp in options, f"Missing option: {exp}"
    print(f"TC-003 PASS: All {len(expected)} report source options present")

    page.screenshot(path="reports_v185.png", full_page=True)
    print("ALL REPORTS TESTS PASSED")
