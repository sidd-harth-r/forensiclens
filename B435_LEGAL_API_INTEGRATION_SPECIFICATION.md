# ForensicLens B4.3.5.0 â€” Legal API Integration Specification & Architecture Audit

**Milestone:** B4.3.5.0 (Legal API Integration: Backend Audit & API Contract)
**Target Subsystems:** FastAPI Backend Router Topology, Legal Retrieval Engine, Per-Case SQLite Databases, React Frontend Legal View
**Author:** Google DeepMind / ForensicLens Core Architecture Team
**Date:** 2026-11-22
**Audit Mode:** Strictly READ-ONLY (No code, database, migration, or fixture modifications)

---

## 1. Current Backend Architecture Findings

A rigorous inspection of the backend source code establishes the following architectural foundation:

### 1.1 Entrypoint & Router Topology
- **Application Entrypoint (`backend/main.py#L39-L75`)**:
  - Initialized as `FastAPI(title="ForensicLens Backend", description="...", version="0.1.0", lifespan=lifespan)`.
  - CORS middleware configured (`#L47-L58`) for local Vite frontend origins (`http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`).
  - Active routers registered (`#L61-L67`):
    - `cases_router` (`/api/cases`)
    - `evidence_router` (`/api/cases/{case_id}/evidence`)
    - `events_router` (`/api/cases/{case_id}/events`)
    - `timeline_router` (`/api/cases/{case_id}/timeline`)
    - `sessions_router` (`/api/cases/{case_id}/sessions`)
    - `retrieval_router` (`/api/cases/{case_id}/retrieval`)
    - `claims_router` (`/api/cases/{case_id}/claims`)
  - **Finding**: There is currently **no legal router** registered in `backend/main.py`. Legal functionality exists entirely within `backend/app/legal/` and has not yet been exposed via FastAPI endpoints.

### 1.2 Dependency Injection & Connection Lifecycle (`backend/app/api/deps.py`)
- **Identifier Validation (`#L19-L26`)**:
  - `validate_identifier(ident: str, name: str = "identifier") -> str` enforces `SAFE_ID_REGEX = re.compile(r"^[A-Za-z0-9_\-]+$")` and rejects path traversal sequences (`..`). Raises `HTTPException(status_code=400)`.
- **Case Verification (`#L29-L46`)**:
  - `get_verified_case_dir(case_id: str) -> Path` validates the ID and confirms `cases_dir / case_id / "case.db"` is a valid file. Raises `HTTPException(status_code=404)` if missing.
- **Connection Generators (`#L49-L86`)**:
  - `get_case_connection(case_id: str)`: Provides read-write connection to isolated case SQLite DB with WAL mode, foreign keys ON, and busy timeout 5000ms. Relaxed thread affinity (`check_same_thread=False`) accommodates FastAPI threadpool handoffs; closed in `finally`.
  - `get_readonly_case_connection(case_id: str)`: Provides read-only connection (`PRAGMA query_only = ON`) to preserve evidence immutability during retrieval and verification.
- **Finding**: Legal knowledge base connections currently use `get_legal_kb_connection(db_path, read_only=True)` from `backend/app/legal/schema.py#L182-L203`. A dedicated FastAPI dependency generator `get_legal_db()` must be added to `deps.py` to inject read-only legal KB connections for global statutory endpoints.

### 1.3 Service Singleton & Dependency Injection Patterns
- **Retrieval Router (`backend/app/api/retrieval.py#L34-L49`)**:
  - Module-level singleton `_orchestrator: Optional[RetrievalOrchestrator] = None`.
  - Dependency function `get_retrieval_orchestrator()` lazily initializes default orchestrator.
  - Test fixture setter `set_retrieval_orchestrator()` enables hermetic test doubles (`FakeEmbeddingModel`, `FakeReranker`).
- **Claims Router (`backend/app/api/claims.py#L73-L108`)**:
  - Identical singleton pattern for `_claim_extractor` and `_verification_engine`.
- **Finding**: The legal API router must adopt this exact convention:
  ```python
  _legal_retrieval_service: Optional[LegalRetrievalService] = None
  def get_legal_service() -> LegalRetrievalService: ...
  def set_legal_service(service: Optional[LegalRetrievalService]) -> None: ...
  ```
  This guarantees offline hermetic execution in unit tests while binding to real or test-double services in production.

### 1.4 Exception Handling & HTTP Response Conventions
- Standard FastAPI `HTTPException(status_code, detail)` is used uniformly:
  - `400 Bad Request`: Malformed identifiers, unparseable ISO dates, invalid enum literals.
  - `404 Not Found`: Case not found, legal provision not found, claim not found.
  - `409 Conflict`: Resource already exists.
  - `422 Unprocessable Entity`: Automatic Pydantic schema validation failures.
  - `503 Service Unavailable`: `ModelNotReadyError` (e.g. unready local model weights).
  - `500 Internal Server Error`: Unexpected internal database or engine failures.
- **Finding**: Legal endpoints must adhere strictly to these status codes. When the Chroma vector index is unbuilt, the service must **not** crash or raise 500/503 for hybrid search; it must return `LEXICAL_FTS5` results with explicit degradation notices in `provenance`, matching the evaluated behavior in B4.3.4.5.

