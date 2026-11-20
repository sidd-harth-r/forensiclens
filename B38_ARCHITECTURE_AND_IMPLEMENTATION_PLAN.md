# ForensicLens — B3.8 Architecture Investigation and Implementation Plan

**Document Version:** 2.3.1 (Positional Partition Formalization, Atomic Failure & Runtime Token Accounting)
**Date:** 2026-11-20
**Status:** ARCHITECTURE SPECIFICATION — REVISED FOR INDEPENDENT AUDIT
**Target Subsystem:** Evidence-Grounded Atomic Claim Extraction (`ClaimExtractor`, `EvidenceContextBuilder`, `LlamaCppProvider`, `save_extraction_run`)
**Model Target:** Local `Qwen2.5-1.5B-Instruct Q4_K_M` (GGUF, CPU-first, `n_gpu_layers=0`)
**Safety Status:** STRICT INVESTIGATION & DESIGN ONLY — ZERO PRODUCTION CODE, TEST, DATABASE, OR GIT MUTATIONS APPLIED

---

## 1. Executive Summary

This document establishes the revised architectural specification for **Phase B3.8** of ForensicLens (**Version 2.3.1**).

In Phase B3.7, empirical evaluation of the local claim extraction subsystem revealed two critical operational bottlenecks:
1. **Severe Multi-Record Batch Omission (92.6% omission in 5–8 record contexts):** Under schema-constrained greedy decoding (`temperature=0.0`), the local `Qwen2.5-1.5B-Instruct` model exhibits single-turn array termination bias: after generating 1 or 2 claims, it prematurely emits the array closure `]` rather than continuing extraction, omitting up to 7 out of 8 valid forensic events.
2. **Aggressive Deduplication Collisions with Citation Loss:** The existing deduplication signature tuple `(claim_type, subject, action, obj, source_ip, timestamp_claimed)` collapses distinct forensic events when `timestamp_claimed` is `null` (standard for syslog without year) and permanently discards the evidence citations of subsequent occurrences.

To resolve these defects while preserving all core architectural, security, and performance invariants, **Phase B3.8 is strictly decoupled into distinct sub-phases**:
- **B3.8-A (Micro-Batch Orchestration — Sole Immediate Target):** Deterministic partition planning ($K=2$, $B_{\text{evidence}} \le 350$, $P_{\text{complete}} \le 1,300$), sequential provider execution, validated claim accumulation, strict positional partition conservation, and atomic failure semantics.
- **B3.8-B (Occurrence-Grounded Deduplication — HELD / BLOCKED):** An occurrence identity model grounded exclusively in trusted database provenance fields that preserves distinct forensic events while merging citations for true duplicates via validated reconstruction (`Claim.model_validate`). *(Blocked until data model occurrence anchors are independently audited).*
- **B3.8-C (Failure Isolation & Batch Telemetry — UNAUTHORIZED / FUTURE):** Per-batch exception handling, partial completion semantics (`omittedEvidenceCount`), batch execution telemetry, and all-batches-failed prioritization.
- **B3.8-D (Real-Model Acceptance Benchmarks — UNAUTHORIZED / FUTURE):** Live evaluation against the local `Qwen2.5-1.5B` model on host CPU hardware.

### Key Formalizations in Version 2.3.1:
1. **Exact Positional Partition Invariant:** Input records $R = [r_0, \dots, r_{N-1}]$ are uniquely indexed by original 0-based position $p \in \{0, \dots, N-1\}$. The partition engine formally asserts 5 invariants: Total Count Conservation, Positional Uniqueness, Exact Coverage, Strict Disjointness, and Stable Monotonic Ordering. Adversarial test cases guarantee robustness against duplicate IDs, missing positions, and interleaved budget omissions.
2. **Atomic Failure Semantics in B3.8-A (Zero Partial Completion):** If any candidate cannot be placed into a valid batch due to a record limit or token budget overflow (post-truncation tokens $> 350$ or complete prompt $> 1,300$), B3.8-A preserves all-or-nothing atomic failure semantics: it raises an explicit error and records a `FAILED` extraction run in SQLite with 0 claims. No candidate is silently discarded, and no B3.8-C partial-completion semantics are introduced.
3. **Runtime Token Accounting Equivalence in `llama-cpp-python` 0.3.19:** Verified that `llama_cpp.Llama.create_chat_completion()` uses `chat_template.default` with a `Jinja2ChatFormatter` wrapping Qwen2.5's embedded GGUF ChatML template. Tokenization requires `special=True, add_bos=False` to match the native runtime's 13 ChatML delimiter tokens. The nested geometric overlap between the evidence block ($B_{\text{evidence}} \le 350$) and the complete prompt ($P_{\text{complete}} \le 1,300$) is formally specified.
4. **Zero Database Migrations:** Schema version remains `SCHEMA_VERSION = 6`. Live databases (`CASE-3E876C3B`) remain completely untouched.

---

## 2. Current Architecture and Source Inspection

A rigorous audit of the active source files was conducted across the backend codebase:

