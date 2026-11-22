# ForensicLens Documentation Index

This directory contains technical specifications, architectural designs, implementation milestones, empirical evaluations, and engineering notes for the **ForensicLens** privacy-preserving digital forensics platform.

---

## 1. Documentation Structure & Categorization

The documentation is organized into four distinct tiers:

1. **Architecture Specifications (`docs/architecture/`)**:
   Authoritative design blueprints, data schemas, algorithmic specifications, and formal contracts governing subsystems prior to and during implementation.
2. **Implementation Milestone Reports (`docs/implementation/`)**:
   Formal delivery reports recording the baseline implementation of approved architecture milestones, complete with schema definitions, component interactions, test coverage, and verification results.
3. **Engineering Notes & Corrections (`docs/engineering-notes/`)**:
   Targeted review records, hardening iterations, failure-mode analyses, bug fixes, and edge-case verifications conducted after baseline implementation.
4. **Empirical Evaluation & Benchmarks (`docs/evaluation/`)**:
   Independent quality assessments, empirical reliability benchmarks, token economics, and error analyses across local extraction and retrieval pipelines.

---

## 2. Claim Extraction & Verification Subsystem (B3.x Series)

Empirical evaluations and architectural designs for local LLM-assisted forensic claim extraction from bounded case evidence.

### Architecture
- [B3.8 Architecture Investigation and Implementation Plan](architecture/B38_ARCHITECTURE_AND_IMPLEMENTATION_PLAN.md): Formal architectural specification (v2.3.1) establishing evidence context building, positional partitioning, token budgeting, fail-soft fallback, and atomic run persistence for local `Qwen2.5-1.5B-Instruct` execution.

### Evaluation
- [B3.7 Extraction Quality and Reliability Evaluation Report](evaluation/B37_EXTRACTION_QUALITY_EVALUATION.md): Independent empirical evaluation of atomic claim extraction reliability, structured-output syntax adherence, groundedness metrics, and CPU runtime performance.

---

## 3. Indian Legal Provision Mapping Subsystem (B4.3 Series)

The Indian Legal Provision Mapping Subsystem correlates forensic indicators with canonical Indian statutory provisions (Bharatiya Nyaya Sanhita, Bharatiya Sakshya Adhiniyam, and Information Technology Act).

### Architecture
- [B4.3.1-R Legal Architecture Corrections & Implementation Blueprint](architecture/B431R_LEGAL_ARCHITECTURE_AND_IMPLEMENTATION_BLUEPRINT.md): 4-pillar hybrid legal mapping architecture covering statutory hierarchy, chronological applicability, and retrieval boundaries.
- [B4.3.4 Hybrid Legal Retrieval Architecture Specification](architecture/B434_HYBRID_LEGAL_RETRIEVAL_ARCHITECTURE.md): Authoritative architectural blueprint covering exact citation lookup, standalone FTS5 lexical discovery, dense vector retrieval, Reciprocal Rank Fusion (RRF $k=60$), cross-encoder reranking, and temporal status assessment.
- [B4.3.5 Legal API Integration Specification](architecture/B435_LEGAL_API_INTEGRATION_SPECIFICATION.md): Authoritative architectural contract and API endpoints for legal exact citation resolution, hybrid discovery, temporal status gating, and case-scoped legal mapping.

### Implementation Milestone Reports

#### Foundations (`docs/implementation/`)
- [B4.3.2 Curated Statutory Corpus & Versioned Ingestion Implementation Report](implementation/B432_STATUTORY_CORPUS_IMPLEMENTATION_REPORT.md): Source-verified 8-provision statutory corpus with SHA-256 provenance hashes, idempotent database importer, enhanced relational schema, and temporal versioning metadata.
- [B4.3.3 Local LLM Provider Implementation Report](implementation/B433_LOCAL_LLM_PROVIDER_IMPLEMENTATION_REPORT.md): Offline `LlamaCppProvider` integration, deterministic `FakeLLMProvider` double, local model artifact verification, and end-to-end FastAPI integration.

