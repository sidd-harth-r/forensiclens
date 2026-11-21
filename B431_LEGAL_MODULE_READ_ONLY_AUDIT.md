# ForensicLens B4.3.1 — Legal Module Read-Only Audit Report

**Date:** 2026-11-21  
**Audit Type:** Strict Read-Only Repository & Architecture Inspection  
**Baseline Git Commit:** `5f52df6` / `318db7f`  
**Target:** Indian Legal Provision Mapping Module (BNS, BNSS, BSA, IT Act, DPDP Act)  
**Architecture:** 4-Pillar Hybrid Legal Mapping Architecture  

---

## Executive Summary

This read-only audit establishes the exact state of forensic legal mapping capabilities, database schemas, statutory fixtures, retrieval infrastructure, and APIs across the ForensicLens repository.

ForensicLens requires a **4-Pillar Hybrid Architecture** for Indian legal provision mapping:
1. **Deterministic legal rules and element assessment:** Rule-based matching between observed forensic behaviours/evidence and statutory ingredients, strictly segregating observable facts from elements requiring human judgment (such as *mens rea* or intent).
2. **Hybrid retrieval using SQLite FTS5 and ChromaDB:** Dual lexical and dense semantic indexing over verified statutory provisions with Reciprocal Rank Fusion (RRF) and cross-encoder reranking.
3. **Local LLM assistance:** Grounded natural-language explanations and candidate mapping using the offline Qwen GGUF model via `llama.cpp`, with mandatory closed-set validation against canonical `legal_id` identifiers.
4. **Investigator review and acceptance:** Human-in-the-loop validation where the system presents candidate provisions with clear caveats and disclaimers, requiring explicit investigator confirmation before persisting mappings to the case record.

### Key Audit Findings

- **Existing Legal Data:** Only 4 sample statutory provisions exist in the frontend (`frontend/src/fixtures/legal.ts`), representing curated AI summaries rather than raw gazette texts. No raw statutory files (PDF, HTML, JSON, CSV) exist anywhere in `backend/` or `data/`.
- **Database Schema:** A global legal database DDL (`initialize_legal_kb`) already exists in `backend/app/cases/database.py` with tables `legal_provisions` and `legal_elements`, tested in `backend/tests/test_database.py`. However, this database is not yet instantiated or populated on disk in `data/`, and no case-level table exists to persist investigator-accepted legal mappings.
- **Retrieval Infrastructure:** The retrieval pipeline (`backend/app/retrieval/`) possesses production-grade SQLite FTS5 lexical search, ChromaDB vector storage, local BGE embeddings (`BAAI/bge-small-en-v1.5`), RRF fusion, and BGE cross-encoder reranking. These components are currently case-scoped for log records and events, but their core algorithms and modules can be directly reused for global statutory retrieval.
- **Backend APIs:** No legal-related FastAPI routes, routers, or controllers exist. The directory `backend/app/legal/` contains only `.gitkeep`.
- **Frontend UI:** `frontend/src/pages/LegalPage.tsx` exists as a static preview UI displaying fixtures, with legal status filtering (`IN_FORCE`, `SUPERSEDED`, `STRUCK_DOWN`), expandable accordion rows, and element badges. It has zero live API integration.

---

## 1. Audit of Existing Legal Data

A systematic scan of the entire codebase was conducted for Indian Acts, statutes, sections, legal fixtures, and related text corpuses.

```
Searched patterns: BNS, BNSS, BSA, IT Act, DPDP, IEA, IPC, CrPC, legal_provisions, legal_elements
File formats evaluated: .ts, .py, .sql, .json, .csv, .md, .txt, .pdf
```

### 1.1 Repository Legal Data Inventory

