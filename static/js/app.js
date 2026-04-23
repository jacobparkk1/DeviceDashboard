const LIBRARIES = ['dell','entra','ad','ninja','fortiedr','forticlient'];
const LIB_LABELS = {
    dell:        'Dell List',
    entra:       'Entra ID',
    ad:          'Active Directory',
    ninja:       'NinjaOne',
    fortiedr:    'FortiEDR',
    forticlient: 'FortiClient EMS',
};
const LIB_TAGS = {
    dell: 'CSV', entra: 'API', ad: 'CSV',
    ninja: 'API', fortiedr: 'Manual', forticlient: 'Manual',
};

let currentView     = 'devices';
let allDevices      = [];
let filteredDevices = [];
let selectedLibs    = [];
let sortCol         = 'hostname';
let sortDir         = 1;
let importLibrary   = null;
let selectedFile    = null;
let selectedRow     = null;
let shipDateYears   = 3;
let shipDateMode    = 'all';  // 'all', 'under', 'over'
let discrepancyMode = 'vs-db'; // 'vs-db' or 'vs-selected'

document.addEventListener('DOMContentLoaded', () => {
    // Restore filter state if returning from device page
    const savedView     = sessionStorage.getItem('dlc_view');
    const savedLibs     = sessionStorage.getItem('dlc_libs');
    const savedSearch   = sessionStorage.getItem('dlc_search');
    const savedSortCol  = sessionStorage.getItem('dlc_sort_col');
    const savedSortDir  = sessionStorage.getItem('dlc_sort_dir');
    const savedShipMode = sessionStorage.getItem('dlc_ship_mode');
    const savedShipYrs  = sessionStorage.getItem('dlc_ship_yrs');

    if (savedView) {
        currentView   = savedView;
        sortCol       = savedSortCol  || 'hostname';
        sortDir       = parseInt(savedSortDir) || 1;
        shipDateMode  = savedShipMode || 'all';
        shipDateYears = parseInt(savedShipYrs) || 3;

        // Restore nav button
        document.querySelectorAll('.nav-btn').forEach(b => {
            b.classList.toggle('active', b.dataset.view === currentView);
        });

        // Restore library toggles
        if (savedLibs) {
            selectedLibs = savedLibs.split(',').filter(Boolean);
            selectedLibs.forEach(lib => {
                const cb = document.querySelector(`.lib-toggle input[value="${lib}"]`);
                if (cb) cb.checked = true;
            });
        }

        // Restore search box
        if (savedSearch) {
            document.getElementById('search-box').value = savedSearch;
        }

        // Restore ship date controls
        const modeEl = document.getElementById('ship-date-mode');
        if (modeEl) {
            modeEl.value = shipDateMode;
            const yearsWrap = document.getElementById('ship-filter-years-wrap');
            if (yearsWrap) yearsWrap.style.display = shipDateMode === 'all' ? 'none' : 'flex';
            const yrsEl = document.getElementById('ship-date-years');
            if (yrsEl) yrsEl.value = shipDateYears;
        }

        // Show/hide disc-mode-group and restore header text
        const discGroup = document.getElementById('disc-mode-group');
        if (discGroup) discGroup.style.display = currentView === 'discrepancies' ? 'block' : 'none';
        updateViewSubtitle();

        // Clear saved state so fresh visits start clean
        sessionStorage.removeItem('dlc_view');
        sessionStorage.removeItem('dlc_libs');
        sessionStorage.removeItem('dlc_search');
        sessionStorage.removeItem('dlc_sort_col');
        sessionStorage.removeItem('dlc_sort_dir');
        sessionStorage.removeItem('dlc_ship_mode');
        sessionStorage.removeItem('dlc_ship_yrs');
    }

    loadStats();
    loadView();
    setInterval(loadStats, 30000);

    const dz = document.getElementById('drop-zone');
    dz.addEventListener('dragover',  e => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', e => {
        e.preventDefault();
        dz.classList.remove('dragover');
        const file = e.dataTransfer.files[0];
        if (file) setSelectedFile(file);
    });
});

// ── View Management ───────────────────────────────────────

function setView(view) {
    currentView = view;
    document.querySelectorAll('.nav-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.view === view);
    });

    const discGroup = document.getElementById('disc-mode-group');
    if (discGroup) discGroup.style.display = view === 'discrepancies' ? 'block' : 'none';

    updateViewSubtitle();
    closeDetail();
    loadView();
}

function setDiscMode(mode) {
    discrepancyMode = mode;
    document.getElementById('disc-btn-vs-db').classList.toggle('active', mode === 'vs-db');
    document.getElementById('disc-btn-vs-selected').classList.toggle('active', mode === 'vs-selected');
    updateViewSubtitle();
    loadView();
}

