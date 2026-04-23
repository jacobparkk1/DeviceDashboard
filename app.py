import sqlite3
import os
from flask import Flask, render_template, jsonify, request, g

app = Flask(__name__)
DATABASE = 'data/devices.db'
os.makedirs('data', exist_ok=True)

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE, timeout=10)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.before_request
def ensure_db():
    """Create tables if they don't exist yet. Safe to call on every request."""
    db = get_db()
    db.executescript('''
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
    db.commit()

@app.teardown_appcontext
def close_db(error):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    os.makedirs('data', exist_ok=True)
    conn = sqlite3.connect(DATABASE, timeout=10)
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

# ── Pages ─────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/device/<int:device_id>')
def device_page(device_id):
    return render_template('device.html', device_id=device_id)

# ── Device list API ───────────────────────────────────────

@app.route('/api/devices')
def api_devices():
    try:
        db = get_db()
        rows = db.execute('''
            SELECT id, hostname, serial_number, mac_address, os, last_seen,
                   model, manufacturer, meta_dell, meta_ninja,
                   in_dell AS dell, in_entra AS entra, in_ad AS ad,
                   in_ninja AS ninja, in_fortiedr AS fortiedr, in_forticlient AS forticlient
            FROM devices ORDER BY hostname
        ''').fetchall()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f"Error: {e}")
        return jsonify([])

@app.route('/api/devices/filter')
def api_devices_filter():
    try:
        libs = [l.strip() for l in request.args.get('libs','').split(',') if l.strip()]
        VALID = {'dell','entra','ad','ninja','fortiedr','forticlient'}
        libs = [l for l in libs if l in VALID]
        if not libs:
            return jsonify([])
        conditions = ' AND '.join([f'in_{lib} = 1' for lib in libs])
        db = get_db()
        rows = db.execute(f'''
            SELECT id, hostname, serial_number, mac_address, os, last_seen,
                   model, manufacturer, meta_dell, meta_ninja,
                   in_dell AS dell, in_entra AS entra, in_ad AS ad,
                   in_ninja AS ninja, in_fortiedr AS fortiedr, in_forticlient AS forticlient
            FROM devices WHERE {conditions} ORDER BY hostname
        ''').fetchall()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f"Error: {e}")
        return jsonify([])

@app.route('/api/discrepancies')
def api_discrepancies():
    try:
        libs = [l.strip() for l in request.args.get('libs','').split(',') if l.strip()]
        VALID = {'dell','entra','ad','ninja','fortiedr','forticlient'}
        libs = [l for l in libs if l in VALID]
        if not libs:
            return jsonify([])
        in_all = ' AND '.join([f'in_{l} = 1' for l in libs])
        db = get_db()
        # Show ALL devices that are missing from at least one toggled library.
        # This includes devices not in any toggled library — because the goal
        # is to find devices that SHOULD be in all toggled libraries but aren't.
        rows = db.execute(f'''
            SELECT id, hostname, serial_number, mac_address, os, last_seen,
                   model, manufacturer, meta_dell, meta_ninja,
                   in_dell AS dell, in_entra AS entra, in_ad AS ad,
                   in_ninja AS ninja, in_fortiedr AS fortiedr, in_forticlient AS forticlient
            FROM devices WHERE NOT ({in_all}) ORDER BY hostname
        ''').fetchall()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f"Error: {e}")
        return jsonify([])

@app.route('/api/discrepancies/cross')
def api_discrepancies_cross():
    """Cross-library mode: devices present in at least one selected library
    but missing from at least one other selected library."""
    try:
        libs = [l.strip() for l in request.args.get('libs','').split(',') if l.strip()]
        VALID = {'dell','entra','ad','ninja','fortiedr','forticlient'}
        libs = [l for l in libs if l in VALID]
        if len(libs) < 2:
            return jsonify([])
        in_any = ' OR '.join([f'in_{l} = 1' for l in libs])
        in_all = ' AND '.join([f'in_{l} = 1' for l in libs])
        db = get_db()
        # Devices that appear in at least one selected library but not all of them
        rows = db.execute(f'''
            SELECT id, hostname, serial_number, mac_address, os, last_seen,
                   model, manufacturer, meta_dell, meta_ninja,
                   in_dell AS dell, in_entra AS entra, in_ad AS ad,
                   in_ninja AS ninja, in_fortiedr AS fortiedr, in_forticlient AS forticlient
            FROM devices
            WHERE ({in_any}) AND NOT ({in_all})
            ORDER BY hostname
        ''').fetchall()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f"Error: {e}")
        return jsonify([])

@app.route('/api/stats')
def api_stats():
    try:
        db = get_db()
        total = db.execute('SELECT COUNT(*) FROM devices').fetchone()[0]
        libs  = ['dell','entra','ad','ninja','fortiedr','forticlient']
        counts = {lib: db.execute(f'SELECT COUNT(*) FROM devices WHERE in_{lib}=1').fetchone()[0] for lib in libs}
        in_all = db.execute('''
            SELECT COUNT(*) FROM devices
            WHERE in_dell=1 AND in_entra=1 AND in_ad=1
              AND in_ninja=1 AND in_fortiedr=1 AND in_forticlient=1
        ''').fetchone()[0]
        return jsonify({'total': total, 'library_counts': counts, 'in_all_libraries': in_all})
    except Exception as e:
        print(f"Error: {e}")
        return jsonify({'total': 0, 'library_counts': {}, 'in_all_libraries': 0})

# ── Device detail API ─────────────────────────────────────

@app.route('/api/device/<int:device_id>')
def api_device_detail(device_id):
    try:
        db  = get_db()
        row = db.execute('SELECT * FROM devices WHERE id = ?', (device_id,)).fetchone()
        if not row:
            return jsonify({}), 404
        return jsonify(dict(row))
    except Exception as e:
        print(f"Error: {e}")
        return jsonify({}), 500

@app.route('/api/device/<int:device_id>', methods=['DELETE'])
def api_device_delete(device_id):
    try:
        db  = get_db()
        row = db.execute('SELECT id, hostname FROM devices WHERE id = ?', (device_id,)).fetchone()
        if not row:
            return jsonify({'status': 'error', 'message': 'Device not found'}), 404
        db.execute('DELETE FROM devices WHERE id = ?', (device_id,))
        db.commit()
        return jsonify({'status': 'ok', 'message': f'Device {row["hostname"]} deleted'})
    except Exception as e:
        print(f"Error deleting device {device_id}: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ── Ingest ────────────────────────────────────────────────

@app.route('/api/ingest', methods=['POST'])
def api_ingest():
    try:
        from ingest import ingest_all
        ingest_all(get_db())
        return jsonify({'status': 'ok', 'message': 'Ingest complete'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/ingest/csv', methods=['POST'])
def api_ingest_csv():
    try:
        library = request.form.get('library')
        file    = request.files.get('file')
        if not library or not file:
            return jsonify({'status': 'error', 'message': 'library and file required'}), 400
        VALID = {'dell', 'entra', 'ad', 'ninja', 'fortiedr', 'forticlient'}
        if library not in VALID:
            return jsonify({'status': 'error', 'message': f'Valid libraries: {", ".join(VALID)}'}), 400
        filepath = f'data/{library}_import.csv'
        file.save(filepath)
        from ingest import ingest_csv
        count = ingest_csv(get_db(), library, filepath)
        return jsonify({'status': 'ok', 'message': f'Imported {count} devices from {library} CSV'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(host="0.0.0.0", port=5000, debug=False)
