# ForensicLens â€” Technical Deep Dive Reference Manual

> **Document Type**: Architecture & Subsystem Technical Reference
> **Target Audience**: Evaluators, Technical Examiners, External Faculty, System Architects
> **Target Case**: `CASE-DEMO` (`data/cases/CASE-DEMO/case.db`, Schema Version 7)
> **Repository Root**: `d:\5th sem\forensiclens`

---

## Table of Contents

1. [SHA-256 Evidence Hashing & Cryptographic Integrity](#1-sha-256-evidence-hashing--cryptographic-integrity)
2. [Database-per-Case Architecture & SQLite FTS5 Storage](#2-database-per-case-architecture--sqlite-fts5-storage)
3. [BM25 Full-Text Retrieval Implementation](#3-bm25-full-text-retrieval-implementation)
4. [Evidence Log Parsing & Forensic Event Normalization](#4-evidence-log-parsing--forensic-event-normalization)
5. [Multi-Tier Evidence Provenance Hierarchy](#5-multi-tier-evidence-provenance-hierarchy)
6. [Session Reconstruction State Machine](#6-session-reconstruction-state-machine)
7. [Claim Extraction Pipeline & Schema Enforcement](#7-claim-extraction-pipeline--schema-enforcement)
8. [LLM Provider Abstraction Layer & Local-First Offline Inference](#8-llm-provider-abstraction-layer--local-first-offline-inference)
9. [Deterministic Rule-Based Verification Engine](#9-deterministic-rule-based-verification-engine)
10. [Parameterized Read-Only SQL Execution & Injection Prevention](#10-parameterized-read-only-sql-execution--injection-prevention)
11. [Four-State Forensic Verification Logic & Confidence Scoring](#11-four-state-forensic-verification-logic--confidence-scoring)
12. [Dense Vector Retrieval Architecture (ChromaDB & BGE Embeddings)](#12-dense-vector-retrieval-architecture-chromadb--bge-embeddings)
13. [Reciprocal Rank Fusion (RRF) & Cross-Encoder Reranking](#13-reciprocal-rank-fusion-rrf--cross-encoder-reranking)
14. [Forensic Privacy Preserving Pseudonymization (L0â€“L3)](#14-forensic-privacy-preserving-pseudonymization-l0l3)
15. [Indian Statutory Legal Knowledge Base Architecture](#15-indian-statutory-legal-knowledge-base-architecture)
16. [Temporal Legal Assessment Engine (BNSS Section 531 Savings Clause)](#16-temporal-legal-assessment-engine-bnss-section-531-savings-clause)
17. [Case Legal Mapping & Statutory Element Evaluation](#17-case-legal-mapping--statutory-element-evaluation)
18. [Append-Only Audit History & SQLite Database Triggers](#18-append-only-audit-history--sqlite-database-triggers)

---

## 1. SHA-256 Evidence Hashing & Cryptographic Integrity

### What It Does
Generates and enforces a cryptographic digest of digital evidence files at the moment of ingestion. The hash is persisted alongside metadata, verified upon every read operation, and used as the mathematical root of the chain of custody.

### Why Chosen Over Alternatives
- **MD5 / SHA-1**: Cryptographically broken. Vulnerable to collision attacks ($2^{63.4}$ for SHA-1, practical instantaneous collisions for MD5). Inadmissible under modern digital forensics standards (NIST SP 800-86).
- **SHA-256 (Chosen)**: Standard NIST FIPS 180-4 secure hashing standard. 256-bit hash size yields $2^{256} \approx 1.15 \times 10^{77}$ output states. Preimage and collision resistance remain mathematically uncompromised.
- **SHA-512**: Higher computational overhead for 32/64-bit log ingestion without forensic necessity.

### Implementation Location
- **Backend Class**: `EvidenceService` in `backend/app/evidence/service.py`
- **API Endpoint**: `POST /api/cases/{case_id}/evidence/upload` in `backend/app/api/evidence.py`
- **Database Schema**: `evidence_files` table (`sha256_hex TEXT NOT NULL`, `file_size_bytes INTEGER NOT NULL`)

### Algorithmic & Data Flow Details
```
File Upload Stream / Disk Read
         â”‚
         â–¼
64 KB Chunk Buffer (65,536 bytes) â”€â”€â–º hashlib.sha256().update(chunk)
         â”‚                                       â”‚
         â–¼ (EOF)                                 â–¼
Write to Vault Disk Path â—„â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ Compute .hexdigest()
         â”‚                                       â”‚
         â–¼                                       â–¼
`data/cases/{case_id}/evidence/`           INSERT INTO evidence_files
                                          (id, filename, sha256_hex, ...)
```
1. File is read in memory-constant $64\text{ KB}$ buffers to prevent unbounded memory spikes when processing multi-gigabyte log dumps.
2. Two parallel tasks execute: writing bytes to the isolated case vault (`data/cases/{case_id}/evidence/{evidence_id}_{filename}`) and streaming bytes through `hashlib.sha256()`.
3. Verification check: Before any ingestion commit, the written file is re-read from disk and re-hashed. If the computed hash does not match the ingress hash, an `IntegrityError` is thrown, and the vault file is unlinked.

### Mathematical Integrity & Collision Probability
The birthday paradox dictates collision probability:
$$P(\text{collision}) \approx 1 - e^{-\frac{k^2}{2N}}$$
Where $N = 2^{256}$. For $k = 10^{15}$ files (one quadrillion pieces of evidence), $P(\text{collision}) \approx 10^{-47}$, which is billions of times less probable than an undetectable cosmic ray bit flip on storage hardware.

### Known Limitations & Edge Cases
- **Post-Ingestion Disk Modification**: If an administrator modifies the raw log on disk, SQLite does not detect it until an explicit audit verification job re-reads and re-hashes the file.
- **Timestamp Metatag Vulnerability**: SHA-256 validates file content, not file creation timestamps or filesystem inodes, which must be recorded separately in `evidence_files`.

### Evaluator Question & Technical Answer
> **Evaluator**: *"Does SHA-256 hashing guarantee that evidence is legally authentic and admissible in court?"*
> **Presenter Answer**: *"No, sir. A cryptographic hash proves only mathematical integrityâ€”that the file in our vault is bit-for-bit identical to the file received by our system. It does not prove how the file was extracted from the crime scene, who possessed it prior to ingestion, or whether the source server was compromised before collection. In legal terms under Section 63 of the Bharatiya Sakshya Adhiniyam, SHA-256 establishes the integrity prong of electronic record admissibility, but external chain-of-custody documentation and an examiner certificate are still mandatory."*

---

## 2. Database-per-Case Architecture & SQLite FTS5 Storage

### What It Does
Isolates each investigation case into an autonomous directory containing a single SQLite database file (`case.db`), dedicated evidence storage, and dedicated vector indexes.

### Why Chosen Over Alternatives
- **Centralized PostgreSQL/MySQL Multi-Tenant DB**:
  - *Risk*: A single query error or SQL injection could leak data across cases.
  - *Forensic Failure*: Subpoenaing or archiving a single case requires exporting SQL dumps and filtering foreign keys.
  - *Offline Vulnerability*: Investigators in the field or secure air-gapped SCIF environments cannot easily run heavyweight database servers.
- **SQLite Database-per-Case (Chosen)**:
  - *Complete Physical Isolation*: `CASE-A` cannot read or write to `CASE-B` at the OS filesystem level.
  - *Portability*: Archiving an entire case is atomic: copy `data/cases/{case_id}/` to write-once optical media (WORM) or an encrypted external container.
  - *Zero External Dependency*: Self-contained, zero-configuration engine.

### Implementation Location
- **Connection Manager**: `backend/app/db/connection.py`
- **Case Path Resolution**: `get_case_db_path(case_id: str) -> Path`
- **PRAGMA Configuration**: `backend/app/db/connection.py` (`get_db_connection()`)

### Technical Configuration
Every connection enforces:
```sql
PRAGMA journal_mode = WAL;          -- Write-Ahead Logging for non-blocking concurrent reads
PRAGMA synchronous = NORMAL;         -- Ensures durable writes to disk without sync bottleneck
PRAGMA foreign_keys = ON;            -- Enforces relational integrity across tables
PRAGMA busy_timeout = 5000;          -- 5-second lock timeout for transactional stability
```

### Known Limitations & Edge Cases
- **Concurrent Writer Contention**: SQLite supports unlimited concurrent readers via WAL mode, but only one concurrent writer process. In a forensics tool, ingestion is batch-oriented and analysis is read-heavy, making this trade-off ideal.
- **Network Filesystem (NFS/SMB) Issues**: SQLite WAL locks can fail on poorly configured CIFS/NFS mounts. ForensicLens requires local NVMe/SSD case storage.

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why did you use SQLite instead of an enterprise client-server database like PostgreSQL?"*
> **Presenter Answer**: *"In digital forensics, data isolation, air-gapped portability, and verifiable chain-of-custody take precedence over massive multi-user write concurrency. With SQLite database-per-case architecture, an entire caseâ€”including raw records, normalized events, claims, and verification logsâ€”is stored in a single, portable, self-contained file. There are no external database services to compromise, zero cross-case contamination risk, and sealing a case for court submission simply requires hashing and archiving that single directory."*

---

## 3. BM25 Full-Text Retrieval Implementation

### What It Does
Provides keyword search across indexed log records using the industry-standard Okapi BM25 probabilistic relevance ranking function integrated via SQLite's FTS5 virtual table engine.

### Why Chosen Over Alternatives
- **SQL `LIKE %term%`**: Unindexed linear table scans ($O(N)$), no ranking, cannot handle term frequency, no morphological awareness.
- **External Elasticsearch/Solr**: Adds JVM overhead (2â€“4 GB RAM), separate network service, complex synchronization, breaks air-gapped portability.
- **SQLite FTS5 BM25 (Chosen)**: Embedded directly into `case.db`, zero-memory overhead when idle, compiled C performance, native BM25 relevance scoring.

### Implementation Location
- **Virtual Table DDL**: `backend/migrations/001_initial_schema.sql` (`raw_records_fts`)
- **Query Service**: `RetrievalService.search_keyword` in `backend/app/retrieval/service.py`
- **Low-Level Wrapper**: `backend/app/retrieval/lexical.py`

### Mathematical Formulation of FTS5 BM25
The BM25 score for a document $D$ given query $Q = \{q_1, q_2, \dots, q_n\}$ is computed as:
$$\text{Score}(D, Q) = \sum_{i=1}^n \text{IDF}(q_i) \cdot \frac{f(q_i, D) \cdot (k_1 + 1)}{f(q_i, D) + k_1 \cdot \left(1 - b + b \cdot \frac{|D|}{\text{avgdl}}\right)}$$
Where:
- $f(q_i, D)$: Term frequency of query term $q_i$ in document $D$.
- $|D|$: Length of document in tokens; $\text{avgdl}$: Average document length across all records.
- $k_1$: Term frequency saturation parameter (FTS5 default $= 1.2$). Prevents heavily repeated terms from dominating.
- $b$: Document length normalization parameter (FTS5 default $= 0.75$). Penalizes long documents containing spurious matches.
- $\text{IDF}(q_i)$: Inverse Document Frequency:
  $$\text{IDF}(q_i) = \ln\left(1 + \frac{N - n(q_i) + 0.5}{n(q_i) + 0.5}\right)$$
  Where $N$ is total indexed raw records, and $n(q_i)$ is count of records containing $q_i$.

*Note on FTS5 Scoring Sign*: SQLite `bm25()` returns negative values (lower is more relevant). ForensicLens normalizes this in Python:
$$\text{Relevance Score} = -\text{raw\_bm25\_score}$$

### Known Limitations & Edge Cases
- **Vocabulary Mismatch**: BM25 fails if the user searches for "unauthorized login" but the log file strictly records "authentication failure". This limitation is resolved in ForensicLens by the Hybrid Search layer (Dense Vector Retrieval).

### Evaluator Question & Technical Answer
> **Evaluator**: *"What is BM25 and why is it superior to TF-IDF for log retrieval?"*
> **Presenter Answer**: *"TF-IDF increases term weight linearly with frequency, which causes repetitively logged stringsâ€”such as repeated retry messagesâ€”to artificially dominate search results. Okapi BM25 introduces term frequency saturation via parameter $k_1$, meaning additional occurrences of a keyword yield diminishing marginal score increases. Furthermore, parameter $b$ normalizes for document length, ensuring short, dense error messages are not buried by long, verbose debug dumps."*

---

## 4. Evidence Log Parsing & Forensic Event Normalization

### What It Does
Transforms unstructured, heterogeneous raw text lines from evidence logs into strongly-typed, normalized forensic event objects with ISO-8601 UTC timestamps, canonical action types, and structured attributes.

### Why Chosen Over Alternatives
- **LLM-Based Dynamic Parsing**: High latency, unpredictable schema output, non-deterministic timestamps, prohibitive token costs.
- **Generic Grok / Logstash**: Bulky configuration dependencies, lacks digital forensics event types.
- **Deterministic Regex Parser (Chosen)**: Sub-millisecond execution per record, 100% predictable, fully testable, and strictly grounded in log standards (RFC 4234/RFC 5424).

### Implementation Location
- **Base Architecture**: `BaseParser`, `ParsedEvent` in `backend/app/parsers/base.py`
- **OpenSSH Parser**: `OpenSSHParser` in `backend/app/parsers/openssh.py`
- **Supported Action Enums**: `AUTH_FAILURE`, `AUTH_SUCCESS`, `SESSION_OPENED`, `SESSION_CLOSED`, `DISCONNECT`, `COMMAND`, `GENERIC`

### Algorithmic & Data Flow Details
```
Raw Log Line:
"2026-03-29T10:15:32.451000+00:00 server01 sshd[14201]: Failed password for invalid user admin from 192.168.1.105 port 42110 ssh2"
                                         â”‚
                                         â–¼
1. Extract Timestamp Regex â”€â”€â”€â”€â”€â”€â”€â”€â–º "2026-03-29T10:15:32.451000+00:00" (UTC normalized)
2. Extract Hostname / Service â”€â”€â”€â”€â”€â–º Host: "server01", Service: "sshd", PID: 14201
3. Match Pattern Dispatch Table â”€â”€â–º Pattern: `Failed password for (invalid user )?(?P<user>\S+) from (?P<ip>\S+)`
                                         â”‚
                                         â–¼
Normalized Forensic Event Object:
{
  "event_id": "EVT_7C491A20",
  "evidence_id": "EV_EE8FB79900D34580",
  "record_id": "REC_91823746",
  "timestamp_utc": "2026-03-29T10:15:32.451000Z",
  "action": "AUTH_FAILURE",
  "actor": "admin",
  "source_ip": "192.168.1.105",
  "source_port": 42110,
  "service": "sshd",
  "details": {"invalid_user": true, "auth_method": "password"}
}
```

### Unparseable Record Handling
ForensicLens never drops unparseable records:
1. If no regex pattern matches, a raw record is still committed to `raw_records` with `parse_status = 'failed'`.
2. A generic fallback event is created with `action = 'GENERIC'`, preserving the full text in `details['raw_text']`.
3. The chain of custody is never broken; every byte of the source file is accounted for.

### Evaluator Question & Technical Answer
> **Evaluator**: *"What happens if your parser encounters a malformed or corrupted log line?"*
> **Presenter Answer**: *"Forensic integrity dictates zero data loss. If a line violates standard formatting, the parser catches the exception, flags the record in `raw_records` with `parse_status = 'failed'`, and constructs a fallback event of type `GENERIC`. The raw text is preserved verbatim, and the failure is logged in the case audit trail. An investigator can still retrieve and inspect the record via FTS5 keyword search."*

---

## 5. Multi-Tier Evidence Provenance Hierarchy

### What It Does
Maintains an unbroken, queryable relational hierarchy linking high-level legal findings down to the raw physical bytes of the original file.

### Why Chosen Over Alternatives
- **Single-Table Flat Storage**: Causes massive data duplication, no relational constraints, and high vulnerability to inconsistency during edits.
- **Document-Store (MongoDB)**: Lacks strict foreign key validation and cascade controls required for legal auditability.
- **Relational 5-Tier Provenance (Chosen)**: Fully normalized relational schema with foreign key enforcement and relational join integrity.

### Architecture & Foreign Key Hierarchy
```
Level 1: Evidence File  [evidence_files]
   â”‚  - Primary Key: id (e.g. EV_EE8FB79900D34580)
   â”‚  - Attributes: filename, sha256_hex, file_size_bytes, ingested_at
   â”‚
   â””â”€â”€â–º Level 2: Raw Log Record  [raw_records]
           â”‚  - Primary Key: id (e.g. REC_01)
           â”‚  - Foreign Key: evidence_file_id â”€â”€â–º evidence_files(id)
           â”‚  - Attributes: line_number, raw_text, parse_status
           â”‚
           â””â”€â”€â–º Level 3: Normalized Event  [events]
                   â”‚  - Primary Key: id (e.g. EVT_01)
                   â”‚  - Foreign Keys: raw_record_id â”€â”€â–º raw_records(id)
                   â”‚                  evidence_file_id â”€â”€â–º evidence_files(id)
                   â”‚  - Attributes: timestamp_utc, action, actor, source_ip
                   â”‚
                   â””â”€â”€â–º Level 4: Extracted Claim  [claims]
                           â”‚  - Primary Key: id (e.g. CLM_91BE3DFBE8EB)
                           â”‚  - Linked via: [claim_evidence] join table:
                           â”‚      claim_id â”€â”€â–º claims(id)
                           â”‚      event_id â”€â”€â–º events(id)
                           â”‚      raw_record_id â”€â”€â–º raw_records(id)
                           â”‚
                           â””â”€â”€â–º Level 5: Verified Finding  [claim_verifications]
                                  - Foreign Key: claim_id â”€â”€â–º claims(id)
                                  - Attributes: status, confidence, rule_id, executed_sql
```

### Cascading & Deletion Prevention
In `CASE-DEMO`, SQLite foreign keys are active. Evidence files cannot be deleted if raw records reference them; events cannot be deleted if claims cite them.

### Evaluator Question & Technical Answer
> **Evaluator**: *"If an attorney in court points to a finding on your dashboard, how do you prove it came from the evidence?"*
> **Presenter Answer**: *"Every finding references a `claim_id`. By joining `claim_verifications` to `claims`, then to `claim_evidence`, `events`, `raw_records`, and finally `evidence_files`, we execute an immediate SQL query that produces the exact line number, raw log string, original file name, and the SHA-256 hash calculated at ingestion. The provenance chain is mathematically and relationally unbroken."*

---

## 6. Session Reconstruction State Machine

### What It Does
Reconstructs individual logical user sessions from a flat sequence of discrete, interleaved connection events.

### Why Chosen Over Alternatives
- **Naive Fixed-Window Chunking**: Splits active sessions across arbitrary time boundaries, severing related commands.
- **Global IP-Only Grouping**: Fails when multiple independent users connect sequentially or concurrently from behind a shared NAT/proxy IP.
- **PID & State Machine Correlation (Chosen)**: Tracks process identifiers (`pid`), authentication states, and inactivity gap timeouts.

### Implementation Location
- **Service**: `SessionReconstructionService` in `backend/app/events/service.py`
- **Output Structure**: `SessionGroup` containing `session_id`, `events`, `start_time`, `end_time`, `duration_seconds`

### Algorithmic State Transitions
```
                [Start]
                   â”‚
                   â–¼  (AUTH_FAILURE)
            â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â” â—„â”€â”€ Increment failure count
            â”‚ UNAUTHENTIC  â”‚
            â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”˜
                   â”‚  (AUTH_SUCCESS & SESSION_OPENED)
                   â–¼
            â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
            â”‚   ACTIVE     â”‚ â—„â”€â”€ Update last_seen_utc on COMMAND / KEEP_ALIVE
            â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”˜
                   â”‚  (SESSION_CLOSED or DISCONNECT or Gap Timeout > 30m)
                   â–¼
            â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
            â”‚  TERMINATED  â”‚ â”€â”€â–º Compute session duration, persist summary
            â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```
1. **Grouping Tuple**: `(source_ip, actor, pid)`.
2. **Boundary Triggers**:
   - Explicit `SESSION_OPENED` instantiates a new session.
   - Explicit `SESSION_CLOSED` or `DISCONNECT` closes the active session.
   - Inactivity Timeout: If consecutive events in the same tuple exceed $\Delta t > 1800\text{ seconds}$ (30 minutes), the state machine auto-closes the session and begins a new session instance.

### Known Limitations
- Network disconnects without FIN/RST packets might lack an explicit `DISCONNECT` log entry. The inactivity timeout heuristic ensures such sessions are terminated gracefully.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How does your system correlate multiple concurrent SSH connections coming from the same source IP?"*
> **Presenter Answer**: *"The system does not group by IP address alone. OpenSSH server logs log the daemon process ID (`sshd[PID]`) for each connection. The state machine correlates events on the composite key of `(source_ip, actor, pid)`. Even if five users connect simultaneously from the same corporate gateway IP, each connection possesses a unique PID and is segregated into its own distinct timeline."*

---

## 7. Claim Extraction Pipeline & Schema Enforcement

### What It Does
Analyzes indexed forensic events and extracts structured, testable factual claims using constrained prompt templates and strict JSON schema validation.

### Why Chosen Over Alternatives
- **Free-Form Text Generation**: Unreliable, non-parseable, hallucination-prone, cannot be audited by automated software.
- **Regex Hardcoded Extraction**: Fragile, cannot synthesize multi-event summaries or complex attack narratives.
- **Constrained JSON Schema Extraction (Chosen)**: Leverages LLM pattern extraction while restricting the output to a validated Pydantic schema.

### Implementation Location
- **Extractor**: `ClaimExtractor` in `backend/app/verification/extractor.py`
- **Pydantic Model**: `ExtractedClaim`, `ClaimCandidate` in `backend/app/verification/models.py`

### Prompt Engineering & JSON Schema Enforcement
The extractor passes a strict JSON schema contract to the LLM:
```json
{
  "type": "object",
  "properties": {
    "claim_type": {"type": "string", "enum": ["AUTH_FAILURE", "AUTH_SUCCESS", "SESSION_START", "COMMAND_EXECUTION", "DATA_EXFILTRATION"]},
    "subject": {"type": "string"},
    "predicate": {"type": "string"},
    "object": {"type": "string"},
    "cited_event_ids": {"type": "array", "items": {"type": "string"}},
    "justification": {"type": "string"}
  },
  "required": ["claim_type", "subject", "predicate", "cited_event_ids"]
}
```
If the LLM output fails Pydantic validation (e.g., missing required fields, non-conforming claim type enum), the extraction cycle discards the output and registers an extraction error rather than persisting corrupted claims.

### Anti-Hallucination Guardrails
1. The prompt forbids the LLM from asserting facts not present in the provided event context window.
2. The LLM must output explicit `cited_event_ids`.
3. The persistence layer checks whether the cited event IDs actually exist in `case.db`. Any claim citing non-existent event IDs is flagged as ungrounded.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How do you prevent the LLM from hallucinating claims that never happened in the evidence?"*
> **Presenter Answer**: *"We use a two-phase defense. First, prompt-level schema constraints require the model to output exact cited event IDs for every claim. Second and most importantly, our architecture does not trust LLM output. Extracted claims are treated merely as unverified hypotheses. They are passed directly to our deterministic verification engine, which executes parameterized SQL queries against the ground-truth database. If the cited events do not exist or their contents contradict the claim, the claim is marked REFUTED or INSUFFICIENT_EVIDENCE."*

---

## 8. LLM Provider Abstraction Layer & Local-First Offline Inference

### What It Does
Decouples application logic from specific LLM vendors through a unified Python abstract base class, supporting local offline execution (Llama.cpp, Ollama) and deterministic offline testing (`FakeLLMProvider`).

### Why Chosen Over Alternatives
- **Direct OpenAI/Anthropic API Calls**:
  - *Forensic Failure*: Violates chain of custody and data confidentiality by transmitting evidentiary logs over public networks.
  - *Court Inadmissibility*: Cloud inference exposes sensitive forensic data to third-party data retention.
  - *Cost & Connectivity*: Impractical for field operations without reliable internet.
- **Provider Abstraction Layer (Chosen)**:
  - Supports local offline execution with quantized GGUF models (`Qwen2.5-Coder-7B-Instruct`, `Llama-3-8B-Instruct`).
  - Allows zero-cost, deterministic CI/CD and evaluation testing via `FakeLLMProvider`.

### Implementation Location
- **Base Interface**: `BaseLLMProvider` in `backend/app/llm/provider.py`
- **Implementations**:
  - `FakeLLMProvider`: Deterministic offline provider for reliable evaluation and testing.
  - `LlamaCppProvider`: Local GGUF inference via `llama-cpp-python`.
  - `OllamaProvider`: Local REST API inference.
- **Configuration Switch**: `LLM_PROVIDER` in `backend/app/config.py`

### Class Architecture
```
                     â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                     â”‚   BaseLLMProvider     â”‚
                     â”‚  (Abstract Base Class)â”‚
                     â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                â”‚
        â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
        â–¼                       â–¼                       â–¼
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚ FakeLLMProvider  â”‚   â”‚ LlamaCppProvider â”‚   â”‚  OllamaProvider  â”‚
â”œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¤   â”œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¤   â”œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¤
â”‚ - Deterministic  â”‚   â”‚ - Local GGUF     â”‚   â”‚ - Local Daemon   â”‚
â”‚ - Zero Latency   â”‚   â”‚ - GPU Offload    â”‚   â”‚ - REST Endpoint  â”‚
â”‚ - Air-Gapped     â”‚   â”‚ - Privacy-Safe   â”‚   â”‚ - Air-Gapped     â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜   â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜   â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why is your demonstration currently running on FakeLLMProvider instead of calling ChatGPT or Gemini?"*
> **Presenter Answer**: *"Two critical reasons, sir. First, forensic data integrity: in real criminal or enterprise forensics, uploading proprietary server logs to third-party cloud APIs violates data sovereignty, privacy laws, and courtroom evidentiary standards. Second, engineering reproducibility: `FakeLLMProvider` operates as a deterministic test double that avoids neural-model inference overhead during deterministic test execution, proving that the verification engine, SQL queries, and frontend provenance work correctly during unit testing without cloud billing or network failure risks (it is a test fixture, not a real LLM). In live demonstration and deployment, we run `LLM_PROVIDER=llama_cpp` to execute local quantized models with software-level offline configuration (`OFFLINE_MODE=True`)."*

---

## 9. Deterministic Rule-Based Verification Engine

### What It Does
Validates extracted claims against ground-truth database records using deterministic Python predicates and parameterized SQL queries, eliminating LLM self-grading bias.

### Why Chosen Over Alternatives
- **LLM-as-a-Judge (Using LLM to verify LLM)**:
  - *Circular Reasoning*: If an LLM hallucinates an event, asking it whether that event occurred frequently results in confirmation bias.
  - *Non-Deterministic*: Verification outcomes can change between runs.
  - *Zero Legal Standing*: A probabilistic neural network cannot provide a mathematical certificate of proof.
- **Deterministic Rule-Based Engine (Chosen)**:
  - *100% Mathematical Proof*: Ground truth is evaluated solely via exact database records.
  - *Auditable*: Every verification generates the exact executed SQL query and bound parameters.

### Implementation Location
- **Engine**: `ClaimVerificationEngine` in `backend/app/verification/engine.py`
- **Predicates & Rules**: `backend/app/verification/predicates.py`
  - `RULE_AUTH_FAILURE_V1`: Queries `events` where `action = 'AUTH_FAILURE'` and validates IP and username.
  - `RULE_AUTH_SUCCESS_V1`: Queries `events` where `action = 'AUTH_SUCCESS'` and validates credentials.
  - `RULE_SESSION_START_V1`: Queries `events` for session opening records.

### Verification Execution Flow
```
Extracted Claim: "User admin failed password from 192.168.1.105"
         â”‚
         â–¼
Predicate Dispatcher (Matches Claim Type: AUTH_FAILURE)
         â”‚
         â–¼
Construct Parameterized SQL:
SELECT id, timestamp_utc, actor, source_ip, action
FROM events
WHERE action = ? AND source_ip = ? AND actor = ?
Params: ('AUTH_FAILURE', '192.168.1.105', 'admin')
         â”‚
         â–¼
Execute against read-only connection
         â”‚
         â”œâ”€â”€â–º Rows found >= 1 â”€â”€â–º Status: SUPPORTED, Confidence: 1.00
         â”œâ”€â”€â–º Opposing rows found â”€â–º Status: REFUTED
         â””â”€â”€â–º 0 rows found â”€â”€â”€â”€â”€â”€â”€â–º Status: INSUFFICIENT_EVIDENCE
```

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why can't you just ask the LLM to verify whether its own extracted claim is true?"*
> **Presenter Answer**: *"That would introduce circular hallucination. LLMs are generative probabilistic models, not deterministic truth verifiers. If a language model hallucinates an IP address, prompting it to verify that address often reproduces the same bias. In ForensicLens, the LLM is only an assistant for initial hypothesis extraction. The verification engine is completely deterministic: it uses compiled Python rules and parameterized SQL queries executed against the raw forensic database. A claim is only verified if the actual database rows prove it."*

---

## 10. Parameterized Read-Only SQL Execution & Injection Prevention

### What It Does
Executes verification queries using strictly parameterized query templates on read-only database connections, preventing SQL injection and data corruption.

### Why Chosen Over Alternatives
- **Dynamic String Formatting (`f"SELECT ... WHERE ip='{ip}'"`):** Highly vulnerable to SQL injection (e.g. an attacker injecting `admin' OR '1'='1` into an SSH username).
- **ORM-Only Queries**: Can introduce complex query generation overhead and lack transparency for forensic audit logging.
- **Parameterized SQL with PRAGMA query_only (Chosen)**: Direct, transparent, fast, and mathematically immune to SQL injection.

### Implementation Location
- **Connection Helper**: `backend/app/db/connection.py`
- **Predicate Implementation**: `backend/app/verification/predicates.py`

### Security Enforcement Mechanism
```python
# Exact pattern implemented across ForensicLens predicates:
query = """
    SELECT id, timestamp_utc, actor, source_ip, action, raw_record_id
    FROM events
    WHERE action = ? AND source_ip = ?
    ORDER BY timestamp_utc ASC
"""
cursor.execute(query, (action_param, ip_param))
```
1. **Parameter Separation**: User input is passed as separate tuples to the SQLite engine, never concatenated into the SQL statement string.
2. **Read-Only Connection Mode**: Verification connections execute `PRAGMA query_only = ON;`. Even if a malicious input broke past parameter binding, SQLite returns an immediate `SQLITE_READONLY` error on any `INSERT`, `UPDATE`, or `DELETE`.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How does ForensicLens protect its database from SQL injection if an attacker injects SQL payloads into a server's username log?"*
> **Presenter Answer**: *"ForensicLens implements defense-in-depth. First, every database query executed by the verification engine uses strict parameter binding via `?` placeholders, meaning the database driver treats input strictly as literal values, never executable code. Second, all verification connections enforce `PRAGMA query_only = ON` at the SQLite engine level, making data modification technically impossible during verification runs."*

---

## 11. Four-State Forensic Verification Logic & Confidence Scoring

### What It Does
Categorizes claims into four mutually exclusive evidentiary statuses with continuous confidence scores ($0.0$ to $1.0$).

### The Four Evidentiary States
| Status | Definition | Deterministic Criteria |
| :--- | :--- | :--- |
| **`SUPPORTED`** | The claim is corroborated by direct evidence records. | Found matching rows matching all predicate criteria (actor, IP, action, timestamp). |
| **`REFUTED`** | The claim is contradicted by direct evidence records. | Evidence directly contradicts the claim (e.g. claim asserts user login succeeded, but log proves failure). |
| **`INSUFFICIENT_EVIDENCE`** | The database contains no records confirming or refuting the claim. | Zero matching rows found for the asserted entities. |
| **`CONFLICTING`** | Multiple evidence sources provide mutually incompatible records. | Simultaneous records assert contradictory states at the same timestamp. |

### Confidence Scoring Algorithm
$$\text{Confidence Score} = \min\left(1.0, \frac{N_{\text{corroborating}}}{N_{\text{corroborating}} + N_{\text{contradicting}}} \cdot W_{\text{direct}}\right)$$
Where:
- $N_{\text{corroborating}}$: Number of validated database records matching predicate.
- $N_{\text{contradicting}}$: Number of contradicting records.
- $W_{\text{direct}}$: Direct record citation weight ($1.0$ if cited record IDs directly match predicate output, $0.7$ if inferred from surrounding context).

In `CASE-DEMO`, all 5 claims have $N_{\text{contradicting}} = 0$ and direct citation matches, yielding $\text{Confidence} = 1.00$.

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why is a binary True/False verification model insufficient for digital forensics?"*
> **Presenter Answer**: *"In criminal jurisprudence, absence of evidence is not proof of falsity. If a log file does not record a user logout, that does not mean the user never logged outâ€”it means the evidence is insufficient. Binary models force a system to declare an unrecorded fact 'False', which is scientifically inaccurate. Our four-state architecture explicitly distinguishes between a refuted claim and an unprovable claim, which is essential for court presentation."*

---

## 12. Dense Vector Retrieval Architecture (ChromaDB & BGE Embeddings)

### What It Does
Enables semantic search across evidence chunks and legal statutory provisions by mapping textual meaning into a high-dimensional vector space.

### Why Chosen Over Alternatives
- **GloVe / Word2Vec**: Bag-of-words limitations, cannot understand sentence-level context or negation.
- **OpenAI Ada-002 / Text-Embedding-3**: Requires cloud connection, breaks air-gapped forensic privacy.
- **BGE-small-en-v1.5 + ChromaDB (Chosen)**: State-of-the-art MTEB benchmark performance, lightweight (133 MB model size, 384 dimensions), runs entirely on local CPU, stored locally in embedded ChromaDB.

### Implementation Location
- **Vector Store Wrapper**: `backend/app/retrieval/vector.py`
- **Collection Management**: `get_collection(case_id)`
- **Model**: `BAAI/bge-small-en-v1.5` running via `fastembed` or `sentence-transformers`

### Mathematical Foundation: Cosine Similarity
Given query embedding vector $\vec{u} \in \mathbb{R}^{384}$ and document chunk vector $\vec{v} \in \mathbb{R}^{384}$:
$$\text{Cosine Similarity}(\vec{u}, \vec{v}) = \frac{\vec{u} \cdot \vec{v}}{\|\vec{u}\|_2 \|\vec{v}\|_2} = \frac{\sum_{i=1}^{384} u_i v_i}{\sqrt{\sum_{i=1}^{384} u_i^2} \sqrt{\sum_{i=1}^{384} v_i^2}}$$
Vectors are $L_2$-normalized upon insertion, reducing computation to a fast dot product:
$$\text{Similarity}(\vec{u}, \vec{v}) = \vec{u} \cdot \vec{v}$$

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why do you need vector embeddings if you already have BM25 keyword search?"*
> **Presenter Answer**: *"BM25 requires exact lexical keyword overlap. If an investigator searches for 'brute force intrusion', but the log file contains 'sshd: Failed password for invalid user', BM25 returns zero results because none of the keywords match. Vector embeddings capture semantic intent, projecting 'brute force intrusion' and 'failed password retries' to proximate points in vector space, allowing the system to retrieve conceptually relevant evidence that lexical search misses."*

---

## 13. Reciprocal Rank Fusion (RRF) & Cross-Encoder Reranking

### What It Does
Combines disparate ranked result sets from lexical (BM25) and semantic (Vector) search into a single optimal ranking, subsequently refined by a neural cross-encoder.

### Why Chosen Over Alternatives
- **Linear Score Combination ($\alpha \cdot S_{\text{bm25}} + (1-\alpha) \cdot S_{\text{vector}}$)**: Extremely fragile because BM25 scores (unbounded) and cosine similarity ($[0, 1]$) have completely different distributions and cannot be normalized cleanly.
- **Reciprocal Rank Fusion (Chosen)**: Scale-invariant, robust, relies strictly on rank positions rather than arbitrary raw scores.

### Mathematical Formulation of RRF
Given search engines $M = \{\text{BM25}, \text{Vector}\}$, the RRF score of document $d$ is:
$$\text{RRF\_Score}(d) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
Where:
- $r_m(d) \in \{1, 2, 3, \dots\}$: Rank of document $d$ in system $m$.
- $k$: Smoothing constant (standard $k = 60$). Prevents top-ranked outliers from completely dominating the aggregate score.

### Cross-Encoder Reranking
```
Top 20 RRF Candidates â”€â”€â–º Cross-Encoder (BAAI/bge-reranker-base) â”€â”€â–º Top 5 Final Findings
                          Joint Attention: [CLS] Query [SEP] Document [EOS]
```
Unlike bi-encoders which compute embeddings independently, the cross-encoder feeds query and document together through full cross-attention layers, computing a deep interaction relevance score.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How does Reciprocal Rank Fusion solve the score normalization problem in hybrid search?"*
> **Presenter Answer**: *"Raw BM25 scores are unbounded positive numbers dependent on document length and corpus size, whereas vector cosine similarity is bounded between -1 and +1. Normalizing them linearly requires arbitrary min-max scaling that breaks when new documents arrive. RRF ignores score magnitudes entirely and operates purely on ordinal ranks. A document ranked #1 by BM25 and #2 by vector search receives $\frac{1}{60+1} + \frac{1}{60+2}$, providing a robust, scale-invariant mathematical combination."*

---

## 14. Forensic Privacy Preserving Pseudonymization (L0â€“L3)

### What It Does
Protects Personally Identifiable Information (PII) during automated analysis through progressive redaction levels while preserving evidentiary utility.

### Redaction Levels
| Level | Name | Description & Transformation |
| :--- | :--- | :--- |
| **L0** | Raw Unredacted | Evidence in raw form. Restricted strictly to authorized lead forensic examiners. |
| **L1** | Pseudonymized | Direct identifiers replaced with consistent HMAC tokens (e.g. `192.168.1.105` $\to$ `IP_SEC_8F12`). Preserves structural correlation. |
| **L2** | Masked / Redacted | Sensitive fields masked completely (e.g. `admin` $\to$ `[REDACTED_USER]`, `192.168.1.105` $\to$ `192.168.x.x`). |
| **L3** | Synthetic | PII replaced with synthetic entities for safe demonstration or training. |

### Implementation Mechanism
- Keyed HMAC-SHA256: Pseudonym tokens use a case-specific secret salt:
  $$\text{Token} = \text{"IP\_"} + \text{HMAC-SHA256}(\text{Raw\_IP}, \text{Case\_Salt})[:8]$$
- Reversibility: The mapping table is stored encrypted in `case.db`. Only users possessing the case cryptographic master key can de-anonymize records for court presentation.

### Evaluator Question & Technical Answer
> **Evaluator**: *"Why is reversible pseudonymization better than total anonymization in forensic investigations?"*
> **Presenter Answer**: *"Total irreversible anonymization destroys evidentiary value; you cannot prosecute an unknown IP address or anonymous identity. However, exposing raw PII to junior analysts or external LLM inference pipelines violates privacy standards like the Digital Personal Data Protection Act (DPDPA 2023). ForensicLens uses keyed HMAC pseudonymization: during analysis, analysts work on tokenized data, but the case supervisor can deterministically reverse the tokens back to real evidence using the secure case salt when filing the formal court complaint."*

---

## 15. Indian Statutory Legal Knowledge Base Architecture

### What It Does
Encapsulates key provisions of Indian criminal and evidentiary statutes as structured, machine-searchable legal entities with explicit statutory elements.

### Statutes Covered
1. **Bharatiya Sakshya Adhiniyam, 2023 (BSA)**: Replaced the Indian Evidence Act, 1872.
   - *Key Section*: **Section 63** (Admissibility of electronic records, replacing IEA Section 65B).
2. **Bharatiya Nyaya Sanhita, 2023 (BNS)**: Replaced the Indian Penal Code, 1860.
3. **Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)**: Replaced the Code of Criminal Procedure, 1973.
   - *Key Section*: **Section 531** (Repeal and savings clause governing procedural transition).
4. **Information Technology Act, 2000 (IT Act)**:
   - Sections 43, 66 (Computer-related offences, unauthorized access).

### Schema Architecture
```sql
CREATE TABLE legal_provisions (
    id TEXT PRIMARY KEY,               -- e.g. 'LEG-BSA-SEC-63'
    act_name TEXT NOT NULL,            -- 'Bharatiya Sakshya Adhiniyam, 2023'
    act_code TEXT NOT NULL,            -- 'BSA'
    section_number TEXT NOT NULL,      -- '63'
    title TEXT NOT NULL,               -- 'Admissibility of electronic records'
    raw_text TEXT NOT NULL,            -- Full statutory legal text
    temporal_status TEXT NOT NULL      -- 'CURRENT_IN_FORCE'
);

CREATE TABLE legal_elements (
    id TEXT PRIMARY KEY,               -- e.g. 'ELM-BSA-63-1'
    provision_id TEXT NOT NULL,        -- FK to legal_provisions(id)
    element_index INTEGER NOT NULL,    -- 1, 2, 3...
    element_text TEXT NOT NULL,        -- Explicit requirement (e.g. hash integrity)
    requirement_type TEXT NOT NULL     -- 'MANDATORY' or 'DISCRETIONARY'
);
```

### Exact Citation Resolution Engine
Implements a deterministic citation parser that recognizes statutory abbreviations (`"BSA Sec 63"`, `"BNS 318"`, `"IT Act s.66"`). When a citation pattern is identified, it bypasses approximate vector search and loads the exact statutory record in $O(1)$ time.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How does ForensicLens link technical server logs to statutory provisions of Indian law?"*
> **Presenter Answer**: *"We model statutes not as monolithic blocks of text, but as structured relational entities broken down into discrete 'elements of offence' or 'procedural admissibility criteria'. For example, Section 63 of the BSA contains distinct statutory elements: lawful custody, continuous operation, and cryptographic integrity. Extracted forensic findings are mapped directly to these elements, allowing the software to compute whether the technical evidence satisfies each statutory requirement."*

---

## 16. Temporal Legal Assessment Engine (BNSS Section 531 Savings Clause)

### What It Does
Computes the legally applicable statute by evaluating the temporal delta between the date of criminal conduct and the date of legal proceedings, enforcing the statutory savings clause of BNSS Section 531.

### The Legal Problem
On **July 1, 2024**, India replaced its colonial-era criminal statutes (IPC, CrPC, IEA) with modern laws (BNS, BNSS, BSA). Determining which law applies is not straightforward:
- **Article 20(1) of the Constitution of India**: Protection against ex post facto criminal laws. Substantive offences must be charged under the law in force at the time the act was committed.
- **BNSS Section 531(2)(a)**: Procedural savings clause. Any appeal, application, trial, inquiry, or investigation pending prior to July 1, 2024, continues under CrPC 1973.

### Algorithmic Decision Flow
```
Inputs: conduct_date, proceeding_date, proceeding_type
                    â”‚
                    â–¼
          Is conduct_date < 2024-07-01?
         â”œâ”€â”€ YES â”€â”€â–º Substantive Law: IPC 1860 / IEA 1872
         â””â”€â”€ NO  â”€â”€â–º Substantive Law: BNS 2023 / BSA 2023
                    â”‚
                    â–¼
          Is proceeding_date < 2024-07-01?
         â”œâ”€â”€ YES â”€â”€â–º Procedure: CrPC 1973
         â””â”€â”€ NO  â”€â”€â–º Is it an ongoing trial/appeal instituted before 2024-07-01?
                     â”œâ”€â”€ YES (BNSS s.531 applies) â”€â”€â–º Procedure: CrPC 1973
                     â””â”€â”€ NO (New proceeding)      â”€â”€â–º Procedure: BNSS 2023
```

### Case Example Output
- *Conduct Date*: 2026-03-29
- *Proceeding Date*: 2026-03-30
- *Status*: `CURRENT_IN_FORCE`
- *Governing Law*: Bharatiya Sakshya Adhiniyam, 2023, Section 63.
- *Certificate Required*: Electronic Record Certificate under BSA Section 63(4).

### Evaluator Question & Technical Answer
> **Evaluator**: *"If an unauthorized SSH intrusion occurred in May 2024, but the police file the chargesheet today, which law applies according to your system?"*
> **Presenter Answer**: *"Under Article 20(1) of the Constitution and Section 531 of the BNSS, the substantive offence of unauthorized access must be charged under the law in force at the time of conductâ€”meaning Section 66 of the IT Act read with the Indian Penal Code 1860. However, for presenting electronic evidence today in 2026, the procedural certificate is filed under Section 63 of the Bharatiya Sakshya Adhiniyam 2023. Our Temporal Assessment Engine calculates these exact transition dates and alerts the investigator to prevent procedural dismissal."*

---

## 17. Case Legal Mapping & Statutory Element Evaluation

### What It Does
Maps verified forensic claims to statutory elements within a case and evaluates whether the evidence base satisfies the evidentiary burden required for that statute.

### Database Schema (Migration 007)
Implemented via `backend/migrations/007_case_legal_mappings.sql`:
1. `case_legal_mappings`: Links a case to a specific legal provision (`case_id`, `provision_id`, `status`).
2. `case_legal_elements`: Tracks per-element satisfaction status (`SATISFIED`, `PARTIALLY_SATISFIED`, `UNSATISFIED`).
3. `case_legal_evidence`: Associative join table linking `claim_id` $\to$ `element_id`.
4. `case_legal_audit`: Append-only history of every legal mapping decision.

### Sufficiency Evaluation State Machine
$$\text{Element Status} = \begin{cases}
\text{SATISFIED} & \text{if } \ge 1 \text{ linked claim is } \text{SUPPORTED} \text{ and } 0 \text{ are } \text{REFUTED} \\
\text{UNSATISFIED} & \text{if } 0 \text{ linked claims exist, or all linked claims are } \text{REFUTED} \\
\text{PARTIALLY\_SATISFIED} & \text{if linked claims are } \text{INSUFFICIENT\_EVIDENCE}
\end{cases}$$
The overall statutory provision is marked `SATISFIED` if and only if **all mandatory elements** reach `SATISFIED`.

### Evaluator Question & Technical Answer
> **Evaluator**: *"How does the system determine whether an electronic record meets the requirements of BSA Section 63?"*
> **Presenter Answer**: *"BSA Section 63 specifies distinct conditions: production during regular activity, lawful custody, uncorrupted computer operation, and cryptographic hash verification. Through Migration 007's `case_legal_elements` table, our system maps verified findingsâ€”such as our SHA-256 hash check and verified SSH logsâ€”to each condition. Only when every mandatory element has at least one verified SUPPORTED claim does the system mark the legal requirement satisfied."*

---

## 18. Append-Only Audit History & SQLite Database Triggers

### What It Does
Guarantees evidentiary non-repudiation at the storage engine level by using SQLite database triggers that block in-place mutation or deletion of evidence and maintain an append-only audit trail.

### Why Chosen Over Alternatives
- **Application-Level Enforcement (Python code)**: Vulnerable to developer error, bypass via direct database connections, or API bugs.
- **SQLite Database Triggers (Chosen)**: Enforced directly inside the SQLite database engine in C. Applies universally regardless of whether queries originate from FastAPI, Python CLI, or an external SQLite browser.

### Trigger Implementation
From `backend/migrations/001_initial_schema.sql` and `006_claim_verification_engine.sql`:
```sql
-- Prevent updates to ingested evidence
CREATE TRIGGER prevent_evidence_update
BEFORE UPDATE ON evidence_files
BEGIN
    SELECT RAISE(ABORT, 'ForensicLens Violation: Evidence files are immutable and cannot be updated.');
END;

-- Prevent deletion of ingested evidence
CREATE TRIGGER prevent_evidence_delete
BEFORE DELETE ON evidence_files
BEGIN
    SELECT RAISE(ABORT, 'ForensicLens Violation: Evidence files are immutable and cannot be deleted.');
END;

-- Record all claim verifications in append-only log
CREATE TRIGGER audit_claim_verification_insert
AFTER INSERT ON claim_verifications
BEGIN
    INSERT INTO case_audit_log (id, case_id, action, target_table, target_id, timestamp_utc)
    VALUES (
        hex(randomblob(8)),
        NEW.case_id,
        'CLAIM_VERIFIED',
        'claim_verifications',
        NEW.id,
        strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    );
END;
```

### Verification in `CASE-DEMO`
- In `data/cases/CASE-DEMO/case.db`, executing `DELETE FROM evidence_files;` throws:
  `RuntimeError: ForensicLens Violation: Evidence files are immutable and cannot be deleted.`
- Evidentiary integrity is enforced by the database engine itself.

### Evaluator Question & Technical Answer
> **Evaluator**: *"If someone gains access to the server filesystem, what stops them from modifying an evidence record directly in the SQLite database?"*
> **Presenter Answer**: *"We enforce immutability at two layers. First, inside SQLite, engine-level triggers abort any `UPDATE` or `DELETE` statement executed against the `evidence_files` table with an exception. Second, the SHA-256 hash recorded at ingestion is checked during periodic audits; even if a user bypassed SQLite by raw hex-editing the `.db` binary on disk, our verification layer re-computes the SHA-256 hash of the vault file and detects the mismatch instantly."*

---

*End of Technical Deep Dive Reference Manual.*
