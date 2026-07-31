import cv2
import os
import sqlite3
import numpy as np
import face_recognition
import time
import requests
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

# --- Configuration ---
DATABASE_PATH = os.getenv('DATABASE_PATH', 'database.db')
UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', 'static/uploads')
# Tolerance determines how strict the match is. Lower = more strict. 0.5 is a good baseline.
TOLERANCE = float(os.getenv('FACE_TOLERANCE', '0.5'))

# --- Gmail Configuration ---
GMAIL_USER = os.getenv('GMAIL_USER', '')
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD', '')

# --- Server & Camera Configuration ---
SERVER_URL = os.getenv('SERVER_URL', 'http://127.0.0.1:5000').rstrip('/')
CAMERA_LOCATION = os.getenv('CAMERA_LOCATION', 'Main Entrance Camera')
CAMERA_CITY = os.getenv('CAMERA_CITY', 'New York')

# These will hold our "face database" in memory
reference_encodings = []
reference_names = []
reference_added_by = []

def send_alert_email(name, frame, distance, branch_email, branch_name):
    """
    Sends an email with the detected person's info and captured face image.
    """
    msg = MIMEMultipart()
    msg['Subject'] = f"🚨 ALERT: Missing Person {name} Detected"
    msg['From'] = GMAIL_USER
    msg['To'] = branch_email

    # Convert distance to a pseudo-confidence percentage for the UI
    confidence = round((1 - distance) * 100, 2)
    body = f"""
    <h3>Missing Person Match Found</h3>
    <p><b>Person Name:</b> {name}</p>
    <p><b>Branch Name:</b> {branch_name}</p>
    <p><b>Location:</b> {CAMERA_LOCATION}</p>
    <p><b>City:</b> {CAMERA_CITY}</p>
    <p><b>Confidence:</b> {confidence}%</p>
    <p><b>Time:</b> {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
    """
    msg.attach(MIMEText(body, 'html'))

    # Encode the current frame to JPEG and attach
    success, encoded_image = cv2.imencode('.jpg', frame)
    if success:
        image_attach = MIMEImage(encoded_image.tobytes())
        image_attach.add_header('Content-ID', '<detected_face>')
        msg.attach(image_attach)

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.send_message(msg)
        server.quit()
        print(f"Email alert sent to {branch_name} ({branch_email})")
    except Exception as e:
        print(f"Failed to send email to {branch_email}: {e}")

