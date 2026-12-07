"""
Playwright E2E tests for the Holiday Calendar page workflow.

Tests cover:
1. Holiday page loads correctly
2. Enable Editor Mode
3. Edit button opens the form with existing data
4. Edit holiday with Panchanga fields and save
5. Add new holiday

Run with:
  playwright test backend/tests/e2e/test_holiday_e2e.py

Uses Test/Test@123 credentials for login if login screen appears.
"""

import pytest
from playwright.sync_api import Page, expect

BASE_URL = "http://127.0.0.1:8000"
USERNAME = "Test"
PASSWORD = "Test@123"


class TestHolidayPage:
    """Test the Holiday Calendar page workflow end-to-end."""

    @pytest.fixture(autouse=True)
    def setup_page(self, page: Page):
        """Navigate to holidays page before each test, login if needed."""
        page.goto(f"{BASE_URL}/#/holidays")
        page.wait_for_timeout(3000)

        # If login screen appears, log in with Test/Test@123
        login_form = page.locator("#login-form")
        if login_form.is_visible():
            login_form.locator("textbox").first.fill(USERNAME)
            login_form.locator("textbox").nth(1).fill(PASSWORD)
            login_form.locator("button:has-text(\"Sign In\")").click()
            page.wait_for_timeout(3000)
        yield

    def test_holiday_page_loads(self, page: Page):
        """Test that the Holiday page loads with table and columns."""
        # Use specific h2 in main content area
        heading = page.locator("main h2")
        expect(heading).to_contain_text("Holiday Calendar")

        # Check table headers exist
        expect(page.locator("th")).to_contain_text("DATE")
        expect(page.locator("th")).to_contain_text("NAME")
        expect(page.locator("th")).to_contain_text("MASA")

    def test_enable_editor_mode(self, page: Page):
        """Test that Editor Mode toggle works and enables Edit buttons."""
        editor_btn = page.locator("#editor-toggle")
        expect(editor_btn).to_be_visible()

        # Check current state
        pressed = editor_btn.get_attribute("aria-pressed")
        print(f"Editor Mode aria-pressed: {pressed}")

        # Click to enable if off
        if pressed != "true":
            editor_btn.click()
            page.wait_for_timeout(1000)
            pressed = editor_btn.get_attribute("aria-pressed")
            print(f"Editor Mode after click: {pressed}")

        # After enabling, Edit buttons should appear
        edit_btns = page.locator("button:has-text(\"Edit\")")
        count = edit_btns.count()
        print(f"Edit buttons visible: {count}")
        assert count > 0, f"Expected Edit buttons after enabling Editor Mode but got {count}"

    def test_edit_holiday_opens_form(self, page: Page):
        """Test that clicking Edit opens the holiday form with data."""
        # First enable Editor Mode
        editor_btn = page.locator("#editor-toggle")
        pressed = editor_btn.get_attribute("aria-pressed")
        if pressed != "true":
            editor_btn.click()
            page.wait_for_timeout(1000)

        page.wait_for_timeout(2000)

        # Click first Edit button
        edit_btn = page.locator("button:has-text(\"Edit\")").first
        expect(edit_btn).to_be_visible()
        edit_btn.click()

        # Wait for form to open
        page.wait_for_timeout(2000)

        # Check form is visible
        form = page.locator("#hol-form-card")
        expect(form).to_be_visible()

        # Check form fields are populated
        name_field = page.locator("#hol-name")
        expect(name_field).to_be_visible()
        name_value = name_field.input_value()
        assert name_value != "", f"Expected name to be filled but got empty string"

        print(f"Edit form opened for holiday: {name_value}")
        print(f"Date: {page.locator('#hol-date').input_value()}")

        # Close form
        page.locator("text=Cancel").click()

    def test_edit_and_save_holiday(self, page: Page):
        """Test editing a holiday with Panchanga fields."""
        # Enable Editor Mode
        editor_btn = page.locator("#editor-toggle")
        pressed = editor_btn.get_attribute("aria-pressed")
        if pressed != "true":
            editor_btn.click()
            page.wait_for_timeout(1000)

        page.wait_for_timeout(2000)

        # Click first Edit button
        page.locator("button:has-text(\"Edit\")").first.click()
        page.wait_for_timeout(2000)

        # Check form opened
        form = page.locator("#hol-form-card")
        expect(form).to_be_visible()

        # Fill in Panchanga fields
        page.locator("#hol-name").fill("Test Holiday Edited")
        page.locator("#hol-masa").fill("Kartika")
        page.locator("#hol-tithi").fill("Purnima")
        page.locator("#hol-vaara").select_option("Monday")
        page.locator("#hol-nakshatra").fill("Rohini")
        page.locator("#hol-yoga").fill("Siddha")
        page.locator("#hol-karana").fill("Bava")
        page.locator("#hol-festival-vrata").fill("Test Festival")
        page.locator("#hol-muhurat").fill("18:00-19:00")
        page.locator("#hol-is-auspicious").select_option("true")
        page.locator("#hol-region").fill("Test Region")
        page.locator("#hol-notes").fill("Test notes")

        # Click Save
        page.locator("text=Save").click()

        # Wait for save to complete
        page.wait_for_timeout(3000)

        # Check success message
        msg = page.locator("#hol-msg")
        expect(msg).to_contain_text("Holiday updated")

        # Form should close
        expect(form).to_be_hidden()

        # Verify changes in table
        page.wait_for_timeout(2000)
        table_text = page.locator("table").text_content()
        assert "Test Holiday Edited" in table_text, f"Edited holiday name not found in table. Table text: {table_text[:300]}"
        assert "Test Festival" in table_text, f"Edited festival not found in table. Table text: {table_text[:300]}"
        assert "Test Region" in table_text, f"Edited region not found in table. Table text: {table_text[:300]}"

        print("Holiday edit and save test PASSED")

    def test_add_new_holiday(self, page: Page):
        """Test adding a new holiday."""
        # Enable Editor Mode
        editor_btn = page.locator("#editor-toggle")
        pressed = editor_btn.get_attribute("aria-pressed")
        if pressed != "true":
            editor_btn.click()
            page.wait_for_timeout(1000)

        page.wait_for_timeout(2000)

        # Click Add Holiday
        page.locator("text=+ Add Holiday").click()

        # Wait for form to open
        page.wait_for_timeout(2000)

        form = page.locator("#hol-form-card")
        expect(form).to_be_visible()
        expect(page.locator("#hol-form-title")).to_contain_text("Add Holiday")

        # Fill in required fields
        page.locator("#hol-date").fill("2026-12-25")
        page.locator("#hol-name").fill("Christmas Test")
        page.locator("#hol-tithi").fill("Pausha Shukla")
        page.locator("#hol-region").fill("National")

        # Click Save
        page.locator("text=Save").click()

        # Wait for save
        page.wait_for_timeout(3000)

        # Check success message
        msg = page.locator("#hol-msg")
        expect(msg).to_contain_text("Holiday added")

        # Verify new holiday in table
        page.wait_for_timeout(2000)
        table_text = page.locator("table").text_content()
        assert "Christmas Test" in table_text, f"New holiday not found in table. Table text: {table_text[:300]}"
        assert "Pausha Shukla" in table_text, f"New holiday tithi not found in table. Table text: {table_text[:300]}"

        print("Holiday add test PASSED")
