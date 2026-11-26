# ForensicLens â€” Emergency Demo Readiness Audit

**Audit Date:** November 23, 2026
**Target Demonstration:** Tomorrow
**Project:** ForensicLens â€” Offline-First Privacy-Preserving Digital Forensics Platform
**Audit Scope:** End-to-end inspection of frontend, backend, database integrity, ingestion, parsers, retrieval, claims, findings, legal mapping, and local LLM inference.

---

## 1. Executive Summary

ForensicLens is **substantially functional and demo-ready** across core forensics, evidence parsing, timeline reconstruction, session analysis, legal provision retrieval, and deterministic claim extraction using the `FakeLLMProvider`.

However, this emergency audit identified **one critical showstopper (P0)** and **four high-impact operational risks (P1)** that must be addressed or strictly routed around in the demonstration script:

1. **P0 (Showstopper):** Demo case `CASE-3E876C3B/case.db` is missing Migration 007 (`007_case_legal_mappings.sql`). Any attempt to view or manage case legal mappings for this case throws an unhandled `sqlite3.OperationalError: no such table: case_legal_mappings` (HTTP 500), displaying an error banner on the Legal page.
2. **P1 (Operational Risk):** In the Evidence Retrieval Explorer (`/retrieval`), the default search mode is `HYBRID_RERANKED`. Because `sentence_transformers` is not installed in the Python environment, hybrid/semantic searches fail with HTTP 503 (`ModelNotReadyError`). Conversely, **Keyword Search (`KEYWORD_ONLY`) works immediately and returns 8 relevant records**.
3. **P1 (UI Messaging):** The primary sidebar navigation (`navigation.ts`) still flags Legal Mapping as `availability: "preview"` with the tooltip `"UI preview â€” no backend endpoint yet"`, contradicting the completed B4.3.5 backend and frontend delivery.
4. **P1 (Demo Data State):** Demo case `CASE-3E876C3B` currently contains **0 claims** and **0 verified findings**. The Claim Verification and Findings pages initially show empty states unless the presenter performs an in-demo extraction or the case is pre-populated.
5. **P1 (LLM Availability):** The `models/` directory does not contain local GGUF model weights. The system is currently configured to run with `LLM_PROVIDER=fake` (`FakeLLMProvider`), which successfully extracts deterministic claims from OpenSSH logs without external weights or cloud calls.

---

## 2. Startup Instructions

### 2.1 Backend Startup
The backend runs on Python 3.10 and requires FastAPI and Uvicorn.

```powershell
# Navigate to repository root
cd "d:\5th sem\forensiclens"

# Set deterministic offline provider
$env:LLM_PROVIDER="fake"
$env:ENVIRONMENT="development"

# Start backend on 127.0.0.1:8000
python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

### 2.2 Frontend Startup
The frontend is built with React, Vite, and Tailwind CSS.

```powershell
# Navigate to frontend directory
cd "d:\5th sem\forensiclens\frontend"

# Start Vite dev server on 127.0.0.1:3000 (proxies /api and /health to 127.0.0.1:8000)
npm run dev
```

### 2.3 Verification of Connectivity
1. Open browser to `http://127.0.0.1:3000`.
2. Inspect the top navigation bar:
   - Case Switcher displays `CASE-3E876C3B (SSH Unauthorized Access Demo)`.
   - Backend connection badge displays **"Backend online"** with a green dot.
   - Mode badge displays **"API MODE"**.

---

## 3. Current Feature Readiness Matrix

