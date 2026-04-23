"""
ingest.py

Merge strategy (order-independent):
  After every import, a full reconciliation pass runs:
  1. Any two rows sharing a serial number are merged
  2. Any [SERIAL:XXX] placeholder is absorbed into a real-hostname row
  3. AD hostname-only rows are matched to Ninja/Entra rows by hostname

This means you can upload CSVs in any order and the result is the same.
"""

import csv
import json
import os
import requests


LIBRARIES = ['dell', 'entra', 'ad', 'ninja', 'fortiedr', 'forticlient']


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def ingest_all(db):
    results = {}
    sources = {
        'dell':        'data/dell_import.csv',
        'entra':       'data/entra_import.csv',
        'ad':          'data/ad_import.csv',
        'ninja':       'data/ninja_import.csv',
        'fortiedr':    'data/fortiedr_import.csv',
        'forticlient': 'data/forticlient_import.csv',
    }
    for lib, path in sources.items():
        if os.path.exists(path):
            results[lib] = ingest_csv(db, lib, path)

    if _entra_configured():
        results['entra'] = ingest_entra(db)
    if _ninja_configured():
        results['ninja_api'] = ingest_ninja(db)

    reconcile(db)
    db.commit()
    return results


def ingest_csv(db, library, filepath):
    if library == 'dell':
        return ingest_dell_csv(db, filepath)
    else:
        return ingest_generic_csv(db, library, filepath)


# ---------------------------------------------------------------------------
# Dell CSV
# ---------------------------------------------------------------------------

DELL_HEADER_MAP = {
    'asset id':                       'serial_number',
    'chassis id':                     'chassis_id',
    'product description':            'model',
    'ship date':                      'last_seen',
    'eol':                            'eol',
    'eoss':                           'eoss',
    'eosl':                           'eosl',
    'base service level code':        'service_level_code',
    'base service level description': 'service_level',
    'entitlement start date':         'entitlement_start',
    'entitlement end date':           'entitlement_end',
    'entitlement status':             'entitlement_status',
    'install at customer name':       'customer_name',
    'install at address':             'install_address',
    'install at country':             'country',
    'asset type':                     'asset_type',
    'asset status':                   'asset_status',
}

def ingest_dell_csv(db, filepath):
    count = 0
    with open(filepath, newline='', encoding='utf-8-sig') as f:
        sample = f.read(2048); f.seek(0)
        delim = '\t' if sample.count('\t') > sample.count(',') else ','
        reader = csv.DictReader(f, delimiter=delim)
        for row in reader:
            normalized, raw_meta = {}, {}
            for k, v in row.items():
                if k is None: continue
                key = k.strip().lower()
                val = v.strip() if v else None
                mapped = DELL_HEADER_MAP.get(key)
                if mapped: normalized[mapped] = val
                raw_meta[k.strip()] = val
            serial = normalized.get('serial_number')
            if not serial: continue
            _raw_insert(db, hostname=None, serial=serial.upper(), source='dell', data={
                'model':     normalized.get('model'),
                'last_seen': normalized.get('last_seen'),
                'meta':      raw_meta,
            })
            count += 1
    db.commit()
    fix_corrupted_hostnames(db)
    reconcile(db)
    db.commit()
    _log_ingest(db, 'dell', 'ok', count)
    print(f"[DELL] {count} records imported")
    return count
    

#--------------------------------------------------------------------------------
# FortiEDR csv ingest
#--------------------------------------------------------------------------------
def ingest_fortiedr_csv(db, filepath):
    import csv
    count = 0

    with open(filepath, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f, delimiter=',')

        for row in reader:
            hostname = row.get('NAME')
            ip       = row.get('IP')
            macs     = row.get('MAC ADDRESS','')
            mac      = macs.split(',')[0].strip() if macs else None

            data = {
                'ip_address': ip,
                'mac_address': mac,
                'os': row.get('OS'),
                'last_seen': row.get('LAST STATE CHANGE'),
                'meta': {
                    'state': row.get('STATE'),
                    'error': row.get('ERROR CODES'),
                    'version': row.get('VERSION'),
                    'last_seen_days': row.get('LAST SEEN (IN DAYS)')
                }
            }
  
            if not hostname and not mac:
                continue

            _raw_insert(
                db,
                hostname=hostname.upper() if hostname else None,
                serial=None,
                source='fortiedr',
                data=data
            )

        count += 1

    db.commit()
    reconcile(db)
    return count


