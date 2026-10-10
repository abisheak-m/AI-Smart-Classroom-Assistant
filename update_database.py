import sqlite3

conn = sqlite3.connect("smart_classroom.db")
cursor = conn.cursor()

try:
    cursor.execute("ALTER TABLE students ADD COLUMN department TEXT")
except:
    pass

try:
    cursor.execute("ALTER TABLE students ADD COLUMN email TEXT")
except:
    pass

conn.commit()
conn.close()

print("Database updated successfully!")