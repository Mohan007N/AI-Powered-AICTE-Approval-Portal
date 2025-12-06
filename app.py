from flask import Flask, request, redirect, url_for, render_template, send_from_directory, session, jsonify
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
import sqlite3
import os

app = Flask(__name__)
app.secret_key = 'supersecretkey'
UPLOAD_FOLDER = 'uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx'}

# Ensure upload folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    # Create users table with password hash and is_official flag
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT,
        institution TEXT,
        status TEXT DEFAULT 'pending'
    )''')
    # Ensure columns added for newer schema
    c.execute("PRAGMA table_info(users)")
    existing_cols = [r[1] for r in c.fetchall()]
    # Add password_hash column if missing
    if 'password_hash' not in existing_cols:
        try:
            c.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
        except Exception:
            pass
    # Add is_official column if missing
    if 'is_official' not in existing_cols:
        try:
            c.execute("ALTER TABLE users ADD COLUMN is_official INTEGER DEFAULT 0")
        except Exception:
            pass
    # Add created_at column if missing
    if 'created_at' not in existing_cols:
        try:
            c.execute("ALTER TABLE users ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        except Exception:
            pass
    # Add application_code column if missing (used to identify applications)
    if 'application_code' not in existing_cols:
        try:
            c.execute("ALTER TABLE users ADD COLUMN application_code TEXT")
        except Exception:
            pass
    c.execute('''CREATE TABLE IF NOT EXISTS submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        filename TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    conn.commit()
    conn.close()

app.secret_key = 'your_secret_key_here'
init_db()

# Create a default official account if none exists (for initial testing)
def ensure_default_official():
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id FROM users WHERE is_official = 1 LIMIT 1')
    row = c.fetchone()
    if not row:
        pwd = generate_password_hash('123456')
        c.execute('INSERT OR IGNORE INTO users (name, email, password_hash, is_official) VALUES (?, ?, ?, ?)',
                  ('Default Official', 'official@gmail.com', pwd, 1))
        conn.commit()
    conn.close()

ensure_default_official()


@app.route('/register', methods=['POST'])
def register():
    data = request.get_json() or {}
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    if not name or not email or not password:
        return jsonify({'success': False, 'message': 'Missing fields'}), 400
    conn = get_db()
    c = conn.cursor()
    try:
        pwd_hash = generate_password_hash(password)
        c.execute('INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)', (name, email, pwd_hash))
        conn.commit()
        user_id = c.lastrowid
        conn.close()
        session['user_id'] = user_id
        session['user_name'] = name
        return jsonify({'success': True, 'user_id': user_id})
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'success': False, 'message': 'Email already registered'}), 409


@app.route('/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    email = data.get('email')
    password = data.get('password')
    if not email or not password:
        return jsonify({'success': False, 'message': 'Missing credentials'}), 400
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE email = ?', (email,))
    user = c.fetchone()
    conn.close()
    if user and user['password_hash'] and check_password_hash(user['password_hash'], password):
        session['user_id'] = user['id']
        session['user_name'] = user['name']
        session['official'] = bool(user['is_official'])
        return jsonify({'success': True, 'user_id': user['id'], 'name': user['name']})
    return jsonify({'success': False, 'message': 'Invalid email or password'}), 401


@app.route('/logout', methods=['POST'])
def logout():
    session_keys = list(session.keys())
    for k in session_keys:
        session.pop(k, None)
    return jsonify({'success': True})

@app.route('/submit', methods=['POST'])
def submit():
    # Accept multipart/form-data with fields: name, email, institution and files[]
    name = request.form.get('name')
    email = request.form.get('email')
    institution = request.form.get('institution')
    files = request.files.getlist('documents') or request.files.getlist('files')

    conn = get_db()
    c = conn.cursor()
    user_id = None
    application_code = None

    # If user is logged in, use session user
    if session.get('user_id'):
        user_id = session.get('user_id')
        # update profile fields if provided
        if name or email or institution:
            c.execute('UPDATE users SET name = COALESCE(?, name), email = COALESCE(?, email), institution = COALESCE(?, institution) WHERE id = ?', (name, email, institution, user_id))
    else:
        # create or find user by email
        if email:
            c.execute('SELECT id, application_code FROM users WHERE email = ?', (email,))
            existing = c.fetchone()
            if existing:
                user_id = existing['id']
                application_code = existing['application_code']
                c.execute('UPDATE users SET name = COALESCE(?, name), institution = COALESCE(?, institution) WHERE id = ?', (name, institution, user_id))
            else:
                c.execute('INSERT INTO users (name, email, institution) VALUES (?, ?, ?)', (name, email, institution))
                user_id = c.lastrowid

    # ensure application_code exists
    if user_id:
        c.execute('SELECT application_code FROM users WHERE id = ?', (user_id,))
        row = c.fetchone()
        if row and row['application_code']:
            application_code = row['application_code']
        else:
            # generate a code and save
            import datetime, random
            code = 'AICTE-ACCR-{}-{}'.format(datetime.datetime.utcnow().year, str(random.randint(100000, 999999)))
            c.execute('UPDATE users SET application_code = ? WHERE id = ?', (code, user_id))
            application_code = code

    saved_files = []
    for file in files:
        if file and file.filename and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            # ensure unique filename (prefix with user id and timestamp)
            import time
            unique_name = f"{int(time.time())}_{user_id}_{filename}"
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_name))
            c.execute('INSERT INTO submissions (user_id, filename) VALUES (?, ?)', (user_id, unique_name))
            saved_files.append(unique_name)

    conn.commit()
    conn.close()

    return jsonify({'success': True, 'message': 'Submitted successfully', 'user_id': user_id, 'application_code': application_code, 'files': saved_files})

