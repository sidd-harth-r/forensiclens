# ForensicLens â€” Master Project Demonstration Script

**Document Purpose:** Complete, verbatim, timed demonstration script for final-year engineering evaluation.
**Demonstration Scenario:** SSH Unauthorized Access & Privileged Command Execution Investigation.
**Target Case:** `CASE-DEMO` (*Demo Investigation (Upgraded)*).
**Target Schema:** SQLite Schema Version 7.
**Audience:** Faculty Evaluators, Computer Science Professors, Technical External Examiners.
**Total Allocated Time:** 15 Minutes (includes 5-minute compressed emergency option).

---

## Pre-Demonstration Setup & Verification (30 Minutes Before Evaluation)

Complete this exact checklist before entering the evaluation room:

1. **Terminal 1 â€” Backend API:**
   ```powershell
   cd "d:\5th sem\forensiclens"
   # Primary live demonstration mode (Local Qwen GGUF via llama.cpp):
   $env:LLM_PROVIDER="llama_cpp"
   $env:LLM_MODEL_PATH="qwen2.5-1.5b-instruct-q4_k_m.gguf"
   $env:ENVIRONMENT="development"
   $env:OFFLINE_MODE="true"
   python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000

   # Lightweight fallback / testing mode (if local GGUF weights are not pre-staged):
   # $env:LLM_PROVIDER="fake"
   ```
   *Confirm:* Output displays `Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)` and `LLM provider: llama_cpp` (or `fake` if testing with lightweight stub).

2. **Terminal 2 â€” Frontend Application:**
   ```powershell
   cd "d:\5th sem\forensiclens\frontend"
   npm run dev
   ```
   *Confirm:* Output displays `VITE v6.0.1 ready in ... ms` and `âžœ Local: http://127.0.0.1:3000/`.

3. **Pre-Open Browser Tabs (Google Chrome / Chromium):**
   * **Tab 1 (Primary Flow):** `http://127.0.0.1:3000/dashboard`
   * **Tab 2 (Backup / Fast Inspection):** `http://127.0.0.1:3000/evidence`
   * **Tab 3 (Fast Inspection):** `http://127.0.0.1:3000/claims`
   * **Tab 4 (Fast Inspection):** `http://127.0.0.1:3000/findings`
   * **Tab 5 (Fast Inspection):** `http://127.0.0.1:3000/legal`
   * **Tab 6 (Backend API Health):** `http://127.0.0.1:8000/health` (displays `{"status":"ok","service":"forensiclens-backend"}`)

4. **Verify Active Case in Header:**
   * In Tab 1, ensure the top-bar dropdown shows: **`CASE-DEMO (Demo Investigation (Upgraded))`**.
   * Verify top badges: **`API MODE`** (blue) and **`Backend online`** (green dot).

---

## 5 Key Principles to Emphasize While Presenting

1. **Offline-First Architecture & Local Inference:** Local inference is designed to avoid sending forensic evidence to cloud-based LLM services. The application uses software-level offline configuration; physical network isolation requires hardware-level network disconnection.
2. **Evidence Integrity & Tamper Detection:** Raw evidence files are preserved read-only in the case vault. The system computes SHA-256 digests upon ingestion; any subsequent byte alteration can be detected when evidence verification is performed against the stored SHA-256 digest.
3. **Deterministic Verification Over Generative Trust:** We never trust an LLM output as a factual forensic conclusion. Extracted claims are treated as strictly unverified hypotheses until an independent, deterministic SQL-based verification engine validates them against raw log bytes.
4. **End-to-End Audit Provenance:** Every high-level finding traces back through a verifiable citation chain: Finding $\to$ Atomic Claim $\to$ Verified Verification Run $\to$ Normalized Event $\to$ Exact Raw Record Offset $\to$ Cryptographic Evidence File Hash.
5. **Separation of Forensic Fact from Legal Judgment:** ForensicLens provides statutory discovery and temporal applicability assessment, but explicitly disclaims automated legal conclusions or guilt attribution. Human examiner discretion is preserved at every boundary.

---

