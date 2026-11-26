# ForensicLens â€” Demo Quick Reference Desk Cheat Sheet

> **Print or Keep Open on Second Screen during Evaluation**
> **Target Case**: `CASE-DEMO` | **Backend**: `127.0.0.1:8000` | **Frontend**: `127.0.0.1:3000`

---

## 1. Startup Commands (Run in 2 Separate PowerShell Windows)

### Terminal 1 â€” Backend (FastAPI + Python venv)
```powershell
cd "d:\5th sem\forensiclens"
$env:PYTHONPATH = "d:\5th sem\forensiclens"
$env:LLM_PROVIDER = "fake"
$env:ENVIRONMENT = "development"
.\venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
*Health Check*: `curl http://127.0.0.1:8000/health` $\to$ `{"status":"healthy"}`

### Terminal 2 â€” Frontend (Vite + React)
```powershell
cd "d:\5th sem\forensiclens\frontend"
npm run dev -- --host 127.0.0.1 --port 3000
```
*Browser URL*: Open `http://127.0.0.1:3000`

---

## 2. 15-Minute Live Timing Breakdown

| Time | Section | Page URL | Core Message to Deliver |
| :--- | :--- | :--- | :--- |
| **0:00 - 1:30** | Opening & Case Setup | `/cases` $\to$ `/cases/CASE-DEMO` | "ForensicLens bridges raw logs and court-admissible legal findings." |
| **1:30 - 3:00** | Dashboard Overview | `/cases/CASE-DEMO` | "9 raw records, 9 events, 5 sessions, 5 verified findings." |
| **3:00 - 4:30** | Evidence Vault | `/cases/CASE-DEMO/evidence` | "SHA-256 hash `735b00c1...` guarantees bit-level integrity." |
| **4:30 - 6:00** | Event Normalization | `/cases/CASE-DEMO/events` | "ISO-8601 UTC timestamps, normalized actions, unparseable retention." |
| **6:00 - 8:00** | Keyword Retrieval | `/cases/CASE-DEMO/retrieval` | "Search `admin` in Keyword mode (BM25) $\to$ 8 exact matches." |
| **8:00 - 10:00** | Claim Extraction | `/cases/CASE-DEMO/investigation` | "Structured Pydantic schema; LLM treated as unverified hypothesis." |
| **10:00 - 12:00** | Deterministic Verification | `/cases/CASE-DEMO/claims` | "Parameterized SQL, read-only DB connection, 4-state engine." |
| **12:00 - 13:30** | Verified Findings | `/cases/CASE-DEMO/findings` | "100% cited provenance back to original raw log line numbers." |
| **13:30 - 14:30** | Legal Knowledge Base | `/legal` | "BSA 2023 Sec 63 vs IEA Sec 65B; BNSS Sec 531 savings clause." |
| **14:30 - 15:00** | Closing Summary | Screen on Findings | "Dual-engine architecture: AI proposes, deterministic code proves." |

---

## 3. Guaranteed Golden Path Clicks & Search Inputs

| Step | Page | Action / Click | Input to Type | Expected Result |
| :---: | :--- | :--- | :--- | :--- |
| **1** | Top Nav | Select Case Dropdown | Select `CASE-DEMO` | Workspace switches to `CASE-DEMO` |
| **2** | `/retrieval` | Select `Keyword` radio | `admin` | **8 records returned** with BM25 scores |
| **3** | `/retrieval` | Click Record row | â€” | Raw log text and byte offset displayed |
| **4** | `/claims` | Click row `CLM_91BE3DFBE8EB` | â€” | Executed SQL, status `SUPPORTED`, confidence `1.00` |
| **5** | `/findings` | Click citation pill | â€” | Line 1 raw text preview rendered |
| **6** | `/legal` | Legal Search tab | `BSA Section 63` | `LEG-BSA-SEC-63` displayed with 5 elements |
| **7** | `/legal` | Temporal Assessment tab | Conduct: `2026-03-29`<br>Proceeding: `2026-03-30` | `CURRENT_IN_FORCE`, BSA 2023 applies |

---

## 4. Key Numbers to Know by Heart

