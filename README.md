# ForensicLens

**Privacy-Preserving Digital Forensics Investigation with Hybrid Retrieval and Indian Legal Provision Mapping**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Status](https://img.shields.io/badge/Status-Academic%20Prototype%20(C2%20Verified)-success)

**ForensicLens** is an offline-first digital forensics investigation platform built for local, privacy-conscious log analysis, deterministic claim verification, and Indian statutory provision mapping on commodity hardware.

---

## Overview

Digital forensic investigations frequently involve fragmented, high-volume system logs where sensitive personal and operational identifiers (usernames, IP addresses, emails, credentials) are intermingled with security-relevant events. Keyword search alone misses semantic context, while sending raw forensic artifacts to external cloud LLMs introduces privacy, custody, and reproducibility risks.

ForensicLens addresses these challenges by combining:
1. **Case-isolated local storage** with SHA-256 artifact hashing and byte-offset provenance.
2. **Hybrid retrieval** fusing SQLite FTS5 lexical search and ChromaDB dense vector search via Reciprocal Rank Fusion (RRF) and cross-encoder reranking.
3. **Privacy-gated local LLM inference** (`llama.cpp` / GGUF) paired with a **deterministic SQLite verification engine** that independently evaluates every extracted claim against persisted records.
4. **Indian statutory decision support** mapping forensic indicators to curated provisions of the Bharatiya Nyaya Sanhita (BNS), Bharatiya Sakshya Adhiniyam (BSA), and Information Technology Act (IT Act).

---

## Key Implemented Capabilities

### UI-Integrated & End-to-End Capabilities
1. **Case & Evidence Management (`CasesPage`, `CaseDetailPage`, `EvidencePage`):** Create and switch isolated cases (`CASE-<ID>`); ingest log files into content-addressed storage (`data/cases/<case_id>/evidence/objects/`).
2. **Evidence Integrity & Provenance (`EvidencePage`):** Compute SHA-256 digests on ingestion, store byte-range/line provenance, and trigger live on-demand cryptographic re-verification (`POST /api/cases/{case_id}/evidence/{evidence_id}/verify`), logging results to the audit ledger.
3. **Multi-Format Log Parsing (`EvidencePage`, `EventsPage`):** Parse OpenSSH (`OPENSSH`), generic syslog (`SYSLOG`), Apache access (`APACHE`), and generic text (`GENERIC`) logs into normalized `events` with timestamp normalization and IP scope tagging (`PUBLIC`/`PRIVATE`).
4. **Hybrid Retrieval & Reranking (`RetrievalPage`):** Index case records into SQLite FTS5 and ChromaDB (`BAAI/bge-small-en-v1.5`), and query across `KEYWORD_ONLY`, `SEMANTIC_ONLY`, `HYBRID` (RRF, $k=60$), and `HYBRID_RERANKED` (`BAAI/bge-reranker-base`).
5. **Local LLM-Assisted Investigation (`InvestigationPage`, `InvestigationWorkflowPage`):** Compile natural-language questions into constrained Query IR, retrieve candidate evidence, mask PII via the Privacy Gateway, and run local `Qwen2.5-1.5B-Instruct Q4_K_M` inference (`LLM_PROVIDER=llama_cpp`) or deterministic/test-double modes.
6. **Claim Extraction & Deterministic Verification (`ClaimVerificationPage`, `FindingsPage`):** Extract structured claims with strict `raw_record_id`/`event_id` citation grounding; evaluate claims independently via read-only SQLite rules (`PRAGMA query_only = ON`) into `SUPPORTED`, `CONTRADICTED`, `UNVERIFIED`, or `INSUFFICIENT_EVIDENCE`.
7. **Timeline & Session Reconstruction (`TimelinePage`, `SessionsPage`):** Reconstruct chronological ASC/DESC event timelines and grouped user/IP sessions.
8. **Intelligence & Correlation Analysis (`IntelligencePage`):** View extracted entities (`canonicalValue`), cross-source correlations, temporal attack presets, clock-skew/log-gap integrity findings, offline IP classification, MITRE ATT&CK behaviour mappings, competing hypotheses with counter-evidence, and entity-event graph retrieval.
9. **Indian Legal Provision Retrieval & Mapping (`LegalPage`):** Resolve exact statutory citations, search the curated 8-provision SQLite legal knowledge base (`data/legal/legal_kb.db`), evaluate statutory temporal applicability, map provisions to cases, assess offence elements, and link supporting evidence.
10. **Privacy Pseudonymization & Authorized Re-identification (`PrivacyPage`):** Configure per-case redaction tiers (`L0`–`L3` with explicit `L0` confirmation), preview pseudonymization, and execute credential-verified token re-identification (`X-Examiner-Token`) backed by a case-scoped vault.
11. **Tamper-Evident Audit Ledger (`AuditPage`):** Record case actions in an append-only hash-chained `audit_records` table and verify chain integrity (`POST /api/cases/{case_id}/audit/verify`).
12. **Investigation Reporting (`ReportsPage`):** Generate verifiable HTML, Markdown, and JSON investigation reports with content/audit hashes, plus watermarked **DRAFT** BSA Section 63(4) electronic evidence certificate templates.

### Backend-Only / Partial Capabilities
- **Multilingual Normalization & Retrieval (`/api/cases/{case_id}/retrieval/multilingual`):** Backend Hindi/Hinglish normalization + FTS5 lexical search is implemented; dense cross-lingual embeddings remain **partial** because `BAAI/bge-m3` is not installed in the local HuggingFace cache.

---

## System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript SPA<br/>(127.0.0.1:5173)"] -->|REST / JSON| API["FastAPI Backend<br/>(127.0.0.1:8000)"]

    subgraph Core["Backend Subsystems"]
        ING["Case & Evidence Ingestion<br/>(SHA-256 + Parsers)"]
        PRIV["Privacy Gateway & Vault<br/>(L0-L3, SHA-256-CTR + HMAC)"]
        RET["Hybrid Retrieval<br/>(FTS5 + ChromaDB + RRF + Reranker)"]
        LLM["Local LLM Runner<br/>(llama.cpp / Qwen2.5-1.5B GGUF)"]
        VER["Deterministic Verifier<br/>(Read-Only SQLite Rules)"]
        INTEL["Correlation, Timeline,<br/>ATT&CK & Hypotheses"]
        LEG["Indian Legal Engine<br/>(Exact Citation + Hybrid + Temporal)"]
        AUD["Audit & Reporting<br/>(Hash Chain + BSA s.63 Draft)"]
    end

    API --> ING & PRIV & RET & LLM & VER & INTEL & LEG & AUD

    subgraph Storage["Local Storage & Models (Offline)"]
        DB[("Per-Case SQLite + FTS5<br/>data/cases/<id>/case.db")]
        VEC[("ChromaDB Vectors<br/>data/cases/<id>/chroma/")]
        LKB[("Curated Legal KB<br/>data/legal/legal_kb.db")]
        MOD["Local Weights<br/>Qwen GGUF + BGE Models"]
    end

    ING & VER & INTEL & AUD --> DB
    RET --> DB & VEC & MOD
    PRIV --> DB
    LLM --> MOD
    LEG --> LKB & DB
```

---

## Technology Stack

| Layer | Technologies & Verified Versions |
|---|---|
| **Frontend** | React `18.3.1`, TypeScript `5.6.3`, Vite `6.0.1`, Tailwind CSS `3.4.16`, React Router `6.28.0`, Lucide Icons `0.468.0`, Sonner `1.7.1` |
| **Backend** | Python `3.10+`, FastAPI `0.162.0`, Pydantic `2.14.2`, Uvicorn `0.54.0`, `python-multipart` |
| **Database & Retrieval** | SQLite with FTS5 (per-case `case.db`), ChromaDB `1.5.9` (local embedded, telemetry disabled), Reciprocal Rank Fusion ($k=60$) |
| **AI / ML** | `sentence-transformers` `6.2.0` (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`), `transformers` `5.20.2`, `torch` `2.14.1+cpu`, optional `llama-cpp-python` `0.3.19` (`qwen2.5-1.5b-instruct-q4_k_m.gguf`) |
| **Security & Privacy** | Case-scoped SHA-256-CTR + HMAC-SHA256 privacy vault, `hmac.compare_digest` examiner token verification, SHA-256 evidence & audit hash chaining |
| **Infrastructure & Testing** | Docker Compose (`127.0.0.1` binding, internal network), `pytest` `9.2.0`, Node built-in test runner (`node --test`) |

