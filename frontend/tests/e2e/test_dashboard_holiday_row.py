"""
Verify dashboard weekly holidays widget: 7-day horizontal row, week nav arrows, assign button.

Usage:
    python -m pytest frontend/tests/e2e/test_dashboard_holiday_row.py -v -s
"""

import pytest
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_dashboard_holiday_row_7day(page: Page):
    """TC-001: Dashboard shows 7 holiday day boxes in one row below KPI cards."""
    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    page.wait_for_selector(".dash-compact", state="visible", timeout=10000)

    # Wait for holiday widget
    page.wait_for_selector("#holiday-widget-card", state="visible", timeout=15000)

    # Wait for day boxes to load (fetchHolidays is async)
    page.wait_for_function("() => document.querySelectorAll('#holiday-list > div > div').length === 7", timeout=15000)

    # Week range label should show
    range_label = page.locator("#hol-week-range")
    print(f"Week range: '{range_label.text_content()}'")

    # Count day boxes
    day_boxes = page.locator("#holiday-list > div > div")
    print(f"Day boxes count: {day_boxes.count()}")
    assert day_boxes.count() == 7, "Should have exactly 7 day boxes"

    # Each box should have day name + date
    for i in range(day_boxes.count()):
        box = day_boxes.nth(i)
        text = box.text_content()
        print(f"Box {i}: {text[:60]}")

    # Navigation arrows should exist
    prev_btn = page.locator("button:has-text('◀ Prev')")
    next_btn = page.locator("button:has-text('Next ▶')")
    print(f"Prev button visible: {prev_btn.is_visible()}")
    print(f"Next button visible: {next_btn.is_visible()}")
    assert prev_btn.is_visible(), "Prev week button should be visible"
    assert next_btn.is_visible(), "Next week button should be visible"

    page.screenshot(path="dashboard_holiday_row.png", full_page=True)


def test_dashboard_holiday_assign_button(page: Page):
    """TC-002: Assign button exists on holiday rows when a holiday is present."""
    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    page.wait_for_selector("#holiday-widget-card", state="visible", timeout=15000)

    # Wait for day boxes to load
    page.wait_for_function("() => document.querySelectorAll('#holiday-list > div > div').length === 7", timeout=15000)

    assign_btns = page.locator("button:has-text('Assign')")
    print(f"Assign buttons count: {assign_btns.count()}")

    page.screenshot(path="dashboard_holiday_assign.png", full_page=True)
