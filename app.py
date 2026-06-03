from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import os
import re


app = Flask(__name__)
app.secret_key = 'vihrik_secret_key_123'


UPLOAD_FOLDER = 'static/uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


def format_text(text):
    text = re.sub(r'\*(.*?)\*', r'<i>\1</i>', text)
    text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', text)
    return text


def get_medal(followers_count):
    if followers_count >= 50000: return "🔻 Рубиновая медаль"
    if followers_count >= 10000: return "💿 Платиновая медаль"
    if followers_count >= 1000:  return "💎 Алмазная медаль"
    if followers_count >= 500:   return "🥇 Золотая медаль"
    if followers_count >= 100:   return "🥈 Серебряная медаль"
    if followers_count >= 50:    return "🥉 Бронзовая медаль"
    return "Медалей нет"


def init_db():
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            bio TEXT DEFAULT 'Всем привет! Я на платформе Вихрика.',
            avatar TEXT DEFAULT 'default_avatar.png'
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            image_path TEXT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            UNIQUE(post_id, username)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS follows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            follower TEXT NOT NULL,
            following TEXT NOT NULL,
            UNIQUE(follower, following)
        )
    ''')
    conn.commit()
    conn.close()
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)


init_db()


def get_user_avatar(username):
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT avatar FROM users WHERE username = ?', (username,))
    res = cursor.fetchone()
    conn.close()
    return res[0] if res and res[0] else 'default_avatar.png'


def get_posts_with_stars(query, params=()):
    conn = sqlite3.connect('users.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(query, params)
    raw_posts = cursor.fetchall()
    
    posts = []
    for p in raw_posts:
        cursor.execute('SELECT COUNT(*) FROM stars WHERE post_id = ?', (p['id'],))
        stars_count = cursor.fetchone()[0]
        
        user_starred = False
        if 'username' in session:
            cursor.execute('SELECT 1 FROM stars WHERE post_id = ? AND username = ?', (p['id'], session['username']))
            user_starred = cursor.fetchone() is not None
            
        posts.append({
            'id': p['id'],
            'author': p['author'],
            'avatar': get_user_avatar(p['author']),
            'title': p['title'],
            'content': p['content'],
            'image_path': p['image_path'],
            'stars_count': stars_count,
            'user_starred': user_starred
        })
    conn.close()
    return posts

@app.route('/')
def home():
    if 'username' not in session:
        return render_template('index.html')
    return redirect(url_for('feed_tab'))


@app.route('/feed')
def feed_tab():
    if 'username' not in session: return redirect(url_for('auth_page'))
    posts = get_posts_with_stars('SELECT * FROM posts ORDER BY id DESC LIMIT 19')
    return render_template('feed_layout.html', tab='feed', username=session['username'], posts=posts)


@app.route('/create')
def create_tab():
    if 'username' not in session: return redirect(url_for('auth_page'))
    return render_template('feed_layout.html', tab='create', username=session['username'])


@app.route('/profile')
def profile_tab():
    if 'username' not in session: return redirect(url_for('auth_page'))
    username = session['username']
    
    conn = sqlite3.connect('users.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
    user_data = cursor.fetchone()
    
    if not user_data:
        conn.close()
        session.pop('username', None)
        return redirect(url_for('auth_page'))
        
    cursor.execute('SELECT COUNT(*) FROM follows WHERE following = ?', (username,))
    followers_count = cursor.fetchone()
    cursor.execute('SELECT COUNT(*) FROM follows WHERE follower = ?', (username,))
    following_count = cursor.fetchone()
    conn.close()
    
    medal = get_medal(followers_count[0])
    user_posts = get_posts_with_stars('SELECT * FROM posts WHERE author = ? ORDER BY id DESC', (username,))
    
    return render_template('feed_layout.html', tab='profile', username=username, 
                           user_data=user_data, posts=user_posts, 
                           followers=followers_count[0], following=following_count[0], medal=medal)


@app.route('/user/<target_username>')
def user_profile(target_username):
    if 'username' not in session: return redirect(url_for('auth_page'))
    if target_username == session['username']: return redirect(url_for('profile_tab'))
    
    conn = sqlite3.connect('users.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ?', (target_username,))
    user_data = cursor.fetchone()
    if not user_data:
        conn.close()
        return "Пользователь не найден", 404
        
    cursor.execute('SELECT COUNT(*) FROM follows WHERE following = ?', (target_username,))
    followers_count = cursor.fetchone()
    cursor.execute('SELECT 1 FROM follows WHERE follower = ? AND following = ?', (session['username'], target_username))
    is_following = cursor.fetchone() is not None
    conn.close()
    
    medal = get_medal(followers_count[0])
    target_posts = get_posts_with_stars('SELECT * FROM posts WHERE author = ? ORDER BY id DESC', (target_username,))
    
    return render_template('feed_layout.html', tab='view_profile', username=session['username'],
                           target_username=target_username, user_data=user_data, posts=target_posts,
                           followers=followers_count[0], is_following=is_following, medal=medal)


@app.route('/star/<int:post_id>', methods=['POST'])
def toggle_star(post_id):
    if 'username' not in session: return jsonify({'error': 'Unauthorized'}), 401
    username = session['username']
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM stars WHERE post_id = ? AND username = ?', (post_id, username))
    exists = cursor.fetchone()
    if exists:
        cursor.execute('DELETE FROM stars WHERE post_id = ? AND username = ?', (post_id, username))
        action = 'unstarred'
    else:
        cursor.execute('INSERT INTO stars (post_id, username) VALUES (?, ?)', (post_id, username))
        action = 'starred'
    conn.commit()
    cursor.execute('SELECT COUNT(*) FROM stars WHERE post_id = ?', (post_id,))
    count_res = cursor.fetchone()
    conn.close()
    
    count = count_res[0] if count_res else 0
    return jsonify({'action': action, 'count': count})


@app.route('/follow/<target_username>', methods=['POST'])
def toggle_follow(target_username):
    if 'username' not in session: return redirect(url_for('home'))
    follower = session['username']
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM follows WHERE follower = ? AND following = ?', (follower, target_username))
    exists = cursor.fetchone()
    if exists:
        cursor.execute('DELETE FROM follows WHERE follower = ? AND following = ?', (follower, target_username))
    else:
        cursor.execute('INSERT INTO follows (follower, following) VALUES (?, ?)', (follower, target_username))
    conn.commit()
    conn.close()
    return redirect(url_for('user_profile', target_username=target_username))


@app.route('/create_post', methods=['POST'])
def create_post():
    if 'username' not in session: return redirect(url_for('home'))
    title = request.form['title']
    content = request.form['content']
    formatted_content = format_text(content)
    photo = request.files.get('photo')
    filename = None
    if photo and photo.filename != '':
        filename = photo.filename
        photo.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO posts (author, title, content, image_path) VALUES (?, ?, ?, ?)', 
                   (session['username'], title, formatted_content, filename))
    conn.commit()
    conn.close()
    return redirect(url_for('feed_tab'))


@app.route('/update_profile', methods=['POST'])
def update_profile():
    if 'username' not in session: return redirect(url_for('home'))
    username = session['username']
    bio = request.form['bio']
    avatar = request.files.get('avatar')
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    if avatar and avatar.filename != '':
        avatar_name = f"avatar_{username}_{avatar.filename}"
        avatar.save(os.path.join(app.config['UPLOAD_FOLDER'], avatar_name))
        cursor.execute('UPDATE users SET bio = ?, avatar = ? WHERE username = ?', (bio, avatar_name, username))
    else:
        cursor.execute('UPDATE users SET bio = ? WHERE username = ?', (bio, username))
    conn.commit()
    conn.close()
    return redirect(url_for('profile_tab'))


@app.route('/auth')
def auth_page(): return render_template('auth.html', error=None)


@app.route('/register', methods=['POST'])
def register():
    username = request.form['username'].strip()
    password = request.form['password']
    try:
        conn = sqlite3.connect('users.db')
        cursor = conn.cursor()
        cursor.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
        conn.commit()
        conn.close()
        session['username'] = username
        return redirect(url_for('home'))
    except sqlite3.IntegrityError:
        return render_template('auth.html', error="Этот ник уже занят!")


@app.route('/login', methods=['POST'])
def login():
    username = request.form['username'].strip()
    password = request.form['password']
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ? AND password = ?', (username, password))
    user = cursor.fetchone()
    conn.close()
    if user:
        session['username'] = username
        return redirect(url_for('home'))
    else:
        return render_template('auth.html', error="Неверный ник или пароль!")


@app.route('/logout')
def logout():
    session.pop('username', None)
    return redirect(url_for('home'))


if __name__ == '__main__':
    app.run(debug=True)

