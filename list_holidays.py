import sqlite3
con = sqlite3.connect(r'D:\ShresthMasala-Laptop-20261203b\data\masala_factory.db')
cur = con.cursor()
cur.execute('SELECT id, date, name FROM holidays ORDER BY date')
for row in cur.fetchall():
    print(f"{row[1]} - {row[2]}")
con.close()
