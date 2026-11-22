"""
ForensicLens Legal Retrieval Service.

Provides deterministic exact-citation lookup, SQLite FTS5 lexical discovery,
dense semantic vector retrieval, Reciprocal Rank Fusion (RRF), and cross-encoder reranking
over canonical Indian statutory provisions in the global legal knowledge base.

Key Architectural Guarantees:
1. Deterministic parameterized SQL lookup for exact citations (no string interpolation).
2. Clean separation between exact citation matches and discovery candidates.
3. Score independence: exact matches carry zero lexical, semantic, RRF, or reranking scores.
4. Robust query sanitization supporting empty, malformed, and special-operator queries safely.
5. Explicit ambiguity detection (no silent guessing).
6. Global legal ChromaDB collection isolation with strict manifest validation.
7. Closed-set legal ID validation (unknown/fabricated IDs are strictly discarded).
8. Reciprocal Rank Fusion (k=60) with consistent single-channel and multi-channel scoring.
9. Cross-encoder reranking with strict output length/finite score validation and distinct reranker_rank.
10. Transparent degraded-mode reporting distinguishing unbuilt, absent, malformed, and incompatible manifests.
11. Full statutory version, provenance, and historical preservation without cloud fallback.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import math
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

from app.config import DEFAULT_RRF_K, get_legal_chroma_dir, get_legal_kb_path
from app.legal.models import (
    CitationMatchMetadata,
    EvidentiaryContext,
    ExactCitationMatchResult,
    LegalCandidateResult,
    LegalElementResult,
    LegalRetrievalRequest,
    LegalRetrievalResponse,
    ProceedingType,
    TemporalAssessmentStatus,
)
from app.legal.schema import get_legal_kb_connection
from app.legal.vector_store import (
    IncompatibleIndexModelError,
    LegalIndexError,
    LegalIndexNotBuiltError,
    LegalVectorStore,
    ManifestAbsentError,
    ManifestMalformedError,
)
from app.retrieval.embeddings import (
    BaseEmbeddingModel,
    LocalBGEEmbeddingModel,
    ModelNotReadyError,
)
from app.retrieval.reranker import (
    BaseReranker,
    LocalCrossEncoderReranker,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Canonical Act Alias Registry (B4.3.4 Architecture Specification)
# ---------------------------------------------------------------------------

ACT_ALIAS_REGISTRY: dict[str, str] = {
    # Information Technology Act, 2000
    "it act": "Information Technology Act, 2000",
    "itact": "Information Technology Act, 2000",
    "ita": "Information Technology Act, 2000",
    "ita 2000": "Information Technology Act, 2000",
    "it act 2000": "Information Technology Act, 2000",
    "it act, 2000": "Information Technology Act, 2000",
    "information technology act": "Information Technology Act, 2000",
    "information technology act 2000": "Information Technology Act, 2000",
    "information technology act, 2000": "Information Technology Act, 2000",
    # Bharatiya Sakshya Adhiniyam, 2023
    "bsa": "Bharatiya Sakshya Adhiniyam, 2023",
    "bsa 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "bsa, 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya adhiniyam": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya adhiniyam 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "sakshya adhiniyam, 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya adhiniyam": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya adhiniyam 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    "bharatiya sakshya adhiniyam, 2023": "Bharatiya Sakshya Adhiniyam, 2023",
    # Indian Evidence Act, 1872
    "iea": "Indian Evidence Act, 1872",
    "iea 1872": "Indian Evidence Act, 1872",
    "iea, 1872": "Indian Evidence Act, 1872",
    "evidence act": "Indian Evidence Act, 1872",
    "evidence act 1872": "Indian Evidence Act, 1872",
    "evidence act, 1872": "Indian Evidence Act, 1872",
    "indian evidence act": "Indian Evidence Act, 1872",
    "indian evidence act 1872": "Indian Evidence Act, 1872",
    "indian evidence act, 1872": "Indian Evidence Act, 1872",
}

# Pre-sorted aliases by length descending to match more specific variants first
_SORTED_ALIASES: list[str] = sorted(
    ACT_ALIAS_REGISTRY.keys(), key=lambda a: len(a), reverse=True
)

# Regex matching section numbers: e.g. "Section 66C", "s. 43", "sec. 63", "u/s 66A"
_SECTION_REGEX = re.compile(
    r"(?:^|\b)(?:section|sec\.?|s\.?|u/s|u/sec\.?)\s*([0-9]+[a-zA-Z]?)(?:\s*\(([a-zA-Z0-9]+)\))?",
    re.IGNORECASE,
)

# Regex matching direct legal IDs: e.g. "LEG-ITACT-SEC-66C"
_LEGAL_ID_REGEX = re.compile(
    r"\b(LEG-[A-Z]+-SEC-[0-9]+[A-Z]?)\b",
    re.IGNORECASE,
)

# Predefined Unresolved Legal Questions registry
ULQ_REGISTRY: dict[str, str] = {
    "ULQ-001": "Applicability of Section 65B (IEA) vs. Section 63 (BSA) under BSA Section 170 repeal and savings.",
    "ULQ-002": "Scope of BNSS Section 531(2)(a) Savings on Evidentiary Procedures for ongoing investigations.",
    "ULQ-003": "Concurrent Substantive IT Act Liabilities (Civil liability under Section 43 vs Criminal prosecution under Section 66).",
}


# ---------------------------------------------------------------------------
# Query Sanitization & Temporal Helpers
# ---------------------------------------------------------------------------


def sanitize_legal_fts_query(query: str, default_operator: str = "OR") -> str:
    """
    Safely construct an FTS5 MATCH query expression for statutory search.

    Prevents syntax errors from unbalanced quotes, colons, brackets, or operators,
    while preserving search tokens and applying prefix matching. Uses disjunctive
    OR joining with stopword filtering so that multi-word natural queries match
    relevant provisions even if individual words (e.g. 'requirements') are not
    verbatim in the statute.
    """
    if not query or not query.strip():
        return ""

    text = query.strip()

    # Extract user-provided quoted phrases first
    phrase_pattern = re.compile(r'"([^"]+)"')
    phrases = phrase_pattern.findall(text)
    remaining = phrase_pattern.sub(" ", text)

    tokens: list[str] = []

    # Add preserved phrases
    for p in phrases:
        cleaned_phrase = p.strip().replace('"', "")
        if cleaned_phrase:
            tokens.append(f'"{cleaned_phrase}"')

    # Common English grammatical stopwords that add noise in OR searches
    stopwords = {"of", "the", "for", "in", "to", "and", "a", "an", "on", "with", "as", "by", "at"}

    # Tokenize remaining unquoted text
    raw_words = remaining.split()
    for word in raw_words:
        clean = word.strip().strip("'\",;()[]{}<>^~*?!\\")
        if not clean:
            continue

        lowered = clean.lower()
        if lowered in stopwords and len(raw_words) > 2:
            continue

        # If token contains special punctuation (dots, hyphens, slashes)
        # wrap in quotes so FTS5 treats it as a literal token
        if any(c in clean for c in ".:-_@/"):
            escaped = clean.replace('"', '""')
            tokens.append(f'"{escaped}"')
        else:
            # Add prefix match for flexible stem discovery
            tokens.append(f'"{clean}"*')

    if not tokens:
        return ""

    return f" {default_operator} ".join(tokens)


def assess_temporal_status(
    status: str,
    effective_from: Optional[str] = None,
    effective_to: Optional[str] = None,
    conduct_date: Optional[str] = None,
    proceeding_date: Optional[str] = None,
) -> TemporalAssessmentStatus:
    """
    Assess chronological retrieval status for a statutory provision.

    NOTE: This is a factual statutory chronology assessment; it strictly does
    NOT determine legal guilt or judicial applicability.
    """
    if status == "STRUCK_DOWN":
        return TemporalAssessmentStatus.HISTORICAL_STRUCK_DOWN
    if status in ("SUPERSEDED", "REPEALED"):
        return TemporalAssessmentStatus.HISTORICAL_SUPERSEDED

    # For currently in-force provisions:
    if status == "IN_FORCE":
        if not conduct_date and not proceeding_date:
            return TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED

        ref_date = conduct_date or proceeding_date
        if ref_date and effective_from and ref_date < effective_from:
            return TemporalAssessmentStatus.NOT_COMMENCED_ON_DATE

        if ref_date and effective_to and ref_date > effective_to:
            return TemporalAssessmentStatus.HISTORICAL_SUPERSEDED

        return TemporalAssessmentStatus.CURRENT_IN_FORCE

    return TemporalAssessmentStatus.HUMAN_REVIEW_REQUIRED


# ---------------------------------------------------------------------------
# Citation Parsing
# ---------------------------------------------------------------------------


def parse_citation(
    query: str, conn: Optional[sqlite3.Connection] = None
) -> Tuple[CitationMatchMetadata, Optional[str], Optional[str]]:
    """
    Parse citation from raw query text.

    Supports bidirectional citation patterns:
    - Section-before-Act: 'Section 66C IT Act', 's. 43 of Information Technology Act'
    - Act-before-Section: 'IT Act Section 66C', 'BSA Section 63'
    - Direct legal ID: 'LEG-ITACT-SEC-66C'

    Returns:
        (CitationMatchMetadata, matched_canonical_act, matched_section)
    """
    if not query or not query.strip():
        return (
            CitationMatchMetadata(is_exact_match=False, is_ambiguous=False),
            None,
            None,
        )

    normalized = query.strip()
    lowered = normalized.lower()

    # 1. Direct legal_id check
    id_match = _LEGAL_ID_REGEX.search(normalized)
    if id_match:
        direct_id = id_match.group(1).upper()
        if conn:
            row = conn.execute(
                "SELECT act, section FROM legal_provisions WHERE legal_id = ?",
                (direct_id,),
            ).fetchone()
            if row:
                act, sec = row["act"], row["section"]
                meta = CitationMatchMetadata(
                    is_exact_match=True,
                    canonical_act=act,
                    matched_section=sec,
                    is_ambiguous=False,
                    ambiguity_candidates=[],
                )
                return meta, act, sec

    # 2. Extract Act alias if present
    found_alias: Optional[str] = None
    canonical_act: Optional[str] = None

    for alias in _SORTED_ALIASES:
        pattern = r"(?:^|\b)(?:the\s+)?" + re.escape(alias) + r"(?:\b|$)"
        if re.search(pattern, lowered):
            found_alias = alias
            canonical_act = ACT_ALIAS_REGISTRY[alias]
            break

    # 3. Extract Section number if present
    sec_matches = list(_SECTION_REGEX.finditer(lowered))
    matched_section: Optional[str] = None
    if sec_matches:
        sec_m = sec_matches[0]
        matched_section = sec_m.group(1).upper()

    # Case A: Both Act and Section found -> unambiguous exact citation candidate
    if canonical_act and matched_section:
        meta = CitationMatchMetadata(
            is_exact_match=True,
            matched_act_alias=found_alias,
            canonical_act=canonical_act,
            matched_section=matched_section,
            is_ambiguous=False,
            ambiguity_candidates=[],
        )
        return meta, canonical_act, matched_section

    # Case B: Section found, but Act is missing -> ambiguous citation
    if matched_section and not canonical_act:
        ambiguity_candidates: list[str] = []
        if conn:
            try:
                rows = conn.execute(
                    "SELECT legal_id, act, section FROM legal_provisions WHERE section = ? ORDER BY legal_id ASC",
                    (matched_section,),
                ).fetchall()
                for r in rows:
                    ambiguity_candidates.append(
                        f"{r['act']} Section {r['section']} ({r['legal_id']})"
                    )
            except Exception as e:
                logger.debug("Ambiguity lookup failed: %s", e)

        meta = CitationMatchMetadata(
            is_exact_match=False,
            matched_section=matched_section,
            is_ambiguous=True,
            ambiguity_candidates=ambiguity_candidates,
        )
        return meta, None, matched_section

    # Case C: Act found, but Section missing -> not a specific provision citation
    if canonical_act and not matched_section:
        meta = CitationMatchMetadata(
            is_exact_match=False,
            matched_act_alias=found_alias,
            canonical_act=canonical_act,
            matched_section=None,
            is_ambiguous=False,
            ambiguity_candidates=[],
        )
        return meta, canonical_act, None

    # Case D: No citation detected
    meta = CitationMatchMetadata(
        is_exact_match=False,
        is_ambiguous=False,
        ambiguity_candidates=[],
    )
    return meta, None, None


# ---------------------------------------------------------------------------
# LegalRetrievalService Implementation
# ---------------------------------------------------------------------------


class LegalRetrievalService:
    """
    Hybrid legal retrieval service combining deterministic citation lookup,
    SQLite FTS5 lexical discovery, dense ChromaDB semantic search, RRF fusion,
    and cross-encoder reranking.
    """

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        chroma_dir: Optional[str | Path] = None,
        embedding_model: Optional[BaseEmbeddingModel] = None,
        reranker: Optional[BaseReranker] = None,
    ) -> None:
        """
        Initialize the legal retrieval service with optional dependency injection.

        Args:
            db_path: Path to the global legal knowledge base SQLite file.
                     Defaults to get_legal_kb_path().
            chroma_dir: Directory for persistent legal ChromaDB storage.
                        Defaults to get_legal_chroma_dir().
            embedding_model: Embedding model implementing BaseEmbeddingModel.
            reranker: Cross-encoder reranker implementing BaseReranker.
        """
        self.db_path = Path(db_path) if db_path else get_legal_kb_path()
        self.chroma_dir = Path(chroma_dir) if chroma_dir else get_legal_chroma_dir()
        self._embedding_model = embedding_model or LocalBGEEmbeddingModel(offline=True)
        self._reranker = reranker or LocalCrossEncoderReranker(offline=True)
        self.vector_store = LegalVectorStore(
            chroma_dir=self.chroma_dir,
            embedding_model=self._embedding_model,
        )

    def get_connection(self) -> sqlite3.Connection:
        """Open a read-only connection to the legal knowledge base."""
        return get_legal_kb_connection(self.db_path, read_only=True)

    def lookup_exact_citation(
        self,
        canonical_act: str,
        section: str,
        matched_alias: str,
        conn: Optional[sqlite3.Connection] = None,
    ) -> List[ExactCitationMatchResult]:
        """
        Execute deterministic, parameterized SQL lookup for an exact citation.

        Guarantees:
        - Never uses SQL string interpolation for user input.
        - Preserves historical versions (superseded and struck-down law).
        - Returns ExactCitationMatchResult carrying ZERO similarity or ranking scores.
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row
            query = """
            SELECT
                legal_id, act, section, title, text, status, classification,
                effective_from, effective_to, statutory_version, corpus_version,
                source_uri, source_hash, source_doc_id, superseded_by_legal_id
            FROM legal_provisions
            WHERE act = ? AND section = ?;
            """
            rows = conn.execute(query, (canonical_act, section)).fetchall()

            matches: list[ExactCitationMatchResult] = []
            for r in rows:
                matches.append(
                    ExactCitationMatchResult(
                        legal_id=r["legal_id"],
                        act_name=r["act"],
                        section_number=r["section"],
                        matched_alias=matched_alias,
                        title=r["title"] or "",
                        text=r["text"],
                        status=r["status"],
                        classification=r["classification"] or "SUBSTANTIVE",
                        effective_from=r["effective_from"],
                        effective_to=r["effective_to"],
                        source_uri=r["source_uri"],
                        source_hash=r["source_hash"],
                        retrieval_method="EXACT_CITATION",
                    )
                )
            return matches
        finally:
            if close_conn:
                conn.close()

    def search_lexical_fts(
        self,
        query: str,
        limit: int = 10,
        conn: Optional[sqlite3.Connection] = None,
        conduct_date: Optional[str] = None,
        proceeding_date: Optional[str] = None,
    ) -> List[LegalCandidateResult]:
        """
        Execute FTS5 lexical discovery across legal_provisions_fts.

        Guarantees:
        - Safely sanitizes queries against syntax errors and special operators.
        - Applies bounded result limits (1 to 50).
        - Enforces deterministic ordering via bm25() score ASC, legal_id ASC.
        - Eliminates duplicate legal IDs.
        - Does NOT treat lexical similarity as legal applicability.
        """
        sanitized = sanitize_legal_fts_query(query)
        if not sanitized:
            return []

        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        bounded_limit = min(max(1, limit), 50)

        try:
            conn.row_factory = sqlite3.Row

            fts_sql = """
            SELECT
                p.legal_id,
                p.act,
                p.section,
                p.title,
                p.text,
                p.status,
                p.classification,
                p.effective_from,
                p.effective_to,
                p.statutory_version,
                p.corpus_version,
                p.source_uri,
                p.source_hash,
                p.source_doc_id,
                p.superseded_by_legal_id,
                bm25(legal_provisions_fts) AS bm25_score
            FROM legal_provisions_fts f
            JOIN legal_provisions p ON f.legal_id = p.legal_id
            WHERE legal_provisions_fts MATCH ?
            ORDER BY bm25(legal_provisions_fts) ASC, p.legal_id ASC
            LIMIT ?;
            """
            try:
                rows = conn.execute(fts_sql, (sanitized, bounded_limit)).fetchall()
            except sqlite3.OperationalError as op_err:
                logger.warning("FTS5 search error for sanitized query %r: %s", sanitized, op_err)
                return []

            candidates: list[LegalCandidateResult] = []
            seen_ids: Set[str] = set()
            current_rank = 1

            for r in rows:
                legal_id = r["legal_id"]
                if legal_id in seen_ids:
                    continue
                seen_ids.add(legal_id)

                elem_rows = conn.execute(
                    """
                    SELECT element_key, description, category, requires_human_judgment,
                           is_observable, ordinal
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

                temporal_status = assess_temporal_status(
                    status=r["status"],
                    effective_from=r["effective_from"],
                    effective_to=r["effective_to"],
                    conduct_date=conduct_date,
                    proceeding_date=proceeding_date,
                )

                judicial_status = "STRUCK_DOWN" if r["status"] == "STRUCK_DOWN" else "VALID"
                judicial_note = None
                if legal_id == "LEG-ITACT-SEC-66A" or r["status"] == "STRUCK_DOWN":
                    judicial_note = (
                        "Judicially invalidated by Supreme Court in Shreya Singhal v. Union of India "
                        "(2015) 5 SCC 1 on 2015-03-24."
                    )

                savings_note = None
                if legal_id == "LEG-IEA-SEC-65B":
                    savings_note = "Subject to transitional savings under BSA Section 170. See ULQ-001."
                elif legal_id == "LEG-BSA-SEC-63":
                    savings_note = "Transitional certificate requirements subject to judicial interpretation. See ULQ-001."

                bm25_val = float(r["bm25_score"]) if r["bm25_score"] is not None else 0.0

                candidate = LegalCandidateResult(
                    legal_id=legal_id,
                    legal_version_id=f"{legal_id}@v{r['statutory_version'] or '1.0'}",
                    act_name=r["act"],
                    section_number=r["section"],
                    heading=r["title"] or "",
                    statutory_text=r["text"],
                    statutory_status=r["status"],
                    classification=r["classification"] or "SUBSTANTIVE",
                    applicable_version=r["statutory_version"] or "1.0",
                    effective_from=r["effective_from"],
                    effective_to=r["effective_to"],
                    temporal_assessment=temporal_status,
                    judicial_status=judicial_status,
                    judicial_invalidation_note=judicial_note,
                    savings_provisions_note=savings_note,
                    source_uri=r["source_uri"],
                    source_hash=r["source_hash"],
                    source_doc_id=r["source_doc_id"],
                    corpus_version=r["corpus_version"] or "2026.1.0",
                    superseded_by_legal_id=r["superseded_by_legal_id"],
                    elements=elements,
                    retrieval_method="LEXICAL_FTS5",
                    lexical_rank=current_rank,
                    lexical_score=bm25_val,
                    semantic_rank=None,
                    semantic_score=None,
                    fused_rank=None,
                    rrf_score=None,
                    reranker_rank=None,
                    reranker_score=None,
                )
                candidates.append(candidate)
                current_rank += 1

            return candidates
        finally:
            if close_conn:
                conn.close()

    def search_semantic(
        self,
        query: str,
        limit: int = 10,
        conn: Optional[sqlite3.Connection] = None,
        conduct_date: Optional[str] = None,
        proceeding_date: Optional[str] = None,
    ) -> List[LegalCandidateResult]:
        """
        Execute dense semantic vector discovery using global legal ChromaDB.

        Guarantees:
        - Bounded top-k retrieval (1 to 50).
        - Validates manifest before querying; raises LegalIndexError subclasses on issues.
        - Does NOT perform cloud inference or automatic model downloads.
        """
        raw_results = self.vector_store.search(query=query, limit=limit)
        if not raw_results:
            return []

        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            conn.row_factory = sqlite3.Row
            candidates: list[LegalCandidateResult] = []

            for r in raw_results:
                legal_id = r["legal_id"]
                row = conn.execute(
                    """
                    SELECT legal_id, act, section, title, text, status, classification,
                           effective_from, effective_to, statutory_version, corpus_version,
                           source_uri, source_hash, source_doc_id, superseded_by_legal_id
                    FROM legal_provisions
                    WHERE legal_id = ?;
                    """,
                    (legal_id,),
                ).fetchone()

                if not row:
                    continue

                elem_rows = conn.execute(
                    """
                    SELECT element_key, description, category, requires_human_judgment,
                           is_observable, ordinal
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

                temporal_status = assess_temporal_status(
                    status=row["status"],
                    effective_from=row["effective_from"],
                    effective_to=row["effective_to"],
                    conduct_date=conduct_date,
                    proceeding_date=proceeding_date,
                )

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

                cand = LegalCandidateResult(
                    legal_id=legal_id,
                    legal_version_id=f"{legal_id}@v{row['statutory_version'] or '1.0'}",
                    act_name=row["act"],
                    section_number=row["section"],
                    heading=row["title"] or "",
                    statutory_text=row["text"],
                    statutory_status=row["status"],
                    classification=row["classification"] or "SUBSTANTIVE",
                    applicable_version=row["statutory_version"] or "1.0",
                    effective_from=row["effective_from"],
                    effective_to=row["effective_to"],
                    temporal_assessment=temporal_status,
                    judicial_status=judicial_status,
                    judicial_invalidation_note=judicial_note,
                    savings_provisions_note=savings_note,
                    source_uri=row["source_uri"],
                    source_hash=row["source_hash"],
                    source_doc_id=row["source_doc_id"],
                    corpus_version=row["corpus_version"] or "2026.1.0",
                    superseded_by_legal_id=row["superseded_by_legal_id"],
                    elements=elements,
                    retrieval_method="SEMANTIC_DENSE",
                    lexical_rank=None,
                    lexical_score=None,
                    semantic_rank=r["rank"],
                    semantic_score=r["score"],
                    fused_rank=None,
                    rrf_score=None,
                    reranker_rank=None,
                    reranker_score=None,
                )
                candidates.append(cand)

            return candidates
        finally:
            if close_conn:
                conn.close()

    def fuse_candidates(
        self,
        lexical_candidates: List[LegalCandidateResult],
        semantic_candidates: List[LegalCandidateResult],
        k: int = DEFAULT_RRF_K,
        limit: Optional[int] = None,
    ) -> List[LegalCandidateResult]:
        """
        Combine lexical and semantic candidates using Reciprocal Rank Fusion (k=60).

        Formula:
            RRF(d) = sum(1 / (k + rank_m(d))) for m in {lexical, semantic}

        Guarantees:
            - Applies consistent RRF formula even when only a single channel is available.
            - Populates rrf_score consistently across single and multi-channel queries.
            - Preserves source-specific ranks and scores without fabricating missing channel scores.
            - Enforces deterministic tie-breaking:
              RRF score DESC, lexical rank ASC, semantic rank ASC, legal_id ASC.
        """
        if not lexical_candidates and not semantic_candidates:
            return []

        merged_map: dict[str, LegalCandidateResult] = {}
        rrf_scores: dict[str, float] = {}
        lex_ranks: dict[str, int] = {}
        sem_ranks: dict[str, int] = {}

        # 1. Lexical contributions
        for c in lexical_candidates:
            lid = c.legal_id
            if lid in lex_ranks:
                continue
            lex_rank = c.lexical_rank or 999999
            lex_ranks[lid] = lex_rank
            rrf_scores[lid] = rrf_scores.get(lid, 0.0) + (1.0 / (k + lex_rank))
            merged_map[lid] = c.model_copy()

        # 2. Semantic contributions
        for c in semantic_candidates:
            lid = c.legal_id
            if lid in sem_ranks:
                continue
            sem_rank = c.semantic_rank or 999999
            sem_ranks[lid] = sem_rank
            rrf_scores[lid] = rrf_scores.get(lid, 0.0) + (1.0 / (k + sem_rank))

            if lid in merged_map:
                # Merge semantic info into existing lexical candidate
                merged_map[lid].semantic_rank = c.semantic_rank
                merged_map[lid].semantic_score = c.semantic_score
                merged_map[lid].retrieval_method = "HYBRID_RRF"
            else:
                merged_map[lid] = c.model_copy()

        # 3. Deterministic sorting:
        # - RRF score descending
        # - Lexical rank ascending
        # - Semantic rank ascending
        # - legal_id ascending
        def rrf_sort_key(lid: str):
            return (
                -rrf_scores[lid],
                lex_ranks.get(lid, 999999),
                sem_ranks.get(lid, 999999),
                lid,
            )

        sorted_ids = sorted(merged_map.keys(), key=rrf_sort_key)
        if limit:
            sorted_ids = sorted_ids[:limit]

        fused_results: list[LegalCandidateResult] = []
        for rank_idx, lid in enumerate(sorted_ids, start=1):
            cand = merged_map[lid]
            cand.fused_rank = rank_idx
            cand.rrf_score = round(rrf_scores[lid], 8)
            # If both channels matched: HYBRID_RRF. If only one matched: preserve source method.
            if cand.lexical_rank and cand.semantic_rank:
                cand.retrieval_method = "HYBRID_RRF"
            elif cand.lexical_rank:
                cand.retrieval_method = "LEXICAL_FTS5"
            else:
                cand.retrieval_method = "SEMANTIC_DENSE"
            fused_results.append(cand)

        return fused_results

    def rerank_candidates(
        self,
        query: str,
        candidates: List[LegalCandidateResult],
        limit: int = 30,
    ) -> List[LegalCandidateResult]:
        """
        Rerank a bounded set of fused discovery candidates using the cross-encoder.

        Integrity Guarantees:
            - Validates that reranker output contains exactly one finite numeric score per candidate.
            - Never drops candidates silently via zip().
            - If output length or values are invalid, raises ValueError to allow caller
              to fall back to complete original RRF list and report degraded mode.
            - Preserves original fused_rank, lexical_rank, semantic_rank, and rrf_score.
            - Populates distinct reranker_rank on reranked candidates.
        """
        if not candidates:
            return []

        if not self._reranker or not self._reranker.is_ready():
            return candidates

        rerank_pool = candidates[:limit]
        remaining = candidates[limit:]

        doc_texts = [
            f"Act: {c.act_name} | Section: {c.section_number} | Title: {c.heading} | Text: {c.statutory_text}"
            for c in rerank_pool
        ]

        scores = self._reranker.rerank(query, doc_texts)

        # Integrity Validation 1: Exact length match (no silent dropping)
        if len(scores) != len(rerank_pool):
            raise ValueError(
                f"Reranker returned {len(scores)} scores for {len(rerank_pool)} input candidates"
            )

        # Integrity Validation 2: Every score must be a finite numeric float/int
        for idx, s in enumerate(scores):
            if s is None or not isinstance(s, (int, float)) or not math.isfinite(s):
                raise ValueError(
                    f"Reranker returned non-finite score {s!r} at index {idx} for candidate {rerank_pool[idx].legal_id}"
                )

        # Build scored pairs explicitly without unsafe zip dropping
        scored_pairs: list[Tuple[float, LegalCandidateResult]] = [
            (float(scores[i]), rerank_pool[i]) for i in range(len(rerank_pool))
        ]

        # Sort rerank_pool by rerank_score DESC, fused_rank ASC, legal_id ASC
        def rerank_key(pair: Tuple[float, LegalCandidateResult]):
            score, cand = pair
            return (
                -score,
                cand.fused_rank if cand.fused_rank is not None else 999999,
                cand.legal_id,
            )

        sorted_pairs = sorted(scored_pairs, key=rerank_key)

        reranked: list[LegalCandidateResult] = []
        for rank_idx, (score, cand) in enumerate(sorted_pairs, start=1):
            c_copy = cand.model_copy()
            c_copy.reranker_score = round(score, 6)
            c_copy.reranker_rank = rank_idx
            # Original fused_rank, lexical_rank, semantic_rank, rrf_score are strictly PRESERVED!
            reranked.append(c_copy)

        # Candidates beyond limit maintain their relative RRF order without reranker scores
        for cand in remaining:
            c_copy = cand.model_copy()
            c_copy.reranker_score = None
            c_copy.reranker_rank = None
            reranked.append(c_copy)

        return reranked

    def retrieve(
        self,
        request: LegalRetrievalRequest,
        conn: Optional[sqlite3.Connection] = None,
        exclude_exact_from_discovery: bool = True,
    ) -> LegalRetrievalResponse:
        """
        Execute full legal retrieval pipeline:
        Stage 1: Query Normalization (preserve verbatim raw_query)
        Stage 2: Exact Citation Extraction & Deterministic Lookup
        Stage 3: Lexical & Semantic Candidate Retrieval
        Stage 4: Closed-Set Legal ID Validation
        Stage 5: Statutory Version & Temporal Assessment
        Stage 6: Reciprocal Rank Fusion (RRF k=60)
        Stage 7: Cross-Encoder Reranking
        Stage 8: Result & Provenance Construction
        """
        close_conn = False
        if conn is None:
            conn = self.get_connection()
            close_conn = True

        try:
            raw_query = request.raw_query
            degraded_reasons: list[str] = []

            # ---------------------------------------------------------------
            # Stage 2: Exact Citation Extraction & Deterministic Lookup
            # ---------------------------------------------------------------
            citation_meta, canonical_act, matched_sec = parse_citation(raw_query, conn=conn)

            exact_matches: list[ExactCitationMatchResult] = []
            if citation_meta.is_exact_match and canonical_act and matched_sec:
                alias = citation_meta.matched_act_alias or canonical_act
                exact_matches = self.lookup_exact_citation(
                    canonical_act=canonical_act,
                    section=matched_sec,
                    matched_alias=alias,
                    conn=conn,
                )
                if not exact_matches:
                    citation_meta.is_exact_match = False

            # ---------------------------------------------------------------
            # Stage 3: Candidate Retrieval (Lexical FTS5 + Semantic Dense)
            # ---------------------------------------------------------------
            # 3A. Lexical FTS5 Retrieval
            lexical_candidates = self.search_lexical_fts(
                query=raw_query,
                limit=request.limit,
                conn=conn,
                conduct_date=request.conduct_date,
                proceeding_date=request.proceeding_date,
            )

            # 3B. Semantic Vector Retrieval
            semantic_candidates: list[LegalCandidateResult] = []
            semantic_retrieval_executed = False

            try:
                manifest = self.vector_store.get_manifest()
                self.vector_store.validate_manifest(manifest)
                semantic_candidates = self.search_semantic(
                    query=raw_query,
                    limit=request.limit,
                    conn=conn,
                    conduct_date=request.conduct_date,
                    proceeding_date=request.proceeding_date,
                )
                semantic_retrieval_executed = True
            except (LegalIndexError, ModelNotReadyError) as idx_err:
                degraded_reasons.append(f"Semantic retrieval degraded: {idx_err}")
                logger.info("Semantic retrieval degraded: %s", idx_err)
            except Exception as exc:
                degraded_reasons.append(f"Semantic retrieval error: {exc}")
                logger.warning("Unexpected semantic retrieval error: %s", exc)

            # ---------------------------------------------------------------
            # Stage 4: Closed-Set Legal ID Validation
            # ---------------------------------------------------------------
            valid_ids: set[str] = {
                r[0] for r in conn.execute("SELECT legal_id FROM legal_provisions").fetchall()
            }
            lexical_candidates = [c for c in lexical_candidates if c.legal_id in valid_ids]
            semantic_candidates = [c for c in semantic_candidates if c.legal_id in valid_ids]

            # ---------------------------------------------------------------
            # Stage 6: Reciprocal Rank Fusion (RRF k=60)
            # ---------------------------------------------------------------
            fused_candidates = self.fuse_candidates(
                lexical_candidates=lexical_candidates,
                semantic_candidates=semantic_candidates,
                k=DEFAULT_RRF_K,
                limit=request.limit,
            )

            # ---------------------------------------------------------------
            # Stage 7: Cross-Encoder Reranking
            # ---------------------------------------------------------------
            reranking_executed = False
            final_discovery_candidates: list[LegalCandidateResult] = []

            if fused_candidates and self._reranker and self._reranker.is_ready():
                try:
                    final_discovery_candidates = self.rerank_candidates(
                        query=raw_query,
                        candidates=fused_candidates,
                        limit=min(len(fused_candidates), max(request.limit, 30)),
                    )
                    reranking_executed = True
                except Exception as r_err:
                    degraded_reasons.append(f"Reranking degraded: {r_err}")
                    logger.warning("Reranking degraded: %s", r_err)
                    # Preserve complete original RRF candidate list!
                    final_discovery_candidates = [c.model_copy() for c in fused_candidates]
                    for c in final_discovery_candidates:
                        c.reranker_score = None
                        c.reranker_rank = None
                    reranking_executed = False
            else:
                if not self._reranker or not self._reranker.is_ready():
                    degraded_reasons.append("Local cross-encoder reranker is not ready.")
                final_discovery_candidates = [c.model_copy() for c in fused_candidates]

            # ---------------------------------------------------------------
            # Stage 8: Result & Provenance Construction
            # ---------------------------------------------------------------
            exact_ids = {m.legal_id for m in exact_matches}
            filtered_candidates: list[LegalCandidateResult] = []
            for cand in final_discovery_candidates:
                if exclude_exact_from_discovery and cand.legal_id in exact_ids:
                    continue
                # Preserves fused_rank and reranker_rank without overwriting
                filtered_candidates.append(cand.model_copy())

            # Populate relevant Unresolved Legal Questions
            all_retrieved_ids = exact_ids.union({c.legal_id for c in filtered_candidates})
            ulqs: list[str] = []
            if any(lid in all_retrieved_ids for lid in ("LEG-BSA-SEC-61", "LEG-BSA-SEC-62", "LEG-BSA-SEC-63", "LEG-IEA-SEC-65B")):
                ulqs.append(f"ULQ-001: {ULQ_REGISTRY['ULQ-001']}")
            if any(lid in all_retrieved_ids for lid in ("LEG-ITACT-SEC-43", "LEG-ITACT-SEC-66")):
                ulqs.append(f"ULQ-003: {ULQ_REGISTRY['ULQ-003']}")

            # Determine search engine descriptor
            if semantic_retrieval_executed and reranking_executed:
                engine_name = "HYBRID_RRF+RERANKING"
            elif semantic_retrieval_executed:
                engine_name = "HYBRID_RRF (NO_RERANK)"
            else:
                engine_name = "LEXICAL_FTS5 (DEGRADED)"

            provenance = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "db_path": str(self.db_path),
                "chroma_dir": str(self.chroma_dir),
                "search_engine": engine_name,
                "curated_corpus_version": "2026.1.0",
                "semantic_retrieval_executed": semantic_retrieval_executed,
                "reranking_executed": reranking_executed,
                "degraded_reasons": degraded_reasons,
                "embedding_model": self._embedding_model.model_name if self._embedding_model else None,
                "reranker_model": self._reranker.model_name if self._reranker else None,
                "exact_matches_count": len(exact_matches),
                "discovery_candidates_count": len(filtered_candidates),
                "exclude_exact_from_discovery": exclude_exact_from_discovery,
            }

            return LegalRetrievalResponse(
                raw_query=raw_query,
                conduct_date=request.conduct_date,
                proceeding_date=request.proceeding_date,
                proceeding_type=request.proceeding_type,
                evidentiary_context=request.evidentiary_context,
                citation_match=citation_meta,
                exact_citation_matches=exact_matches,
                discovery_candidates=filtered_candidates,
                total_candidates_found=len(exact_matches) + len(filtered_candidates),
                unresolved_legal_questions=ulqs,
                provenance=provenance,
            )
        finally:
            if close_conn:
                conn.close()
