"""
Playwright E2E tests for the Payroll page workflow.

Tests cover:
1. Payroll page loads correctly
2. Employee selection and payroll preview
3. Add advance for an employee
4. Add deduction for an employee
5. Request leave for an employee
6. Mark attendance for an employee
7. Run payroll for the month
8. Verify salary register

Run with:
  playwright test backend/tests/e2e/test_payroll_e2e.py
  pytest frontend/tests/e2e/test_payroll_flow.py -v
"""

import pytest
from playwright.sync_api import Page, expect


class TestPayrollPage:
    """Test the Payroll page workflow end-to-end."""

    @pytest.fixture(autouse=True)
    def setup_page(self, page: Page, base_url: str):
        """Navigate to payroll page before each test."""
        page.goto(f"{BASE_URL}/#/payroll")
        # Wait for page to load - SPA router loads content dynamically
        page.wait_for_selector("#pay-period", state="visible", timeout=10000)
        yield

    def test_payroll_page_loads(self, page: Page):
        """Test that the Payroll page loads with all expected elements."""
        # Check page heading
        expect(page.locator("h2")).to_contain_text("Payroll")

        # Check key elements are present
        expect(page.locator("#pay-period")).to_be_visible()
        expect(page.locator("#pay-preview")).to_be_hidden()  # Hidden until preview clicked
        expect(page.locator("#pe-emp")).to_be_visible()  # Employee select
        expect(page.locator("#pe-att-date")).to_be_visible()
        expect(page.locator("#pe-adv-amt")).to_be_visible()
        expect(page.locator("#pe-adv-date")).to_be_visible()
        expect(page.locator("#pe-ded-amt")).to_be_visible()
        expect(page.locator("#pe-ded-type")).to_be_visible()
        expect(page.locator("#pe-lv-from")).to_be_visible()
        expect(page.locator("#pe-lv-to")).to_be_visible()
        expect(page.locator("#pe-lv-type")).to_be_visible()

    def test_employee_dropdown_loads(self, page: Page):
        """Test that employee dropdown loads with employees."""
        emp_select = page.locator("#pe-emp")
        expect(emp_select).to_be_visible()

        # Wait for employees to load from API
        page.wait_for_timeout(3000)

        options = emp_select.locator("option").all()
        assert len(options) > 1, f"Expected >1 option but got {len(options)}"
        # First option should be empty/default
        assert options[0].text_content() == ""

    def test_load_employee_payroll(self, page: Page):
        """Test loading employee payroll details."""
        emp_select = page.locator("#pe-emp")
        page.wait_for_timeout(3000)

        options = emp_select.locator("option").all()
        assert len(options) > 1

        # Select first real employee (skip empty option)
        emp_select.select_option(index=1)

        # Click load button
        page.locator("text=Load").click()

        # Wait for employee details to load
        page.wait_for_timeout(3000)

        # Check that employee info loads
        emp_summary = page.locator("#pe-summary")
        expect(emp_summary).to_be_visible()

    def test_add_advance(self, page: Page):
        """Test adding an advance for an employee."""
        emp_select = page.locator("#pe-emp")
        page.wait_for_timeout(3000)

        emp_select.select_option(index=1)
        page.locator("text=Load").click()
        page.wait_for_timeout(3000)

        # Fill in advance amount
        adv_amt = page.locator("#pe-adv-amt")
        adv_amt.fill("5000")

        # Click Give button
        page.locator("text=Give").click()

        # Should show success message
        page.wait_for_timeout(3000)
        msg = page.locator("#pe-msg")
        expect(msg).to_contain_text("Advance recorded")

    def test_add_deduction(self, page: Page):
        """Test adding a deduction for an employee."""
        emp_select = page.locator("#pe-emp")
        page.wait_for_timeout(3000)

        emp_select.select_option(index=1)
        page.locator("text=Load").click()
        page.wait_for_timeout(3000)

        # Fill in deduction amount
        ded_amt = page.locator("#pe-ded-amt")
        ded_amt.fill("1000")

        # Click Add button
        page.locator("text=Add").click()

        page.wait_for_timeout(3000)
        msg = page.locator("#pe-msg")
        expect(msg).to_contain_text("Deduction recorded")

    def test_add_leave(self, page: Page):
        """Test requesting leave for an employee."""
        emp_select = page.locator("#pe-emp")
        page.wait_for_timeout(3000)

        emp_select.select_option(index=1)
        page.locator("text=Load").click()
        page.wait_for_timeout(3000)

        # Fill in leave dates
        from_date = page.locator("#pe-lv-from")
        to_date = page.locator("#pe-lv-to")

        from_date.fill("2026-11-01")
        to_date.fill("2026-11-02")

        # Click Request button
        page.locator("text=Request").click()

        page.wait_for_timeout(3000)
        msg = page.locator("#pe-msg")
        expect(msg).to_contain_text("Leave requested")

    def test_mark_attendance(self, page: Page):
        """Test marking attendance for an employee."""
        emp_select = page.locator("#pe-emp")
        page.wait_for_timeout(3000)

        emp_select.select_option(index=1)
        page.locator("text=Load").click()
        page.wait_for_timeout(3000)

        # Select present status
        att_status = page.locator("#pe-att-status")
        att_status.select_option("present")

        # Click Mark button
        page.locator("text=Mark").click()

        page.wait_for_timeout(3000)
        msg = page.locator("#pe-msg")
        expect(msg).to_contain_text("Marked")

    def test_preview_payroll(self, page: Page):
        """Test previewing payroll for current month."""
        page.locator("#pay-period").fill("2026-11")
        page.locator("text=Preview month").click()

        page.wait_for_timeout(3000)

        # Check preview loads
        preview = page.locator("#pay-preview")
        expect(preview).to_be_visible()

    def test_run_payroll(self, page: Page):
        """Test running payroll for the current month."""
        page.locator("#pay-period").fill("2026-11")
        page.locator("text=Preview month").click()
        page.wait_for_timeout(3000)

        # Click Run payroll
        page.locator("text=Run payroll for this month").click()

        page.wait_for_timeout(5000)
        msg = page.locator("#pay-msg")
        expect(msg).to_contain_text("Paid")

    def test_salary_register_shows_paid_employees(self, page: Page):
        """Test that salary register shows paid employees."""
        # First run payroll
        page.locator("#pay-period").fill("2026-11")
        page.locator("text=Preview month").click()
        page.wait_for_timeout(3000)
        page.locator("text=Run payroll for this month").click()
        page.wait_for_timeout(5000)

        # Check salary register table
        reg_rows = page.locator("#pay-reg-rows tr")
        expect(reg_rows.count()).to_be_greater_than(0)

        # Check pay total
        total = page.locator("#pay-total")
        expect(total).to_be_visible()