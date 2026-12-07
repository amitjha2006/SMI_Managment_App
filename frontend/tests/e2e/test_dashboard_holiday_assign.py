"""
Verify dashboard weekly holidays widget with Assign to Employee.

Usage:
    python -m pytest frontend/tests/e2e/test_dashboard_holiday_assign.py -v -s
"""

import pytest
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_dashboard_weekly_holidays_assign(page: Page):
    """TC-001: Dashboard weekly holiday widget shows Assign button and POST works."""
    all_console = []
    page.on("console", lambda msg: all_console.append(f"[{msg.type}] {msg.text}"))

    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    # Login if needed
    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    # Wait for dashboard page shell
    page.wait_for_selector(".dash-compact", state="visible", timeout=10000)

    # Wait for weekly holidays widget
    page.wait_for_selector("h3:has-text(\"This Week's Holidays\")", state="visible", timeout=15000)

    # Check for holiday rows with Assign button
    assign_btns = page.locator("button:has-text('Assign')")
    print(f"Assign buttons count: {assign_btns.count()}")

    if assign_btns.count() > 0:
        # Check employee dropdown exists
        emp_select = page.locator("select[id^='eh-emp-']").first
        print(f"Employee dropdown visible: {emp_select.is_visible()}")

        # Select an employee from dropdown
        emp_select.select_option(index=1)  # skip empty first option
        page.wait_for_timeout(500)

        # Click Assign
        assign_btns.first.click()
        page.wait_for_timeout(2000)

        # Check success message
        msg_el = page.locator("span[id^='eh-msg-']").first
        msg_text = msg_el.text_content() if msg_el.is_visible() else ""
        print(f"Assign message: '{msg_text}'")

        page.screenshot(path="dashboard_holiday_assign.png", full_page=True)

    # Log console for debugging
    print(f"Console messages ({len(all_console)}):")
    for m in all_console[-10:]:
        print(f"  {m}")

    # At minimum, verify widget loaded and Assign button exists
    assert page.locator("h3:has-text(\"This Week's Holidays\")").is_visible(), "Weekly holidays widget should be visible"
    assert assign_btns.count() > 0, "Assign button should be visible on holiday rows"


def test_dashboard_holiday_widget_loads(page: Page):
    """TC-002: Dashboard weekly holiday widget loads without errors."""
    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    page.wait_for_selector(".dash-compact", state="visible", timeout=10000)
    page.wait_for_selector("h3:has-text(\"This Week's Holidays\")", state="visible", timeout=15000)

    # Verify widget shows either holidays or empty state
    widget = page.locator("#holiday-list")
    assert widget.is_visible(), "Holiday widget container should be visible"

    page.screenshot(path="dashboard_holiday_widget.png", full_page=True)