| File Path | Act & Year | Provisions Referenced | Format | Representation | Text Type | Amendment / Supersession Status | Legal Elements Broken Down | Gazette / Source URI Included |
|---|---|---|---|---|---|---|---|---|
| `frontend/src/fixtures/legal.ts` | Bharatiya Sakshya Adhiniyam, 2023 | Section 63 | TypeScript fixture | Partial (single section) | AI summary / commentary | Documents replacement of IEA Section 65B | Yes (3 elements: custody/integrity, reproduction, examiner cert) | No (fictional mock metadata) |
| `frontend/src/fixtures/legal.ts` | Information Technology Act, 2000 | Section 66 r/w Section 43 | TypeScript fixture | Partial (single section) | AI summary / commentary | Marked `IN_FORCE` | Yes (2 elements: access w/o permission, mens rea) | No |
| `frontend/src/fixtures/legal.ts` | Information Technology Act, 2000 | Section 66A | TypeScript fixture | Partial | AI summary / commentary | Documented as `STRUCK_DOWN` (*Shreya Singhal v. UOI*) | No (empty element array) | No |
| `frontend/src/fixtures/legal.ts` | Indian Evidence Act, 1872 | Section 65B | TypeScript fixture | Partial | AI summary / commentary | Documented as `SUPERSEDED` by BSA 2023 s.63 | No (empty element array) | No |
| `frontend/src/types/legal.ts` | General Indian Law | N/A | TypeScript interfaces | Type definitions only | N/A | Status union: `IN_FORCE`, `REPEALED`, `STRUCK_DOWN`, `SUPERSEDED` | Defines `LegalElement` and `LegalProvision` schemas | N/A |
| `docs/PRD.md` (Sec. 13) | IT Act 2000, BNS 2023, BSA 2023, BNSS 2023, DPDP 2023 | IT Act ss. 43, 65, 66, 66B, 66C, 66D, 70, 72, 79A; BSA s.63; BNS 303, 318, 336, 338, 340; BNSS 94, 107, 176(3); DPDP ss. 4, 8 | Markdown specification | Illustrative examples & schemas | Analytical specification | Full transition semantics specified | Illustrates IT Act s.66C element breakdown | References official Gazette & India Code |
| `backend/tests/test_database.py` (lines 780–817) | Information Technology Act, 2000 | Section 66 | Python test case | Test fixture string | Mock excerpt | Test insert | 1 element (`dishonest_intent`) | Mock India Code URL: `https://indiacode.nic.in/handle/123456` |

### 1.2 Missing Legal Datasets and Corpuses

- **Raw Statutory Texts:** Zero raw gazette texts or statutory bare act texts (e.g., from India Code or eGazette) exist in the repository.
- **Data Directory:** `data/` contains only `data/cases/` and `data/models/`. There is no `data/legal/` or `data/legal-kb/` directory.
- **Backend Parsers:** No legal parsers, gazette ingestors, or PDF legal extraction scripts exist.

---

## 2. Audit of Database and Schema Readiness

### 2.1 Existing Global Legal KB Schema

In `backend/app/cases/database.py` (lines 879–938), a dedicated initialization function `initialize_legal_kb(db_path)` is implemented and tested:

```sql
CREATE TABLE IF NOT EXISTS legal_provisions (
    legal_id        TEXT NOT NULL PRIMARY KEY,
    act             TEXT NOT NULL,
    section         TEXT NOT NULL,
    title           TEXT,
    text            TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN (
                        'IN_FORCE', 'REPEALED', 'STRUCK_DOWN', 'SUPERSEDED')),
    effective_from  TEXT,
    effective_to    TEXT,
    version         TEXT NOT NULL,
    source_uri      TEXT NOT NULL,
    source_hash     TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_legal_act_section
    ON legal_provisions (act, section);

CREATE INDEX IF NOT EXISTS idx_legal_status_dates
    ON legal_provisions (status, effective_from, effective_to);

CREATE TABLE IF NOT EXISTS legal_elements (
    legal_element_id        TEXT    NOT NULL PRIMARY KEY,
    legal_id                TEXT    NOT NULL REFERENCES legal_provisions (legal_id),
    element_key             TEXT    NOT NULL,
    description             TEXT    NOT NULL,
    requires_human_judgment INTEGER NOT NULL CHECK (requires_human_judgment IN (0, 1)),
    ordinal                 INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_legal_elements_key
    ON legal_elements (legal_id, element_key);
```