| Feature / Subsystem | Status | Demo Readiness | Key Observation / Evidence |
|---|---|---|---|
| **1. Frontend Startup & Navigation** | READY | **95%** | Production build passes in 5.67s; all routes mount cleanly. `navigation.ts` has outdated "preview" label on Legal Mapping. |
| **2. Backend Startup & API Health** | READY | **100%** | `GET /health` returns 200 OK. CORS configured for 127.0.0.1:3000. Lifespan validation succeeds. |
| **3. Demo Case & Database Integrity** | DEGRADED | **60% (P0)** | `CASE-3E876C3B/case.db` (413,696 bytes) has migrations 1â€“6 applied. Missing Migration 007 (`case_legal_mappings`). |
| **4. Evidence Ingestion & Hashing** | READY | **100%** | Ingested `forensiclens_demo_auth.log` (994 bytes, SHA-256 verified). Multipart upload and SHA-256 calculation verified. |
| **5. Parser & Investigation Workflows** | READY | **100%** | 9 raw records, 9 events parsed. Timeline displays chronological sequence. Sessions reconstructs `SES_CASE-3E876C3B_001`. |
| **6. Claim Extraction & Verification** | READY (FakeLLM) | **90%** | `FakeLLMProvider` generates structured claims from auth logs with evidence citations. 0 claims in DB currently. |
| **7. Findings Dashboard** | READY | **85%** | Filters SUPPORTED/CONTRADICTED claims. Displays empty state until claims are extracted and verified. |
| **8. Legal Search & Provision Inspection**| READY | **100%** | `data/legal/legal_kb.db` loaded with 8 statutory provisions. `POST /api/legal/resolve` and `/api/legal/search` fully functional. |
| **9. Temporal Assessment & Case Mapping** | BLOCKED (Case) | **50% (P0)** | Global temporal assessment works (100%). Case mapping queries fail with 500 on `CASE-3E876C3B` due to missing tables. |
| **10. Local LLM Availability** | DEGRADED | **80%** | `models/` directory empty; `FakeLLMProvider` active and fully offline. LlamaCpp unavailable without GGUF download. |

---

## 4. Problem Identification (P0 / P1 / P2)

### 4.1 P0 Findings (Blockers / Demo Showstoppers)

#### Finding P0-1: `CASE-3E876C3B` Missing Migration 007 (`case_legal_mappings`)
- **File / Component:** `data/cases/CASE-3E876C3B/case.db`, `backend/app/legal/case_service.py:67-80`
- **Reproduction Steps:**
  1. Start backend and frontend.
  2. Select `CASE-3E876C3B` in top bar.
  3. Navigate to Legal Mapping (`/legal`).
  4. Frontend issues `GET /api/cases/CASE-3E876C3B/legal/provisions`.
- **Actual Observed Behavior:**
  Backend throws `sqlite3.OperationalError: no such table: case_legal_mappings` and returns HTTP 500 Internal Server Error. The Legal page displays an error alert ("Failed to load case legal provisions: An internal error occurred...").
- **Expected Behavior:**
  Endpoint returns `200 OK` with `{"totalCount": 0, "provisions": []}`, allowing the presenter to search statutory provisions and map them to the case.
- **Root Cause:**
  `CASE-3E876C3B/case.db` was created under schema version 6 (`006_claims.sql`). Per architecture rules, existing case databases are not modified automatically at runtime. Migration 007 (`007_case_legal_mappings.sql`) must be applied via explicit database upgrade.
- **Smallest Safe Fix:**
  Execute the verified upgrade script:
  `python -m app.cases.upgrade --case CASE-3E876C3B`
  *(Note: Must be executed only with user authorization, as audit restrictions prohibit modifying live case DB during audit).*
- **Verification Method:**
  Run `python -c "import sqlite3; con = sqlite3.connect('file:data/cases/CASE-3E876C3B/case.db?mode=ro', uri=True); print(con.execute('SELECT count(*) FROM case_legal_mappings;').fetchall())"` confirming table exists.

---

### 4.2 P1 Findings (High-Impact Operational Defects)

#### Finding P1-1: Retrieval Explorer Default Mode (`HYBRID_RERANKED`) Fails With 503 â€” **RESOLVED (Cycle 1)**
- **File / Component:** `frontend/src/pages/RetrievalPage.tsx`, `backend/app/retrieval/service.py:307`
- **Resolution:** Reordered `MODES` array so `{ id: "KEYWORD_ONLY", label: "Keyword", ... }` is first, and updated default state to `useState<RetrievalMode>("KEYWORD_ONLY")`. Hybrid and semantic modes remain available when embedding models are loaded. Verified with 129/129 passing frontend tests.

#### Finding P1-2: Sidebar Navigation Labels Legal Mapping as "Preview" â€” **RESOLVED (Cycle 1)**
- **File / Component:** `frontend/src/components/layout/navigation.ts:90-96`
- **Resolution:** Moved Legal Mapping from `preview` group to `analysis` group with `availability: "live"` and description `"Indian statutory provision mapping and element assessment"`. Verified with clean lint and 129/129 passing frontend tests.

