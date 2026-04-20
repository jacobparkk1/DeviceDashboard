import sqlite3
from flask import g, current_app

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(
            current_app.config['DATABASE'],
            detect_types=sqlite3.PARSE_DECLTYPES,
            timeout=10
        )
        g.db.row_factory = sqlite3.Row
    return g.db

def init_db():
    conn = sqlite3.connect(
        current_app.config['DATABASE'] if current_app else 'data/devices.db',
        timeout=10
    )
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS devices (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname        TEXT COLLATE NOCASE,
            serial_number   TEXT,
            mac_address     TEXT,
            ip_address      TEXT,
            os              TEXT,
            model           TEXT,
            manufacturer    TEXT,
            last_seen       TEXT,
            in_dell         INTEGER DEFAULT 0,
            in_entra        INTEGER DEFAULT 0,
            in_ad           INTEGER DEFAULT 0,
            in_ninja        INTEGER DEFAULT 0,
            in_fortiedr     INTEGER DEFAULT 0,
            in_forticlient  INTEGER DEFAULT 0,
            meta_dell       TEXT DEFAULT "{}",
            meta_entra      TEXT DEFAULT "{}",
            meta_ad         TEXT DEFAULT "{}",
            meta_ninja      TEXT DEFAULT "{}",
            meta_fortiedr   TEXT DEFAULT "{}",
            meta_forticlient TEXT DEFAULT "{}",
            created_at      TEXT,
            updated_at      TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_hostname ON devices(hostname);
        CREATE INDEX IF NOT EXISTS idx_serial   ON devices(serial_number);
        CREATE TABLE IF NOT EXISTS ingest_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            source     TEXT NOT NULL,
            status     TEXT NOT NULL,
            records    INTEGER DEFAULT 0,
            message    TEXT,
            run_at     TEXT
        );
    ''')
    conn.commit()
    conn.close()
    print("Database initialized.")
