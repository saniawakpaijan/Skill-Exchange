from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_session import Session
from flask_socketio import SocketIO, emit
import bcrypt
from db import get_db_connection

app = Flask(__name__)
app.config['SECRET_KEY'] = 'super-secret-key-12345'
app.config['SESSION_TYPE'] = 'filesystem'
Session(app)
socketio = SocketIO(app)

def get_user_by_id(user_id):
    conn = get_db_connection()
    if not conn: return None
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, name, email, bio FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    return user



@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        
        hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
        
        conn = get_db_connection()
        if not conn:
            flash('Database connection failed', 'danger')
            return redirect(url_for('register'))
            
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO users (name, email, password) VALUES (%s, %s, %s)", 
                           (name, email, hashed.decode('utf-8')))
            conn.commit()
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            flash('Email already exists or error occurred.', 'danger')
        finally:
            cursor.close()
            conn.close()
            
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        
        conn = get_db_connection()
        if not conn:
            flash('Database connection failed', 'danger')
            return redirect(url_for('login'))
            
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if user and bcrypt.checkpw(password.encode('utf-8'), user['password'].encode('utf-8')):
            session['user_id'] = user['id']
            session['name'] = user['name']
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password.', 'danger')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get user skills
    cursor.execute("""
        SELECT s.skill_name, us.skill_type, us.id as us_id
        FROM user_skills us
        JOIN skills s ON us.skill_id = s.id
        WHERE us.user_id = %s
    """, (user_id,))
    user_skills = cursor.fetchall()
    
    offers = [s for s in user_skills if s['skill_type'] == 'offer']
    wants = [s for s in user_skills if s['skill_type'] == 'want']

    # Basic Matching - Find users who offer what I want AND want what I offer
    cursor.execute("""
        SELECT DISTINCT u.id, u.name, s.skill_name 
        FROM users u
        JOIN user_skills us_offer ON u.id = us_offer.user_id AND us_offer.skill_type = 'offer'
        JOIN skills s ON us_offer.skill_id = s.id
        JOIN user_skills us_want ON s.id = us_want.skill_id AND us_want.skill_type = 'want' AND us_want.user_id = %s
        WHERE u.id != %s
    """, (user_id, user_id))
    matches = cursor.fetchall()

    # Match Requests (Pending received)
    cursor.execute("""
        SELECT m.id, u.name as sender_name, m.sender_id
        FROM matches m
        JOIN users u ON m.sender_id = u.id
        WHERE m.receiver_id = %s AND m.status = 'pending'
    """, (user_id,))
    pending_requests = cursor.fetchall()

    # Accepted matches (for chat)
    cursor.execute("""
        SELECT m.id, 
               IF(m.sender_id=%s, u2.name, u1.name) as matched_user_name,
               IF(m.sender_id=%s, u2.id, u1.id) as matched_user_id
        FROM matches m
        JOIN users u1 ON m.sender_id = u1.id
        JOIN users u2 ON m.receiver_id = u2.id
        WHERE (m.sender_id = %s OR m.receiver_id = %s) AND m.status = 'accepted'
    """, (user_id, user_id, user_id, user_id))
    accepted_matches = cursor.fetchall()

    cursor.close()
    conn.close()
    
    return render_template('dashboard.html', offers=offers, wants=wants, matches=matches, 
                           pending_requests=pending_requests, accepted_matches=accepted_matches)