# ---------------------------------------------------------------------------
# Generic CSV (AD, Entra, NinjaOne, FortiEDR, FortiClient)
# ---------------------------------------------------------------------------

GENERIC_HEADER_MAP = {
    # Hostname
    'hostname':            'hostname',
    'computername':        'hostname',
    'computer name':       'hostname',
    'device name':         'hostname',
    'devicename':          'hostname',
    'name':                'hostname',
    'cn':                  'hostname',
    'dnshostname':         'hostname',
    'display name':        'hostname',
    'system name':         'hostname',

    # AD-specific
    'last logon date':     'last_seen',
    'lastlogon':           'last_seen',
    'last logon':          'last_seen',
    'modification date':   'last_seen',
    'creation date':       'created_at_src',
    'description':         'description',
    'disabled':            'disabled',
    'parent container':    'ou',
    'username (pre 2000)': 'sam_account',

    # Entra ID CSV
    'displayname':                    'hostname',
    'accountenabled':                 'disabled',
    'approximatelastsignindatetime':  'last_seen',
    'operatingsystem':                'os',
    'operatingsystemversion':         'os_version',
    'deviceid':                       'entra_device_id',
    'registrationdatetime':           'created_at_src',
    'id':                             'entra_row_id',
    'ismanaged':                      'is_managed',
    'profiletype':                    'profile_type',
    'systemlabels':                   'system_labels',
    'trusttype':                      'trust_type',
    'owner':                          'owner',
    'mdm':                            'mdm',
    'securitysettingsmanagement':     'security_mgmt',
    'iscompliant':                    'is_compliant',

    # Serial
    'serial number':       'serial_number',
    'serialnumber':        'serial_number',
    'serial':              'serial_number',
    'service tag':         'serial_number',
    'servicetag':          'serial_number',
    'asset tag':           'serial_number',
    'asset id':            'serial_number',
    'bios serial number':  'serial_number',

    # MAC
    'mac address':         'mac_address',
    'macaddress':          'mac_address',
    'mac':                 'mac_address',
    'mac addresses':       'mac_address',

    # IP
    'ip address':          'ip_address',
    'ipaddress':           'ip_address',
    'ip':                  'ip_address',
    'ip addresses':        'ip_address',
    'ipv4 addresses':      'ip_address',

    # OS
    'operating system':    'os',
    'os':                  'os',
    'os name':             'os',

    # Model / Manufacturer
    'model':               'model',
    'model name':          'model',
    'device model':        'model',
    'manufacturer':        'manufacturer',
    'make':                'manufacturer',
    'device make':         'manufacturer',
    'os manufacturer':     'manufacturer',

    # Last seen
    'last seen':           'last_seen',
    'lastseen':            'last_seen',
    'last contact':        'last_seen',
    'last sync':           'last_seen',
    'lastlogondate':       'last_seen',
    'last online':            'last_seen',       # NinjaOne: actual last contact
    'last online_formatted':  'last_seen_fmt',   # suppress - use raw
    'last update':            'last_update',      # NinjaOne: agent sync - NOT activity
    'last update_formatted':  'last_update_fmt',  # suppress

    # NinjaOne extras
    'organization':        'organization',
    'location':            'location',
    'domain':              'domain',
    'device role':         'device_role',
    'memory capacity gib': 'memory_gib',
    'os architecture':     'os_arch',
    'os build number':     'os_build',
    'warranty end date_formatted':          'warranty_end',
    'warranty start date_formatted':        'warranty_start',
    'manufacturer fulfillment date_formatted': 'ship_date',
    'tags':                'tags',
}

