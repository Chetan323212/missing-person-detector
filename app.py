try:
    from gevent import monkey
    monkey.patch_all()
except ImportError:
    pass

import os
import sqlite3
import uuid
import logging
import base64
import requests
import time
import re
import sys
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, flash
from werkzeug.security import generate_password_hash, check_password_hash
from flask_cors import CORS
from flask_socketio import SocketIO, emit  # Added for real-time dashboard updates
from dotenv import load_dotenv

# Load environment variables from .env file if available
load_dotenv()

# --- Logging Setup ---
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s %(levelname)s %(name)s %(threadName)s : %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('server.log', mode='a')
    ]
)

# --- App Setup ---
app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)
app.secret_key = os.getenv('SECRET_KEY', 'a-very-secret-and-secure-key-for-sessions')
# Initialize SocketIO for real-time alerts
socketio = SocketIO(app, cors_allowed_origins="*")

DATABASE = 'database.db'
UPLOAD_FOLDER = 'static/uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Ensure upload directory exists at app startup
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- Database Initialization ---
def init_db():
    try:
        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'branch')), branch_name TEXT, branch_address TEXT,
                mobile_number TEXT, state TEXT, city TEXT
            )
        ''')

        cursor.execute("SELECT * FROM users WHERE email = 'admin'")
        if cursor.fetchone() is None:
            admin_initial_password = os.getenv('ADMIN_INITIAL_PASSWORD', 'admin')
            cursor.execute(
                "INSERT INTO users (email, password, role) VALUES (?, ?, ?)",
                ('admin', generate_password_hash(admin_initial_password), 'admin')
            )

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missing_persons (
                id INTEGER PRIMARY KEY AUTOINCREMENT, first_name TEXT, last_name TEXT, father_name TEXT,
                mother_name TEXT, relative_name TEXT, age INTEGER, gender TEXT, blood_group TEXT,
                height TEXT, weight TEXT, eye_colour TEXT, hair_colour TEXT, birth_mark TEXT,
                phone_number TEXT, nationality TEXT, occupation TEXT, address TEXT, city TEXT,
                state TEXT, last_seen TEXT, date_missing TEXT, photo TEXT, id_proof TEXT,
                generated_photo_1 TEXT, generated_photo_2 TEXT, generated_photo_3 TEXT, generated_photo_4 TEXT,
                added_by TEXT
            )
        ''')
        
        try:
            cursor.execute("ALTER TABLE missing_persons ADD COLUMN added_by TEXT")
        except sqlite3.OperationalError:
            pass # Column already exists
            
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS detections (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, location TEXT, city TEXT, time TEXT, confidence TEXT,
                notified_email TEXT, branch_name TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS criminals (
                id INTEGER PRIMARY KEY AUTOINCREMENT, first_name TEXT, last_name TEXT, father_name TEXT,
                mother_name TEXT, relative_name TEXT, age INTEGER, gender TEXT, blood_group TEXT,
                height TEXT, weight TEXT, eye_colour TEXT, hair_colour TEXT, birth_mark TEXT,
                phone_number TEXT, nationality TEXT, occupation TEXT, address TEXT, city TEXT,
                state TEXT, crime_level TEXT, photo TEXT, id_proof TEXT
            )
        ''')
        
        conn.commit()
        conn.close()
        app.logger.info("Database initialized successfully.")
    except Exception as e:
        app.logger.error(f"Failed to initialize database: {e}")

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

# --- REAL-TIME DETECTION BROADCAST ---
@app.route('/api/broadcast_detection', methods=['POST'])
def broadcast_detection():
    """
    Endpoint for run_detector.py to send detection data.
    This data is then pushed to the dashboard via WebSockets.
    """
    if request.is_json:
        data = request.get_json()
        
        # Save detection to database
        try:
            conn = get_db_connection()
            existing = conn.execute('SELECT id FROM detections WHERE name = ?', (data.get('name'),)).fetchone()
            if existing:
                conn.execute(
                    'UPDATE detections SET location = ?, city = ?, time = ?, confidence = ?, notified_email = ?, branch_name = ? WHERE id = ?',
                    (data.get('location'), data.get('city'), data.get('time'), data.get('confidence'), data.get('notified_email'), data.get('branch_name'), existing['id'])
                )
            else:
                conn.execute(
                    'INSERT INTO detections (name, location, city, time, confidence, notified_email, branch_name) VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (data.get('name'), data.get('location'), data.get('city'), data.get('time'), data.get('confidence'), data.get('notified_email'), data.get('branch_name'))
                )
            conn.commit()
            conn.close()
        except Exception as e:
            app.logger.error(f"Failed to save detection: {e}")

        # Emit the detection data to all connected web clients
        socketio.emit('new_detection', data)
        app.logger.info(f"Broadcasted detection for: {data.get('name')}")
        return jsonify({"status": "success", "message": "Alert sent to dashboard"}), 200
    return jsonify({"status": "error", "message": "Invalid request"}), 400

@app.route('/api/detections', methods=['GET'])
def get_detections():
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    conn = get_db_connection()
    detections = conn.execute('SELECT * FROM detections ORDER BY id DESC LIMIT 50').fetchall()
    conn.close()
    return jsonify([dict(row) for row in detections])

# --- Login/Logout and Page Rendering ---
@app.route('/')
def main_page():
    if 'username' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('branch_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE email = ?', (username,)).fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['username'] = user['email']
            session['role'] = user['role']
            app.logger.info(f"User '{username}' logged in successfully.")
            return redirect(url_for('main_page'))
        else:
            flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been successfully logged out.', 'success')
    return redirect(url_for('login'))

@app.route('/admin_dashboard')
def admin_dashboard():
    if 'username' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))
    return render_template('Dashbord.html')

@app.route('/branch_dashboard')
def branch_dashboard():
    if 'username' not in session or session.get('role') != 'branch':
        return redirect(url_for('login'))
    return render_template('branch_dashboard.html')


# --- BRANCH MANAGEMENT (ADMIN ONLY) ---
@app.route('/api/branches', methods=['GET', 'POST'])
def handle_branches():
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({'message': 'Unauthorized'}), 401

    conn = get_db_connection()
    if request.method == 'POST':
        data = request.get_json()
        hashed_password = generate_password_hash(data['password'])
        try:
            conn.execute(
                '''INSERT INTO users (email, password, role, branch_name, branch_address, mobile_number, state, city)
                   VALUES (?, ?, 'branch', ?, ?, ?, ?, ?)''',
                (data['email'], hashed_password, data.get('branch_name'), data.get('branch_address'),
                 data.get('mobile_number'), data.get('state'), data.get('city'))
            )
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Branch created successfully!'})
        except sqlite3.IntegrityError:
            return jsonify({'status': 'error', 'message': 'Branch with this email already exists.'}), 400
        except Exception as e:
            return jsonify({'status': 'error', 'message': 'Server error.'}), 500
        finally:
            conn.close()
    
    branches = conn.execute("SELECT id, email, branch_name, branch_address, mobile_number, state, city FROM users WHERE role = 'branch'").fetchall()
    conn.close()
    return jsonify([dict(row) for row in branches])

@app.route('/api/branches/<int:branch_id>', methods=['DELETE'])
def delete_branch(branch_id):
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({'message': 'Unauthorized'}), 401
    try:
        conn = get_db_connection()
        conn.execute('DELETE FROM users WHERE id = ? AND role = ?', (branch_id, 'branch'))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': 'Branch deleted successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': 'Server error while deleting branch.'}), 500


# --- SHARED DATA API (MISSING & CRIMINALS) ---
@app.route('/api/missing_persons', methods=['GET', 'POST'])
def handle_missing_persons():
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401

    conn = get_db_connection()
    if request.method == 'POST':
        try:
            data = request.form.to_dict()
            photo_path = None
            id_proof_path = None
            
            if 'photo' in request.files and request.files['photo'].filename != '':
                photo = request.files['photo']
                filename = str(uuid.uuid4()) + "_" + photo.filename
                photo_path = os.path.join('uploads', filename)
                photo.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            if 'id_proof' in request.files and request.files['id_proof'].filename != '':
                id_proof = request.files['id_proof']
                filename = str(uuid.uuid4()) + "_" + id_proof.filename
                id_proof_path = os.path.join('uploads', filename)
                id_proof.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            conn.execute(
                '''INSERT INTO missing_persons (first_name, last_name, father_name, mother_name, relative_name, age, gender,
                blood_group, height, weight, eye_colour, hair_colour, birth_mark, phone_number, nationality, occupation,
                address, city, state, last_seen, date_missing, photo, id_proof, added_by)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (data.get('first_name'), data.get('last_name'), data.get('father_name'), data.get('mother_name'), data.get('relative_name'),
                data.get('age'), data.get('gender'), data.get('blood_group'), data.get('height'), data.get('weight'), data.get('eye_colour'),
                data.get('hair_colour'), data.get('birth_mark'), data.get('phone_number'), data.get('nationality'), data.get('occupation'),
                data.get('address'), data.get('city'), data.get('state'), data.get('last_seen'), data.get('date_missing'), photo_path, id_proof_path, session.get('username'))
            )
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Missing person added successfully'})
        except Exception as e:
            app.logger.error(f"Error adding missing person: {e}")
            return jsonify({'status': 'error', 'message': 'Server error while adding record.'}), 500
        finally:
            conn.close()

    persons = conn.execute('SELECT * FROM missing_persons').fetchall()
    conn.close()
    return jsonify([dict(row) for row in persons])

