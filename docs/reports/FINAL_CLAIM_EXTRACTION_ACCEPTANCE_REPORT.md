# ForensicLens â€” Final Acceptance Report: Real Claim Extraction & Deterministic Verification

**Date:** 2026-11-29
**LLM Provider:** `llama_cpp` (`data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf`, `llmModelAvailable: true`)
**Protected Cases Preserved:** `CASE-3E876C3B` and `CASE-DEMO` were not modified. Both temporary test cases (`CASE-01C9A566`, `CASE-F5F9FEB6`) were automatically removed after verification.

---

## 1. Root-Cause Diagnosis of Earlier `claimsCount=0`

Inspection of `backend/app/investigation/pipeline.py` and the earlier `scratch/run_c2_e2e_demo.py` script identified two reasons the earlier E2E run reported `claimsCount=0`:
1. **Response key mismatch in the E2E script:** `POST /api/cases/{case_id}/investigate` returns `"claimsCount"` and `"verifiedClaims"` (not `"claims"`).
2. **Retrieval scope on broad summary prompt:** With `KEYWORD_ONLY` FTS5 search and a broad summary prompt on a 4-line log, candidate retrieval yielded fewer/no matching records for extraction, whereas targeted forensic queries (or `HYBRID` retrieval) returned matching records and produced real LLM-extracted claims.

No code defect was found in `ClaimExtractor`, `DeterministicVerificationEngine`, or persistence; no source files were modified for this acceptance check.

---

## 2. Test Execution & Commands

