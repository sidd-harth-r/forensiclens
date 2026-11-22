"""
Legal Corpus Importer.

Provides an idempotent, provenance-preserving import process for curated
Indian statutory provisions into the global legal knowledge base.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sqlite3
from typing import Optional

from app.legal.models import CuratedCorpus, ImportReport, LegalProvision, SourceDocument
from app.legal.schema import initialize_legal_kb

logger = logging.getLogger(__name__)


def compute_text_sha256(text: str) -> str:
    """Compute normalized SHA-256 hash of statutory text."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


class CorpusImportError(Exception):
    """Raised when corpus validation or import fails."""


def load_curated_corpus(corpus_path: str | Path) -> CuratedCorpus:
    """
    Load and validate a curated corpus JSON file.

    Args:
        corpus_path: Path to the JSON corpus file.

    Returns:
        Validated CuratedCorpus instance.
    """
    corpus_path = Path(corpus_path)
    if not corpus_path.exists():
        raise FileNotFoundError(f"Corpus file not found: {corpus_path}")

    with open(corpus_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return CuratedCorpus.model_validate(data)


def import_curated_corpus(
    corpus_path: str | Path,
    db_path: str | Path,
    strict_hashes: bool = True,
) -> ImportReport:
    """
    Idempotently import a curated legal corpus into the global legal KB.

    Enforces:
    1. Schema validation via Pydantic.
    2. Dynamic SHA-256 recomputation.
    3. Duplicate identifier detection.
    4. Preservation of existing verified statutory versions (no overwrite).
    5. Clean error reporting.

    Args:
        corpus_path: Path to curated corpus JSON file.
        db_path: Path to legal KB SQLite database.
        strict_hashes: Whether to fail if provided source_hash differs from recomputed.

    Returns:
        ImportReport detailing operations performed.
    """
    corpus = load_curated_corpus(corpus_path)
    report = ImportReport(
        total_sources=len(corpus.source_documents),
        total_provisions=len(corpus.provisions),
    )

    # 1. Validate duplicates within corpus
    seen_ids: set[str] = set()
    for prov in corpus.provisions:
        if prov.legal_id in seen_ids:
            err = f"Duplicate legal_id detected in corpus: {prov.legal_id}"
            report.errors.append(err)
            raise CorpusImportError(err)
        seen_ids.add(prov.legal_id)

    # 2. Recompute and verify text hashes
    for prov in corpus.provisions:
        computed = compute_text_sha256(prov.text)
        if prov.source_hash and prov.source_hash.lower() != computed.lower():
            if strict_hashes:
                err = (
                    f"Hash mismatch for {prov.legal_id}: "
                    f"manifest={prov.source_hash}, computed={computed}"
                )
                report.errors.append(err)
                raise CorpusImportError(err)
            else:
                prov.source_hash = computed

    # 3. Connect / initialize legal KB
    conn = initialize_legal_kb(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        with conn:
            # 4. Upsert source documents
            for src in corpus.source_documents:
                existing_src = conn.execute(
                    "SELECT source_doc_id FROM source_documents WHERE source_doc_id = ?",
                    (src.source_doc_id,),
                ).fetchone()

                if existing_src is None:
                    conn.execute(
                        """
                        INSERT INTO source_documents (
                            source_doc_id, title, document_identifier, canonical_url,
                            retrieval_date, document_sha256, extracted_text_sha256,
                            extraction_tool, review_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            src.source_doc_id,
                            src.title,
                            src.document_identifier,
                            src.canonical_url,
                            src.retrieval_date,
                            src.document_sha256,
                            src.extracted_text_sha256,
                            src.extraction_tool,
                            src.review_status,
                            now_iso,
                        ),
                    )
                    report.inserted_sources += 1

            # 5. Process provisions idempotently and synchronize FTS5 index
            manifest_ids = {prov.legal_id for prov in corpus.provisions}

            for prov in corpus.provisions:
                existing = conn.execute(
                    """
                    SELECT legal_id, source_hash, corpus_version, review_status
                    FROM legal_provisions
                    WHERE legal_id = ?
                    """,
                    (prov.legal_id,),
                ).fetchone()

                existing_fts = conn.execute(
                    "SELECT legal_id FROM legal_provisions_fts WHERE legal_id = ?",
                    (prov.legal_id,),
                ).fetchone()

                is_identical = (
                    existing is not None
                    and existing["source_hash"] == prov.source_hash
                    and existing["corpus_version"] == prov.corpus_version
                    and existing_fts is not None
                )

                if is_identical:
                    report.skipped_provisions += 1
                else:
                    # Insert or update provision
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO legal_provisions (
                            legal_id, act, section, title, text, status,
                            effective_from, effective_to, version, source_uri,
                            source_hash, created_at, act_number, act_year,
                            enactment_date, commencement_notification, statutory_version,
                            corpus_version, classification, review_status,
                            source_doc_id, superseded_by_legal_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            prov.legal_id,
                            prov.act,
                            prov.section,
                            prov.title,
                            prov.text,
                            prov.status,
                            prov.effective_from,
                            prov.effective_to,
                            prov.version,
                            prov.source_uri,
                            prov.source_hash,
                            prov.created_at or now_iso,
                            prov.act_number,
                            prov.act_year,
                            prov.enactment_date,
                            prov.commencement_notification,
                            prov.statutory_version,
                            prov.corpus_version,
                            prov.classification,
                            prov.review_status,
                            prov.source_doc_id,
                            prov.superseded_by_legal_id,
                        ),
                    )
                    report.inserted_provisions += 1

                    # Elements: insert elements for provision
                    for elem in prov.elements:
                        element_id = f"{prov.legal_id}_E{elem.ordinal}"
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO legal_elements (
                                legal_element_id, legal_id, element_key, description,
                                requires_human_judgment, ordinal, category,
                                is_observable, source_reference, reviewer, review_status
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                element_id,
                                prov.legal_id,
                                elem.element_key,
                                elem.description,
                                elem.requires_human_judgment,
                                elem.ordinal,
                                elem.category,
                                elem.is_observable,
                                elem.source_reference,
                                elem.reviewer,
                                elem.review_status,
                            ),
                        )
                        report.inserted_elements += 1

                # Synchronize FTS5 row for provision (handles inserts, text updates, title changes)
                elements_text = " ".join([f"{e.element_key}: {e.description}" for e in prov.elements])
                conn.execute("DELETE FROM legal_provisions_fts WHERE legal_id = ?", (prov.legal_id,))
                conn.execute(
                    """
                    INSERT INTO legal_provisions_fts (legal_id, act, section, title, text, elements_text)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (prov.legal_id, prov.act, prov.section, prov.title or "", prov.text, elements_text),
                )
                report.fts_synced_provisions += 1

            # 6. Historical preservation: Provisions already in database survive manifest updates
            existing_prov_ids = {
                row[0] for row in conn.execute("SELECT legal_id FROM legal_provisions").fetchall()
            }
            historical_ids = existing_prov_ids - manifest_ids
            for hid in historical_ids:
                report.historical_provisions_retained += 1
                # Ensure historical provisions remain indexed in FTS5
                fts_exists = conn.execute(
                    "SELECT legal_id FROM legal_provisions_fts WHERE legal_id = ?",
                    (hid,),
                ).fetchone()
                if fts_exists is None:
                    h_row = conn.execute(
                        "SELECT legal_id, act, section, title, text FROM legal_provisions WHERE legal_id = ?",
                        (hid,),
                    ).fetchone()
                    h_elems = conn.execute(
                        "SELECT element_key, description FROM legal_elements WHERE legal_id = ? ORDER BY ordinal",
                        (hid,),
                    ).fetchall()
                    h_elem_text = " ".join([f"{e['element_key']}: {e['description']}" for e in h_elems])
                    conn.execute(
                        """
                        INSERT INTO legal_provisions_fts (legal_id, act, section, title, text, elements_text)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (h_row["legal_id"], h_row["act"], h_row["section"], h_row["title"] or "", h_row["text"], h_elem_text),
                    )

            # 7. Clean up orphaned FTS5 records (FTS rows with no relational parent)
            conn.execute(
                "DELETE FROM legal_provisions_fts WHERE legal_id NOT IN (SELECT legal_id FROM legal_provisions)"
            )

            # 8. Integrity Checks: Two independent set differences via CTEs
            set_diff_query = """
            WITH relational_ids AS (
                SELECT legal_id FROM legal_provisions
            ),
            fts_ids AS (
                SELECT legal_id FROM legal_provisions_fts
            )
            SELECT
                (SELECT COUNT(*) FROM (SELECT legal_id FROM relational_ids EXCEPT SELECT legal_id FROM fts_ids)) AS relational_only_count,
                (SELECT COUNT(*) FROM (SELECT legal_id FROM fts_ids EXCEPT SELECT legal_id FROM relational_ids)) AS fts_only_count;
            """
            diff_row = conn.execute(set_diff_query).fetchone()
            relational_only_count = diff_row["relational_only_count"]
            fts_only_count = diff_row["fts_only_count"]

            if relational_only_count != 0 or fts_only_count != 0:
                raise CorpusImportError(
                    f"FTS set divergence detected: {relational_only_count} relational-only IDs, "
                    f"{fts_only_count} FTS-only IDs"
                )

            # 9. Count parity and distinct ID uniqueness
            prov_count = conn.execute("SELECT COUNT(*) FROM legal_provisions").fetchone()[0]
            fts_count = conn.execute("SELECT COUNT(*) FROM legal_provisions_fts").fetchone()[0]
            distinct_fts = conn.execute("SELECT COUNT(DISTINCT legal_id) FROM legal_provisions_fts").fetchone()[0]

            if prov_count != fts_count or fts_count != distinct_fts:
                raise CorpusImportError(
                    f"FTS parity failure: {prov_count} provisions vs {fts_count} FTS rows "
                    f"({distinct_fts} distinct)"
                )

    finally:
        conn.close()

    return report