#### Milestone B4.3.4 — Hybrid Legal Retrieval Engine (`docs/implementation/B4.3.4/`)
- [B4.3.4.1 Legal Retrieval Foundations Report](implementation/B4.3.4/B4341_LEGAL_RETRIEVAL_FOUNDATIONS_REPORT.md): Relational legal knowledge base (`legal_kb.db`), idempotent corpus importer, standalone FTS5 virtual table, transactional synchronization, and CTE set-difference parity checks.
- [B4.3.4.2 Lexical & Exact Citation Retrieval Report](implementation/B4.3.4/B4342_LEXICAL_EXACT_RETRIEVAL_REPORT.md): Deterministic parameterized SQL citation resolution, alias normalization, FTS5 lexical queries, temporal chronology assessment, and structural separation of exact matches from discovery candidates.
- [B4.3.4.3 Hybrid Legal Retrieval Engine Report](implementation/B4.3.4/B4343_HYBRID_RETRIEVAL_IMPLEMENTATION_REPORT.md): Offline global ChromaDB vector store, closed-set indexing of curated provisions, cosine similarity semantics, RRF candidate fusion, and cross-encoder reranking.
- [B4.3.4.4 Temporal & Version Gating Implementation Report](implementation/B4.3.4/B4344_TEMPORAL_VERSION_GATING_IMPLEMENTATION_REPORT.md): Deterministic statutory chronology assessment, six-state temporal classification, transitional boundary handling (ULQ-001/ULQ-002), exact date boundaries, and factual explanation reporting.
- [B4.3.4.4-R Temporal Correction Review Report](implementation/B4.3.4/B4344_TEMPORAL_CORRECTION_REVIEW_REPORT.md): In-depth review report detailing the targeted corrections to the temporal gating engine: historical judicial invalidation reference-date sensitivity, BNSS s. 531(2)(a) contradictory transitional input handling, ISO calendar validation, and two-judge bench corrections.
- [B4.3.4.5 Legal Hybrid Retrieval Validation & Evaluation Implementation Report](implementation/B4.3.4/B4345_LEGAL_RETRIEVAL_VALIDATION_EVALUATION_IMPLEMENTATION_REPORT.md): Reproducible validation and evaluation framework for Indian statutory retrieval, 25-query grounded benchmark dataset, multi-stage retrieval metrics (Recall, Precision, MRR, nDCG), exact citation isolation verification, degraded-mode resilience analysis, and automated Markdown/JSON reporting.
- [B4.3.4.5-R Legal Hybrid Retrieval Evaluation Review Report](implementation/B4.3.4/B4345_EVALUATION_CORRECTION_REVIEW_REPORT.md): Independent review corrections establishing strict metric separation between exact citation lookup and discovery ranking, ground-truth benchmark adjustments (EVAL-Q15/EVAL-Q17), candidate deduplication IR guarantees, denominator semantics for out-of-corpus specificity, Pydantic extra='forbid' validation, and hermetic test-double disclosures.
- [B4.3.4.5-R Final Independent Verification Report](implementation/B4.3.4/B4345_FINAL_VERIFICATION_REPORT.md): Final source-level verification resolving semantic-stage metrics, hybrid vs lexical performance factors, no-match specificity sample counting, implementation contracts, and report consistency.

#### Milestone B4.3.5 — Legal Backend API Integration (`docs/implementation/B4.3.5/`)
- [B4.3.5.1 Legal Exact Citation API Implementation Report](implementation/B4.3.5/B4351_LEGAL_EXACT_CITATION_API_IMPLEMENTATION_REPORT.md): Deterministic legal exact citation resolution API, query parameter normalization, temporal status evaluation, and zero-match handling.
- [B4.3.5.2 Legal Discovery & Temporal API Implementation Report](implementation/B4.3.5/B4352_LEGAL_DISCOVERY_AND_TEMPORAL_API_IMPLEMENTATION_REPORT.md): Hybrid legal provision discovery, FTS5 lexical and semantic vector retrieval with RRF fusion, cross-encoder reranking, and global provision details.
- [B4.3.5.3 Case Legal Mapping Implementation Report](implementation/B4.3.5/B4353_CASE_LEGAL_MAPPING_IMPLEMENTATION_REPORT.md): Case-scoped statutory provision mapping, element evaluation updates, bidirectional evidence linking, and case legal status summary.

#### Milestone B4.3.5.4 — Legal Frontend Integration (`docs/implementation/B4.3.5.4/`)
- [B4.3.5.4 Legal Frontend Integration Audit](implementation/B4.3.5.4/B4354_LEGAL_FRONTEND_INTEGRATION_AUDIT.md): Comprehensive read-only audit and backend contract reconciliation across all 12 legal endpoints.
- [B4.3.5.4 Phase 2 Step 1 Implementation Report](implementation/B4.3.5.4/B4354_PHASE2_STEP1_IMPLEMENTATION_REPORT.md): API client foundation enhancements, query parameter serialization, custom header support, and HTTP error normalization.
- [B4.3.5.4 Phase 2 Step 2 Implementation Report](implementation/B4.3.5.4/B4354_PHASE2_STEP2_IMPLEMENTATION_REPORT.md): Centralized legal service layer, TypeScript models, examiner identity propagation, and hermetic unit test suite.
- [B4.3.5.4 Phase 2 Step 3 Implementation Report](implementation/B4.3.5.4/B4354_PHASE2_STEP3_IMPLEMENTATION_REPORT.md): Specialized accessible UI components for provision search, element assessment, evidence linking, and confirmation dialogs.
- [B4.3.5.4 Phase 2 Step 4 Implementation Report](implementation/B4.3.5.4/B4354_PHASE2_STEP4_IMPLEMENTATION_REPORT.md): Full LegalPage integration connecting active case context to the 12 typed backend endpoints, end-to-end integration tests, and fixture compatibility.

