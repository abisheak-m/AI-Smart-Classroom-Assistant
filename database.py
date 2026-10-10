import sqlite3

# Connect to database
conn = sqlite3.connect("smart_classroom.db")
cursor = conn.cursor()

# ===========================
# Students Table
# ===========================
cursor.execute("""
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    roll TEXT UNIQUE NOT NULL,
    department TEXT,
    email TEXT,
    photo TEXT
)
""")

# ===========================
# Attendance Table
# ===========================
cursor.execute("""
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    roll TEXT NOT NULL,
    date TEXT,
    time TEXT
)
""")

# ===========================
# Marks Table
# ===========================
cursor.execute("""
CREATE TABLE IF NOT EXISTS marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    roll TEXT NOT NULL,
    subject TEXT,
    marks INTEGER
)
""")

# Save changes
conn.commit()

# Close database
conn.close()

print("✅ Database created successfully!")
print("✅ Students table ready!")
print("✅ Attendance table ready!")
print("✅ Marks table ready!")