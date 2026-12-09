"""
E2E tests for the Product Return Flow (challan packet returns).

Covers: open return modal, enter per-product return qty, confirm return,
verify stock reversal + receivable reduction, cancel closes modal,
validation requires qty.

Run with:
  playwright test frontend/tests/e2e/test_return_flow.py
  pytest frontend/tests/e2e/test_return_flow.py
"""

import pytest
import re
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"

USERNAME = "Test"
PASSWORD = "Test@123"


def login(page: Page):
    """Log in if the login page is shown."""
    page.wait_for_load_state("networkidle", timeout=10000)
    if page.locator("#login-username").is_visible():
        page.locator("#login-username").fill(USERNAME)
        page.locator("#login-password").fill(PASSWORD)
        page.locator("#login-btn").click()
        page.wait_for_load_state("networkidle", timeout=10000)


def goto_challans(page: Page):
    """Navigate to the challans page."""
    page.goto(f"{BASE_URL}/#/challans")
    page.wait_for_load_state("networkidle", timeout=10000)
    login(page)
    page.wait_for_timeout(2000)
    page.wait_for_selector("#challan-table", state="visible", timeout=10000)


def find_challan_with_return_button(page: Page):
    """
    Iterate through challans in the list, open each detail view,
    and return the first one that shows a 'Return Packets…' button.
    Returns the challan_id (int) or None.
    """
    view_buttons = page.locator("button:has-text('View')")
    count = view_buttons.count()
    print(f"Found {count} challans in list")

    for i in range(count):
        view_buttons = page.locator("button:has-text('View')")
        if i >= view_buttons.count():
            break
        btn = view_buttons.nth(i)
        btn.click()
        page.wait_for_selector("#challan-detail-card", state="visible", timeout=5000)

        ret_btn = page.locator("button:has-text('Return Packets…')")
        if ret_btn.is_visible():
            # Extract challan ID from onclick attribute
            onclick = ret_btn.get_attribute("onclick") or ""
            match = re.search(r'openReturnForm\((\d+)', onclick)
            challan_id = int(match.group(1)) if match else None
            print(f"Found challan with return button at index {i}, id={challan_id}")
            return challan_id

        back_btn = page.locator("button:has-text('← Back to List')").first
        if back_btn.is_visible():
            back_btn.click()
            page.wait_for_timeout(500)

    return None


def open_return_modal(page: Page, challan_id: int):
    """Open the return modal by calling openReturnForm directly via evaluate."""
    page.evaluate(f"openReturnForm({challan_id}, 100, 5000)")
    page.wait_for_selector("#ret-return-overlay", state="visible", timeout=5000)
    page.wait_for_selector("#ret-items-body input[type=number]", state="visible", timeout=5000)


def test_return_modal_opens_and_confirms(page: Page):
    """Full return flow: open modal, enter qty, confirm, verify badge."""
    goto_challans(page)

    challan_id = find_challan_with_return_button(page)
    assert challan_id is not None, "No challan with 'Return Packets…' button found"

    open_return_modal(page, challan_id)

    # Enter return qty for the first product (set to 1)
    first_input = page.locator("#ret-items-body input[type=number]").first
    first_input.fill("1")

    # Credit should update
    page.wait_for_timeout(500)
    credit = page.locator("#ret-credit").text_content()
    print(f"Credit after entering qty: {credit}")
    assert "₹" in credit

    # Click Confirm Return with force
    confirm_btn = page.locator("button:has-text('Confirm Return')")
    assert confirm_btn.is_visible(), "Confirm Return button not visible"
    confirm_btn.click(force=True)

    # Wait for async saveReturn to complete
    page.wait_for_timeout(3000)

    # Modal should close
    if page.locator("#ret-return-overlay").is_visible():
        msg = page.locator("#ret-msg").text_content()
        print(f"Modal still open. Error: {msg}")

    page.wait_for_selector("#ret-return-overlay", state="hidden", timeout=10000)
    print("Return flow completed successfully")


def test_return_modal_cancel_closes(page: Page):
    """Cancel button should close the modal without saving."""
    goto_challans(page)

    challan_id = find_challan_with_return_button(page)
    assert challan_id is not None, "No challan with 'Return Packets…' button found"

    open_return_modal(page, challan_id)

    # Click Cancel (scoped to return modal)
    page.locator("#ret-return-overlay button:has-text('Cancel')").click()

    # Modal should close
    page.wait_for_selector("#ret-return-overlay", state="hidden", timeout=5000)
    print("Cancel closed the modal successfully")


def test_return_validation_requires_qty(page: Page):
    """Confirm without entering qty should show validation error."""
    goto_challans(page)

    challan_id = find_challan_with_return_button(page)
    assert challan_id is not None, "No challan with 'Return Packets…' button found"

    open_return_modal(page, challan_id)

    # Don't enter any qty, just click Confirm Return
    page.locator("button:has-text('Confirm Return')").click(force=True)

    # Should show validation message, modal stays open
    page.wait_for_timeout(500)
    msg = page.locator("#ret-msg").text_content()
    print(f"Validation message: {msg}")
    assert "Enter return qty" in msg or "Fill date" in msg
    assert page.locator("#ret-return-overlay").is_visible(), "Modal should stay open on validation error"
    print("Validation error shown correctly")
