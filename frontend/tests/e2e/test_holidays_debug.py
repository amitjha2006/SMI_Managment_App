"""
Playwright diagnostic - check if DOM elements exist when script runs.

Usage:
    python -m pytest frontend/tests/e2e/test_holidays_debug.py -v -s
"""

import pytest
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_holidays_dom_check(page: Page):
    """Check if DOM elements exist at script execution time."""
    page.goto(f"{BASE_URL}/#/holidays")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=15000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=10000)
    page.wait_for_timeout(3000)

    # Check if elements exist NOW
    el_year = page.evaluate("() => !!document.getElementById('hol-year')")
    el_date = page.evaluate("() => !!document.getElementById('hol-date')")
    el_table = page.evaluate("() => !!document.getElementById('hol-table')")
    el_rows = page.evaluate("() => !!document.getElementById('hol-rows')")
    el_msg = page.evaluate("() => !!document.getElementById('hol-msg')")
    print(f"hol-year exists: {el_year}")
    print(f"hol-date exists: {el_date}")
    print(f"hol-table exists: {el_table}")
    print(f"hol-rows exists: {el_rows}")
    print(f"hol-msg exists: {el_msg}")

    # Try to manually execute the IIFE code step by step
    result = page.evaluate("""() => {
        try {
            const el = document.getElementById("hol-year");
            if (!el) return { error: "hol-year not found" };
            el.value = 2026;
            return { success: true, el_value: el.value };
        } catch (e) {
            return { error: String(e) };
        }
    }""")
    print(f"Manual DOM access: {result}")

    # Check all console messages
    all_console = []
    page.on("console", lambda msg: all_console.append(f"[{msg.type}] {msg.text}"))
    page.wait_for_timeout(1000)
    print(f"Console messages: {all_console[:10]}")

    page.screenshot(path="holidays_dom_check.png", full_page=True)