| Component | File Path & Line References | Current Implementation & Behavior |
|---|---|---|
| **Claims API Route** | [backend/app/api/claims.py:115-275](file:///d:/5th%20sem/forensiclens/backend/app/api/claims.py#L115-L275)<br/>`extract_case_claims()` | Validates request parameters, calls `orchestrator.search()`, delegates to `extractor.extract_with_provenance()`, and coordinates atomic persistence via `save_extraction_run()`. Catches provider errors and records `FAILED` extraction runs. |
| **Claim Extractor** | [backend/app/verification/extractor.py:590-760](file:///d:/5th%20sem/forensiclens/backend/app/verification/extractor.py#L590-L760)<br/>`ClaimExtractor`, `extract_with_provenance()` | Manages extraction lifecycle. Currently constructs one monolithic `EvidenceContext`, executes one provider `generate()` call, parses output, validates claims, applies naive deduplication, and constructs `ExtractionOutcome`. |
| **Evidence Context Builder** | [backend/app/verification/extractor.py:223-420](file:///d:/5th%20sem/forensiclens/backend/app/verification/extractor.py#L223-L420)<br/>`EvidenceContextBuilder` | Formats candidate records into delimited XML (`<investigator_query>`, `<evidence_records>`, `<evidence_record>`). Enforces character bounds (`max_record_chars=1,000`, `max_context_chars=12,000`) and XML/CDATA escaping (`]]>` &rarr; `]] >`). |
| **Validation & Deduplication** | [backend/app/verification/extractor.py:815-1035](file:///d:/5th%20sem/forensiclens/backend/app/verification/extractor.py#L815-L1035)<br/>`_validate_and_build_claims()` | Enforces schema property types, resolves citations against candidate maps, computes signature `(claim_type, subject, action, obj, source_ip, timestamp_claimed)`, drops duplicates without merging citations, and instantiates `Claim` objects. |
| **LLM Provider** | [backend/app/llm/llamacpp_provider.py:310-650](file:///d:/5th%20sem/forensiclens/backend/app/llm/llamacpp_provider.py#L310-L650)<br/>`LlamaCppProvider` | Thread-safe singleton holding `llama_cpp.Llama`. Compiles GBNF grammar from `build_claims_json_schema()`, serializes inference via `threading.Lock()`, arms native abort callbacks, and resets KV-cache on abort. |
| **Domain Models & Schemas** | [backend/app/verification/schemas.py:28-270](file:///d:/5th%20sem/forensiclens/backend/app/verification/schemas.py#L28-L270)<br/>`Claim`, `EvidenceReference`, `ExtractionRun` | Pydantic V2 models (`ConfigDict(populate_by_name=True)`). `Claim` contains `evidence_references: List[EvidenceReference] = Field(default_factory=list, alias="evidenceReferences")`. `ClaimExtractionResponse` already contains `omitted_evidence_count` (`alias="omittedEvidenceCount"`) and `warnings`. |
| **Persistence Layer** | [backend/app/verification/persistence.py:254-450](file:///d:/5th%20sem/forensiclens/backend/app/verification/persistence.py#L254-L450)<br/>`save_extraction_run()`, `_insert_claims()` | Persists run and claims in **one atomic SQLite transaction**. Enforces that `FAILED` runs carry no claims. Inserts each citation as a row in `claim_evidence`. |
| **Database Migration 005** | [backend/migrations/005_extraction_runs.sql:24-88](file:///d:/5th%20sem/forensiclens/backend/migrations/005_extraction_runs.sql#L24-L88) | Defines `extraction_runs` table with constraints `CHECK (status IN ('COMPLETED', 'FAILED'))` and `CHECK (status = 'FAILED' OR error_category IS NULL)`, plus append-only triggers. |
| **Deterministic Verification** | [backend/app/verification/engine.py:73-138](file:///d:/5th%20sem/forensiclens/backend/app/verification/engine.py#L73-L138)<br/>`VerificationEngine` | Executes verification rules over read-only connections (`PRAGMA query_only = ON`). Resolves citations via `_fetch_cited_events()` and `_fetch_cited_raw_records()`. |

---

## 3. Existing Extraction Flow

The diagram below traces the current monolithic extraction pipeline from API invocation to SQLite storage:

```mermaid
sequenceDiagram
    autonumber
    actor Client as Forensic Investigator
    participant API as Claims API (/extract)
    participant Ret as Retrieval Orchestrator
    participant Ext as ClaimExtractor
    participant Ctx as EvidenceContextBuilder
    participant LLM as LlamaCppProvider
    participant DB as SQLite Case DB

    Client->>API: POST /api/cases/{case_id}/claims/extract (query, topK=20)
    API->>Ret: search(query, topK=20, mode=HYBRID)
    Ret-->>API: 20 candidate records
    API->>Ext: extract_with_provenance(records, query, cfg)
    Ext->>Ctx: build_context(records, query)
    Note over Ctx: Monolithic context: up to 20 records (up to 12,000 chars)
    Ctx-->>Ext: EvidenceContext (monolithic XML string)
    Ext->>LLM: generate(system_instruction, monolithic_xml)
    Note over LLM: Greedy GBNF decoding.<br/>Model extracts 1-2 claims, then prematurely emits ']'
    LLM-->>Ext: raw_output JSON
    Ext->>Ext: _parse_model_output()
    Ext->>Ext: _validate_and_build_claims()
    Note over Ext: Deduplication signature drops repeated null-timestamp events<br/>Subsequent citations are lost
    Ext-->>API: ExtractionOutcome (Response + ExtractionRun)
    API->>DB: save_extraction_run(run, claims)
    Note over DB: Atomic single-transaction insert:<br/>1 extraction_runs row<br/>N claims rows<br/>M claim_evidence rows
    DB-->>API: Transaction committed
    API-->>Client: 200 OK (ClaimExtractionResponse)
```

---

## 4. Micro-Batch Strategy Comparison

To eliminate monolithic batch omission, three partitioning architectures were analyzed:

| Dimension | Option 1: Fixed-Size Micro-Batches ($K=2$) | Option 2: Token-Budget Micro-Batches | Option 3: Sliding-Window Extraction |
|---|---|---|---|
| **Mechanism** | Partition $N$ records into fixed slices of at most $K=2$ records. | Accumulate records until estimated prompt tokens reach budget $B$ (e.g. 350 evidence tokens). | Overlapping slices of size $K$ with stride $S$ (e.g. size 3, stride 2). |
| **Context Boundary Handling** | Events spanning batch boundaries may be split across calls. | Events spanning batch boundaries may be split across calls. | Shared overlap record preserves cross-record context. |
| **Inference Overhead** | **0% redundant inference** (each record evaluated exactly once). | **0% redundant inference** (each record evaluated exactly once). | **33% to 50% redundant inference** (overlap records evaluated twice). |
| **Deduplication Burden** | Minimal (only handles natural log repetitions). | Minimal (only handles natural log repetitions). | **Severe** (guaranteed to generate duplicate claims from overlapping records). |
| **CPU Latency Impact** | Predictable: $N/2 \times 11.5\text{s}$. | Predictable: adapts to record length. | **Unfavorable:** adds 30%–50% total inference time on CPU. |
| **Relevance to Target Formats** | **Optimal:** 95%+ of OpenSSH and Syslog events are single-line atomic events. | **Optimal:** accommodates variable-length log formats. | **Unnecessary:** atomic log lines rarely depend on multi-line spans. |

### Architectural Decision:
- **Option 3 (Sliding Window) is REJECTED:** OpenSSH auth logs, web access logs, and firewall events are overwhelmingly single-line atomic records. Imposing a 50% CPU inference penalty (~75s vs ~50s) to support cross-line overlap is forensically unjustified and forces deduplication to resolve artificial duplicates.
- **RECOMMENDED POLICY: $K=2$ Target Policy with Dual Token Ceiling Guardrails:**
  - Standard batch size: **$K = 2$ records**.
  - A batch contains **$K = 1$ record** if:
    a) An odd number of records remain (the trailing slice has 1 record).
    b) An oversized record ($\ge 250$ tokens) is isolated into its own single-record batch.
    c) Adding the second record would exceed the evidence payload budget ($B_{\text{evidence}} \le 350$) or the complete prompt ceiling ($P_{\text{complete}} \le 1,300$).
  - Policy $K=3$ is rejected to eliminate policy ambiguity and ensure strict latency predictability.

---

## 5. Token Accounting, Runtime Equivalence & Context Ceilings

### 5.1 Independent Token Accounting Functions & Concentric Overlap

Token accounting strictly defines and evaluates two independent metrics:

1. **`count_evidence_tokens(batch_records)`:**
   Measures the token length of the formatted `<evidence_records>` block (including child `<evidence_record>` elements, CDATA blocks, and record attributes).
   $$\text{Constraint: } \text{count\_evidence\_tokens}(\text{batch}) \le \mathbf{350\text{ tokens}}.$$
2. **`count_complete_prompt_tokens(system_instruction, user_prompt)`:**
   Measures the exact formatted prompt passed to `llama_cpp.create_chat_completion()`, including system instructions, query text, XML wrappers, line separators, and ChatML delimiters (`<|im_start|>system...`).
   $$\text{Constraint: } \text{count\_complete\_prompt\_tokens}(\text{sys}, \text{user}) \le \mathbf{1,300\text{ tokens}}.$$

#### Concentric Geometric Overlap
The formatted evidence block is not a disjoint entity; it is **strictly nested within** the complete prompt:
$$\text{Complete Prompt} = \text{ChatML Delimiters} + \text{System Instruction} + \text{Query XML Block} + \text{Evidence Records Block}$$
$$\text{Tokens}(P_{\text{complete}}) = T_{\text{ChatML}} + T_{\text{system}} + T_{\text{query\_block}} + T_{\text{evidence\_wrapper}} + \mathbf{B_{\text{evidence}}}$$

Because $B_{\text{evidence}}$ is a strict subset of $P_{\text{complete}}$, the dual budget guarantees two independent forensic safeguards:
- $B_{\text{evidence}} \le 350$ restricts local evidence chunk density, preventing small-model attention dilution across dense logs.
- $P_{\text{complete}} \le 1,300$ bounds the total input context, guaranteeing a generous safety margin to the model's generation window.
- The two metrics are **never conflated**: complete-prompt counts are never evaluated against the 350-token evidence budget.

### 5.2 Runtime ChatML Equivalence & Special Token Tokenization in `llama-cpp-python` 0.3.19

An empirical investigation of the installed `llama-cpp-python` 0.3.19 runtime with `qwen2.5-1.5b-instruct-q4_k_m.gguf` established the following operational facts:

1. **Chat Handler Resolution:**
   - In `llama_cpp.Llama`, the model metadata contains `tokenizer.chat_template`.
   - The runtime detects this as `chat_format: "chat_template.default"`.
   - The resolved handler is `chat_formatter_to_chat_completion_handler(Jinja2ChatFormatter)`.
2. **String Formatting Equivalence:**
   The Jinja2 template embedded in the GGUF model formats `[{"role": "system", "content": sys}, {"role": "user", "content": user}]` with `add_generation_prompt=True` into:
   ```text
   <|im_start|>system\n{sys}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n
   ```
   This matches **character-for-character** the manual string representation constructed by `MicroBatchPlanner`.
3. **Special-Token Tokenization (`special=True`):**
   - In `llama_chat_format.py` (line 48), `create_chat_completion()` tokenizes the prompt using:
     ```python
     prompt = llama.tokenize(
         result.prompt.encode("utf-8"),
         add_bos=not result.added_special,
         special=True,
     )
     ```
   - For Qwen2.5, `result.added_special` is `True`, so `add_bos=False`.
   - **Crucial Distinction:**
     - With `special=True, add_bos=False`: The ChatML markers `<|im_start|>` (ID 151644) and `<|im_end|>` (ID 151645) are tokenized as atomic single tokens. The total delimiter overhead is exactly **13 tokens** (tested and verified on host).
     - With `special=False`: The delimiters are parsed as regular text, splitting into characters and subwords (`<`, `|`, `im`, `_`, `start`, `|`, `>`), artificially inflating delimiter tokens to **38 tokens** (+25 false tokens).
4. **Provider Token Counting Analysis & Safe Strategy:**
   - In `backend/app/llm/llamacpp_provider.py:456`, `_count_tokens(text)` calls `tokenize(text.encode("utf-8"), add_bos=False)` (which defaults to `special=False`).
   - For raw evidence records (which are sanitized against control tokens), `special=False` produces 100% accurate token counts.
   - For complete prompts containing ChatML tags, tokenizing without `special=True` overestimates the prompt size by ~25 tokens.
   - **Safe Implementation Strategy for B3.8-A:**
     - The planner tokenizes the complete prompt using `special=True, add_bos=False` when calling the model tokenizer, ensuring 100% numerical parity with `create_chat_completion()`.
     - In mock/test environments (`FakeLLMProvider`), the heuristic fallback $\text{len}(\text{raw\_text.encode('utf-8')}) + 50$ is used and documented as an upper-bound testing estimate.

### 5.3 Base-Prompt Arithmetic Grounded in Empirical Measurements

Exact BPE tokenization measurements on the host Intel i7-13620H system using `qwen2.5-1.5b-instruct-q4_k_m.gguf` establish the components of the base prompt:

| Component | Format / Content | Measured BPE Tokens |
|---|---|---|
| `SYSTEM_EXTRACTION_INSTRUCTION` | Plain text with Rule 9 schema examples | **865 tokens** |
| ChatML Template Delimiters | `<|im_start|>system\n...<|im_end|>\n<|im_start|>user\n...<|im_end|>\n<|im_start|>assistant\n` (`special=True`) | **+13 tokens** |
| XML Structural Wrappers | `<evidence_records>\n</evidence_records>` (10 tok) + `<investigator_query>` tags (8 tok) | **+18 tokens** |
| **Fixed Structural Base (Zero Query Text, Zero Evidence)** | **Pre-Query Base Overhead** | **896 tokens** |

#### Query Sizing Arithmetic
In `ClaimExtractionRequest`, the query is bounded by `min_length=1, max_length=1000`.
- **Minimal Query (e.g. `"auth"`):** Adds 1 token &rarr; Base prompt = $896 + 1 = \mathbf{897\text{ tokens}}$.
- **Typical Forensic Query (e.g. 70 characters, 15 words):** Adds 32 tokens &rarr; Base prompt = $896 + 32 = \mathbf{928\text{ tokens}}$.
- **Maximum Allowable Query (1,000 characters):** Contributes at most **170 tokens** &rarr; Base prompt = $896 + 170 = \mathbf{1,066\text{ tokens}}$.

#### Dynamic Evidence Budget for Long Queries
To strictly preserve the **1,300-token complete prompt ceiling**:
- For queries where $P_{\text{base}} \le 950$ tokens (typical queries up to ~150 chars), the full evidence budget is available:
  $$B_{\text{evidence}} = 350\text{ tokens} \implies P_{\text{complete}} \le 950 + 350 = 1,300\text{ tokens}.$$
- For unusually long queries ($> 150$ characters, up to 1,000 characters), the available evidence budget dynamically adjusts:
  $$B_{\text{evidence\_effective}} = \min(350, 1,300 - P_{\text{base}}).$$
- If an oversized query causes $1,300 - P_{\text{base}} < 94$ tokens (the size of a single typical syslog record), the request is rejected at the API validation layer with a 400 Bad Request error.

#### Safety Margin to Output Window
- Model Context Window ($n_{\text{ctx}}$): **4,096 tokens**.
- Output Generation Window ($n_{\text{output}}$): **2,048 tokens**.
- Generation Start Point: $4,096 - 2,048 = \mathbf{2,048\text{ tokens}}$.
- **Guaranteed Safety Margin:**
  $$\text{Margin} = 2,048 - 1,300 = \mathbf{748\text{ unallocated tokens}}.$$
This 748-token buffer prevents any risk of context overflow or output token starvation.

---

## 6. Micro-Batch Orchestration Architecture (B3.8-A Scope)

### 6.1 Architectural Scope & Invariants of B3.8-A

To maintain strict modular isolation, **Sub-Phase B3.8-A is narrowly scoped**:
- Implement `MicroBatchPlanner` with exact positional partition conservation.
- Dual token-budget enforcement ($B_{\text{evidence}} \le 350$, $P_{\text{complete}} \le 1,300$).
- Sequential batch execution using the existing `LlamaCppProvider` lock.
- Aggregation of extracted claims using existing `_validate_and_build_claims`.
- **Zero partial-completion semantics:** No partial runs (`COMPLETED` with missing evidence) exist in B3.8-A.

```mermaid
flowchart TD
    Start([Retrieved Candidate Records: N]) --> Planner[MicroBatchPlanner: Partition into M Batches]
    Planner --> CheckInvar{Assert 5 Positional Invariants}
    CheckInvar -- Pass --> CheckUnplaceable{Any Unplaceable Records?}
    CheckUnplaceable -- Yes --> FailRun[Raise LLMProviderError: Fail Run Atomically]
    CheckUnplaceable -- No --> InitLoop[Initialize: batch_idx = 0, raw_claims = []]

    InitLoop --> CheckBatch{More Batches?}
    CheckBatch -- Yes --> BuildSliceCtx[EvidenceContextBuilder: Build Slice Context]
    BuildSliceCtx --> CallProvider[LlamaCppProvider: generate for Batch m]
    CallProvider --> CatchErr{Provider Error?}
    CatchErr -- Yes --> FailRun
    CatchErr -- No --> ParseJSON[Parse Model JSON & Validate Schema]
    ParseJSON --> ValClaims[Validate Claims against Batch Candidate Map]
    ValClaims --> AccClaims[raw_claims.extend batch_claims]
    AccClaims --> Incr[batch_idx++]
    Incr --> CheckBatch

    CheckBatch -- No --> BuildOutcome[Build ExtractionOutcome with Aggregated Claims]
    BuildOutcome --> SaveDB[save_extraction_run: Single Atomic Commit]
    SaveDB --> End([Return 200 OK ClaimExtractionResponse])
    FailRun --> SaveDBFail[save_extraction_run: Commit FAILED Run with 0 Claims]
    SaveDBFail --> EndErr([Raise Exception / 500 Error])
```

### 6.2 Omitted-Record Behavior & Atomic Failure Semantics in B3.8-A

A fundamental design requirement of ForensicLens is that forensic evidence must never be silently discarded.

#### In B3.8-A, Atomic Failure Semantics are Strictly Preserved:
1. **Zero Silent Discard:** Every candidate record from index $0$ to $N-1$ is explicitly accounted for in the positional partition.
2. **Token Budget Inability to Place:**
   If any candidate record cannot be placed into a valid micro-batch because:
   - Its single-record evidence token count exceeds $B_{\text{evidence}} = 350$ tokens even after truncation, OR
   - Its single-record complete prompt exceeds the ceiling $P_{\text{complete}} = 1,300$ tokens,
   **the extraction run fails atomically**.
   `MicroBatchPlanner` detects the unplaceable candidate and raises `LLMProviderError(f"Candidate at position {pos} ({cand.raw_record_id}) cannot fit within the 350-token evidence budget after truncation.")`.
   `ClaimExtractor` catches this error, triggers `fail(exc, ERROR_RESPONSE_TOO_LARGE)`, and persists a `FAILED` run in SQLite with:
   - `status = 'FAILED'`
   - `error_category = 'RESPONSE_TOO_LARGE'`
   - `claims = 0` (zero claims committed)
   - Detailed warning identifying the offending candidate ID, position, and token count.
3. **Record Count Overflow:**
   If the number of input candidates exceeds `config.max_records` ($N > \text{max\_records}$):
   In B3.8-A, candidates beyond the limit are **not** silently truncated to return a partial `COMPLETED` run. An explicit `LLMProviderError` is raised, failing the run atomically with `error_category = 'PROVIDER_FAILURE'`.
4. **Contrast with B3.8-C:**
   Partial-completion semantics (`omittedEvidenceCount > 0` on a `COMPLETED` run, continuing past failed batches) are strictly part of **B3.8-C** and are **prohibited in B3.8-A**. In B3.8-A, either 100% of candidate records are safely planned and evaluated, or the run fails atomically.

### 6.3 Oversized-Record Sizing & Truncation Invariants

1. **Character Bound:** `MAX_RECORD_CHARS = 600`. At 2.2 chars/token, 600 characters yields ~275 tokens, fitting safely within $B_{\text{evidence}} \le 350$.
2. **Safe Truncation Marker:** Slicing accounts for the marker length so the total character count never exceeds `MAX_RECORD_CHARS`:
   ```python
   marker = f"\n[TRUNCATED: {len(raw_text)} chars]"
   slice_len = max(0, MAX_RECORD_CHARS - len(marker))
   candidate.text = raw_text[:slice_len] + marker
   ```
3. **Overflow Guard:** If a record still exceeds 350 tokens after truncation, it is flagged as unplaceable, triggering immediate atomic failure in B3.8-A. It is **never sent to the LLM**.

### 6.4 Deterministic Batch Planner with Exact Positional Partition Conservation

Every candidate is tagged with its original 0-indexed position: $(p, \text{item})$ where $p \in \{0, \dots, N-1\}$.

```python
@dataclass
class BatchPlan:
    batches: List[List[CandidateEvidence]]
    omitted_records: List[Tuple[int, CandidateEvidence]]  # (original_pos, candidate)
    truncated_record_ids: List[str]

class MicroBatchPlanner:
    """
    Deterministic evidence partitioning engine.
    Guarantees formal candidate identity conservation across micro-batches.
    """
    TARGET_RECORDS_PER_BATCH: int = 2
    MAX_EVIDENCE_TOKENS: int = 350
    OVERSIZED_RECORD_TOKENS: int = 250
    MAX_RECORD_CHARS: int = 600
    HARD_PROMPT_CEILING: int = 1300

    @classmethod
    def plan_batches(
        cls,
        records: List[Any],
        case_id: str,
        system_instruction: str,
        query: str,
        max_records_limit: int,
        count_tokens_fn: Callable[[str], int],
        count_prompt_tokens_fn: Callable[[str, str], int],
    ) -> BatchPlan:
        total_input_count = len(records)
        tagged_records: List[Tuple[int, CandidateEvidence]] = []
        for idx, raw_item in enumerate(records):
            cand = EvidenceContextBuilder.normalize_record(raw_item, default_case_id=case_id)
            tagged_records.append((idx, cand))

        batches: List[List[Tuple[int, CandidateEvidence]]] = []
        omitted_records: List[Tuple[int, CandidateEvidence]] = []
        truncated_ids: List[str] = []
        current_batch: List[Tuple[int, CandidateEvidence]] = []

        # Enforce max records capacity
        if total_input_count > max_records_limit:
            # In B3.8-A, exceeding capacity raises an unplaceable condition
            candidate_pool = tagged_records[:max_records_limit]
            omitted_records.extend(tagged_records[max_records_limit:])
        else:
            candidate_pool = tagged_records

        def get_batch_tokens(items: List[Tuple[int, CandidateEvidence]]) -> Tuple[int, int]:
            cands = [c for _, c in items]
            ctx = EvidenceContextBuilder.build_slice_context(case_id, query, cands)
            ev_tokens = count_tokens_fn(ctx.evidence_records_xml)
            prompt_tokens = count_prompt_tokens_fn(system_instruction, ctx.context_text)
            return ev_tokens, prompt_tokens

        for pos, candidate in candidate_pool:
            raw_text = candidate.text
            if len(raw_text) > cls.MAX_RECORD_CHARS:
                marker = f"\n[TRUNCATED: {len(raw_text)} chars]"
                slice_len = max(0, cls.MAX_RECORD_CHARS - len(marker))
                candidate.text = raw_text[:slice_len] + marker
                truncated_ids.append(candidate.raw_record_id)

            single_ev_tokens, single_prompt_tokens = get_batch_tokens([(pos, candidate)])

            # Guard: If record exceeds either budget after truncation, it is unplaceable
            if (single_ev_tokens > cls.MAX_EVIDENCE_TOKENS or
                single_prompt_tokens > cls.HARD_PROMPT_CEILING):
                omitted_records.append((pos, candidate))
                continue

            # Oversized record rule: isolate in its own 1-record batch
            if single_ev_tokens >= cls.OVERSIZED_RECORD_TOKENS:
                if current_batch:
                    batches.append(current_batch)
                    current_batch = []
                batches.append([(pos, candidate)])
                continue

            # Test adding candidate to current batch
            test_batch = current_batch + [(pos, candidate)]
            test_ev_tokens, test_prompt_tokens = get_batch_tokens(test_batch)
            would_exceed_count = len(test_batch) > cls.TARGET_RECORDS_PER_BATCH
            would_exceed_ev = test_ev_tokens > cls.MAX_EVIDENCE_TOKENS
            would_exceed_prompt = test_prompt_tokens > cls.HARD_PROMPT_CEILING

            if current_batch and (would_exceed_count or would_exceed_ev or would_exceed_prompt):
                batches.append(current_batch)
                current_batch = [(pos, candidate)]
            else:
                current_batch.append((pos, candidate))

        if current_batch:
            batches.append(current_batch)

        # --- Section 6.5: Formal Positional Partition Invariant Assertions ---
        cls._assert_positional_partition_invariants(
            total_input_count=total_input_count,
            batches=batches,
            omitted=omitted_records,
        )

        return BatchPlan(
            batches=[[c for _, c in b] for b in batches],
            omitted_records=omitted_records,
            truncated_record_ids=truncated_ids,
        )
```

### 6.5 Mathematical Invariants & Formal Assertions

Let $R = [r_0, r_1, \dots, r_{N-1}]$ be the input sequence with indices $I = \{0, 1, \dots, N-1\}$.
Let $P = [p_0, p_1, \dots, p_{|P|-1}]$ be the sequence of positions assigned to planned batches.
Let $O = [o_0, o_1, \dots, o_{|O|-1}]$ be the sequence of positions assigned to omitted records.

The planner strictly asserts the following **5 Formal Invariants**:

```python
@classmethod
def _assert_positional_partition_invariants(
    cls,
    total_input_count: int,
    batches: List[List[Tuple[int, CandidateEvidence]]],
    omitted: List[Tuple[int, CandidateEvidence]],
) -> None:
    planned_positions: List[int] = [pos for b in batches for pos, _ in b]
    omitted_positions: List[int] = [pos for pos, _ in omitted]

    # Invariant 1: Total Count Conservation
    assert len(planned_positions) + len(omitted_positions) == total_input_count, (
        f"Partition count violation: {len(planned_positions)} planned + "
        f"{len(omitted_positions)} omitted != {total_input_count} total"
    )

    # Invariant 2: Positional Uniqueness (No duplicate positions in either set)
    assert len(planned_positions) == len(set(planned_positions)), (
        "Duplicate positions detected in planned batches"
    )
    assert len(omitted_positions) == len(set(omitted_positions)), (
        "Duplicate positions detected in omitted records"
    )

    # Invariant 3: Exact Coverage (Every original index occurs exactly once)
    all_positions = set(planned_positions) | set(omitted_positions)
    expected_positions = set(range(total_input_count))
    assert all_positions == expected_positions, (
        f"Position coverage violation: missing {expected_positions - all_positions}, "
        f"unexpected {all_positions - expected_positions}"
    )

    # Invariant 4: Strict Disjointness (No position is both planned and omitted)
    assert set(planned_positions).isdisjoint(set(omitted_positions)), (
        f"Disjointness violation: overlapping positions {set(planned_positions) & set(omitted_positions)}"
    )

    # Invariant 5: Stable Monotonic Ordering
    assert planned_positions == sorted(planned_positions), (
        "Planned candidate relative ordering was altered"
    )
    assert omitted_positions == sorted(omitted_positions), (
        "Omitted candidate relative ordering was altered"
    )
```

---

## 7. Deduplication Occurrence Identity & Safe Reconstruction (B3.8-B Scope — HELD)

> [!WARNING]
> **Stage B3.8-B Hold Condition:** Phase B3.8-B implementation is **BLOCKED** until independent source inspection confirms whether the existing database and parser models can support occurrence-level anchoring without inventing new schema fields.

### 7.1 Audit of Existing Provenance Fields

An audit of `CandidateEvidence`, `EvidenceReference`, and `backend/app/parsers/openssh.py` reveals:

| Provenance Field | Actual Source | Authority Level | Granularity Scope | Can Distinguish Repeated Occurrences in 1 Compound Record? |
|---|---|---|---|---|
| `evidence_id` | `evidence.evidence_id` | **Trusted (Database)** | File / Artifact level | **NO** (shares entire file). |
| `raw_record_id` | `raw_records.raw_record_id` | **Trusted (Database)** | Single raw log line | **NO** (shares entire line). |
| `event_id` | `events.event_id` | **Trusted (Database)** | 1 normalized event per line | **NO** (OpenSSH parser creates at most 1 event per line). |
| `byte_start`, `byte_end` | `raw_records` table | **Trusted (Database)** | Full line byte offset | **NO** (covers entire line from start to newline). |
| `record_no` / `line_number` | `raw_records` table | **Trusted (Database)** | Line number | **NO** (shares line number). |
| `occurrence_index` | *Non-existent* | **UNTRUSTED (None)** | Does not exist in DB or schemas | **N/A** (cannot be introduced without schema migration). |

### 7.2 Findings from Provenance Audit
1. **No Sub-Line Occurrence Anchor Exists in Existing Data:** Because `openssh.py` operates strictly line-by-line, `event_id` and byte offsets identify the **entire log line**, not sub-spans within a line.
2. **Never Merge Solely on Raw Record:** Two claims citing the same `raw_record_id` and sharing attributes cannot be assumed to be the same event.
3. **Scenario F Clarification:** Sharing a primary citation (`RAW_21`) is **not, by itself, proof of occurrence identity**. If one claim asserts `AUTH_SUCCESS` and another asserts `SESSION_START`, they represent distinct atomic events and must never be merged.
4. **Golden Invariant:** **If occurrence identity cannot be established with absolute certainty from trusted database provenance, PRESERVE BOTH CLAIMS.**

### 7.3 Validated Immutable Pydantic Reconstruction

When true duplicate claims are identified (same raw record, identical assertion, identical normalized statement), citations are merged immutably via `Claim.model_validate`:

```python
def reconstruct_claim_with_citations(
    target: Claim, new_citations: List[EvidenceReference]
) -> Claim:
    """
    Safely reconstructs a Claim with merged citations using full Pydantic validation.
    Guarantees target is not mutated in-place and all domain validators execute.
    """
    existing_keys = {
        (ref.raw_record_id, ref.evidence_id, ref.role)
        for ref in target.evidence_references
    }
    merged_refs = [ref.model_dump(by_alias=True) for ref in target.evidence_references]

    for ref in new_citations:
        key = (ref.raw_record_id, ref.evidence_id, ref.role)
        if key not in existing_keys:
            merged_refs.append(ref.model_dump(by_alias=True))
            existing_keys.add(key)

    dumped = target.model_dump(by_alias=True)
    # Uses exact verified alias: 'evidenceReferences'
    dumped["evidenceReferences"] = merged_refs

    return Claim.model_validate(dumped)
```

---

## 8. Database Impact Assessment

### 8.1 Schema Modification Evaluation: NONE (Zero Migrations)
1. **Multi-Citation Storage:** `claim_evidence` already implements a 1-to-many relationship:
   - `claim_evidence_id TEXT PRIMARY KEY`, `claim_id TEXT NOT NULL REFERENCES claims(claim_id)`.
   Multiple rows referencing the same `claim_id` store merged citations without schema alterations.
2. **Batch Telemetry Storage:** `extraction_runs.result_json` is an unconstrained `TEXT` column storing structured batch execution telemetry.
3. **No Migration Needed:** Schema version remains `SCHEMA_VERSION = 6`. Live case databases (such as `CASE-3E876C3B`) remain untouched.

---

## 9. Failure Handling, Partial Completion & Batch Telemetry (B3.8-C Scope — UNAUTHORIZED)

> [!CAUTION]
> **Implementation Scope Restriction:** Phase B3.8-C is **UNAUTHORIZED** for implementation. This section specifies the future design to ensure B3.8-A remains architecturally compatible without pre-implementing partial-completion logic.

### 9.1 Contrast: B3.8-A Atomic Failure vs. B3.8-C Resilient Partial Completion

| Dimension | Sub-Phase B3.8-A (Immediate) | Sub-Phase B3.8-C (Future Scope) |
|---|---|---|
| **Batch Provider Timeout** | Fails extraction run immediately; raises exception; records `FAILED` run. | Catches timeout; marks batch failed; evaluates remaining batches; records `COMPLETED` run with partial claims. |
| **Malformed Batch JSON** | Fails extraction run immediately; raises `LLMOutputFormatError`. | Catches format error; skips invalid batch; continues remaining batches. |
| **Budget Overflow Record** | Fails run atomically; records `RESPONSE_TOO_LARGE`. | Records record in `omittedEvidenceCount`; proceeds with valid batches. |
| **Run Status on Partial Failure** | Strictly `FAILED`. | `COMPLETED` with `omittedEvidenceCount > 0` and telemetry. |
| **Batch Telemetry in DB** | Baseline summary in `result_json`. | Full per-batch latency, status, and error telemetry in `result_json`. |

### 9.2 Formal Run Outcome Semantics Across 5 Operational Scenarios (B3.8-C)

| Operational Scenario | Execution Outcome | SQLite `extraction_runs.status` | `error_category` in DB | Persisted Claims | HTTP API Status | Client-Visible Telemetry |
|---|---|---|---|---|---|---|
| **Case 1: All Batches Succeeded with Claims** | Complete extraction | `COMPLETED` | `NULL` | Valid claims | `200 OK` | `omittedEvidenceCount = 0`, `warnings = []` |
| **Case 2: All Batches Succeeded, Zero Claims Produced** | Benign evidence | `COMPLETED` | `NULL` | 0 claims (`[]`) | `200 OK` | `omittedEvidenceCount = 0`, `warnings = []` |
| **Case 3: Partial Failure, Some Claims Produced** | Partial extraction | `COMPLETED` | `NULL` | Claims from succeeded batches | `200 OK` | `omittedEvidenceCount = N_failed`, warnings detail failed batch, `result_json` holds batch telemetry |
| **Case 4: Partial Failure, Succeeded Batches Yielded 0 Claims** | Partial benign | `COMPLETED` | `NULL` | 0 claims (`[]`) | `200 OK` | `omittedEvidenceCount = N_failed`, warnings detail failed batch, `result_json` holds batch telemetry |
| **Case 5: All Batches Failed** | Complete failure | `FAILED` | `PROVIDER_TIMEOUT` or `MALFORMED_OUTPUT` | 0 claims | `500` / `504` | FAILED run recorded for audit, error detail returned in HTTP response |

### 9.3 Mixed Failure Priority for All-Batch Failures
If all batches fail with differing errors (e.g. Batch 1 times out, Batch 2 is malformed):
$$\text{Priority}: \text{PROVIDER\_TIMEOUT} > \text{MALFORMED\_OUTPUT} > \text{PROVIDER\_FAILURE}$$

---

## 10. Testing Strategy

### 10.1 Micro-Batch Partitioning, Budget & Adversarial Invariant Tests (B3.8-A Scope)

The test suite for B3.8-A must be implemented in `backend/tests/test_b38_microbatch.py`:

#### Standard Functional Tests:
- `test_partitioning_even_records`: 6 records with $K=2$ partitions into exactly 3 batches of 2.
- `test_partitioning_odd_records`: 5 records partitions into $[2, 2, 1]$.
- `test_oversized_record_isolated`: Record with $\ge 250$ tokens is isolated into its own batch ($K=1$).
- `test_oversized_record_truncation_bound`: Verifies that truncation with marker never exceeds `MAX_RECORD_CHARS`.
- `test_complete_prompt_accounting_with_special_tokens`: Verifies that complete prompt token counting uses `special=True, add_bos=False`, matching `create_chat_completion()` usage.

#### Adversarial Invariant Tests:
- `test_adversarial_duplicate_positions_rejected`: Injects a simulated planner bug generating duplicate positions; asserts `AssertionError` on Positional Uniqueness (Invariant 2).
- `test_adversarial_missing_positions_rejected`: Simulates a dropped candidate; asserts `AssertionError` on Exact Coverage (Invariant 3).
- `test_adversarial_disjointness_violation_rejected`: Simulates a candidate appearing in both planned and omitted sets; asserts `AssertionError` on Disjointness (Invariant 4).
- `test_adversarial_duplicate_input_raw_record_ids`: Passes two distinct records sharing the same `raw_record_id` (e.g. identical log text at different line numbers); verifies that positional indexing $(0, r)$ and $(1, r)$ preserves both records without collision.
- `test_adversarial_interleaved_budget_omissions`: Configures records $[R_0, R_{\text{oversized}}, R_2]$ where the middle record exceeds the token budget; verifies that planned positions are $[0, 2]$, omitted positions are $[1]$, and all 5 invariants pass.
- `test_b38a_unplaceable_record_raises_atomic_failure`: Asserts that when a record cannot be placed in a valid batch, `ClaimExtractor.extract_with_provenance()` raises `LLMProviderError`, recording a `FAILED` extraction run in SQLite with 0 claims.

### 10.2 Deduplication & Occurrence Identity Tests (B3.8-B Scope — Blocked)
- `test_dedup_same_record_same_batch`: Duplicate model JSON objects collapsed to 1 claim.
- `test_dedup_disjoint_records_same_timestamp_preserved`: Line 10 and Line 11 at identical timestamp `14:32:00Z` preserved as **two distinct claims**.
- `test_dedup_disjoint_records_null_timestamp_preserved`: Repeated failed logins with `timestamp: null` preserved as **3 distinct claims**.
- `test_dedup_immutable_reconstruction_validation`: Confirms `model_validate()` executes validators and leaves original claim instances unchanged.
- `test_dedup_invalid_merged_reference_rejected`: Confirms injecting a corrupt reference into merged citations raises `ValidationError`.

### 10.3 Failure Isolation & Partial Completion Tests (B3.8-C Scope — Unauthorized)
- `test_batch_timeout_isolation`: Batch 2 times out; Batches 1 and 3 succeed; run status is `COMPLETED`, `omitted_evidence_count = 2`, valid claims returned.
- `test_benign_records_not_omitted`: 2 records evaluated producing 0 claims results in `omitted_evidence_count = 0` and status `COMPLETED`.
- `test_all_batches_fail`: All batches timeout; raises `LLMProviderError`; run persisted as `FAILED` with 0 claims.

---

## 11. Performance Analysis: Measured Facts vs. Projections vs. Assumptions

| Metric | Measured Baseline (B3.7) | Estimated B3.8 Projection | Status / Verification Requirement |
|---|---|---|---|
| **Base Prompt Size (System + Delimiters)** | **878 tokens** (`special=True`) | 878 tokens | **Measured Fact** (via `Llama.tokenize()` with ChatML template and `special=True`). |
| **1 OpenSSH Record Overhead** | **94 tokens** | 94 tokens | **Measured Fact** (via `Llama.tokenize()`). |
| **Model Cold Load Time** | **1.88s – 2.05s** | 1.88s – 2.05s | **Measured Fact** (verified in B3.7 evaluation). |
| **Single-Record Extraction Latency** | **7.8s – 12.2s** | 7.8s – 12.2s | **Measured Fact** (B3.7 evaluation). |
| **Peak Token Throughput (CPU)** | **10.8 – 13.8 tok/s** | 10.8 – 13.8 tok/s | **Measured Fact** (Intel i7-13620H CPU). |
| **Process Memory Footprint (RSS)** | **1,980 MB** | ~1,980 MB | **Measured Fact** (steady-state RAM usage). |
| **Monolithic Batch Omission Rate (8 records)** | **87.5% – 92.6%** | N/A | **Measured Fact** (B3.7 Scenario 1 benchmark). |
| **Micro-Batch Latency ($K=2$ records)** | N/A | **10.5s – 13.5s** per batch | **Projection** (based on ~1,000 prompt tok, ~150 out tok). |
| **8-Record Extraction Total Latency (4 batches)** | 49.9s (omitted 7/8 events) | **~44s – 52s** | **Projection** ($4 \times 11.5\text{s}$ sequential inference). |
| **Micro-Batch Recall on Auth Events** | 100% (Single record) | **$\ge 87.5\%$** ($\ge 7/8$ events) | **Hypothesis to be verified in B3.8-D**. |
| **Event Recall on Unrepresented Web Logs** | 20.0% (Single record) | 20.0% – 40.0% | **Unverified Assumption** (format confusion persists). |

> [!IMPORTANT]
> **No Claim of Zero Omissions:** Micro-batching eliminates prompt-attention saturation, but does **not** guarantee 100% extraction recall across unrepresented or ambiguous log formats (such as web access logs lacking usernames).

---

## 12. Security and Privacy Considerations

1. **Untrusted Data Isolation:** Every micro-batch context wraps evidence in `<evidence_record>` XML tags with CDATA escaping (`]]>` &rarr; `]] >`).
2. **Case Boundary Verification:** `EvidenceContextBuilder` validates `candidate.case_id == case_id` per slice.
3. **No Verification Bypass:** Deduplication operates purely on candidate claims; `VerificationStatus.UNVERIFIED` remains immutable at extraction time.
4. **Append-Only Immutability:** Merging citations during deduplication occurs entirely in memory before database insertion. Once written to `claim_evidence`, records are protected by existing database triggers.

---

## 13. Decoupled Implementation Sequence & Scope Boundaries

```mermaid
graph LR
    SubA[B3.8-A: Micro-Batch Orchestration<br/>*SOLE IMMEDIATE TARGET*] --> SubB[B3.8-B: Occurrence Deduplication<br/>*BLOCKED on Audit*]
    SubA --> SubC[B3.8-C: Failure Isolation & Telemetry<br/>*UNAUTHORIZED*]
    SubB --> SubD[B3.8-D: Real-Model Validation<br/>*UNAUTHORIZED*]
    SubC --> SubD
```

- **Sub-Phase B3.8-A: Micro-Batch Orchestration (SOLE IMMEDIATE TARGET)**
  - Implement `MicroBatchPlanner` in `backend/app/verification/extractor.py`.
  - Refactor `ClaimExtractor.extract_with_provenance()` to execute sequential micro-batches ($K=2$, $B_{\text{evidence}} \le 350$).
  - Enforce atomic failure semantics on unplaceable records (no partial completion).
  - Implement unit tests and adversarial invariant tests in `backend/tests/test_b38_microbatch.py`.
- **Sub-Phase B3.8-B: Occurrence-Grounded Deduplication (BLOCKED / HELD)**
  - Blocked until data model occurrence anchors are independently audited.
- **Sub-Phase B3.8-C: Failure Isolation & Telemetry (UNAUTHORIZED)**
  - Unauthorized until B3.8-A and B3.8-B are completed and audited.
- **Sub-Phase B3.8-D: Real-Model Validation & Benchmarks (UNAUTHORIZED)**
  - Unauthorized until previous sub-phases pass all unit test gates.

---

## 14. Files Expected to Change (B3.8-A Scope Only)

| File Path | Scope of Proposed Modification | Risk Assessment |
|---|---|---|
| `backend/app/verification/extractor.py` | Add `MicroBatchPlanner`. Update `extract_with_provenance()` to execute sequential batches with atomic failure semantics. | Medium (Well-isolated) |
| `backend/tests/test_b38_microbatch.py` | New dedicated unit tests covering micro-batching, token budgets, and 5 adversarial invariant tests. | None (New test file) |

**Files that will NOT change in B3.8-A:**
- `backend/app/llm/llamacpp_provider.py` (Provider lifecycle, locking, and GBNF schema remain untouched).
- `backend/app/verification/persistence.py` (`save_extraction_run` already supports atomic single-transaction commits).
- `backend/app/verification/schemas.py` (Domain models and schemas remain untouched).
- `backend/app/verification/engine.py` (Deterministic verification remains untouched).
- `backend/app/cases/database.py` (Zero migrations, schema version 6 intact).
- All frontend files and database migrations.

---

## 15. Acceptance Criteria & Approval Checkpoints

### 15.1 Acceptance Criteria for Stage B3.8-A
1. **Positional Partition Conservation:** 100% of input candidate positions are preserved across planned and omitted sets with zero duplicates, zero missing indices, and stable monotonic ordering.
2. **Dual Budget Enforcement:** No batch exceeds 350 evidence tokens; no complete prompt exceeds 1,300 tokens.
3. **Atomic Failure Invariant:** If any candidate cannot fit in a valid batch, the run fails atomically with `status = FAILED`, `error_category` recorded, and 0 claims committed.
4. **Zero Regressions:** All existing backend tests (`pytest backend/tests -q`) pass without failures.

### 15.2 Explicit Approval Checkpoints

Before implementation code is written, explicit approval is required on the following points:

- [ ] **Checkpoint 1:** Authorization to begin implementation of **Stage B3.8-A** (Micro-Batch Orchestration with strict positional partition conservation, dual token budgets, and atomic failure semantics).
- [ ] **Checkpoint 2:** Confirmation of the **B3.8-B Hold Condition** (blocking occurrence deduplication until existing database provenance anchors are resolved).
- [ ] **Checkpoint 3:** Confirmation that **Stage B3.8-C** and **Stage B3.8-D** remain strictly unauthorized for implementation.
