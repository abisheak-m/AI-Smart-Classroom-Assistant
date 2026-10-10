import cv2
import face_recognition
import os
import sqlite3
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))

UPLOAD_FOLDER = "static/uploads"


# =========================================================
# LOAD ONLY ONE STUDENT'S FACE
# =========================================================

def load_student_face(student_roll):

    conn = sqlite3.connect("smart_classroom.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT name, roll, photo
        FROM students
        WHERE roll = ?
    """, (student_roll,))

    student = cursor.fetchone()

    conn.close()

    if not student:
        print("❌ Student not found:", student_roll)
        return None, None, None

    name = student[0]
    usn = student[1]
    photo = student[2]

    image_path = os.path.join(
        UPLOAD_FOLDER,
        photo
    )

    if not os.path.exists(image_path):

        print(
            "❌ Student photo not found:",
            image_path
        )

        return None, None, None

    image = face_recognition.load_image_file(
        image_path
    )

    encodings = face_recognition.face_encodings(
        image
    )

    if len(encodings) == 0:

        print(
            "❌ No face found in registered photo:",
            name
        )

        return None, None, None

    print(
        "✅ Student Face Loaded:",
        name,
        usn
    )

    return encodings[0], name, usn


# =========================================================
# START FACE RECOGNITION
# =========================================================

def start_face_recognition(subject, student_roll):

    print("======================================")
    print("1. Starting Student Face Recognition")
    print("Subject:", subject)
    print("Student USN:", student_roll)
    print("======================================")

    # -----------------------------------------
    # LOAD ONLY LOGGED-IN STUDENT
    # -----------------------------------------

    known_face, student_name, student_usn = \
        load_student_face(student_roll)

    if known_face is None:

        print("❌ Could not load student's face")

        return

    print(
        "✅ Face loaded for:",
        student_name,
        student_usn
    )

    # -----------------------------------------
    # CAMERA
    # -----------------------------------------

    camera = cv2.VideoCapture(
        0,
        cv2.CAP_DSHOW
    )

    if not camera.isOpened():

        print("❌ Camera not opened")

        return

    print("✅ Camera opened successfully")

    attendance_marked = False

    # -----------------------------------------
    # CAMERA LOOP
    # -----------------------------------------

    while True:

        ret, frame = camera.read()

        if not ret:

            print("❌ Camera frame not received")

            break

        # -----------------------------------------
        # RESIZE
        # -----------------------------------------

        small_frame = cv2.resize(
            frame,
            (0, 0),
            fx=0.25,
            fy=0.25
        )

        # -----------------------------------------
        # CONVERT BGR → RGB
        # -----------------------------------------

        rgb_frame = cv2.cvtColor(
            small_frame,
            cv2.COLOR_BGR2RGB
        )

        # -----------------------------------------
        # FIND FACES
        # -----------------------------------------

        face_locations = face_recognition.face_locations(
            rgb_frame
        )

        face_encodings = face_recognition.face_encodings(
            rgb_frame,
            face_locations
        )

        # -----------------------------------------
        # CHECK DETECTED FACES
        # -----------------------------------------

        for face_encoding, location in zip(
            face_encodings,
            face_locations
        ):

            name = "Unknown"
            confidence = 0

            # -----------------------------------------
            # COMPARE ONLY WITH LOGGED-IN STUDENT
            # -----------------------------------------

            distance = face_recognition.face_distance(
                [known_face],
                face_encoding
            )[0]

            print(
                "Face Distance:",
                distance
            )

            # -----------------------------------------
            # MATCH
            # -----------------------------------------

            if distance < 0.60:

                name = student_name

                confidence = round(
                    (1 - distance) * 100,
                    2
                )

                print(
                    "✅ Student matched:",
                    student_name,
                    confidence,
                    "%"
                )

                # -----------------------------------------
                # MARK ATTENDANCE ONLY ONCE
                # -----------------------------------------

                if not attendance_marked:

                    now = datetime.now(IST)

                    date = now.strftime(
                        "%d-%m-%Y"
                    )

                    time = now.strftime(
                        "%I:%M %p"
                    )

                    conn = sqlite3.connect(
                        "smart_classroom.db"
                    )

                    cursor = conn.cursor()

                    # -----------------------------------------
                    # UPDATE ONLY THIS STUDENT
                    # -----------------------------------------

                    cursor.execute("""
                        UPDATE attendance
                        SET status = 'Present',
                            time = ?
                        WHERE roll = ?
                          AND subject = ?
                          AND date = ?
                    """, (
                        time,
                        student_usn,
                        subject,
                        date
                    ))

                    conn.commit()

                    rows_updated = cursor.rowcount

                    conn.close()

                    if rows_updated > 0:

                        attendance_marked = True

                        print(
                            "======================================"
                        )

                        print(
                            "✅ ATTENDANCE SAVED"
                        )

                        print(
                            "Student:",
                            student_name
                        )

                        print(
                            "USN:",
                            student_usn
                        )

                        print(
                            "Subject:",
                            subject
                        )

                        print(
                            "Status: Present"
                        )

                        print(
                            "======================================"
                        )

                        # -----------------------------------------
                        # SAVE ATTENDANCE PROOF
                        # -----------------------------------------

                        proof_folder = \
                            "attendance_proofs"

                        os.makedirs(
                            proof_folder,
                            exist_ok=True
                        )

                        proof_time = datetime.now(
                            IST
                        ).strftime(
                            "%d-%m-%Y_%H-%M-%S"
                        )

                        proof_file = os.path.join(
                            proof_folder,
                            f"{student_name}_{proof_time}.jpg"
                        )

                        cv2.imwrite(
                            proof_file,
                            frame
                        )

                        print(
                            "Proof Saved:",
                            proof_file
                        )

                    else:

                        print(
                            "⚠️ No attendance record found "
                            "to update."
                        )

            else:

                print(
                    "❌ Face does not match logged-in student"
                )

            # -----------------------------------------
            # SCALE FACE LOCATION
            # -----------------------------------------

            top, right, bottom, left = location

            top *= 4
            right *= 4
            bottom *= 4
            left *= 4

            # -----------------------------------------
            # DRAW RECTANGLE
            # -----------------------------------------

            cv2.rectangle(
                frame,
                (left, top),
                (right, bottom),
                (0, 255, 0),
                2
            )

            # -----------------------------------------
            # DISPLAY NAME
            # -----------------------------------------

            display_text = (
                f"{name} {confidence}%"
                if name != "Unknown"
                else "Face Not Matched"
            )

            cv2.putText(
                frame,
                display_text,
                (left, top - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2
            )

        # -----------------------------------------
        # CAMERA WINDOW
        # -----------------------------------------

        cv2.imshow(
            "AI Face Recognition",
            frame
        )

        # -----------------------------------------
        # EXIT WITH Q
        # -----------------------------------------

        if cv2.waitKey(1) & 0xFF == ord("q"):

            break

    # -----------------------------------------
    # CLOSE CAMERA
    # -----------------------------------------

    camera.release()

    cv2.destroyAllWindows()

    print(
        "✅ Face Recognition Session Completed"
    )