IMPORTANT_KEYS_FORTICLIENT = {
    'name','sn','ip_addr','mac_addr','os_version',
    'manufacturer','model','last_seen','group_names',
    'endpoint_policy_name','is_managed','is_ems_online',
    'av_enabled','edr_enabled','fw_enabled'
}

LIBRARY_OVERRIDES = {
    'forticlient': {
        'device_id': None,  # ignore
        'name': 'hostname',
        'sn': 'serial_number',
        'ip_addr': 'ip_address',
        'mac_addr': 'mac_address',
        'os_version': 'os',
        'manufacturer': 'manufacturer',
        'model': 'model',
        'last_seen': 'last_seen',
        'group_names': 'group',
        'endpoint_policy_name': 'policy',
    }
}

def ingest_generic_csv(db, library, filepath):
    count = 0
    with open(filepath, newline='', encoding='utf-8-sig') as f:
        sample = f.read(2048); f.seek(0)
        delim = '\t' if sample.count('\t') > sample.count(',') else ','
        reader = csv.DictReader(f, delimiter=delim)
        for row in reader:
            normalized, raw_meta = {}, {}
            for k, v in row.items():
                if k is None: continue
                key = k.strip().lower()
                val = v.strip() if v else None
                override_map = LIBRARY_OVERRIDES.get(library, {})
                mapped = override_map.get(key) or GENERIC_HEADER_MAP.get(key)
                if mapped: normalized[mapped] = val
                raw_meta[k.strip()] = val

            # Strip unneeded data from forticlient csv
            # comparing against important keys dict
            if library == 'forticlient':
                raw_meta = {k: v for k, v in raw_meta.items() if k in IMPORTANT_KEYS_FORTICLIENT}

            # For NinjaOne, prefer Display Name over System Name
            # Use explicit priority rather than relying on column order
            if library == 'ninja':
                hostname = (
                    row.get('Display Name') or
                    row.get('System Name') or
                    normalized.get('hostname')
                )
                hostname = hostname.strip() if hostname else None
            else:
                hostname = normalized.get('hostname')

            serial = normalized.get('serial_number')
            if not hostname and not serial:
                print(f"[FORTICLIENT SKIP] raw row: {dict(row)}")
                continue

            hostname = hostname.upper() if hostname else None
            serial   = serial.upper()   if serial   else None

            _raw_insert(db, hostname=hostname, serial=serial, source=library, data={
                'serial_number': serial,
                'mac_address':   normalized.get('mac_address'),
                'ip_address':    normalized.get('ip_address'),
                'os':            normalized.get('os'),
                'model':         normalized.get('model'),
                'manufacturer':  normalized.get('manufacturer'),
                'last_seen':     normalized.get('last_seen'),
                'meta':          raw_meta,
            })
        count += 1

    db.commit()
    reconcile(db)
    db.commit()
    _log_ingest(db, library, 'ok', count)
    print(f"[{library.upper()}] {count} records imported")
    return count


# ---------------------------------------------------------------------------
# Raw insert — no merging, just get the data in.
# Reconcile() handles all merging afterwards.
# ---------------------------------------------------------------------------