### 1.5 Authentication & Access Control Posture
- ForensicLens operates as a local, privacy-preserving, single-user desktop/workstation forensic application.
- There is currently **no user session authentication** (no JWT, cookies, or API keys).
- Access control is strictly enforced at the filesystem and process boundary:
  - Strong identifier sanitization against path traversal (`validate_identifier`).
  - Strict case directory verification (`get_verified_case_dir`).
  - Read-only database pragma enforcement for queries (`PRAGMA query_only = ON`).
  - Foreign key enforcement (`PRAGMA foreign_keys = ON`).

---

## 2. Current Frontend Integration Findings

Inspection of the React frontend source code reveals:

### 2.1 Legal Page Analysis (`frontend/src/pages/LegalPage.tsx`)
- **Direct Fixture Dependency (`#L8, #L45, #L49`)**:
  - `LegalPage.tsx` currently imports `FIXTURE_LEGAL` directly from `@/fixtures/legal`.
  - It does **not** call `getLegalProvisions()` from `frontend/src/services/legal.ts`.
  - State initialization: `const [expandedId, setExpandedId] = useState<string | null>(FIXTURE_LEGAL[0]?.provisionId ?? null);`.
  - Filtering: `const filtered = useMemo(() => FIXTURE_LEGAL.filter((p) => statusFilter === "ALL" || p.legalStatus === statusFilter), [statusFilter]);`.
- **UI Elements Rendered**:
  1. `PageHeader` (`#L55-L60`): Title "Legal Mapping", Badge "Preview", Description.
  2. `PreviewModuleNotice` (`#L63`): Notice indicating preview phase.
  3. `Notice (Human-in-the-loop principle)` (`#L65-L68`): Explains that software surfaces *potentially relevant* provisions and does not determine guilt or statutory violations.
  4. `SegmentedControl` Filter Bar (`#L72-L80`): Status filter with options `ALL`, `IN_FORCE`, `SUPERSEDED`, `STRUCK_DOWN`.
  5. Provision Accordion List (`#L86-L161`):
     - Section number, Act name, `LegalStatusBadge` (`In force`, `Struck down`, `Superseded`, `Repealed`).
     - Title.
     - Relevance percentage: `relevance {(item.relevanceScore * 100).toFixed(0)}%`.
     - Expand/collapse toggle.
     - Expanded details:
       - Provision description.
       - Coverage summary box: `<span className="font-medium">Coverage: </span>{item.coverageSummary}`.
       - Element alignment sub-list: each element shows:
         - Status icon: `CheckCircle2` (green) if `elem.covered`, `HelpCircle` (amber) if not.
         - Badge: `"Supported by telemetry"` vs `"Requires human judgment"`.
         - Name, description, and optional notes.
       - Caveat warning box: `<span className="font-medium">Caveat:</span> {item.caveatNotes}`.

### 2.2 Existing Service & Type Definitions
- **`frontend/src/types/legal.ts`**:
  ```typescript
  export type LegalStatus = "IN_FORCE" | "REPEALED" | "STRUCK_DOWN" | "SUPERSEDED";

  export interface LegalElement {
    elementId: string;
    name: string;
    description: string;
    covered: boolean;
    notes?: string;
  }

  export interface LegalProvision {
    provisionId: string;
    act: string;
    section: string;
    title: string;
    description: string;
    legalStatus: LegalStatus;
    relevanceScore: number; // 0 to 1
    coverageSummary: string;
    elements: LegalElement[];
    caveatNotes: string;
    lastReviewed: string;
  }
  ```
- **`frontend/src/services/legal.ts`**:
  - Currently contains only mock async functions returning `FIXTURE_LEGAL`:
    - `getLegalProvisions(): Promise<LegalProvision[]>`
    - `getLegalProvisionById(provisionId: string): Promise<LegalProvision | null>`
- **`frontend/src/services/apiClient.ts`**:
  - Centralized HTTP client with `isApiMode` detection (`VITE_DATA_MODE === "api"`).
  - Handles base URL prefixing, URL search param serialization, response parsing, and typed `ApiError` exceptions.
- **`frontend/src/context/CaseContext.tsx`**:
  - Exposes `selectedCaseId` and `currentCase` through `useCase()` hook.
  - Persists selected case ID to `localStorage` (`forensiclens_selected_case_id`).

### 2.3 Frontend Compatibility & Replacement Strategy
| UI / Service Element | Current State | Required Change |
|:---|:---|:---|
| `LegalPage.tsx` Data Fetching | Directly reads `FIXTURE_LEGAL` | Connect to `getCaseLegalProvisions(selectedCaseId)` via `useEffect` with loading/error handling. |
| `LegalPage.tsx` Layout & UI | Pre-built accordion, badges, notices | **Zero redesign**. Retain all existing visual elements, icons, filter tabs, and accordion cards. |
| `legal.ts` Service | Static mock resolver | Add `apiClient.get<LegalProvision[]>(`/api/cases/${caseId}/legal/provisions`)` guarded by `isApiMode`. |
| `types/legal.ts` Schema | Front-end camelCase schema | Backend case-mapping response will output matching camelCase fields (`provisionId`, `legalStatus`, `relevanceScore`, `coverageSummary`, `caveatNotes`, `elements`, `lastReviewed`). |
| Case Context Integration | Not connected in `LegalPage.tsx` | Consume `useCase()` to re-fetch when `selectedCaseId` changes. |