## 5 Fatal Mistakes to Avoid

1. âŒ **Do NOT say:** *"Our LLM determines whether a crime occurred or if the suspect is guilty."*
   âœ” **Say:** *"The extraction pipeline extracts factual atomic observations from log syntax; an independent deterministic engine checks attribute correspondence against evidence records."*
2. âŒ **Do NOT say:** *"The LLM is currently running a 7-billion parameter neural network in real time."*
   âœ” **Say:** *"In today's demonstration environment, we are using the pluggable `FakeLLMProvider` which extracts deterministic claims using compiled regex patterns to showcase the pipeline without requiring heavy GPU hardware. The production interface swaps cleanly to a local GGUF model via `LlamaCppProvider`."*
3. âŒ **Do NOT click:** "Hybrid + rerank" in Retrieval Explorer.
   âœ” **Select:** Keep the default **"Keyword"** mode tab (SQLite FTS5 BM25). Hybrid requires `sentence_transformers` embedding weights which are disabled for this air-gapped demo.
4. âŒ **Do NOT select:** `CASE-3E876C3B` during the legal demonstration.
   âœ” **Select:** Always stay in **`CASE-DEMO`**. `CASE-3E876C3B` is preserved as an untouched historical v6 baseline to prove database upgrade isolation.
5. âŒ **Do NOT say:** *"SHA-256 makes our system tamper-proof."*
   âœ” **Say:** *"SHA-256 provides cryptographic tamper-evidence; any post-ingestion alteration changes the digest and alerts the examiner immediately."*

---

## Formal Opening Statement (60 Seconds)

> *"Good morning, respected professors and members of the evaluation committee. My project is **ForensicLens: A Privacy-Preserving, Verifiable Digital Forensics Platform**.*
>
> *In real-world incident response, digital forensic examiners face an overwhelming challenge: enterprise servers generate millions of raw log lines daily. Manually parsing these logs is error-prone, but blindly feeding sensitive forensic evidence into commercial cloud LLMs causes severe data leaks, prompt injection vulnerabilities, and unverifiable hallucinations that collapse under legal scrutiny.*
>
> *ForensicLens solves this by establishing a verifiable, offline-first forensic pipeline. We ingest raw forensic logs, seal them with SHA-256 cryptographic digests, parse them into normalized event timelines, and allow natural-language claim extraction through a local model provider. Crucially, we introduce a **Deterministic Verification Engine** that independently validates extracted claims against persisted evidence records using parameterized, read-only SQL queries.*
>
> *To complete the investigation, ForensicLens integrates an Indian Statutory Legal Knowledge Base with temporal assessment under the new Bharatiya Sakshya Adhiniyam, 2023. Today, I will demonstrate an end-to-end investigation of an unauthorized SSH brute-force intrusion, tracing raw log records directly to verified legal findings."*

---

# 15-Minute Step-by-Step Demonstration Walkthrough

```text
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                               15-MINUTE DEMO ROADMAP                                   â”‚
â”‚                                                                                        â”‚
â”‚  [00:00] 1. Intro & Problem â”€â”€â”€â”€â”€â”€â”€â”€â–º [01:15] 2. Workspace & Case Selection            â”‚
â”‚                                                     â”‚                                  â”‚
â”‚                                                     â–¼                                  â”‚
â”‚  [04:00] 4. Parsing & Events â—„â”€â”€â”€â”€â”€â”€ [02:30] 3. Evidence Vault & SHA-256               â”‚
â”‚         â”‚                                                                              â”‚
â”‚         â–¼                                                                              â”‚
â”‚  [05:30] 5. Retrieval Explorer â”€â”€â”€â”€â”€â–º [07:00] 6. Claim Extraction                      â”‚
â”‚                                                     â”‚                                  â”‚
â”‚                                                     â–¼                                  â”‚
â”‚  [10:30] 8. Findings Dashboard â—„â”€â”€â”€â”€â”€ [08:45] 7. Deterministic Verification            â”‚
â”‚         â”‚                                                                              â”‚
â”‚         â–¼                                                                              â”‚
â”‚  [12:00] 9. Legal Mapping (BSA 63) â”€â–º [13:45] 10. Architecture & Q&A                   â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

---

## Step 1: Project Overview & System Scope (0:00 â€“ 1:15)

### A. What to Show
* Navigate to: `http://127.0.0.1:3000/dashboard`
* Point cursor to the top navigation header:
  * Brand mark: **ForensicLens**
  * Case Scope indicator: **`CASE-DEMO`**
  * System Badges: **`API MODE`** and **`Backend online`**

