import sqlite3
conn = sqlite3.connect('data/devices.db')
rows = conn.execute("""
    SELECT id, hostname, serial_number, in_dell, in_entra, in_ad, in_ninja
    FROM devices
    WHERE hostname IN ('CR-FB-SF01', 'CR-SEC-SF02', 'BVS-ADM-DT02')
""").fetchall()
for r in rows:
    print(r)
conn.close()