---

## 3. Database Architecture & Storage Boundary

The architecture strictly maintains the physical and logical boundary between the **Global Legal Knowledge Base** and **Per-Case Databases**:

```mermaid
flowchart TD
    subgraph Global_Read_Only ["Global Read-Only Knowledge Base (data/legal/)"]
        LKB[("legal_kb.db<br>(SQLite + FTS5)")]
        LKB_SRC["source_documents<br>(SHA-256 Provenance)"]
        LKB_PROV["legal_provisions<br>(8 Curated Provisions)"]
        LKB_ELEM["legal_elements<br>(Decomposed Elements)"]
        LKB_FTS["legal_provisions_fts<br>(FTS5 Full-Text Index)"]
        CHROMA[("ChromaDB Vector Store<br>(Derived Cache - Optional)")]

        LKB --> LKB_SRC
        LKB --> LKB_PROV
        LKB --> LKB_ELEM
        LKB --> LKB_FTS
        LKB_PROV -.->|Derived Embeddings| CHROMA
    end

    subgraph Per_Case_Database ["Isolated Case Database (data/cases/<case_id>/)"]
        CDB[("case.db<br>(SQLite 3.35+ WAL)")]
        EVID["evidence_files"]
        EVTS["events"]
        CLAIMS["claims & claim_evidence"]
        MAPPINGS["case_legal_mappings<br>(New Migration 007)"]
        EVALS["case_legal_element_evaluations<br>(New Migration 007)"]

        CDB --> EVID
        CDB --> EVTS
        CDB --> CLAIMS
        CDB --> MAPPINGS
        CDB --> EVALS
        CLAIMS -.->|Grounded Telemetry| EVALS
    end

    subgraph FastAPI_Backend ["FastAPI Application Layer (backend/app/)"]
        ROUTER_GLOBAL["/api/legal/*<br>(Statutory KB & Discovery)"]
        ROUTER_CASE["/api/cases/{case_id}/legal/*<br>(Case-Scoped Legal Mappings)"]
        SVC["LegalRetrievalService<br>(Exact Match, FTS5, RRF, Temporal)"]
    end

    ROUTER_GLOBAL --> SVC
    ROUTER_CASE --> SVC
    SVC -->|PRAGMA query_only = ON| LKB
    SVC -.->|Query Embeddings| CHROMA
    ROUTER_CASE -->|Read/Write Connection| CDB

    classDef global fill:#e1f5fe,stroke:#0288d1,stroke-width:2px;
    classDef case fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px;
    classDef api fill:#e8f5e9,stroke:#388e3c,stroke-width:2px;

    class LKB,LKB_SRC,LKB_PROV,LKB_ELEM,LKB_FTS,CHROMA global;
    class CDB,EVID,EVTS,CLAIMS,MAPPINGS,EVALS case;
    class ROUTER_GLOBAL,ROUTER_CASE,SVC api;
```

### 3.1 Strict Invariants Maintained:
1. **Zero Contamination**: The global legal KB (`data/legal/legal_kb.db`) is opened strictly with `PRAGMA query_only = ON`. No case-specific data, claims, or telemetry are ever written to the legal KB.
2. **Derived Vector Store**: ChromaDB is strictly an acceleration cache. If absent, unbuilt, or incompatible, the retrieval engine degrades cleanly to `LEXICAL_FTS5`.
3. **Per-Case Isolation**: All case-specific legal alignments, relevance scores, and element coverage notes reside exclusively in `data/cases/<case_id>/case.db`.
4. **Untrusted Evidence**: Evidence text and raw logs are treated as untrusted forensic artifacts; they never alter canonical statutory text.
5. **No Model Generation of Law**: Statutory text is served exclusively from curated database rows (`legal_provisions.text`); LLMs are never permitted to generate, complete, or paraphrase statutory provisions.

---

## 4. Proposed Legal API Endpoint Inventory

We propose an inventory of **6 focused, non-duplicative endpoints** divided into two clean routers:
1. `/api/legal`: Global statutory knowledge, exact citation resolution, provision details, and temporal assessment.
2. `/api/cases/{case_id}/legal`: Case-scoped legal provision mapping and element alignment.

| # | HTTP Method | Route | Scope | Primary Purpose | Service Layer |
|:---:|:---:|:---|:---:|:---|:---|
| **1** | `POST` | `/api/legal/resolve` | Global | Deterministic exact citation parsing and SQL resolution | `parse_citation()`, `lookup_exact_citation()` |
| **2** | `POST` | `/api/legal/search` | Global | Natural language & keyword statutory discovery (FTS5 + RRF) | `LegalRetrievalService.retrieve()` |
| **3** | `GET` | `/api/legal/provisions` | Global | List all curated statutory provisions with metadata | `LegalRetrievalService` / `legal_kb.db` |
| **4** | `GET` | `/api/legal/provisions/{legal_id}` | Global | Retrieve full canonical text, provenance, and elements | `LegalRetrievalService` / `legal_kb.db` |
| **5** | `POST` | `/api/legal/temporal-assessment` | Global | Standalone statutory chronology assessment | `assess_temporal_status()` |
| **6** | `GET` | `/api/cases/{case_id}/legal/provisions` | Case-Scoped | Retrieve case legal mappings and element alignments for UI | `CaseLegalService` (joins `case.db` + `legal_kb.db`) |

