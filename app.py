from flask import (
    Flask,
    render_template,
    request,
    redirect,
    send_file,
    session,
    url_for,
    flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from pypdf import PdfReader

import os
import csv
import sqlite3
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))

from dotenv import load_dotenv
from google import genai
from google.genai import types

from face_recognition_system import start_face_recognition
from liveness import check_liveness
from openpyxl import Workbook

#RAG system
from rag_system import split_text,retrieve_relevant_chunks

load_dotenv()

app = Flask(__name__)

# Secret key for login sessions
app.secret_key = "smart_classroom_secret_2026"

UPLOAD_FOLDER = "static/uploads"
NOTES_FOLDER = "static/notes"
DATABASE = "smart_classroom.db"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(NOTES_FOLDER, exist_ok=True)

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(
        timeout=120000
    )
)
# ===============================
# DATABASE
# ===============================

def create_tables():

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS students(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        roll TEXT,
        department TEXT,
        email TEXT,
        photo TEXT,
        password TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS attendance(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        roll TEXT,
        subject TEXT,
        date TEXT,
        time TEXT,
        status TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS marks(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        roll TEXT,
        subject TEXT,
        marks INTEGER
    )
    """)

    conn.commit()
    conn.close()


create_tables()

# ===============================
# AUDIT LOG SYSTEM
# ===============================

def create_audit_table():

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            role TEXT,
            action TEXT,
            timestamp TEXT
        )
    """)

    conn.commit()
    conn.close()


create_audit_table()

def add_security_columns():

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(audit_logs)")

    columns = [row[1] for row in cursor.fetchall()]

    if "ip_address" not in columns:
        cursor.execute("""
            ALTER TABLE audit_logs
            ADD COLUMN ip_address TEXT
        """)

    conn.commit()
    conn.close()


add_security_columns()


def log_activity(action):

    username = session.get("username", "Unknown")
    role = session.get("role", "Unknown")

    timestamp = datetime.now(IST).strftime(
        "%d-%m-%Y %I:%M:%S %p"
    )

    ip_address = request.remote_addr

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO audit_logs
        (username, role, action, timestamp, ip_address)
        VALUES (?, ?, ?, ?, ?)
    """, (
        username,
        role,
        action,
        timestamp,
        ip_address
    ))

    conn.commit()
    conn.close()
    # ===============================
# SECURITY EVENT LOGGER
# ===============================

def log_security_event(username, role, action):

    timestamp = datetime.now(IST).strftime(
        "%d-%m-%Y %I:%M:%S %p"
    )

    ip_address = request.remote_addr

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO audit_logs
        (username, role, action, timestamp, ip_address)
        VALUES (?, ?, ?, ?, ?)
    """, (
        username,
        role,
        action,
        timestamp,
        ip_address
    ))

    conn.commit()
    conn.close()
# ===============================
# LOGIN SETTINGS
# ===============================

TEACHER_USERNAME = "teacher"
TEACHER_PASSWORD = "teacher123"

STUDENT_PASSWORD = "student123"


def is_teacher():
    return session.get("role") == "teacher"


def is_student():
    return session.get("role") == "student"
# ===============================
# HOME PAGE
# ===============================

@app.route("/")
def home():
    return render_template("index.html")


# ===============================
# TEACHER LOGIN
# ===============================

@app.route("/teacher_login", methods=["GET", "POST"])
def teacher_login():

    if request.method == "POST":

        username = request.form["username"].strip()
        password = request.form["password"].strip()

        if username == TEACHER_USERNAME and password == TEACHER_PASSWORD:

            session.clear()
            session["role"] = "teacher"
            session["username"] = username

            log_activity("Teacher logged in")

            return redirect("/teacher_dashboard")

        log_activity(
            f"Failed teacher login attempt: {username}"
        )

        flash("Invalid Teacher Username or Password")

        return render_template("teacher_login.html")

    return render_template("teacher_login.html")

# ===============================
# STUDENT LOGIN
# ===============================

@app.route("/student_login", methods=["GET", "POST"])
def student_login():

    if request.method == "POST":

        username = request.form["username"].strip()
        password = request.form["password"].strip()

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT name, password
            FROM students
            WHERE name = ?
        """, (username,))

        student = cursor.fetchone()

        if student:

            stored_password = student[1]

            # Check hashed password
            try:
                password_valid = check_password_hash(
                    stored_password,
                    password
                )
            except ValueError:
                # Support old students whose passwords
                # were stored as plain text
                password_valid = (stored_password == password)

            if password_valid:

                session.clear()
                session["role"] = "student"
                session["username"] = username

                log_activity("Student logged in")

                conn.close()

                return redirect("/student_dashboard")

        conn.close()
        log_activity(
    f"Failed student login attempt: {username}"
)

        flash("Invalid Student Username or Password")

        return redirect("/student_login")

    return render_template("student_login.html")
# ===============================
# FORGOT PASSWORD
# ===============================

@app.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():

    if request.method == "POST":

        email = request.form["email"].strip()

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, name
            FROM students
            WHERE email = ?
        """, (email,))

        student = cursor.fetchone()

        conn.close()

        if not student:

            flash("No student account found with this email.")

            return redirect("/forgot_password")

        session["reset_student_id"] = student[0]
        session["reset_student_name"] = student[1]

        return redirect("/set_new_password")

    return render_template("forgot_password.html")
# ===============================
# SET NEW PASSWORD
# ===============================