---

## Investigation Workflow

```mermaid
flowchart TD
    A["1. Create Case<br/>(Isolated case.db)"] --> B["2. Upload Evidence<br/>(Content-Addressed Storage)"]
    B --> C["3. Hash & Verify Integrity<br/>(SHA-256 + Audit Log)"]
    C --> D["4. Parse & Index<br/>(Events + FTS5 + ChromaDB)"]
    D --> E["5. Hybrid Retrieval<br/>(Lexical + Dense + RRF + Rerank)"]
    E --> F["6. Privacy-Masked Query<br/>(L0-L3 + Prompt Isolation)"]
    F --> G["7. Local LLM Extraction<br/>(Grounded Claim Proposals)"]
    G --> H["8. Deterministic Verification<br/>(Read-Only SQLite Rules)"]
    H --> I["9. Timeline, Intelligence & Legal Mapping<br/>(Sessions, ATT&CK, BNS/BSA/IT Act)"]
    I --> J["10. Reports & Audit Verification<br/>(HTML/MD/JSON + BSA s.63 Draft + Chain Check)"]
```

---

## Privacy and Security

ForensicLens implements layered software controls for sensitive forensic workflows:
- **Case-Level Data Separation:** Each case uses an isolated directory and SQLite database (`data/cases/<case_id>/case.db`) with identifier validation (`SAFE_ID_REGEX`) to block path traversal.
- **Evidence Hashing & Provenance:** Artifacts are SHA-256 hashed on ingestion, tracked with byte offsets/line numbers, and re-verifiable on demand.
- **Pseudonymization Tiers (`L0`–`L3`):** Configurable per-case masking (`L0` unredacted with explicit confirmation, `L1` basic PII/secret redaction, `L2` deterministic vault tokenization preserving private RFC1918 IPs, `L3` strict tokenization). The current vault encrypts tokens using **SHA-256-CTR + HMAC-SHA256** (not AES-GCM), and case databases use **SQLite + FTS5** (not SQLCipher).
- **Credential-Verified Re-identification:** `POST /api/cases/{case_id}/privacy/reidentify` authenticates examiners via `X-Examiner-Token` against `FORENSICLENS_EXAMINER_TOKENS` (`hmac.compare_digest`) and enforces `FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS` independently of request body flags. Unconfigured credentials fail closed (`503`/`403`), header mismatches are rejected (`403`), and production mode disables header-based auth (`403`) pending an external identity provider.
- **Prompt-Injection Isolation & Read-Only Verification:** Untrusted log text is XML/CDATA-isolated before LLM prompting, and `DeterministicVerificationEngine` executes over read-only SQLite connections (`PRAGMA query_only = ON`).
- **Audit-Chain Verification & Offline Behavior:** Security-sensitive operations append to `audit_records` with SHA-256 hash chaining. Software-level offline flags (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `CHROMA_TELEMETRY=false`) disable external calls at runtime; this does not constitute physical air-gapping, WORM storage, or guaranteed court admissibility.