---

## 5. Detailed API Endpoint Specifications

### Endpoint 1: Exact Citation Resolution

- **Route:** `POST /api/legal/resolve`
- **Tag:** `Legal Knowledge Base`
- **Purpose:** Parse a statutory citation query, identify referenced Acts and Sections, detect ambiguities without guessing, and perform parameterized SQL lookup to return the canonical provision ID and metadata.
- **Success Status Code:** `200 OK`
- **Database Dependency:** Read-only connection to `data/legal/legal_kb.db`.
- **Service Invocation:** `app.legal.retrieval.parse_citation` followed by `LegalRetrievalService.lookup_exact_citation`.
- **Expected Frontend Consumer:** Search/lookup modal, citation auto-complete, or command palette.

#### Request Schema (`CitationResolutionRequest`):
```python
class CitationResolutionRequest(BaseModel):
    raw_query: str = Field(..., min_length=1, max_length=500, description="Citation string, e.g. 'Section 66C IT Act' or 'BSA 63'")
    proceeding_date: Optional[str] = Field(None, description="ISO-8601 proceeding date (YYYY-MM-DD) for temporal status evaluation")
```

#### Response Schema (`CitationResolutionResponse`):
```python
class CitationResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"

class CitationResolutionResponse(BaseModel):
    raw_query: str
    status: CitationResolutionStatus
    is_exact_match: bool
    is_ambiguous: bool
    matched_alias: Optional[str] = None
    canonical_act: Optional[str] = None
    matched_section: Optional[str] = None
    ambiguity_candidates: List[str] = Field(default_factory=list)
    matched_provision: Optional[ExactCitationMatchResult] = None
    temporal_assessment: Optional[TemporalAssessmentStatus] = None
    temporal_explanation: Optional[str] = None
```

#### Error Handling:
- `400 Bad Request`: If `proceeding_date` is not a valid ISO date (`YYYY-MM-DD`).
- `422 Unprocessable Entity`: If `raw_query` is empty or whitespace.

#### Example Request:
```json
{
  "raw_query": "Section 66C IT Act",
  "proceeding_date": "2026-03-15"
}
```

#### Example Response:
```json
{
  "raw_query": "Section 66C IT Act",
  "status": "RESOLVED",
  "is_exact_match": true,
  "is_ambiguous": false,
  "matched_alias": "it act",
  "canonical_act": "Information Technology Act, 2000",
  "matched_section": "66C",
  "ambiguity_candidates": [],
  "matched_provision": {
    "legal_id": "LEG-ITACT-SEC-66C",
    "act_name": "Information Technology Act, 2000",
    "section_number": "66C",
    "matched_alias": "it act",
    "title": "Punishment for identity theft",
    "text": "Whoever, fraudulently or dishonestly make use of the electronic signature, password or any other unique identification feature of any other person, shall be punished with imprisonment of either description for a term which may extend to three years and shall also be liable to fine which may extend to rupees one lakh.",
    "status": "IN_FORCE",
    "classification": "SUBSTANTIVE_CRIMINAL",
    "effective_from": "2009-10-27",
    "effective_to": null,
    "statutory_version": "1.0",
    "source_uri": "https://www.indiacode.nic.in/handle/123456789/1999",
    "source_hash": "e6a2fa5727d2bf613203c9cc9813c026ca2b737d97e2f59fa0f4eec687d54029",
    "retrieval_method": "EXACT_CITATION",
    "temporal_assessment": "CURRENT_IN_FORCE",
    "temporal_explanation": "Provision is currently in force on proceeding date 2026-03-15.",
    "unresolved_facts": [],
    "judicial_status": "VALID",
    "judicial_invalidation_note": null,
    "savings_provisions_note": null,
    "superseded_by_legal_id": null
  },
  "temporal_assessment": "CURRENT_IN_FORCE",
  "temporal_explanation": "Provision is currently in force on proceeding date 2026-03-15."
}
```

---

### Endpoint 2: Legal Provision Discovery Search

- **Route:** `POST /api/legal/search`
- **Tag:** `Legal Knowledge Base`
- **Purpose:** Full statutory retrieval combining deterministic citation parsing, FTS5 lexical matching, vector search (if index available), Reciprocal Rank Fusion ($k=60$), cross-encoder reranking, and chronological assessment. Preserves exact-citation isolation.
- **Success Status Code:** `200 OK`
- **Database Dependency:** Read-only connection to `data/legal/legal_kb.db`; read-only access to `data/legal/chroma` (if built).
- **Service Invocation:** `LegalRetrievalService.retrieve(request)`.
- **Expected Frontend Consumer:** Global Legal Research explorer or Case Provision Matcher.

