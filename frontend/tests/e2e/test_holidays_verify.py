"""
Verify holiday list shows after v1.0.63 fix - external JS file.

Usage:
    python -m pytest frontend/tests/e2e/test_holidays_verify.py -v -s
"""

import pytest
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_holidays_list_shows(page: Page):
    """TC-001: Holiday list should auto-load and show rows."""
    all_console = []
    page.on("console", lambda msg: all_console.append(f"[{msg.type}] {msg.text}"))

    page.goto(f"{BASE_URL}/#/holidays")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=15000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=10000)
    page.wait_for_timeout(3000)

    print(f"Console messages ({len(all_console)}):")
    for m in all_console[:10]:
        print(f"  {m}")

    load_defined = page.evaluate("() => typeof window.loadHolidays === 'function'")
    print(f"window.loadHolidays defined: {load_defined}")

    hol_list_len = page.evaluate("() => window.__holList ? window.__holList.length : 'not defined'")
    print(f"window.__holList length: {hol_list_len}")

    rows = page.locator("#hol-rows tr")
    print(f"Table row count: {rows.count()}")
    if rows.count() > 0:
        print(f"First row: {rows.first.text_content()}")

    msg = page.locator("#hol-msg")
    if msg.is_visible():
        print(f"#hol-msg: '{msg.text_content()}'")

    page.screenshot(path="holidays_verify.png", full_page=True)

    assert load_defined, "window.loadHolidays should be defined"
    assert rows.count() > 0, "Holiday table should have rows"