@app.route("/set_new_password", methods=["GET", "POST"])
def set_new_password():

    student_id = session.get("reset_student_id")

    if not student_id:
        return redirect("/forgot_password")

    if request.method == "POST":

        new_password = request.form["password"].strip()
        confirm_password = request.form["confirm_password"].strip()

        # Password must be exactly 6 digits
        if not new_password.isdigit() or len(new_password) != 6:

            flash("Password must be exactly 6 digits.")

            return redirect("/set_new_password")

        if new_password != confirm_password:

            flash("Passwords do not match.")

            return redirect("/set_new_password")

        # Securely hash the new password
        password_hash = generate_password_hash(new_password)

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE students
            SET password = ?
            WHERE id = ?
        """, (
            password_hash,
            student_id
        ))

        conn.commit()
        conn.close()

        session.pop("reset_student_id", None)
        session.pop("reset_student_name", None)

        flash("Password changed successfully. Please login.")

        return redirect("/student_login")

    return render_template("set_new_password.html")
# ===============================
# LOGOUT
# ===============================

@app.route("/logout")
def logout():

    log_activity("User logged out")

    session.clear()

    return redirect("/")
# ===============================
# STUDENT DASHBOARD
# ===============================

@app.route("/student_dashboard")
def student_dashboard():

    if not is_student():
        return redirect("/student_login")

    username = session.get("username")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll, department, email, photo
        FROM students
        WHERE name = ?
    """, (username,))

    student = cursor.fetchone()

    if not student:
        conn.close()
        session.clear()
        return redirect("/student_login")

    # Total Classes
    cursor.execute("""
        SELECT COUNT(*)
        FROM attendance
        WHERE roll = ?
    """, (student[1],))

    total_classes = cursor.fetchone()[0]

    # Present Classes
    cursor.execute("""
        SELECT COUNT(*)
        FROM attendance
        WHERE roll = ?
        AND status='Present'
    """, (student[1],))

    present_classes = cursor.fetchone()[0]

    # Attendance Percentage
    if total_classes > 0:
        attendance_percentage = round(
            (present_classes / total_classes) * 100,
            2
        )
    else:
        attendance_percentage = 0

    # Subject Count
    cursor.execute("""
        SELECT COUNT(DISTINCT subject)
        FROM attendance
        WHERE roll = ?
    """, (student[1],))

    total_subjects = cursor.fetchone()[0]

    # Subject Wise Attendance

    cursor.execute("""
    SELECT subject,
           COUNT(*),
           SUM(CASE WHEN status='Present' THEN 1 ELSE 0 END)
    FROM attendance
    WHERE roll = ?
    GROUP BY subject
""", (student[1],))

    subject_data = cursor.fetchall()


    subject_attendance = []

    for subject in subject_data:
        subject_name = subject[0]
        total = subject[1]
        present = subject[2] if subject[2] else 0

        percentage = round((present / total) * 100, 2) if total > 0 else 0

        subject_attendance.append({
            "subject": subject_name,
            "percentage": percentage
        })

    conn.close()

    return render_template(
        "student_dashboard.html",
        name=student[0],
        usn=student[1],
        department=student[2],
        email=student[3],
        photo=student[4],
        attendance=attendance_percentage,
        subjects=total_subjects,
        subject_attendance=subject_attendance
    )
# ===============================
# STUDENT ATTENDANCE HISTORY
# ===============================

# ===============================
# STUDENT ATTENDANCE HISTORY
# ===============================

@app.route("/student_attendance_history")
def student_attendance_history():

    if not is_student():
        return redirect("/student_login")

    username = session.get("username")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Find logged-in student's USN
    cursor.execute("""
        SELECT roll
        FROM students
        WHERE name = ?
    """, (username,))

    student = cursor.fetchone()

    if not student:
        conn.close()
        session.clear()
        return redirect("/student_login")

    roll = student[0]

    # Get attendance records
    cursor.execute("""
    SELECT name, roll, subject, date, time, status
    FROM attendance
    WHERE roll = ?
      AND subject IS NOT NULL
      AND TRIM(subject) != ''
      AND LOWER(TRIM(subject)) != 'general'
    ORDER BY id DESC
""", (roll,))

    records = cursor.fetchall()

    # ==========================================
    # SUBJECT-WISE ATTENDANCE
    # ==========================================

    subject_records = {}

    for record in records:

        name = record[0]
        student_roll = record[1]
        subject = record[2]
        date = record[3]
        time = record[4]
        status = str(record[5]).strip()

        # Normalize status
        if status.lower() == "present":
            status = "Present"

        elif status.lower() == "absent":
            status = "Absent"

        # Create subject
        if subject not in subject_records:

            subject_records[subject] = {
                "records": [],
                "present": 0,
                "absent": 0,
                "total": 0,
                "percentage": 0
            }

        # Store cleaned record
        clean_record = (
            name,
            student_roll,
            subject,
            date,
            time,
            status
        )

        subject_records[subject]["records"].append(clean_record)

        subject_records[subject]["total"] += 1

        if status == "Present":

            subject_records[subject]["present"] += 1

        elif status == "Absent":

            subject_records[subject]["absent"] += 1


    # ==========================================
    # CALCULATE PERCENTAGE
    # ==========================================

    for subject, data in subject_records.items():

        if data["total"] > 0:

            data["percentage"] = round(
                (data["present"] / data["total"]) * 100,
                2
            )

    conn.close()

    return render_template(
        "student_attendance_history.html",
        attendance=records,
        subject_records=subject_records
    )
# ===============================
# TEACHER DASHBOARD
# ===============================

@app.route("/teacher_dashboard")
def teacher_dashboard():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # ==========================================
    # TOTAL STUDENTS
    # ==========================================

    cursor.execute("SELECT COUNT(*) FROM students")
    total_students = cursor.fetchone()[0]

    today = datetime.now(IST).strftime("%d-%m-%Y")

    # ==========================================
    # PRESENT TODAY
    # ==========================================

    cursor.execute("""
        SELECT COUNT(DISTINCT roll)
        FROM attendance
        WHERE date=? AND status='Present'
    """, (today,))

    present_today = cursor.fetchone()[0]

    # ==========================================
    # ABSENT TODAY
    # ==========================================

    absent_today = total_students - present_today

    # ==========================================
    # ATTENDANCE PERCENTAGE
    # ==========================================

    if total_students > 0:

        attendance_percentage = round(
            (present_today / total_students) * 100,
            2
        )

    else:

        attendance_percentage = 0

    # ==========================================
    # TOTAL ATTENDANCE RECORDS
    # ==========================================

    cursor.execute("""
        SELECT COUNT(*)
        FROM attendance
    """)

    total_attendance = cursor.fetchone()[0]

    # ==========================================
    # TOTAL SUBJECTS
    # ==========================================

    cursor.execute("""
        SELECT COUNT(DISTINCT subject)
        FROM attendance
    """)

    total_subjects = cursor.fetchone()[0]

    # ==========================================
    # TODAY'S RECORDS
    # ==========================================

    cursor.execute("""
        SELECT name, roll, time, subject, date, status
        FROM attendance
        WHERE date=?
        ORDER BY subject, time DESC
    """, (today,))

    records = cursor.fetchall()

    # ==========================================
    # SUBJECT-WISE TODAY'S ATTENDANCE
    # ==========================================

    subject_records = {}

    for record in records:

        subject = record[3]

        if subject not in subject_records:

            subject_records[subject] = {
                "records": [],
                "present": 0,
                "absent": 0,
                "total": 0,
                "percentage": 0
            }

        status = str(record[5]).strip()

        # Normalize status
        if status.lower() == "present":
            status = "Present"

        elif status.lower() == "absent":
            status = "Absent"

        clean_record = (
            record[0],
            record[1],
            record[2],
            record[3],
            record[4],
            status
        )

        subject_records[subject]["records"].append(clean_record)

        subject_records[subject]["total"] += 1

        if status == "Present":

            subject_records[subject]["present"] += 1

        elif status == "Absent":

            subject_records[subject]["absent"] += 1


    # ==========================================
    # SUBJECT-WISE PERCENTAGE
    # ==========================================

    for subject, data in subject_records.items():

        if data["total"] > 0:

            data["percentage"] = round(
                (data["present"] / data["total"]) * 100,
                2
            )

    conn.close()

    return render_template(
        "teacher_dashboard.html",
        username=session.get("username"),
        total_students=total_students,
        total_attendance=total_attendance,
        present_today=present_today,
        absent_today=absent_today,
        attendance_percentage=attendance_percentage,
        total_subjects=total_subjects,
        records=records,
        subject_records=subject_records
    )

    # ===============================