#### Request Schema (`LegalRetrievalRequest` â€” Reused from B4.3.4):
```python
class LegalRetrievalRequest(BaseModel):
    raw_query: str = Field(..., min_length=1, max_length=1000)
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_institution_date: Optional[str] = None
    pending_at_commencement: Optional[bool] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    include_historical: bool = False
    include_superseded: bool = False
    include_struck_down: bool = False
    limit: int = Field(default=10, ge=1, le=50)
```

#### Response Schema (`LegalRetrievalResponse` â€” Reused from B4.3.4):
```python
class LegalRetrievalResponse(BaseModel):
    raw_query: str
    conduct_date: Optional[str] = None
    proceeding_date: Optional[str] = None
    proceeding_institution_date: Optional[str] = None
    pending_at_commencement: Optional[bool] = None
    proceeding_type: Optional[ProceedingType] = None
    evidentiary_context: Optional[EvidentiaryContext] = None
    citation_match: Optional[CitationMatchMetadata] = None
    exact_citation_matches: List[ExactCitationMatchResult] = Field(default_factory=list)
    discovery_candidates: List[LegalCandidateResult] = Field(default_factory=list)
    total_candidates_found: int
    unresolved_legal_questions: List[str] = Field(default_factory=list)
    provenance: Dict[str, Any]
```

#### Error Handling:
- `400 Bad Request`: If any provided date string fails ISO-8601 calendar validation (`YYYY-MM-DD`).
- `422 Unprocessable Entity`: Invalid enum string for `proceeding_type` or `evidentiary_context`.
- Degraded Fallback: If Chroma vector index is absent, logs degradation notice and returns FTS5 candidates with `provenance.degraded_reasons` populated. **Never crashes with 500.**

---

### Endpoint 3: List Curated Statutory Provisions

- **Route:** `GET /api/legal/provisions`
- **Tag:** `Legal Knowledge Base`
- **Purpose:** List all provisions in the curated knowledge base with filtering options.
- **Success Status Code:** `200 OK`
- **Database Dependency:** Read-only connection to `data/legal/legal_kb.db`.
- **Query Parameters:**
  - `act`: Optional filter by Act name (e.g. `Bharatiya Sakshya Adhiniyam, 2023`).
  - `status`: Optional filter by statutory status (`IN_FORCE`, `SUPERSEDED`, `STRUCK_DOWN`, `REPEALED`).
- **Expected Frontend Consumer:** Statutory reference viewer or library browser.

#### Response Schema (`LegalProvisionSummaryListResponse`):
```python
class LegalProvisionSummary(BaseModel):
    legal_id: str
    act: str
    section: str
    title: str
    status: str
    classification: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    elements_count: int
    corpus_version: str

class LegalProvisionSummaryListResponse(BaseModel):
    total_count: int
    provisions: List[LegalProvisionSummary]
```

---

### Endpoint 4: Get Legal Provision Details

- **Route:** `GET /api/legal/provisions/{legal_id}`
- **Tag:** `Legal Knowledge Base`
- **Purpose:** Retrieve the full authoritative statutory text, decomposed elements, cryptographic hashes, and India Code source provenance for a specific provision ID.
- **Success Status Code:** `200 OK`
- **Database Dependency:** Read-only connection to `data/legal/legal_kb.db`.
- **Service Invocation:** `LegalRetrievalService.get_provision_by_id(legal_id)`.
- **Expected Frontend Consumer:** Legal provision modal or side-drawer.

#### Error Handling:
- `400 Bad Request`: If `legal_id` fails identifier validation (`SAFE_ID_REGEX`).
- `404 Not Found`: If `legal_id` is not present in the curated corpus.

#### Response Schema (`LegalProvisionDetailResponse`):
```python
class LegalProvisionDetailResponse(BaseModel):
    legal_id: str
    act: str
    section: str
    title: str
    text: str
    status: str
    classification: str
    statutory_version: str
    corpus_version: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    enactment_date: Optional[str] = None
    commencement_notification: Optional[str] = None
    source_uri: str
    source_hash: str
    source_doc_id: str
    source_title: str
    source_document_sha256: str
    superseded_by_legal_id: Optional[str] = None
    elements: List[LegalElementResult]
```

---

### Endpoint 5: Standalone Temporal Assessment

- **Route:** `POST /api/legal/temporal-assessment`
- **Tag:** `Legal Knowledge Base`
- **Purpose:** Evaluate the statutory chronological status of a provision given proceeding and conduct dates without running candidate search.
- **Success Status Code:** `200 OK`
- **Database Dependency:** Read-only connection to `data/legal/legal_kb.db`.
- **Service Invocation:** `app.legal.retrieval.assess_temporal_status`.
- **Expected Frontend Consumer:** Date change trigger or temporal status inspector.

#### Request Schema (`TemporalAssessmentRequest`):
```python
class TemporalAssessmentRequest(BaseModel):
    legal_id: str = Field(..., description="Canonical legal ID, e.g. LEG-ITACT-SEC-66A")
    proceeding_date: Optional[str] = Field(None, description="ISO date of the proceeding (YYYY-MM-DD)")
    conduct_date: Optional[str] = Field(None, description="ISO date of the alleged conduct (YYYY-MM-DD)")
    proceeding_institution_date: Optional[str] = Field(None, description="ISO date of proceeding institution (YYYY-MM-DD)")
    pending_at_commencement: Optional[bool] = Field(None, description="BNSS s. 531(2)(a) pending flag")
```

