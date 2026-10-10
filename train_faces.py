import face_recognition
import os
import pickle

UPLOAD_FOLDER = "static/uploads"
ENCODINGS_FILE = "face_encodings.pkl"

known_face_encodings = []
known_face_names = []

print("Training started...")

for filename in os.listdir(UPLOAD_FOLDER):
    if filename.endswith(".jpg") or filename.endswith(".png") or filename.endswith(".jpeg"):

        image_path = os.path.join(UPLOAD_FOLDER, filename)

        image = face_recognition.load_image_file(image_path)
        encodings = face_recognition.face_encodings(image)

        if len(encodings) > 0:
            known_face_encodings.append(encodings[0])

            name = os.path.splitext(filename)[0]
            known_face_names.append(name)

            print(f"Added: {name}")

        else:
            print(f"No face found in {filename}")

data = {
    "encodings": known_face_encodings,
    "names": known_face_names
}

with open(ENCODINGS_FILE, "wb") as f:
    pickle.dump(data, f)

print("Training completed successfully!")
print("Saved as face_encodings.pkl")