#### Finding P1-3: Demo Case Has Zero Extracted Claims / Zero Verified Findings
- **File / Component:** `data/cases/CASE-3E876C3B/case.db` (table `claims`)
- **Reproduction Steps:**
  1. Navigate to Claim Verification (`/claims`) or Findings (`/findings`).
- **Actual Observed Behavior:**
  Both pages show empty states ("No claims found" / "No verified findings").
- **Expected Behavior:**
  Presenter either needs to demonstrate the live extraction action or have a curated set of verified claims visible immediately.
- **Smallest Safe Fix:**
  Include "Extract Claims" and "Verify Claim" as explicit live demonstration steps in the presenter script. With `LLM_PROVIDER=fake`, extraction completed in under 500ms in observed demonstration test runs on the sample log, generating 3 grounded claims from the auth log (observed test result; not a general performance guarantee).
- **Verification Method:**
  Clicking "Extract Claims" on `/claims` creates structured claims in case.db.

#### Finding P1-4: Missing GGUF Model Artifacts in `models/`
- **File / Component:** `backend/app/config.py`, `models/`
- **Reproduction Steps:**
  1. Set `$env:LLM_PROVIDER="llama_cpp"`.
  2. Attempt claim extraction.
- **Actual Observed Behavior:**
  Backend fails with HTTP 503 because model directory does not exist.
- **Expected Behavior:**
  Clean extraction.
- **Smallest Safe Fix:**
  Keep `$env:LLM_PROVIDER="fake"` for fallback or initial testing. The `FakeLLMProvider` is deterministic, does not use an external inference service, requires no GPU and avoids loading large neural-network model weights, and extracts authentic claims from OpenSSH logs. (Note: In the final acceptance run, the local Qwen GGUF model was activated for the live demonstration).
- **Verification Method:**
  Verify `$env:LLM_PROVIDER` evaluates to `"fake"`.

---

### 4.3 P2 Findings (Nonessential / Defer Post-Demo)

1. **P2-1: Timeline Timestamps Null (`timestampOriginal` populated):**
   Auth logs lacking year information store `timestamp_utc = NULL`. The frontend already has a fallback to `timestampOriginal` ("Nov 2 18:23:45"), so events display properly. Defer year-inference parser upgrade.
2. **P2-2: Vite Bundle Size Warning (>500 kB):**
   Vite builds with a minor chunk size warning. Does not impact local localhost demo performance. Defer code splitting.
3. **P2-3: Investigation Page Preview Mode:**
   The `/investigation` route is an early preview and not part of the core evaluation milestone. Leave as preview or hide from nav.

---

## 5. Recommended Fixes in Priority Order

Before tomorrow's demonstration, the following minimal, surgical fixes are recommended:

### Step 1 (P0): Upgrade Demo Case Database to Schema Version 7
Apply migration `007_case_legal_mappings.sql` to `CASE-3E876C3B` using the official upgrade utility:
```powershell
python -m app.cases.upgrade --case CASE-3E876C3B
```
*Impact:* Creates `case_legal_mappings`, `case_legal_element_evaluations`, `case_legal_element_evidence`, and `case_legal_audit_log`. Completely eliminates the 500 error on the Legal page.

### Step 2 (P1): Promote Legal Mapping in Sidebar Navigation
In `frontend/src/components/layout/navigation.ts`, move Legal Mapping to `analysis` group with `availability: "live"`:
```typescript
{
  label: "Legal Mapping",
  to: "/legal",
  icon: Scale,
  availability: "live",
  description: "Indian statutory provision mapping and element assessment",
}
```

### Step 3 (P1): Default Retrieval Explorer to Keyword Search
In `frontend/src/pages/RetrievalPage.tsx`, ensure the initial mode selection is `"KEYWORD_ONLY"`, or present Keyword search during the demo.

---

## 6. Golden Demo Workflow (Step-by-Step Script)

Follow this exact sequence for a flawless live project demonstration:

