import cv2
import face_recognition
import mediapipe as mp
import os
import sqlite3
import numpy as np
from datetime import datetime

UPLOAD_FOLDER = "static/uploads"

# -------------------------------
# MediaPipe Face Mesh
# -------------------------------
mp_face_mesh = mp.solutions.face_mesh

face_mesh = mp_face_mesh.FaceMesh(
    max_num_faces=1,
    refine_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)


def load_known_faces():

    known_faces = []
    known_names = []
    known_usn = []

    conn = sqlite3.connect("smart_classroom.db")
    cursor = conn.cursor()

    cursor.execute("SELECT name, roll, photo FROM students")
    students = cursor.fetchall()

    conn.close()

    for student in students:

        name = student[0]
        usn = student[1]
        photo = student[2]

        image_path = os.path.join(UPLOAD_FOLDER, photo)

        if os.path.exists(image_path):

            image = face_recognition.load_image_file(image_path)

            encodings = face_recognition.face_encodings(image)

            if len(encodings) > 0:

                known_faces.append(encodings[0])
                known_names.append(name)
                known_usn.append(usn)

    return known_faces, known_names, known_usn


def check_head_position(frame):

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    results = face_mesh.process(rgb)

    if not results.multi_face_landmarks:
        return "NO_FACE"

    landmarks = results.multi_face_landmarks[0].landmark

    nose_x = landmarks[1].x

    if nose_x < 0.42:
        return "LEFT"

    elif nose_x > 0.58:
        return "RIGHT"

    return "CENTER"