def _raw_insert(db, hostname, serial, source, data):
    """
    Two rules, in order:
    1. If this record has a serial number, find any existing row with
       the same serial and merge into it.
    2. If no serial (or no serial match found), find any existing row
       with the same hostname and merge into it.
    3. If no match either way, insert a new row.
    """
    import json
    flag_col  = f'in_{source}'
    meta_col  = f'meta_{source}'
    meta_json = json.dumps(data.get('meta', {}))

    existing = None

    # Rule 1: match by serial number
    if serial:
        existing = db.execute(
            'SELECT * FROM devices WHERE serial_number = ? COLLATE NOCASE LIMIT 1',
            (serial,)
        ).fetchone()

    # Rule 2: match by hostname (only if no serial match)
    if not existing and hostname:
        existing = db.execute(
            'SELECT * FROM devices WHERE hostname = ? COLLATE NOCASE LIMIT 1',
            (hostname,)
        ).fetchone()

    if existing:
        # Merge into the found row
        set_parts = [f'{flag_col} = 1', f'{meta_col} = ?']
        params    = [meta_json]

        # Give it a real hostname if it only has a placeholder
        # Safety: never write a JSON blob or long string as hostname
        existing_hn = existing['hostname'] or ''
        if hostname and len(hostname) <= 60 and not hostname.startswith('{'):
            if not existing_hn or existing_hn.startswith('[SERIAL:'):
                set_parts.append('hostname = ?')
                params.append(hostname)

        # Stamp serial onto the row if it was missing
        if serial and not existing['serial_number']:
            set_parts.append('serial_number = ?')
            params.append(serial)

        # Fill any other blank fields
        for field in ['mac_address', 'ip_address', 'os', 'model', 'manufacturer']:
            val = data.get(field)
            if val and not existing[field]:
                set_parts.append(f'{field} = ?')
                params.append(val)

        # For last_seen, always keep the most recent date
        new_last_seen = data.get('last_seen')
        if new_last_seen:
            existing_last_seen = existing['last_seen']
            if not existing_last_seen:
                set_parts.append('last_seen = ?')
                params.append(new_last_seen)
            else:
                # Compare dates — keep whichever is more recent
                try:
                    from datetime import datetime
                    def parse_date(s):
                        if not s: return None
                        import re as _re, datetime as _dt
                        s = str(s).strip()
                        s = _re.sub(r'[+-]\d{2}:?\d{2}$', '', s).strip()
                        s = s.rstrip('Z').strip()
                        for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S',
                                    '%Y-%m-%d', '%m/%d/%Y %I:%M:%S %p',
                                    '%m/%d/%Y %H:%M:%S', '%m/%d/%Y',
                                    '%d/%m/%Y', '%Y/%m/%d'):
                            try: return _dt.datetime.strptime(s, fmt)
                            except: continue
                        return None
                    d_new = parse_date(str(new_last_seen))
                    d_old = parse_date(str(existing_last_seen))
                    if d_new and d_old and d_new > d_old:
                        set_parts.append('last_seen = ?')
                        params.append(new_last_seen)
                    elif d_new and not d_old:
                        set_parts.append('last_seen = ?')
                        params.append(new_last_seen)
                except Exception:
                    pass  # keep existing if comparison fails

        params.append(existing['id'])
        db.execute(f'UPDATE devices SET {", ".join(set_parts)} WHERE id = ?', params)

    else:
        # No match — insert new row
        effective_hostname = hostname or f'[SERIAL:{serial}]'
        # Safety: never let a long string or JSON blob be the hostname
        if not effective_hostname or len(effective_hostname) > 60 or effective_hostname.startswith('{') or effective_hostname.startswith('[{'):
            print(f'[WARN] Bad hostname blocked: source={source} serial={serial} val={str(effective_hostname)[:80]}')
            effective_hostname = f'[SERIAL:{serial}]' if serial else '[UNKNOWN]'
        db.execute(f'''
            INSERT INTO devices
                (hostname, serial_number, mac_address, ip_address, os,
                 model, manufacturer, last_seen, {flag_col}, {meta_col})
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        ''', (
            effective_hostname,
            serial,
            data.get('mac_address'),
            data.get('ip_address'),
            data.get('os'),
            data.get('model'),
            data.get('manufacturer'),
            data.get('last_seen'),
            meta_json,
        ))


# ---------------------------------------------------------------------------
# Reconcile — order-independent merge pass
# Run after every import. Safe to run multiple times.
# ---------------------------------------------------------------------------

def fix_corrupted_hostnames(db):
    """Fix any rows where hostname accidentally got set to a JSON blob or long string."""
    bad_rows = db.execute(
        "SELECT id, serial_number FROM devices WHERE length(hostname) > 60 OR hostname LIKE '{%'"
    ).fetchall()
    for row in bad_rows:
        correct = f'[SERIAL:{row["serial_number"]}]' if row['serial_number'] else '[UNKNOWN]'
        db.execute('UPDATE devices SET hostname = ? WHERE id = ?', (correct, row['id']))
    if bad_rows:
        db.commit()
        print(f"[CLEANUP] Fixed {len(bad_rows)} corrupted hostname(s)")


