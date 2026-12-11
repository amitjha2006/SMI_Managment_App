"""
Playwright configuration for E2E testing of Shresth Masala Industry app.

Run with:
  playwright test frontend/tests/e2e/test_payroll_flow.py
  pytest frontend/tests/e2e/test_payroll_flow.py
"""

from playwright.sync_api import Playwright

base_url = "http://127.0.0.1:8000"


def pytest_configure(config):
    """Configure pytest-playwright."""
    config.option.base_url = base_url


# Playwright test config for pytest-playwright
# See https://playwright.dev/python/docs/test-configuration for options
playwright_options = {
    "baseURL": base_url,
    "headless": True,
    "browserName": "chromium",
    "timeout": 30000,
}