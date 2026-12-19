from pathlib import Path
import os, sqlite3, uuid
from functools import wraps
from flask import Flask, jsonify, request, session, render_template, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get('SWAPCIRCLE_DB_PATH', str(BASE / 'swapcircle.db'))).expanduser()
UPLOAD_DIR = BASE / 'static' / 'uploads'
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
CATEGORIES = {'Electronics', 'Books', 'Home & Living', 'Fashion', 'Sports'}
CONDITIONS = {'Like new', 'Good', 'Fair'}
app = Flask(__name__)
app.secret_key = os.environ.get('SWAPCIRCLE_SECRET', 'change-this-development-secret-before-deployment')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SWAPCIRCLE_HTTPS', '0') == '1'
app.config['PERMANENT_SESSION_LIFETIME'] = 60 * 60 * 24 * 7


def db():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('PRAGMA busy_timeout = 20000')
    return con


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute('PRAGMA journal_mode = WAL')
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 2 AND 100),
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL,
            name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 2 AND 100),
            description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL,
            condition TEXT NOT NULL, image TEXT,
            status TEXT NOT NULL DEFAULT 'AVAILABLE'
                CHECK(status IN ('AVAILABLE','RESERVED','EXCHANGED','REMOVED')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(owner_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS wanted_items (
            wanted_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL UNIQUE, user_id INTEGER NOT NULL,
            desired_text TEXT NOT NULL CHECK(length(trim(desired_text)) BETWEEN 2 AND 160),
            FOREIGN KEY(item_id) REFERENCES items(item_id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
        CREATE INDEX IF NOT EXISTS idx_items_owner ON items(owner_id);
        CREATE TABLE IF NOT EXISTS exchanges (
            exchange_id INTEGER PRIMARY KEY AUTOINCREMENT, cycle_key TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'PENDING_ACCEPTANCE'
                CHECK(status IN ('PENDING_ACCEPTANCE','ACCEPTED','DECLINED','CANCELLED')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS exchange_participants (
            exchange_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            offered_item_id INTEGER NOT NULL, receives_item_id INTEGER NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            accepted INTEGER NOT NULL DEFAULT 0 CHECK(accepted IN (0,1)), accepted_at TEXT,
            rejected INTEGER NOT NULL DEFAULT 0 CHECK(rejected IN (0,1)), rejected_at TEXT,
            PRIMARY KEY(exchange_id,user_id), UNIQUE(exchange_id,offered_item_id),
            FOREIGN KEY(exchange_id) REFERENCES exchanges(exchange_id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(offered_item_id) REFERENCES items(item_id),
            FOREIGN KEY(receives_item_id) REFERENCES items(item_id)
        );
        CREATE INDEX IF NOT EXISTS idx_exchange_participants_user ON exchange_participants(user_id);
        CREATE TABLE IF NOT EXISTS item_reservations (
            reservation_id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER NOT NULL,
            exchange_id INTEGER NOT NULL, reserved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            released_at TEXT, FOREIGN KEY(item_id) REFERENCES items(item_id),
            FOREIGN KEY(exchange_id) REFERENCES exchanges(exchange_id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_active_item_reservation
            ON item_reservations(item_id) WHERE released_at IS NULL;
        CREATE TABLE IF NOT EXISTS notifications (
            notification_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            exchange_id INTEGER, kind TEXT NOT NULL, message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0 CHECK(is_read IN (0,1)),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY(exchange_id) REFERENCES exchanges(exchange_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id,is_read,created_at);
        CREATE TABLE IF NOT EXISTS messages (
            message_id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL, body TEXT NOT NULL CHECK(length(trim(body)) BETWEEN 1 AND 2000),
            is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(sender_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY(receiver_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_messages_pair ON messages(sender_id,receiver_id,created_at);
        CREATE TABLE IF NOT EXISTS reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT, exchange_id INTEGER NOT NULL,
            reviewer_id INTEGER NOT NULL, reviewee_id INTEGER NOT NULL,
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(exchange_id,reviewer_id,reviewee_id),
            FOREIGN KEY(exchange_id) REFERENCES exchanges(exchange_id) ON DELETE CASCADE,
            FOREIGN KEY(reviewer_id) REFERENCES users(user_id), FOREIGN KEY(reviewee_id) REFERENCES users(user_id)
        );
        CREATE TABLE IF NOT EXISTS account_tokens (
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, purpose TEXT NOT NULL,
            expires_at TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        """)
        # Backward-compatible migration from the matching-only project version.
        exchange_cols = {r['name'] for r in con.execute('PRAGMA table_info(exchanges)')}
        if 'completed_at' not in exchange_cols:
            con.execute('ALTER TABLE exchanges ADD COLUMN completed_at TEXT')
        participant_cols = {r['name'] for r in con.execute('PRAGMA table_info(exchange_participants)')}
        if 'rejected' not in participant_cols:
            con.execute('ALTER TABLE exchange_participants ADD COLUMN rejected INTEGER NOT NULL DEFAULT 0')
        if 'rejected_at' not in participant_cols:
            con.execute('ALTER TABLE exchange_participants ADD COLUMN rejected_at TEXT')
        con.execute("""INSERT INTO item_reservations(item_id,exchange_id)
            SELECT ep.offered_item_id,ep.exchange_id FROM exchange_participants ep
            JOIN exchanges e ON e.exchange_id=ep.exchange_id
            WHERE e.status IN ('PENDING_ACCEPTANCE','ACCEPTED') AND e.completed_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM item_reservations ir
                WHERE ir.item_id=ep.offered_item_id AND ir.released_at IS NULL)""")
        con.execute("""UPDATE items SET status='RESERVED'
            WHERE item_id IN (SELECT item_id FROM item_reservations WHERE released_at IS NULL)
              AND status='AVAILABLE'""")


def logged_in(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            return jsonify(error='Please sign in to continue.'), 401
        return fn(*args, **kwargs)
    return wrapper


def current_user(con=None):
    uid = session.get('user_id')
    if not uid:
        return None
    own = con is None
    con = con or db()
    row = con.execute('SELECT user_id,name,email,created_at FROM users WHERE user_id=?', (uid,)).fetchone()
    if own:
        con.close()
    return dict(row) if row else None


def item_payload(row):
    d = dict(row)
    d['wanted_text'] = d.pop('desired_text', '')
    d['owner_name'] = d.pop('owner_name', 'Member')
    return d


def save_photo(file):
    if not file or not file.filename:
        return None
    filename = secure_filename(file.filename)
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError('Please upload a JPG, PNG, WEBP or GIF image.')
    new_name = f'{uuid.uuid4().hex}.{ext}'
    file.save(UPLOAD_DIR / new_name)
    return f'/static/uploads/{new_name}'


def validate_item(data):
    name = (data.get('name') or '').strip()
    category = (data.get('category') or '').strip()
    condition = (data.get('condition') or '').strip()
    wanted = (data.get('wanted_text') or '').strip()
    description = (data.get('description') or '').strip()
    if not 2 <= len(name) <= 100:
        raise ValueError('Item name must contain 2–100 characters.')
    if category not in CATEGORIES:
        raise ValueError('Choose a valid item category.')
    if condition not in CONDITIONS:
        raise ValueError('Choose a valid item condition.')
    if not 2 <= len(wanted) <= 160:
        raise ValueError('Tell us what you would like in return (2–160 characters).')
    if len(description) > 2000:
        raise ValueError('Description must be 2,000 characters or fewer.')
    return name, category, condition, wanted, description


@app.get('/health')
def health():
    try:
        with db() as con:
            con.execute('SELECT 1').fetchone()
        return jsonify(status='ok', database='connected')
    except sqlite3.Error:
        app.logger.exception('Health check database failure')
        return jsonify(status='error', database='unavailable'), 503


@app.get('/')
def home():
    return render_template('index.html')


@app.get('/api/me')
def me():
    return jsonify(user=current_user())


@app.post('/api/register')
def register():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    if not 2 <= len(name) <= 100:
        return jsonify(error='Name must contain 2–100 characters.'), 400
    if len(email) > 150 or '@' not in email or '.' not in email.rsplit('@', 1)[-1]:
        return jsonify(error='Enter a valid email address.'), 400
    if len(password) < 8 or len(password) > 128:
        return jsonify(error='Password must contain 8–128 characters.'), 400
    try:
        with db() as con:
            cur = con.execute('INSERT INTO users(name,email,password_hash) VALUES(?,?,?)',
                              (name, email, generate_password_hash(password)))
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify(error='An account with this email already exists.'), 409
    session.clear(); session['user_id'] = uid
    return jsonify(user=current_user()), 201


@app.post('/api/login')
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    with db() as con:
        user = con.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
    if not user or not check_password_hash(user['password_hash'], password):
        return jsonify(error='Email or password is incorrect.'), 401
    session.clear(); session['user_id'] = user['user_id']
    return jsonify(user=current_user())


@app.post('/api/logout')
@logged_in
def logout():
    session.clear()
    return jsonify(message='Signed out.')


@app.get('/api/items')
def get_items():
    uid = session.get('user_id', -1)
    with db() as con:
        rows = con.execute('''SELECT i.*,u.name AS owner_name,COALESCE(w.desired_text,'') AS desired_text
            FROM items i JOIN users u ON u.user_id=i.owner_id
            LEFT JOIN wanted_items w ON w.item_id=i.item_id
            WHERE i.status != 'REMOVED' AND (i.status='AVAILABLE' OR i.owner_id=?)
            ORDER BY i.created_at DESC,i.item_id DESC''', (uid,)).fetchall()
    return jsonify(items=[item_payload(r) for r in rows])


@app.post('/api/items')
@logged_in
def create_item():
    try:
        name, category, condition, wanted, description = validate_item(request.form)
        photo = save_photo(request.files.get('photo'))
        with db() as con:
            cur = con.execute('''INSERT INTO items(owner_id,name,description,category,condition,image)
                VALUES(?,?,?,?,?,?)''', (session['user_id'], name, description, category, condition, photo))
            iid = cur.lastrowid
            con.execute('INSERT INTO wanted_items(item_id,user_id,desired_text) VALUES(?,?,?)',
                        (iid, session['user_id'], wanted))
        return jsonify(item_id=iid, message='Item created.'), 201
    except ValueError as e:
        return jsonify(error=str(e)), 400


@app.put('/api/items/<int:item_id>')
@logged_in
def update_item(item_id):
    try:
        name, category, condition, wanted, description = validate_item(request.form)
        with db() as con:
            row = con.execute('SELECT * FROM items WHERE item_id=? AND owner_id=?',
                              (item_id, session['user_id'])).fetchone()
            if not row:
                return jsonify(error='Listing not found.'), 404
            if row['status'] != 'AVAILABLE':
                return jsonify(error='Only available items can be edited.'), 409
            photo = save_photo(request.files.get('photo')) or row['image']
            con.execute('''UPDATE items SET name=?,description=?,category=?,condition=?,image=?,
                updated_at=CURRENT_TIMESTAMP WHERE item_id=?''',
                (name, description, category, condition, photo, item_id))
            con.execute('''INSERT INTO wanted_items(item_id,user_id,desired_text) VALUES(?,?,?)
                ON CONFLICT(item_id) DO UPDATE SET desired_text=excluded.desired_text''',
                (item_id, session['user_id'], wanted))
        return jsonify(message='Listing updated.')
    except ValueError as e:
        return jsonify(error=str(e)), 400


@app.delete('/api/items/<int:item_id>')
@logged_in
def delete_item(item_id):
    with db() as con:
        row = con.execute('SELECT status FROM items WHERE item_id=? AND owner_id=?',
                          (item_id, session['user_id'])).fetchone()
        if not row:
            return jsonify(error='Listing not found.'), 404
        if row['status'] != 'AVAILABLE':
            return jsonify(error='Reserved or exchanged items cannot be deleted.'), 409
        con.execute("UPDATE items SET status='REMOVED',updated_at=CURRENT_TIMESTAMP WHERE item_id=?", (item_id,))
    return jsonify(message='Listing deleted.')


@app.post('/api/items/<int:item_id>/availability')
@logged_in
def set_item_availability(item_id):
    data=request.get_json(silent=True) or {}
    available=bool(data.get('available'))
    with db() as con:
        row=con.execute('SELECT status FROM items WHERE item_id=? AND owner_id=?',(item_id,session['user_id'])).fetchone()
        if not row: return jsonify(error='Listing not found.'),404
        if row['status'] in ('RESERVED','EXCHANGED','REMOVED'):
            return jsonify(error='A reserved, exchanged or removed item cannot be manually made available.'),409
        con.execute("UPDATE items SET status=?,updated_at=CURRENT_TIMESTAMP WHERE item_id=?",('AVAILABLE' if available else 'REMOVED',item_id))
    return jsonify(message='Availability updated.',status='AVAILABLE' if available else 'UNAVAILABLE')

@app.get('/api/messages')
@logged_in
def get_messages():
    uid=session['user_id']; peer=request.args.get('with',type=int)
    if not peer: return jsonify(error='Select a conversation.'),400
    with db() as con:
        rows=con.execute('''SELECT m.message_id,m.sender_id,m.receiver_id,m.body,m.created_at,u.name AS sender_name
            FROM messages m JOIN users u ON u.user_id=m.sender_id
            WHERE (m.sender_id=? AND m.receiver_id=?) OR (m.sender_id=? AND m.receiver_id=?)
            ORDER BY m.message_id''',(uid,peer,peer,uid)).fetchall()
        con.execute('UPDATE messages SET is_read=1 WHERE sender_id=? AND receiver_id=?',(peer,uid))
    return jsonify(messages=[dict(x) for x in rows])

@app.post('/api/messages')
@logged_in
def send_message():
    data=request.get_json(silent=True) or {}; receiver=data.get('receiver_id'); body=(data.get('body') or '').strip()
    if not isinstance(receiver,int) or receiver==session['user_id'] or not 1<=len(body)<=2000:
        return jsonify(error='Choose another user and enter a message (1–2000 characters).'),400
    with db() as con:
        if not con.execute('SELECT 1 FROM users WHERE user_id=?',(receiver,)).fetchone(): return jsonify(error='User not found.'),404
        cur=con.execute('INSERT INTO messages(sender_id,receiver_id,body) VALUES(?,?,?)',(session['user_id'],receiver,body))
        con.execute('INSERT INTO notifications(user_id,kind,message) VALUES(?,?,?)',(receiver,'MESSAGE','You received a new message.'))
    return jsonify(message_id=cur.lastrowid,message='Message sent.'),201

@app.get('/api/users')
@logged_in
def list_users():
    with db() as con:
        rows=con.execute('SELECT user_id,name FROM users WHERE user_id<>? ORDER BY name',(session['user_id'],)).fetchall()
    return jsonify(users=[dict(x) for x in rows])

@app.post('/api/reviews')
@logged_in
def create_review():
    data=request.get_json(silent=True) or {}; exchange_id=data.get('exchange_id'); reviewee=data.get('reviewee_id'); rating=data.get('rating'); comment=(data.get('comment') or '').strip()
    if not isinstance(rating,int) or rating<1 or rating>5 or len(comment)>1000: return jsonify(error='Choose a 1–5 star rating and keep the review under 1,000 characters.'),400
    with db() as con:
        ex=con.execute('SELECT completed_at FROM exchanges WHERE exchange_id=?',(exchange_id,)).fetchone()
        involved=con.execute('SELECT 1 FROM exchange_participants WHERE exchange_id=? AND user_id=?',(exchange_id,session['user_id'])).fetchone()
        other=con.execute('SELECT 1 FROM exchange_participants WHERE exchange_id=? AND user_id=?',(exchange_id,reviewee)).fetchone()
        if not ex or not ex['completed_at'] or not involved or not other or reviewee==session['user_id']:
            return jsonify(error='Reviews are allowed only between participants of a completed exchange.'),403
        try: con.execute('INSERT INTO reviews(exchange_id,reviewer_id,reviewee_id,rating,comment) VALUES(?,?,?,?,?)',(exchange_id,session['user_id'],reviewee,rating,comment))
        except sqlite3.IntegrityError: return jsonify(error='You have already reviewed this participant for this exchange.'),409
    return jsonify(message='Review submitted.'),201

@app.get('/api/reviews/<int:user_id>')
def get_reviews(user_id):
    with db() as con:
        rows=con.execute('''SELECT r.rating,r.comment,r.created_at,u.name AS reviewer_name FROM reviews r JOIN users u ON u.user_id=r.reviewer_id WHERE r.reviewee_id=? ORDER BY r.review_id DESC''',(user_id,)).fetchall()
        avg=con.execute('SELECT AVG(rating) FROM reviews WHERE reviewee_id=?',(user_id,)).fetchone()[0]
    return jsonify(average_rating=round(avg,2) if avg else None,reviews=[dict(x) for x in rows])

@app.post('/api/account/request-token')
def request_account_token():
    data=request.get_json(silent=True) or {}; email=(data.get('email') or '').strip().lower(); purpose=data.get('purpose')
    if purpose not in ('verify','reset'): return jsonify(error='Invalid request.'),400
    import secrets, datetime
    with db() as con:
        user=con.execute('SELECT user_id FROM users WHERE email=?',(email,)).fetchone()
        if not user: return jsonify(message='If the account exists, instructions will be sent.')
        token=secrets.token_urlsafe(32); expires=(datetime.datetime.utcnow()+datetime.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
        con.execute('INSERT INTO account_tokens(token,user_id,purpose,expires_at) VALUES(?,?,?,?)',(token,user['user_id'],purpose,expires))
    # Demo mode: token is printed to the server console. Configure an email provider before public deployment.
    app.logger.warning('SwapCircle %s token for %s: %s',purpose,email,token)
    return jsonify(message='Request created. For this local demo, check the Flask terminal for the one-time token.')

@app.post('/api/account/complete-token')
def complete_account_token():
    data=request.get_json(silent=True) or {}; token=(data.get('token') or '').strip(); purpose=data.get('purpose')
    with db() as con:
        row=con.execute('SELECT * FROM account_tokens WHERE token=? AND purpose=? AND used=0 AND expires_at>CURRENT_TIMESTAMP',(token,purpose)).fetchone()
        if not row: return jsonify(error='Token is invalid or expired.'),400
        if purpose=='verify':
            # Verification state is represented by a successful one-time token redemption in this demo.
            pass
        elif purpose=='reset':
            password=data.get('password') or ''
            if len(password)<8 or len(password)>128: return jsonify(error='Password must contain 8–128 characters.'),400
            con.execute('UPDATE users SET password_hash=? WHERE user_id=?',(generate_password_hash(password),row['user_id']))
        else: return jsonify(error='Invalid token purpose.'),400
        con.execute('UPDATE account_tokens SET used=1 WHERE token=?',(token,))
    return jsonify(message='Account action completed.')


def normalise_item_name(value):
    # Case and punctuation insensitive exact item-title comparison.
    import re
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def find_three_way_cycles(rows):
    # Return all directed A-to-B-to-C-to-A cycles from AVAILABLE listings.
    by_owner = {}
    for row in rows:
        by_owner.setdefault(row['owner_id'], []).append(dict(row))
    owners = sorted(by_owner)
    cycles = []
    for a in owners:
        for b in owners:
            if b == a:
                continue
            for c in owners:
                if c == a or c == b:
                    continue
                # One canonical rotation only: A must be the smallest user ID.
                if a != min(a, b, c):
                    continue
                for ia in by_owner[a]:
                    want_a = normalise_item_name(ia['desired_text'])
                    if not want_a:
                        continue
                    for ib in by_owner[b]:
                        if want_a != normalise_item_name(ib['name']):
                            continue
                        want_b = normalise_item_name(ib['desired_text'])
                        if not want_b:
                            continue
                        for ic in by_owner[c]:
                            if want_b != normalise_item_name(ic['name']):
                                continue
                            if normalise_item_name(ic['desired_text']) != normalise_item_name(ia['name']):
                                continue
                            cycles.append((ia, ib, ic))
    return cycles


@app.post('/api/matches/scan')
@logged_in
def scan_matches():
    # Find and persist every currently feasible, non-overlapping three-user cycle.
    created = []
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        rows = con.execute('''SELECT i.item_id,i.owner_id,i.name,i.status,w.desired_text
            FROM items i JOIN wanted_items w ON w.item_id=i.item_id AND w.user_id=i.owner_id
            WHERE i.status='AVAILABLE' ORDER BY i.owner_id,i.item_id''').fetchall()
        cycles = find_three_way_cycles(rows)
        used_items = set()
        for ia, ib, ic in cycles:
            triple = (ia, ib, ic)
            item_ids = [x['item_id'] for x in triple]
            if any(i in used_items for i in item_ids):
                continue
            # Stable key makes rotations/repeated scans idempotent.
            # A fresh key permits the same three items to be proposed again after a prior cancellation.
            # BEGIN IMMEDIATE + RESERVED status + the active-reservation unique index prevent duplicates.
            cycle_key = '-'.join(str(x) for x in sorted(
                (member['owner_id'], member['item_id']) for member in triple)) + '-' + uuid.uuid4().hex
            if con.execute('SELECT 1 FROM exchanges WHERE cycle_key=?', (cycle_key,)).fetchone():
                continue
            cur = con.execute("INSERT INTO exchanges(cycle_key,status) VALUES(?,'PENDING_ACCEPTANCE')", (cycle_key,))
            exchange_id = cur.lastrowid
            for index, member in enumerate(triple):
                next_member = triple[(index + 1) % 3]
                con.execute('''INSERT INTO exchange_participants
                    (exchange_id,user_id,offered_item_id,receives_item_id,position)
                    VALUES(?,?,?,?,?)''',
                    (exchange_id, member['owner_id'], member['item_id'], next_member['item_id'], index))
            marks = ','.join('?' for _ in item_ids)
            updated = con.execute(f"UPDATE items SET status='RESERVED',updated_at=CURRENT_TIMESTAMP WHERE status='AVAILABLE' AND item_id IN ({marks})", item_ids)
            if updated.rowcount != 3:
                con.execute("UPDATE exchanges SET status='CANCELLED' WHERE exchange_id=?", (exchange_id,))
                con.execute("DELETE FROM exchange_participants WHERE exchange_id=?", (exchange_id,))
                continue
            for member in triple:
                con.execute('INSERT INTO item_reservations(item_id,exchange_id) VALUES(?,?)',
                            (member['item_id'], exchange_id))
                con.execute('INSERT INTO notifications(user_id,exchange_id,kind,message) VALUES(?,?,?,?)',
                    (member['owner_id'], exchange_id, 'EXCHANGE_PENDING',
                     f'You have a new three-way exchange proposal #{exchange_id}. Please accept or reject it.'))
            used_items.update(item_ids)
            created.append(exchange_id)
    return jsonify(created_exchange_ids=created, created_count=len(created),
                   message=(f'{len(created)} new three-way match(es) found.' if created else 'No new valid three-way matches found.'))


@app.get('/api/matches')
@logged_in
def get_matches():
    uid = session['user_id']
    with db() as con:
        exchanges = con.execute("""SELECT DISTINCT e.exchange_id,e.status,e.created_at,e.completed_at
            FROM exchanges e JOIN exchange_participants ep ON ep.exchange_id=e.exchange_id
            WHERE ep.user_id=? ORDER BY e.exchange_id DESC""", (uid,)).fetchall()
        result = []
        for exchange in exchanges:
            participants = con.execute("""SELECT ep.user_id,u.name,ep.offered_item_id,
                    offered.name AS offered_name,ep.receives_item_id,received.name AS receives_name,
                    ep.accepted,ep.accepted_at,ep.rejected,ep.rejected_at
                FROM exchange_participants ep JOIN users u ON u.user_id=ep.user_id
                JOIN items offered ON offered.item_id=ep.offered_item_id
                JOIN items received ON received.item_id=ep.receives_item_id
                WHERE ep.exchange_id=? ORDER BY ep.position""", (exchange['exchange_id'],)).fetchall()
            status = 'COMPLETED' if exchange['completed_at'] else exchange['status']
            result.append({'exchange_id': exchange['exchange_id'], 'status': status,
                'created_at': exchange['created_at'], 'completed_at': exchange['completed_at'],
                'participants': [dict(x) for x in participants]})
    return jsonify(matches=result)


def notify_exchange_participants(con, exchange_id, kind, message):
    participants = con.execute('SELECT user_id FROM exchange_participants WHERE exchange_id=?',
                               (exchange_id,)).fetchall()
    for participant in participants:
        con.execute('INSERT INTO notifications(user_id,exchange_id,kind,message) VALUES(?,?,?,?)',
                    (participant['user_id'], exchange_id, kind, message))


def release_exchange_items(con, exchange_id, new_status):
    con.execute('UPDATE item_reservations SET released_at=CURRENT_TIMESTAMP WHERE exchange_id=? AND released_at IS NULL',
                (exchange_id,))
    con.execute("""UPDATE items SET status='AVAILABLE',updated_at=CURRENT_TIMESTAMP
        WHERE item_id IN (SELECT offered_item_id FROM exchange_participants WHERE exchange_id=?)
          AND status='RESERVED'""", (exchange_id,))
    con.execute('UPDATE exchanges SET status=? WHERE exchange_id=?', (new_status, exchange_id))


@app.post('/api/matches/<int:exchange_id>/accept')
@logged_in
def accept_match(exchange_id):
    uid = session['user_id']
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        exchange = con.execute('SELECT status,completed_at FROM exchanges WHERE exchange_id=?',
                               (exchange_id,)).fetchone()
        if not exchange:
            return jsonify(error='Exchange proposal not found.'), 404
        if exchange['completed_at'] or exchange['status'] != 'PENDING_ACCEPTANCE':
            return jsonify(error='This proposal is no longer awaiting acceptance.'), 409
        participant = con.execute('SELECT accepted,rejected FROM exchange_participants WHERE exchange_id=? AND user_id=?',
                                  (exchange_id, uid)).fetchone()
        if not participant:
            return jsonify(error='You are not a participant in this exchange.'), 403
        if participant['rejected']:
            return jsonify(error='You already rejected this exchange.'), 409
        if participant['accepted']:
            return jsonify(error='You have already accepted this exchange.'), 409
        con.execute('UPDATE exchange_participants SET accepted=1,accepted_at=CURRENT_TIMESTAMP WHERE exchange_id=? AND user_id=? AND accepted=0 AND rejected=0',
                    (exchange_id, uid))
        accepted_count = con.execute('SELECT COUNT(*) FROM exchange_participants WHERE exchange_id=? AND accepted=1',
                                     (exchange_id,)).fetchone()[0]
        if accepted_count == 3:
            con.execute("UPDATE exchanges SET status='ACCEPTED' WHERE exchange_id=? AND status='PENDING_ACCEPTANCE'",
                        (exchange_id,))
            notify_exchange_participants(con, exchange_id, 'EXCHANGE_ACCEPTED',
                f'All three participants accepted exchange #{exchange_id}. It is ready to be completed.')
    return jsonify(message=('All three users accepted. The exchange can now be marked completed.' if accepted_count == 3
                            else 'Your acceptance has been recorded.'), accepted_count=accepted_count,
                   required_acceptances=3, status='ACCEPTED' if accepted_count == 3 else 'PENDING_ACCEPTANCE')


@app.post('/api/matches/<int:exchange_id>/reject')
@logged_in
def reject_match(exchange_id):
    uid = session['user_id']
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        exchange = con.execute('SELECT status,completed_at FROM exchanges WHERE exchange_id=?', (exchange_id,)).fetchone()
        if not exchange:
            return jsonify(error='Exchange proposal not found.'), 404
        if exchange['completed_at'] or exchange['status'] != 'PENDING_ACCEPTANCE':
            return jsonify(error='Only pending exchanges can be rejected.'), 409
        participant = con.execute('SELECT accepted,rejected FROM exchange_participants WHERE exchange_id=? AND user_id=?',
                                  (exchange_id, uid)).fetchone()
        if not participant:
            return jsonify(error='You are not a participant in this exchange.'), 403
        if participant['accepted'] or participant['rejected']:
            return jsonify(error='You have already responded to this exchange.'), 409
        con.execute('UPDATE exchange_participants SET rejected=1,rejected_at=CURRENT_TIMESTAMP WHERE exchange_id=? AND user_id=? AND accepted=0 AND rejected=0',
                    (exchange_id, uid))
        release_exchange_items(con, exchange_id, 'CANCELLED')
        notify_exchange_participants(con, exchange_id, 'EXCHANGE_CANCELLED',
            f'Exchange #{exchange_id} was cancelled because a participant rejected it. All three items are available again.')
    return jsonify(message='You rejected the exchange. It has been cancelled and all items were released.', status='CANCELLED')


@app.post('/api/matches/<int:exchange_id>/complete')
@logged_in
def complete_match(exchange_id):
    uid = session['user_id']
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        exchange = con.execute('SELECT status,completed_at FROM exchanges WHERE exchange_id=?', (exchange_id,)).fetchone()
        if not exchange:
            return jsonify(error='Exchange not found.'), 404
        participant = con.execute('SELECT 1 FROM exchange_participants WHERE exchange_id=? AND user_id=?',
                                  (exchange_id, uid)).fetchone()
        if not participant:
            return jsonify(error='Only exchange participants can complete this exchange.'), 403
        if exchange['completed_at']:
            return jsonify(error='This exchange is already completed.'), 409
        if exchange['status'] != 'ACCEPTED':
            return jsonify(error='All three participants must accept before completion.'), 409
        rows = con.execute('SELECT user_id,receives_item_id FROM exchange_participants WHERE exchange_id=? ORDER BY position',
                           (exchange_id,)).fetchall()
        if len(rows) != 3:
            return jsonify(error='Exchange participant data is incomplete.'), 409
        for row in rows:
            con.execute("UPDATE items SET owner_id=?,status='AVAILABLE',updated_at=CURRENT_TIMESTAMP WHERE item_id=?",
                        (row['user_id'], row['receives_item_id']))
            # The new owner must explicitly choose what they want for the newly received listing.
            con.execute("UPDATE wanted_items SET user_id=?,desired_text='Open to offers' WHERE item_id=?",
                        (row['user_id'], row['receives_item_id']))
        con.execute('UPDATE item_reservations SET released_at=CURRENT_TIMESTAMP WHERE exchange_id=? AND released_at IS NULL',
                    (exchange_id,))
        con.execute('UPDATE exchanges SET completed_at=CURRENT_TIMESTAMP WHERE exchange_id=?', (exchange_id,))
        notify_exchange_participants(con, exchange_id, 'EXCHANGE_COMPLETED',
            f'Exchange #{exchange_id} has been completed. Item ownership has been transferred.')
    return jsonify(message='Exchange completed. Item ownership and availability were updated.', status='COMPLETED')


@app.get('/api/notifications')
@logged_in
def get_notifications():
    with db() as con:
        rows = con.execute('SELECT notification_id,exchange_id,kind,message,is_read,created_at FROM notifications WHERE user_id=? ORDER BY notification_id DESC LIMIT 50',
                           (session['user_id'],)).fetchall()
        unread = con.execute('SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0',
                             (session['user_id'],)).fetchone()[0]
    return jsonify(notifications=[dict(r) for r in rows], unread_count=unread)


@app.post('/api/notifications/read')
@logged_in
def mark_notifications_read():
    with db() as con:
        con.execute('UPDATE notifications SET is_read=1 WHERE user_id=?', (session['user_id'],))
    return jsonify(message='Notifications marked as read.')


@app.errorhandler(413)
def too_large(_):
    return jsonify(error='Image must be 5 MB or smaller.'), 413


if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', '5000')),
            debug=os.environ.get('FLASK_DEBUG', '0') == '1')
else:
    init_db()