def reconcile(db):
    """
    Cleanup pass after every import.
    Catches any duplicates that crept in due to import order
    (e.g. Dell imported before NinjaOne, so placeholder exists alongside
    a NinjaOne row that now has the serial).
    Runs until no more merges are possible.
    """
    passes = 0
    while True:
        merged  = _merge_by_serial(db)
        db.commit()
        merged += _merge_by_hostname(db)
        db.commit()
        passes += 1
        if merged == 0 or passes > 10:
            break
    total = db.execute('SELECT COUNT(*) FROM devices').fetchone()[0]
    placeholders = db.execute("SELECT COUNT(*) FROM devices WHERE hostname LIKE '[SERIAL:%'").fetchone()[0]
    print(f"[RECONCILE] {total} devices ({placeholders} unmatched placeholders) after {passes} pass(es)")


def _merge_by_serial(db):
    """Merge all rows that share the same serial number. Returns merge count."""
    dupes = db.execute('''
        SELECT serial_number
        FROM devices
        WHERE serial_number IS NOT NULL
          AND serial_number != ''
          AND TRIM(serial_number) != ''
        GROUP BY serial_number
        HAVING COUNT(*) > 1
    ''').fetchall()

    count = 0
    for dupe in dupes:
        serial = dupe['serial_number']
        rows = db.execute(
            'SELECT * FROM devices WHERE serial_number = ? ORDER BY id',
            (serial,)
        ).fetchall()

        # Prefer a row with a real hostname over a placeholder
        keeper = None
        for r in rows:
            hn = r['hostname'] or ''
            if hn and not hn.startswith('[SERIAL:') and hn != '[UNKNOWN]':
                keeper = r
                break
        if not keeper:
            keeper = rows[0]

        for row in rows:
            if row['id'] == keeper['id']:
                continue
            _merge_into(db, src=row, dst_id=keeper['id'])
            # Reload keeper after merge so its fields are current
            keeper = db.execute('SELECT * FROM devices WHERE id = ?', (keeper['id'],)).fetchone()
            count += 1

    return count


def _absorb_placeholders(db):
    """Absorb [SERIAL:XXX] placeholder rows into real hostname rows. Returns count."""
    placeholders = db.execute(
        "SELECT * FROM devices WHERE hostname LIKE '[SERIAL:%'"
    ).fetchall()

    count = 0
    for ph in placeholders:
        serial = ph['serial_number']
        if not serial:
            db.execute('DELETE FROM devices WHERE id = ?', (ph['id'],))
            count += 1
            continue

        # Find a real hostname row with same serial
        real = db.execute(
            """SELECT * FROM devices
               WHERE serial_number = ?
               AND (hostname NOT LIKE '[SERIAL:%' AND hostname != '[UNKNOWN]')
               AND id != ?""",
            (serial, ph['id'])
        ).fetchone()

        if real:
            _merge_into(db, src=ph, dst_id=real['id'])
            count += 1

    return count


def _merge_by_hostname(db):
    """
    Find real hostname rows (non-placeholder) that share the same hostname
    and merge them. This links AD rows to NinjaOne/Entra rows that came in
    separately with the same device name.
    """
    dupes = db.execute('''
        SELECT hostname
        FROM devices
        WHERE hostname IS NOT NULL
          AND hostname != ''
          AND hostname NOT LIKE '[SERIAL:%'
          AND hostname != '[UNKNOWN]'
        GROUP BY hostname COLLATE NOCASE
        HAVING COUNT(*) > 1
    ''').fetchall()

    count = 0
    for dupe in dupes:
        hostname = dupe['hostname']
        rows = db.execute(
            'SELECT * FROM devices WHERE hostname = ? COLLATE NOCASE ORDER BY id',
            (hostname,)
        ).fetchall()

        # Keep the row with the most library flags set
        keeper = max(rows, key=lambda r: (
            r['in_dell'] + r['in_entra'] + r['in_ad'] +
            r['in_ninja'] + r['in_fortiedr'] + r['in_forticlient']
        ))

        for row in rows:
            if row['id'] == keeper['id']:
                continue
            _merge_into(db, src=row, dst_id=keeper['id'])
            keeper = db.execute('SELECT * FROM devices WHERE id = ?', (keeper['id'],)).fetchone()
            count += 1

    return count