function updateViewSubtitle() {
    const titles = {
        devices: ['Devices', 'All devices - toggle libraries to show only devices present in all selected'],
    };
    if (currentView === 'discrepancies') {
        const sub = discrepancyMode === 'vs-selected'
            ? 'Devices in at least one selected library but missing from another'
            : 'Devices missing from one or more selected libraries (vs. whole DB)';
        document.getElementById('view-title').textContent = 'Discrepancies';
        document.getElementById('view-sub').textContent   = sub;
    } else {
        document.getElementById('view-title').textContent = titles[currentView][0];
        document.getElementById('view-sub').textContent   = titles[currentView][1];
    }
}

function loadView() {
    if (currentView === 'devices') {
        if (selectedLibs.length === 0) {
            fetchAndRender('/api/devices', false);
        } else {
            fetchAndRender('/api/devices/filter?libs=' + selectedLibs.join(','), false);
        }
    } else if (currentView === 'discrepancies') {
        if (discrepancyMode === 'vs-selected') {
            // Cross-compare mode requires 2+ libraries selected
            if (selectedLibs.length < 2) {
                renderDevices([]);
                toast('Select 2+ libraries to compare discrepancies', 'info');
                return;
            }
            fetchAndRender('/api/discrepancies/cross?libs=' + selectedLibs.join(','), true);
        } else {
            // vs-db mode: works with any number of selected libs (including 0 = whole DB)
            const endpoint = selectedLibs.length === 0
                ? '/api/discrepancies'
                : '/api/discrepancies?libs=' + selectedLibs.join(',');
            fetchAndRender(endpoint, true);
        }
    }
}

function fetchAndRender(url, warnMode) {
    setLoading();
    fetch(url)
        .then(r => r.json())
        .then(data => {
            allDevices = data;
            applySearch(warnMode);
        })
        .catch(e => {
            console.error(e);
            toast('Failed to load devices', 'err');
            document.getElementById('device-tbody').innerHTML =
                '<tr class="loading-row"><td colspan="9">Error loading data.</td></tr>';
        });
}

// ── Library Toggles ───────────────────────────────────────

function onLibToggle() {
    selectedLibs = Array.from(
        document.querySelectorAll('.lib-toggle input:checked')
    ).map(cb => cb.value);
    loadView();
}

// ── Ship Date Filter ─────────────────────────────────────

function onShipDateFilter() {
    shipDateMode  = document.getElementById('ship-date-mode').value;
    shipDateYears = parseInt(document.getElementById('ship-date-years').value) || 3;
    const yearsWrap = document.getElementById('ship-filter-years-wrap');
    yearsWrap.style.display = (shipDateMode === 'all') ? 'none' : 'flex';
    applySearch(currentView === 'discrepancies');
}

// ── Search ────────────────────────────────────────────────

function onSearch() {
    applySearch(currentView === 'discrepancies');
}

function applySearch(warnMode) {
    const q = document.getElementById('search-box').value.toLowerCase().trim();
    let base = allDevices;

    // Apply ship date filter
    if (shipDateMode !== 'all') {
        const cutoff = new Date();
        cutoff.setFullYear(cutoff.getFullYear() - shipDateYears);
        base = base.filter(d => {
            const meta = _parseDellMeta(d);
            const shipStr = meta['Ship Date'] || '';
            if (!shipStr) return false;
            const shipDate = new Date(shipStr);
            if (isNaN(shipDate)) return false;
            return shipDateMode === 'under' ? shipDate >= cutoff : shipDate < cutoff;
        });
    }

    filteredDevices = q
        ? base.filter(d =>
            (d.hostname      || '').toLowerCase().includes(q) ||
            (d.serial_number || '').toLowerCase().includes(q) ||
            (d.mac_address   || '').toLowerCase().includes(q) ||
            (d.os            || '').toLowerCase().includes(q)
          )
        : base.slice();
    sortDevices();
    renderDevices(filteredDevices, warnMode);
}

// ── Sorting ───────────────────────────────────────────────

function sortBy(col) {
    if (sortCol === col) { sortDir *= -1; } else { sortCol = col; sortDir = 1; }
    sortDevices();
    renderDevices(filteredDevices, currentView === 'discrepancies');
}

