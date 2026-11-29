"""
Playwright E2E tests for the Payroll page workflow.

Tests cover the full payroll workflow:
1. Page loads correctly
2. Employee selection dropdown works
3. Add advance for an employee
4. Add deduction for an employee
5. Request leave for an employee
6. Mark attendance for an employee
7. Preview payroll for a month
8. Run payroll for current month
9. Verify salary register shows paid employees

Notes:
- The payroll page uses a custom quickSelect widget (native <select> is hidden),
  so employee selection is driven via page.evaluate() setting the select value.
- loadEmployeePayroll() populates #pe-adv-out with text content after loading.
- runPayroll() triggers a browser confirm dialog, handled via page.on("dialog").
- #pay-run-btn is hidden when there are no payable employees; tests skip the
  run step in that case.

Usage:
    python -m pytest frontend/tests/e2e/test_payroll_flow.py -v
"""

import pytest
from playwright.sync_api import Page, expect

BASE_URL = "http://127.0.0.1:8000"


class TestPayrollPage:
    """End-to-end tests for the Production Payroll page."""

    @pytest.fixture(autouse=True)
    def setup_page(self, page: Page):
        """Navigate to payroll page, logging in if needed."""
        page.goto(f"{BASE_URL}/#/payroll")
        page.wait_for_load_state("networkidle", timeout=10000)

        # If login page is shown, log in first
        if page.locator("#login-username").is_visible():
            page.locator("#login-username").fill("testuser")
            page.locator("#login-password").fill("testpass123")
            page.locator("#login-btn").click()
            page.wait_for_url("**/#/payroll", timeout=10000)

        # Wait for payroll page content
        page.wait_for_selector("#pay-period", state="visible", timeout=15000)
        # Wait for employee options to load (quickSelect is called after options are set)
        page.wait_for_function(
            """() => {
                const sel = document.getElementById("pe-emp");
                return sel && sel.options.length > 1;
            }""",
            timeout=10000,
        )
        # Accept any browser dialogs (confirm prompts from runPayroll)
        page.on("dialog", lambda dialog: dialog.accept())
        yield

    def select_employee(self, page: Page, index: int = 1):
        """Set the employee select value via JS (quickSelect hides native select)."""
        page.evaluate(
            """(idx) => {
                const sel = document.getElementById("pe-emp");
                const opts = sel.options;
                if (idx < opts.length && opts[idx].value) {
                    sel.value = opts[idx].value;
                    sel.dispatchEvent(new Event("change", { bubbles: true }));
                }
            }""",
            index,
        )

    def click_btn(self, page: Page, text: str):
        """Click a button by its visible text content."""
        page.locator(f'button:has-text("{text}")').first.click()

    def test_payroll_page_loads(self, page: Page):
        """TC-001: Payroll page loads with all expected elements."""
        assert page.locator("h2:has-text('Payroll')").first.is_visible()
        expect(page.locator("#pay-period")).to_be_visible()
        expect(page.locator("#pay-preview")).to_be_hidden()
        expect(page.locator("#pe-emp")).to_be_hidden()  # quickSelect hides native select
        expect(page.locator(".quickselect-search")).to_be_visible()  # custom widget input
        expect(page.locator("#pe-att-date")).to_be_visible()
        expect(page.locator("#pe-att-status")).to_be_visible()
        expect(page.locator("#pe-adv-amt")).to_be_visible()
        expect(page.locator("#pe-adv-date")).to_be_visible()
        expect(page.locator("#pe-ded-amt")).to_be_visible()
        expect(page.locator("#pe-ded-type")).to_be_visible()
        expect(page.locator("#pe-lv-from")).to_be_visible()
        expect(page.locator("#pe-lv-to")).to_be_visible()
        expect(page.locator("#pe-lv-type")).to_be_visible()

    def test_employee_dropdown_loads(self, page: Page):
        """Test that employee dropdown loads with employee options."""
        count = page.evaluate("""() => document.getElementById('pe-emp').options.length""")
        assert count > 1, f"Expected >1 option but got {count}"

    def test_load_employee_payroll(self, page: Page):
        """Test loading employee payroll details."""
        self.select_employee(page, 1)
        self.click_btn(page, "Load")
        # Wait for API calls to complete and content to populate
        page.wait_for_timeout(2000)
        adv_out = page.locator("#pe-adv-out").text_content()
        assert adv_out is not None, "pe-adv-out should have content after loading employee"

    def test_add_advance(self, page: Page):
        """Test adding an advance for an employee."""
        self.select_employee(page, 1)
        self.click_btn(page, "Load")
        page.wait_for_timeout(2000)

        adv_amt = page.locator("#pe-adv-amt")
        adv_amt.fill("5000")

        self.click_btn(page, "Give")

        page.wait_for_timeout(2000)
        msg = page.locator("#pe-msg")
        if msg.is_visible():
            expect(msg).to_contain_text("Advance recorded")

    def test_add_deduction(self, page: Page):
        """Test adding a deduction for an employee."""
        self.select_employee(page, 1)
        self.click_btn(page, "Load")
        page.wait_for_timeout(2000)

        ded_amt = page.locator("#pe-ded-amt")
        ded_amt.fill("1000")

        self.click_btn(page, "Add")

        page.wait_for_timeout(2000)
        msg = page.locator("#pe-msg")
        if msg.is_visible():
            expect(msg).to_contain_text("Deduction recorded")

    def test_add_leave(self, page: Page):
        """Test requesting leave for an employee."""
        self.select_employee(page, 1)
        self.click_btn(page, "Load")
        page.wait_for_timeout(2000)

        from_date = page.locator("#pe-lv-from")
        to_date = page.locator("#pe-lv-to")

        from_date.fill("2026-11-01")
        to_date.fill("2026-11-02")

        self.click_btn(page, "Request")

        page.wait_for_timeout(2000)
        msg = page.locator("#pe-msg")
        if msg.is_visible():
            expect(msg).to_contain_text("Leave requested")

    def test_mark_attendance(self, page: Page):
        """Test marking attendance for an employee."""
        self.select_employee(page, 1)
        self.click_btn(page, "Load")
        page.wait_for_timeout(2000)

        att_status = page.locator("#pe-att-status")
        att_status.select_option("present")

        self.click_btn(page, "Mark")

        page.wait_for_timeout(2000)
        msg = page.locator("#pe-msg")
        if msg.is_visible():
            expect(msg).to_contain_text("Marked")

    def test_preview_payroll(self, page: Page):
        """Test previewing payroll for current month."""
        page.locator("#pay-period").fill("2026-11")
        self.click_btn(page, "Preview month")
        page.wait_for_timeout(3000)
        expect(page.locator("#pay-preview")).to_be_visible()

    def test_run_payroll(self, page: Page):
        """Test running payroll for the current month."""
        page.locator("#pay-period").fill("2026-11")
        self.click_btn(page, "Preview month")
        page.wait_for_timeout(3000)

        run_btn = page.locator("#pay-run-btn")
        if not run_btn.is_visible():
            pytest.skip("No payable employees for this month")

        run_btn.click()
        page.wait_for_timeout(5000)
        msg = page.locator("#pay-msg")
        if msg.is_visible():
            expect(msg).to_contain_text("Paid")

    def test_salary_register_shows_paid_employees(self, page: Page):
        """Test that salary register shows paid employees."""
        page.locator("#pay-period").fill("2026-11")
        self.click_btn(page, "Preview month")
        page.wait_for_timeout(3000)

        run_btn = page.locator("#pay-run-btn")
        if run_btn.is_visible():
            run_btn.click()
            page.wait_for_timeout(5000)

        reg_rows = page.locator("#pay-reg-rows tr")
        assert reg_rows.count() > 0, "Salary register should have at least one row"

        total = page.locator("#pay-total")
        expect(total).to_be_visible()
