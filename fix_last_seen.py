"""
fix_last_seen.py
Corrects last_seen for all devices to the most recent GENUINE activity date.
Genuine activity = Last Online (NinjaOne), Last Sign In (Entra), Last Logon (AD).
Excludes: Last Update (agent sync), Ship Date (Dell), download timestamps.
Run once from the project root: py fix_last_seen.py
"""
import sqlite3
import json
import re
import datetime

def parse_date(s):
    if not s: return None
    s = str(s).strip()
    s = re.sub(r'[+-]\d{2}:?\d{2}$', '', s).strip()
    s = s.rstrip('Z').strip()
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d', '%m/%d/%Y %I:%M:%S %p',
                '%m/%d/%Y %H:%M:%S', '%m/%d/%Y',
                '%d/%m/%Y', '%Y/%m/%d'):
        try: return datetime.datetime.strptime(s, fmt)
        except: continue
    return None

db = sqlite3.connect('data/devices.db')
db.row_factory = sqlite3.Row
rows = db.execute('SELECT id, last_seen, meta_ninja, meta_entra, meta_ad FROM devices').fetchall()

fixed = 0
for row in rows:
    candidates = []

    # NinjaOne: Last Online only (NOT Last Update - that is agent sync time)
    try:
        ninja = json.loads(row['meta_ninja'] or '{}')
        lo = ninja.get('Last Online')
        if lo: candidates.append(('ninja', lo))
    except: pass

    # Entra: approximateLastSignInDateTime
    try:
        entra = json.loads(row['meta_entra'] or '{}')
        ls = entra.get('approximateLastSignInDateTime')
        if ls: candidates.append(('entra', ls))
    except: pass

    # AD: Last Logon Date
    try:
        ad = json.loads(row['meta_ad'] or '{}')
        ll = ad.get('Last Logon Date') or ad.get('lastLogonDate')
        if ll: candidates.append(('ad', ll))
    except: pass

    if not candidates:
        continue

    best_str  = None
    best_date = None

    for src, c in candidates:
        d = parse_date(c)
        if d and (best_date is None or d > best_date):
            best_date = d
            best_str  = c

    if best_str and best_str != row['last_seen']:
        db.execute('UPDATE devices SET last_seen = ? WHERE id = ?', (best_str, row['id']))
        fixed += 1

db.commit()
db.close()
print(f"Fixed {fixed} device(s) with incorrect last_seen dates.")