function sortDevices() {
    filteredDevices.sort((a, b) => {
        let av, bv;
        if (sortCol === 'ship_date') {
            // Parse to real date for correct chronological sort
            const toTs = s => {
                if (!s) return 0;
                const d = new Date(s);
                return isNaN(d) ? 0 : d.getTime();
            };
            av = toTs(_parseDellMeta(a)['Ship Date']);
            bv = toTs(_parseDellMeta(b)['Ship Date']);
            return av < bv ? -sortDir : av > bv ? sortDir : 0;
        } else if (sortCol === 'location') {
            const getloc = d => {
                if (!d.meta_ninja || d.meta_ninja === '{}') return '';
                try { return JSON.parse(d.meta_ninja)['Location'] || ''; } catch(e) { return ''; }
            };
            av = getloc(a).toLowerCase();
            bv = getloc(b).toLowerCase();
        } else {
            av = (a[sortCol] || '').toString().toLowerCase();
            bv = (b[sortCol] || '').toString().toLowerCase();
        }
        return av < bv ? -sortDir : av > bv ? sortDir : 0;
    });
}

// ── Render Table ──────────────────────────────────────────

function renderDevices(devices, warnMode) {
    const tbody = document.getElementById('device-tbody');
    document.getElementById('device-count').textContent =
        devices.length + ' device' + (devices.length !== 1 ? 's' : '');

    if (devices.length === 0) {
        tbody.innerHTML = '<tr class="loading-row"><td colspan="9">No devices found.</td></tr>';
        return;
    }

    const rows = devices.map(d => {
        const isIncomplete = warnMode && selectedLibs.some(lib => !d[lib]);
        const rowClass = isIncomplete ? 'row-warn' : '';

        const libCols = LIBRARIES.map(lib => {
            const present = d[lib];
            let dotClass = present ? 'dot-yes' : 'dot-warn';
            return '<td><div class="lib-dot"><div class="' + dotClass + '" title="' + (present ? 'Present' : 'Missing') + '"></div></div></td>';
        }).join('');

        const serial = d.serial_number
            ? esc(d.serial_number)
            : '<span style="color:var(--text-dim)">-</span>';
        const os = d.os
            ? esc(abbreviateOS(d.os))
            : '<span style="color:var(--text-dim)">-</span>';

        // Extract Dell-specific fields from meta_dell
        const dellMeta  = _parseDellMeta(d);
        const prodDesc  = dellMeta['Product Description'] || d.model || '';
        const prodLob   = dellMeta['Product LOB'] || '';
        const shipDate  = dellMeta['Ship Date'] || '';
        const model = prodDesc
            ? '<span title="LOB: ' + esc(prodLob) + '">' + esc(prodDesc) + '</span>'
            : '<span style="color:var(--text-dim)">-</span>';
        const shipCell = shipDate
            ? esc(shipDate)
            : '<span style="color:var(--text-dim)">-</span>';

        // Clean display hostname — never show JSON blobs
        let displayHostname = d.hostname || '';
        if (displayHostname.startsWith('{') || displayHostname.startsWith('[SERIAL:') || displayHostname.length > 60) {
            displayHostname = d.serial_number ? '[' + d.serial_number + ']' : '[Unknown]';
        }

        // Pull location from NinjaOne meta
        let location = '';
        if (d.meta_ninja && d.meta_ninja !== '{}') {
            try {
                const nm = JSON.parse(d.meta_ninja);
                location = nm['Location'] || nm['location'] || '';
            } catch(e) {}
        }
        const locationCell = location
            ? esc(location)
            : '<span style="color:var(--text-dim)">-</span>';

        // Wrap only the text content in a clickable span — not the whole cell
        const cl = (text, fallback) => {
            if (!text || text === '<span style="color:var(--text-dim)">-</span>') {
                return '<span style="color:var(--text-dim)">-</span>';
            }
            return '<span class="cell-link" onclick="selectDevice(' + d.id + ')">' + text + '</span>';
        };

        return '<tr class="' + rowClass + '" data-id="' + d.id + '">' +
            '<td class="hostname-cell">' + cl(esc(displayHostname)) + '</td>' +
            '<td class="serial-cell">'  + cl(esc(d.serial_number || '')) + '</td>' +
            '<td class="os-cell">'      + cl(prodDesc ? esc(prodDesc) : '') + '</td>' +
            '<td class="os-cell">'      + cl(location ? esc(location) : '') + '</td>' +
            '<td class="ship-cell">'    + cl(shipDate ? esc(shipDate) : '') + '</td>' +
            libCols +
        '</tr>';
    });

    tbody.innerHTML = rows.join('');
}

function setLoading() {
    document.getElementById('device-tbody').innerHTML =
        '<tr class="loading-row"><td colspan="9">Loading...</td></tr>';
    document.getElementById('device-count').textContent = '...';
}

// ── Device Detail Panel ───────────────────────────────────

