"""
Tests for ForensicLens Migration 007: Case-Specific Legal Mappings.

Verifies:
- Preflight validation safety against duplicate keys.
- Composite foreign key enforcement and cross-case rejection.
- Enforceable unique expression index with reserved sentinel values.
- ON DELETE RESTRICT behavior on grounding targets (evidence, claims, events, raw records).
- Immutability triggers on case_legal_audit_history.
- Parent case deletion blocked by ON DELETE RESTRICT from audit history.
"""

from __future__ import annotations

import sqlite3
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cases.database import (
    SCHEMA_VERSION,
    MigrationError,
    _apply_migration,
    _get_migration_files,
    close_case_db,
    initialize_case_db,
    open_case_db,
    rollback_migration_007,
    run_migrations,
    verify_schema,
)


@pytest.fixture
def memory_db():
    """In-memory SQLite database with foreign keys enabled."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


@pytest.fixture
def migrated_case(tmp_path):
    """Temporary file-based case database initialized with full schema up to v7."""
    case_id = "CASE-TEST-007"
    db_path = tmp_path / case_id / "case.db"
    conn = initialize_case_db(db_path, case_id=case_id, case_name="Test Legal Case")
    yield conn, case_id
    conn.close()


def test_schema_version_is_seven():
    """Verify that current SCHEMA_VERSION is 7."""
    assert SCHEMA_VERSION == 7


def test_migration_007_applied_cleanly(migrated_case):
    """Verify verify_schema passes and schema_migrations has version 7."""
    conn, case_id = migrated_case
    result = verify_schema(conn)
    assert result["valid"] is True
    assert result["schema_version"] == 7

    tables = result["tables_present"]
    assert "case_legal_mappings" in tables
    assert "case_legal_element_evaluations" in tables
    assert "case_legal_element_evidence" in tables
    assert "case_legal_audit_history" in tables


def test_preflight_failing_constraint_aborts_migration_without_partial_artifacts(tmp_path, monkeypatch):
    """Verify duplicate compound keys fail CHECK constraint, abort migration, and leave no partial artifacts."""
    # Build database up to v6 only
    case_id = "CASE-PREFLIGHT-DUP"
    db_path = tmp_path / case_id / "case.db"
    real_files = _get_migration_files
    with monkeypatch.context() as m:
        m.setattr("app.cases.database._get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 6])
        m.setattr("app.cases.database.SCHEMA_VERSION", 6)
        conn = initialize_case_db(db_path, case_id=case_id, case_name="V6 Preflight Case")

    # Drop and recreate evidence_files without primary key to simulate legacy/corrupted unconstrained rows
    conn.execute("DROP TABLE evidence_files")
    conn.execute(
        "CREATE TABLE evidence_files ("
        "evidence_id TEXT, case_id TEXT, object_hash TEXT, object_size_bytes INTEGER, "
        "original_name TEXT, format TEXT, parser_status TEXT, created_at TEXT)"
    )
    conn.execute(
        "INSERT INTO evidence_files (evidence_id, case_id, object_hash, object_size_bytes, original_name, format, parser_status, created_at) "
        "VALUES ('dup1', ?, 'hash', 10, 'f1.txt', 'RAW', 'PARSED', '2026-01-01')",
        (case_id,),
    )
    conn.execute(
        "INSERT INTO evidence_files (evidence_id, case_id, object_hash, object_size_bytes, original_name, format, parser_status, created_at) "
        "VALUES ('dup1', ?, 'hash', 10, 'f2.txt', 'RAW', 'PARSED', '2026-01-01')",
        (case_id,),
    )
    conn.commit()

    # Now attempt to apply migration 007
    m007_path = [p for v, p in real_files() if v == 7][0]
    with pytest.raises(MigrationError) as exc_info:
        _apply_migration(conn, 7, m007_path)

    assert "duplicate_count == 0" in str(exc_info.value) or "CHECK constraint failed" in str(exc_info.value)

    # Prove no partial migration artifacts exist
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "case_legal_mappings" not in tables
    assert "case_legal_element_evaluations" not in tables
    assert "case_legal_element_evidence" not in tables
    assert "case_legal_audit_history" not in tables
    assert "case_legal_index_ownership" not in tables

    # Prove version 7 was not recorded in schema_migrations
    versions = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    assert 7 not in versions
    close_case_db(conn)


def test_migration_runner_checks_foreign_keys_on(tmp_path, monkeypatch):
    """Verify migration runner aborts if PRAGMA foreign_keys is OFF before transaction."""
    case_id = "CASE-FK-CHECK"
    db_path = tmp_path / case_id / "case.db"
    real_files = _get_migration_files
    with monkeypatch.context() as m:
        m.setattr("app.cases.database._get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 6])
        m.setattr("app.cases.database.SCHEMA_VERSION", 6)
        conn = initialize_case_db(db_path, case_id=case_id, case_name="FK Test Case")

    # Explicitly disable foreign keys
    conn.execute("PRAGMA foreign_keys = OFF")
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 0

    m007_path = [p for v, p in real_files() if v == 7][0]
    with pytest.raises(MigrationError, match="PRAGMA foreign_keys must be ON before beginning migration transaction"):
        _apply_migration(conn, 7, m007_path)

    close_case_db(conn)


def test_compatible_preexisting_index_reused(tmp_path, monkeypatch):
    """Verify pre-existing compatible index is accepted and not marked as owned by migration 007."""
    case_id = "CASE-COMPAT-IDX"
    db_path = tmp_path / case_id / "case.db"
    real_files = _get_migration_files
    with monkeypatch.context() as m:
        m.setattr("app.cases.database._get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 6])
        m.setattr("app.cases.database.SCHEMA_VERSION", 6)
        conn = initialize_case_db(db_path, case_id=case_id, case_name="Compat Index Case")

    # Pre-create compatible unique index
    conn.execute("CREATE UNIQUE INDEX uq_claims_case_claim ON claims (case_id, claim_id)")
    conn.commit()

    m007_path = [p for v, p in real_files() if v == 7][0]
    _apply_migration(conn, 7, m007_path)

    # uq_claims_case_claim was pre-existing, so NOT owned by migration 007
    owned = {r[0] for r in conn.execute("SELECT index_name FROM case_legal_index_ownership").fetchall()}
    assert "uq_claims_case_claim" not in owned
    assert "uq_cases_case_id" in owned  # created by 007

    close_case_db(conn)


def test_incompatible_preexisting_index_rejected(tmp_path, monkeypatch):
    """Verify pre-existing index with incompatible definition is rejected."""
    case_id = "CASE-INCOMPAT-IDX"
    db_path = tmp_path / case_id / "case.db"
    real_files = _get_migration_files
    with monkeypatch.context() as m:
        m.setattr("app.cases.database._get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 6])
        m.setattr("app.cases.database.SCHEMA_VERSION", 6)
        conn = initialize_case_db(db_path, case_id=case_id, case_name="Incompat Index Case")

    # Pre-create index with wrong column (non-composite)
    conn.execute("CREATE UNIQUE INDEX uq_claims_case_claim ON claims (claim_id)")
    conn.commit()

    m007_path = [p for v, p in real_files() if v == 7][0]
    with pytest.raises(MigrationError, match="Incompatible pre-existing index 'uq_claims_case_claim'"):
        _apply_migration(conn, 7, m007_path)

    close_case_db(conn)


def test_rollback_migration_007_drops_only_owned_indexes(tmp_path, monkeypatch):
    """Verify rollback drops migration 007 tables and owned indexes, preserving pre-existing compatible indexes."""
    case_id = "CASE-ROLLBACK"
    db_path = tmp_path / case_id / "case.db"
    real_files = _get_migration_files
    with monkeypatch.context() as m:
        m.setattr("app.cases.database._get_migration_files", lambda: [(v, p) for v, p in real_files() if v <= 6])
        m.setattr("app.cases.database.SCHEMA_VERSION", 6)
        conn = initialize_case_db(db_path, case_id=case_id, case_name="Rollback Test Case")

    # Pre-create compatible unique index
    conn.execute("CREATE UNIQUE INDEX uq_claims_case_claim ON claims (case_id, claim_id)")
    conn.commit()

    # Apply migration 007
    m007_path = [p for v, p in real_files() if v == 7][0]
    _apply_migration(conn, 7, m007_path)

    indexes_before_rollback = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
    assert "uq_claims_case_claim" in indexes_before_rollback
    assert "uq_cases_case_id" in indexes_before_rollback

    # Now execute rollback of migration 007
    rollback_migration_007(conn)

    indexes_after_rollback = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
    # Pre-existing index MUST still exist!
    assert "uq_claims_case_claim" in indexes_after_rollback
    # Owned index MUST be dropped!
    assert "uq_cases_case_id" not in indexes_after_rollback

    # Tables MUST be dropped!
    tables_after = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "case_legal_mappings" not in tables_after
    assert "case_legal_index_ownership" not in tables_after

    # Version 7 MUST be removed from schema_migrations
    versions = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    assert 7 not in versions

    close_case_db(conn)


def test_cross_case_mapping_evaluation_rejected(migrated_case):
    """Verify child evaluation with mismatched case_id is rejected by SQLite composite FK."""
    conn, case_id = migrated_case
    valid_hash = "a" * 64

    # Insert mapping for case_id
    conn.execute(
        """
        INSERT INTO case_legal_mappings (
            mapping_id, case_id, legal_id, legal_version_id, corpus_version,
            snapshot_created_at, act_name, section_number, provision_title,
            statutory_text, statutory_text_hash, source_doc_id, source_document_sha256,
            source_uri, statutory_status, case_temporal_status, mapping_source,
            last_reviewed, created_by, created_at, updated_at
        ) VALUES (
            'm1', ?, 'LEG-BSA-SEC-63', '1.0', '2026.1.0',
            '2026-01-01', 'BSA', '63', 'Admissibility',
            'Text', ?, 'DOC-1', ?,
            'https://egazette.gov.in', 'IN_FORCE', 'CURRENT_IN_FORCE', 'MANUAL_EXAMINER',
            '2026-01-01', 'analyst', '2026-01-01', '2026-01-01'
        )
        """,
        (case_id, valid_hash, valid_hash),
    )

    # Attempt to insert evaluation referencing mapping m1 under a different case_id
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        conn.execute(
            """
            INSERT INTO case_legal_element_evaluations (
                evaluation_id, case_id, mapping_id, element_key, element_name,
                element_description, element_category, requires_human_judgment,
                ordinal, assessment_status, evaluator_id, evaluated_at
            ) VALUES (
                'eval_bad', 'CASE_FOREIGN', 'm1', 'e1', 'Name',
                'Desc', 'TECHNICAL_CONDITION', 0, 1, 'NOT_ASSESSED', 'analyst', '2026-01-01'
            )
            """
        )


def test_duplicate_evidence_link_with_nulls_rejected(migrated_case):
    """Verify unique expression index prevents duplicate links even with NULL fields."""
    conn, case_id = migrated_case
    valid_hash = "b" * 64

    # Insert evidence_file
    conn.execute(
        """
        INSERT INTO evidence_files (
            evidence_id, case_id, object_hash, object_size_bytes, original_name,
            format, parser_status, created_at
        ) VALUES ('ef1', ?, 'hash', 100, 'disk.img', 'RAW', 'PARSED', '2026-01-01')
        """,
        (case_id,),
    )

    # Insert mapping and evaluation
    conn.execute(
        """
        INSERT INTO case_legal_mappings (
            mapping_id, case_id, legal_id, legal_version_id, corpus_version,
            snapshot_created_at, act_name, section_number, provision_title,
            statutory_text, statutory_text_hash, source_doc_id, source_document_sha256,
            source_uri, statutory_status, mapping_source, last_reviewed,
            created_by, created_at, updated_at
        ) VALUES (
            'm1', ?, 'LEG-BSA-SEC-63', '1.0', '2026.1.0',
            '2026-01-01', 'BSA', '63', 'Admissibility',
            'Text', ?, 'DOC-1', ?,
            'https://egazette.gov.in', 'IN_FORCE', 'MANUAL_EXAMINER',
            '2026-01-01', 'analyst', '2026-01-01', '2026-01-01'
        )
        """,
        (case_id, valid_hash, valid_hash),
    )
    conn.execute(
        """
        INSERT INTO case_legal_element_evaluations (
            evaluation_id, case_id, mapping_id, element_key, element_name,
            element_description, element_category, requires_human_judgment,
            ordinal, assessment_status, evaluator_id, evaluated_at
        ) VALUES (
            'eval1', ?, 'm1', 'e1', 'Name',
            'Desc', 'TECHNICAL_CONDITION', 0, 1, 'NOT_ASSESSED', 'analyst', '2026-01-01'
        )
        """,
        (case_id,),
    )

    # Insert first link with NULL claim, event, raw_record
    conn.execute(
        """
        INSERT INTO case_legal_element_evidence (
            link_id, case_id, evaluation_id, evidence_id, claim_id, event_id, raw_record_id,
            role, relevance_explanation, created_by, created_at
        ) VALUES ('lnk1', ?, 'eval1', 'ef1', NULL, NULL, NULL, 'SUPPORTING', '', 'analyst', '2026-01-01')
        """,
        (case_id,),
    )

    # Attempt duplicate link with NULL fields -> must be rejected by uq_case_element_evidence_target
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        conn.execute(
            """
            INSERT INTO case_legal_element_evidence (
                link_id, case_id, evaluation_id, evidence_id, claim_id, event_id, raw_record_id,
                role, relevance_explanation, created_by, created_at
            ) VALUES ('lnk2', ?, 'eval1', 'ef1', NULL, NULL, NULL, 'SUPPORTING', '', 'analyst', '2026-01-01')
            """,
            (case_id,),
        )


def test_reserved_sentinels_prohibited_as_identifiers(migrated_case):
    """Verify CHECK constraint rejects reserved sentinel values in identifier columns."""
    conn, case_id = migrated_case
    valid_hash = "c" * 64

    conn.execute(
        """
        INSERT INTO evidence_files (
            evidence_id, case_id, object_hash, object_size_bytes, original_name,
            format, parser_status, created_at
        ) VALUES ('ef1', ?, 'hash', 100, 'disk.img', 'RAW', 'PARSED', '2026-01-01')
        """,
        (case_id,),
    )
    conn.execute(
        """
        INSERT INTO case_legal_mappings (
            mapping_id, case_id, legal_id, legal_version_id, corpus_version,
            snapshot_created_at, act_name, section_number, provision_title,
            statutory_text, statutory_text_hash, source_doc_id, source_document_sha256,
            source_uri, statutory_status, mapping_source, last_reviewed,
            created_by, created_at, updated_at
        ) VALUES (
            'm1', ?, 'LEG-BSA-SEC-63', '1.0', '2026.1.0',
            '2026-01-01', 'BSA', '63', 'Admissibility',
            'Text', ?, 'DOC-1', ?,
            'https://egazette.gov.in', 'IN_FORCE', 'MANUAL_EXAMINER',
            '2026-01-01', 'analyst', '2026-01-01', '2026-01-01'
        )
        """,
        (case_id, valid_hash, valid_hash),
    )
    conn.execute(
        """
        INSERT INTO case_legal_element_evaluations (
            evaluation_id, case_id, mapping_id, element_key, element_name,
            element_description, element_category, requires_human_judgment,
            ordinal, assessment_status, evaluator_id, evaluated_at
        ) VALUES (
            'eval1', ?, 'm1', 'e1', 'Name',
            'Desc', 'TECHNICAL_CONDITION', 0, 1, 'NOT_ASSESSED', 'analyst', '2026-01-01'
        )
        """,
        (case_id,),
    )

    # Attempt to insert reserved sentinel as claim_id
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        conn.execute(
            """
            INSERT INTO case_legal_element_evidence (
                link_id, case_id, evaluation_id, evidence_id, claim_id, event_id, raw_record_id,
                role, relevance_explanation, created_by, created_at
            ) VALUES ('lnk_bad', ?, 'eval1', 'ef1', '<NULL_CLAIM>', NULL, NULL, 'SUPPORTING', '', 'analyst', '2026-01-01')
            """,
            (case_id,),
        )


def test_on_delete_restrict_preserves_grounding_evidence(migrated_case):
    """Verify ON DELETE RESTRICT blocks deleting claims or evidence files while cited."""
    conn, case_id = migrated_case
    valid_hash = "d" * 64

    conn.execute(
        """
        INSERT INTO evidence_files (
            evidence_id, case_id, object_hash, object_size_bytes, original_name,
            format, parser_status, created_at
        ) VALUES ('ef1', ?, 'hash', 100, 'disk.img', 'RAW', 'PARSED', '2026-01-01')
        """,
        (case_id,),
    )
    conn.execute(
        """
        INSERT INTO claims (claim_id, case_id, claim_type, statement, action, created_at)
        VALUES ('cl1', ?, 'UNAUTH_ACCESS', 'SSH login observed', 'LOGIN', '2026-01-01')
        """,
        (case_id,),
    )
    conn.execute(
        """
        INSERT INTO case_legal_mappings (
            mapping_id, case_id, legal_id, legal_version_id, corpus_version,
            snapshot_created_at, act_name, section_number, provision_title,
            statutory_text, statutory_text_hash, source_doc_id, source_document_sha256,
            source_uri, statutory_status, mapping_source, last_reviewed,
            created_by, created_at, updated_at
        ) VALUES (
            'm1', ?, 'LEG-BSA-SEC-63', '1.0', '2026.1.0',
            '2026-01-01', 'BSA', '63', 'Admissibility',
            'Text', ?, 'DOC-1', ?,
            'https://egazette.gov.in', 'IN_FORCE', 'MANUAL_EXAMINER',
            '2026-01-01', 'analyst', '2026-01-01', '2026-01-01'
        )
        """,
        (case_id, valid_hash, valid_hash),
    )
    conn.execute(
        """
        INSERT INTO case_legal_element_evaluations (
            evaluation_id, case_id, mapping_id, element_key, element_name,
            element_description, element_category, requires_human_judgment,
            ordinal, assessment_status, evaluator_id, evaluated_at
        ) VALUES (
            'eval1', ?, 'm1', 'e1', 'Name',
            'Desc', 'TECHNICAL_CONDITION', 0, 1, 'NOT_ASSESSED', 'analyst', '2026-01-01'
        )
        """,
        (case_id,),
    )
    conn.execute(
        """
        INSERT INTO case_legal_element_evidence (
            link_id, case_id, evaluation_id, evidence_id, claim_id, role, created_by, created_at
        ) VALUES ('lnk1', ?, 'eval1', 'ef1', 'cl1', 'SUPPORTING', 'analyst', '2026-01-01')
        """,
        (case_id,),
    )

    # Attempting to delete claim cl1 must be blocked by ON DELETE RESTRICT
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        conn.execute("DELETE FROM claims WHERE claim_id = 'cl1'")

    # Attempting to delete evidence file ef1 must be blocked by ON DELETE RESTRICT
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        conn.execute("DELETE FROM evidence_files WHERE evidence_id = 'ef1'")


def test_audit_immutability_and_parent_case_protection(migrated_case):
    """Verify audit rows cannot be updated/deleted, and parent case cannot be purged via SQL."""
    conn, case_id = migrated_case

    conn.execute(
        """
        INSERT INTO case_legal_audit_history (
            audit_id, case_id, mapping_id, evaluation_id, link_id, action,
            actor_id, previous_state_json, new_state_json, reason, timestamp
        ) VALUES ('aud1', ?, NULL, NULL, NULL, 'MAPPING_CREATED', 'analyst', NULL, '{}', 'test', '2026-01-01')
        """,
        (case_id,),
    )

    # 1. Direct UPDATE on audit table must fail via trigger
    with pytest.raises(sqlite3.IntegrityError, match="records are immutable"):
        conn.execute("UPDATE case_legal_audit_history SET actor_id = 'hacker' WHERE audit_id = 'aud1'")

    # 2. Direct DELETE on audit table must fail via trigger
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted via SQL"):
        conn.execute("DELETE FROM case_legal_audit_history WHERE audit_id = 'aud1'")

    # 3. Parent case DELETE via SQL must be blocked by ON DELETE RESTRICT
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        conn.execute("DELETE FROM cases WHERE case_id = ?", (case_id,))