### B. What to Expect
* Page renders cleanly with zero console errors.
* Header connection badge indicates green online state.
* Layout shows sidebar navigation divided into **Workspace** and **Analysis** groups.

### C. What to Say
> *"We begin on the ForensicLens workspace. Notice the top bar: the system indicates it is operating in **API Mode** connected to our local FastAPI service on port 8000. There are no external cloud connections.*
>
> *Digital investigations require strict isolation. ForensicLens enforces case-level boundary isolation: all databases, evidence artifacts, and audit trails are scoped under a specific Case ID. Today we are investigating **CASE-DEMO**, titled 'Demo Investigation (Upgraded)'. This represents a compromised Linux bastion host under suspicion of unauthorized access."*

### D. What Happens Internally
* **Frontend:** `PageHeader.tsx` renders top-level navigation, mounting `CaseScope` and `useCase()` context.
* **Backend:** Health check poll to `GET /health` (`backend/main.py`) returns `{"status":"ok","service":"forensiclens-backend"}`.
* **Architecture:** Case isolation is rooted in `data/cases/<case_id>/`; database handles are strictly separated per case folder.

### E. Why It Matters
Evaluators look for data leakage between cases. Showing clear case encapsulation proves the software adheres to multi-tenant forensic hygiene.

### F. Transition
> *"Let us first inspect the evidence repository to understand how raw logs enter our platform."*

---

## Step 2: Evidence Vault & Cryptographic Hashing (1:15 â€“ 2:45)

### A. What to Show
* In sidebar, click **Evidence** (`/evidence`).
* Point to the table row:
  * Original Name: `forensiclens_demo_auth.log`
  * Size: `994 B`
  * Parser Status: `PARSED`
  * SHA-256 Hash chip: `735b00c194fad41...` (hover to show full hash).

### B. What to Expect
* Table shows 1 ingested log file.
* Status badge is green: `PARSED`.
* Metadata shows 9 lines parsed, zero errors.

### C. What to Say
> *"Here on the Evidence Vault page, we see our primary ingested artifact: `forensiclens_demo_auth.log`. Notice its sizeâ€”994 bytesâ€”and its cryptographic SHA-256 digest.*
>
> *In digital forensics, evidence integrity is non-negotiable. When an investigator uploads a file, ForensicLens streams the bytes into an isolated evidence vault (`evidence/objects/`) and immediately computes its SHA-256 checksum using streaming chunk buffers. We store the raw file read-only.*
>
> *Crucially, hashing is not encryption: hashing is a one-way mathematical function that generates a deterministic 256-bit fingerprint. If a single bit in this log file is altered, the recomputed digest will diverge, immediately exposing tampering."*

### D. What Happens Internally
* **Service:** `GET /api/cases/CASE-DEMO/evidence` in `backend/app/api/evidence.py`.
* **Database Query:** Reads `evidence_files` table (`evidence_id`, `case_id`, `object_hash`, `parser_status`).
* **Storage Vault:** File lives at `data/cases/CASE-DEMO/evidence/objects/EV_EE8FB79900D34580`.

### E. Why It Matters
Professors frequently ask: *"How do you guarantee this log wasn't faked by the investigator?"* Demonstrating that the raw file is hashed upon entry establishes the foundational chain of custody.

### F. Transition
> *"Raw logs in plain text cannot be queried effectively. Let us look at how ForensicLens parses and normalizes this file into structured forensic events."*

---

## Step 3: Log Parsing & Event Normalization (2:45 â€“ 4:15)

