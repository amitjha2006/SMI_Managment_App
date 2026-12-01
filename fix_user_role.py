import sqlite3
conn = sqlite3.connect(r'D:\ShresthMasala-Laptop-20261129\data\masala_factory.db')
cursor = conn.cursor()
cursor.execute("UPDATE users SET role = 'ADMIN' WHERE username = 'testuser'")
conn.commit()
cursor.execute("SELECT id, username, role FROM users WHERE username = 'testuser'")
print(cursor.fetchone())
conn.close()
print("Done!")