- **Target Demo Case ID**: `CASE-DEMO`
- **Protected Baseline Case ID**: `CASE-3E876C3B` (Read-only, untouched, SHA-256: `f348e20ca27e...`)
- **CASE-DEMO Schema Version**: `7` (SQLite, includes Migration 007 tables)
- **CASE-DEMO DB Size**: `540,672 bytes` (~528 KB)
- **Evidence File**: `forensiclens_demo_auth.log` (`EV_EE8FB79900D34580`)
- **Evidence File Size**: `994 bytes`
- **Evidence SHA-256 Digest**: `735b00c194fad41e983d7c89505b0c9d1ba2218b78772fed16ceeb0d3598b301`
- **Total Ingested Raw Records**: `9`
- **Total Normalized Forensic Events**: `9`
- **Total Correlated Sessions**: `5` (`SES_CASE-DEMO_001` through `_005`)
- **Total Extracted Claims**: `5` (2 `AUTH_FAILURE`, 1 `AUTH_SUCCESS`, 2 `SESSION_START`)
- **Total Verified Findings**: `5` (100% `SUPPORTED`, 100% confidence `1.00`)
- **Attacker Source IP**: `192.168.1.105` (Target user: `admin`)
- **Key Legal Statute Transition Date**: **July 1, 2024** (IEA 1872 $\to$ BSA 2023)
- **Key Electronic Evidence Sections**: **BSA 2023 Section 63** (replaces IEA 1872 Section 65B)
- **Procedural Savings Clause**: **BNSS 2023 Section 531** (replaces CrPC 1973)

---

## 5. Emergency Command Cheat Sheet (Run in Spare PowerShell)

```powershell
# Kill blocked ports (8000 and 3000)
$p8 = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
if ($p8) { Stop-Process -Id $p8.OwningProcess -Force }
$p3 = Get-NetTCPConnection -LocalPort 3000 -ErrorAction SilentlyContinue
if ($p3) { Stop-Process -Id $p3.OwningProcess -Force }

# Emergency 10-second full restart
Get-Process -Name "python", "node" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Process "d:\5th sem\forensiclens\venv\Scripts\python.exe" -ArgumentList "-m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory "d:\5th sem\forensiclens"
Start-Process "npm.cmd" -ArgumentList "run dev -- --host 127.0.0.1 --port 3000" -WorkingDirectory "d:\5th sem\forensiclens\frontend"

# Database sanity check
.\venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('data/cases/CASE-DEMO/case.db'); print('Schema v:', c.execute('PRAGMA schema_version').fetchone()[0], 'Claims:', c.execute('SELECT count(*) FROM claims').fetchone()[0]); c.close()"
# Output must be: Schema v: 7 Claims: 5
```

---

## 6. Presenter Reminders: What to Emphasize vs What NEVER to Say

| What to Emphasize (Evaluators Love This) | What NEVER to Say (Immediate Deduction) |
| :--- | :--- |
| **"Dual-engine architecture"**: AI generates candidate hypotheses, deterministic code proves them. | **"Our AI is 100% accurate and never makes mistakes."** |
| **"Deterministic verification"**: Parameterized SQL queries against SQLite ground-truth tables. | **"The LLM verifies whether its own extracted claims are true."** |
| **"Offline-first, privacy-preserving"**: The configured local inference providers transmit zero evidentiary log data to cloud APIs. | **"We used OpenAI ChatGPT in the cloud for this."** |
| **"FakeLLMProvider for evaluation"**: Deterministic test double that avoids neural-model inference overhead during automated tests. | **"A real 70B neural network is currently running on my laptop."** |
| **"Section 63 BSA 2023"**: Current Indian evidentiary law governing electronic records. | **"Section 65B of the Indian Evidence Act is current law."** |
| **"Decision-support system"**: We verify technical facts; human judges determine guilt. | **"Our system determines whether the suspect is guilty or innocent."** |
| **"Four-state evidentiary model"**: Distinguishes between refuted and unprovable claims. | **"Verification is just a simple boolean True or False."** |
| **"Relational provenance"**: Every finding links back to exact raw log line numbers and SHA-256 digest. | **"The AI memorized the log file during training."** |

---

*Keep this reference sheet visible during your entire presentation.*
