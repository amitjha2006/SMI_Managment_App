"""
Debug script to check what's on the Payroll page.
"""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()
    page.goto("http://127.0.0.1:8000/#/payroll")
    page.wait_for_load_state("networkidle", timeout=10000)
    
    print("=== PAGE INFO ===")
    print(f"URL: {page.url}")
    print(f"Title: {page.title()}")
    
    # Get body HTML
    html = page.inner_html("body")
    print(f"\nHTML length: {len(html)}")
    print(f"First 2000 chars:\n{html[:2000]}")
    
    print("\n\n=== Looking for pay-period element ===")
    count = page.locator("#pay-period").count()
    print(f"pay-period count: {count}")
    
    # Check if login page is showing
    if page.locator("#login-username").is_visible():
        print("\nLogin page is showing!")
    else:
        print("Login page is NOT showing")
    
    # Check main-content div
    main_content = page.locator("#main-content")
    if main_content.is_visible():
        main_html = main_content.inner_html()
        print(f"\nMain content length: {len(main_html)}")
        print(f"Main content first 2000 chars:\n{main_html[:2000]}")
    else:
        print("\nMain content is NOT visible!")
    
    page.screenshot(path="debug_payroll.png")
    browser.close()