---

## Demonstration and Verification

The following results were observed during the **November 29, 2026** verification run on temporary test cases (`CASE-3E876C3B` and `CASE-DEMO` preserved unmodified):

- **Backend Targeted Pytest Suites:** `163 passed, 1 skipped, 0 failed` across 11 targeted suites (`test_legal_api.py` `57/57`; `test_privacy_gateway.py` `4/4`; `test_foundations_integrity_auth.py` `4/4`; plus evidence, parser, retrieval, verification, timeline, audit, and reporting suites). *(The full backend suite was not run in a single process to avoid simultaneous multi-GB GGUF allocations.)*
- **Frontend Tests & Build:** `140 passed, 0 failed` across 28 suites (`npm test` against live backend); `tsc --noEmit && vite build` passed with `0` errors.
- **Headless Chrome CDP Verification:** `0` console errors, `0` page errors, and `0` horizontal overflow across desktop (`1440×900`) and mobile (`375×812`) checks.
- **Fresh-Case End-to-End & Security Run (`LLM_PROVIDER=llama_cpp`, `67.17s`):** Verified case creation, evidence upload/SHA-256 verification, OpenSSH parsing, all 4 retrieval modes (`KEYWORD_ONLY`, `SEMANTIC_ONLY`, `HYBRID`, `HYBRID_RERANKED`), Qwen2.5-1.5B investigation (`49.2s`) with prompt-injection detection (`promptInjectionSignalsDetected=1`), credential-verified privacy re-identification (`401`/`403`/`200` + cross-case `0` replacements), legal mapping, BSA Section 63 `DRAFT` certificate generation, HTML report export, and `auditChainValid=true`.