# LOW ATTENDANCE ALERTS
# ===============================

@app.route("/low_attendance")
def low_attendance():

    if not is_teacher():
        return redirect("/teacher_login")

    ATTENDANCE_LIMIT = 75

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Get all students
    cursor.execute("""
        SELECT name, roll, department
        FROM students
        ORDER BY name
    """)

    students = cursor.fetchall()

    low_attendance_students = []

    for student in students:

        name = student[0]
        roll = student[1]
        department = student[2]

        # Total classes
        cursor.execute("""
            SELECT COUNT(*)
            FROM attendance
            WHERE roll = ?
        """, (roll,))

        total = cursor.fetchone()[0]

        # Present classes
        cursor.execute("""
            SELECT COUNT(*)
            FROM attendance
            WHERE roll = ?
            AND status = 'Present'
        """, (roll,))

        present = cursor.fetchone()[0]

        if total > 0:

            percentage = round(
                (present / total) * 100,
                2
            )

        else:

            percentage = 0

        # Check low attendance
        if percentage < ATTENDANCE_LIMIT:

            low_attendance_students.append({
                "name": name,
                "roll": roll,
                "department": department,
                "total": total,
                "present": present,
                "percentage": percentage
            })

    conn.close()

    return render_template(
        "low_attendance.html",
        students=low_attendance_students,
        limit=ATTENDANCE_LIMIT
    )

# ===============================
# AI ATTENDANCE INSIGHTS
# ===============================

@app.route("/ai_attendance_insights", methods=["GET", "POST"])
def ai_attendance_insights():

    if not is_teacher():
        return redirect("/teacher_login")

    insights = ""

    try:

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        # Get all attendance records
        cursor.execute("""
            SELECT name, roll, subject, date, time, status
            FROM attendance
            ORDER BY id DESC
        """)

        records = cursor.fetchall()

        # Get total students
        cursor.execute("""
            SELECT COUNT(*)
            FROM students
        """)

        total_students = cursor.fetchone()[0]

        conn.close()

        # No attendance data
        if not records:

            insights = """
No attendance records are available yet.

Please take attendance first, then generate AI Attendance Insights.
"""

        else:

            # Prepare attendance data for AI
            attendance_text = ""

            for record in records:

                name, roll, subject, date, time, status = record

                attendance_text += (
                    f"Student: {name}, "
                    f"Roll: {roll}, "
                    f"Subject: {subject}, "
                    f"Date: {date}, "
                    f"Time: {time}, "
                    f"Status: {status}\n"
                )

            prompt = f"""
You are an AI Attendance Analytics Assistant
for an AI Smart Classroom.

Analyze the following classroom attendance data.

TOTAL STUDENTS:
{total_students}

ATTENDANCE RECORDS:
========================
{attendance_text}
========================

Generate a concise teacher-friendly attendance report.

Include these sections:

1. 📊 Overall Attendance
- Total students
- Total attendance records
- Present records
- Absent records
- Overall attendance percentage

2. 👨‍🎓 Student Attendance Insights
- Identify students with consistently good attendance.
- Identify students who may need attention because
  of lower attendance.
- Do not invent students or attendance records.

3. 📚 Subject-wise Insights
- Identify subjects with better attendance.
- Identify subjects with lower attendance.
- Mention only subjects present in the data.

4. ⚠️ Attendance Concerns
- Mention important attendance problems.
- Suggest practical actions for the teacher.

5. 💡 Teacher Recommendations
- Give 3 to 5 useful recommendations.

Important rules:
- Use only the supplied attendance data.
- Do not invent statistics.
- Keep the explanation simple and professional.
- Use headings and bullet points.
- This is an attendance analysis, not a medical or
  disciplinary judgment.
"""

            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt
            )

            insights = response.text

    except Exception as e:

        insights = "AI Attendance Insights Error: " + str(e)

    return render_template(
        "ai_attendance_insights.html",
        insights=insights
    )

# =========================================================
# AI TEACHER ASSISTANT
# =========================================================

@app.route("/ai_teacher_assistant", methods=["GET", "POST"])
def ai_teacher_assistant():

    if not is_teacher():
        return redirect("/teacher_login")

    answer = ""

    if request.method == "POST":

        question = request.form.get("question", "").strip()

        if not question:

            flash("Please enter a question.")

            return redirect("/ai_teacher_assistant")

        try:

            conn = sqlite3.connect(DATABASE)
            cursor = conn.cursor()

            # ==========================================
            # STUDENT DATA
            # ==========================================

            cursor.execute("""
                SELECT name, roll, department
                FROM students
                ORDER BY name
            """)

            students = cursor.fetchall()

            # ==========================================
            # ATTENDANCE DATA
            # ==========================================

            cursor.execute("""
                SELECT name, roll, subject, date, status
                FROM attendance
                ORDER BY id DESC
            """)

            attendance = cursor.fetchall()

            # ==========================================
            # MARKS DATA
            # ==========================================

            cursor.execute("""
                SELECT name, roll, subject, marks
                FROM marks
                ORDER BY id DESC
            """)

            marks = cursor.fetchall()

            conn.close()

            # ==========================================
            # PREPARE STUDENT DATA
            # ==========================================

            student_text = ""

            for student in students:

                student_text += (
                    f"Name: {student[0]}, "
                    f"Roll: {student[1]}, "
                    f"Department: {student[2]}\n"
                )

            if not student_text:
                student_text = "No student records available."


            # ==========================================
            # PREPARE ATTENDANCE DATA
            # ==========================================

            attendance_text = ""

            for record in attendance:

                attendance_text += (
                    f"Student: {record[0]}, "
                    f"Roll: {record[1]}, "
                    f"Subject: {record[2]}, "
                    f"Date: {record[3]}, "
                    f"Status: {record[4]}\n"
                )

            if not attendance_text:
                attendance_text = "No attendance records available."


            # ==========================================
            # PREPARE MARKS DATA
            # ==========================================

            marks_text = ""

            for record in marks:

                marks_text += (
                    f"Student: {record[0]}, "
                    f"Roll: {record[1]}, "
                    f"Subject: {record[2]}, "
                    f"Marks: {record[3]}\n"
                )

            if not marks_text:
                marks_text = "No marks records available."


            # ==========================================
            # AI PROMPT
            # ==========================================

            prompt = f"""
You are an AI Teacher Assistant inside an
AI Smart Classroom system.

The teacher asked:

{question}

Use ONLY the classroom data provided below.

==============================
STUDENTS
==============================

{student_text}

==============================
ATTENDANCE
==============================

{attendance_text}

==============================
MARKS
==============================

{marks_text}

==============================

Instructions:

1. Answer the teacher's question clearly.
2. Use only the supplied classroom data.
3. Do not invent students, marks, attendance,
   subjects or statistics.
4. If the requested information is not available,
   clearly say that it is not available.
5. Calculate percentages or averages only when
   the required data is available.
6. Keep the answer simple and professional.
7. Use headings and bullet points when useful.
8. Give practical recommendations when appropriate.
9. Do not make medical or sensitive judgments
   about students.
10. Do not compare students unnecessarily.

Provide the best possible teacher-friendly answer.
"""


            # ==========================================
            # GEMINI
            # ==========================================

            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt
            )

            answer = response.text


        except Exception as e:

            answer = "AI Teacher Assistant Error: " + str(e)


    return render_template(
        "ai_teacher_assistant.html",
        answer=answer
    )