#### Response Schema (`TemporalAssessmentResponse`):
```python
class TemporalAssessmentResponse(BaseModel):
    legal_id: str
    status: TemporalAssessmentStatus
    explanation: str
    unresolved_facts: List[str]
    judicial_status: str
    judicial_invalidation_note: Optional[str]
    savings_provisions_note: Optional[str]
    disclaimer: str = (
        "Statutory chronology assessment only. Does not determine legal applicability, "
        "evidentiary admissibility, or the outcome of any case."
    )
```

---

### Endpoint 6: Case Legal Provisions & Mappings

- **Route:** `GET /api/cases/{case_id}/legal/provisions`
- **Tag:** `Case Legal Mappings`
- **Purpose:** Directly serves `frontend/src/pages/LegalPage.tsx`! Returns the array of legal provisions associated with the case, including relevance scores, coverage summaries, element alignment statuses, and caveat disclaimers.
- **Success Status Code:** `200 OK`
- **Database Dependencies:**
  1. Read-write or read-only connection to `data/cases/{case_id}/case.db` (for case mappings & evaluations).
  2. Read-only connection to `data/legal/legal_kb.db` (for authoritative statutory text & element definitions).
- **Service Invocation:** `CaseLegalService.get_case_legal_provisions(case_id, conn_case, conn_legal)`.
- **Fallback / Zero-Mapping Behavior:** If the case has not yet had manual mappings created, the service automatically generates candidate mappings by executing retrieval using the case's existing verified claims and findings, returning the curated provisions aligned to case evidence.

#### Response Schema (`CaseLegalProvisionListResponse`):
```python
class CaseLegalElementItem(BaseModel):
    elementId: str
    name: str
    description: str
    covered: boolean
    notes: Optional[str] = None
    category: str
    requiresHumanJudgment: bool

class CaseLegalProvisionItem(BaseModel):
    provisionId: str
    act: str
    section: str
    title: str
    description: str
    legalStatus: str  # "IN_FORCE" | "SUPERSEDED" | "STRUCK_DOWN" | "REPEALED"
    relevanceScore: float  # 0.0 to 1.0
    coverageSummary: str
    elements: List[CaseLegalElementItem]
    caveatNotes: str
    lastReviewed: str
    temporalAssessment: Optional[str] = None
    temporalExplanation: Optional[str] = None

class CaseLegalProvisionListResponse(BaseModel):
    caseId: str
    provisions: List[CaseLegalProvisionItem]
    totalCount: int
```

#### Example Response:
```json
{
  "caseId": "CASE-3E876C3B",
  "totalCount": 4,
  "provisions": [
    {
      "provisionId": "LEG-BSA-SEC-63",
      "act": "Bharatiya Sakshya Adhiniyam, 2023",
      "section": "Section 63",
      "title": "Conditions for admissibility of electronic records",
      "description": "Any information contained in an electronic record which is printed on a paper, stored, recorded or copied in optical or magnetic media...",
      "legalStatus": "IN_FORCE",
      "relevanceScore": 0.96,
      "coverageSummary": "Certificate requirements satisfied via SHA-256 evidence hashing and immutable audit trail.",
      "elements": [
        {
          "elementId": "LEG-BSA-SEC-63-E1",
          "name": "Device custody and operational integrity",
          "description": "The computer was operating properly during the relevant period of log generation.",
          "covered": true,
          "notes": "Demonstrated through unbroken syslog service timelines and timestamp consistency.",
          "category": "TECHNICAL_CONDITION",
          "requiresHumanJudgment": false
        },
        {
          "elementId": "LEG-BSA-SEC-63-E2",
          "name": "Hash-verifiable reproduction",
          "description": "The printed or viewed output accurately reproduces stored electronic contents without alteration.",
          "covered": true,
          "notes": "Verified against bit-level byte offsets and original SHA-256 object hash.",
          "category": "TECHNICAL_CONDITION",
          "requiresHumanJudgment": false
        },
        {
          "elementId": "LEG-BSA-SEC-63-E3",
          "name": "Examiner certificate",
          "description": "Formal certification signed by examiner in charge of the computer or management system.",
          "covered": false,
          "notes": "Requires human judgment: examiner certificate to be executed prior to court submission.",
          "category": "PROCEDURAL",
          "requiresHumanJudgment": true
        }
      ],
      "caveatNotes": "Potentially relevant provision. Application requires human judgment by legal counsel; software assists evidentiary formatting but does not execute judicial admissibility determinations.",
      "lastReviewed": "2026-11-22T19:54:25Z",
      "temporalAssessment": "CURRENT_IN_FORCE",
      "temporalExplanation": "Provision commenced 2024-07-01 and is in force on proceeding date."
    }
  ]
}
```

---

## 6. Service-to-Endpoint Mapping & Implementation Prerequisite

The following table details the mapping from proposed endpoints to backend Python functions and highlights the one missing backend module:

