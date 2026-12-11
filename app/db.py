"""SQLite storage + demo data (all sample data is made up)."""
import os
import sqlite3
import threading
from datetime import datetime, timedelta

DB_PATH = os.environ.get("RESTO_DB", os.path.join(os.path.dirname(__file__), "..", "restaurant.db"))
lock = threading.Lock()  # one writer at a time, so two staff can't book the same slot

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurant_tables (
    id INTEGER PRIMARY KEY, name TEXT, seats INTEGER, x INTEGER, y INTEGER,
    zone TEXT, join_with INTEGER, cleaning_since TEXT
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT UNIQUE,
    visits INTEGER DEFAULT 0, no_shows INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER, name TEXT, phone TEXT,
    people INTEGER, start TEXT, end TEXT, table_ids TEXT, status TEXT,
    risk INTEGER, risk_level TEXT, risk_reasons TEXT, preference TEXT,
    source TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS waitlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, people INTEGER,
    added_at TEXT, status TEXT
);
"""

# 18 tables, 66 seats. x/y are % positions on the floor map. Last value = table it can join with.
TABLES = [
    (1, "T1", 2, 2, 6, "window", 2), (2, "T2", 2, 21, 6, "window", 1),
    (3, "T3", 2, 40, 6, "window", None), (4, "T4", 2, 59, 6, "window", None),
    (11, "T11", 2, 78, 6, "window", None),
    (5, "T5", 4, 2, 31, "main", 6), (6, "T6", 4, 21, 31, "main", 5),
    (7, "T7", 4, 40, 31, "main", None), (8, "T8", 6, 59, 31, "main", None),
    (12, "T12", 4, 78, 31, "main", None),
    (13, "T13", 6, 2, 55, "main", None), (14, "T14", 4, 21, 55, "main", None),
    (15, "T15", 2, 40, 55, "bar", None), (16, "T16", 2, 59, 55, "bar", None),
    (9, "T9", 6, 2, 80, "patio", None), (17, "T17", 4, 21, 80, "patio", None),
    (18, "T18", 2, 40, 80, "patio", None),
    (10, "T10", 8, 59, 80, "private", None),
]


class ThreadConn:
    """One SQLite connection per thread. FastAPI serves requests on several threads at
    once; sharing one connection let parallel requests read each other's results."""

    def __init__(self, path: str):
        self.path = path
        self.local = threading.local()

    def _get(self) -> sqlite3.Connection:
        c = getattr(self.local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=10)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")  # readers don't block the writer
            self.local.conn = c
        return c

    def execute(self, *a):
        return self._get().execute(*a)

    def executemany(self, *a):
        return self._get().executemany(*a)

    def executescript(self, *a):
        return self._get().executescript(*a)

    def commit(self):
        return self._get().commit()


def connect() -> ThreadConn:
    return ThreadConn(DB_PATH)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="minutes")


def init(conn: sqlite3.Connection, now: datetime, reset: bool = False) -> None:
    if reset:
        conn.executescript("DROP TABLE IF EXISTS restaurant_tables; DROP TABLE IF EXISTS customers;"
                           "DROP TABLE IF EXISTS reservations; DROP TABLE IF EXISTS waitlist;")
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM restaurant_tables").fetchone()[0] == 0:
        seed(conn, now)
    # add any new tables and keep floor positions in sync with the layout above (data is kept)
    conn.executemany("INSERT OR IGNORE INTO restaurant_tables VALUES (?,?,?,?,?,?,?,NULL)", TABLES)
    conn.executemany("UPDATE restaurant_tables SET x=?, y=? WHERE id=?", [(t[3], t[4], t[0]) for t in TABLES])
    conn.commit()


def seed(conn: sqlite3.Connection, now: datetime) -> None:
    """Demo data placed around the current time, so the floor always looks live."""
    from .predict import estimate_duration, no_show_risk

    n = now.replace(second=0, microsecond=0)
    n = n - timedelta(minutes=n.minute % 5)
    conn.executemany("INSERT INTO restaurant_tables VALUES (?,?,?,?,?,?,?,NULL)", TABLES)
    conn.execute("UPDATE restaurant_tables SET cleaning_since=? WHERE id=4", (iso(n - timedelta(minutes=3)),))

    customers = [  # (name, phone, visits, no_shows)
        ("Asha", "900000001", 5, 0), ("Rahul", "900000002", 2, 0), ("Meera", "900000003", 0, 0),
        ("Vikram", "900000004", 1, 1), ("Kabir", "900000005", 3, 0), ("Sana", "900000006", 1, 2),
        ("Dev", "900000007", 0, 0), ("Riya", "900000008", 4, 0), ("Arjun", "900000009", 0, 1),
    ]
    conn.executemany("INSERT INTO customers (name, phone, visits, no_shows) VALUES (?,?,?,?)", customers)
    cust = {r["name"]: dict(r) for r in conn.execute("SELECT * FROM customers")}

    bookings = [  # (name, people, start offset min, tables, status, preference)
        ("Riya", 2, -150, "3", "completed", None),
        ("Arjun", 2, -120, "4", "no_show", None),
        ("Asha", 2, -40, "1", "seated", "window"),
        ("Rahul", 4, -25, "5", "seated", None),
        ("Vikram", 3, -10, "6", "booked", None),   # late: auto no-show in ~5 min
        ("Meera", 6, 20, "8", "booked", None),
        ("Kabir", 2, 45, "2", "booked", "window"),
        ("Sana", 8, 60, "10", "booked", "private"),
        ("Dev", 4, 90, "7", "booked", None),
    ]
    for name, people, off, tids, status, pref in bookings:
        start = n + timedelta(minutes=off)
        c = cust[name]
        risk, level, reasons = no_show_risk(c, people, start, start - timedelta(days=1))
        conn.execute(
            "INSERT INTO reservations (customer_id,name,phone,people,start,end,table_ids,status,"
            "risk,risk_level,risk_reasons,preference,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c["id"], name, c["phone"], people, iso(start), iso(start + estimate_duration(people, start)),
             tids, status, risk, level, ", ".join(reasons), pref, "phone", iso(n - timedelta(days=1))),
        )
    conn.execute("INSERT INTO waitlist (name, phone, people, added_at, status) VALUES (?,?,?,?,?)",
                 ("Neha", "900000010", 4, iso(n - timedelta(minutes=5)), "waiting"))