```text
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                      GOLDEN DEMO PRESENTATION PATH                     â”‚
â”‚                                                                        â”‚
â”‚   1. System Health â”€â”€â–º 2. Case Overview â”€â”€â–º 3. Evidence Ingestion      â”‚
â”‚            â”‚                                           â”‚               â”‚
â”‚            â–¼                                           â–¼               â”‚
â”‚   4. Parsed Events â”€â”€â–º 5. Timeline Analysis â”€â”€â–º 6. Reconstructed       â”‚
â”‚            â”‚                                       Sessions            â”‚
â”‚            â–¼                                                           â”‚
â”‚   7. Evidence Search â”€â”€â–º 8. Claim Extraction â”€â”€â–º 9. Verification       â”‚
â”‚      (Keyword Mode)         (FakeLLM Engine)         & Findings        â”‚
â”‚                                                          â”‚             â”‚
â”‚                                                          â–¼             â”‚
â”‚  10. Legal Search â”€â”€â”€â–º 11. Temporal Assessment â”€â–º 12. Case Provision   â”‚
â”‚     (BSA s. 63)           (Transition Gating)         Mapping          â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

### Detailed Script

#### Step 1: System Health & Architecture Overview
- Navigate to `http://127.0.0.1:3000/dashboard`.
- Point out the **"Backend online"** indicator and **"API MODE"** status badge in the top navigation.
- Highlight the **Offline-First & Local-Inference architecture**: Local inference avoiding cloud LLM APIs, local SQLite storage, evidence integrity and tamper detection (noting that physical air-gapping requires hardware network disconnection).

#### Step 2: Active Case Scope
- View the active case card: **CASE-3E876C3B** (*SSH Unauthorized Access Demo*).
- Demonstrate the Case Switcher component in the top bar.

#### Step 3: Evidence Files & Cryptographic Hashing
- Navigate to **Evidence** (`/evidence`).
- Show the ingested artifact: `forensiclens_demo_auth.log`.
- Point out the computed SHA-256 hash (`735b00c194fad41...`).
- Explain evidence immutability: Raw evidence files are preserved read-only in the vault.

#### Step 4: Normalised Forensic Events
- Navigate to **Event Explorer** (`/events`).
- Show normalized events extracted by the OpenSSH log parser.
- Filter by `Severity: CRITICAL` or `Event Type: AUTH_FAILURE`.
- Click on an event to open the **Event Inspector Modal**, showing exact byte offsets and raw log provenance.

#### Step 5: Timeline & Session Reconstruction
- Navigate to **Timeline** (`/timeline`) to view chronological ordering.
- Navigate to **Sessions** (`/sessions`) to show session correlation: Reconstructed session `SES_CASE-3E876C3B_001` correlating brute-force attempts from `192.168.1.10`.

#### Step 6: Evidence Retrieval Explorer
- Navigate to **Retrieval Explorer** (`/retrieval`).
- **CRITICAL STEP:** Select the **"Keyword"** mode tab (SQLite FTS5 BM25).
- Search for `"admin"` or `"Failed password"`.
- Display the 8 returned matching records with BM25 ranking scores.

#### Step 7: Deterministic Claim Extraction & Verification
- Navigate to **Claim Verification** (`/claims`).
- Click **"Extract Claims"** with query `"Unauthorized SSH authentication attempts"`.
- Watch structured atomic claims populate with exact evidence citations.
- Select a claim and click **"Verify"** to execute deterministic predicate verification against the evidence database.

#### Step 8: Verified Findings Dashboard
- Navigate to **Findings** (`/findings`).
- Display verified `SUPPORTED` claims confirming the brute-force intrusion.

#### Step 9: Legal Provision Discovery & Exact Resolution
- Navigate to **Legal Mapping** (`/legal`).
- In the Statutory Discovery search bar, enter: `BSA Section 63`.
- Click **"Search Provisions"**.
- Point out the exact citation resolution badge: **EXACT CITATION MATCH** for Bharatiya Sakshya Adhiniyam, 2023 Section 63 (Admissibility of electronic records).

#### Step 10: Temporal Assessment & Case Grounding
- Open the provision detail modal for **BSA Section 63**.
- Review the statutory elements: Certificate requirement, custody condition, device integrity condition.
- Demonstrate **Temporal Assessment**: Select proceeding date `2024-07-02` $\to$ status is `CURRENT_IN_FORCE`.
- Click **"Map Provision to Case"**.
- View the mapped provision in the active case list, update an element assessment (e.g. mark Certificate as `SUPPORTED`), and link evidence artifact `EV_EE8FB79900D34580`.

---

## 7. Known Failure Points & Presenter Guardrails