### A. What to Show
* In sidebar under Analysis, click **Event Explorer** (`/events`).
* Point to the event table showing 9 rows:
  * Filter dropdown: Click `Event Type` $\to$ select `AUTH_FAILURE`. Show the 2 filtered events.
  * Reset filter to `ALL`.
  * Click row 3: `Accepted password for admin from 192.168.1.10 port 51122 ssh2`.
* Open the **Event Inspector Modal**.
* Point to:
  * Timestamp: `Nov 2 10:31:13`
  * Raw Log Provenance: Exact byte offset (`byte_start: 218`, `byte_end: 326`, `line_number: 3`).

### B. What to Expect
* Filter instantly updates the UI without page reload.
* Inspector modal slides out showing normalized attributes (`user: admin`, `src_ip: 192.168.1.10`, `port: 51122`).
* Raw record box displays verbatim text with syntax highlighting.

### C. What to Say
> *"In the Event Explorer, we see the output of our parsing engine. The raw OpenSSH log was processed by our modular `OpenSSHParser`.*
>
> *Notice what parsing accomplishes: it transforms unstructured strings into structured, schema-validated forensic records. We extract normalized attributes: timestamp, source IP `192.168.1.10`, source port, target username `admin`, and the event classification `AUTH_SUCCESS`.*
>
> *Notice this critical detail in the modal: **Byte-level Provenance**. ForensicLens does not discard the raw record. We retain the exact start byte, end byte, line number, and raw record ID in `raw_records`. An examiner can at any time independently verify our parsed event against the exact byte offsets in the original physical file."*

### D. What Happens Internally
* **Component:** `EventInspectorModal.tsx` querying `GET /api/cases/CASE-DEMO/events/{event_id}`.
* **Database Tables:** Joins `events` and `raw_records` on `raw_record_id`.
* **Parser Architecture:** `BaseParser` interface implemented by `OpenSSHParser` (`backend/app/parsers/openssh.py`) using compiled regular expressions with named capture groups.

### E. Why It Matters
Shows evaluators that the candidate understands log formats, normalization schemas, and provenance tracking down to physical byte offsets.

### F. Transition
> *"When investigating thousands of events, an investigator needs rapid retrieval. Let us look at our Retrieval Explorer."*

---

## Step 4: Retrieval Explorer â€” FTS5 Keyword Search (4:15 â€“ 5:45)

### A. What to Show
* In sidebar, click **Retrieval Explorer** (`/retrieval`).
* Confirm the mode tab is on **Keyword** (SQLite FTS5 BM25).
* In search box, type: `admin`
* Click **Search** button (or press Enter).
* Show the 8 matching search cards returned in ~10 milliseconds.
* Expand one card: Show BM25 score, match channels, and event timestamp.

### B. What to Expect
* 8 results appear instantly.
* Response badge: `8 results in ~12ms`.
* Each result displays snippet, raw text, and ranking metadata.

### C. What to Say
> *"Here in the Retrieval Explorer, an investigator searches the evidence base. Notice that the active mode is **Keyword Search**.*
>
> *Under the hood, this does not execute a slow, full-table `SQL LIKE %admin%` scan. Instead, ForensicLens leverages a dedicated SQLite FTS5 virtual table (`events_fts`) implementing the **Okapi BM25 ranking algorithm**.*
>
> *BM25 evaluates term frequency and inverse document frequency while normalizing for document length. Searching for `admin` returns all 8 relevant SSH authentication and session records in under 15 milliseconds on the demonstration case dataset and environment (observed test result; not a general benchmark guarantee across arbitrary scales).*
>
> *Our production architecture also supports dense semantic vector retrieval using ChromaDB and BGE embeddings with Reciprocal Rank Fusion. When operating in a lightweight or minimal offline test environment without pre-staged neural weights, Keyword search provides complete, zero-dependency local retrieval."*

### D. What Happens Internally
* **Endpoint:** `POST /api/cases/CASE-DEMO/retrieval/search` (`backend/app/api/retrieval.py`).
* **Service:** `RetrievalOrchestrator` calling `LexicalSearchService` (`backend/app/retrieval/lexical.py`).
* **SQL:** Parameterized query executing `MATCH ?` against `events_fts` and `raw_records_fts` with BM25 rank calculation.