# ===============================
# REGISTER STUDENT
# ===============================

@app.route("/register", methods=["GET", "POST"])
def register():

    if not is_teacher():
        return redirect("/teacher_login")

    if request.method == "POST":

        name = request.form["name"]
        usn = request.form["usn"]
        department = request.form["department"]
        email = request.form["email"]

        photo = request.files["photo"]

        filename = usn + ".jpg"
        photo_path = os.path.join(UPLOAD_FOLDER, filename)

        photo.save(photo_path)

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        password = request.form["password"]

        if len(password) != 6 or not password.isdigit():

           flash("Password must be exactly 6 digits.")

           return redirect("/register")

        password_hash = generate_password_hash(password)

        cursor.execute("""
    INSERT INTO students
    (name, roll, department, email, photo, password)
    VALUES (?, ?, ?, ?, ?, ?)
""", (name, usn, department, email, filename, password_hash))
        conn.commit()
        conn.close()

        flash("Student Registered Successfully!")
        log_activity(f"Registered student: {name} ({usn})")

        return redirect("/students")

    return render_template("register.html")


# ===============================
# STUDENT LIST
# ===============================

@app.route("/students")
def students():

    if not is_teacher():
        return redirect("/teacher_login")

    search = request.args.get("search", "").strip()

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    if search:

        cursor.execute("""
            SELECT name, roll, department, email, photo
            FROM students
            WHERE name LIKE ? OR roll LIKE ?
            ORDER BY name
        """, ('%' + search + '%', '%' + search + '%'))

    else:

        cursor.execute("""
            SELECT name, roll, department, email, photo
            FROM students
            ORDER BY name
        """)

    students_list = cursor.fetchall()

    conn.close()

    return render_template(
        "students.html",
        students=students_list,
        search=search
    )


# ===============================
# DELETE STUDENT
# ===============================

@app.route("/delete_student/<usn>")
def delete_student(usn):

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT name FROM students WHERE roll=?",
        (usn,)
    )

    student = cursor.fetchone()

    cursor.execute(
        "DELETE FROM students WHERE roll=?",
        (usn,)
    )

    conn.commit()
    conn.close()

    if student:
        log_activity(
            f"Deleted student: {student[0]} ({usn})"
        )

    flash("Student Deleted Successfully!")

    return redirect("/students")
# =========================================================
# STUDENT TAKE ATTENDANCE
# =========================================================

@app.route("/attendance")
def attendance():

    if not is_student():
        return redirect("/student_login")

    return render_template("attendance.html")


# =========================================================
# START STUDENT FACE ATTENDANCE
# =========================================================

@app.route("/start_attendance")
def start_attendance():

    if not is_student():
        return redirect("/student_login")

    subject = request.args.get("subject", "").strip()

    if not subject:
        flash("Please select a subject.")
        return redirect("/student_dashboard")

    # -----------------------------------------
    # GET LOGGED-IN STUDENT
    # -----------------------------------------

    username = session.get("username")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll
        FROM students
        WHERE name = ?
    """, (username,))

    student = cursor.fetchone()

    if not student:
        conn.close()

        session.clear()

        flash("Student account not found.")

        return redirect("/student_login")

    student_name = student[0]
    student_roll = student[1]

    # -----------------------------------------
    # GET TODAY'S DATE AND TIME
    # -----------------------------------------

    now = datetime.now(IST)

    today = now.strftime("%d-%m-%Y")
    current_time = now.strftime("%I:%M %p")

    print("======================================")
    print("Student:", student_name)
    print("USN:", student_roll)
    print("Selected Subject:", subject)
    print("Date:", today)
    print("======================================")

    # -----------------------------------------
    # CHECK EXISTING ATTENDANCE
    # -----------------------------------------

    cursor.execute("""
        SELECT id, status
        FROM attendance
        WHERE roll = ?
          AND subject = ?
          AND date = ?
    """, (
        student_roll,
        subject,
        today
    ))

    existing = cursor.fetchone()

    # -----------------------------------------
    # CREATE ABSENT RECORD ONLY FOR
    # LOGGED-IN STUDENT
    # -----------------------------------------

    if not existing:

        cursor.execute("""
            INSERT INTO attendance
            (name, roll, subject, date, time, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            student_name,
            student_roll,
            subject,
            today,
            "",
            "Absent"
        ))

        conn.commit()

        print(
            "Created attendance record:",
            student_name,
            student_roll,
            subject
        )

    else:

        print(
            "Attendance record already exists:",
            student_name,
            student_roll,
            subject,
            existing[1]
        )

    conn.close()

    # -----------------------------------------
    # START FACE RECOGNITION
    # ONLY FOR LOGGED-IN STUDENT
    # -----------------------------------------

    if check_liveness():

        print("✅ Live Person Verified")
        print("Starting Face Recognition...")

        log_activity(
            f"Student attendance started: "
            f"{student_name} ({student_roll}) - {subject}"
        )

        start_face_recognition(
            subject,
            student_roll
        )

        print("✅ Face Recognition Completed")

    else:

        print("❌ Liveness Verification Failed")

        flash("Liveness verification failed.")

    return redirect("/student_attendance_history")