def _merge_into(db, src, dst_id):
    """
    Merge all flags, meta, and missing fields from src into dst row.
    Then delete src. Safe against UNIQUE hostname constraint.
    """
    # Reload dst fresh each time to avoid stale data
    dst = db.execute('SELECT * FROM devices WHERE id = ?', (dst_id,)).fetchone()
    if not dst:
        return

    set_parts = []
    params    = []

    # Copy library flags and metadata
    for lib in LIBRARIES:
        src_flag  = f'in_{lib}'
        src_meta  = f'meta_{lib}'
        if src[src_flag] and not dst[src_flag]:
            set_parts.append(f'in_{lib} = 1')
        if src[src_meta] and src[src_meta] != '{}' and (not dst[src_meta] or dst[src_meta] == '{}'):
            set_parts.append(f'meta_{lib} = ?')
            params.append(src[src_meta])

    # Copy missing scalar fields (fill blanks only)
    for field in ['serial_number', 'mac_address', 'ip_address', 'os', 'model', 'manufacturer']:
        if src[field] and not dst[field]:
            set_parts.append(f'{field} = ?')
            params.append(src[field])

    # For last_seen, always keep the most recent date
    if src['last_seen']:
        if not dst['last_seen']:
            set_parts.append('last_seen = ?')
            params.append(src['last_seen'])
        else:
            try:
                from datetime import datetime
                def parse_date(s):
                        if not s: return None
                        import re as _re, datetime as _dt
                        s = str(s).strip()
                        s = _re.sub(r'[+-]\d{2}:?\d{2}$', '', s).strip()
                        s = s.rstrip('Z').strip()
                        for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S',
                                    '%Y-%m-%d', '%m/%d/%Y %I:%M:%S %p',
                                    '%m/%d/%Y %H:%M:%S', '%m/%d/%Y',
                                    '%d/%m/%Y', '%Y/%m/%d'):
                            try: return _dt.datetime.strptime(s, fmt)
                            except: continue
                        return None
                d_src = parse_date(src['last_seen'])
                d_dst = parse_date(dst['last_seen'])
                if d_src and d_dst and d_src > d_dst:
                    set_parts.append('last_seen = ?')
                    params.append(src['last_seen'])
            except Exception:
                pass

    if set_parts:
        params.append(dst_id)
        try:
            db.execute(f'UPDATE devices SET {", ".join(set_parts)} WHERE id = ?', params)
        except Exception as e:
            print(f"[WARN] merge update failed: {e}")

    db.execute('DELETE FROM devices WHERE id = ?', (src['id'],))
    print(f"[MERGE] '{src['hostname']}' -> '{dst['hostname']}'")


# ---------------------------------------------------------------------------
# Entra ID API
# ---------------------------------------------------------------------------

def _entra_configured():
    return all([os.getenv('ENTRA_TENANT_ID'), os.getenv('ENTRA_CLIENT_ID'), os.getenv('ENTRA_CLIENT_SECRET')])

def _entra_get_token():
    tenant_id     = os.getenv('ENTRA_TENANT_ID')
    client_id     = os.getenv('ENTRA_CLIENT_ID')
    client_secret = os.getenv('ENTRA_CLIENT_SECRET')
    url  = f'https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token'
    resp = requests.post(url, data={
        'grant_type': 'client_credentials', 'client_id': client_id,
        'client_secret': client_secret, 'scope': 'https://graph.microsoft.com/.default',
    })
    resp.raise_for_status()
    return resp.json()['access_token']