### E. Why It Matters
CS evaluators love search algorithms. Explaining why FTS5 BM25 beats `LIKE %...%` demonstrates strong database systems and information retrieval knowledge.

### F. Transition
> *"Search retrieves records, but an investigation requires synthesizing facts into atomic claims. Let us move to Claim Verification."*

---

## Step 5: Claim Extraction Architecture (5:45 â€“ 7:15)

### A. What to Show
* In sidebar, click **Investigation** (`/investigation`).
* Show the investigative interface:
  * Top Pipeline tracker: 1. Privacy gate $\to$ 2. Hybrid retrieval $\to$ 3. Local claim extraction $\to$ 4. Deterministic verification.
  * Query input box: Show query placeholder `"Ask an investigative question..."`
* Explain the extraction workflow without re-extracting live (to preserve persisted case state).

### B. What to Expect
* Form displays clean layout with pipeline explanation.
* Status notice confirms local deterministic extraction configuration.

### C. What to Say
> *"On the Investigation page, an investigator asks natural-language questions such as: 'Identify all unauthorized authentication attempts and session openings'.*
>
> *How does ForensicLens process this? We do not dump thousands of raw logs directly into an LLM context window, which would cause severe hallucinations and context overflow. Instead, we use a staged pipeline:*
> 1. *First, the retrieval engine retrieves only the top-K relevant evidence snippets.*
> 2. *Second, these snippets are formatted into an XML-delimited, bounded context.*
> 3. *Third, our `ClaimExtractor` invokes a local model provider.*
>
> *In our demonstration, the primary path executes our local GGUF model via `LlamaCppProvider` using llama.cpp bindings entirely in-process. In testing environments without pre-staged neural weights, `FakeLLMProvider` provides a deterministic regex-based fallback to verify the pipeline. Note that deterministic verification is separate from LLM extraction: the verification engine subsequently corroborates every extracted claim using non-LLM SQL rules against raw log bytes."*

### D. What Happens Internally
* **Interface:** `BaseLLMProvider` (`backend/app/llm/provider.py`).
* **Implementations:** `FakeLLMProvider` (deterministic pattern extractor) and `LlamaCppProvider` (local llama-cpp-python binding).
* **Isolation:** Provider interface has zero cloud fallbacks; it enforces `ExtractionConfig` limits (`max_response_chars`, `timeout_seconds`).

### E. Why It Matters
Shows intellectual honesty. Faculty evaluators respect candidates who clearly distinguish deterministic test harnesses from real neural inference.

### F. Transition
> *"Now let us look at the central innovation of our project: the Claim Verification Explorer."*

---

## Step 6: Claim Verification & Deterministic Rules (7:15 â€“ 9:15)

### A. What to Show
* In sidebar, click **Claim Verification** (`/claims`).
* Point to the top Status Summary tiles:
  * **Supported: 5** (green checkmark)
  * **Contradicted: 0**
  * **Insufficient evidence: 0**
  * **Unverified: 0**
* Point to the table displaying all 5 verified claims:
  * Row 1: `CLM_91BE3DFBE8EB` (`AUTH_FAILURE`) â€” *Authentication failed for user admin via password from 192.168.1.10*
  * Row 2: `CLM_A626A48FB432` (`AUTH_FAILURE`) â€” *Authentication failed for user admin via password from 192.168.1.10*
  * Row 3: `CLM_B44F1FD63AFD` (`AUTH_SUCCESS`) â€” *User admin authenticated successfully via password from 192.168.1.10*
  * Row 4: `CLM_D891A89C0031` (`SESSION_START`) â€” *User session opened for user admin(uid=1000)*
  * Row 5: `CLM_25A515198799` (`SESSION_START`) â€” *User session opened for user admin(uid=1000)*