@app.route("/attendance_history")
def attendance_history():

    # =====================================================
    # TEACHER ATTENDANCE HISTORY
    # =====================================================

    if is_teacher():

        search = request.args.get("search", "").strip()

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        # -------------------------------------------------
        # GET STUDENTS
        # -------------------------------------------------

        if search:

            cursor.execute("""
                SELECT name, roll, department
                FROM students
                WHERE name LIKE ?
                   OR roll LIKE ?
                ORDER BY name
            """, (
                "%" + search + "%",
                "%" + search + "%"
            ))

        else:

            cursor.execute("""
                SELECT name, roll, department
                FROM students
                ORDER BY name
            """)

        students = cursor.fetchall()

        # -------------------------------------------------
        # CREATE SEPARATE ATTENDANCE FOR EACH STUDENT
        # -------------------------------------------------

        student_attendance = []

        for student in students:

            name = student[0]
            roll = student[1]
            department = student[2]

            # Get ONLY this student's attendance
            cursor.execute("""
                SELECT subject, date, time, status
                FROM attendance
                WHERE roll = ?
                ORDER BY id DESC
            """, (roll,))

            records = cursor.fetchall()

            student_attendance.append({

                "name": name,

                "roll": roll,

                "department": department,

                "records": records

            })

        conn.close()

        return render_template(
            "attendance_history.html",
            students=student_attendance,
            search=search
        )


    # =====================================================
    # STUDENT ATTENDANCE HISTORY
    # =====================================================

    if is_student():

        username = session.get("username")

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        # -------------------------------------------------
        # FIND LOGGED-IN STUDENT
        # -------------------------------------------------

        cursor.execute("""
            SELECT name, roll
            FROM students
            WHERE name = ?
        """, (username,))

        student = cursor.fetchone()

        if not student:

            conn.close()

            session.clear()

            return redirect("/student_login")


        # -------------------------------------------------
        # GET ONLY LOGGED-IN STUDENT ATTENDANCE
        # -------------------------------------------------

        cursor.execute("""
            SELECT name, roll, subject, date, time, status
            FROM attendance
            WHERE roll = ?
            ORDER BY id DESC
        """, (student[1],))

        records = cursor.fetchall()

        conn.close()

        return render_template(
            "student_attendance_history.html",
            attendance=records,
            name=student[0]
        )


    # =====================================================
    # IF NOT TEACHER OR STUDENT
    # =====================================================

    return redirect("/student_login")

    # =========================
    # NOT LOGGED IN
    # =========================

    return redirect("/")
@app.route("/export_excel")
def export_excel():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll, subject, date, time, status
        FROM attendance
        ORDER BY id DESC
    """)

    records = cursor.fetchall()
    conn.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"

    ws.append([
        "Name",
        "Roll No",
        "Subject",
        "Date",
        "Time",
        "Status"
    ])

    for row in records:
        ws.append(row)

    filename = "attendance_report.xlsx"
    wb.save(filename)

    log_activity("Exported attendance report to Excel")

    return send_file(
        filename,
        as_attachment=True
    )

@app.route("/smart-classroom-2")
def smart_classroom_2():
    return render_template("smart_classroom_2.html")


# ===============================
# DOWNLOAD ATTENDANCE CSV
# ===============================

@app.route("/download_attendance")
def download_attendance():

    if not is_teacher():
        return redirect("/teacher_login")

    filename = "attendance.csv"

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll, subject, date, time, status
        FROM attendance
        ORDER BY id DESC
    """)

    records = cursor.fetchall()

    conn.close()

    with open(filename, "w", newline="") as file:

        writer = csv.writer(file)

        writer.writerow([
            "Name",
            "Roll",
            "Subject",
            "Date",
            "Time",
            "Status"
        ])

        writer.writerows(records)

    log_activity("Downloaded attendance CSV report")

    return send_file(
        filename,
        as_attachment=True,
        download_name="attendance.csv"
    )
# ===============================
# MARKS MANAGEMENT
# ===============================

@app.route("/marks", methods=["GET", "POST"])
def marks():

    if not is_teacher():
        return redirect("/teacher_login")

    if request.method == "POST":

        name = request.form["name"]
        roll = request.form["roll"]
        subject = request.form["subject"]
        marks = request.form["marks"]

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO marks(name, roll, subject, marks)
            VALUES (?, ?, ?, ?)
        """, (name, roll, subject, marks))

        conn.commit()
        conn.close()

        log_activity(
            f"Added marks: {name} ({roll}) - {subject}: {marks}"
        )

        flash("Marks Added Successfully!")

        return redirect("/marks")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll, subject, marks
        FROM marks
        ORDER BY id DESC
    """)

    data = cursor.fetchall()

    conn.close()

    return render_template(
        "marks.html",
        data=data
    )

# ===============================
# STUDENT PERFORMANCE ANALYTICS
# ===============================

@app.route("/performance_analytics")
def performance_analytics():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Get all marks
    cursor.execute("""
        SELECT name, roll, subject, marks
        FROM marks
        ORDER BY name, subject
    """)

    records = cursor.fetchall()

    # Student-wise performance
    student_data = {}

    for name, roll, subject, marks_value in records:

        if name not in student_data:

            student_data[name] = {
                "roll": roll,
                "marks": [],
                "subjects": []
            }

        student_data[name]["marks"].append(int(marks_value))
        student_data[name]["subjects"].append({
            "subject": subject,
            "marks": int(marks_value)
        })

    performance = []

    for name, data in student_data.items():

        marks_list = data["marks"]

        average = round(
            sum(marks_list) / len(marks_list),
            2
        )

        highest = max(marks_list)
        lowest = min(marks_list)

        if average >= 75:
            status = "Excellent"
        elif average >= 60:
            status = "Good"
        elif average >= 50:
            status = "Average"
        else:
            status = "Needs Attention"

        performance.append({
            "name": name,
            "roll": data["roll"],
            "average": average,
            "highest": highest,
            "lowest": lowest,
            "status": status,
            "subjects": data["subjects"]
        })

    # Sort highest average first
    performance.sort(
        key=lambda x: x["average"],
        reverse=True
    )

    # Overall statistics
    total_students = len(performance)

    if performance:

        overall_average = round(
            sum(
                student["average"]
                for student in performance
            ) / total_students,
            2
        )

        highest_student = performance[0]

    else:

        overall_average = 0
        highest_student = None

    conn.close()

    return render_template(
        "performance_analytics.html",
        performance=performance,
        total_students=total_students,
        overall_average=overall_average,
        highest_student=highest_student
    )

# ===============================
# AI STUDENT RISK DETECTION
# ===============================

