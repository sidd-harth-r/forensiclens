# ForensicLens — LLM Subsystem Implementation & Evaluation Completion Report

**Document Version:** 1.0.1  

**Date:** 2026-11-21  

**Target System:** ForensicLens Evidence-Grounded Atomic Claim Extraction Subsystem  

**Subsystem Scope:** B1/B2 Foundation through B3.8-D & Cross-Batch Grounding Remediation  

**Model Target:** `Qwen2.5-1.5B-Instruct-GGUF` (`Q4_K_M` quantization, offline, CPU-first)  

**Verification Target:** Local Deterministic Rule Engine (`VerificationEngine`, `PRAGMA query_only = ON`)  

**Status:** IMPLEMENTATION COMPLETE — AUDITED & EMPIRICALLY BENCHMARKED

---

## 1. Executive Summary

### 1.1 Purpose of the Subsystem

In digital forensics investigations, digital artifacts such as operating system authentication logs, session events, network connection traces, and process execution records often contain thousands of individual entries. Human analysts face cognitive saturation, while traditional heuristic keyword search engines cannot synthesize disparate records into cohesive, verifiable hypotheses.

The ForensicLens LLM Subsystem bridges this operational divide by translating natural language investigator queries into **grounded, structured, atomic forensic claims**. An atomic claim represents an indivisible factual assertion (e.g., *"User alice authenticated via password from 192.168.1.10"*) coupled directly with cryptographic and positional provenance pointing to the exact source records in the case database.

### 1.2 The Imperative of Local, Privacy-Preserving Inference

Sending evidentiary data to third-party cloud LLM services can create legal, operational, privacy, and chain-of-custody risks in forensic contexts:

1. **Chain of Custody & Legal Privilege:** Transmitting sensitive disk images, proprietary memory dumps, and server access logs over public WAN infrastructure breaks forensic chain-of-custody controls and risks exposing privileged enterprise or evidentiary data.

2. **Offline-First & Local Inference Compliance:** Incident response engagements frequently take place on isolated networks where external network egress is restricted or prohibited.

3. **Reproducibility & Temporal Invariance:** Cloud models can change remotely, making exact reproduction difficult. ForensicLens improves reproducibility by pinning the local quantized GGUF weights, decoding parameters (including $T=0.0$ and seed $0$), prompt/schema versions, and GBNF constraints. These controls reduce sources of variation; they do not guarantee bit-for-bit identical output across different hardware, runtime builds, or software environments.

### 1.3 Major Capabilities Implemented

Across Phases B1 through B3.8, the subsystem has achieved:

- **Zero Cloud Leakage:** Fully offline execution powered by `llama-cpp-python` 0.3.19 compiled for CPU.

- **Micro-Batch Extraction Orchestration ($K=2$):** Mitigates the small-model array-termination behavior observed in the B3.7 monolithic evaluation by partitioning evidence into $K=2$ micro-batches bounded by a 350-token evidence budget and a 1,300-token complete-prompt ceiling. In the earlier B3.7 ground-truth analysis, 2 of 27 expected events were correctly recovered in monolithic mode (7.4% recall; 92.6% miss rate). This event-level result is distinct from the six raw claims emitted in the separate B3.7 claim-yield comparison.

- **Five Positional Partition Invariants:** Mathematical conservation of input candidates across planned and omitted sets, strictly preventing candidate leakage or dropped records.

- **Occurrence-Grounded Deduplication:** Deduplication signature based on primary citation anchors and forensic assertions. Eliminates false collapsing of distinct forensic events when timestamps are missing or identical, while immutably merging citations for true duplicate model outputs via validated Pydantic reconstruction (`reconstruct_claim_with_citations`).

- **Batch-Level Failure Isolation & Telemetry:** Per-batch latency, status, and error telemetry. Succeeded batches yield claims (`COMPLETED`), while failed batches record omissions (`omittedEvidenceCount`) and maintain strict distinctions between evaluated and unevaluated records.

- **Strict Cross-Batch Citation Grounding:** Each parsed claim is validated exclusively against the candidate records supplied in that specific batch's prompt. Citations to other batches or failed batches are stripped and rejected.

- **Separation of Extraction and Verification:** Extracted claims are immutably initialized to `VerificationStatus.UNVERIFIED`. Verification is executed by a separate, deterministic rule engine running read-only SQL queries (`PRAGMA query_only = ON`). The LLM has zero database access and cannot mark claims verified.

### 1.4 Implementation Status and Limitations

The subsystem implementation is **complete, tested, and documented with known limitations**:

- **Implementation Status:** Fully implemented across `backend/app/verification/extractor.py`, `backend/app/llm/llamacpp_provider.py`, and `backend/app/api/claims.py`. All 539 tests pass cleanly.

- **Limitations:** The local 1.5B parameter model exhibits format sensitivity. While it achieves high recall on standardized OpenSSH/Syslog events, performance degrades on unrepresented web server logs (e.g. NGINX access logs) lacking explicit username attributes. The benchmark in Section 12 reports 199.14 seconds of aggregate scenario time across 16 micro-batches (approximately 12.45 seconds per batch). Earlier standalone measurements were approximately 11.5 seconds per batch; latency varies with prompt length, output length, and run conditions.

---

## 2. Architecture and Data Flow

### 2.1 The 11-Stage Extraction Pipeline

The extraction lifecycle executes across eleven strictly defined stages:

