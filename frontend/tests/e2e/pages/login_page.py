"""Page Object: Login / auth screen."""

from playwright.sync_api import Page, expect

BASE_URL = "http://127.0.0.1:8000"

USERNAME = "Test"
PASSWORD = "Test@123"


class LoginPage:
    def __init__(self, page: Page):
        self.page = page
        self.username_input = page.locator("#login-username")
        self.password_input = page.locator("#login-password")
        self.login_button = page.locator("#login-btn")
        self.register_button = page.locator("#reg-btn")
        self.auth_screen = page.locator("#auth-screen")
        self.auth_message = page.locator("#auth-msg")

    def goto(self):
        self.page.goto(BASE_URL + "/")
        self.page.wait_for_load_state("networkidle", timeout=15000)

    def login(self, username: str = USERNAME, password: str = PASSWORD):
        if self.auth_screen.is_visible():
            self.username_input.fill(username)
            self.password_input.fill(password)
            self.login_button.click()
            self.page.wait_for_load_state("networkidle", timeout=15000)
            # Wait for auth screen to disappear
            expect(self.auth_screen).not_to_be_visible(timeout=15000)

    def is_logged_in(self) -> bool:
        return self.auth_screen.count() == 0 or not self.auth_screen.is_visible()


class ChallansPage:
    """Page Object: Challans list page."""

    def __init__(self, page: Page):
        self.page = page
        self.new_challan_button = page.locator('button:has-text("+ New Challan")')
        self.challan_table = page.locator("#challan-table")
        self.challan_count = page.locator("#challan-count")
        self.challan_search = page.locator("#challan-search")
        self.challan_status_filter = page.locator("#challan-status")
        self.show_archived_checkbox = page.locator("#ch-show-archived")
        self.view_buttons = page.locator('button[onclick*="viewChallan"]')
        self.archive_buttons = page.locator('button[onclick*="deleteChallan"]')
        self.edit_buttons = page.locator('button[onclick*="editChallan"]')
        self.confirm_buttons = page.locator('button[onclick*="setChallanStatus"]')

    def goto(self):
        self.page.evaluate("window.location.hash = '#/challans'")
        self.page.wait_for_load_state("networkidle", timeout=15000)
        self.page.wait_for_selector("#challan-table", state="visible", timeout=15000)

    def open_new_challan_form(self):
        self.new_challan_button.click()
        self.page.wait_for_selector("#challan-form-wrap", state="visible", timeout=10000)


class ChallanFormPage:
    """Page Object: Create/Edit Challan form."""

    def __init__(self, page: Page):
        self.page = page
        self.form_wrap = page.locator("#challan-form-wrap")
        self.customer_select = page.locator("#ch-customer")
        self.date_input = page.locator("#ch-date")
        self.number_input = page.locator("#ch-number")
        self.notes_input = page.locator("#ch-notes")
        self.footer_select = page.locator("#ch-footer")
        self.add_item_button = page.locator('button[onclick*="addChallanRow"]')
        self.submit_button = page.locator("#challan-submit-btn")
        self.cancel_button = page.locator('button[onclick*="cancelChallanForm"]')
        self.total_span = page.locator("#ch-total")
        self.msg = page.locator("#challan-msg")

    def fill_header(self, customer_name: str = None, notes: str = None):
        if customer_name:
            self.customer_select.click()
            self.page.locator(f'#ch-customer option:has-text("{customer_name}")').click()
        if notes:
            self.notes_input.fill(notes)

    def add_item(self):
        self.add_item_button.click()
        self.page.wait_for_timeout(500)

    def fill_item(self, row_index: int = 0, product_name: str = None,
                  pack_size_name: str = None, quantity: str = None,
                  rate_per_kg: str = None):
        rows = self.page.locator(".ch-item-row")
        row = rows.nth(row_index)
        if product_name:
            prod = row.locator(".ch-prod")
            prod.click()
            self.page.locator(f'#ch-customer option, .ch-prod option:has-text("{product_name}")').first.click()
        if pack_size_name:
            pack = row.locator(".ch-pack")
            pack.click()
        if quantity:
            qty = row.locator(".ch-qty")
            qty.fill(quantity)
        if rate_per_kg:
            rate = row.locator(".ch-rate")
            rate.fill(rate_per_kg)

    def save(self):
        self.submit_button.click()
        self.page.wait_for_timeout(2000)


class ChallanDetailPage:
    """Page Object: Challan detail view."""

    def __init__(self, page: Page):
        self.page = page
        self.detail_card = page.locator("#challan-detail-card")
        self.detail_body = page.locator("#challan-detail-body")
        self.detail_actions = page.locator("#challan-detail-actions")
        self.back_button = page.locator('button:has-text("← Back to List")')
        self.pay_card = page.locator("#challan-pay-card")
        self.pay_amount = page.locator("#pay-amount")
        self.pay_date = page.locator("#pay-date")
        self.pay_mode = page.locator("#pay-mode")
        self.pay_submit = page.locator("#pay-submit-btn")
        self.pay_cancel = page.locator('button[onclick*="cancelPayForm"]')

    def view_challan(self, challan_id: int):
        self.page.evaluate(f"viewChallan({challan_id})")
        self.page.wait_for_selector("#challan-detail-card", state="visible", timeout=10000)

    def confirm_challan(self):
        btn = self.page.locator('button:has-text("Confirm Challan")')
        if btn.is_visible():
            btn.click()
            self.page.wait_for_timeout(2000)

    def close_challan(self):
        btn = self.page.locator('button:has-text("Close Challan")')
        if btn.is_visible():
            btn.click()
            self.page.wait_for_timeout(2000)

    def archive_challan(self):
        btn = self.page.locator('button:has-text("Archive")')
        if btn.is_visible():
            btn.click()
            self.page.wait_for_timeout(2000)

    def open_payment_form(self):
        btn = self.page.locator('button:has-text("₹ Payment Received")')
        if btn.is_visible():
            btn.click()
            self.page.wait_for_selector("#challan-pay-card", state="visible", timeout=10000)

    def save_payment(self, amount: str):
        self.pay_amount.fill(amount)
        self.pay_submit.click()
        self.page.wait_for_timeout(2000)

    def dispatch_challan(self, transporter: str = "Test Transport"):
        btn = self.page.locator("#disp-go")
        date_input = self.page.locator("#disp-date")
        transporter_input = self.page.locator("#disp-transporter")
        if date_input.is_visible():
            date_input.fill("2026-12-09")
        if transporter_input.is_visible():
            transporter_input.fill(transporter)
        if btn.is_visible() and not (btn.get_attribute("disabled")):
            btn.click()
            self.page.wait_for_timeout(2000)

    def print_challan(self):
        btn = self.page.locator('button:has-text("Print Challan")')
        if btn.is_visible():
            btn.click()
            self.page.wait_for_timeout(2000)