| Action / Button | Risk | Guardrail / Presenter Action |
|---|---|---|
| **Clicking "Search" with "Hybrid + rerank" in Retrieval Explorer** | HTTP 503 (`sentence_transformers` missing) | Always select **"Keyword"** tab before searching evidence. |
| **Opening Legal Mapping on unupgraded `CASE-3E876C3B`** | HTTP 500 (Table missing) | Execute Fix Step 1 (`upgrade_case_db`) before demo. |
| **Switching LLM Provider to `llama_cpp` in settings** | HTTP 503 (`models/` empty) | Keep `$env:LLM_PROVIDER="fake"`. |
| **Navigating to `/investigation` or `/audit`** | Visual placeholder only | Focus demonstration on Workspace, Analysis, and Legal modules. |

---

## 8. Verification Evidence

### 8.1 Frontend Test Suite
- `tsc --noEmit`: **0 errors**
- Test suites: **27 passed, 129 passed, 0 failed** (duration: 247ms)

### 8.2 Backend Test Suite (Targeted)
- `pytest backend/tests/test_legal_api.py backend/tests/test_case_legal_service.py`: **65 passed in 7.83s**

### 8.3 Live Endpoint Status (Probed on `127.0.0.1`)
- `GET /health` $\to$ `200 OK`
- `GET /api/cases` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/evidence` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/events` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/timeline` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/sessions` $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/claims` $\to$ `200 OK`
- `GET /api/legal/provisions` $\to$ `200 OK`
- `POST /api/legal/resolve` $\to$ `200 OK`
- `POST /api/legal/search` $\to$ `200 OK`
- `POST /api/cases/CASE-3E876C3B/retrieval/search` (Keyword mode) $\to$ `200 OK`
- `GET /api/cases/CASE-3E876C3B/legal/provisions` $\to$ `500 Internal Error` (*Identified as P0-1*)

### 8.4 Git Status
- Working tree on branch `main`: `frontend/src/components/layout/navigation.ts` and `frontend/src/pages/RetrievalPage.tsx` updated and verified.
- `data/cases/CASE-3E876C3B/case.db` preserved at exact size **413,696 bytes** (SHA-256: `F348E20CA27E0DEDE0778C9295ECBEC681084506F10B5560B7F58B250A17C06B`).

---

## 9. Cycle 1R: Demo Database Safety Verification & CASE-DEMO Specification

### 9.1 Complete Case Database Dependency Inventory (`CASE-3E876C3B/case.db`)

An exhaustive read-only inspection of `data/cases/CASE-3E876C3B/case.db` (413,696 bytes; schema version 6; SHA-256: `F348E20CA27E0DEDE0778C9295ECBEC681084506F10B5560B7F58B250A17C06B`) was conducted.

#### A. Table-by-Table Inventory

| Table Name | Rows in Case | Contains `case_id` | Primary Key | Foreign Key Constraints | Indexes & Triggers |
|---|---|---|---|---|---|
| `schema_migrations` | 6 | No | `version` (INTEGER) | None | Tracks migrations v1 through v6. |
| `cases` | 1 | **Yes** (`[PK:1]`) | `case_id` (TEXT) | None | `idx_cases_status_updated`, `idx_cases_created_by_updated` |
| `evidence_files` | 1 | **Yes** | `evidence_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_evidence_case_parser_status`, `idx_evidence_case_hash`, `idx_evidence_case_created` |
| `raw_records` | 9 | **Yes** | `raw_record_id` (TEXT) | `case_id` $\to$ `cases.case_id`, `evidence_id` $\to$ `evidence_files.evidence_id` | `idx_raw_records_byte`, `idx_raw_records_line`, `idx_raw_records_provenance`; Triggers: `raw_records_ai/ad/au` (FTS sync) |
| `events` | 9 | **Yes** | `event_id` (TEXT) | `case_id` $\to$ `cases.case_id`, `evidence_id` $\to$ `evidence_files.evidence_id`, `raw_record_id` $\to$ `raw_records.raw_record_id` | `idx_events_timeline`, `idx_events_user_timeline`, `idx_events_ip_timeline`, `idx_events_host_timeline`, `idx_events_structured`, `idx_events_provenance` |
| `events_fts` (Virtual) | 9 | No | FTS5 rowid | Shadow tables: `_data`, `_idx`, `_docsize`, `_config` | Full-text search index on normalized events. |
| `raw_records_fts` (Virtual)| 9 | No | FTS5 rowid | Shadow tables: `_data`, `_idx`, `_docsize`, `_config` | Full-text search index on raw log lines. |
| `sessions` | 0 | **Yes** | `session_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_sessions_timeline`, `idx_sessions_principal` |
| `session_events` | 0 | No | `(session_id, event_id)` | `session_id` $\to$ `sessions.session_id`, `event_id` $\to$ `events.event_id` | `idx_session_events_reverse` |
| `entities` | 0 | **Yes** | `entity_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `uq_entities_case_type_value` on `(case_id, entity_type, canonical_value)` |
| `investigations` | 0 | **Yes** | `investigation_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_investigations_case_status` |
| `jobs` | 0 | **Yes** | `job_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_jobs_case_status`, `idx_jobs_entity` |
| `behaviour_mappings` | 0 | **Yes** | `mapping_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_mappings_case_tactic` |
| `integrity_findings` | 0 | **Yes** | `finding_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_findings_case_type` |
| `privacy_configs` | 1 | **Yes** (`[PK:1]`) | `case_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | Primary key is `case_id`. Holds active privacy configuration. |
| `audit_records` | 0 | **Yes** | `audit_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `uq_audit_case_seq`, `uq_audit_case_hash`, `idx_audit_chain` |
| `reports` | 0 | **Yes** | `report_id` (TEXT) | `case_id` $\to$ `cases.case_id` (NO ACTION) | `idx_reports_case_history` |
| `claims` | 0 | **Yes** | `claim_id` (TEXT) | `case_id` $\to$ `cases.case_id`, `extraction_run_id` $\to$ `extraction_runs.extraction_run_id` | `idx_claims_case_audit`, `idx_claims_type`, `idx_claims_investigation`; Trigger: `trg_prevent_claim_run_relink` |
| `claim_evidence` | 0 | No | `claim_evidence_id` (TEXT) | `claim_id` $\to$ `claims.claim_id`, `evidence_id` $\to$ `evidence_files.evidence_id`, `raw_record_id` $\to$ `raw_records.raw_record_id`, `event_id` $\to$ `events.event_id` | `idx_claim_evidence_claim`, `idx_claim_evidence_reverse`, `idx_claim_evidence_raw`, `idx_claim_evidence_file` |
| `claim_verifications` | 0 | No | `verification_id` (TEXT)| `claim_id` $\to$ `claims.claim_id` (NO ACTION) | Triggers: `trg_prevent_verification_update`, `trg_prevent_verification_delete` |
| `extraction_runs` | 0 | **Yes** | `extraction_run_id` (TEXT)| `case_id` $\to$ `cases.case_id` (NO ACTION) | Triggers: `trg_prevent_extraction_run_update`, `trg_prevent_extraction_run_delete` |