def ingest_entra(db):
    token   = _entra_get_token()
    headers = {'Authorization': f'Bearer {token}'}
    url = ('https://graph.microsoft.com/v1.0/devices'
           '?$select=displayName,operatingSystem,operatingSystemVersion,'
           'approximateLastSignInDateTime,physicalIds&$top=999')
    count = 0
    while url:
        resp = requests.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        for device in data.get('value', []):
            hostname = device.get('displayName')
            serial = None
            for pid in device.get('physicalIds', []):
                if pid.startswith('[SERIALNUMBER]:'):
                    serial = pid.split(':', 1)[1].strip()
                    break
            _raw_insert(db, hostname=hostname.upper() if hostname else None,
                        serial=serial.upper() if serial else None,
                        source='entra', data={
                'serial_number': serial,
                'os':            device.get('operatingSystem'),
                'last_seen':     device.get('approximateLastSignInDateTime'),
                'meta':          device,
            })
            count += 1
        url = data.get('@odata.nextLink')
    db.commit()
    reconcile(db)
    db.commit()
    _log_ingest(db, 'entra', 'ok', count)
    print(f"[ENTRA] {count} devices imported")
    return count


# ---------------------------------------------------------------------------
# NinjaOne API
# ---------------------------------------------------------------------------

def _ninja_configured():
    return all([os.getenv('NINJA_CLIENT_ID'), os.getenv('NINJA_CLIENT_SECRET'), os.getenv('NINJA_INSTANCE')])

def _ninja_get_token():
    instance      = os.getenv('NINJA_INSTANCE', 'app.ninjarmm.com')
    client_id     = os.getenv('NINJA_CLIENT_ID')
    client_secret = os.getenv('NINJA_CLIENT_SECRET')
    url  = f'https://{instance}/ws/oauth/token'
    resp = requests.post(url, data={
        'grant_type': 'client_credentials', 'client_id': client_id,
        'client_secret': client_secret, 'scope': 'monitoring',
    })
    resp.raise_for_status()
    return resp.json()['access_token']

def ingest_ninja(db):
    instance = os.getenv('NINJA_INSTANCE', 'app.ninjarmm.com')
    token    = _ninja_get_token()
    headers  = {'Authorization': f'Bearer {token}'}
    url      = f'https://{instance}/api/v2/devices-detailed'
    count    = 0
    after    = None
    while True:
        params = {'pageSize': 500}
        if after: params['after'] = after
        resp    = requests.get(url, headers=headers, params=params)
        resp.raise_for_status()
        devices = resp.json()
        if not devices: break
        for device in devices:
            system   = device.get('system', {})
            hostname = system.get('dnsName') or device.get('dnsName') or device.get('displayName', '')
            serial   = system.get('serialNumber')
            _raw_insert(db, hostname=hostname.upper() if hostname else None,
                        serial=serial.upper() if serial else None,
                        source='ninja', data={
                'serial_number': serial,
                'mac_address':   (system.get('macAddresses') or [None])[0],
                'ip_address':    device.get('ipAddress'),
                'os':            system.get('operatingSystem'),
                'model':         system.get('model'),
                'manufacturer':  system.get('manufacturer'),
                'last_seen':     device.get('lastContact'),
                'meta':          device,
            })
            count += 1
        if len(devices) < 500: break
        after = devices[-1].get('id')
    db.commit()
    reconcile(db)
    db.commit()
    _log_ingest(db, 'ninja', 'ok', count)
    print(f"[NINJA] {count} devices imported")
    return count


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def ingest_api(db, source):
    if source == 'entra' and _entra_configured():
        return ingest_entra(db)
    elif source == 'ninja' and _ninja_configured():
        return ingest_ninja(db)
    else:
        raise ValueError(f"Source '{source}' not configured or not API-based.")

def _log_ingest(db, source, status, count, message=''):
    db.execute(
        'INSERT INTO ingest_log (source, status, records, message) VALUES (?,?,?,?)',
        (source, status, count, message)
    )
