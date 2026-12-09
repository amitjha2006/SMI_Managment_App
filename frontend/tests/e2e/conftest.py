"""Pytest configuration for frontend E2E tests with Playwright."""

import os

import pytest

TEST_RESULTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "test-results")
os.makedirs(TEST_RESULTS_DIR, exist_ok=True)
os.makedirs(os.path.join(TEST_RESULTS_DIR, "videos"), exist_ok=True)


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Capture screenshot on test failure."""
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        page = item.funcargs.get("page")
        if page:
            safe_name = item.nodeid.replace("::", "_").replace("[", "_").replace("]", "_").replace("/", "_")
            screenshot_path = os.path.join(TEST_RESULTS_DIR, f"{safe_name}_failed.png")
            try:
                page.screenshot(path=screenshot_path, full_page=True)
                print(f"\nScreenshot saved: {screenshot_path}")
            except Exception as e:
                print(f"\nFailed to save screenshot: {e}")