* Click on Row 3 (`AUTH_SUCCESS`).
* Modal opens: Show **Verification Result**, **Rule ID: `RULE_AUTH_SUCCESS_V1`**, and the **Attribution Disclaimer**.

### B. What to Expect
* Summary bar matches table counts exactly (5 Supported).
* Detail modal displays deterministic evaluation parameters: matched row count: 1, verifier version: 1.0.0.
* Verification timestamp and rule logic are fully visible.

### C. What to Say
> *"This is the Claim Verification page. Here you see five structured atomic claims extracted from our evidence.*
>
> *Notice that all five are marked **SUPPORTED**. But what does 'SUPPORTED' actually mean in ForensicLens?*
>
> *We do **not** trust the LLM's opinion. When an extraction occurs, claims are initially inserted with status `UNVERIFIED`. Verification is executed by an independent subsystem: the **Deterministic Verification Engine**.*
>
> *The engine opens a strictly read-only SQLite connection using `PRAGMA query_only = ON`. It selects the formal verification rule registered for that claim typeâ€”in this case, `RULE_AUTH_SUCCESS_V1`. It runs parameterized SQL queries checking whether an event exists matching the claimed user `admin`, IP `192.168.1.10`, and event type `AUTH_SUCCESS`.*
>
> *If the attributes match, the status becomes `SUPPORTED`. If incompatible evidence was cited, it becomes `CONTRADICTED`. If no record resolves, it becomes `INSUFFICIENT_EVIDENCE`. And notice our explicit forensic note: observed attribute correlation establishes log correlation only; it does not establish physical human identity attribution."*

### D. What Happens Internally
* **Engine:** `DeterministicVerificationEngine` (`backend/app/verification/engine.py`).
* **Rules:** `PredicateRegistry` (`backend/app/verification/predicates.py`) executing `AuthSuccessPredicateRule` and `AuthFailurePredicateRule`.
* **Persistence:** `save_claim_verification` (`backend/app/verification/persistence.py`) atomically records the audit log into `claim_verifications` with append-only triggers.

### E. Why It Matters
This addresses the biggest critique of AI in law and forensics: *"How do you prevent hallucinations?"* Answer: We verify every claim using deterministic, non-AI relational logic before it is accepted.

### F. Transition
> *"Once claims are verified, they aggregate into the Findings dashboard."*

---

## Step 7: Findings Dashboard & Complete Provenance Chain (9:15 â€“ 10:45)

### A. What to Show
* In sidebar under Preview modules, click **Findings** (`/findings`).
* Point to the header: **Verified Findings (5)**.
* Show the 5 cards grouped under "Supported findings".
* Select Card 3 (`CLM_B44F1FD63AFD` â€” `AUTH_SUCCESS`).
* Point out the full provenance chain:
  1. Finding summary card: `confidence 100%`, `subject: admin`, `source_ip: 192.168.1.10`.
  2. Grounded Evidence Citations:
     * Evidence Artifact: `EV_EE8FB79900D34580` (`forensiclens_demo_auth.log`)
     * Line: `3` | Byte offsets: `218 â€“ 326`
     * Raw snippet: `Accepted password for admin from 192.168.1.10 port 51122 ssh2`

### B. What to Expect
* Page displays 5 clean finding rows.
* Contradicted section shows 0 rows.
* Each card shows confidence, timestamps, and expandable citation chips.

### C. What to Say
> *"On the Findings page, an investigator reviews the corroborated findings of the case. Notice that unverified hypotheses are strictly excluded from this screen.*
>
> *Let us examine finding `CLM_B44F1FD63AFD`. Here is the complete forensic chain of custody that ForensicLens guarantees:*
> - *At the top level, we have the corroborated finding: 'User admin authenticated successfully via password from 192.168.1.10'.*
> - *Underneath, we have the exact citation link: Evidence File `EV_EE8FB79900D34580`.*
> - *Drilling deeper, we have Line 3, byte start 218, byte end 326.*
> - *And finally, the verbatim log string.*
>
> *If an opposing legal counsel or external auditor demands proof, the examiner does not have to say 'the AI told me so'. They can point to the exact physical bytes in the hashed evidence file that proved the statement."*