function selectDevice(id) {
    // Save current filter state before navigating
    sessionStorage.setItem('dlc_view',      currentView);
    sessionStorage.setItem('dlc_libs',      selectedLibs.join(','));
    sessionStorage.setItem('dlc_search',    document.getElementById('search-box').value);
    sessionStorage.setItem('dlc_sort_col',  sortCol);
    sessionStorage.setItem('dlc_sort_dir',  sortDir);
    sessionStorage.setItem('dlc_ship_mode', shipDateMode);
    sessionStorage.setItem('dlc_ship_yrs',  shipDateYears);
    window.location.href = '/device/' + id;
}

function exportCSV() {
    if (!filteredDevices.length) return;

    const LIBS = ['dell','entra','ad','ninja','fortiedr','forticlient'];
    const LIB_NAMES = {
        dell:'Dell', entra:'Entra ID', ad:'Active Directory',
        ninja:'NinjaOne', fortiedr:'FortiEDR', forticlient:'FortiClient EMS'
    };

    const headers = [
        'Hostname', 'Serial Number', 'Model / Description',
        'Product LOB', 'Location', 'Ship Date',
        'Dell', 'Entra ID', 'Active Directory',
        'NinjaOne', 'FortiEDR', 'FortiClient EMS'
    ];

    const rows = filteredDevices.map(d => {
        const meta = _parseDellMeta(d);
        let hn = d.hostname || '';
        if (hn.startsWith('{') || hn.length > 60) hn = d.serial_number ? '[' + d.serial_number + ']' : '[Unknown]';
        let location = '';
        if (d.meta_ninja && d.meta_ninja !== '{}') {
            try { location = JSON.parse(d.meta_ninja)['Location'] || ''; } catch(e) {}
        }
        return [
            hn,
            d.serial_number || '',
            meta['Product Description'] || d.model || '',
            meta['Product LOB'] || '',
            location,
            meta['Ship Date'] || '',
            ...LIBS.map(lib => d[lib] ? 'Yes' : 'No')
        ];
    });

    const csv = [headers, ...rows]
        .map(row => row.map(cell => {
            const s = String(cell).replace(/"/g, '""');
            return (s.includes(',') || s.includes('"') || s.includes('\n')) ? '"' + s + '"' : s;
        }).join(','))
        .join('\n');

    const blob = new Blob([csv], { type: 'text/csv' });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href     = url;
    a.download = 'devices_export.csv';
    a.click();
    URL.revokeObjectURL(url);
}

function renderDetailPanel(device) {
    const body = document.getElementById('detail-body');

    const sections = LIBRARIES.map(lib => {
        const present = device[lib];
        const meta = device['meta_' + lib];
        let metaObj = {};
        if (meta && meta !== '{}') {
            try { metaObj = JSON.parse(meta); } catch(e) {}
        }

        // Build rows from meta fields, falling back to top-level device fields
        const rows = buildLibRows(lib, device, metaObj);

        const badgeClass = present ? 'present' : 'absent';
        const badgeText  = present ? 'Present' : 'Not Found';

        let tableHtml = '';
        if (present && rows.length > 0) {
            tableHtml = '<table class="lib-detail-table">' +
                rows.map(r => '<tr><td>' + esc(r[0]) + '</td><td>' + esc(r[1] || '-') + '</td></tr>').join('') +
                '</table>';
        } else if (present) {
            tableHtml = '<div class="lib-absent-msg">Present in library - no additional metadata stored.</div>';
        } else {
            tableHtml = '<div class="lib-absent-msg">This device was not found in ' + LIB_LABELS[lib] + '.</div>';
        }

        return '<div class="lib-section">' +
            '<div class="lib-section-header">' +
                '<span class="lib-section-name">' + LIB_LABELS[lib] + '</span>' +
                '<span class="lib-section-badge ' + badgeClass + '">' + badgeText + '</span>' +
            '</div>' +
            tableHtml +
        '</div>';
    });

    body.innerHTML = sections.join('');
}

function buildLibRows(lib, device, meta) {
    // Returns array of [label, value] pairs relevant to this library
    const rows = [];

    const add = (label, val) => {
        if (val && val !== '{}') rows.push([label, val]);
    };

    // Common fields always shown if available
    add('Hostname',      device.hostname);
    add('Serial Number', device.serial_number);
    add('OS',            device.os);
    add('Model',         device.model);
    add('MAC Address',   device.mac_address);
    add('IP Address',    device.ip_address);
    add('Last Seen',     device.last_seen);

    // Library-specific fields from raw metadata
    if (Object.keys(meta).length > 0) {
        // Skip fields already shown above
        const skip = new Set([
            'hostname','computername','computer name','name','cn','device name','devicename',
            'serial number','serialnumber','serial','service tag','servicetag',
            'mac address','macaddress','mac',
            'ip address','ipaddress','ip',
            'operating system','os','operatingsystem',
            'model','manufacturer','make',
            'last seen','lastseen','last contact','last sync',
        ]);
        for (const [k, v] of Object.entries(meta)) {
            if (!skip.has(k.toLowerCase()) && v && typeof v === 'string') {
                rows.push([k, v]);
            }
        }
    }

    return rows;
}

function closeDetail() {
    document.getElementById('detail-panel').classList.remove('open');
    document.getElementById('detail-body').innerHTML =
        '<div class="detail-placeholder">Click any row in the table to view that device\'s data from each library it belongs to.</div>';
    document.getElementById('detail-hostname').textContent = 'No device selected';
    document.getElementById('detail-sub').textContent = 'Click a row to view library details';
    if (selectedRow) { selectedRow.classList.remove('selected'); selectedRow = null; }
}

// ── Stats ─────────────────────────────────────────────────

function loadStats() {
    fetch('/api/stats')
        .then(r => r.json())
        .then(data => {
            document.getElementById('stat-total').textContent    = data.total;
            document.getElementById('stat-complete').textContent = data.in_all_libraries;
            document.getElementById('stat-incomplete').textContent = data.total - data.in_all_libraries;
            LIBRARIES.forEach(lib => {
                const el = document.getElementById('count-' + lib);
                if (el) el.textContent = data.library_counts[lib] || 0;
            });
        })
        .catch(e => console.warn('Stats fetch failed', e));
}

// ── Import ────────────────────────────────────────────────

function showImport(library) {
    importLibrary = library;
    selectedFile  = null;
    document.getElementById('modal-title').textContent   = 'Import ' + library.toUpperCase() + ' CSV';
    document.getElementById('import-status').textContent = '';
    document.getElementById('import-status').className   = 'import-status';
    document.getElementById('import-btn').disabled       = true;
    document.getElementById('csv-file-input').value      = '';
    document.getElementById('drop-zone').querySelector('div:nth-child(2)').textContent = 'Drop CSV here or click to browse';
    document.getElementById('import-modal').classList.add('open');
}

function onFileSelect() {
    const input = document.getElementById('csv-file-input');
    if (input.files[0]) setSelectedFile(input.files[0]);
}

function setSelectedFile(file) {
    selectedFile = file;
    document.getElementById('drop-zone').querySelector('div:nth-child(2)').textContent = 'Selected: ' + file.name;
    document.getElementById('import-btn').disabled = false;
    document.getElementById('import-status').textContent = '';
}

function closeModal(e) {
    if (e.target.id === 'import-modal') {
        document.getElementById('import-modal').classList.remove('open');
    }
}

function doImport() {
    if (!selectedFile || !importLibrary) return;
    const statusEl = document.getElementById('import-status');
    statusEl.className   = 'import-status';
    statusEl.textContent = 'Uploading...';

    const fd = new FormData();
    fd.append('library', importLibrary);
    fd.append('file', selectedFile);

    fetch('/api/ingest/csv', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(data => {
            if (data.status === 'ok') {
                statusEl.className   = 'import-status ok';
                statusEl.textContent = data.message;
                toast(data.message, 'ok');
                loadStats();
                loadView();
            } else {
                statusEl.className   = 'import-status err';
                statusEl.textContent = data.message;
            }
        })
        .catch(() => {
            statusEl.className   = 'import-status err';
            statusEl.textContent = 'Upload failed.';
        });
}

function triggerApiSync() {
    toast('Syncing APIs...', 'info');
    fetch('/api/ingest', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            toast(data.message, data.status === 'ok' ? 'ok' : 'err');
            if (data.status === 'ok') { loadStats(); loadView(); }
        })
        .catch(() => toast('Sync failed', 'err'));
}

// ── Toast ─────────────────────────────────────────────────

let toastTimer = null;
function toast(msg, type) {
    type = type || 'ok';
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.className   = 'toast toast-' + type + ' show';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 3000);
}

// ── Helpers ───────────────────────────────────────────────

function _parseDellMeta(d) {
    if (!d.meta_dell || d.meta_dell === '{}') return {};
    try { return JSON.parse(d.meta_dell); } catch(e) { return {}; }
}

function esc(str) {
    if (!str) return '';
    return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function abbreviateOS(os) {
    if (!os) return '';
    return os
        .replace('Microsoft Windows ', 'Win ')
        .replace('Windows Server ', 'WS ')
        .replace('macOS ', 'macOS ');
}