> **Note:** These figures reflect the November 29, 2026 verification run in the author's local Windows environment and are not permanent cross-environment guarantees. See [Benchmarks](docs/research/BENCHMARKS.md) and [Evaluation](docs/research/EVALUATION.md) for methodology.

---

## Installation and Setup

### Prerequisites
- Python `3.10+` (tested on `3.10.11`)
- Node.js `18+` / `npm` (tested on Node `v24.12.0`)
- Local model artifacts (manual placement; no automatic downloads in offline mode)

### 1. Clone and Configure Environment
```powershell
git clone <repository-url>
cd forensiclens
Copy-Item .env.example .env
```

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Optional local LLM inference support (`LLM_PROVIDER=llama_cpp`, Windows CPU wheel):
```powershell
.venv\Scripts\python.exe -m pip install --no-deps --only-binary=:all: --require-hashes -r requirements-llm.txt
```

Place `qwen2.5-1.5b-instruct-q4_k_m.gguf` (`1,117,320,736` bytes, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`) in `data/models/`, and ensure `BAAI/bge-small-en-v1.5` and `BAAI/bge-reranker-base` are staged in your local HuggingFace cache when running `SEMANTIC_ONLY`/`HYBRID` modes offline.

### 3. Frontend Setup
```powershell
cd ..\frontend
Copy-Item .env.example .env
npm ci
```

### 4. Start the Application
Runtime directories (`data/cases/`, `data/legal/`, `data/models/`) and `data/legal/legal_kb.db` initialize automatically on backend startup; per-case databases (`data/cases/<case_id>/case.db`) are created and migrated automatically when a case is created.

See [Setup Guide](docs/SETUP.md), [Environment Reference](docs/ENVIRONMENT.md), and [Troubleshooting](docs/TROUBLESHOOTING.md) for full details and Docker instructions (`docker compose up --build`).

**Backend (PowerShell, from repo root):**
```powershell
$env:LLM_PROVIDER = "llama_cpp"
$env:LLM_MODEL_PATH = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
$env:FORENSICLENS_EXAMINER_TOKENS = "EXAMINER-LEAD:<set-lead-secret>"
$env:FORENSICLENS_REIDENTIFY_ALLOWED_EXAMINERS = "EXAMINER-LEAD"
Set-Location backend
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Frontend (separate terminal, from repo root):**
```powershell
Set-Location frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Access the UI at `http://127.0.0.1:5173/` and API health at `http://127.0.0.1:8000/api/health`.

---

## Project Structure

```text
forensiclens/
├── README.md
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── requirements-llm.txt
│   ├── app/
│   │   ├── api/            # FastAPI routers & auth dependencies
│   │   ├── audit/          # Hash-chained audit ledger
│   │   ├── behaviour/      # MITRE ATT&CK mapping
│   │   ├── cases/          # Case SQLite DB lifecycle
│   │   ├── correlation/    # Sessions, entities, patterns & integrity
│   │   ├── evidence/       # Content-addressed storage & SHA-256 verify
│   │   ├── investigation/  # Grounded investigation orchestrator
│   │   ├── legal/          # Indian statutory KB & temporal gating
│   │   ├── llm/            # llama.cpp & deterministic/fake providers
│   │   ├── parsers/        # OpenSSH, Syslog, Apache & Generic parsers
│   │   ├── privacy/        # L0-L3 gateway & SHA-256-CTR/HMAC vault
│   │   ├── reports/        # HTML/MD/JSON & BSA s.63 draft generator
│   │   ├── retrieval/      # FTS5, ChromaDB, RRF, reranker & graph
│   │   └── verification/   # Claim extraction & deterministic rules
│   └── tests/              # Pytest unit, security & integration suites
├── frontend/
│   ├── package.json
│   ├── src/
│   │   ├── components/     # Layout shell & UI primitives
│   │   ├── context/        # Active case & theme state
│   │   ├── pages/          # 18 investigative workspace views
│   │   ├── routes/         # React Router configuration
│   │   ├── services/       # Typed REST API clients
│   │   └── types/          # TypeScript domain contracts
│   └── tests/              # Node built-in unit & integration tests
├── data/                   # Runtime cases, legal KB & models (gitignored)
├── scripts/
└── docs/
    ├── README.md
    ├── PRD.md
    ├── ARCHITECTURE.md
    ├── DATABASE.md
    ├── DESIGN_SYSTEM.md
    ├── BACKEND_SECURITY_AND_PRIVACY.md
    ├── research/
    ├── implementation/
    └── reports/
```

---

## Documentation

- [Documentation Index](docs/README.md)
- [Product Requirements Document (PRD)](docs/PRD.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE.md)
- [Design System](docs/DESIGN_SYSTEM.md)
- [Backend Security & Privacy](docs/BACKEND_SECURITY_AND_PRIVACY.md)
- [Empirical Benchmarks](docs/research/BENCHMARKS.md)
- [Quality Evaluation](docs/research/EVALUATION.md)
- [Implementation Milestone Summaries](docs/implementation/C2_COMPLETION_SUMMARY.md) ([B3](docs/implementation/B3_LLM_PIPELINE_SUMMARY.md), [B4](docs/implementation/B4_LEGAL_AND_REPORTING_SUMMARY.md), [B5](docs/implementation/B5_FRONTEND_REDESIGN_SUMMARY.md))
- [Final Project Completion Audit](docs/reports/FINAL_PROJECT_COMPLETION_AUDIT.md)
- [Final Claim Extraction Acceptance Report](docs/reports/FINAL_CLAIM_EXTRACTION_ACCEPTANCE_REPORT.md)

---

## Limitations and Future Scope

- **Partial Multilingual Dense Retrieval:** Hindi/Hinglish normalization + FTS5 lexical search is implemented; dense cross-lingual embeddings remain unavailable without `BAAI/bge-m3`.
- **CPU Inference Latency & Yield:** Local `qwen2.5-1.5b-instruct-q4_k_m.gguf` CPU inference takes ~18–49 seconds per investigation and can emit mismatched or truncated citations, which the citation validator rejects or the deterministic verifier marks `UNVERIFIED`.
- **Production Authentication:** Header-based examiner credentials (`FORENSICLENS_EXAMINER_TOKENS`) are rejected in `production` mode (`HTTP 403`); production deployment requires an external identity provider (OIDC/OAuth2 proxy or mTLS).
- **Storage & Vault Cryptography:** `CasePrivacyVault` uses SHA-256-CTR + HMAC-SHA256 and case databases use SQLite + FTS5; AES-256-GCM and SQLCipher database-at-rest encryption remain future hardening items.

---

## Disclaimer

ForensicLens is an academic and research prototype. Automated timeline correlations, MITRE ATT&CK mappings, statutory provision suggestions, and BSA Section 63(4) **DRAFT** certificate templates provide investigative decision support only; they do not constitute legal advice, establish physical operator attribution, or guarantee courtroom admissibility without independent human verification and formal execution.

---

## License and Acknowledgements

No `LICENSE` file is currently present in the repository; licensing terms have not yet been specified.

Built with open-source components including FastAPI, SQLite FTS5, ChromaDB, Sentence-Transformers (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`), `llama-cpp-python`, Qwen2.5-1.5B-Instruct, React, Vite, and Tailwind CSS.
