"""
Verify holiday table sort works for Name, Nakshatra, Yoga columns (v1.0.84).

Run: python -m pytest frontend/tests/e2e/test_holiday_sort_v184.py -v -s
"""

from datetime import datetime as _dt
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_holiday_sort_name_nakshatra_yoga(page: Page):
    """TC-001: Sort by Name, Nakshatra, Yoga columns works."""
    page.goto(f"{BASE_URL}/#/holidays", wait_until="domcontentloaded", timeout=30000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=30000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=30000)

    # Click Name header (col 3) - sort ascending alphabetically
    page.locator("#hol-table th[data-sort='name']").click()
    page.wait_for_timeout(800)
    names = [t.strip().replace(" ✦", "") for t in page.locator("#hol-rows td:nth-child(3)").all_inner_texts() if t.strip()]
    assert len(names) > 0, "No name rows"
    assert names == sorted(names), f"Name sort failed: {names[:8]}"

    # Click Nakshatra header (col 7) - sort ascending alphabetically
    page.locator("#hol-table th[data-sort='nakshatra']").click()
    page.wait_for_timeout(800)
    nakshatras = [t.strip() for t in page.locator("#hol-rows td:nth-child(7)").all_inner_texts() if t.strip()]
    assert len(nakshatras) > 0, "No nakshatra rows"
    assert nakshatras == sorted(nakshatras), f"Nakshatra sort failed: {nakshatras[:8]}"

    # Click Yoga header (col 8) - sort ascending alphabetically
    page.locator("#hol-table th[data-sort='yoga']").click()
    page.wait_for_timeout(800)
    yogas = [t.strip() for t in page.locator("#hol-rows td:nth-child(8)").all_inner_texts() if t.strip()]
    assert len(yogas) > 0, "No yoga rows"
    assert yogas == sorted(yogas), f"Yoga sort failed: {yogas[:8]}"

    page.screenshot(path="holiday_sort_v184.png", full_page=True)
    print("Sort verified: Name asc, Nakshatra asc, Yoga asc all correct")
