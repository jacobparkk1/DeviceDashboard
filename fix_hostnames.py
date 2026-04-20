import sqlite3

db = sqlite3.connect('data/devices.db')
db.row_factory = sqlite3.Row

bad = db.execute(
    "SELECT id, serial_number, hostname FROM devices WHERE length(hostname) > 60 OR hostname LIKE '{%'"
).fetchall()

print(f'Found {len(bad)} bad rows')

for row in bad:
    fix = f'[SERIAL:{row["serial_number"]}]' if row['serial_number'] else '[UNKNOWN]'
    db.execute('UPDATE devices SET hostname = ? WHERE id = ?', (fix, row['id']))

db.commit()
db.close()
print('Done')