@app.route("/ai_risk_detection")
def ai_risk_detection():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Get all students
    cursor.execute("""
        SELECT name, roll
        FROM students
        ORDER BY name
    """)

    students = cursor.fetchall()

    risk_data = []

    for name, roll in students:

        # -------------------------------
        # Attendance
        # -------------------------------

        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN status='Present'
                        THEN 1
                        ELSE 0
                    END
                )
            FROM attendance
            WHERE roll=?
        """, (roll,))

        attendance_result = cursor.fetchone()

        total_classes = attendance_result[0] or 0
        present_classes = attendance_result[1] or 0

        if total_classes > 0:
            attendance_percentage = round(
                (present_classes / total_classes) * 100,
                2
            )
        else:
            attendance_percentage = 0

        # -------------------------------
        # Average Marks
        # -------------------------------

        cursor.execute("""
            SELECT AVG(marks)
            FROM marks
            WHERE roll=?
        """, (roll,))

        marks_result = cursor.fetchone()[0]

        average_marks = round(
            marks_result,
            2
        ) if marks_result is not None else 0

        # -------------------------------
        # Risk Calculation
        # -------------------------------

        risk_score = 0
        reasons = []

        # Attendance risk
        if attendance_percentage < 60:

            risk_score += 2

            reasons.append(
                "Very low attendance"
            )

        elif attendance_percentage < 75:

            risk_score += 1

            reasons.append(
                "Attendance needs improvement"
            )

        # Academic risk
        if average_marks < 50:

            risk_score += 2

            reasons.append(
                "Low academic performance"
            )

        elif average_marks < 65:

            risk_score += 1

            reasons.append(
                "Academic performance needs improvement"
            )

        # -------------------------------
        # Determine Risk Level
        # -------------------------------

        if risk_score >= 3:

            risk_level = "High Risk"
            risk_icon = "🔴"

        elif risk_score >= 1:

            risk_level = "Needs Attention"
            risk_icon = "🟡"

        else:

            risk_level = "Good"
            risk_icon = "🟢"

        if not reasons:

            reasons.append(
                "Attendance and academic performance are satisfactory"
            )

        risk_data.append({

            "name": name,

            "roll": roll,

            "attendance": attendance_percentage,

            "marks": average_marks,

            "risk": risk_level,

            "icon": risk_icon,

            "reasons": reasons

        })

    conn.close()

    # -------------------------------
    # Summary
    # -------------------------------

    high_risk = sum(
        1 for student in risk_data
        if student["risk"] == "High Risk"
    )

    attention = sum(
        1 for student in risk_data
        if student["risk"] == "Needs Attention"
    )

    good = sum(
        1 for student in risk_data
        if student["risk"] == "Good"
    )

    return render_template(
        "ai_risk_detection.html",
        students=risk_data,
        high_risk=high_risk,
        attention=attention,
        good=good
    )

# =========================================================
# AI ACADEMIC PERFORMANCE SUMMARY
# =========================================================

@app.route("/ai_academic_summary")
def ai_academic_summary():

    if not is_student():
        return redirect("/student_login")

    username = session.get("username")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # -----------------------------------------------------
    # GET STUDENT
    # -----------------------------------------------------

    cursor.execute("""
        SELECT name, roll, department
        FROM students
        WHERE name = ?
    """, (username,))

    student = cursor.fetchone()

    if not student:

        conn.close()
        session.clear()

        return redirect("/student_login")

    name = student[0]
    roll = student[1]
    department = student[2]

    # -----------------------------------------------------
    # ATTENDANCE
    # -----------------------------------------------------

    cursor.execute("""
        SELECT subject,
               COUNT(*),
               SUM(
                   CASE
                       WHEN status='Present'
                       THEN 1
                       ELSE 0
                   END
               )
        FROM attendance
        WHERE roll = ?
        GROUP BY subject
    """, (roll,))

    attendance_data = cursor.fetchall()

    attendance_summary = []

    total_classes = 0
    total_present = 0

    for row in attendance_data:

        subject = row[0]
        total = row[1]
        present = row[2] or 0

        percentage = (
            round((present / total) * 100, 2)
            if total > 0
            else 0
        )

        total_classes += total
        total_present += present

        attendance_summary.append({
            "subject": subject,
            "total": total,
            "present": present,
            "percentage": percentage
        })

    # Overall attendance

    if total_classes > 0:

        overall_attendance = round(
            (total_present / total_classes) * 100,
            2
        )

    else:

        overall_attendance = 0

    # -----------------------------------------------------
    # MARKS
    # -----------------------------------------------------

    cursor.execute("""
        SELECT subject, marks
        FROM marks
        WHERE roll = ?
        ORDER BY subject
    """, (roll,))

    marks_data = cursor.fetchall()

    marks_summary = []

    for row in marks_data:

        marks_summary.append({
            "subject": row[0],
            "marks": row[1]
        })

    conn.close()

    # -----------------------------------------------------
    # CREATE AI DATA
    # -----------------------------------------------------

    attendance_text = ""

    for item in attendance_summary:

        attendance_text += (
            f"{item['subject']}: "
            f"{item['present']}/{item['total']} "
            f"classes attended "
            f"({item['percentage']}%)\n"
        )

    marks_text = ""

    for item in marks_summary:

        marks_text += (
            f"{item['subject']}: "
            f"{item['marks']} marks\n"
        )

    if not attendance_text:

        attendance_text = "No attendance records available."

    if not marks_text:

        marks_text = "No marks records available."

    # -----------------------------------------------------
    # GEMINI PROMPT
    # -----------------------------------------------------

    prompt = f"""
You are an AI Academic Performance Assistant
for an AI Smart Classroom system.

Analyze the student's actual attendance and marks.

STUDENT:
Name: {name}
Department: {department}

OVERALL ATTENDANCE:
{overall_attendance}%

SUBJECT-WISE ATTENDANCE:
{attendance_text}

MARKS:
{marks_text}

Create a clear academic performance report.

Include these sections:

1. Overall Performance
2. Attendance Analysis
3. Strong Subjects
4. Subjects That Need Improvement
5. Academic Recommendations
6. Study Plan

Important rules:

