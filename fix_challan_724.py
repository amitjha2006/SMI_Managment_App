import sqlite3
conn = sqlite3.connect(r'D:\ShresthMasala-Laptop-20261208m\data\masala_factory.db')
c = conn.cursor()

# Delete sales_return_items first (foreign key)
c.execute('DELETE FROM sales_return_items')
items_del = c.rowcount

# Delete sales_returns
c.execute('DELETE FROM sales_returns')
returns_del = c.rowcount

# Fix challan 724: reset outstanding to total_price, status to CONFIRMED
c.execute("UPDATE sales_challans SET outstanding_amount = total_price, status = 'CONFIRMED' WHERE id = 724")
challan_fixed = c.rowcount

conn.commit()

print("Deleted sales_return_items:", items_del)
print("Deleted sales_returns:", returns_del)
print("Fixed challan 724 rows:", challan_fixed)

# Verify
print()
print("=== Verify Challan 724 ===")
for r in c.execute('SELECT id, challan_number, status, total_price, paid_amount, outstanding_amount FROM sales_challans WHERE id=724').fetchall():
    print(r)

print()
print("=== Verify no returns remain ===")
cnt = c.execute('SELECT COUNT(*) FROM sales_returns').fetchone()[0]
print("sales_returns count:", cnt)

conn.close()