### Evaluation
- [B4.3.4.5 Legal Hybrid Retrieval Evaluation Report](evaluation/LEGAL_RETRIEVAL_EVALUATION_REPORT.md): Empirical benchmark report evaluating exact citation resolution, lexical search, dense vector retrieval, and cross-encoder reranking.

### Engineering & Hardening Notes

#### Legal Module Audit (`engineering-notes/legal-module/`)
- [B4.3.1 Legal Module Read-Only Audit Report](engineering-notes/legal-module/B431_LEGAL_MODULE_READ_ONLY_AUDIT.md): Comprehensive inventory of pre-existing schemas, statutory fixtures, retrieval services, and architectural deficiencies prior to Phase B4.3.

#### Legal Retrieval Hardening (`engineering-notes/legal-retrieval/`)
- [B4.3.4.3-R Hybrid Retrieval Integrity Report](engineering-notes/legal-retrieval/B4343R_HYBRID_RETRIEVAL_INTEGRITY_REPORT.md): Reranker output validation, NaN/Inf score protection, single-channel RRF consistency, and rank preservation.
- [B4.3.4.3-R2 Atomic Vector Index Activation Report](engineering-notes/legal-retrieval/B4343R2_ATOMIC_INDEX_ACTIVATION_REPORT.md): Safe blue-green staging collection pattern and atomic pointer file swap (`active_index.json`).
- [B4.3.4.3-R3 Post-Activation Rollback & Pointer Durability Report](engineering-notes/legal-retrieval/B4343R3_POST_ACTIVATION_ROLLBACK_REPORT.md): Pre-activation pointer capture, post-swap rollback protocol, `os.fsync()` directory flushing, and fail-safe preservation.
- [B4.3.4.3-R4 Strict Durable Active-Pointer Resolution Report](engineering-notes/legal-retrieval/B4343R4_STRICT_POINTER_RESOLUTION_REPORT.md): Elimination of silent legacy fallback when pointer exists, introducing `ActiveIndexCollectionMissingError`.
- [B4.3.4.3-R4 Chroma Exception Classification Correction Report](engineering-notes/legal-retrieval/B4343R4_EXCEPTION_CLASSIFICATION_CORRECTION_REPORT.md): Distinguishing confirmed collection absence from Chroma storage/client errors in `get_active_collection_name()`, `_get_collection()`, and legacy fallback.
- [B4.3.4.3-R4 Final Strict Chroma Not-Found Classification Report](engineering-notes/legal-retrieval/B4343R4_FINAL_EXCEPTION_CLASSIFICATION_REPORT.md): Authoritative binding to ChromaDB 1.5.9 `NotFoundError`, eliminating generic substring matching.

---

## 4. Core System Specifications

- [Product Requirements Document (PRD v1.1)](PRD.md): Product scope, user personas, functional requirements, and technical constraints.
- [System Architecture Specification](ARCHITECTURE.md): High-level system architecture, component topology, privacy gateway, and security model.
- [Backend Architecture & API Specification](BACKEND.md): Python / FastAPI application backend architecture, package topology, database isolation model, and REST API endpoints.
- [Database Schema Design](DATABASE.md): Per-case relational schema, SQLCipher configuration, entity relationships, and migrations.
- [UI / UX Design System](DESIGN_SYSTEM.md): Forensic visual design language, accessibility standards, and investigative component hierarchy.
- [Forensic Log Parsers Specification](PARSERS.md): Pluggable parser architecture, byte-offset tracking, and evidence persistence.
- [Evidence Retrieval Specification](RETRIEVAL.md): Per-case hybrid evidence retrieval and semantic search design.
- [Local LLM Pipeline Completion Report](LLM_PIPELINE_COMPLETION_REPORT.md): Local quantized inference (`llama.cpp`), GBNF grammar constraints, and verification pipeline.
