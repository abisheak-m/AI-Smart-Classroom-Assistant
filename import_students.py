import csv
import sqlite3

conn = sqlite3.connect("smart_classroom.db")
cursor = conn.cursor()

with open("students.csv", "r", newline="", encoding="utf-8") as file:
    reader = csv.reader(file)

    next(reader)  # Skip header

    for row in reader:
        if len(row) < 5:
            print("Skipped invalid row:", row)
            continue

        name = row[0]
        roll = row[1]
        department = row[2]
        email = row[3]
        photo = row[4]

        try:
            cursor.execute("""
                INSERT INTO students
                (name, roll, department, email, photo)
                VALUES (?, ?, ?, ?, ?)
            """, (name, roll, department, email, photo))

            print(f"✅ Imported: {name}")

        except Exception as e:
            print(f"❌ Error importing {name}: {e}")

conn.commit()
conn.close()

print("\n🎉 Import process completed!")