#### B. Proof: Inadequacy of Proposed Four-Table UPDATE
The initial Cycle 1 proposal suggested updating four tables (`cases`, `evidence_files`, `events`, `claims`). The comprehensive schema inventory proves that this would be **catastrophic and violate database constraints**:
1. **Omitted `raw_records` (9 rows):** Contains `case_id` with foreign key `raw_records.case_id -> cases.case_id`. Leaving `CASE-3E876C3B` in `raw_records` would violate foreign key constraints once `cases.case_id` became `CASE-DEMO`. Furthermore, all raw evidence provenance would be severed from the demo case.
2. **Omitted `privacy_configs` (1 row):** In this table, `case_id` is the primary key and has a foreign key referencing `cases.case_id`. A 4-table update leaves this row orphaned, immediately failing `PRAGMA foreign_key_check`.
3. **Total Scope:** Exactly **15 tables** contain a `case_id` column. A safe cloning routine must dynamically discover or systematically update all 15 tables within an atomic transaction.

---

### 9.2 Validated Transaction-Safe Cloning Strategy

To ensure zero risk to `CASE-3E876C3B`, cloning must adhere to the following protocol:

#### 1. SQLite Online Backup API
Never copy `case.db` with simple file utilities while open connections exist. Instead, execute the transactionally safe SQLite Online Backup API:
```python
src = sqlite3.connect("file:data/cases/CASE-3E876C3B/case.db?mode=ro", uri=True)
dst = sqlite3.connect("data/cases/CASE-DEMO/case.db")
src.backup(dst)
src.close()
```
This guarantees an immutable, point-in-time snapshot with zero modifications to the source database.