@app.route('/api/missing_persons/<int:person_id>', methods=['DELETE'])
def delete_missing_person(person_id):
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    try:
        conn = get_db_connection()
        conn.execute('DELETE FROM missing_persons WHERE id = ?', (person_id,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': 'Record deleted successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': 'Server error while deleting record.'}), 500

# --- REPLICATE API (INSTRUCT-PIX2PIX) ---
@app.route('/api/missing_persons/<int:person_id>/generate', methods=['POST'])
def generate_images(person_id):
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    
    data = request.get_json()
    prompt_text = data.get('prompt')
    if not prompt_text:
        return jsonify({'status': 'error', 'message': 'No prompt provided.'}), 400

    app.logger.info(f"Replicate generation requested for ID {person_id}: '{prompt_text}'")

    conn = get_db_connection()
    person = conn.execute('SELECT * FROM missing_persons WHERE id = ?', (person_id,)).fetchone()
    
    if not person or not person['photo']:
        conn.close()
        return jsonify({'status': 'error', 'message': 'Original photo not found.'}), 404

    db_slot = None
    if not person['generated_photo_1']: db_slot = 'generated_photo_1'
    elif not person['generated_photo_2']: db_slot = 'generated_photo_2'
    elif not person['generated_photo_3']: db_slot = 'generated_photo_3'
    elif not person['generated_photo_4']: db_slot = 'generated_photo_4'
    else:
        conn.close()
        return jsonify({'status': 'error', 'message': 'All 4 image slots are full.'}), 400
    conn.close()

    try:
        original_image_path = os.path.join(app.config['UPLOAD_FOLDER'], os.path.basename(person['photo']))
        
        if not os.path.exists(original_image_path):
            return jsonify({'status': 'error', 'message': 'Original photo file not found on disk.'}), 404
            
        # Read the Colab URL from environment variable or COLAB_URL.txt
        colab_url = os.getenv('COLAB_URL')
        if not colab_url:
            colab_url_path = "COLAB_URL.txt"
            if os.path.exists(colab_url_path):
                with open(colab_url_path, "r") as f:
                    colab_url = f.read().strip()
            
        if not colab_url or not colab_url.startswith("http"):
            return jsonify({'status': 'error', 'message': 'COLAB_URL not set in environment or invalid COLAB_URL.txt.'}), 500
            
        app.logger.info(f"Sending image to Colab API at {colab_url}...")

        # Prepare multipart/form-data
        with open(original_image_path, "rb") as image_file:
            files = {'image': image_file}
            data = {'prompt': prompt_text}
            
            # Send to Colab
            image_response = requests.post(f"{colab_url}/generate", files=files, data=data, timeout=120)
        
        if image_response.status_code != 200:
            app.logger.error(f"Colab returned error: {image_response.text}")
            return jsonify({'status': 'error', 'message': 'Failed to generate image via Colab.'}), 500

        filename = f"gen_colab_{uuid.uuid4()}.jpg" 
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        
        with open(filepath, "wb") as f:
            f.write(image_response.content)
        
        generated_filename = os.path.join('uploads', filename)
        
        conn = get_db_connection()
        conn.execute(f"UPDATE missing_persons SET {db_slot} = ? WHERE id = ?", (generated_filename, person_id))
        conn.commit()
        conn.close()
        
        app.logger.info("Generation successful via Colab!")
        return jsonify({'status': 'success', 'message': 'Image generated successfully.'})

    except requests.exceptions.RequestException as e:
        app.logger.error(f"Colab connection error: {repr(e)}")
        return jsonify({'status': 'error', 'message': f'Could not connect to Colab: {str(e)}. Make sure your notebook is running!'}), 500
    except Exception as e:
        app.logger.error(f"Generation Error: {repr(e)}")
        return jsonify({'status': 'error', 'message': f'Server error: {str(e)}'}), 500

@app.route('/api/criminals', methods=['GET', 'POST'])
def handle_criminals():
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    conn = get_db_connection()
    if request.method == 'POST':
        try:
            data = request.form.to_dict()
            photo_path = None
            id_proof_path = None
            
            if 'photo' in request.files and request.files['photo'].filename != '':
                photo = request.files['photo']
                filename = str(uuid.uuid4()) + "_" + photo.filename
                photo_path = os.path.join('uploads', filename)
                photo.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            if 'id_proof' in request.files and request.files['id_proof'].filename != '':
                id_proof = request.files['id_proof']
                filename = str(uuid.uuid4()) + "_" + id_proof.filename
                id_proof_path = os.path.join('uploads', filename)
                id_proof.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            conn.execute(
                '''INSERT INTO criminals (first_name, last_name, father_name, mother_name, relative_name, age, gender,
                blood_group, height, weight, eye_colour, hair_colour, birth_mark, phone_number, nationality, occupation,
                address, city, state, crime_level, photo, id_proof)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (data.get('first_name'), data.get('last_name'), data.get('father_name'), data.get('mother_name'), data.get('relative_name'),
                data.get('age'), data.get('gender'), data.get('blood_group'), data.get('height'), data.get('weight'), data.get('eye_colour'),
                data.get('hair_colour'), data.get('birth_mark'), data.get('phone_number'), data.get('nationality'), data.get('occupation'),
                data.get('address'), data.get('city'), data.get('state'), data.get('crime_level'), photo_path, id_proof_path)
            )
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Criminal added successfully'})
        except Exception as e:
            app.logger.error(f"Error adding criminal: {e}")
            return jsonify({'status': 'error', 'message': 'Server error while adding record.'}), 500
        finally:
            conn.close()
    
    criminals = conn.execute('SELECT * FROM criminals').fetchall()
    conn.close()
    return jsonify([dict(row) for row in criminals])

@app.route('/api/criminals/<int:criminal_id>', methods=['DELETE'])
def delete_criminal(criminal_id):
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    try:
        conn = get_db_connection()
        conn.execute('DELETE FROM criminals WHERE id = ?', (criminal_id,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': 'Record deleted successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': 'Server error while deleting record.'}), 500

@app.route('/api/logs', methods=['GET'])
def get_logs():
    if 'username' not in session:
        return jsonify({'message': 'Unauthorized'}), 401
    try:
        with open('server.log', 'r') as f:
            lines = f.readlines()
            last_100_lines = lines[-100:]
            return jsonify("\n".join(last_100_lines))
    except FileNotFoundError:
        return jsonify("Log file not found."), 404

# Initialize database tables and folders on application startup
init_db()

if __name__ == '__main__':
    app.logger.info("Starting Flask server with SocketIO...")
    port = int(os.getenv('PORT', 5000))
    debug_mode = os.getenv('FLASK_DEBUG', 'True').lower() in ('true', '1')
    # Use socketio.run instead of app.run for WebSocket features
    socketio.run(app, debug=debug_mode, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True)