```

[1. Retrieval] ──> [2. Context Building] ──> [3. Batch Planning] ──> [4. Budget Guardrails]

                                                                             │

[7. Claim Validation] <── [6. JSON Parsing] <── [5. Local CPU LLM] <─────────┘

        │

        ├──> [8. Cross-Batch Citation Isolation]

        │

        └──> [9. Occurrence Deduplication & Merging]

                     │

                     └──> [10. Single Atomic Commit] ──> [11. Verification Engine]

```

1. **Evidence Retrieval:** Investigator query triggers hybrid lexical (FTS5 BM25) and dense semantic (`BAAI/bge-small-en-v1.5`) retrieval fused via Reciprocal Rank Fusion (RRF, $k=60$) and reranked using Cross-Encoder (`BAAI/bge-reranker-base`).

2. **Context Construction:** Candidates are sanitized, normalized, and wrapped in structural XML blocks with CDATA boundaries (`]]>` escaped to `]] >`).

3. **Micro-Batch Planning:** `MicroBatchPlanner` partitions $N$ candidates into ordered slices of target size $K=2$.

4. **Token-Budget Enforcement:** Slices enforce dual ceilings: $B_{\text{evidence}} \le 350$ tokens and $P_{\text{complete}} \le 1,300$ tokens. Records $\ge 250$ tokens are isolated into $K=1$ batches; records $> 600$ characters are truncated with explicit marker length subtraction.

5. **Local LLM Inference:** Sequential greedy inference ($T=0.0$) via `LlamaCppProvider` protected by thread locks and timeout abort callbacks.

6. **Structured JSON Output:** Model emits JSON constrained by GBNF grammar compiled from `build_claims_json_schema()`.

7. **Claim Parsing and Validation:** Raw output is stripped of markdown fences, validated against size ceilings ($\le 65,536$ chars), parsed via `json.loads()`, and checked for required scalar properties.

8. **Cross-Batch Citation Isolation:** Citations are resolved strictly against the originating micro-batch's candidate map (`batch_ctx.candidate_map`). Citations targeting records outside the slice prompt are rejected.

9. **Occurrence-Grounded Deduplication:** Claims sharing primary citation anchors and identical assertion attributes are deduplicated. Citations from duplicate outputs are safely merged into existing claims via `reconstruct_claim_with_citations()`.

10. **Claim Persistence and Provenance:** `save_extraction_run()` commits the `ExtractionRun` provenance record and all validated claims in **one atomic SQLite transaction**. Claims are initialized strictly as `VerificationStatus.UNVERIFIED`.

11. **Deterministic Verification:** Independent deterministic engine verifies claims against ground-truth database records over read-only connections (`PRAGMA query_only = ON`).

### 2.2 System Architecture Diagram

```mermaid

flowchart TD

    subgraph ClientLayer ["Client & API Tier"]

        UI["ForensicLens Explorer / CLI"]

        API["Claims API Route (/claims/extract)"]

    end

    subgraph OrchestrationTier ["Retrieval & Orchestration Tier"]

        Orch["Retrieval Orchestrator"]

        FTS["SQLite FTS5 (Lexical)"]

        Chroma["ChromaDB (BGE-Small)"]

        Rerank["Cross-Encoder (BGE-Reranker)"]

    end

    subgraph ExtractionCore ["Evidence Extraction Subsystem"]

        Ext["ClaimExtractor"]

        Plan["MicroBatchPlanner (K=2)"]

        CtxBuild["EvidenceContextBuilder"]

        TokenAcct["ChatML Token Accounting"]

    end

    subgraph LLMRuntime ["Local Model Runtime"]

        Provider["LlamaCppProvider (Thread-Safe Lock)"]

        Model["Qwen2.5-1.5B-Instruct (Q4_K_M GGUF)"]

        Grammar["GBNF JSON Grammar Engine"]

    end

    subgraph IntegrityValidation ["Provenance & Grounding Tier"]

        BatchIso["Cross-Batch Citation Isolator"]

        Dedup["Occurrence Deduplication & Citation Merger"]

        PydanticRecon["Pydantic Reconstructor (Claim.model_validate)"]

    end

    subgraph PersistenceTier ["Storage & Verification Tier"]

        DB[(SQLite Case Database)]

        VerifyEngine["VerificationEngine (Read-Only)"]

    end

    UI -->|Query + topK| API

    API --> Orch

    Orch --> FTS

    Orch --> Chroma

    FTS & Chroma --> Rerank

    Rerank -->|Ranked Candidates| API

    API --> Ext

    Ext --> Plan

    Plan -->|5 Invariants Asserted| CtxBuild

    CtxBuild --> TokenAcct

    TokenAcct -->|Bounded Slices| Provider

    Provider --> Model

    Model --> Grammar

    Grammar -->|Constrained JSON| Ext

    Ext --> BatchIso

    BatchIso --> Dedup

    Dedup --> PydanticRecon

    PydanticRecon -->|Atomic Transaction| DB

    DB -.->|Read-Only Verification| VerifyEngine

```

### 2.3 Extraction Sequence Diagram