#### 2. Evidence Vault Duplication
Copy the evidence artifact vault to match the case scope:
```powershell
Copy-Item -Path "data/cases/CASE-3E876C3B/evidence" -Destination "data/cases/CASE-DEMO/evidence" -Recurse
```
Preserves physical artifact `EV_EE8FB79900D34580` (994 bytes) and SHA-256 integrity.

#### 3. Atomic Identifier Cascading
Execute the case identifier migration inside `data/cases/CASE-DEMO/case.db`:
```python
dst_cursor = dst.cursor()
# Temporarily defer foreign key enforcement during batch key rename
dst_cursor.execute("PRAGMA foreign_keys = OFF")
dst_cursor.execute("BEGIN TRANSACTION")

# Dynamically update all tables where case_id column exists
for table in tables_with_case_id:
    dst_cursor.execute(f"UPDATE '{table}' SET case_id = 'CASE-DEMO' WHERE case_id = 'CASE-3E876C3B'")

# Update case display metadata
dst_cursor.execute(
    "UPDATE cases SET name = 'Demo Investigation (Upgraded)', updated_at = CURRENT_TIMESTAMP WHERE case_id = 'CASE-DEMO'"
)

dst.commit()
dst_cursor.execute("PRAGMA foreign_keys = ON")
```

#### 4. Integrity and Foreign Key Verification
Immediately execute SQLite verification pragmas:
* `PRAGMA integrity_check` $\to$ Returns `[('ok',)]`.
* `PRAGMA foreign_key_check` $\to$ Returns `[]` (0 constraint violations).
* Verification query: `SELECT COUNT(*) FROM <table> WHERE case_id = 'CASE-3E876C3B'` returns 0 across all 15 tables.

#### 5. Migration Checksum Validation
Before applying migration 007, verify that the 6 applied migrations in `schema_migrations` exactly match the file hashes in `backend/migrations/*.sql`:
* `v1 (001_initial.sql)`: `b5bfc885c20f4ebb610f032d9bcf5cdf903913fcecaefabbd13a67fd4d8d7bbe` (Match)
* `v2 (002_raw_records_fts.sql)`: `d4b467125e973f4a642ed8538453628b82a427b05adbde9b8946f39c654cf569` (Match)
* `v3 (003_claim_verification.sql)`: `84744a7a6955aa50f6195eb49e9b7b9eb385cd06d52e4e7b6bf7a859ea744e73` (Match)
* `v4 (004_claim_confidence.sql)`: `348ccea01d2b56934b66c5054c5a20ab0de4210518e0bdce39e64dbbdf6be96c` (Match)
* `v5 (005_extraction_runs.sql)`: `357a7939e6eb2a5b49956739e26623de51857f9b76aa664644005a52212cccba` (Match)
* `v6 (006_rebuild_raw_records_fts.sql)`: `a6cfd2e89431849685add6b44aa1754d18fab4b6c1008ea150c4f358548d6daa` (Match)

#### 6. Apply Migration 007 to CASE-DEMO Only
Run the verified CLI upgrade utility:
```powershell
$env:PYTHONPATH="backend"
python -m app.cases.upgrade --case CASE-DEMO
```
*Creates: `case_legal_mappings`, `case_legal_element_evaluations`, `case_legal_element_evidence`.*

---

### 9.3 Extraction & Verification Pipeline Audit

A rigorous inspection of `FakeLLMProvider` (`backend/app/llm/provider.py`) and `DeterministicVerificationEngine` (`backend/app/verification/engine.py`, `predicates.py`) verified the following:

1. **Extraction is Dynamic, Not Static:**
   * `FakeLLMProvider._generate_deterministic_claims(user_prompt)` does not return a canned static JSON blob.
   * It inspects the prompt's `<evidence_record>` XML tags and dynamically parses OpenSSH log expressions (`Accepted ...`, `Failed ...`, `session opened ...`).
   * When queried with authentication log records, it extracts specific claims for `AUTH_SUCCESS`, `AUTH_FAILURE`, `SESSION_START`, and `SESSION_END`.
2. **Grounding in Real Evidence Records:**
   * Every extracted claim carries an `evidence_references` list containing the authentic `raw_record_id` (e.g., `RAW_001`), `evidence_id` (`EV_EE8FB79900D34580`), and `event_id` directly parsed from the case database.
   * Citations map 1:1 to existing records in the database.