### D. What Happens Internally
* **Service:** `getCaseFindings("CASE-DEMO")` (`frontend/src/services/findings.ts`).
* **API:** Queries `/api/cases/CASE-DEMO/claims?status=SUPPORTED`.
* **Data Model:** `Claim` model containing nested `EvidenceReference` objects.

### E. Why It Matters
Demonstrates the primary requirement of forensic software under international standards (ISO/IEC 27037): reproducibility and verifiability.

### F. Transition
> *"Technical findings are meaningless in a court of law without legal context. Let us now examine our Legal Mapping subsystem."*

---

## Step 8: Indian Statutory Legal Mapping & BSA Section 63 (10:45 â€“ 12:45)

### A. What to Show
* In sidebar under Analysis, click **Legal Mapping** (`/legal`).
* In Statutory Discovery search bar, type: `BSA Section 63`
* Click **Search Provisions**.
* Point to the exact match banner:
  * **EXACT CITATION MATCH**
  * Title: *Conditions for admissibility of electronic records*
  * Act: *Bharatiya Sakshya Adhiniyam, 2023 (Section 63)*
  * Status: `IN_FORCE` | Classification: `EVIDENTIARY`
* Click **View Provision Details**:
  * Point to the 5 statutory elements:
    1. `lawful_control_regular_use`
    2. `regular_feeding_ordinary_course`
    3. `proper_operation_material_period`
    4. `accurate_reproduction`
    5. `examiner_certificate_execution`
* Demonstrate **Temporal Assessment Form**:
  * Set Proceeding Date: `2024-07-02`
  * Set Proceeding Type: `INVESTIGATION`
  * Click **Assess Temporal Status** $\to$ Badge shows: **`CURRENT_IN_FORCE`**
  * Set Proceeding Date to prior date: `2024-01-01` $\to$ Badge shows: **`NOT_COMMENCED_ON_DATE`**

### B. What to Expect
* Exact citation resolution triggers in <5ms from local SQLite legal corpus (`legal_kb.db`).
* Modal displays complete canonical statutory text, enactment dates, and 5 discrete statutory elements.
* Temporal assessment accurately toggles based on the milestone transition date of July 1, 2024 (commencement of BSA/BNS/BNSS).

### C. What to Say
> *"This is our Legal Mapping module. ForensicLens bridges the gap between digital evidence and Indian statutory law.*
>
> *Notice our search for `BSA Section 63`. The system immediately recognizes this as an exact citation match for the **Bharatiya Sakshya Adhiniyam, 2023**, which replaced Section 65B of the Indian Evidence Act for the admissibility of electronic records.*
>
> *Look at the statutory elements: Section 63 specifies five distinct legal conditions: lawful control during regular use, regular feeding of data, proper device operation, accurate reproduction, and execution of an examiner certificate.*
>
> *Now, observe our **Temporal Assessment Engine**. Indian criminal law underwent a historic overhaul on July 1, 2024. If an alleged cyber offense or proceeding took place before July 1, 2024, the Indian Evidence Act applies. If it commenced on or after July 1, 2024, the BSA applies under the transitional savings provisions of Section 531 of the BNSS.*
>
> *When I input proceeding date July 2, 2024, the system validates the provision as `CURRENT_IN_FORCE`. If I select a pre-commencement date, it alerts the investigator that the section was not yet in force. ForensicLens prevents an investigator from relying on repealed statutes or citing superseded provisions in court."*

### D. What Happens Internally
* **Database:** `data/legal/legal_kb.db` (curated statutory corpus of BSA, BNS, BNSS, and IT Act).
* **Endpoints:**
  * `POST /api/legal/resolve` & `POST /api/legal/search` (`backend/app/api/legal.py`).
  * `POST /api/legal/temporal-assessment` invoking `evaluate_temporal_applicability` (`backend/app/legal/temporal.py`).
* **Case Schema (Migration 007):** Supports case-level element mapping in `case_legal_mappings` and `case_legal_element_evaluations`.

