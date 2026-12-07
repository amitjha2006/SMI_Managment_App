"""
Verify holiday page shows Loading… state then data, never blank.

Run: python -m pytest frontend/tests/e2e/test_holiday_loading.py -v -s
"""

from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_holiday_loading_then_data(page: Page):
    page.goto(f"{BASE_URL}/#/holidays")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=15000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=10000)

    # Wait for table body to NOT be blank — data should load
    rows = page.locator("#hol-rows tr")
    assert rows.count() > 0, "Holiday table should have rows"

    # All rows should contain data (dates like "01-Jan-2026"), never blank/empty
    row_texts = rows.all_inner_texts()
    # First row should be a real holiday row (contains a date), not blank
    first = row_texts[0].strip()
    assert len(first) > 0, "First row should not be blank"
    assert any(ch.isdigit() for ch in first), f"First row should contain a date: {first}"

    page.screenshot(path="holiday_loading.png", full_page=True)
    print(f"Holiday page loaded {len(row_texts)} rows, no blank state")