def load_reference_data():
    """
    Loads missing person photos from the DB and generates facial encodings.
    """
    global reference_encodings, reference_names, reference_added_by
    print("Loading reference faces from database...")
    reference_encodings = []
    reference_names = []
    reference_added_by = []
    
    try:
        conn = sqlite3.connect(DATABASE_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT first_name, last_name, photo, generated_photo_1, generated_photo_2, generated_photo_3, generated_photo_4, added_by FROM missing_persons")
        persons = cursor.fetchall()
        
        if not persons:
            print("WARNING: No missing persons found in the database.")
            conn.close()
            return

        for person in persons:
            name = f"{person[0]} {person[1]}"
            image_paths = [person[2], person[3], person[4], person[5], person[6]]
            
            for img_path in image_paths:
                if not img_path: continue
                full_image_path = os.path.join(UPLOAD_FOLDER, os.path.basename(img_path))
                if not os.path.exists(full_image_path): continue
                    
                try:
                    # Load image and convert BGR (OpenCV) to RGB (face_recognition)
                    img = cv2.imread(full_image_path)
                    if img is None: continue
                    rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                    
                    # Generate the 128-d encoding for the face
                    encodings = face_recognition.face_encodings(rgb_img)
                    if len(encodings) > 0:
                        reference_encodings.append(encodings[0])
                        reference_names.append(name)
                        reference_added_by.append(person[7]) # added_by
                except Exception as e:
                    print(f"Error processing {full_image_path}: {e}")
        conn.close()
        print(f"Successfully loaded {len(reference_encodings)} reference face encodings.")
    except Exception as e:
        print(f"Failed to load reference database: {e}")

def start_video_feed():
    cap = cv2.VideoCapture(0)
    email_cooldowns = {} 
    dashboard_cooldowns = {}
    EMAIL_COOLDOWN_SECONDS = 300 # 5 minutes
    DASHBOARD_COOLDOWN_SECONDS = 5 # 5 seconds

    print("\nStarting video feed. Press 'q' to quit.")
    
    # Process every nth frame to save CPU power
    frame_count = 0
    
    while True:
        ret, frame = cap.read()
        if not ret:
            print("Failed to grab frame. Is the camera unplugged or used by another app?")
            time.sleep(1)
            # Process GUI events to prevent window freeze
            if cv2.waitKey(1) & 0xFF == ord('q'): break
            continue

        frame_count += 1
        
        if frame_count % 3 != 0:
            cv2.imshow('Missing Person Detector', frame)
            if cv2.waitKey(1) & 0xFF == ord('q'): break
            continue

        try:
            # Resize frame to 1/4 size for faster face detection processing
            small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
            # Convert OpenCV BGR to RGB
            rgb_small_frame = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)
            
            # Find all face locations and encodings in the current frame
            face_locations = face_recognition.face_locations(rgb_small_frame)
            face_encodings = face_recognition.face_encodings(rgb_small_frame, face_locations)

            for (top, right, bottom, left), face_encoding in zip(face_locations, face_encodings):
                # Scale back up face locations since the frame we detected in was scaled to 1/4 size
                top *= 4
                right *= 4
                bottom *= 4
                left *= 4

                # Check if the face matches any known faces
                matches = face_recognition.compare_faces(reference_encodings, face_encoding, tolerance=TOLERANCE)
                name = None
                distance_val = 1.0

                # Use the known face with the smallest distance to the new face
                face_distances = face_recognition.face_distance(reference_encodings, face_encoding)
                if len(face_distances) > 0:
                    best_match_index = np.argmin(face_distances)
                    if matches[best_match_index]:
                        name = reference_names[best_match_index]
                        distance_val = face_distances[best_match_index]

                if name:
                    color = (0, 255, 0) # Green for match
                    label = f"{name} ({distance_val:.2f})"
                    
                    # --- ALERT LOGIC ---
                    current_time = time.time()
                    last_email = email_cooldowns.get(name, 0)
                    last_dashboard = dashboard_cooldowns.get(name, 0)
                    
                    # Find branch details
                    added_by_email = reference_added_by[best_match_index]
                    branch_name = "Admin/Unknown Branch"
                    
                    try:
                        conn = sqlite3.connect(DATABASE_PATH)
                        cursor = conn.cursor()
                        cursor.execute("SELECT branch_name FROM users WHERE email = ?", (added_by_email,))
                        row = cursor.fetchone()
                        if row and row[0]:
                            branch_name = row[0]
                        conn.close()
                    except Exception as e:
                        pass
                        
                    # 1. Send Email Alert
                    if current_time - last_email > EMAIL_COOLDOWN_SECONDS:
                        if added_by_email:
                            send_alert_email(name, frame, distance_val, added_by_email, branch_name)
                        email_cooldowns[name] = current_time
                    
                    # 2. Broadcast to Dashboard
                    if current_time - last_dashboard > DASHBOARD_COOLDOWN_SECONDS:
                        try:
                            detection_info = {
                                "name": name,
                                "location": CAMERA_LOCATION,
                                "city": CAMERA_CITY,
                                "time": time.strftime("%I:%M %p"),
                                "confidence": f"{round((1-distance_val)*100, 1)}%",
                                "notified_email": added_by_email,
                                "branch_name": branch_name
                            }
                            requests.post(f'{SERVER_URL}/api/broadcast_detection', json=detection_info)
                        except Exception as e:
                            print(f"Dashboard broadcast failed: {e}")
                        dashboard_cooldowns[name] = current_time
                else:
                    color = (0, 0, 255) # Red for unknown
                    label = "Unknown"

                # Draw a box around the face
                cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
                # Draw a label with a name below the face
                cv2.rectangle(frame, (left, bottom - 35), (right, bottom), color, cv2.FILLED)
                cv2.putText(frame, label, (left + 6, bottom - 6), cv2.FONT_HERSHEY_DUPLEX, 0.6, (255, 255, 255), 1)

        except Exception as e:
            print(f"Error during detection: {e}") 

        cv2.imshow('Missing Person Detector', frame)
        if cv2.waitKey(1) & 0xFF == ord('q'): break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    load_reference_data()
    if len(reference_encodings) > 0:
        start_video_feed()
    else:
        print("No reference data found. Please add a missing person via the dashboard first.")