@app.route('/official/login', methods=['POST'])
def official_login():
    try:
        data = request.json
        if not data or 'email' not in data or 'password' not in data:
            return jsonify({'success': False, 'message': 'Missing credentials'})
        # allow login of designated official accounts stored in DB as well
        email = data.get('email')
        password = data.get('password')
        conn = get_db()
        c = conn.cursor()
        c.execute('SELECT * FROM users WHERE email = ? AND is_official = 1', (email,))
        user = c.fetchone()
        conn.close()
        if user and user['password_hash'] and check_password_hash(user['password_hash'], password):
            session['official'] = True
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            return jsonify({'success': True})
        # fallback to simple hardcoded credential for initial demo
        if data['email'] == 'official@gmail.com' and data['password'] == '123456':
            session['official'] = True
            session['user_name'] = 'Official'
            return jsonify({'success': True})
        return jsonify({'success': False, 'message': 'Invalid credentials'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/official/submissions', methods=['GET'])
def official_submissions():
    if not session.get('official'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    conn = get_db()
    c = conn.cursor()
    # return a list of applicants with their files
    c.execute('SELECT users.id as user_id, users.name, users.email, users.institution, users.status, users.application_code, submissions.filename FROM users LEFT JOIN submissions ON users.id = submissions.user_id ORDER BY users.id')
    rows = c.fetchall()
    result = {}
    for row in rows:
        uid = row['user_id']
        if uid is None:
            continue
        if uid not in result:
            result[uid] = {
                'user_id': uid,
                'name': row['name'],
                'email': row['email'],
                'institution': row['institution'],
                'status': row['status'],
                'application_code': row['application_code'],
                'files': []
            }
        if row['filename']:
            result[uid]['files'].append(row['filename'])
    conn.close()
    # convert to list
    submissions_list = list(result.values())
    return jsonify({'success': True, 'submissions': submissions_list})


@app.route('/my/submissions', methods=['GET'])
def my_submissions():
    # returns submissions for currently logged-in user
    if not session.get('user_id'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    uid = session.get('user_id')
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id as user_id, name, email, institution, status, application_code FROM users WHERE id = ?', (uid,))
    user = c.fetchone()
    if not user:
        conn.close()
        return jsonify({'success': False, 'message': 'User not found'}), 404
    c.execute('SELECT filename FROM submissions WHERE user_id = ?', (uid,))
    files = [r['filename'] for r in c.fetchall()]
    conn.close()
    return jsonify({'success': True, 'user': {'user_id': user['user_id'], 'name': user['name'], 'email': user['email'], 'institution': user['institution'], 'status': user['status'], 'application_code': user['application_code'], 'files': files}})

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/')
def serve_index():
    # Serve the HTML file placed under the `index.html` directory
    try:
        return send_from_directory('index.html', 'index.html')
    except Exception:
        return "Index file not found", 404

@app.route('/official/approve/<int:user_id>', methods=['POST'])
def approve_user(user_id):
    if not session.get('official'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    conn = get_db()
    c = conn.cursor()
    c.execute('UPDATE users SET status = ? WHERE id = ?', ('approved', user_id))
    conn.commit()
    # return updated status
    c.execute('SELECT status FROM users WHERE id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    new_status = row['status'] if row else 'approved'
    return jsonify({'success': True, 'message': 'User approved', 'status': new_status})


# Global error handler that returns JSON for uncaught exceptions
@app.errorhandler(Exception)
def handle_uncaught_exception(e):
    # If it's an HTTPException (e.g., 404), use its code and description
    if isinstance(e, HTTPException):
        return jsonify({'success': False, 'message': e.description}), e.code
    # For other exceptions return a JSON error with 500
    return jsonify({'success': False, 'message': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True)
