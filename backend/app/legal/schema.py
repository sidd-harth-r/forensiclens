"""
Legal Knowledge Base Schema & Database Initialization.

Defines the global read-only knowledge base tables:
1. source_documents: Official statutory source documents with cryptographic provenance.
2. legal_provisions: Canonical statutory provisions and versions with temporal applicability.
3. legal_elements: Decomposed statutory elements with explicit human-judgment indicators.

Preserves 100% backward compatibility with backend/app/cases/database.py and TestLegalKB.
"""

from __future__ import annotations

import logging
from pathlib import Path
import sqlite3

logger = logging.getLogger(__name__)

DEFAULT_BUSY_TIMEOUT_MS = 5000

LEGAL_KB_DDL = """
-- 1. Canonical source documents
CREATE TABLE IF NOT EXISTS source_documents (
    source_doc_id           TEXT NOT NULL PRIMARY KEY,
    title                   TEXT NOT NULL,
    document_identifier     TEXT NOT NULL,
    canonical_url           TEXT NOT NULL,
    retrieval_date          TEXT NOT NULL,
    document_sha256         TEXT NOT NULL,
    extracted_text_sha256   TEXT NOT NULL,
    extraction_tool         TEXT NOT NULL,
    review_status           TEXT NOT NULL CHECK (review_status IN ('VERIFIED', 'UNVERIFIED', 'DEPRECATED')),
    created_at              TEXT NOT NULL
);

-- 2. Canonical legal provisions (preserving original columns + enhanced provenance)
CREATE TABLE IF NOT EXISTS legal_provisions (
    legal_id                TEXT NOT NULL PRIMARY KEY,
    act                     TEXT NOT NULL,
    section                 TEXT NOT NULL,
    title                   TEXT,
    text                    TEXT NOT NULL,
    status                  TEXT NOT NULL CHECK (status IN (
                                'IN_FORCE', 'REPEALED', 'STRUCK_DOWN', 'SUPERSEDED')),
    effective_from          TEXT,
    effective_to            TEXT,
    version                 TEXT NOT NULL DEFAULT '1.0',
    source_uri              TEXT NOT NULL,
    source_hash             TEXT NOT NULL,
    created_at              TEXT NOT NULL,
    -- Enhanced versioning & provenance fields
    act_number              TEXT,
    act_year                INTEGER,
    enactment_date          TEXT,
    commencement_notification TEXT,
    statutory_version       TEXT DEFAULT '1.0',
    corpus_version          TEXT DEFAULT '2026.1.0',
    classification          TEXT DEFAULT 'SUBSTANTIVE' CHECK (classification IN (
                                'SUBSTANTIVE', 'SUBSTANTIVE_CRIMINAL', 'CIVIL_LIABILITY', 
                                'EVIDENTIARY', 'PROCEDURAL', 'REGULATORY')),
    review_status           TEXT DEFAULT 'PENDING_REVIEW' CHECK (review_status IN (
                                'DRAFT', 'PENDING_REVIEW', 'VERIFIED', 'DEPRECATED')),
    source_doc_id           TEXT REFERENCES source_documents (source_doc_id),
    superseded_by_legal_id  TEXT REFERENCES legal_provisions (legal_id)
);

CREATE INDEX IF NOT EXISTS idx_legal_act_section
    ON legal_provisions (act, section);

CREATE INDEX IF NOT EXISTS idx_legal_status_dates
    ON legal_provisions (status, effective_from, effective_to);

-- 3. Statutory elements
CREATE TABLE IF NOT EXISTS legal_elements (
    legal_element_id        TEXT    NOT NULL PRIMARY KEY,
    legal_id                TEXT    NOT NULL REFERENCES legal_provisions (legal_id),
    element_key             TEXT    NOT NULL,
    description             TEXT    NOT NULL,
    requires_human_judgment INTEGER NOT NULL CHECK (requires_human_judgment IN (0, 1)),
    ordinal                 INTEGER NOT NULL,
    -- Enhanced provenance fields
    category                TEXT DEFAULT 'ACTUS_REUS' CHECK (category IN (
                                'ACTUS_REUS', 'MENS_REA', 'TECHNICAL_CONDITION', 
                                'PROCEDURAL', 'JURISDICTIONAL', 'EVIDENTIARY')),
    is_observable           INTEGER DEFAULT 1 CHECK (is_observable IN (0, 1)),
    source_reference        TEXT DEFAULT '',
    reviewer                TEXT DEFAULT 'ForensicLens Legal Annotator',
    review_status           TEXT DEFAULT 'PENDING_REVIEW' CHECK (review_status IN (
                                'DRAFT', 'PENDING_REVIEW', 'PEER_REVIEWED', 'VERIFIED', 'DEPRECATED'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_legal_elements_key
    ON legal_elements (legal_id, element_key);

-- 4. Standalone FTS5 full-text search index for legal provisions
CREATE VIRTUAL TABLE IF NOT EXISTS legal_provisions_fts USING fts5(
    legal_id UNINDEXED,
    act,
    section,
    title,
    text,
    elements_text,
    tokenize = 'unicode61'
);
"""


def rebuild_fts_index(conn: sqlite3.Connection) -> int:
    """
    Drop and rebuild the legal_provisions_fts index from legal_provisions and legal_elements.

    Returns:
        The number of provisions indexed into FTS5.
    """
    with conn:
        conn.execute("DROP TABLE IF EXISTS legal_provisions_fts")
        conn.execute(
            """
            CREATE VIRTUAL TABLE legal_provisions_fts USING fts5(
                legal_id UNINDEXED,
                act,
                section,
                title,
                text,
                elements_text,
                tokenize = 'unicode61'
            )
            """
        )
        provisions = conn.execute(
            "SELECT legal_id, act, section, title, text FROM legal_provisions ORDER BY legal_id"
        ).fetchall()
        for prov in provisions:
            elements = conn.execute(
                "SELECT element_key, description FROM legal_elements WHERE legal_id = ? ORDER BY ordinal",
                (prov["legal_id"],),
            ).fetchall()
            elements_text = " ".join([f"{e['element_key']}: {e['description']}" for e in elements])
            conn.execute(
                """
                INSERT INTO legal_provisions_fts (legal_id, act, section, title, text, elements_text)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (prov["legal_id"], prov["act"], prov["section"], prov["title"] or "", prov["text"], elements_text),
            )
        return len(provisions)


def initialize_legal_kb(db_path: str | Path) -> sqlite3.Connection:
    """
    Create and initialize the global legal knowledge base.

    The legal KB is a separate read-only database that is NOT part of
    any case. It stores curated Indian legal provisions and their
    elements with provenance and verification metadata.

    Args:
        db_path: Path for the legal KB database file.

    Returns:
        An open sqlite3.Connection.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")

    conn.executescript(LEGAL_KB_DDL)
    conn.commit()
    return conn


def get_legal_kb_connection(
    db_path: str | Path,
    read_only: bool = True,
) -> sqlite3.Connection:
    """
    Get a connection to an initialized legal KB database.

    Args:
        db_path: Path to the legal KB database file.
        read_only: Whether to open in URI read-only mode.

    Returns:
        An open sqlite3.Connection.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(f"Legal KB database not found at {db_path}")

    if read_only:
        uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(str(db_path))

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")
    return conn