### 2.2 Case vs. Global Separation Architecture

- **Global Knowledge Base:** As mandated by `docs/DATABASE.md` (Section 5) and `backend/migrations/001_initial.sql` (Line 9), the legal knowledge base is stored in a **separate global SQLite database** (e.g., `data/legal/legal_kb.db`). It is not mixed into case databases, ensuring immutable, cross-case availability and zero cross-case data contamination.
- **Case Database Isolation:** Per-case databases (`data/cases/<case_id>/case.db`) store only case evidence, parsed events, verified claims, and investigation records.

### 2.3 Gaps in Database Readiness

1. **Missing Case-Level Legal Mapping Table:** While the case database schema has `behaviour_mappings` (for MITRE ATT&CK techniques in `001_initial.sql`), there is **no table in the case database** to persist investigator-accepted legal mappings for claims or findings. To support Pillar 4 (Investigator Review & Acceptance), a case-scoped table (e.g., `claim_legal_mappings` or `finding_legal_mappings`) is required:
   - Foreign keys to `claims(claim_id)` or `findings`.
   - Closed-set reference to `legal_provisions(legal_id)`.
   - Coverage assessment, element alignment JSON, investigator review status (`PROPOSED`, `ACCEPTED`, `REJECTED`), reviewer notes, and timestamp.
2. **Missing FTS5 Virtual Table for Legal Provisions:** While `legal_provisions` has standard B-Tree indexes on `(act, section)` and `(status, effective_from, effective_to)`, there is no SQLite FTS5 virtual table (`legal_provisions_fts`) defined in `initialize_legal_kb()` to support fast full-text lexical search over statutory provision text and titles.
3. **Database Disk Presence:** No initialized `legal_kb.db` file exists in `data/`.

---

## 3. Audit of Retrieval Infrastructure Readiness

The backend has a mature hybrid retrieval pipeline in `backend/app/retrieval/`. The audit evaluated whether this infrastructure can be reused for statutory search.

### 3.1 Component Reusability Analysis

| Retrieval Component | Existing Implementation File | Current Forensic Scope | Readiness for Legal Statutory Search | Required Adaptations |
|---|---|---|---|---|
| **Lexical Search (FTS5)** | `backend/app/retrieval/lexical.py` | Full-text search over evidence logs and parsed events | **High** (Reusable architecture) | Create an FTS5 virtual table `legal_provisions_fts` over `legal_provisions(legal_id, act, section, title, text)` and an adapter `LegalLexicalSearchService`. |
| **Dense Vector Embeddings** | `backend/app/retrieval/embeddings.py` | `LocalBGEEmbeddingModel` using `BAAI/bge-small-en-v1.5` (384-dim) | **High** (Directly reusable) | The local BGE model runs offline and handles legal text well. Same model class can embed legal provision text. |
| **Vector Store (ChromaDB)** | `backend/app/retrieval/vector_store.py` | `CaseVectorStore` managing per-case persistent collections at `data/cases/<case_id>/chroma/` | **Medium** (Pattern reusable, needs global client) | Create a global `LegalVectorStore` targeting `data/legal/chroma/` with collection name `legal_provisions_v1`. Disable telemetry and enforce offline mode. |
| **Reciprocal Rank Fusion (RRF)** | `backend/app/retrieval/fusion.py` | Fuses lexical and semantic ranks using $RRF(d) = \sum \frac{1}{k + r(d)}$ with $k=60$ | **Very High** (Directly reusable) | Can be invoked without changes on ranked statutory provision IDs. |
| **Cross-Encoder Reranker** | `backend/app/retrieval/reranker.py` | `LocalCrossEncoderReranker` using `BAAI/bge-reranker-base` | **Very High** (Directly reusable) | Can score `(query, provision_text)` pairs for the top-N fused candidates. |

