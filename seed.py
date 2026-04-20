#!/usr/bin/env python3
"""
seed.py — Load sample data to test the dashboard without real API credentials.
Run: python seed.py
"""
import sqlite3, json, os

DB_PATH = 'data/devices.db'
os.makedirs('data', exist_ok=True)

SAMPLE_DEVICES = [
    # (hostname, serial, os, model, in_dell, in_entra, in_ad, in_ninja, in_fortiedr, in_forticlient)
    ('DESKTOP-001', 'ABC123', 'Windows 11 Pro',              'Optiplex 7090',     1, 1, 1, 1, 1, 1),
    ('DESKTOP-002', 'ABC124', 'Windows 11 Pro',              'Optiplex 7090',     1, 1, 1, 0, 1, 0),
    ('DESKTOP-003', 'ABC125', 'Windows 10 Pro',              'Optiplex 3080',     1, 0, 0, 1, 0, 1),
    ('LAPTOP-001',  'XYZ001', 'Windows 11 Pro',              'Latitude 5520',     1, 1, 1, 1, 1, 1),
    ('LAPTOP-002',  'XYZ002', 'Windows 11 Pro',              'Latitude 5420',     1, 1, 0, 1, 0, 0),
    ('LAPTOP-003',  None,     'Windows 10 Pro',              'Latitude 5400',     0, 0, 1, 0, 0, 0),
    ('SERVER-001',  'SRV001', 'Windows Server 2022 Standard','PowerEdge R640',    1, 1, 1, 1, 1, 1),
    ('SERVER-002',  'SRV002', 'Windows Server 2019 Standard','PowerEdge R440',    0, 1, 1, 1, 0, 0),
    ('ORPHAN-PC',   None,     'Windows 10 Pro',              None,                0, 0, 1, 0, 0, 0),
    ('NINJA-ONLY',  'N0001',  'Windows 11 Pro',              'HP EliteBook 840',  0, 0, 0, 1, 0, 0),
]

# Init DB
db = sqlite3.connect(DB_PATH)
db.executescript('''
    CREATE TABLE IF NOT EXISTS devices (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        hostname        TEXT NOT NULL COLLATE NOCASE,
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
        meta_dell       TEXT DEFAULT '{}',
        meta_entra      TEXT DEFAULT '{}',
        meta_ad         TEXT DEFAULT '{}',
        meta_ninja      TEXT DEFAULT '{}',
        meta_fortiedr   TEXT DEFAULT '{}',
        meta_forticlient TEXT DEFAULT '{}',
        created_at      TEXT DEFAULT (datetime('now')),
        updated_at      TEXT DEFAULT (datetime('now')),
        UNIQUE(hostname)
    );
    CREATE TABLE IF NOT EXISTS ingest_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT, status TEXT, records INTEGER DEFAULT 0,
        message TEXT, run_at TEXT DEFAULT (datetime('now'))
    );
''')

db.execute('DELETE FROM devices')

for row in SAMPLE_DEVICES:
    hostname, serial, os_, model, dell, entra, ad, ninja, fortiedr, forticlient = row
    db.execute('''
        INSERT INTO devices
            (hostname, serial_number, os, model, in_dell, in_entra, in_ad,
             in_ninja, in_fortiedr, in_forticlient)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    ''', (hostname, serial, os_, model, dell, entra, ad, ninja, fortiedr, forticlient))

db.commit()
db.close()

print(f"✓ Seeded {len(SAMPLE_DEVICES)} sample devices into {DB_PATH}")
print("  Run: python app.py   to start the dashboard")
