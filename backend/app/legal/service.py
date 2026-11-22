"""
ForensicLens Legal Knowledge Base API Service Layer.

Provides focused, read-only statutory lookup, exact citation resolution,
and provision listing over the global legal knowledge base.

Guarantees:
- Uses parameterized SQL exclusively (zero string interpolation).
- Treats the global legal knowledge base as strictly read-only.
- Never mutates the statutory corpus during request handling.
- Reuses the existing exact citation parsing and temporal assessment logic.
- Distinguishes RESOLVED, AMBIGUOUS, and UNRESOLVED citation outcomes.
- Provides dependency injection hooks for hermetic test fixture overrides.
"""

from __future__ import annotations

import logging
from pathlib import Path
import re
import sqlite3
from typing import List, Optional

from app.config import get_legal_kb_path
from app.legal.models import (
    CitationResolutionOutcome,
    CitationResolveResponse,
    LegalElementResult,
    LegalProvisionDetailResponse,
    LegalProvisionListItem,
    LegalProvisionListResponse,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
    ResolvedProvisionMetadata,
    TemporalAssessmentRequest,
    TemporalAssessmentResponse,
)
from app.legal.retrieval import (
    ACT_ALIAS_REGISTRY,
    LegalRetrievalService,
    _SECTION_REGEX,
    assess_temporal_details,
    parse_citation,
)
from app.legal.schema import get_legal_kb_connection
from app.retrieval.embeddings import BaseEmbeddingModel
from app.retrieval.reranker import BaseReranker

logger = logging.getLogger(__name__)

# Valid statutory statuses and classifications for filter validation
VALID_LEGAL_STATUSES = {"IN_FORCE", "REPEALED", "STRUCK_DOWN", "SUPERSEDED"}
VALID_CLASSIFICATIONS = {
    "SUBSTANTIVE",
    "SUBSTANTIVE_CRIMINAL",
    "CIVIL_LIABILITY",
    "EVIDENTIARY",
    "PROCEDURAL",
    "REGULATORY",
}