### 3.2 Suitability of `BAAI/bge-small-en-v1.5` for Legal Retrieval

- **Strengths:** BGE-small is an established dense retrieval model capable of general semantic association between informal investigative terms (e.g., "brute force login failure", "data exfiltration") and formal statutory terminology (e.g., "access without permission", "dishonestly or fraudulently").
- **Limitations:** Pure dense search struggles with exact statutory citations (e.g., distinguishing "Section 66" from "Section 66C" or "Section 66D").
- **Architectural Solution:** The hybrid pipeline solves this cleanly: SQLite FTS5 handles exact section numbers, act names, and statutory keywords with high precision, while BGE semantic search captures semantic concepts, and RRF + Cross-Encoder reranking produces an optimal joint ranking.

---

## 4. Audit of Backend API and Service Readiness

### 4.1 Backend API Analysis

| Endpoint / Service | Location | Current State | Notes |
|---|---|---|---|
| `GET /api/legal/provisions` | `backend/app/legal/` | **MISSING** | No route registered in `backend/main.py` |
| `GET /api/legal/provisions/{legal_id}` | `backend/app/legal/` | **MISSING** | No route registered |
| `POST /api/legal/search` | `backend/app/legal/` | **MISSING** | No hybrid legal search endpoint |
| `POST /api/legal/evaluate-elements` | `backend/app/legal/` | **MISSING** | No element coverage assessment endpoint |
| `GET /api/cases/{case_id}/legal-mappings` | `backend/app/legal/` | **MISSING** | No case-scoped legal mapping list endpoint |
| `POST /api/cases/{case_id}/legal-mappings` | `backend/app/legal/` | **MISSING** | No case-scoped legal mapping persistence endpoint |
| Legal Pydantic Schemas | `backend/app/legal/` | **MISSING** | No schemas for requests, provisions, elements, or mappings |
| Legal Service Modules | `backend/app/legal/` | **MISSING** | Only `.gitkeep` exists in `backend/app/legal/` |

### 4.2 Integration with Existing Claim & Evidence Systems

- The claims module (`backend/app/claims/`) extracts structured factual claims (statement, subject, action, object, IPs, ports, timestamps) and verifies them deterministically against evidence.
- There is currently **zero linkage** between claims and legal provisions in the backend.

---

## 5. Audit of Frontend Readiness

### 5.1 Frontend Component Inventory

| Component / File | Purpose | Data Source | Readiness | Identified Gaps |
|---|---|---|---|---|
| `frontend/src/pages/LegalPage.tsx` | Main legal module UI | Hardcoded `FIXTURE_LEGAL` import | **PARTIAL** | Purely static fixture viewer. No connection to `useCase()`, no API calls, no search input, no mapping submission. |
| `frontend/src/types/legal.ts` | TypeScript types | Static definitions | **PARTIAL** | Defines `LegalStatus`, `LegalElement`, `LegalProvision`. Needs alignment with backend DDL (`legal_id`, `legal_element_id`, `element_key`, `requires_human_judgment`). |
| `frontend/src/services/legal.ts` | API service client | Mock promises returning `FIXTURE_LEGAL` | **PARTIAL** | Stubbed functions (`getLegalProvisions`, `getLegalProvisionById`). No real `apiClient.get/post` calls. |
| `frontend/src/fixtures/legal.ts` | Static seed data | 4 provisions | **PARTIAL** | Useful reference for element UI structure, but insufficient for real investigative use. |

### 5.2 Frontend UI Strengths