- Use only the information provided above.
- Do not invent marks or attendance.
- Do not compare the student with other students.
- Keep the language simple and encouraging.
- Give practical study recommendations.
- Use headings and bullet points.
"""

    # -----------------------------------------------------
    # GEMINI
    # -----------------------------------------------------

    try:

        response = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt
        )

        ai_report = response.text

    except Exception as e:

        ai_report = "AI Error: " + str(e)

    # -----------------------------------------------------
    # DISPLAY
    # -----------------------------------------------------

    return render_template(
        "ai_academic_summary.html",
        name=name,
        department=department,
        overall_attendance=overall_attendance,
        attendance_summary=attendance_summary,
        marks_summary=marks_summary,
        ai_report=ai_report
    )


# ===============================
# AI NOTES STUDY ASSISTANT
# ===============================

@app.route("/ai_assistant", methods=["GET", "POST"])
def ai_assistant():

    if not is_student():
        return redirect("/student_login")

    answer = ""

    notes_name = session.get("notes_name", "")
    notes_text = session.get("notes_text", "")

    # ==========================================
    # UPLOAD NOTES
    # ==========================================

    if request.method == "POST" and "notes" in request.files:

        file = request.files["notes"]

        if not file or not file.filename:
            flash("Please select a notes file.")
            return redirect("/ai_assistant")

        filename = secure_filename(file.filename)
        extension = os.path.splitext(filename)[1].lower()

        if extension not in [".txt", ".pdf"]:
            flash("Please upload a PDF or TXT file.")
            return redirect("/ai_assistant")

        try:

            file_path = os.path.join(
                NOTES_FOLDER,
                filename
            )

            file.save(file_path)

            # Read TXT
            if extension == ".txt":

                with open(
                    file_path,
                    "r",
                    encoding="utf-8",
                    errors="ignore"
                ) as file_object:

                    text = file_object.read()

            # Read PDF
            else:

                reader = PdfReader(file_path)

                text = ""

                for page in reader.pages:

                    page_text = page.extract_text()

                    if page_text:
                        text += page_text + "\n"

            # Check content
            if not text.strip():

                flash(
                    "The uploaded notes are empty "
                    "or could not be read."
                )

                return redirect("/ai_assistant")

            # Limit size
            notes_text = text[:50000]

            session["notes_text"] = notes_text
            session["notes_name"] = filename

            flash(
                "Notes uploaded successfully! "
                "AI is ready."
            )

            return redirect("/ai_assistant")

        except Exception as e:

            flash(
                "Error reading notes: " + str(e)
            )

            return redirect("/ai_assistant")


    # ==========================================
    # AI ACTIONS
    # ==========================================

    if request.method == "POST":

        action = request.form.get("action", "")
        question = request.form.get("question", "").strip()

        # --------------------------------------
        # CHECK NOTES
        # --------------------------------------

        if not notes_text:

            flash("Please upload study notes first.")

            return redirect("/ai_assistant")


        # ======================================
        # GENERATE SUMMARY
        # ======================================

        if action == "summary":

            prompt = f"""
You are an AI Smart Classroom Study Assistant.

Create a clear and useful summary of the uploaded
student study notes.

Requirements:

- Cover the main concepts.
- Include important definitions.
- Include important points.
- Use headings.
- Use bullet points.
- Keep the language simple.
- Make it useful for exam preparation.
- Do not add unrelated information.
- Base the answer ONLY on the uploaded notes.

UPLOADED NOTES:
====================

{notes_text}

====================

Generate the summary now.
"""


        # ======================================
        # IMPORTANT QUESTIONS
        # ======================================

        elif action == "important":

            prompt = f"""
You are an AI Smart Classroom Study Assistant.

Analyze the uploaded study notes and generate the
MOST IMPORTANT QUESTIONS that a student should
prepare for an examination.

Requirements:

- Generate 10 important questions.
- Cover the major topics in the notes.
- Include both conceptual and definition-based
  questions.
- Prefer questions that are likely to be useful
  for exam preparation.
- Do NOT invent topics that are not present in
  the uploaded notes.
- Number every question clearly.
- Keep the language simple.

UPLOADED STUDY NOTES:
====================

{notes_text}

====================

Generate the important questions now.
"""


        # ======================================
        # EXAM QUESTIONS
        # ======================================

        elif action == "exam":

            prompt = f"""
You are an AI Smart Classroom Study Assistant.

Create an exam preparation question paper based
ONLY on the uploaded study notes.

Generate:

1. 5 short-answer questions
2. 5 medium-answer questions
3. 5 long-answer questions

For each question, provide a clear answer.

Requirements:

- Questions must be based on the uploaded notes.
- Cover different important topics.
- Do not invent unrelated topics.
- Make the questions useful for college exam
  preparation.
- Use clear numbering.
- Keep answers student-friendly.

UPLOADED STUDY NOTES:
====================

{notes_text}

====================

Generate the exam questions and answers now.
"""


        # ======================================
        # EXPLAIN SIMPLY
        # ======================================

        elif action == "simple":

            prompt = f"""
You are an AI Smart Classroom Study Assistant.

Explain the important concepts from the uploaded
study notes in very simple language.

Requirements:

- Explain like you are teaching a beginner.
- Use simple words.
- Use headings and bullet points.
- Give small examples where useful.
- Cover the important concepts from the notes.
- Do not add unrelated information.

UPLOADED STUDY NOTES:
====================

{notes_text}

====================

Explain the concepts now.
"""


        # ======================================
        # ASK AI / RAG
        # ======================================

        elif question:

            try:

                chunks = split_text(
                    notes_text,
                    chunk_size=800
                )

                relevant_chunks = retrieve_relevant_chunks(
                    question,
                    chunks,
                    top_k=5
                )

                if relevant_chunks:

                    context = "\n\n".join(
                        item["text"]
                        for item in relevant_chunks
                    )

                else:

                    context = (
                        "No directly relevant section "
                        "was found."
                    )

                prompt = f"""
You are an AI Smart Classroom Study Assistant.

Use the uploaded study notes as your primary source.

RELEVANT NOTE SECTIONS:
=======================

{context}

=======================

STUDENT QUESTION:
{question}

Instructions:

1. Answer clearly and simply.
2. Use the uploaded notes whenever possible.
3. Do not invent information.
4. If the answer is not available in the notes,
   say:

"This information is not available in the
uploaded notes."

