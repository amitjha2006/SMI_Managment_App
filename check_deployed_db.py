import sqlite3
conn = sqlite3.connect(r'D:\ShresthMasala-Laptop-20261129\data\masala_factory.db')
cursor = conn.cursor()
cursor.execute("SELECT id, username, role, is_active FROM users")
users = cursor.fetchall()
print('Users in deployed DB:')
for u in users:
    print(' ', u)
conn.close()