`frontend/src/pages/LegalPage.tsx` has well-designed visual components:
- Status badges: `In force` (verified), `Struck down` (danger), `Superseded` (warning), `Repealed` (neutral).
- Clear human-in-the-loop notice and disclaimers.
- Element alignment list with visual indicators for supported elements (`CheckCircle2`) vs elements requiring human judgment (`HelpCircle`).
- Caveat and statutory note rendering.

---

## 6. Official Legal Source Acquisition Feasibility

To transition from static fixtures to an authoritative, verifiable legal knowledge base, statutory data must be acquired from official Indian government sources without violating offline or reproducibility requirements.

### 6.1 Canonical Indian Legal Sources

1. **India Code Digital Repository (`indiacode.nic.in`)**
   - **Authority:** Maintained by the Legislative Department, Ministry of Law and Justice, Government of India.
   - **Content:** The definitive digital repository of all Central Acts, statutory rules, orders, and repeal statuses.
   - **Format:** HTML and official PDF gazettes with legislative history, amendment acts, and footnotes.
   - **Access Model:** Web portal (no public REST API). Data must be curated into structured, version-controlled JSON seed files offline.
2. **The Gazette of India (`egazette.gov.in`)**
   - **Authority:** Directorate of Printing, Department of Publication, Ministry of Housing and Urban Affairs.
   - **Content:** Primary source for official commencement notifications, such as Ministry of Home Affairs Notification S.O. 850(E) (bringing BNS, BNSS, and BSA into force on July 1, 2024).
3. **Ministry of Electronics and Information Technology (MeitY) (`meity.gov.in`)**
   - **Content:** Official amendments to the Information Technology Act, 2000, and notifications under the Digital Personal Data Protection Act, 2023.

### 6.2 Air-Gapped and Reproducibility Compliance

- **No Runtime Scraping:** ForensicLens operates strictly offline. The backend must **never** perform runtime web scraping or live network calls to fetch laws.
- **Curated Versioned Source Files First:** In strict compliance with `docs/DATABASE.md` Section 5:
  > *"The legal corpus is curated versioned source files first. The database and Chroma index are derived read-only imports. Chroma is never the legal source of truth."*
- **Cryptographic Provenance:** Every provision stored in `legal_provisions` requires:
  - `source_uri`: Canonical URL (e.g., `https://indiacode.nic.in/handle/123456789/1362`).
  - `source_hash`: Cryptographic SHA-256 hash of the exact source text at ingestion time.
  - `version`: Corpus semantic version (e.g., `2026.1.0`).

---

## 7. Recommended Initial Legal Corpus (MVP)

For digital forensics investigations, the initial curated legal knowledge base should focus on 14 high-impact provisions across 5 core Indian statutes:

### 7.1 Priority Provisions and Element Deconstruction

