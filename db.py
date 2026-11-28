import aiosqlite
from config import DB_PATH


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        referrer_id INTEGER,
        grandparent_id INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS contests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        prize TEXT,
        start_at TEXT,
        deadline TEXT,
        active INTEGER DEFAULT 1,
        winner_id INTEGER,
        created_at TEXT,
        announced INTEGER DEFAULT 0,
        reminded_24h INTEGER DEFAULT 0,
        reminded_1h INTEGER DEFAULT 0,
        channel_msg_id INTEGER,
        started INTEGER DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS entries (
        contest_id INTEGER,
        user_id INTEGER,
        tickets INTEGER DEFAULT 0,
        boosted INTEGER DEFAULT 0,
        PRIMARY KEY (contest_id, user_id)
    )""",
    """CREATE TABLE IF NOT EXISTS daily_claims (
        user_id INTEGER PRIMARY KEY,
        last_claim TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ref_log (user_id INTEGER, ts TEXT)""",
    """CREATE TABLE IF NOT EXISTS achievements (
        user_id INTEGER, code TEXT, unlocked_at TEXT,
        PRIMARY KEY (user_id, code)
    )""",
    """CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, contest_id INTEGER, tickets INTEGER,
        stars INTEGER, payload TEXT UNIQUE, created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS required_channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id TEXT UNIQUE, title TEXT, url TEXT, active INTEGER DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, event TEXT, meta TEXT, ts TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ab_variants (
        user_id INTEGER PRIMARY KEY,
        group_name TEXT,
        variant TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ab_conversions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_name TEXT, variant TEXT, user_id INTEGER, event TEXT, ts TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS scheduled_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        contest_id INTEGER, text TEXT, post_at TEXT, sent INTEGER DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS admins (
        user_id INTEGER PRIMARY KEY, role TEXT DEFAULT 'admin'
    )""",
    """CREATE TABLE IF NOT EXISTS cb_rate (
        user_id INTEGER, window_start TEXT, count INTEGER,
        PRIMARY KEY (user_id, window_start)
    )""",
]


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        for sql in SCHEMA:
            await db.execute(sql)
        await db.commit()


async def get_active_contest():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, title, prize, deadline FROM contests "
            "WHERE active = 1 ORDER BY id DESC LIMIT 1"
        )
        return await cur.fetchone()


async def ensure_entry(contest_id: int, user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO entries (contest_id, user_id, tickets) VALUES (?, ?, 0)",
            (contest_id, user_id)
        )
        await db.commit()


async def add_tickets(contest_id: int, user_id: int, amount: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO entries (contest_id, user_id, tickets) VALUES (?, ?, ?) "
            "ON CONFLICT(contest_id, user_id) DO UPDATE SET tickets = tickets + ?",
            (contest_id, user_id, amount, amount)
        )
        await db.commit()


async def log_event(user_id: int, event: str, meta: str = ""):
    from datetime import datetime
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO events (user_id, event, meta, ts) VALUES (?, ?, ?, ?)",
            (user_id, event, meta, datetime.utcnow().isoformat())
        )
        await db.commit()
