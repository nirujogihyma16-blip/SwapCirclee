"""Create three reusable demonstration accounts and a valid three-way item cycle.
Run explicitly with: python seed_demo.py
Demo password: SwapCircleDemo123!
"""
from app import db, init_db
from werkzeug.security import generate_password_hash

DEMO_PASSWORD = 'SwapCircleDemo123!'
DEMO_USERS = [
    ('Alice Demo', 'alice@swapcircle.demo', 'Guitar', 'Laptop', 'Electronics'),
    ('Bob Demo', 'bob@swapcircle.demo', 'Laptop', 'Bicycle', 'Sports'),
    ('Charlie Demo', 'charlie@swapcircle.demo', 'Bicycle', 'Guitar', 'Sports'),
]


def main():
    init_db()
    with db() as con:
        ids = []
        for name, email, *_ in DEMO_USERS:
            con.execute('INSERT OR IGNORE INTO users(name,email,password_hash) VALUES(?,?,?)',
                        (name, email, generate_password_hash(DEMO_PASSWORD)))
            ids.append(con.execute('SELECT user_id FROM users WHERE email=?', (email,)).fetchone()[0])
        for uid, (name, email, item, wanted, category) in zip(ids, DEMO_USERS):
            existing = con.execute('SELECT item_id FROM items WHERE owner_id=? AND name=?', (uid, item)).fetchone()
            if existing:
                iid = existing['item_id']
                con.execute("UPDATE items SET status='AVAILABLE' WHERE item_id=? AND status='REMOVED'", (iid,))
                con.execute('''INSERT INTO wanted_items(item_id,user_id,desired_text) VALUES(?,?,?)
                    ON CONFLICT(item_id) DO UPDATE SET user_id=excluded.user_id,desired_text=excluded.desired_text''',
                    (iid, uid, wanted))
            else:
                cur = con.execute('''INSERT INTO items(owner_id,name,description,category,condition)
                    VALUES(?,?,?,?,?)''', (uid, item, f'Demonstration listing from {name}.', category, 'Good'))
                iid = cur.lastrowid
                con.execute('INSERT INTO wanted_items(item_id,user_id,desired_text) VALUES(?,?,?)', (iid, uid, wanted))
    print('Demo accounts ready. Password for all three: ' + DEMO_PASSWORD)
    for name, email, *_ in DEMO_USERS:
        print(f'{name}: {email}')
    print('Sign in as any demo user and choose Three-way matches → Find matches.')


if __name__ == '__main__':
    main()