| Proposed Endpoint | Controller Router File | Target Service Function | Status | Missing Implementation Prerequisite |
|:---|:---|:---|:---:|:---|
| `POST /api/legal/resolve` | `backend/app/api/legal.py` (new) | `app.legal.retrieval.parse_citation`<br>`LegalRetrievalService.lookup_exact_citation` | Ready | Need `backend/app/api/legal.py` router file. |
| `POST /api/legal/search` | `backend/app/api/legal.py` (new) | `LegalRetrievalService.retrieve` | Ready | Need `backend/app/api/legal.py` router file. |
| `GET /api/legal/provisions` | `backend/app/api/legal.py` (new) | `LegalRetrievalService.get_all_provisions` | Needs helper | Add query helper function in service or router. |
| `GET /api/legal/provisions/{id}`| `backend/app/api/legal.py` (new) | `LegalRetrievalService.get_provision_by_id` | Needs helper | Add `get_provision_by_id` query method to `LegalRetrievalService`. |
| `POST /api/legal/temporal-assessment` | `backend/app/api/legal.py` (new) | `app.legal.retrieval.assess_temporal_status` | Ready | Reuses existing function from `retrieval.py`. |
| `GET /api/cases/{id}/legal/provisions` | `backend/app/api/cases.py` or `case_legal.py` | `app.cases.legal_service.get_case_legal_provisions` | **Requires New Module** | Need Migration `007_case_legal_mappings.sql` and `backend/app/cases/legal_service.py`. |

### 6.1 Database Schema for Case Legal Mappings (Migration `007_case_legal_mappings.sql` Specification)
When implementing case legal mappings in `case.db`, the following DDL must be applied via the existing migration runner:

```sql
-- Migration 007: Case-scoped statutory alignment and element evaluations
CREATE TABLE IF NOT EXISTS case_legal_mappings (
    mapping_id          TEXT    NOT NULL PRIMARY KEY,
    case_id             TEXT    NOT NULL REFERENCES cases (case_id),
    legal_id            TEXT    NOT NULL,
    relevance_score     REAL    NOT NULL CHECK (relevance_score >= 0.0 AND relevance_score <= 1.0),
    coverage_summary    TEXT    NOT NULL DEFAULT '',
    caveat_notes        TEXT    NOT NULL DEFAULT '',
    status              TEXT    NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISMISSED', 'UNDER_REVIEW')),
    created_by          TEXT,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL,
    UNIQUE (case_id, legal_id)
);

CREATE TABLE IF NOT EXISTS case_legal_element_evaluations (
    evaluation_id       TEXT    NOT NULL PRIMARY KEY,
    mapping_id          TEXT    NOT NULL REFERENCES case_legal_mappings (mapping_id) ON DELETE CASCADE,
    case_id             TEXT    NOT NULL REFERENCES cases (case_id),
    legal_element_id    TEXT    NOT NULL,
    coverage_status     TEXT    NOT NULL CHECK (coverage_status IN (
                            'SUPPORTED_BY_TELEMETRY', 'REQUIRES_HUMAN_JUDGMENT',
                            'CONTRADICTED', 'NOT_APPLICABLE')),
    supporting_claims   TEXT    NOT NULL DEFAULT '[]',
    supporting_events   TEXT    NOT NULL DEFAULT '[]',
    notes               TEXT,
    evaluated_by        TEXT,
    evaluated_at        TEXT    NOT NULL,
    UNIQUE (mapping_id, legal_element_id)
);

CREATE INDEX IF NOT EXISTS idx_case_legal_mappings_case ON case_legal_mappings (case_id, status);
CREATE INDEX IF NOT EXISTS idx_case_legal_evals_mapping ON case_legal_element_evaluations (mapping_id);
```

---

## 7. Error-Handling Strategy & Status Code Matrix

The API error handling must adhere to the following taxonomy:

| Scenario | HTTP Status Code | Response Body Structure | Underlying Condition |
|:---|:---:|:---|:---|
| Malformed Case ID | `400 Bad Request` | `{"detail": "Invalid case_id format: must be alphanumeric..."}` | `validate_identifier()` regex violation |
| Malformed Date | `400 Bad Request` | `{"detail": "Invalid proceeding_date format: '2024/07/01'..."}` | `parse_iso_date()` validation error |
| Case Not Found | `404 Not Found` | `{"detail": "Forensic case 'CASE-UNKNOWN' does not exist."}` | `get_verified_case_dir()` failure |
| Provision Not Found | `404 Not Found` | `{"detail": "Legal provision 'LEG-XYZ' was not found in knowledge base."}` | SQL lookup returned zero rows |
| Vector Index Unbuilt | `200 OK` (Degraded) | Full response with `provenance.degraded_reasons` populated | Chroma index absent; fallback to FTS5 |
| Vector Store Corrupt | `200 OK` (Degraded) | Full response with `provenance.degraded_reasons` populated | Manifest malformed; fallback to FTS5 |
| Reranker Crashed | `200 OK` (Degraded) | Candidate list preserved from RRF; reranker ranks `None` | Reranker catch-and-preserve block |
| Missing Pydantic Fields | `422 Unprocessable` | FastAPI validation error detail array | Request body fails schema validation |