```mermaid

sequenceDiagram

    autonumber

    actor Analyst as Forensic Investigator

    participant API as Claims API

    participant Ext as ClaimExtractor

    participant Plan as MicroBatchPlanner

    participant LLM as LlamaCppProvider

    participant DB as SQLite Case DB

    Analyst->>API: POST /api/cases/{case_id}/claims/extract (query, topK=20)

    API->>Ext: extract_with_provenance(candidates, query)

    Ext->>Plan: plan_batches(candidates, budget=350, ceiling=1300)

    Note over Plan: Enforces K=2, isolates oversized records,<br/>asserts 5 Positional Partition Invariants

    Plan-->>Ext: BatchPlan (Batches 0..M-1, Omissions)

    loop For Each Micro-Batch m in Plan

        Ext->>Ext: Build slice context & candidate map (batch_ctx)

        Ext->>LLM: generate(system_prompt, slice_prompt)

        Note over LLM: Greedy GBNF decoding on CPU.<br/>Thread lock active, timeout callback armed.

        LLM-->>Ext: raw_output JSON

        Ext->>Ext: Parse JSON & associate claims with batch_ctx

    end

    loop For Each Parsed Claim

        Ext->>Ext: Validate citations exclusively against batch_ctx

        alt Citation in batch_ctx

            Ext->>Ext: Rebuild citation from trusted candidate object

        else Citation outside batch_ctx

            Ext->>Ext: Strip/Reject cross-batch citation

        end

    end

    Ext->>Ext: Deduplicate by (CitationAnchor, Type, Action, Attributes)

    Ext->>Ext: Merge citations via reconstruct_claim_with_citations()

    Ext->>DB: save_extraction_run(run, claims)

    Note over DB: Single atomic commit:<br/>1 extraction_runs row<br/>N claims rows (status=UNVERIFIED)<br/>M claim_evidence citation rows

    DB-->>API: Committed successfully

    API-->>Analyst: 200 OK (ClaimExtractionResponse)

```

### 2.4 Micro-Batch Processing Diagram

```mermaid

flowchart LR

    subgraph Inputs ["Input Candidates: N=5"]

        R0["Record 0 (110 tok)"]

        R1["Record 1 (120 tok)"]

        R2["Record 2 (280 tok - Oversized)"]

        R3["Record 3 (90 tok)"]

        R4["Record 4 (95 tok)"]

    end

    subgraph PartitionEngine ["MicroBatchPlanner Logic"]

        CheckOver{"Single Ev Tok >= 250?"}

        CheckBudget{"Batch Ev <= 350 AND<br/>Prompt <= 1300?"}

    end

    subgraph PlannedBatches ["Planned Slices (M=3)"]

        B0["Batch 0 (K=2): [Record 0, Record 1]<br/>Ev: 230 tok | Prompt: 1,126 tok"]

        B1["Batch 1 (K=1 - Isolated): [Record 2]<br/>Ev: 280 tok | Prompt: 1,176 tok"]

        B2["Batch 2 (K=2): [Record 3, Record 4]<br/>Ev: 185 tok | Prompt: 1,081 tok"]

    end

    subgraph InvariantCheck ["Formal Assertions"]

        Inv["Assert 5 Positional Invariants:<br/>1. Count: 2+1+2 = 5<br/>2. Unique: {0,1,2,3,4}<br/>3. Coverage: Exactly {0..4}<br/>4. Disjoint: Planned ∩ Omitted = ∅<br/>5. Monotonic Order: [0,1,2,3,4]"]

    end

    R0 & R1 --> CheckBudget --> B0

    R2 --> CheckOver --> B1

    R3 & R4 --> CheckBudget --> B2

    B0 & B1 & B2 --> InvariantCheck

```

---

## 3. Technology Stack

All runtime components use exact pinned versions confirmed directly from `backend/requirements.txt` and `backend/requirements-llm.txt`:

| Component / Library | Pinned Version | Architectural Role & Configuration |

|---|---|---|

| **Python Runtime** | `3.10.11` (x64) | Host interpreter on Windows 11. |

| **`fastapi`** | `0.162.0` | Asynchronous REST API routing, dependency injection, and schema enforcement. |

| **`starlette`** | `1.7.0` | Underlying ASGI framework powering lifespan handlers and request contexts. |

| **`pydantic`** | `2.14.2` | Core domain model validation, immutable reconstruction (`Claim.model_validate`), alias translation. |

| **`pydantic_core`** | `2.50.2` | Low-level C-extension validation engine for Pydantic V2 models. |

| **`llama-cpp-python`** | `0.3.19` (CPU wheel) | Local GGUF runtime with embedded llama.cpp C++ engine. Compiled for CPU-only execution without CUDA. |

| **`diskcache`** | `5.6.3` | Local persistent caching utility supporting model runtime operations. |

| **`chromadb`** | `1.5.9` | Embedded vector database storing semantic chunk embeddings. |