@app.route('/add_skill', methods=['POST'])
def add_skill():
    if 'user_id' not in session: return redirect(url_for('login'))
    
    skill_name = request.form['skill_name'].strip().lower()
    skill_type = request.form['skill_type']
    
    if not skill_name:
        flash('Skill name cannot be empty', 'danger')
        return redirect(url_for('dashboard'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Check if skill exists, else create
    cursor.execute("SELECT id FROM skills WHERE skill_name = %s", (skill_name,))
    skill = cursor.fetchone()
    
    if not skill:
        cursor.execute("INSERT INTO skills (skill_name) VALUES (%s)", (skill_name,))
        conn.commit()
        skill_id = cursor.lastrowid
    else:
        skill_id = skill['id']
        
    try:
        cursor.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (%s, %s, %s)",
                       (session['user_id'], skill_id, skill_type))
        conn.commit()
        flash('Skill added!', 'success')
    except Exception as e:
        flash('Skill already exists in your profile', 'danger')
    finally:
        cursor.close()
        conn.close()
        
    return redirect(url_for('dashboard'))

@app.route('/remove_skill/<int:us_id>', methods=['POST'])
def remove_skill(us_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_skills WHERE id = %s AND user_id = %s", (us_id, session['user_id']))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/users')
def users():
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, name, bio FROM users WHERE id != %s", (session['user_id'],))
    all_users = cursor.fetchall()

    # Load skills for each user
    for u in all_users:
        cursor.execute("SELECT s.skill_name FROM user_skills us JOIN skills s ON us.skill_id = s.id WHERE us.user_id = %s AND us.skill_type = 'offer'", (u['id'],))
        u['offers'] = [row['skill_name'] for row in cursor.fetchall()]
        
        cursor.execute("SELECT s.skill_name FROM user_skills us JOIN skills s ON us.skill_id = s.id WHERE us.user_id = %s AND us.skill_type = 'want'", (u['id'],))
        u['wants'] = [row['skill_name'] for row in cursor.fetchall()]

    cursor.close()
    conn.close()
    return render_template('users.html', users=all_users)

@app.route('/request_match/<int:receiver_id>', methods=['POST'])
def request_match(receiver_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check if already requested or matched
        cursor.execute("SELECT id FROM matches WHERE ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s))", 
            (session['user_id'], receiver_id, receiver_id, session['user_id']))
        if cursor.fetchone():
            flash("Match request already exists or you are already matched.", "warning")
        else:
            cursor.execute("INSERT INTO matches (sender_id, receiver_id) VALUES (%s, %s)", (session['user_id'], receiver_id))
            conn.commit()
            flash('Match request sent!', 'success')
    except Exception as e:
        flash('Error sending request.', 'danger')
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for('users'))

@app.route('/accept_match/<int:match_id>', methods=['POST'])
def accept_match(match_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE matches SET status = 'accepted' WHERE id = %s AND receiver_id = %s", (match_id, session['user_id']))
    conn.commit()
    cursor.close()
    conn.close()
    flash('Match accepted!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/chat/<int:match_id>')
def chat(match_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    # verify match
    cursor.execute("SELECT * FROM matches WHERE id = %s AND (sender_id = %s OR receiver_id = %s) AND status = 'accepted'", 
                   (match_id, session['user_id'], session['user_id']))
    match = cursor.fetchone()
    
    if not match:
        cursor.close()
        conn.close()
        flash("Invalid match or not accepted yet.", "danger")
        return redirect(url_for('dashboard'))
        
    other_user_id = match['sender_id'] if match['receiver_id'] == session['user_id'] else match['receiver_id']
    
    # Load past messages
    cursor.execute("""
        SELECT * FROM messages 
        WHERE (sender_id = %s AND receiver_id = %s) OR (sender_id = %s AND receiver_id = %s)
        ORDER BY timestamp ASC
    """, (session['user_id'], other_user_id, other_user_id, session['user_id']))
    messages = cursor.fetchall()
    
    # Get other user's name
    cursor.execute("SELECT name FROM users WHERE id = %s", (other_user_id,))
    other_user = cursor.fetchone()
    
    cursor.close()
    conn.close()
    
    return render_template('chat.html', match_id=match_id, other_user=other_user, messages=messages, current_user_id=session['user_id'], other_user_id=other_user_id)

@socketio.on('send_message')
def handle_send_message(data):
    sender_id = session.get('user_id')
    if not sender_id: return
    
    receiver_id = data['receiver_id']
    message = data['message']
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO messages (sender_id, receiver_id, message) VALUES (%s, %s, %s)",
                       (sender_id, receiver_id, message))
        conn.commit()
        cursor.close()
        conn.close()
        
    emit('receive_message', {
        'sender_id': sender_id,
        'message': message
    }, broadcast=True)

if __name__ == '__main__':
    socketio.run(app, debug=True)