---

## 8. Security, Privacy, and Human-in-the-Loop Constraints

1. **Strict Human-in-the-Loop Boundaries**:
   - The API will never return a boolean field `guilty`, `violation_occurred`, or `admissible`.
   - The API will return `relevance_score` (technical information retrieval similarity) and `coverage_status` (alignment to factual telemetry).
   - Every response model includes explicit caveat metadata:
     > *"ForensicLens surfaces potentially relevant statutory provisions and element alignment for expert review. Software does not determine criminal liability, legal guilt, or statutory admissibility."*
2. **Untrusted Evidence Isolation**:
   - Evidence text, logs, and claims are untrusted input. They are parameterized in SQL queries and never concatenated into SQL or FTS5 query strings.
3. **No Cloud LLM Leaks**:
   - All retrieval operations run strictly offline using local SQLite FTS5 and optional local BGE embeddings. Zero network telemetry or cloud API calls are made.
4. **Data Immutability**:
   - The global legal database is strictly read-only (`data/legal/legal_kb.db`).
   - The live test case database (`data/cases/CASE-3E876C3B/case.db`) is protected and must remain untouched.

---

## 9. Implementation Sequence & Dependencies

The future implementation phase (B4.3.5.1) should follow this ordered dependency pipeline:

1. **Step 1: Database Migration for Case Mappings**:
   - Author `backend/migrations/007_case_legal_mappings.sql`.
   - Verify migration applies cleanly to fresh SQLite test databases and upgrades schema version to 7.
2. **Step 2: Legal KB Dependency Injection**:
   - Add `get_legal_kb_conn()` dependency generator to `backend/app/api/deps.py`.
   - Implement `get_legal_service()` dependency provider with test override capability (`set_legal_service()`).
3. **Step 3: Global Legal Router Implementation (`backend/app/api/legal.py`)**:
   - Implement `POST /api/legal/resolve`.
   - Implement `POST /api/legal/search`.
   - Implement `GET /api/legal/provisions`.
   - Implement `GET /api/legal/provisions/{legal_id}`.
   - Implement `POST /api/legal/temporal-assessment`.
4. **Step 4: Case-Scoped Legal Router Implementation**:
   - Implement `backend/app/cases/legal_service.py` with case mapping queries.
   - Implement `GET /api/cases/{case_id}/legal/provisions` endpoint.
5. **Step 5: Router Registration & Backend Integration Tests**:
   - Register `legal_router` in `backend/main.py`.
   - Create `backend/tests/test_api_legal.py` testing all endpoints, error conditions, and degraded modes.
6. **Step 6: Frontend Service Integration**:
   - Update `frontend/src/services/legal.ts` to call `/api/cases/{caseId}/legal/provisions` in API mode.
   - Update `frontend/src/pages/LegalPage.tsx` to consume `useCase()` and fetch live data via `getCaseLegalProvisions()`.

---

## 10. API Readiness Criteria for Frontend Integration

Before frontend code connects to the backend, the following verifiable acceptance criteria must be satisfied:

1. **Citation Resolution Parity**: `POST /api/legal/resolve` with `"Section 66"` returns `status: "AMBIGUOUS"` and `ambiguity_candidates: ["Information Technology Act, 2000"]` without guessing.
2. **Exact Provision Parity**: `POST /api/legal/resolve` with `"Section 66C IT Act"` returns `status: "RESOLVED"` and `legal_id: "LEG-ITACT-SEC-66C"`.
3. **Graceful Degradation**: `POST /api/legal/search` returns status `200` with lexical results even when ChromaDB is completely absent.
4. **Temporal Enum Integrity**: `POST /api/legal/temporal-assessment` returns one of the exact 6 approved statuses from `TemporalAssessmentStatus` without inventing new statuses.
5. **Frontend Contract Conformance**: `GET /api/cases/{case_id}/legal/provisions` returns JSON matching `LegalProvision[]` in `frontend/src/types/legal.ts` with all 4 curated sample provisions represented.
6. **Case Isolation**: No query on `case_id_A` ever accesses or returns mappings belonging to `case_id_B`.

---

## 11. Unresolved Questions & Technical Risks

1. **Semantic Search Readiness**: Real BGE model weights (`BAAI/bge-small-en-v1.5`) require local GPU/CPU compute and disk assets. As documented, Chroma vector store remains unbuilt in the default repo checkout. The API design accounts for this by making lexical FTS5 the primary fallback.
2. **Case Legal Mappings Initialization**: When a new case is initialized, should default relevant legal provisions be pre-mapped based on evidence type (e.g. BSA s. 63 pre-mapped for electronic logs), or should mappings be generated only upon explicit investigator search?
   *Recommendation*: Return baseline evidentiary provisions (BSA s. 61-63) automatically, and allow investigator discovery searches to attach additional substantive offences (e.g. IT Act s. 43/66).
3. **Frontend Relevance Sorting**: In `LegalPage.tsx`, provisions are filtered by status. When live mappings are returned, should the frontend sort by `relevanceScore` descending by default?
   *Recommendation*: Yes, preserve descending relevance order.
