from passlib.context import CryptContext
import sqlite3
from datetime import datetime

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
hashed_pw = pwd_context.hash("testpass123")
print(f"Hashed password: {hashed_pw}")

conn = sqlite3.connect(r'D:\ShresthMasala-Laptop-20261129\data\masala_factory.db')
cursor = conn.cursor()

# Check if testuser exists
cursor.execute("SELECT id FROM users WHERE username = 'testuser'")
existing = cursor.fetchone()
if existing:
    print("testuser already exists, updating password")
    cursor.execute("UPDATE users SET hashed_password = ? WHERE username = 'testuser'", (hashed_pw,))
else:
    cursor.execute(
        "INSERT INTO users (username, hashed_password, role, is_active, created_at) VALUES (?, ?, ?, ?, ?)",
        ("testuser", hashed_pw, "admin", 1, datetime.now().isoformat())
    )
    print("Created testuser with password 'testpass123'")

conn.commit()
conn.close()
print("Done!")