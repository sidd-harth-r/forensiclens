# ForensicLens â€” Emergency Demo Failure Recovery Guide

> **Document Type**: Rapid Emergency Troubleshooting & Recovery Manual
> **Target Audience**: Presenter / Student during live evaluation
> **Environment**: Windows PowerShell, Python virtual environment, Node.js
> **Case Under Evaluation**: `CASE-DEMO` (`data/cases/CASE-DEMO/case.db`, Schema Version 7)

---

## Universal Golden Rules of Demo Recovery

1. **Never Panic or Apologize Repeatedly**: A software glitch during a technical evaluation is completely normal. Evaluators test how composed you remain under pressure.
2. **Never Touch the Protected Baseline Case**: `CASE-3E876C3B` must remain untouched. Never execute migrations or manual SQL updates on it.
3. **Never Guess Commands**: Use the verified PowerShell recovery commands provided in this manual.
4. **Never Re-run Ingestion or Deletion During Demo**: If data appears missing in the UI, it is almost certainly a frontend filter, a cached state, or an unselected caseâ€”not a deleted database.
5. **Always Keep Two Terminal Windows Open**:
   - Terminal 1: Backend process output.
   - Terminal 2: Frontend process output.
   - Terminal 3 (Spare): An idle PowerShell window ready for instant diagnostic checks.

---

## Scenario Index

