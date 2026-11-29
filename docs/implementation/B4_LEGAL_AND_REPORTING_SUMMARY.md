# Milestone B4 Summary — Legal Provision Mapping, Timeline & Reporting

**Scope:** B4.3 Indian Legal Provision Mapping (B4.3.1–B4.3.5.4), B4.4 Timeline Reconstruction & Investigation Reporting

## Key Deliverables
- **Curated Statutory Corpus (`backend/app/legal/`):** Source-verified 8-provision SQLite knowledge base (`data/legal/legal_kb.db`) spanning BSA 2023, IT Act 2000, and IEA 1872 with SHA-256 provenance and standalone FTS5 indexing.
- **Hybrid Legal Retrieval & Temporal Gating:** Exact parameterized SQL citation resolution (`exclude_exact_from_discovery=True`), FTS5 lexical discovery, ChromaDB dense vectors + RRF ($k=60$) + cross-encoder reranking, and 6-state statutory chronology assessment.
- **Legal API & Frontend Integration (`LegalPage.tsx`):** 12 case-scoped endpoints for exact resolution, discovery, temporal gating, provision mapping, element evaluation, and bidirectional evidence linking.
- **Timeline & Verifiable Reports (`TimelinePage.tsx`, `ReportsPage.tsx`):** Chronological ASC/DESC timeline reconstruction with evidence filtering, plus deterministic HTML/Markdown/JSON investigation reports and BSA Section 63(4) watermarked `DRAFT` certificate templates.
