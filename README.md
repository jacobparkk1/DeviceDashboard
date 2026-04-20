# Device Library Comparator

A Flask dashboard for comparing device inventories across multiple management systems.

## Supported Sources

| Library       | Method | Notes                          |
|---------------|--------|--------------------------------|
| Dell List     | CSV    | Export from Dell asset portal  |
| Active Directory | CSV | Export via PowerShell (see below) |
| Entra ID      | API    | Microsoft Graph - requires app registration |
| NinjaOne      | API    | Requires OAuth client credentials |
| FortiEDR      | Manual | Import via CSV (map hostname col) |
| FortiClient EMS | Manual | Import via CSV (map hostname col) |

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Quick start with sample data

```bash
python seed.py     # loads 10 sample devices
python app.py      # starts on http://localhost:5000
```

### 3. Configure API credentials (optional)

Create a `.env` file or set environment variables:

```bash
# Entra ID / Microsoft Graph
export ENTRA_TENANT_ID=your-tenant-id
export ENTRA_CLIENT_ID=your-client-id
export ENTRA_CLIENT_SECRET=your-client-secret

# NinjaOne RMM
export NINJA_INSTANCE=app.ninjarmm.com
export NINJA_CLIENT_ID=your-client-id
export NINJA_CLIENT_SECRET=your-client-secret
```

For Entra ID, register an app in Azure AD with `Device.Read.All` permission (application, not delegated).

For NinjaOne, create an API application in Administration > Apps > API.

---

## CSV Formats

### Dell List
Export from Dell portal or TechDirect. Expected columns (auto-mapped):
- `Hostname` / `Computer Name` / `Device Name`
- `Serial Number` / `Service Tag`
- `Model`, `Manufacturer`, `Operating System`

### Active Directory
Export via PowerShell:

```powershell
Get-ADComputer -Filter * -Properties Name,OperatingSystem,LastLogonDate |
  Select-Object Name,OperatingSystem,LastLogonDate |
  Export-Csv -Path ad_export.csv -NoTypeInformation
```

Column mapping: `CN` / `Name` → hostname, `OperatingSystem` → os

---

## Features

- **All Devices view** — master list of every device with library membership indicators
- **Library Filter view** — toggle libraries to see devices in any combination
- **Discrepancies view** — toggle 2+ libraries to find devices missing from one or more
- **CSV upload** — drag-and-drop import for Dell and AD lists
- **API sync** — pulls live data from Entra ID and NinjaOne
- **Cross-reference** — devices matched by hostname; serial numbers filled from richest source
- **Search** — filter by hostname, serial number, MAC, or OS

---

## Database

SQLite database at `data/devices.db`. Schema:

```sql
devices (
  id, hostname, serial_number, mac_address, ip_address,
  os, model, manufacturer, last_seen,
  in_dell, in_entra, in_ad, in_ninja, in_fortiedr, in_forticlient,
  meta_dell, meta_entra, meta_ad, meta_ninja, meta_fortiedr, meta_forticlient
)
```

Each `meta_*` column stores the raw JSON from that source for future reference.

---

## Project Structure

```
device-dashboard/
├── app.py           # Flask routes
├── database.py      # DB init + upsert logic
├── ingest.py        # CSV + API ingestion
├── seed.py          # Sample data loader
├── requirements.txt
├── data/
│   ├── devices.db   # SQLite (auto-created)
│   └── sample_*.csv # Example CSVs
├── templates/
│   └── index.html
└── static/
    ├── css/style.css
    └── js/app.js
```