### Backend Startup
```powershell
$env:LLM_PROVIDER="llama_cpp"
$env:LLM_MODEL_PATH="qwen2.5-1.5b-instruct-q4_k_m.gguf"
Set-Location backend
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

### Synthetic OpenSSH Evidence Sample (6 lines)
```text
Nov 29 10:15:01 bastion01 sshd[4101]: Failed password for invalid user admin from 203.0.113.45 port 54321 ssh2
Nov 29 10:15:04 bastion01 sshd[4101]: Failed password for invalid user admin from 203.0.113.45 port 54321 ssh2
Nov 29 10:15:08 bastion01 sshd[4101]: Failed password for root from 203.0.113.45 port 54322 ssh2
Nov 29 10:15:12 bastion01 sshd[4102]: Accepted publickey for alice from 10.0.0.15 port 55110 ssh2
Nov 29 10:15:15 bastion01 sshd[4102]: pam_unix(sshd:session): session opened for user alice(uid=1001) by (uid=0)
Nov 29 10:16:00 bastion01 sudo[4120]: alice : TTY=pts/0 ; PWD=/home/alice ; USER=root ; COMMAND=/bin/cat /etc/shadow
```

### Acceptance Harness Command
```powershell
backend\.venv\Scripts\python.exe C:\Users\siddh\.gemini\antigravity\brain\cc9ff4c5-d8f5-4695-b961-c95a7fc76a76\scratch\run_claim_extraction_acceptance.py
```

---

## 3. Observed Results

### Run A â€” `KEYWORD_ONLY` (`CASE-01C9A566`, Unsupported Claim Rejection)
- **Parsing & Indexing:** `6/6` OpenSSH records parsed (`eventsCount=6`, `coverageRatio=1.0`), `6` indexed.
- **Investigation:** `POST /api/cases/CASE-01C9A566/investigate` (`query="Failed password SSH login attempts and sudo command execution by alice"`, `retrievalMode="KEYWORD_ONLY"`, `privacyLevel="L1"`) -> `HTTP 200`, `status="COMPLETED"`, latency `18.46s`, `claimsCount=1`.
- **Extracted Claim (`CLM_8B9F697DFB60`):**
  - `extractionMethod`: `"LLM_ASSISTED"`
  - `claimType`: `"SESSION_START"`
  - `statement`: `"Session opened for user alice"` (`confidence=1.0`)
  - `citation`: `evidenceId="EV_5F31BF279DAD4CF3"`, `rawRecordId="RAW_EV_5F31BF279DAD4CF3_6"` (which is the `sudo` command line, not the `pam_unix` session-open line).
- **Deterministic Verification Result:** **`UNVERIFIED`** (`RULE_SESSION_START_V1`, `VRF_4EC460C0A05E`):
  - Explanation: `"Claim is UNVERIFIED: Cited events do not record session opened lifecycle markers."`
  - Confirms that even when `qwen2.5-1.5b` outputs `confidence=1.0` on a valid `rawRecordId`, the deterministic verifier refuses to mark an unsupported claim `SUPPORTED`.

### Run B â€” `HYBRID` (`CASE-F5F9FEB6`, Supported Claim + Hallucinated Citation Rejection)
- **Parsing & Indexing:** `6/6` OpenSSH records parsed (`eventsCount=6`, `coverageRatio=1.0`), `6` indexed.
- **Investigation:** `POST /api/cases/CASE-F5F9FEB6/investigate` (`query="Failed password for invalid user admin from 203.0.113.45"`, `retrievalMode="HYBRID"`, `privacyLevel="L1"`) -> `HTTP 200`, `status="COMPLETED"`, latency `43.03s`, `retrievedCount=6`, `sqlMatchedCount=2`, `claimsCount=1`.
- **Extracted & Persisted Claim (`CLM_A0222748EF9C`):**
  - `extractionMethod`: `"LLM_ASSISTED"`
  - `claimType`: `"AUTH_FAILURE"`
  - `statement`: `"Failed password for invalid user admin from 203.0.113.45"` (`subject="admin"`, `action="FAILED_PASSWORD"`, `sourceIp="203.0.113.45"`, `sourcePort=54321`, `confidence=1.0`)
  - `citation`: `evidenceId="EV_BAFD5A0611934DE9"`, `rawRecordId="RAW_EV_BAFD5A0611934DE9_1"`, `eventId="EVT_EV_BAFD5A0611934DE9_1"` (valid citation)
- **Deterministic Verification Result:** **`SUPPORTED`** (`RULE_AUTH_FAILURE_V1`, `EXACT_AUTH_FAILURE_MATCH`, `VRF_92D3D18CD7FA`, `matchedRowCount=1`):
  - Explanation: `"Claim is SUPPORTED: Matched 1 normalized AUTH_FAILURE/INVALID_USER record(s). Forensic note: Observed attribute correspondence (username, IP, timestamp) establishes log-level evidence correlation only; it does not establish physical human operator identity attribution."`
- **Citation Grounding Guardrail (Claims #2 & #3):**
  - Qwen2.5-1.5B emitted two additional candidate claims citing truncated record ID `'RAW_EV_BAFD5A0611934DE9'` (missing the `_N` record suffix).
  - `ClaimExtractor` rejected both citations (`"Citation rejected in claim #2/#3: cited record 'RAW_EV_BAFD5A0611934DE9' does not exist in originating batch candidate set."`) and discarded both claims (`"zero valid evidence citations remain"`).

---

## 4. Limitations Observed

1. **Small Quantized Local Model Yield (`qwen2.5-1.5b-instruct-q4_k_m.gguf`):** On a 6-record batch, the 1.5B model occasionally emits truncated `raw_record_id` values or mismatches a claim type to a neighboring record; the citation validator and deterministic verifier correctly catch and reject/downgrade these rather than allowing ungrounded `SUPPORTED` claims.
2. **CPU Inference Latency:** End-to-end investigation latency with `llama_cpp` on CPU was `18.46s` (`KEYWORD_ONLY`, 1 candidate) and `43.03s` (`HYBRID`, 6 candidates).
3. **Frontend UI Check:** Frontend `InvestigationPage.tsx` and `FindingsPage.tsx` integration tests (`140 passed, 0 failed` in `npm test`) and browser CDP checks were previously verified; this acceptance run verified the persisted `/api/cases/{case_id}/claims` output directly from the live backend.
