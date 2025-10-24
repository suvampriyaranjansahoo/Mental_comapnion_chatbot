# flask_app.py
"""Flask backend for Mental Health Companion (Simple Deploy).
- Demo login at /demo-login for local testing without OAuth.
- Serves frontend build from ./frontend/build when present.
- Provides heuristic emotion detection, supportive replies, and simple stats.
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

# Ensure DB exists on import (important when running under gunicorn)
try:
    init_db()
except Exception:
    # Best-effort initialization; will retry on first request if needed
    pass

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

EMOTION_KEYWORDS = {
    'Joyful': ['happy', 'good', 'great', 'better', 'excited', 'joy', 'proud', 'grateful', 'motivated', 'content', 'okay', 'ok'],
    'Sad': ['sad', 'down', 'depressed', 'unhappy', 'cry', 'lonely', 'tired', 'hopeless', 'heartbroken', 'blue'],
    'Anxious': ['anxious', 'anxiety', 'worried', 'nervous', 'stress', 'stressed', 'overwhelmed', 'panic', 'afraid', 'scared'],
    'Angry': ['angry', 'mad', 'furious', 'frustrated', 'annoyed', 'irritated', 'rage', 'upset', 'pissed'],
    'Confused': ['confused', 'lost', 'unsure', 'uncertain', "don't know", 'unclear', 'stuck'],
}

EMOTION_PRECEDENCE = ['Anxious', 'Sad', 'Angry', 'Confused', 'Joyful']

EMOTION_TO_VALUE = {
    'Joyful': 4.0,
    'Neutral': 2.0,
    'Sad': 1.0,
    'Anxious': 1.5,
    'Angry': 1.2,
    'Confused': 1.8,
}

def detect_emotion(text):
    """Heuristically detect an emotion label and a confidence score."""
    lower = (text or '').lower()
    best_label = 'Neutral'
    best_score = 0
    for label in EMOTION_KEYWORDS:
        keywords = EMOTION_KEYWORDS[label]
        score = sum(1 for w in keywords if w in lower)
        if score > best_score:
            best_label, best_score = label, score
        elif score == best_score and score > 0:
            if EMOTION_PRECEDENCE.index(label) < EMOTION_PRECEDENCE.index(best_label):
                best_label = label
    if best_score == 0:
        return 'Neutral', 0.5
    conf = min(0.9, 0.6 + 0.1 * best_score)
    return best_label, conf

def follow_up_for_emotion(emotion_label):
    suggestions = {
        'Joyful': [
            "What's the best part of this?",
            "Who would you love to share this with?",
            "How can you keep this momentum going?",
        ],
        'Sad': [
            "Want to talk about what's weighing on you?",
            "How long have you been feeling this way?",
            "Would a gentle self-care idea help?",
        ],
        'Anxious': [
            "What's the main thing worrying you? 🌸",
            "Have you tried any calming techniques?",
            "Would a breathing exercise help?",
        ],
        'Angry': [
            "What triggered this feeling for you?",
            "How could you channel this energy productively?",
            "Want a quick grounding technique?",
        ],
        'Confused': [
            "What's unclear right now?",
            "Want to explore options together?",
            "What would make the next step easier?",
        ],
        'Neutral': [
            "Would you like a relaxation tip?",
            "Want to talk more about it?",
            "Should I share a quick wellness idea?",
        ],
    }
    return suggestions.get(emotion_label, suggestions['Neutral'])[:3]

def motivational_quote_for_emotion(emotion_label):
    quotes = {
        'Joyful': [
            "Let your joy be your compass today.",
            "Happiness grows when you share it.",
        ],
        'Sad': [
            "No storm, not even the one in your life, can last forever.",
            "It's okay to feel. Healing takes time and you are doing your best.",
        ],
        'Anxious': [
            "Breathe in calm, breathe out tension.",
            "You have handled 100% of your hardest days.",
        ],
        'Angry': [
            "Pause. Feel. Choose your next step with care.",
            "You are bigger than this moment.",
        ],
        'Confused': [
            "Clarity comes from action, not thought alone.",
            "Small steps illuminate the path.",
        ],
        'Neutral': [
            "One gentle step forward is still progress.",
            "You don't have to do it all today.",
        ],
    }
    options = quotes.get(emotion_label, quotes['Neutral'])
    return random.choice(options)

def generate_response(user_text, emotion_label):
    empathetic_openers = {
        'Joyful': "That's wonderful to hear!",
        'Sad': "I'm really sorry you're going through this.",
        'Anxious': "That sounds tense — I'm here with you.",
        'Angry': "I can feel how frustrating that is.",
        'Confused': "It's okay to feel unsure — we can sort it out together.",
        'Neutral': "Thanks for sharing.",
    }
    additions = {
        'Joyful': "Would you like to anchor this feeling with a small gratitude note?",
        'Sad': "Would you like a gentle grounding tip or a listening ear?",
        'Anxious': "Want a 60-second breathing exercise together?",
        'Angry': "Would it help to pause and notice what's in your control?",
        'Confused': "We can break it down into small steps.",
        'Neutral': "Would you prefer a relaxation tip or to talk more?",
    }
    opener = empathetic_openers.get(emotion_label, empathetic_openers['Neutral'])
    tail = additions.get(emotion_label, additions['Neutral'])
    return f"{opener} {tail}"

def get_conversation_depth(uid: int) -> int:
    messages = get_messages_for_user(uid)
    # Depth equals number of user turns
    return sum(1 for m in messages if m['role'] == 'user')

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
    emotion, _ = detect_emotion(text)
    reply = generate_response(text, emotion)
    save_message_for_user(uid, 'bot', reply)
    suggestions = follow_up_for_emotion(emotion)
    quote = motivational_quote_for_emotion(emotion)
    depth = get_conversation_depth(uid)
    return jsonify({
        'ok': True,
        'reply': reply,
        'emotion': emotion,
        'suggestions': suggestions,
        'quote': quote,
        'depth': depth,
    })

@app.route('/<path:path>')
def static_proxy(path):
    if os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/api/mood-history', methods=['GET'])
def api_mood_history():
    if 'user' not in session:
        return jsonify({'ok': False}), 401
    uid = session['user']['id']
    conn = sqlite3.connect(DB); c = conn.cursor()
    c.execute("SELECT text, timestamp FROM messages WHERE user_id=? AND role='user' ORDER BY timestamp ASC", (uid,))
    rows = c.fetchall(); conn.close()
    history = []
    for text, ts in rows:
        label, _ = detect_emotion(text)
        history.append({'timestamp': ts, 'emotion': label, 'value': EMOTION_TO_VALUE.get(label, 2.0)})
    return jsonify({'ok': True, 'history': history})

@app.route('/api/stats', methods=['GET'])
def api_stats():
    if 'user' not in session:
        return jsonify({'ok': False}), 401
    uid = session['user']['id']
    messages = get_messages_for_user(uid)
    user_msgs = [m for m in messages if m['role'] == 'user']
    emotions = {}
    last_emotion = 'Neutral'
    for m in user_msgs:
        label, _ = detect_emotion(m['text'])
        last_emotion = label
        emotions[label] = emotions.get(label, 0) + 1
    return jsonify({
        'ok': True,
        'message_count': len(messages),
        'user_message_count': len(user_msgs),
        'conversation_depth': len(user_msgs),
        'emotion_counts': emotions,
        'distinct_emotions': len(emotions),
        'last_emotion': last_emotion,
    })

@app.route('/')
def root_index():
    if os.path.exists(os.path.join(app.static_folder, 'index.html')):
        return send_from_directory(app.static_folder, 'index.html')
    return jsonify({'ok': True, 'message': 'Mental Companion backend. Use /demo-login to try locally.'})

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=int(os.getenv('PORT', 8502)))