class LegalService:
    """
    Service layer for querying the global Indian statutory legal knowledge base.
    """

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        chroma_dir: Optional[str | Path] = None,
        embedding_model: Optional[BaseEmbeddingModel] = None,
        reranker: Optional[BaseReranker] = None,
        retrieval_service: Optional[LegalRetrievalService] = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else None
        self._chroma_dir = Path(chroma_dir) if chroma_dir else None
        self._embedding_model = embedding_model
        self._reranker = reranker
        self._retrieval_service = retrieval_service

    @property
    def db_path(self) -> Path:
        return self._db_path or get_legal_kb_path()

    @property
    def retrieval_service(self) -> LegalRetrievalService:
        if self._retrieval_service is None:
            self._retrieval_service = LegalRetrievalService(
                db_path=self.db_path,
                chroma_dir=self._chroma_dir,
                embedding_model=self._embedding_model,
                reranker=self._reranker,
            )
        return self._retrieval_service

    def get_connection(self) -> sqlite3.Connection:
        """
        Open a read-only SQLite connection to the configured legal knowledge base.
        Raises FileNotFoundError if database does not exist.
        """
        path = self.db_path
        if not path.is_file():
            raise FileNotFoundError(f"Legal knowledge base database not found at {path}")
        return get_legal_kb_connection(path, read_only=True)

    def resolve_citation(
        self,
        raw_query: str,
        conn: Optional[sqlite3.Connection] = None,
    ) -> CitationResolveResponse:
        """
        Resolve a statutory citation string to its canonical provision.

        Outcomes:
        - RESOLVED: Exact unambiguous citation matching a curated provision.
        - AMBIGUOUS: Section found without Act specification or matching multiple Acts.
        - UNRESOLVED: Citation not recognized or section does not exist in the specified Act.
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row
            query_str = (raw_query or "").strip()

            # 1. Parse citation using the existing legal engine parser
            meta, canonical_act, matched_sec = parse_citation(query_str, conn=conn)

            # 2. Extract subsection if present (e.g., "Section 63(4)" -> subsection "4")
            matched_subsection: Optional[str] = None
            sec_matches = list(_SECTION_REGEX.finditer(query_str.lower()))
            if sec_matches and sec_matches[0].group(2):
                matched_subsection = sec_matches[0].group(2)

            # 3. Handle ambiguous citations (never guess)
            if meta.is_ambiguous:
                candidates = meta.ambiguity_candidates
                # If ambiguity candidates were not populated via conn, attempt lookup
                if not candidates and matched_sec:
                    rows = conn.execute(
                        "SELECT legal_id, act, section FROM legal_provisions WHERE section = ? ORDER BY legal_id ASC",
                        (matched_sec,),
                    ).fetchall()
                    candidates = [f"{r['act']} Section {r['section']} ({r['legal_id']})" for r in rows]

                return CitationResolveResponse(
                    raw_query=query_str,
                    outcome=CitationResolutionOutcome.AMBIGUOUS,
                    is_exact_match=False,
                    is_ambiguous=True,
                    matched_alias=meta.matched_act_alias,
                    canonical_act=None,
                    matched_section=meta.matched_section or matched_sec,
                    matched_subsection=matched_subsection,
                    ambiguity_candidates=candidates,
                    resolved_provision=None,
                    explanation=(
                        f"Citation is ambiguous: Section {meta.matched_section or matched_sec} "
                        f"requires an explicit Act specification. Potential candidate provisions found: {len(candidates)}."
                    ),
                )

            # 4. Handle non-matches or missing components
            if not meta.is_exact_match or not canonical_act or not matched_sec:
                return CitationResolveResponse(
                    raw_query=query_str,
                    outcome=CitationResolutionOutcome.UNRESOLVED,
                    is_exact_match=False,
                    is_ambiguous=False,
                    matched_alias=meta.matched_act_alias,
                    canonical_act=canonical_act,
                    matched_section=matched_sec,
                    matched_subsection=matched_subsection,
                    ambiguity_candidates=[],
                    resolved_provision=None,
                    explanation=f"No unambiguous statutory provision citation could be resolved from '{query_str}'.",
                )

            # 5. Execute parameterized SQL query for exact Act and Section
            query_sql = """
            SELECT
                p.legal_id, p.act, p.section, p.title, p.text, p.status, p.classification,
                p.effective_from, p.effective_to, p.statutory_version, p.corpus_version,
                p.enactment_date, p.commencement_notification,
                p.source_uri, p.source_hash, p.source_doc_id, p.superseded_by_legal_id,
                s.title AS source_title, s.document_sha256 AS source_document_sha256
            FROM legal_provisions p
            LEFT JOIN source_documents s ON p.source_doc_id = s.source_doc_id
            WHERE p.act = ? AND p.section = ?;
            """
            row = conn.execute(query_sql, (canonical_act, matched_sec)).fetchone()

            if not row:
                return CitationResolveResponse(
                    raw_query=query_str,
                    outcome=CitationResolutionOutcome.UNRESOLVED,
                    is_exact_match=False,
                    is_ambiguous=False,
                    matched_alias=meta.matched_act_alias,
                    canonical_act=canonical_act,
                    matched_section=matched_sec,
                    matched_subsection=matched_subsection,
                    ambiguity_candidates=[],
                    resolved_provision=None,
                    explanation=f"Section {matched_sec} of '{canonical_act}' was not found in the curated statutory corpus.",
                )

            # 6. Fetch decomposed statutory elements
            legal_id = row["legal_id"]
            elem_rows = conn.execute(
                """
                SELECT element_key, description, category, requires_human_judgment, is_observable, ordinal
                FROM legal_elements
                WHERE legal_id = ?
                ORDER BY ordinal ASC;
                """,
                (legal_id,),
            ).fetchall()

            elements = [
                LegalElementResult(
                    element_key=er["element_key"],
                    description=er["description"],
                    category=er["category"] or "ACTUS_REUS",
                    requires_human_judgment=bool(er["requires_human_judgment"]),
                    is_observable=bool(er["is_observable"]),
                    ordinal=er["ordinal"],
                )
                for er in elem_rows
            ]

            # 7. Evaluate judicial invalidation and transitional savings metadata
            judicial_status = "STRUCK_DOWN" if row["status"] == "STRUCK_DOWN" else "VALID"
            judicial_note = None
            if legal_id == "LEG-ITACT-SEC-66A" or row["status"] == "STRUCK_DOWN":
                judicial_note = (
                    "Judicially invalidated by Supreme Court in Shreya Singhal v. Union of India "
                    "(2015) 5 SCC 1 on 2015-03-24."
                )

            savings_note = None
            if legal_id == "LEG-IEA-SEC-65B":
                savings_note = "Subject to transitional savings under BSA Section 170. See ULQ-001."
            elif legal_id == "LEG-BSA-SEC-63":
                savings_note = "Transitional certificate requirements subject to judicial interpretation. See ULQ-001."

            resolved_prov = ResolvedProvisionMetadata(
                legal_id=legal_id,
                act_name=row["act"],
                act=row["act"],
                section_number=row["section"],
                section=row["section"],
                matched_section=matched_sec,
                matched_subsection=matched_subsection,
                matched_alias=meta.matched_act_alias or canonical_act,
                canonical_act=canonical_act,
                title=row["title"] or "",
                text=row["text"],
                status=row["status"],
                classification=row["classification"] or "SUBSTANTIVE",
                effective_from=row["effective_from"],
                effective_to=row["effective_to"],
                statutory_version=row["statutory_version"] or "1.0",
                corpus_version=row["corpus_version"] or "2026.1.0",
                enactment_date=row["enactment_date"],
                commencement_notification=row["commencement_notification"],
                source_uri=row["source_uri"],
                source_hash=row["source_hash"],
                source_doc_id=row["source_doc_id"],
                source_title=row["source_title"],
                source_document_sha256=row["source_document_sha256"],
                superseded_by_legal_id=row["superseded_by_legal_id"],
                elements=elements,
                judicial_status=judicial_status,
                judicial_invalidation_note=judicial_note,
                savings_provisions_note=savings_note,
            )

            return CitationResolveResponse(
                raw_query=query_str,
                outcome=CitationResolutionOutcome.RESOLVED,
                is_exact_match=True,
                is_ambiguous=False,
                matched_alias=meta.matched_act_alias,
                canonical_act=canonical_act,
                matched_section=matched_sec,
                matched_subsection=matched_subsection,
                ambiguity_candidates=[],
                resolved_provision=resolved_prov,
                explanation=f"Successfully resolved to {row['act']} Section {row['section']} ({legal_id}).",
            )
        finally:
            if close_conn:
                conn.close()

    def list_provisions(
        self,
        act: Optional[str] = None,
        status: Optional[str] = None,
        classification: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        conn: Optional[sqlite3.Connection] = None,
    ) -> LegalProvisionListResponse:
        """
        List curated legal provisions with deterministic ordering and optional filters.
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row

            conditions: list[str] = []
            params: list[object] = []

            # 1. Act filter (resolve alias if user passed shorthand, e.g. "BSA" or "IT Act")
            if act and act.strip():
                clean_act = act.strip()
                canonical = ACT_ALIAS_REGISTRY.get(clean_act.lower())
                if canonical:
                    conditions.append("act = ?")
                    params.append(canonical)
                else:
                    conditions.append("(act = ? OR act LIKE ?)")
                    params.extend([clean_act, f"%{clean_act}%"])

            # 2. Status filter
            if status and status.strip():
                clean_status = status.strip().upper()
                if clean_status not in VALID_LEGAL_STATUSES:
                    raise ValueError(
                        f"Invalid status '{status}'. Valid statuses: {sorted(list(VALID_LEGAL_STATUSES))}"
                    )
                conditions.append("status = ?")
                params.append(clean_status)

            # 3. Classification filter
            if classification and classification.strip():
                clean_class = classification.strip().upper()
                if clean_class not in VALID_CLASSIFICATIONS:
                    raise ValueError(
                        f"Invalid classification '{classification}'. Valid classifications: {sorted(list(VALID_CLASSIFICATIONS))}"
                    )
                conditions.append("classification = ?")
                params.append(clean_class)

            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

            # Count total
            count_sql = f"SELECT COUNT(*) FROM legal_provisions {where_clause};"
            total = conn.execute(count_sql, params).fetchone()[0]

            # Query items with deterministic order
            query_sql = f"""
            SELECT
                p.legal_id, p.act, p.section, p.title, p.status, p.classification,
                p.effective_from, p.effective_to, p.statutory_version, p.corpus_version,
                p.source_uri, p.source_hash, p.superseded_by_legal_id,
                (SELECT COUNT(*) FROM legal_elements e WHERE e.legal_id = p.legal_id) AS elements_count
            FROM legal_provisions p
            {where_clause}
            ORDER BY p.act ASC, p.section ASC, p.legal_id ASC
            LIMIT ? OFFSET ?;
            """
            select_params = list(params) + [limit, offset]
            rows = conn.execute(query_sql, select_params).fetchall()

            provisions = [
                LegalProvisionListItem(
                    legal_id=r["legal_id"],
                    act=r["act"],
                    section=r["section"],
                    title=r["title"] or "",
                    status=r["status"],
                    classification=r["classification"] or "SUBSTANTIVE",
                    effective_from=r["effective_from"],
                    effective_to=r["effective_to"],
                    statutory_version=r["statutory_version"] or "1.0",
                    corpus_version=r["corpus_version"] or "2026.1.0",
                    elements_count=r["elements_count"],
                    source_uri=r["source_uri"],
                    source_hash=r["source_hash"],
                    superseded_by_legal_id=r["superseded_by_legal_id"],
                )
                for r in rows
            ]

            return LegalProvisionListResponse(
                total=total,
                limit=limit,
                offset=offset,
                provisions=provisions,
            )
        finally:
            if close_conn:
                conn.close()

    def get_provision_details(
        self,
        legal_id: str,
        conn: Optional[sqlite3.Connection] = None,
    ) -> Optional[LegalProvisionDetailResponse]:
        """
        Retrieve complete statutory text, structured elements, and provenance for a provision.
        Returns None if provision is not found.
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row

            query_sql = """
            SELECT
                p.legal_id, p.act, p.section, p.title, p.text, p.status, p.classification,
                p.effective_from, p.effective_to, p.statutory_version, p.corpus_version,
                p.enactment_date, p.commencement_notification,
                p.source_uri, p.source_hash, p.source_doc_id, p.superseded_by_legal_id,
                s.title AS source_title, s.document_sha256 AS source_document_sha256
            FROM legal_provisions p
            LEFT JOIN source_documents s ON p.source_doc_id = s.source_doc_id
            WHERE p.legal_id = ?;
            """
            row = conn.execute(query_sql, (legal_id,)).fetchone()
            if not row:
                return None

            elem_rows = conn.execute(
                """
                SELECT element_key, description, category, requires_human_judgment, is_observable, ordinal
                FROM legal_elements
                WHERE legal_id = ?
                ORDER BY ordinal ASC;
                """,
                (legal_id,),
            ).fetchall()

            elements = [
                LegalElementResult(
                    element_key=er["element_key"],
                    description=er["description"],
                    category=er["category"] or "ACTUS_REUS",
                    requires_human_judgment=bool(er["requires_human_judgment"]),
                    is_observable=bool(er["is_observable"]),
                    ordinal=er["ordinal"],
                )
                for er in elem_rows
            ]

            judicial_status = "STRUCK_DOWN" if row["status"] == "STRUCK_DOWN" else "VALID"
            judicial_note = None
            if legal_id == "LEG-ITACT-SEC-66A" or row["status"] == "STRUCK_DOWN":
                judicial_note = (
                    "Judicially invalidated by Supreme Court in Shreya Singhal v. Union of India "
                    "(2015) 5 SCC 1 on 2015-03-24."
                )

            savings_note = None
            if legal_id == "LEG-IEA-SEC-65B":
                savings_note = "Subject to transitional savings under BSA Section 170. See ULQ-001."
            elif legal_id == "LEG-BSA-SEC-63":
                savings_note = "Transitional certificate requirements subject to judicial interpretation. See ULQ-001."

            return LegalProvisionDetailResponse(
                legal_id=row["legal_id"],
                act=row["act"],
                section=row["section"],
                title=row["title"] or "",
                text=row["text"],
                status=row["status"],
                classification=row["classification"] or "SUBSTANTIVE",
                statutory_version=row["statutory_version"] or "1.0",
                corpus_version=row["corpus_version"] or "2026.1.0",
                effective_from=row["effective_from"],
                effective_to=row["effective_to"],
                enactment_date=row["enactment_date"],
                commencement_notification=row["commencement_notification"],
                source_uri=row["source_uri"],
                source_hash=row["source_hash"],
                source_doc_id=row["source_doc_id"],
                source_title=row["source_title"],
                source_document_sha256=row["source_document_sha256"],
                superseded_by_legal_id=row["superseded_by_legal_id"],
                judicial_status=judicial_status,
                judicial_invalidation_note=judicial_note,
                savings_provisions_note=savings_note,
                elements=elements,
            )
        finally:
            if close_conn:
                conn.close()

    def search(
        self,
        request: LegalRetrievalRequest,
        conn: Optional[sqlite3.Connection] = None,
    ) -> LegalRetrievalResponse:
        """
        Execute full statutory discovery combining exact citation lookup,
        SQLite FTS5 lexical discovery, dense semantic vector retrieval,
        RRF fusion, and cross-encoder reranking.
        """
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Legal knowledge base database not found at {self.db_path}")
        return self.retrieval_service.retrieve(request=request, conn=conn)

    def assess_temporal(
        self,
        request: TemporalAssessmentRequest,
        conn: Optional[sqlite3.Connection] = None,
    ) -> TemporalAssessmentResponse:
        """
        Perform standalone statutory chronology assessment for a specific legal_id
        against supplied proceeding/conduct dates and transitional facts.
        Raises KeyError if legal_id is not found in the curated corpus.
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT legal_id, act, section, title, status, effective_from, effective_to, superseded_by_legal_id
                FROM legal_provisions
                WHERE legal_id = ?;
                """,
                (request.legal_id,),
            ).fetchone()

            if not row:
                raise KeyError(f"Legal provision '{request.legal_id}' not found in the curated knowledge base.")

            detail = assess_temporal_details(
                status=row["status"],
                effective_from=row["effective_from"],
                effective_to=row["effective_to"],
                conduct_date=request.conduct_date,
                proceeding_date=request.proceeding_date,
                proceeding_institution_date=request.proceeding_institution_date,
                pending_at_commencement=request.pending_at_commencement,
                proceeding_type=request.proceeding_type,
                evidentiary_context=request.evidentiary_context,
                legal_id=row["legal_id"],
                superseded_by_legal_id=row["superseded_by_legal_id"],
            )

            judicial_status = "STRUCK_DOWN" if row["status"] == "STRUCK_DOWN" else "VALID"
            judicial_note = None
            if row["legal_id"] == "LEG-ITACT-SEC-66A" or row["status"] == "STRUCK_DOWN":
                judicial_note = (
                    "Judicially invalidated by Supreme Court in Shreya Singhal v. Union of India "
                    "(2015) 5 SCC 1 on 2015-03-24."
                )

            savings_note = None
            if row["legal_id"] == "LEG-IEA-SEC-65B":
                savings_note = "Subject to transitional savings under BSA Section 170. See ULQ-001."
            elif row["legal_id"] == "LEG-BSA-SEC-63":
                savings_note = "Transitional certificate requirements subject to judicial interpretation. See ULQ-001."

            return TemporalAssessmentResponse(
                legal_id=row["legal_id"],
                status=detail.status,
                explanation=detail.explanation,
                unresolved_facts=detail.unresolved_facts,
                judicial_status=judicial_status,
                judicial_invalidation_note=judicial_note,
                savings_provisions_note=savings_note,
                disclaimer=(
                    "Statutory chronology assessment only. Does not determine legal applicability, "
                    "evidentiary admissibility, or the outcome of any case."
                ),
            )
        finally:
            if close_conn:
                conn.close()