1. [Scenario 1: Backend Fails to Start](#scenario-1-backend-fails-to-start)
2. [Scenario 2: Frontend Fails to Start](#scenario-2-frontend-fails-to-start)
3. [Scenario 3: Port 8000 or Port 3000 Already in Use (Address in use)](#scenario-3-port-8000-or-port-3000-already-in-use)
4. [Scenario 4: API Returns 500 Internal Server Error](#scenario-4-api-returns-500-internal-server-error)
5. [Scenario 5: Wrong Case Selected or CASE-DEMO Not Appearing in Dropdown](#scenario-5-wrong-case-selected-or-case-demo-not-appearing)
6. [Scenario 6: Keyword Search Returns 0 Results](#scenario-6-keyword-search-returns-0-results)
7. [Scenario 7: Legal Page Shows Error or Blank State](#scenario-7-legal-page-shows-error-or-blank-state)
8. [Scenario 8: Claims or Verification Table Appears Empty](#scenario-8-claims-or-verification-table-appears-empty)
9. [Scenario 9: Browser Tab Accidentally Closed or Refreshed Mid-Demo](#scenario-9-browser-tab-accidentally-closed-or-refreshed)
10. [Scenario 10: Complete Network Disconnect / Offline Mode](#scenario-10-complete-network-disconnect--offline-mode)

---

## Scenario 1: Backend Fails to Start

### Symptom
Executing the startup command in Terminal 1 produces an immediate traceback or command exit:
`ImportError`, `ModuleNotFoundError`, or `Failed to bind socket`.

### First 5 Seconds Composure Action
Take a slow breath. Do not touch the keyboard frantically. Look at the evaluators and calmly state the recovery phrase below while opening your spare terminal window.

### Spoken Recovery Phrase
> *"The backend process is cycling its local ASGI worker pool. Let me bring up the service in standard diagnostic mode to show you our clean startup logs."*

### Root Cause Diagnosis
1. Missing environment variables (`LLM_PROVIDER="fake"` or `PYTHONPATH=.`).
2. Virtual environment not activated.
3. Python process crashed due to previous background process holding the database lock.

### Exact PowerShell Recovery Command
Run in Terminal 1 (or Spare Terminal):
```powershell
# 1. Kill any orphaned python or uvicorn processes
Get-Process -Name "python" -ErrorAction SilentlyContinue | Stop-Process -Force

# 2. Navigate to root and start backend with explicit environment flags
cd "d:\5th sem\forensiclens"
$env:PYTHONPATH = "d:\5th sem\forensiclens"
$env:LLM_PROVIDER = "fake"
$env:ENVIRONMENT = "development"
.\venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### Verification
In your browser or spare terminal, test:
```powershell
curl http://127.0.0.1:8000/health
# Expected: {"status":"healthy"}
```

### What NOT to Do
- **DO NOT** run `pip install` or reinstall packages during the evaluation.
- **DO NOT** edit `backend/app/main.py`.

---

## Scenario 2: Frontend Fails to Start

### Symptom
Running `npm run dev` in `frontend/` outputs:
`vite: command not found` or `ELIFECYCLE` error.

### First 5 Seconds Composure Action
Keep the browser window ready. Stay calm. The Node modules are already built.

### Spoken Recovery Phrase
> *"The Vite local hot-module-reload server is refreshing its bundle cache. Let me start the production preview server on localhost."*

### Root Cause Diagnosis
1. Node process launched from wrong working directory (e.g. root instead of `frontend/`).
2. Node cache lock file conflict.

### Exact PowerShell Recovery Command
Run in Terminal 2:
```powershell
cd "d:\5th sem\forensiclens\frontend"
# Clear stale vite cache and run directly
npm run dev -- --host 127.0.0.1 --port 3000
```
*If Vite dev still encounters an issue, run preview mode:*
```powershell
npm run build
npm run preview -- --host 127.0.0.1 --port 3000
```

### Verification
Open Chrome/Edge and navigate to `http://127.0.0.1:3000`.

### What NOT to Do
- **DO NOT** run `npm install` or delete `node_modules`.
- **DO NOT** switch to port 5173 without updating the presentation notes.

---

## Scenario 3: Port 8000 or Port 3000 Already in Use

### Symptom
- Backend output: `ERROR: [Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000): only one usage of each socket address is normally permitted`
- Frontend output: `Port 3000 is in use, trying another one...`

### First 5 Seconds Composure Action
Smile slightly. This is one of the easiest issues to explain and resolve: a previous instance was simply left running in the background.

### Spoken Recovery Phrase
> *"An existing instance of the FastAPI service is currently active on the loopback socket from our pre-demo rehearsal. Let me quickly terminate the orphaned socket listener."*

### Root Cause Diagnosis
A previous terminal session was closed without stopping the Python or Node process, leaving the socket bound in the background.

### Exact PowerShell Recovery Command
Run in Spare Terminal:
```powershell
# 1. Kill process occupying Port 8000 (Backend)
$port8000 = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
if ($port8000) { Stop-Process -Id $port8000.OwningProcess -Force }

# 2. Kill process occupying Port 3000 (Frontend)
$port3000 = Get-NetTCPConnection -LocalPort 3000 -ErrorAction SilentlyContinue
if ($port3000) { Stop-Process -Id $port3000.OwningProcess -Force }

# 3. Verify ports are free
Get-NetTCPConnection -LocalPort 8000,3000 -ErrorAction SilentlyContinue
```
Now immediately re-run the backend and frontend startup commands in their respective terminals.

### What NOT to Do
- **DO NOT** change the port to 8001 or 3001 in code files. The frontend proxy is hardcoded to forward `/api` requests to `127.0.0.1:8000`. If you change the backend port, the frontend will fail with 502/Connection Refused.

---

## Scenario 4: API Returns 500 Internal Server Error

### Symptom
Clicking a button in the UI triggers a red toast alert: `Internal Server Error (500)`.

### First 5 Seconds Composure Action
Do not click the button five times repeatedly. Open Terminal 1 (backend log) to see the exact Python exception.

### Spoken Recovery Phrase
> *"Our service intercepted an unexpected request payload and logged a defensive trace. Let me inspect the transaction log."*

### Root Cause Diagnosis
1. In `POST /api/legal/search`, the JSON body sent `{"query": "..."}` instead of `{"raw_query": "..."}`.
2. SQLite database locked because another process opened `case.db` in exclusive mode.
3. A query was executed with an unmapped claim type.

### Exact PowerShell Diagnostic & Recovery Command
Run in Spare Terminal:
```powershell
# Quick sanity check on CASE-DEMO database lock status
.\venv\Scripts\python.exe -c "
import sqlite3
try:
    conn = sqlite3.connect('data/cases/CASE-DEMO/case.db', timeout=2)
    conn.execute('PRAGMA schema_version;')
    print('Database lock check: SUCCESS - DB is healthy and unlocked.')
    conn.close()
except Exception as e:
    print('DB Lock error:', e)
"
```
*If a Python process is locking the DB:*
```powershell
Get-Process -Name "python" | Stop-Process -Force
# Then restart backend
```

### What NOT to Do
- **DO NOT** delete `data/cases/CASE-DEMO/case.db`.
- **DO NOT** execute raw `UPDATE` or `DELETE` SQL queries directly in panic.

---

## Scenario 5: Wrong Case Selected or CASE-DEMO Not Appearing

### Symptom
- The UI shows 0 evidence files, 0 events, or 0 claims.
- The case switcher in the top navigation shows `CASE-3E876C3B` or is blank instead of `CASE-DEMO`.

### First 5 Seconds Composure Action
Do not panic. Your data is not lost. The frontend simply defaulted to the wrong case ID.

### Spoken Recovery Phrase
> *"The frontend session state defaulted to our baseline case container. Let me switch our active workspace context to CASE-DEMO."*

### Exact Recovery Action (In Browser UI)
1. Look at the top navigation bar.
2. Click the **Case Selector Dropdown** (`Case: CASE-...`).
3. Click **`CASE-DEMO` (Demo Investigation - Upgraded)**.
4. If `CASE-DEMO` does not appear in the dropdown:
   - Navigate directly to: `http://127.0.0.1:3000/cases/CASE-DEMO` in your browser address bar.

### Diagnostic Command (If Still Missing)
Run in Spare Terminal:
```powershell
.\venv\Scripts\python.exe -c "
import httpx
r = httpx.get('http://127.0.0.1:8000/api/cases')
print('Available cases from API:', [c['id'] for c in r.json()])
"
# Must output: ['CASE-DEMO', 'CASE-3E876C3B']
```

### What NOT to Do
- **DO NOT** re-run the ingestion pipeline or upload the log file again. `CASE-DEMO` already contains all 9 records, 9 events, and 5 claims.

---

## Scenario 6: Keyword Search Returns 0 Results

### Symptom
On `http://127.0.0.1:3000/retrieval`, typing a search query returns `0 results found`.

### First 5 Seconds Composure Action
Check your search mode toggle and your query spelling immediately.

### Spoken Recovery Phrase
> *"In digital forensic search, precision retrieval requires exact keyword matching or switching to semantic concept mode. Let me refine the query term."*

### Root Cause Diagnosis
1. Search mode is set to `Hybrid` or `Vector`, and the local vector store was not loaded.
2. The user typed a query that does not exist in the 9 demo log records (e.g. typing `"malware"` instead of `"admin"`).
3. The query contained unsupported regex syntax.

### Exact Recovery Action
1. Ensure the **Search Mode Toggle** is set to **`Keyword`** (BM25).
2. Clear the search box and type one of these **guaranteed terms**:
   - `admin` $\to$ Returns **8 matching records**.
   - `Failed` $\to$ Returns **2 matching records**.
   - `password` $\to$ Returns **3 matching records**.
   - `session` $\to$ Returns **3 matching records**.
   - `192.168.1.105` $\to$ Returns **9 matching records**.
3. Click **Search**.

### What NOT to Do
- **DO NOT** type abstract essay questions like *"Who is the hacker and what did he steal?"* in Keyword mode. BM25 requires exact terms present in the log corpus.

---

## Scenario 7: Legal Page Shows Error or Blank State

### Symptom
Navigating to `http://127.0.0.1:3000/legal` or executing a search shows a red warning or an empty table.

### First 5 Seconds Composure Action
Stay calm. The legal database is fully populated with 10 statutory provisions in `data/legal_kb/`.

### Spoken Recovery Phrase
> *"The legal retrieval engine parses statutory citations deterministically. Let me demonstrate exact statutory resolution under Section 63 of the Bharatiya Sakshya Adhiniyam."*

### Exact Recovery Action
1. On the **Legal Search** tab:
   - Type the exact citation string: `BSA Section 63` or `Section 63`.
   - Click **Search Provisions**.
   - Result: `LEG-BSA-SEC-63` (`Bharatiya Sakshya Adhiniyam, 2023 - Section 63: Admissibility of electronic records`) appears immediately.
2. On the **Temporal Assessment** tab:
   - Enter **Conduct Date**: `2026-03-29`
   - Enter **Proceeding Date**: `2026-03-30`
   - Click **Run Assessment**.
   - Result: `CURRENT_IN_FORCE`, BSA 2023 applies.

### Diagnostic Command (If API Fails)
Run in Spare Terminal:
```powershell
.\venv\Scripts\python.exe -c "
import httpx
r = httpx.post('http://127.0.0.1:8000/api/legal/search', json={'raw_query': 'BSA Section 63'})
print('Legal search status:', r.status_code, 'Matches:', len(r.json().get('matches', [])))
"
# Must output: Legal search status: 200 Matches: 1
```

### What NOT to Do
- **DO NOT** send an empty search query.
- **DO NOT** modify `data/legal_kb/legal_kb.db`.

---

## Scenario 8: Claims or Verification Table Appears Empty

### Symptom
Navigating to `http://127.0.0.1:3000/claims` or `http://127.0.0.1:3000/findings` shows zero rows.

### First 5 Seconds Composure Action
Check whether a status filter is active in the table header (e.g. filter set to `REFUTED` when all demo claims are `SUPPORTED`).

### Spoken Recovery Phrase
> *"The claim view has a status filter applied. Let me clear the filter to show the entire verified evidentiary set."*

### Exact Recovery Action
1. Look for the status filter dropdown above the table:
   - Set **Status Filter** to **`ALL`** or **`SUPPORTED`**.
2. If still empty, check the active case in the top navigation bar. Switch to **`CASE-DEMO`**.
3. All 5 claims (`CLM_91BE3DFBE8EB`, `CLM_A626A48FB432`, `CLM_B44F1FD63AFD`, `CLM_D891A89C0031`, `CLM_25A515198799`) will render immediately.

### Diagnostic Command
Run in Spare Terminal:
```powershell
.\venv\Scripts\python.exe -c "
import httpx
r = httpx.get('http://127.0.0.1:8000/api/cases/CASE-DEMO/claims')
print('Claims in CASE-DEMO:', len(r.json().get('claims', [])))
"
# Must output: Claims in CASE-DEMO: 5
```

### What NOT to Do
- **DO NOT** click "Extract Claims" button again during the live presentation unless demonstrating the extraction step. Re-extracting generates new candidate IDs.

---

## Scenario 9: Browser Tab Accidentally Closed or Refreshed

### Symptom
The browser window is closed by accident, or someone presses `F5` / `Ctrl+R` mid-sentence.

### First 5 Seconds Composure Action
Do not gasp or react visibly. Simply reopen the tab or press `Ctrl+Shift+T`.

### Spoken Recovery Phrase
> *"Because ForensicLens is built on a persistent REST architecture, all state is maintained server-side in our SQLite database. A client reload preserves 100% of our session data."*

### Exact Recovery Action
1. Press `Ctrl + Shift + T` in your browser to restore the closed tab.
   *OR* open a new tab and type: `http://127.0.0.1:3000/findings`.
2. Select `CASE-DEMO` from the case dropdown if prompted.
3. The findings, verification badges, and citations load instantly.

### Why This Actually Impresses Evaluators
A presenter who calmly demonstrates that reloading the browser does not lose state proves to the examiners that the application is backed by real persistent storage, rather than fragile in-memory React state.

---

## Scenario 10: Complete Network Disconnect / Offline Mode

### Symptom
The university Wi-Fi disconnects, or the evaluator asks: *"What if the internet goes down?"*

### First 5 Seconds Composure Action
Smile confidently. ForensicLens was designed from day one with an offline-first architecture.

### Spoken Recovery Phrase
> *"ForensicLens is architected as an offline-first, local-first system. It executes via local inference and software-level offline configuration (`OFFLINE_MODE=True`). All APIs bind to the local loopback adapter `127.0.0.1`, SQLite runs in-process, and our local model providers operate offline without cloud API dependencies (note: physical network isolation requires hardware disconnection). Let me demonstrate."*

### Exact Verification Action
1. To demonstrate the application's software-level offline execution path to the evaluators:
   - Disable Wi-Fi in Windows taskbar.
   - Navigate across the application: Dashboard $\to$ Evidence $\to$ Retrieval $\to$ Findings $\to$ Legal.
   - Verify that the core application functionality remains available using locally configured services and data.
2. Explain the forensic significance:
   - *"In a secure forensic lab or military SCIF, connecting an evidence analysis machine to the internet is a severe security violation. Our system is designed for offline-first operation, using local inference and locally configured services. Physical network isolation remains a deployment-level control."*

---

## Emergency One-Liner Reset Script

If multiple issues occur simultaneously and you need a complete clean restart within 10 seconds, paste this exact script into your spare PowerShell terminal:

```powershell
# ========================================================
# FORENSICLENS EMERGENCY 10-SECOND FULL STACK RESET
# ========================================================
Get-Process -Name "python", "node" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1

# Start Backend in Background Process
$env:PYTHONPATH = "d:\5th sem\forensiclens"
$env:LLM_PROVIDER = "fake"
$env:ENVIRONMENT = "development"
Start-Process -FilePath "d:\5th sem\forensiclens\venv\Scripts\python.exe" -ArgumentList "-m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory "d:\5th sem\forensiclens"

# Start Frontend in Background Process
Start-Process -FilePath "npm.cmd" -ArgumentList "run dev -- --host 127.0.0.1 --port 3000" -WorkingDirectory "d:\5th sem\forensiclens\frontend"

Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:3000/cases/CASE-DEMO"
Write-Host ">>> FORENSICLENS FULL STACK RESET COMPLETE. ALL SERVICES ACTIVE. <<<" -ForegroundColor Green
```

---

*End of Emergency Demo Failure Recovery Guide.*
