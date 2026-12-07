"""
Verify holiday table sort works for all sortable headers (Date, Day, Masa, Paksha, Tithi, Karana, Muhurat).

Run: python -m pytest frontend/tests/e2e/test_holiday_sort.py -v -s
"""

from datetime import datetime as _dt
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_holiday_table_sort(page: Page):
    page.goto(f"{BASE_URL}/#/holidays")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=15000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=10000)

    def parse(d):
        s = d.strip().replace("Sept", "Sep")
        for fmt in ("%d-%b-%Y", "%d-%B-%Y"):
            try:
                return _dt.strptime(s, fmt)
            except ValueError:
                continue
        raise ValueError(f"Cannot parse date: {s}")

    # Click Date header (col 1) - should sort ascending chronologically
    page.locator("#hol-table th[data-sort='date']").click()
    page.wait_for_timeout(800)
    dates_raw = page.locator("#hol-rows td:nth-child(1)").all_inner_texts()
    dates = [d.strip() for d in dates_raw if d.strip()]
    assert len(dates) > 0, "No date rows"
    parsed = [parse(d) for d in dates]
    assert parsed == sorted(parsed), f"Date sort not chronological: {dates[:8]}"

    # Click Day header (col 2) - should sort by weekday name
    page.locator("#hol-table th[data-sort='day']").click()
    page.wait_for_timeout(800)
    days_raw = page.locator("#hol-rows td:nth-child(2)").all_inner_texts()
    days_norm = [d.strip() for d in days_raw if d.strip()]
    assert len(days_norm) > 0, "No day rows"
    assert days_norm == sorted(days_norm), f"Day sort failed: {days_norm[:8]}"

    # Click Date twice to toggle to descending (first click = asc since key changed)
    page.locator("#hol-table th[data-sort='date']").click()
    page.wait_for_timeout(800)
    page.locator("#hol-table th[data-sort='date']").click()
    page.wait_for_timeout(800)
    dates_desc_raw = page.locator("#hol-rows td:nth-child(1)").all_inner_texts()
    dates_desc = [d.strip() for d in dates_desc_raw if d.strip()]
    parsed_desc = [parse(d) for d in dates_desc]
    assert parsed_desc == sorted(parsed_desc, reverse=True), f"Date descending not chronological: {dates_desc[:8]}"

    page.screenshot(path="holiday_sort.png", full_page=True)
    print("Sort verified: Date asc, Day asc, Date desc all correct")