5. Give a general explanation only when useful.
"""


            except Exception as e:

                answer = "RAG Error: " + str(e)

                return render_template(
                    "ai_assistant.html",
                    answer=answer,
                    notes_name=notes_name
                )

        else:

            flash("Please select an AI study tool.")

            return redirect("/ai_assistant")


        # ======================================
        # GEMINI AI
        # ======================================

        try:

            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt
            )

            answer = response.text

        except Exception as e:

            answer = "AI Error: " + str(e)


    # ==========================================
    # RETURN PAGE
    # ==========================================

    return render_template(
        "ai_assistant.html",
        answer=answer,
        notes_name=notes_name
    )
# ===============================
# SECURITY AUDIT LOGS
# ===============================

@app.route("/audit_logs", endpoint="security_audit_logs")
def security_audit_logs():

    if not is_teacher():
        return redirect("/teacher_login")

    search = request.args.get("search", "").strip()

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    if search:

        cursor.execute("""
            SELECT username, role, action, timestamp
            FROM audit_logs
            WHERE username LIKE ?
               OR role LIKE ?
               OR action LIKE ?
            ORDER BY id DESC
        """, (
            "%" + search + "%",
            "%" + search + "%",
            "%" + search + "%"
        ))

    else:

        cursor.execute("""
            SELECT username, role, action, timestamp
            FROM audit_logs
            ORDER BY id DESC
        """)

    logs = cursor.fetchall()

    conn.close()

    return render_template(
        "audit_logs.html",
        logs=logs,
        search=search
    )
# ===============================
# SECURITY DASHBOARD
# ===============================

@app.route("/security_dashboard")
def security_dashboard():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Total logs
    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
    """)

    total_logs = cursor.fetchone()[0]

    # Teacher activities
    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE role = 'teacher'
    """)

    teacher_logs = cursor.fetchone()[0]

    # Student activities
    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE role = 'student'
    """)

    student_logs = cursor.fetchone()[0]

    # Today's events
    today = datetime.now(IST).strftime(
        "%d-%m-%Y"
    )

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE timestamp LIKE ?
    """, (today + "%",))

    today_logs = cursor.fetchone()[0]

    # Recent logs
    cursor.execute("""
        SELECT username, role, action, timestamp
        FROM audit_logs
        ORDER BY id DESC
        LIMIT 10
    """)

    logs = cursor.fetchall()

    conn.close()

    return render_template(
        "security_dashboard.html",
        total_logs=total_logs,
        teacher_logs=teacher_logs,
        student_logs=student_logs,
        today_logs=today_logs,
        logs=logs
    )

# =========================================================
# SECURITY CENTER
# =========================================================

@app.route("/security_center")
def security_center():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # -----------------------------------------
    # TOTAL AUDIT LOGS
    # -----------------------------------------

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
    """)

    total_logs = cursor.fetchone()[0]

    # -----------------------------------------
    # TEACHER LOGINS
    # -----------------------------------------

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE action = 'Teacher logged in'
    """)

    teacher_logins = cursor.fetchone()[0]

    # -----------------------------------------
    # STUDENT LOGINS
    # -----------------------------------------

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE action = 'Student logged in'
    """)

    student_logins = cursor.fetchone()[0]

    # -----------------------------------------
    # ATTENDANCE ACTIVITIES
    # -----------------------------------------

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE action LIKE 'Attendance started%'
    """)

    attendance_events = cursor.fetchone()[0]

    # -----------------------------------------
    # STUDENT REGISTRATIONS
    # -----------------------------------------

    cursor.execute("""
        SELECT COUNT(*)
        FROM audit_logs
        WHERE action LIKE 'Registered student:%'
    """)

    registrations = cursor.fetchone()[0]

    # -----------------------------------------
    # RECENT ACTIVITY
    # -----------------------------------------

    cursor.execute("""
        SELECT username, role, action, timestamp
        FROM audit_logs
        ORDER BY id DESC
        LIMIT 10
    """)

    recent_logs = cursor.fetchall()

    conn.close()

    return render_template(
        "security_center.html",
        total_logs=total_logs,
        teacher_logins=teacher_logins,
        student_logins=student_logins,
        attendance_events=attendance_events,
        registrations=registrations,
        recent_logs=recent_logs
    )
# ==========================================
# SUBJECT-WISE ATTENDANCE
# ==========================================

@app.route("/subject_attendance")
def subject_attendance():

    if not is_teacher():
        return redirect("/teacher_login")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Today's date
    today = datetime.now(IST).strftime("%d-%m-%Y")

    # Get all subjects available today
    cursor.execute("""
        SELECT DISTINCT subject
        FROM attendance
        WHERE date = ?
        AND subject IS NOT NULL
        AND subject != ''
        ORDER BY subject
    """, (today,))

    subjects = cursor.fetchall()

    subject_records = {}

    for subject_row in subjects:

        subject = subject_row[0]

        # Get records for this subject
        cursor.execute("""
            SELECT name, roll, time, subject, date, status
            FROM attendance
            WHERE date = ?
            AND subject = ?
            ORDER BY time DESC
        """, (today, subject))

        records = cursor.fetchall()

        # Total records
        total = len(records)

        # Present
        present = sum(
            1 for row in records
            if row[5] == "Present"
        )

        # Absent
        absent = total - present

        # Percentage
        if total > 0:
            percentage = round(
                (present / total) * 100,
                2
            )
        else:
            percentage = 0

        subject_records[subject] = {

            "records": records,

            "total": total,

            "present": present,

            "absent": absent,

            "percentage": percentage

        }

    conn.close()

    return render_template(
        "subject_attendance.html",
        subject_records=subject_records,
        today=today
    )




@app.route("/student-sync")
def student_sync():
    # Allow authenticated students only
    if "username" not in session:
        return redirect(url_for("student_login"))

    if session.get("role") != "student":
        return redirect(url_for("student_login"))

    username = session.get("username", "")
    roll = session.get("roll", "")

    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    try:
        student = None

        if roll:
            student = cursor.execute(
                "SELECT * FROM students WHERE roll = ?",
                (roll,)
            ).fetchone()

        if student is None:
            student = cursor.execute(
                "SELECT * FROM students WHERE name = ?",
                (username,)
            ).fetchone()

        attendance = []
        marks = []

        if student:
            attendance = cursor.execute(
                """
                SELECT subject, date, time, status
                FROM attendance
                WHERE roll = ?
                ORDER BY id DESC
                LIMIT 10
                """,
                (student["roll"],)
            ).fetchall()

            marks = cursor.execute(
                """
                SELECT subject, marks
                FROM marks
                WHERE roll = ?
                ORDER BY id DESC
                """,
                (student["roll"],)
            ).fetchall()

    finally:
        conn.close()

    # Calculate attendance from the latest 10 records
    total_attendance = len(attendance)

    present_count = sum(
        1 for item in attendance
        if (item["status"] or "").strip().lower() == "present"
    )

    attendance_percentage = (
        round((present_count / total_attendance) * 100, 1)
        if total_attendance else 0
    )

    # Calculate average marks
    average_marks = (
        round(
            sum(float(item["marks"] or 0) for item in marks)
            / len(marks),
            1
        )
        if marks else 0
    )


    
    # Academic performance counters
    subjects_needing_attention = 0
    subjects_improving = 0
    subjects_doing_well = 0

    # Generate subject-wise academic insights
    subject_insights = []

    for item in marks:
        subject = item["subject"] or "Unknown Subject"
        score = float(item["marks"] or 0)

        if score < 50:
            subjects_needing_attention += 1
            message = "Needs attention. Consider extra practice and teacher support."
            level = "support"
        elif score < 75:
            subjects_improving += 1
            message = "Making progress. Regular revision may help."
            level = "improve"
        else:
            subjects_doing_well += 1
            message = "Good progress. Continue revising and practising."
            level = "good"

        subject_insights.append({
            "subject": subject,
            "marks": score,
            "message": message,
            "level": level
        })


   
    # Display the dashboard and all calculated information
    return render_template(
        "student_sync.html",
        student=student,
        username=username,
        attendance=attendance,
        marks=marks,
        attendance_percentage=attendance_percentage,
        total_attendance=total_attendance,
        average_marks=average_marks,
        subject_insights=subject_insights,
        subjects_needing_attention=subjects_needing_attention,
        subjects_improving=subjects_improving,
        subjects_doing_well=subjects_doing_well
    )



# ===============================
# RUN APPLICATION
# ===============================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True
    )