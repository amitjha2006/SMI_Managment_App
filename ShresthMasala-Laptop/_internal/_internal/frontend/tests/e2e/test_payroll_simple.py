"""
Simple diagnostic test for the Payroll page.
Just checks if the page loads at all.
"""

import pytest
from playwright.sync_api import Page

BASE_URL = "http://127.0.0.1:8000"


def test_payroll_page_loads(page: Page):
    """Test that the Payroll page loads."""
    page.goto(f"{BASE_URL}/#/payroll")
    page.wait_for_load_state("networkidle", timeout=10000)

    # Print page title and URL for debugging
    print(f"Page title: {page.title()}")
    print(f"Page URL: {page.url}")
    print(f"Page title element: {page.locator('h2').text_content()}")

    # Check if we're on login page
    if page.locator("#login-username").is_visible():
        print("LOGIN PAGE SHOWN - user not authenticated")
        page.locator("#login-username").fill("testuser")
        page.locator("#login-password").fill("testpass123")
        page.locator("#login-btn").click()
        page.wait_for_url("**/#/payroll", timeout=10000)
        page.wait_for_selector("#pay-period", state="visible", timeout=10000)

    # Check for payroll elements
    pay_period = page.locator("#pay-period")
    print(f"pay-period visible: {pay_period.is_visible()}")

    # Take screenshot for debugging
    page.screenshot(path="payroll_page.png")

    assert page.locator("#pay-period").is_visible(), "Pay page should show pay-period input"


def test_login_directly(page: Page):
    """Test direct login."""
    page.goto(f"{BASE_URL}/#/login")
    page.wait_for_selector("#login-username", state="visible", timeout=10000)

    page.locator("#login-username").fill("testuser")
    page.locator("#login-password").fill("testpass123")
    page.locator("#login-btn").click()

    # Wait for redirect
    page.wait_for_url("**/#/payroll", timeout=10000)
    page.wait_for_selector("#pay-period", state="visible", timeout=10000)

    print("Successfully logged in and navigated to payroll")