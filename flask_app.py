# flask_app.py
"""Flask backend for Mental Health Companion (Simple Deploy).
- Demo login at /demo-login for local testing without OAuth.
- Serves frontend build from ./frontend/build when present.
"""
import os, sqlite3, random
from datetime import datetime
from flask import Flask, request, jsonify, session, redirect, send_from_directory
from flask_cors import CORS
from flask_session import Session

app = Flask(__name__, static_folder='frontend/build', static_url_path='/')
app.secret_key = os.getenv('SECRET_KEY', 'dev-secret-change-this')
app.config['SESSION_TYPE'] = 'filesystem'
Session(app)
CORS(app, supports_credentials=True)

DB = os.getenv('DB_PATH', 'chat_history.db')

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        oauth_sub TEXT UNIQUE,
        email TEXT,
        name TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        role TEXT NOT NULL,
        text TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")
    conn.commit(); conn.close()

def save_user(sub, email, name):
    conn = sqlite3.connect(DB); c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (oauth_sub, email, name) VALUES (?, ?, ?)", (sub, email, name))
    conn.commit()
    c.execute("SELECT id FROM users WHERE oauth_sub=?", (sub,))
    uid = c.fetchone()[0]
    conn.close()
    return uid

def save_message_for_user(user_id, role, text, timestamp=None):
    if timestamp is None:
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = sqlite3.connect(DB); c = conn.cursor()
    c.execute("INSERT INTO messages (user_id, role, text, timestamp) VALUES (?, ?, ?, ?)", (user_id, role, text, timestamp))
    conn.commit(); conn.close()

def get_messages_for_user(user_id):
    conn = sqlite3.connect(DB); c = conn.cursor()
    c.execute("SELECT role, text, timestamp FROM messages WHERE user_id=? ORDER BY timestamp ASC", (user_id,))
    rows = c.fetchall(); conn.close()
    return [{'role': r[0], 'text': r[1], 'timestamp': r[2]} for r in rows]

def detect_sentiment(text):
    lower = (text or '').lower()
    negative_words = ['sad','depressed','anxious','angry','stressed','lonely','tired','hopeless','suicide']
    positive_words = ['happy','good','great','better','ok','okay','excited','motivated','content']
    neg = sum(1 for w in negative_words if w in lower)
    pos = sum(1 for w in positive_words if w in lower)
    if neg>pos: return 'NEGATIVE', 0.7
    if pos>neg: return 'POSITIVE', 0.7
    return 'NEUTRAL', 0.5

def generate_response(user_text, sentiment_label):
    templates = {
        'NEGATIVE': [
            "I’m sorry you’re having a hard time. Would you like a short breathing exercise?",
            "That sounds heavy — I’m here to listen. Shall I share a grounding tip?"
        ],
        'POSITIVE': ["Great to hear — want a motivational quote?"],
        'NEUTRAL': ["Thanks for sharing. Would you like a relaxation tip or to talk more?"]
    }
    reply = random.choice(templates.get(sentiment_label, templates['NEUTRAL']))
    if sentiment_label == 'NEGATIVE':
        reply += ' Type "breath" to get a guided breathing exercise.'
    return reply

@app.route('/healthz')
def healthz():
    return jsonify({'ok': True})

@app.route('/demo-login')
def demo_login():
    sub = 'demo-user'
    email = 'demo@example.com'
    name = 'Demo User'
    uid = save_user(sub, email, name)
    session['user'] = {'id': uid, 'sub': sub, 'email': email, 'name': name}
    return redirect('/')

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect('/')

@app.route('/api/me')
def api_me():
    if 'user' not in session:
        return jsonify({'ok': False}), 401
    u = session['user']
    return jsonify({'id': u['id'], 'email': u.get('email'), 'name': u.get('name')})

@app.route('/api/messages', methods=['GET'])
def api_messages_get():
    if 'user' not in session:
        return jsonify({'ok': False}), 401
    uid = session['user']['id']
    messages = get_messages_for_user(uid)
    return jsonify({'messages': messages})

@app.route('/api/messages', methods=['POST'])
def api_messages_post():
    if 'user' not in session:
        return jsonify({'ok': False}), 401
    data = request.get_json() or {}
    text = data.get('text','').strip()
    if not text:
        return jsonify({'ok': False, 'error': 'empty'}), 400
    uid = session['user']['id']
    save_message_for_user(uid, 'user', text)
    sentiment, _ = detect_sentiment(text)
    reply = generate_response(text, sentiment)
    save_message_for_user(uid, 'bot', reply)
    return jsonify({'ok': True, 'reply': reply})

@app.route('/<path:path>')
def static_proxy(path):
    if os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/')
def root_index():
    if os.path.exists(os.path.join(app.static_folder, 'index.html')):
        return send_from_directory(app.static_folder, 'index.html')
    return jsonify({'ok': True, 'message': 'Mental Companion backend. Use /demo-login to try locally.'})

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=int(os.getenv('PORT', 8502)))