| Statute | Section | Title | Primary Relevance to Digital Forensics | Element Breakdown Feasibility |
|---|---|---|---|---|
| **BSA 2023** | **Section 61** | Admissibility of electronic records | Establishes that electronic records are admissible without further proof of original if conditions in s.63 are satisfied. | High: Technical format, device output identification. |
| **BSA 2023** | **Section 63** | Conditions for admissibility of electronic records & Certificate | Replaces IEA s.65B. Mandates continuous device operation, lack of tampering, hash reproduction, and examiner certificate. | High: Deconstructable into 3 distinct elements (custody/integrity, cryptographic hash reproduction, examiner certificate). |
| **IT Act 2000** | **Section 43** | Penalty for damage to computer system | Foundation for unauthorized access, data exfiltration, malware introduction, and denial of access. | High: Clear technical verbs (accesses, downloads, introduces contamination, disrupts). |
| **IT Act 2000** | **Section 66** | Computer related offences | Criminalizes dishonest/fraudulent commission of Section 43 acts. | High: Technical act (observable from telemetry) + *mens rea* (requires human judgment). |
| **IT Act 2000** | **Section 66C** | Punishment for identity theft | Unauthorized use of passwords, access codes, or electronic signatures. | High: Deconstructable into credential usage (observable) and lack of authorization / intent (human judgment). |
| **IT Act 2000** | **Section 66D** | Cheating by personation using computer resource | Phishing, impersonation, rogue user accounts. | Medium: Observable network communication / identity + deceptive intent. |
| **IT Act 2000** | **Section 66E** | Violation of privacy | Capturing, publishing, or transmitting images of private areas without consent. | Medium: Image/media file presence + consent verification. |
| **IT Act 2000** | **Section 70** | Protected systems | Unauthorized access or attempted access to notified critical information infrastructure. | High: System classification + unauthorized access telemetry. |
| **IT Act 2000** | **Section 72 / 72A** | Breach of confidentiality and privacy | Disclosure of electronic records/personal info in breach of lawful contract. | High: Data access/leakage logs + lawful contract terms. |
| **BNS 2023** | **Section 303** | Theft | Digital asset/data theft and unauthorized taking of intangible property. | High: Physical or digital taking + dishonest intent. |
| **BNS 2023** | **Section 318** | Cheating | Fraudulent inducement via digital communications. | Medium: Observable deception + fraudulent inducement. |
| **BNS 2023** | **Section 336 / 338** | Forgery / Forged electronic record | Replaces IPC 463/465. Making false electronic document or alteration of log entries. | High: Observable timestamp or log manipulation + intent to commit fraud. |
| **BNS 2023** | **Section 340** | Using forged electronic document as genuine | Replaces IPC 471. Presenting tampered logs or altered files as authentic. | High: Detected file hash mismatch / anti-forensics finding + usage in case. |
| **BNSS 2023** | **Section 176(3)** | Mandatory forensic investigation | Mandates digital/forensic examination for offenses punishable by 7+ years. | High: Procedural trigger based on offense classification. |
| **DPDP 2023** | **Section 8(6)** | Data fiduciary breach notification | Obligation to notify Data Protection Board and affected individuals in case of a personal data breach. | High: Detection of PII exfiltration or compromise. |

### 7.2 Struck Down & Superseded Crosswalk Provisions (Corpus Auditing)

To prevent models from citing dead law, the corpus must include explicit non-operative records:
1. **IT Act Section 66A:** Marked `STRUCK_DOWN` (*Shreya Singhal v. Union of India*, 2015).
2. **Indian Evidence Act, 1872 Section 65B:** Marked `SUPERSEDED` by BSA 2023 Section 63 (effective 1 July 2024).
3. **Indian Penal Code, 1860 Sections 463, 465, 471:** Marked `SUPERSEDED` by BNS 2023 Sections 336, 338, 340.

---

## 8. Hybrid Architecture Gap Analysis

| Architectural Pillar | Current Repository State | What Exists | What is Missing / Gaps |
|---|---|---|---|
| **Pillar 1: Deterministic Legal Rules & Element Assessment** | **PARTIAL** | Database schema defines `requires_human_judgment` on elements. PRD Sec 13 defines element alignment logic. | Rule engine connecting MITRE ATT&CK techniques / verified claim actions (e.g. `UNAUTHORIZED_ACCESS`, `BRUTE_FORCE`) to statutory provisions and evaluating element coverage against claim slots. |
| **Pillar 2: Hybrid Retrieval (FTS5 + ChromaDB)** | **PARTIAL** | Core retrieval engine (`fts`, `vector_store`, `fusion`, `reranker`) fully operational for case records. | Dedicated global FTS5 table `legal_provisions_fts`, global Chroma collection `legal_provisions`, and a statutory search orchestrator. |
| **Pillar 3: Local LLM Assistance** | **PARTIAL** | Offline `llama.cpp` Qwen GGUF runtime works for claim extraction. | Dedicated legal prompt templates, grounded legal explanation generation, and mandatory closed-set `legal_id` validation (rejecting any hallucinated legal IDs). |
| **Pillar 4: Investigator Review & Acceptance** | **MISSING** | Static preview UI with status filters and badges in `frontend/src/pages/LegalPage.tsx`. | Case-level database mapping table, review/acceptance REST endpoints, and interactive UI for investigators to accept, reject, or comment on candidate provisions. |