### E. Why It Matters
This is a standout innovation rarely seen in B.Tech projects: integrating statutory transition gating with forensic log artifacts. Evaluators will recognize the immense practical value under current Indian law.

### F. Transition
> *"To bring everything together, let us review the end-to-end system architecture."*

---

## Step 9: Architecture & Technical Summary (12:45 â€“ 14:00)

### A. What to Show
* Switch back to **Overview** (`/dashboard`).
* Summarize the end-to-end journey from the Dashboard metrics.

### B. What to Say
> *"To summarize our technical implementation:*
> 1. *Our **Frontend** is built with React 18, TypeScript, and Tailwind CSS using Vite, delivering a responsive, accessible interface with zero third-party telemetry.*
> 2. *Our **Backend** is built with FastAPI and Python 3.10, structured with clean separation across routing, domain services, and persistence.*
> 3. *Our **Database Tier** uses per-case isolated SQLite instances with SQLite FTS5 for sub-20ms keyword indexing, and schema migrations managed through versioned, checksum-verified SQL scripts up to Version 7.*
> 4. *Our **Verification Engine** implements deterministic predicate rules with strictly read-only connections and append-only trigger protection, proving claims through parameterized relational queries.*
> 5. *And our **Legal Subsystem** incorporates Indian cyber law and transitional temporal gating.*
>
> *ForensicLens proves that modern AI workflows can be integrated into digital forensics safely, transparently, and verifiably without sacrificing evidence integrity or chain of custody."*

---

## Step 10: Formal Closing Statement (14:00 â€“ 14:30)

> *"In conclusion, ForensicLens demonstrates that the future of digital forensics lies not in blind automation, but in verifiable assistance. By combining cryptographic hashing, normalized event timelines, fast local retrieval, and deterministic verification with legal awareness, we empower examiners to produce court-defensible forensic findings.*
>
> *Thank you, professors. I am now ready to take your questions."*

---

# 5-Minute Compressed Walkthrough ("Elevator Demo")

Use this version if the evaluator panel says: *"You only have 5 minutes, show us the working software quickly."*

* **Minute 1: Problem & Architecture (Dashboard):**
  Open `http://127.0.0.1:3000/dashboard`.
  *"ForensicLens is an offline-first, verifiable digital forensics platform. It solves log overload by combining cryptographic evidence integrity with AI extraction and deterministic verification. Notice we are in `CASE-DEMO`, running 100% locally in API Mode."*
* **Minute 2: Evidence & Parsing (Evidence & Events):**
  Click **Evidence** (`/evidence`) $\to$ Click **Event Explorer** (`/events`).
  *"Here is our evidence: `forensiclens_demo_auth.log`, sealed with SHA-256. Our OpenSSH parser normalizes it into 9 structured events, retaining exact byte-level provenance back to the raw log."*
* **Minute 3: Retrieval & Claims (Retrieval & Claims):**
  Click **Retrieval Explorer** (`/retrieval`) $\to$ Search `admin` in Keyword mode (8 results in 10ms).
  Click **Claim Verification** (`/claims`).
  *"We extract atomic claims from search context. Here are 5 extracted claims. Notice they are verified as `SUPPORTED`. Crucially, we do not trust the AI: our Deterministic Verification Engine evaluates parameterized read-only SQL rules against evidence records to corroborate each claim."*
* **Minute 4: Findings Provenance (Findings):**
  Click **Findings** (`/findings`).
  *"All 5 verified findings appear here. Each finding links through a complete provenance chain: Finding $\to$ Claim $\to$ Evidence ID $\to$ Line Number $\to$ Raw Log Snippet."*
* **Minute 5: Legal Mapping & Conclusion (Legal):**
  Click **Legal Mapping** (`/legal`) $\to$ Search `BSA Section 63`.
  *"Finally, we bridge evidence to Indian cyber law. BSA Section 63 governs electronic admissibility. Our temporal engine checks commencement dates under BNSS transitional provisions to ensure legal validity. In summary, ForensicLens delivers verifiable, offline-first forensics."*

---

*End of Master Demonstration Script.*
