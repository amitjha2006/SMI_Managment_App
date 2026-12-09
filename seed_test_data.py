"""Seed test data for E2E challan workflow tests."""
import sqlite3
from datetime import datetime, timedelta

IST_OFFSET = timedelta(hours=5, minutes=30)
now = datetime.utcnow() + IST_OFFSET

conn = sqlite3.connect('data/masala_factory.db')
c = conn.cursor()

# Get the Test user id
c.execute("SELECT id FROM users WHERE username = 'Test'")
user_row = c.fetchone()
user_id = user_row[0] if user_row else 1

# Create a test customer (customer_id and name are NOT NULL)
c.execute(
    "INSERT OR IGNORE INTO customers (customer_id, name, contact_number, email, address, gst_no, credit_limit, is_active, created_at, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
    ("CUST-001", "Ravi K.S. Rangda", "9876543210", "ravi@example.com", "123 Main Street, Mumbai", "GST123456789", 50000, 1, now.isoformat(), now.isoformat()),
)
customer_id = c.execute("SELECT id FROM customers WHERE customer_id = 'CUST-001'").fetchone()[0]

# Create a test product (product_id, name, gst_rate are NOT NULL)
c.execute(
    "INSERT OR IGNORE INTO products (product_id, name, hsn_code, category_id, gst_rate, is_active, created_at, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    ("PROD-001", "Turmeric Powder", "09103030", None, 5.00, 1, now.isoformat(), now.isoformat()),
)
product_id = c.execute("SELECT id FROM products WHERE product_id = 'PROD-001'").fetchone()[0]

# Create packaging sizes for the product (product_id, size_name, weight_in_kg are NOT NULL)
c.execute(
    "INSERT OR IGNORE INTO packaging_sizes (product_id, size_name, weight_in_kg, rate_per_kg, is_active, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)",
    (product_id, "100g Pouch", 0.1, 45.00, 1, now.isoformat()),
)
c.execute(
    "INSERT OR IGNORE INTO packaging_sizes (product_id, size_name, weight_in_kg, rate_per_kg, is_active, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)",
    (product_id, "500g Pouch", 0.5, 200.00, 1, now.isoformat()),
)
c.execute(
    "INSERT OR IGNORE INTO packaging_sizes (product_id, size_name, weight_in_kg, rate_per_kg, is_active, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?)",
    (product_id, "1kg Pouch", 1.0, 380.00, 1, now.isoformat()),
)

# Create finished stock so challan confirm doesn't fail on oversell
# (product_id, packaging_size_id, movement_type, quantity are NOT NULL)
for size_name in ["100g Pouch", "500g Pouch", "1kg Pouch"]:
    size_id = c.execute("SELECT id FROM packaging_sizes WHERE product_id = ? AND size_name = ?", (product_id, size_name)).fetchone()[0]
    existing = c.execute("SELECT id FROM finished_product_stock_movements WHERE product_id = ? AND packaging_size_id = ? LIMIT 1", (product_id, size_id)).fetchone()
    if not existing:
        c.execute(
            "INSERT INTO finished_product_stock_movements (product_id, packaging_size_id, movement_type, reference_type, reference_id, quantity, packets, rate_per_kg, notes, movement_date, created_at, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (product_id, size_id, "IN", "opening", 0, 1000.0, 1000, 45.00, "Opening balance for E2E tests", now.isoformat(), now.isoformat(), user_id),
        )

conn.commit()

# Print summary
c.execute("SELECT id, customer_id, name FROM customers")
print("Customers:", c.fetchall())
c.execute("SELECT id, product_id, name FROM products")
print("Products:", c.fetchall())
c.execute("SELECT id, product_id, size_name, weight_in_kg, rate_per_kg FROM packaging_sizes")
print("Packaging Sizes:", c.fetchall())

conn.close()
print("Seed complete.")