---

## 9. Comprehensive Classification of Findings

All inspected components and capabilities are classified below under the four standard categories: `EXISTING`, `PARTIAL`, `MISSING`, or `UNVERIFIED`.

| Component / Capability | Category | Evidence / File Reference | Notes / Impact |
|---|---|---|---|
| Global Legal KB SQLite DDL | **EXISTING** | `backend/app/cases/database.py:879-938` | `legal_provisions` and `legal_elements` tables fully defined with foreign keys and indexes. |
| Global Legal KB Unit Tests | **EXISTING** | `backend/tests/test_database.py:745-835` | Tests table creation, foreign keys, inserts, and check constraints. |
| Case Database Isolation | **EXISTING** | `backend/migrations/001_initial.sql` | Strict isolation between per-case DBs and global legal KB. |
| Lexical Retrieval (FTS5) Engine | **EXISTING** | `backend/app/retrieval/lexical.py` | Sanitization, BM25 scoring, and query formatting ready for reuse. |
| Dense Embedding Model (BGE-small) | **EXISTING** | `backend/app/retrieval/embeddings.py` | Local, offline-only 384-dim BGE sentence-transformers integration. |
| Reciprocal Rank Fusion (RRF) | **EXISTING** | `backend/app/retrieval/fusion.py` | Mathematical rank fusion ($k=60$) ready for reuse. |
| Cross-Encoder Reranker | **EXISTING** | `backend/app/retrieval/reranker.py` | Local cross-encoder reranking ready for reuse. |
| Local GGUF LLM Runner | **EXISTING** | `backend/app/llm/` | Deterministic local inference via `llama.cpp` using Qwen 2.5 1.5B. |
| Frontend Legal Types | **PARTIAL** | `frontend/src/types/legal.ts` | Types exist but lack alignment with backend DDL columns. |
| Frontend Legal Page UI | **PARTIAL** | `frontend/src/pages/LegalPage.tsx` | Well-structured UI components, but purely static fixture data. |
| Frontend Legal Service | **PARTIAL** | `frontend/src/services/legal.ts` | Mock promises returning fixture data; no real API calls. |
| Statutory Seed Data | **PARTIAL** | `frontend/src/fixtures/legal.ts` | Only 4 sample provisions; contains AI summaries, no raw statutory text. |
| Global Legal SQLite DB on disk | **MISSING** | `data/` directory | No `legal_kb.db` file exists in `data/`. |
| Global Chroma Collection for Law | **MISSING** | `data/` directory | No legal Chroma index exists in `data/`. |
| Legal FTS5 Virtual Table | **MISSING** | `backend/app/cases/database.py` | `initialize_legal_kb` lacks FTS5 virtual table definition. |
| Case-Level Legal Mapping Table | **MISSING** | `backend/migrations/` | No table to persist investigator-accepted mappings in case DB. |
| Backend Legal Router & Endpoints | **MISSING** | `backend/app/legal/`, `backend/main.py` | No legal APIs or routes exist. Directory only has `.gitkeep`. |
| Deterministic Legal Rules Engine | **MISSING** | `backend/app/legal/` | No mapper connecting evidence behaviors to statutory elements. |
| Closed-Set Legal ID Validator | **MISSING** | `backend/app/legal/` | No filter validating LLM-generated legal IDs against the KB. |
| Investigator Review Workflow | **MISSING** | Frontend & Backend | No mechanism to accept, override, or save legal mappings. |
| DPDP Act Notification Rules | **UNVERIFIED** | `docs/PRD.md:515` | DPDP 2023 substantive rules are pending final government notification. |

---