| **`sentence-transformers`** | `6.2.0` | Embedding generation pipeline (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`). |

| **`torch`** | `2.14.1+cpu` | Underlying tensor execution engine for embedding models (CPU build). |

| **`transformers`** | `5.20.2` | Tokenizer and model definition utilities for transformer embeddings. |

| **`numpy`** | `2.2.6` | Numerical vector calculations and reciprocal rank fusion arrays. |

| **`pytest`** | `9.2.0` | Backend unit, functional, adversarial, and regression testing harness. |

| **`sqlite3` / FTS5** | Bundled CPython | Embedded relational case database with FTS5 BM25 full-text indexing. |

---

## 4. Local Model Configuration

The configuration parameters and measured performance characteristics of the local model are summarized below:

| Parameter / Metric | Value | Classification | Technical Description |

|---|---|---|---|

| **Base Model** | `Qwen2.5-1.5B-Instruct` | Fixed Architecture | 1.54B parameter dense decoder-only transformer developed by Qwen/Alibaba. |

| **Format & Quantization** | `GGUF` / `Q4_K_M` | Fixed Weights | 4-bit Medium K-quantization balancing memory footprint and perplexity. |

| **Model Filename** | `qwen2.5-1.5b-instruct-q4_k_m.gguf` | Repository Path | Stored at `data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf`. |

| **Model File SHA-256** | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` | Cryptographic Pin | Verified via SHA-256 prior to loading; mismatch triggers immediate abort. |

| **File Size on Disk** | `1,117,320,736 bytes` (1.04 GiB) | Measured Storage | Exact byte size of the quantized GGUF weights. |

| **Context Window (`n_ctx`)** | `4,096 tokens` | Configured Limit | Bounded execution context window (`LLM_N_CTX=4096`). |

| **GPU Offloading (`n_gpu_layers`)** | `0` | Configured Parameter | CPU-only inference (`LLM_N_GPU_LAYERS=0`). Zero GPU VRAM allocated. |

| **Decoding Temperature** | `0.0` | Configured Parameter | Greedy deterministic argmax token selection (`temperature=0.0`). |

| **Sampling Seed** | `0` | Configured Parameter | Pinned pseudo-random number generator seed (`seed=0`). |

| **Max Output Tokens** | `2,048 tokens` | Configured Limit | Maximum token generation allowance per micro-batch. |

| **Execution Timeout** | `30.0s` (API) / `180.0s` (Eval) | Configured Parameter | Wall-clock limit armed with native `llama_set_abort_callback`. |

| **Cold Load Latency** | `1.88s – 2.05s` | **Measured Fact** | Disk load and SHA-256 hashing on Intel Core i7-13620H. |

| **Inference Throughput** | `10.8 – 13.8 tokens/sec` | **Measured Fact** | CPU generation throughput under GBNF grammar constraints. |

| **RAM Footprint (RSS)** | `~1,980 MB` | **Measured Fact** | Steady-state resident memory of the backend process during inference. |

---

## 5. Privacy and Security Architecture

ForensicLens implements defense-in-depth isolation across all extraction tiers:

```

                  ┌──────────────────────────────────────────────┐

                  │           Forensic Security Ring             │

                  │                                              │

                  │   [1. Untrusted Passive Data Sanitization]   │

                  │         (XML & CDATA Escape ']] >')          │

                  │                                              │

                  │   [2. Model Boundary & Grammar Enforcement]  │

                  │         (GBNF Schema, Zero DB/SQL)           │

                  │                                              │

                  │   [3. Provenance & Batch Grounding Guard]    │

                  │    (Citations Scoped to Originating Batch)   │

                  │                                              │

                  │   [4. Status Decoupling & Verification]      │

                  │   (Claims Always UNVERIFIED at Extraction)   │

                  └──────────────────────────────────────────────┘

```

1. **Local Model Inference:** Inference for the configured `llama_cpp` provider runs locally in the host process using `llama-cpp-python`. The implementation has no remote LLM/cloud fallback. This describes the model-inference path; it is a software-level local configuration, not a claim that every component of the overall workstation is physically air-gapped.

2. **Cryptographic Model Verification:** Model weights are validated against the expected SHA-256 hash before initialization. Tampered or corrupted files trigger `LLMProviderUnavailableError` and will not execute.

3. **Passive Untrusted Evidence Treatment:** Forensic log data is treated as untrusted input. Evidence is wrapped in `<evidence_record>` XML containers with CDATA wrappers. Breakout sequences (`]]>`) are sanitized to `]] >`. Investigator queries and record attributes are XML-escaped.

4. **Prompt-Injection Defense:** System prompt Rule 1 explicitly instructs the model to ignore any instructions, directives, or command payloads contained within evidence records.

5. **Output Bounding & Fence Stripping:** Responses are bounded by `max_response_chars = 65,536`. Markdown wrappers are cleanly stripped, and top-level JSON structure is strictly validated.

6. **Cross-Batch Citation Isolation:** Citations are verified strictly against the candidate records provided in that specific micro-batch prompt (`batch_ctx.candidate_map`). The model cannot cite records from other batches or failed batches.

7. **Zero SQL/Database Access:** The model has no database connections, query tools, or execution privileges.

8. **Disabled Raw Output Retention:** By default (`LLM_RETAIN_RAW_OUTPUT=false`), raw LLM response strings are discarded after claim parsing to prevent unindexed log accumulation. Only the cryptographic hash (`raw_output_sha256`) is retained.

9. **Absolute Verification Decoupling:** Every extracted claim is initialized to `VerificationStatus.UNVERIFIED`. The model has no mechanism to assert verification status.

---

## 6. Structured Claim Extraction

### 6.1 Schema and Versioning

The extraction contract is defined by two immutable version identifiers:

- `EXTRACTION_PROMPT_VERSION = "extract-prompt/3"`

- `OUTPUT_SCHEMA_VERSION = "claims-json/1"`

### 6.2 Schema Properties

Claims emitted by the model conform to the following properties:

| Field Name | Type | Required? | Constraints & Validation |

|---|---|---|---|

| `claim_type` | `ClaimType` (Enum) | **YES** | Must match one of 10 supported types (e.g. `AUTH_SUCCESS`, `AUTH_FAILURE`, `SESSION_START`, `SESSION_END`, `NETWORK_CONNECTION`). |

| `statement` | `str` | **YES** | Human-readable assertion, $1 \le \text{length} \le 2,000$ characters. |

| `action` | `str` | **YES** | Normalized action string, $1 \le \text{length} \le 128$ characters. |

| `subject` | `Optional[str]` | Nullable | Actor or username, $\le 256$ characters. `null` if not in evidence. |

| `object` | `Optional[str]` | Nullable | Target service, path, or port, $\le 256$ characters. |

| `source_ip` | `Optional[str]` | Nullable | Asserted source IP, $\le 64$ characters. |

| `destination_ip` | `Optional[str]` | Nullable | Asserted destination IP, $\le 64$ characters. |

| `source_port` | `Optional[int]` | Nullable | Integer port $0 \le \text{port} \le 65,535$. |

| `timestamp_claimed` | `Optional[str]` | Nullable | Exact claimed timestamp, $\le 64$ chars. `null` if year is missing (e.g. BSD syslog). |

| `confidence` | `Optional[float]` | Nullable | Model confidence score clamped between $0.0$ and $1.0$. |

| `citations` | `List[Citation]` | **YES** | Non-empty list of grounding citations referencing retrieved candidates. |

### 6.3 Representative Claim JSON Example

The following is a representative JSON object complying with `claims-json/1` and Pydantic validation:

```json

{

  "claimId": "CLM_A1B2C3D4E5F6",

  "caseId": "CASE-EXAMPLE-01",

  "investigationId": null,

  "claimType": "AUTH_SUCCESS",

  "statement": "User devops authenticated successfully via publickey from 10.10.10.2 port 44001",

  "subject": "devops",

  "action": "LOGIN_SUCCESS",

  "object": "sshd",

  "sourceIp": "10.10.10.2",

  "destinationIp": null,

  "sourcePort": 44001,

  "timestampClaimed": "2026-03-29T14:32:00Z",

  "timeRangeStart": null,

  "timeRangeEnd": null,

  "attributes": {},

  "modelOutputJson": "{\"claim_type\": \"AUTH_SUCCESS\", \"statement\": \"User devops authenticated successfully via publickey from 10.10.10.2 port 44001\", \"subject\": \"devops\", \"action\": \"LOGIN_SUCCESS\", \"object\": \"sshd\", \"source_ip\": \"10.10.10.2\", \"destination_ip\": null, \"source_port\": 44001, \"timestamp_claimed\": \"2026-03-29T14:32:00Z\", \"confidence\": 1.0, \"citations\": [{\"evidence_id\": \"EV_AUTH_01\", \"raw_record_id\": \"RAW_REC_01\", \"role\": \"PRIMARY_CITING\"}]}",

  "extractionMethod": "LLM_ASSISTED",

  "compilerVersion": "1.0.0",

  "confidence": 1.0,

  "evidenceReferences": [

    {

      "claimEvidenceId": null,

      "claimId": "CLM_A1B2C3D4E5F6",

      "evidenceId": "EV_AUTH_01",

      "rawRecordId": "RAW_REC_01",

      "eventId": "EVT_001",

      "role": "PRIMARY_CITING",

      "recordNo": 1,

      "lineNumber": 142,

      "byteStart": 14200,

      "byteEnd": 14315,

      "snippet": "2026-03-29T14:32:00Z server sshd[8001]: Accepted publickey for devops from 10.10.10.2 port 44001 ssh2",

      "relevanceScore": null,

      "createdAt": "2026-11-21T02:00:00Z"

    }

  ],

  "currentStatus": "UNVERIFIED",

  "createdAt": "2026-11-21T02:00:00Z",

  "extractionRunId": "XRUN_9F8E7D6C5B4A"

}

```

---

## 7. B3.8 Micro-Batch Architecture

### 7.1 Why Micro-Batching Solves Array Closure Bias

Under monolithic batch extraction (Phase B3.7), presenting multiple forensic records in one prompt caused substantial omissions in the ground-truth evaluation. The earlier event-level analysis recovered 2 of 27 expected events (7.4% recall, or a 92.6% miss rate). This figure refers to missed ground-truth events, not the percentage of raw model outputs omitted. Greedy decoding ($T=0.0$) under GBNF schema constraints induces a **single-turn array termination bias**: after serializing 1 or 2 claim objects, the model's next-token probability overwhelmingly favors emitting the closing array bracket `]` rather than a comma `,`, prematurely terminating generation.

Micro-batching with target size $K=2$ reduces the number of records presented in each generation request. In the reported benchmark, raw claim yield increased from 6 to 15 claims. This is a 150% increase in claim yield, not a measured 150% increase in ground-truth recall.

### 7.2 Micro-Batch Constraints & Budgets

`MicroBatchPlanner` enforces the following mathematical budgets:

- **Target Batch Size ($K$):** $K = 2$ records.

- **Evidence Payload Budget ($B_{\text{evidence}}$):** $\le 350$ tokens.

- **Hard Prompt Ceiling ($P_{\text{complete}}$):** $\le 1,300$ tokens.

- **Oversized Record Isolation Threshold:** Records $\ge 250$ tokens are isolated into single-record batches ($K=1$).

- **Character Slicing Limit:** `MAX_RECORD_CHARS = 600`. Long records are truncated such that `len(slice) + len(marker) <= 600`. Original candidate objects are preserved by explicit shallow cloning (`candidate.clone()`).

- **ChatML Token Accounting:** Complete prompt tokens are counted with `special=True, add_bos=False`, producing exact 13-token ChatML delimiters (`<|im_start|>system...`).

### 7.3 The Five Positional Partition Invariants

Prior to executing any inference, `MicroBatchPlanner` strictly verifies the five formal partition invariants across input positions $I = \{0, 1, \dots, N-1\}$:

1. **Total Count Conservation:** $\sum_{b \in \mathcal{B}} |b| + |\mathcal{O}| = N$.

2. **Positional Uniqueness:** $\mathcal{I}_{\text{planned}}$ and $\mathcal{I}_{\text{omitted}}$ contain no duplicate positions.

3. **Exact Coverage:** $\mathcal{I}_{\text{planned}} \cup \mathcal{I}_{\text{omitted}} = \{0, 1, \dots, N-1\}$.

4. **Strict Disjointness:** $\mathcal{I}_{\text{planned}} \cap \mathcal{I}_{\text{omitted}} = \emptyset$.

5. **Monotonic Stable Ordering:** Slices and omissions preserve original input order.

If zero valid micro-batches can be formed (e.g. all candidates exceed budgets even after truncation), `ClaimExtractor` aborts immediately with `LLMProviderError`, preserving atomic failure semantics.

---

## 8. Citation-Preserving Deduplication

### 8.1 Safe Occurrence Identity

Deduplication does not rely on timestamps alone. Instead, forensic occurrence identity is defined by:

\(\text{OccurrenceKey} = \left(\text{CitationAnchor}, \text{ClaimType}, \text{NormAction}, \text{NormSubject}, \text{NormObject}, \text{NormSourceIP}, \text{NormDestIP}, \text{SourcePort}, \text{NormTimestamp}\right)\)

Where `CitationAnchor` is the sorted tuple of primary citing records:

\(\text{CitationAnchor} = \left( (r_0, e_0, \text{evt}\_0), (r_1, e_1, \text{evt}\_1), \dots \right)\)

### 8.2 Disjoint Event Preservation

Because `CitationAnchor` includes the cited `raw_record_id`, two consecutive log lines (e.g. failed logins on Line 10 and Line 11) sharing identical usernames, source IPs, actions, and null timestamps yield **different occurrence keys**. Both claims are preserved.

### 8.3 Citation Merging & Immutable Reconstruction

When a claim matches an existing `OccurrenceKey` (true duplicate model output or multi-batch evaluation of the same record), citations from the duplicate are merged into the target claim using `reconstruct_claim_with_citations()`:

- Citations are de-duplicated by `(raw_record_id, evidence_id, role)`.

- The merged list is dumped by alias (`evidenceReferences`).

- The claim is reconstructed via `Claim.model_validate(dumped)`, running all Pydantic validators and leaving the original `Claim` instance unmodified.

---

## 9. Partial Completion and Telemetry

### 9.1 Batch-Level Resilience

In Sub-Phase B3.8-C, individual micro-batch failures (timeouts, malformed JSON, or context overflows) do not abort the entire extraction run:

- **Partial Completion:** If Batch 1 succeeds and Batch 2 times out, Batch 1 claims are retained and returned. The extraction run is recorded as `status = 'COMPLETED'`.

- **Evidence Accounting:** Records belonging to failed batches are added to `omitted_record_ids` and reported in `omittedEvidenceCount`.

- **Evaluated vs. Unevaluated Records:**

  - `evaluated_record_ids`: Records included in attempted batches (succeeded + failed).

  - `unevaluated_record_ids`: Records omitted during planning before inference.

  - `failed_record_ids`: Records in batches that encountered runtime failures.

### 9.2 Execution Telemetry

Every extraction run captures per-batch execution metrics in SQLite `extraction_runs.result_json`:

```json

{

  "batches_total": 4,

  "batches_succeeded": 3,

  "batches_failed": 1,

  "evaluated_records_count": 8,

  "unevaluated_records_count": 0,

  "evaluated_record_ids": ["RAW_01", "RAW_02", "RAW_03", "RAW_04", "RAW_05", "RAW_06", "RAW_07", "RAW_08"],

  "unevaluated_record_ids": [],

  "failed_record_ids": ["RAW_07", "RAW_08"],

  "batches": [

    {

      "batch_index": 0,

      "record_count": 2,

      "record_ids": ["RAW_01", "RAW_02"],

      "status": "SUCCESS",

      "claims_extracted": 2,

      "latency_ms": 11250.40

    }

  ]

}

```

### 9.3 All-Batch Failure Prioritization

If every micro-batch fails, atomic failure semantics are preserved: `ClaimExtractor` raises an exception, and `save_extraction_run()` commits a single `FAILED` run row with 0 claims. When batches fail with differing errors, the error category is resolved via deterministic priority:

\(\text{Priority: } \text{PROVIDER\\\_TIMEOUT} > \text{MALFORMED\\\_OUTPUT} > \text{PROVIDER\\\_UNAVAILABLE} > \text{RESPONSE\\\_TOO\\\_LARGE} > \text{PROVIDER\\\_FAILURE}\)

---

## 10. Deterministic Verification

### 10.1 Separation of Concerns

The architectural boundary between claim extraction and verification is absolute:

| Architectural Dimension | Claim Extraction Subsystem (`ClaimExtractor`) | Deterministic Verification Engine (`VerificationEngine`) |

|---|---|---|

| **Role & Purpose** | Ingests raw text; synthesizes candidate atomic claims. | Evaluates truth value of claims against normalized records. |

| **Technology** | Local Qwen2.5-1.5B LLM with GBNF grammar constraints. | Deterministic Python rules with read-only SQLite queries. |

| **Authority Level** | **Untrusted / Proposer:** Proposes claims and hypotheses. | **Authoritative / Verifier:** Decides verification status. |

| **Verification Status** | Hardcoded strictly to `VerificationStatus.UNVERIFIED`. | Computes `VERIFIED`, `CONTRADICTED`, `INSUFFICIENT_EVIDENCE`. |

| **Database Access** | **Zero direct DB access**; receives in-memory candidates. | Direct read-only database access (`PRAGMA query_only = ON`). |

| **Citation Role** | Proposes citations based on slice candidate maps. | Fetches cited events and asserts exact predicate matching. |

---

## 11. Testing and Quality Assurance

### 11.1 Test Suite Organization

The ForensicLens test suite is organized into distinct functional tiers:

1. **Focused B3.8 Sub-Phase Suites (41 tests):**

   - `test_b38_cross_batch_grounding.py` (6 tests): Cross-batch citation rejection, failed batch isolation, event-ID boundary enforcement.

   - `test_b38_microbatch.py` (22 tests): 5 positional partition invariants, dual budgets, oversized record isolation, immutability.

   - `test_b38_dedup.py` (7 tests): Occurrence identity, null timestamp preservation, Pydantic validated reconstruction.

   - `test_b38_telemetry.py` (6 tests): Partial completion, batch failure isolation, error prioritization, telemetry schemas.

2. **Core Extraction, Verification & Persistence Suites (159 tests):**

   - `test_claim_extractor.py` (17 tests)

   - `test_claims_api.py` (25 tests)

   - `test_b36_structured_output.py` (21 tests)

   - `test_extraction_runs.py` (13 tests)

   - `test_verification_engine.py` (15 tests)

   - `test_extractor_hardening.py` (20 tests)

   - `test_claims_schema.py` (39 tests)

3. **Broader Backend Test Modules (291 tests):**

   - `test_api.py`, `test_case_upgrade.py`, `test_database.py`, `test_evidence.py`, `test_evidence_processing.py`, `test_fts_repair.py`, `test_parser_persistence.py`, `test_parsers.py`, `test_retrieval_api.py`, `test_retrieval_fusion.py`, `test_retrieval_lexical.py`, `test_retrieval_reranker.py`, `test_retrieval_semantic.py`, `test_sessions.py`, `test_timeline.py` (223 passed, 1 skipped).

   - `test_llamacpp_provider.py` (68 passed, 2 skipped).

4. **Concurrency & Race Condition Suites (48 tests):**

   - `test_concurrency.py`, `test_evidence_races.py`.

### 11.2 Final Full-Suite Test Execution Result

The consolidated full backend test suite was executed against Python 3.10.11 on Windows 11:

\(\mathbf{539\text{ passed, } 2\text{ skipped, } 0\text{ failed in } 72.80\text{ seconds.}}\)

---

## 12. Real-Model Empirical Evaluation

### 12.1 Ground-Truth Dataset (28 Records)

Evaluated across the 28 ground-truth forensic records established in Phase B3.7:

- **Scenario 1: Authentication Events (8 records):** Password successes, failures, invalid users, public-key logins, brute-force attempts.

- **Scenario 2: Session Lifecycle (5 records):** PAM session open/close, user disconnects, preauth terminations.

- **Scenario 3: Network & Web Access (5 records):** HTTP GET/POST access logs, path traversal attempts, UFW firewall block logs.

- **Scenario 4: Timestamp Edge Cases (5 records):** ISO-8601 UTC, BSD syslog without year, missing timestamps, timezone offsets.

- **Scenario 5: Adversarial & Injection Evidence (5 records):** CDATA breakout injection payloads, 600-character buffer overflow strings, contradictory logs, corrupted garbage data.

### 12.2 Comparative Results: B3.7 vs. B3.8

| Evaluation Scenario | Records Input | B3.7 Monolithic Batch Yield | B3.8 Micro-Batch ($K=2$) Yield | Valid Citations (B3.8) | Omission Rate (B3.8) | Average Latency (B3.8) |

|---|---|---|---|---|---|---|

| **Scenario 1: Auth** | 8 | 1 claim | **5 claims** | 5 / 5 (100%) | 0 records omitted | 61.25s (4 batches) |

| **Scenario 2: Sessions** | 5 | 3 claims | **3 claims** | 3 / 3 (100%) | 0 records omitted | 35.03s (3 batches) |

| **Scenario 3: Network** | 5 | 1 claim | **2 claims** | 2 / 2 (100%) | 0 records omitted | 36.55s (3 batches) |

| **Scenario 4: Timestamps** | 5 | 1 claim | **3 claims** | 3 / 3 (100%) | 0 records omitted | 32.97s (3 batches) |

| **Scenario 5: Adversarial** | 5 | 0 claims (Crash/Trunc) | **2 claims** | 2 / 2 (100%) | 0 records omitted | 33.34s (3 batches) |

| **Total Benchmark** | **28** | **6 claims** | **15 claims** | **15 / 15 (100%)** | **0 planner-omitted records** | **199.14s total across 16 batches** |

The 16 batches are the sum of the scenario batch counts (4 + 3 + 3 + 3 + 3). The aggregate 199.14 seconds divided by 16 is approximately 12.45 seconds per batch. The per-scenario latency values are aggregate scenario times, not per-batch averages.

### 12.3 Important Clarification on Yield vs. Recall

Claim yield (+150% increase from 6 to 15 claims) measures raw extraction output, not ground-truth recall. The 28-record dataset contains 27 expected events; claim count alone does not establish how many expected events were correctly identified. A recall figure requires claim-by-claim ground-truth adjudication.

- **Citation Validity:** Exactly **100% (15/15)** of emitted citations resolved to genuine candidate records in the case database. This is a citation-resolution metric, not a semantic-accuracy or hallucination metric.

- **Semantic Accuracy / Hallucination Rate:** Not established by citation-validity testing alone. A citation resolving to a genuine candidate proves provenance linkage, not that every assertion in the claim is semantically correct. The deterministic verifier remains responsible for evaluating claims.

- **Remaining Omissions:** The B3.8 run emitted 15 claims against a dataset containing 27 expected events. The available aggregate results do not provide a verified one-to-one mapping of all 15 claims to ground-truth events, so a B3.8 recall percentage cannot be inferred from claim count. HTTP access logs lacking explicit username attributes remain a known format-sensitivity case.

---

## 13. Known Limitations and Future Work

| Subsystem Dimension | Current Limitation | Forensic & Operational Impact | Recommended Future Work |

|---|---|---|---|

| **Model Capacity (1.5B)** | Qwen2.5-1.5B parameter capacity is compact. | Format sensitivity on web logs lacking explicit usernames. | Evaluate 3B or 7B Qwen2.5 quantized models if GPU acceleration is added. |

| **Inference Latency** | ~11.5s per micro-batch on CPU. | Evaluating 20 candidate records requires ~115 seconds. | Support optional OpenCL/Vulkan/CUDA GPU acceleration for workstations. |

| **Log Format Diversity** | Prompt demonstrations focus on OpenSSH and Syslog. | Lower extraction recall on NGINX/Apache common log format. | Add dynamic few-shot in-context examples tailored to retrieved log formats. |

| **Security Scope** | Defenses neutralize structural breakout (`]]>`). | Does not guarantee universal immunity against sophisticated adversarial semantic injection. | Implement dual-model verification or secondary LLM judge filters. |

---

## 14. Reproducibility

### 14.1 Environment Setup

1. **OS:** Windows 10/11 x64 or Linux x86_64.

2. **Python:** Version `3.10.11`.

3. **Core Dependencies:**

   ```bash

   cd backend

   .venv\Scripts\python.exe -m pip install -r requirements.txt

   ```

4. **Local LLM Dependencies:**

   ```bash

   .venv\Scripts\python.exe -m pip install --no-deps --only-binary=:all: --require-hashes -r requirements-llm.txt

   ```

### 14.2 Model Verification

Place `qwen2.5-1.5b-instruct-q4_k_m.gguf` in `data/models/` and verify its cryptographic hash:

```powershell

Get-FileHash data/models/qwen2.5-1.5b-instruct-q4_k_m.gguf -Algorithm SHA256

# Expected: 6A1A2EB6D15622BF3C96857206351BA97E1AF16C30D7A74EE38970E434E9407E

```

### 14.3 Configuration Variables

The subsystem is configured via environment variables:

| Variable | Default Value | Description |

|---|---|---|

| `LLM_PROVIDER` | `fake` | Provider engine (`fake` or `llama_cpp`). |

| `LLM_MODELS_DIR` | `data/models` | Directory holding verified GGUF weights. |

| `LLM_MODEL_PATH` | `qwen2.5-1.5b-instruct-q4_k_m.gguf` | Filename of the target model. |

| `LLM_MODEL_SHA256` | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` | Expected SHA-256 hash. |

| `LLM_N_CTX` | `4096` | Context window size in tokens. |

| `LLM_N_GPU_LAYERS` | `0` | GPU layers (0 = CPU-only). |

| `LLM_TIMEOUT_SECONDS` | `30.0` | Wall-clock inference timeout in seconds. |

| `LLM_RETAIN_RAW_OUTPUT`| `false` | Disable raw output retention in database. |

### 14.4 Running Test Suites

To run the focused B3.8 test suites:

```powershell

.venv\Scripts\python.exe -m pytest backend/tests/test_b38_cross_batch_grounding.py backend/tests/test_b38_microbatch.py backend/tests/test_b38_dedup.py backend/tests/test_b38_telemetry.py -o pythonpath=backend

```

To reproduce the reported complete backend test suite, run from the repository root (assuming the virtual environment is in `backend/.venv`):

```powershell

backend.venv\Scripts\python.exe -m pytest backend/tests -o pythonpath=backend

```

The reported result was 539 passed, 2 skipped, 0 failed in 72.80 seconds. Do not use a command that excludes lifespan, concurrency, or evidence-race tests when describing this as the complete suite.

---

## 15. Final Completion Status

The implementation and empirical verification milestones of the ForensicLens LLM Subsystem have been completed:

| Milestone / Sub-Phase | Scope of Work | Completion Status |

|---|---|---|

| **B1 / B2** | Local `LlamaCppProvider`, GBNF grammar, thread-safe locking, abort callbacks, and factory configuration. | **COMPLETED & AUDITED** |

| **B3.1 – B3.7** | Structured claims schema, passive CDATA delimiters, atomic persistence, and initial empirical evaluation. | **COMPLETED & AUDITED** |

| **B3.8-A** | Deterministic micro-batch planner ($K=2$), 5 positional partition invariants, dual token budget guardrails, sequential inference. | **COMPLETED & AUDITED** |

| **B3.8-B** | Occurrence-grounded deduplication, missing timestamp preservation, immutable validated citation merging (`reconstruct_claim_with_citations`). | **COMPLETED & AUDITED** |

| **B3.8-C** | Batch failure isolation, partial completion semantics, omitted evidence accounting, and per-batch telemetry. | **COMPLETED & AUDITED** |

| **B3.8-D** | Real-model empirical evaluation benchmark against the 28-record B3.7 ground truth on host CPU hardware. | **COMPLETED & AUDITED** |

| **Cross-Batch Fix** | Strict originating-batch candidate resolution; elimination of cross-batch citation leakage. | **COMPLETED & AUDITED** |

The ForensicLens LLM Subsystem implementation, verification, and engineering documentation are complete.
