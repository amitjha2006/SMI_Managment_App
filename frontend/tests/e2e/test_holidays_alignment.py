"""
Test holiday table alignment and hidden content.

Usage:
    python -m pytest frontend/tests/e2e/test_holidays_alignment.py -v -s
"""

import pytest
from playwright.sync_api import Page, expect

BASE_URL = "http://127.0.0.1:8000"


def test_holiday_table_alignment(page: Page):
    """Check table headers, column widths, hidden content, viewport fit."""
    page.goto(f"{BASE_URL}/#/holidays")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/holidays", timeout=15000)

    page.wait_for_selector("h2:has-text('Holiday Calendar')", state="visible", timeout=10000)
    page.wait_for_timeout(2000)

    # Check header text - are any truncated?
    headers = page.locator("#hol-table th")
    header_count = headers.count()
    print(f"Header count: {header_count}")
    for i in range(header_count):
        h = headers.nth(i)
        print(f"  Header {i}: '{h.text_content()}' (visible={h.is_visible()})")

    # Check if table overflows horizontally
    table_wrap = page.locator("#hol-table-wrap")
    wrap_width = table_wrap.evaluate("el => el.clientWidth")
    table_width = page.locator("#hol-table").evaluate("el => el.scrollWidth")
    print(f"Table wrap width: {wrap_width}, table scrollWidth: {table_width}")
    print(f"Table overflows: {table_width > wrap_width}")

    # Check all data cells visible (no ellipsis overflow)
    first_data_row = page.locator("#hol-rows tr").first
    cells = first_data_row.locator("td")
    cell_count = cells.count()
    print(f"Cell count in first row: {cell_count}")
    for i in range(cell_count):
        c = cells.nth(i)
        text = c.text_content()
        print(f"  Cell {i}: '{text}' (length={len(text)})")

    # Check horizontal scrollbar on table-wrap
    has_scroll = table_wrap.evaluate("el => el.scrollWidth > el.clientWidth")
    print(f"Table-wrap has horizontal overflow: {has_scroll}")

    # Check window horizontal scroll
    window_overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
    print(f"Window has horizontal overflow: {window_overflow}")

    # Check muhurat cell specifically - get innerHTML
    muhurat_cell = page.locator("#hol-rows tr td:nth-child(11)")
    if muhurat_cell.count() > 0:
        muhurat_html = muhurat_cell.first.evaluate("el => el.innerHTML")
        print(f"Muhurat cell innerHTML: '{muhurat_html}' (chars: {[hex(ord(c)) for c in muhurat_html]})")

    # Call API directly to check muhurat values
    token = page.evaluate("() => window.Auth ? window.Auth.getToken() : null")
    api_resp = page.request.get(f"{BASE_URL}/holidays", headers={
        "Content-Type": "application/json",
        **({"Authorization": f"Bearer {token}"} if token else {}),
    })
    api_data = api_resp.json()
    if isinstance(api_data, list) and len(api_data) > 0:
        first = api_data[0]
        print(f"First holiday muhurat from API: '{first.get('muhurat')}'")
        print(f"First holiday muhurat repr: {repr(first.get('muhurat'))}")

    page.screenshot(path="holidays_alignment.png", full_page=True)

    # Assertions
    assert header_count == 12, f"Expected 12 headers, got {header_count}"
    assert not table_width > wrap_width, "Table should not overflow wrap"
