import sqlite3
conn = sqlite3.connect('data/masala_factory.db')
cursor = conn.cursor()
# List all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print('Tables:', tables)
# Check users table
try:
    cursor.execute("SELECT id, username, role, is_active FROM users")
    users = cursor.fetchall()
    print('Users:')
    for u in users:
        print(' ', u)
except Exception as e:
    print('Error:', e)
conn.close()