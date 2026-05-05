"""
dashboard/app.py
----------------
Secured Local Web Dashboard
"""

import sqlite3
import json
import os
from pathlib import Path
from functools import wraps
from flask import Flask, render_template, jsonify, request, Response
from dotenv import load_dotenv

# Load .env file explicitly
load_dotenv(Path(__file__).parent.parent / ".env")

DB_PATH = Path(__file__).parent.parent / "database" / "jobs.db"
app = Flask(__name__)
app.secret_key = os.urandom(24) # Required for sessions

# Security: Limit uploads to 1MB to prevent Disk Exhaustion DoS
app.config['MAX_CONTENT_LENGTH'] = 1 * 1024 * 1024 

from flask import session, redirect, url_for

# Security: Session Authentication
def check_auth(username, password):
    expected_user = os.getenv("DASHBOARD_USER", "admin")
    expected_pass = os.getenv("DASHBOARD_PASS", "admin123")
    return username == expected_user and password == expected_pass

def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        # The email field acts as the username here
        if check_auth(email.split('@')[0] if '@' in email else email, password) or check_auth(email, password):
            session['logged_in'] = True
            return redirect(url_for('index'))
        else:
            error = "Invalid credentials. Try admin / admin123"
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))

def query_db(sql, args=(), one=False):
    if not DB_PATH.exists():
        return [] if not one else None
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.execute(sql, args)
    rv = cur.fetchall()
    conn.close()
    result = [dict(r) for r in rv]
    return (result[0] if result else None) if one else result

@app.route("/")
@requires_auth
def index():
    return render_template("index.html")

@app.route("/api/applications")
@requires_auth
def get_applications():
    status = request.args.get("status")
    try:
        limit = min(int(request.args.get("limit", 100)), 500)
    except ValueError:
        limit = 100
        
    if status:
        rows = query_db("SELECT * FROM applications WHERE status=? ORDER BY applied_at DESC LIMIT ?", (status, limit))
    else:
        rows = query_db("SELECT * FROM applications ORDER BY applied_at DESC LIMIT ?", (limit,))
    return jsonify(rows)

@app.route("/api/logs")
@requires_auth
def get_logs():
    log_file = Path(__file__).parent.parent / "logs" / "applications.log"
    if not log_file.exists():
        return jsonify({"logs": "Log file not found."})
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return jsonify({"logs": "".join(lines[-100:])})
    except Exception as e:
        return jsonify({"logs": f"Error reading logs: {str(e)}"})

@app.route("/api/stats")
@requires_auth
def get_stats():
    if not DB_PATH.exists():
        return jsonify({"total": 0, "today": 0, "this_week": 0, "by_status": {}, "by_platform": {}})

    total = query_db("SELECT COUNT(*) as c FROM applications", one=True)["c"]
    today = query_db("SELECT COUNT(*) as c FROM applications WHERE DATE(applied_at)=DATE('now')", one=True)["c"]
    week = query_db("SELECT COUNT(*) as c FROM applications WHERE applied_at >= datetime('now','-7 days')", one=True)["c"]
    by_status = {r["status"]: r["c"] for r in query_db("SELECT status, COUNT(*) as c FROM applications GROUP BY status")}
    by_platform = {r["platform"]: r["c"] for r in query_db("SELECT platform, COUNT(*) as c FROM applications GROUP BY platform")}

    # Security Upgrade 4: Observability (Job Success Rate)
    applied_count = by_status.get("applied", 0) + by_status.get("interview", 0) + by_status.get("offer", 0) + by_status.get("rejected", 0)
    success_rate = round((applied_count / total * 100), 1) if total > 0 else 0

    return jsonify({
        "total": total, 
        "today": today, 
        "this_week": week, 
        "by_status": by_status, 
        "by_platform": by_platform,
        "success_rate_percent": success_rate
    })

@app.route("/api/update_status", methods=["POST"])
@requires_auth
def update_status():
    # Security: Require specific header to mitigate CSRF
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        return jsonify({"ok": False, "error": "Missing CSRF Header"}), 403

    data = request.json
    conn = sqlite3.connect(DB_PATH)
    # Security: Parameterized query prevents SQL injection
    conn.execute("UPDATE applications SET status=?, notes=?, updated_at=datetime('now') WHERE id=?",
                 (data["status"], data.get("notes", ""), data["id"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/upload_config", methods=["POST"])
@requires_auth
def upload_config():
    # Security: Require CSRF header
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        return jsonify({"ok": False, "error": "Missing CSRF Header"}), 403

    def secure_save(file_obj, target_path):
        if file_obj.filename == '':
            return False
        content = file_obj.read()
        try:
            # Security: Validate it is strictly parsable JSON before writing to disk
            json.loads(content.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError(f"Uploaded file '{file_obj.filename}' is not valid JSON")
            
        with open(target_path, "wb") as f:
            f.write(content)
        return True

    try:
        if 'resume' in request.files:
            secure_save(request.files['resume'], Path(__file__).parent.parent / "resume" / "master_resume.json")
        if 'settings' in request.files:
            secure_save(request.files['settings'], Path(__file__).parent.parent / "config" / "settings.json")
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
            
    return jsonify({"ok": True, "message": "Configuration updated safely!"})


if __name__ == "__main__":
    print("Secured Dashboard running at http://localhost:5000")
    app.run(debug=True, port=5000)