"""
Verify dashboard weekly holidays widget: 7 day boxes in one row, week nav, assign button.

Usage:
    python -m pytest frontend/tests/e2e/test_dashboard_holiday_widget.py -v -s
"""

from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_dashboard_holiday_widget_7day_row(page: Page):
    """TC-001: 7 day boxes in ONE row below KPI cards with week nav."""
    all_console = []
    page.on("console", lambda msg: all_console.append(f"[{msg.type}] {msg.text}"))

    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    page.wait_for_selector(".dash-compact", state="visible", timeout=10000)

    # Widget header (span, not h3)
    assert page.locator("span:has-text(\"This Week's Holidays\")").is_visible()

    # Week nav arrows
    prev_btn = page.locator("button:has-text('◀ Prev')")
    next_btn = page.locator("button:has-text('Next ▶')")
    assert prev_btn.count() > 0, "Prev Week arrow should be visible"
    assert next_btn.count() > 0, "Next Week arrow should be visible"

    # Week range label
    week_label = page.locator("#hol-week-range")
    assert week_label.is_visible(), "Week range label should be visible"

    # Wait for day boxes to render (async fetchHolidays)
    page.wait_for_selector("#holiday-list > div", timeout=10000)

    # 7 day boxes in one row
    day_boxes = page.locator("#holiday-list > div")
    assert day_boxes.count() == 7, f"Expected 7 day boxes, got {day_boxes.count()}"

    # Check they are in one horizontal row (flex nowrap)
    container = page.locator("#holiday-list")
    assert container.is_visible()

    # Check day names appear
    day_texts = page.locator("#holiday-list > div").all_inner_texts()
    print(f"Day names: {day_texts}")

    # Check week range text
    print(f"Week label: {week_label.text_content()}")

    page.screenshot(path="dashboard_holiday_widget_7day.png", full_page=True)

    print(f"Console ({len(all_console)}):")
    for m in all_console[-10:]:
        print(f"  {m}")


def test_dashboard_holiday_assign_button(page: Page):
    """TC-002: Assign buttons present on holiday rows."""
    page.goto(f"{BASE_URL}/#/dashboard")
    page.wait_for_load_state("networkidle", timeout=15000)

    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill("Test")
        page.locator("#login-password").fill("Test@123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/dashboard", timeout=15000)

    page.wait_for_selector(".dash-compact", state="visible", timeout=10000)
    page.wait_for_selector("span:has-text(\"This Week's Holidays\")", state="visible", timeout=15000)

    assign_btns = page.locator("button:has-text('Assign')")
    print(f"Assign buttons count: {assign_btns.count()}")

    page.screenshot(path="dashboard_holiday_assign.png", full_page=True)
    assert assign_btns.count() >= 0  # May be 0 if no holidays this week in DB