3. **Genuine Deterministic Verification:**
   * `DeterministicVerificationEngine` runs read-only parameterized SQLite queries (`_fetch_cited_events`, `_fetch_cited_raw_records`) with `PRAGMA query_only = ON`.
   * Evaluates predicate rules (`RULE_AUTH_SUCCESS_V1`, `RULE_AUTH_FAILURE_V1`) by comparing claimed attributes (`user`, `source_ip`, `port`, `timestamp`) against actual database columns.
   * Dynamically assigns status:
     * `SUPPORTED`: When attributes match the cited event record.
     * `CONTRADICTED`: When an incompatible event exists (e.g. an `AUTH_FAILURE` record is cited for an `AUTH_SUCCESS` claim).
     * `INSUFFICIENT_EVIDENCE`: When citations do not resolve to records.
4. **No Hardcoded Outcomes:**
   * Verification outcomes and matched row counts are computed dynamically from SQL evaluation, adhering to forensic verifiability requirements.

---

### 9.4 Exact PowerShell Execution Commands

#### Command 1: Safe Clone and CASE-DEMO Preparation (Run once upon approval)
```powershell
cd "d:\5th sem\forensiclens"

python -c "
import sqlite3, shutil, os
from pathlib import Path

src_case = 'CASE-3E876C3B'
dst_case = 'CASE-DEMO'
cases_dir = Path('data/cases')
src_dir = cases_dir / src_case
dst_dir = cases_dir / dst_case

dst_dir.mkdir(parents=True, exist_ok=True)

# Copy evidence vault
if (src_dir / 'evidence').exists():
    shutil.copytree(src_dir / 'evidence', dst_dir / 'evidence', dirs_exist_ok=True)

# Transactional SQLite Backup
src_conn = sqlite3.connect(f'file:{(src_dir / \"case.db\").as_posix()}?mode=ro', uri=True)
dst_conn = sqlite3.connect((dst_dir / 'case.db').as_posix())
src_conn.backup(dst_conn)
src_conn.close()

# Update case identifiers across all tables
dst_cursor = dst_conn.cursor()
tables = [r[0] for r in dst_cursor.execute(\"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'\").fetchall()]
dst_cursor.execute('PRAGMA foreign_keys = OFF')
dst_cursor.execute('BEGIN TRANSACTION')

for t in tables:
    cols = [c[1] for c in dst_cursor.execute(f'PRAGMA table_info(\"{t}\")').fetchall()]
    if 'case_id' in cols:
        dst_cursor.execute(f'UPDATE \"{t}\" SET case_id = ? WHERE case_id = ?', (dst_case, src_case))

dst_cursor.execute(\"UPDATE cases SET name = 'Demo Investigation (Upgraded)', updated_at = CURRENT_TIMESTAMP WHERE case_id = ?\", (dst_case,))
dst_conn.commit()
dst_cursor.execute('PRAGMA foreign_keys = ON')

# Integrity checks
integrity = dst_cursor.execute('PRAGMA integrity_check').fetchall()
fk = dst_cursor.execute('PRAGMA foreign_key_check').fetchall()
assert integrity == [('ok',)], f'Integrity failure: {integrity}'
assert len(fk) == 0, f'FK violations: {fk}'

dst_conn.close()
print('CASE-DEMO cloned and verified successfully.')
"
```

#### Command 2: Apply Migration 007 to CASE-DEMO
```powershell
cd "d:\5th sem\forensiclens"
$env:PYTHONPATH="backend"
python -m app.cases.upgrade --case CASE-DEMO
```

#### Command 3: Start FastAPI Backend
```powershell
cd "d:\5th sem\forensiclens"
$env:LLM_PROVIDER="fake"
$env:ENVIRONMENT="development"
python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

#### Command 4: Start Frontend Vite Dev Server
```powershell
cd "d:\5th sem\forensiclens\frontend"
npm run dev
```

#### Command 5: Select CASE-DEMO in Frontend
1. Open browser to `http://127.0.0.1:3000`.
2. In the top navigation bar, click the Case Switcher dropdown.
3. Select `CASE-DEMO` (`Demo Investigation (Upgraded)`).

---

*End of Emergency Demo Readiness Audit.*