## 10. Recommended Implementation Roadmap for B4.3

To build the Indian legal provision mapping module without risking regressions or architectural debt, implementation should proceed in 5 sequential stages:

```
[B4.3.2] Curated Legal Seed Corpus & Ingestion
       ↓
[B4.3.3] Hybrid Statutory Retrieval Engine (FTS5 + ChromaDB)
       ↓
[B4.3.4] Rule-Based & LLM Element Mapping with Closed-Set Validation
       ↓
[B4.3.5] Case-Level Legal Mapping Schema & Backend APIs
       ↓
[B4.3.6] Frontend Legal Page Integration & Investigator Review UI
```

### Stage B4.3.2 — Curated Statutory Legal Seed Corpus & Ingestion
- Create a structured JSON/YAML seed dataset (`backend/app/legal/data/seed_provisions.json`) containing the 14 priority provisions (BSA ss. 61, 63; IT Act ss. 43, 66, 66C, 66D, 66E, 70, 72, 72A; BNS ss. 303, 318, 336, 338, 340; BNSS s. 176(3); DPDP s. 8(6)) plus superseded/struck-down crosswalk records.
- For each provision, record official section numbers, titles, statutory text, verified source URIs (India Code), computed SHA-256 hashes, and decomposed elements with `requires_human_judgment` flags.
- Update `initialize_legal_kb` to create the `legal_provisions_fts` FTS5 virtual table.
- Implement an idempotent CLI/script `backend/app/legal/importer.py` to populate `data/legal/legal_kb.db`.

### Stage B4.3.3 — Hybrid Statutory Retrieval Engine
- Implement `LegalRetrievalService` in `backend/app/legal/retrieval.py`:
  - Lexical search over `legal_provisions_fts`.
  - Semantic search using `LocalBGEEmbeddingModel` and a persistent ChromaDB collection at `data/legal/chroma/`.
  - Reciprocal Rank Fusion ($k=60$) combining lexical and semantic scores.
  - Cross-encoder reranking of top candidates using `LocalCrossEncoderReranker`.
- Unit tests verifying hybrid retrieval recall on sample investigative queries.

### Stage B4.3.4 — Rule-Based & LLM Element Mapping with Closed-Set Validation
- Implement deterministic rule mapping (`backend/app/legal/rules.py`) linking MITRE ATT&CK techniques and claim actions (e.g. `T1110` / `UNAUTHORIZED_ACCESS` $\rightarrow$ IT Act ss. 43(a), 66).
- Implement element coverage evaluator comparing verified claim attributes (source IP, credentials, timestamps) against statutory elements.
- Implement LLM explanation generator with strict **closed-set validation**: any legal identifier not in `legal_provisions` is automatically stripped.

### Stage B4.3.5 — Case-Level Legal Mapping Schema & Backend APIs
- Add migration `007_claim_legal_mappings.sql` to case databases to store accepted mappings, element alignment, and investigator review status.
- Implement FastAPI router `backend/app/api/legal.py` and register it in `backend/main.py`:
  - `GET /api/legal/provisions` (list/filter provisions by status and act).
  - `GET /api/legal/provisions/{legal_id}` (provision and element details).
  - `POST /api/legal/search` (hybrid statutory search).
  - `GET /api/cases/{case_id}/legal-mappings` (case-level accepted/candidate mappings).
  - `POST /api/cases/{case_id}/legal-mappings` (investigator review/acceptance submission).

### Stage B4.3.6 — Frontend Legal Page Live Integration & Investigator Review UI
- Update `frontend/src/services/legal.ts` to call the live backend endpoints using `apiClient`.
- Connect `frontend/src/pages/LegalPage.tsx` to `useCase()`.
- Add an interactive search and candidate recommendation bar based on active case findings.
- Implement investigator review actions (Accept, Reject, Add Notes) persisting mappings to the active case.
- Comprehensive end-to-end tests for the legal page and review workflows.
