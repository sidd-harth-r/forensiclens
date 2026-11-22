-- ForensicLens Migration 007: case_legal_mappings
-- Migration: 007_case_legal_mappings.sql
-- Database target: SQLite 3.35+
-- Specification: Milestone B4.3.5.3 — Case-Specific Legal Mapping
--
-- Purely additive migration introducing case-specific statutory mappings,
-- element evaluations, forensically grounded evidence links, and audit history.

PRAGMA foreign_keys = ON;

----------------------------------------------------------------------
-- 0. Preflight Verification & Composite Uniqueness Indexes
-- Verifies existing data integrity before adding composite indexes.
-- Fails safely with a genuine failing CHECK constraint if duplicate keys exist.
----------------------------------------------------------------------

CREATE TEMP TABLE _val_preflight_check (
    assertion_name TEXT PRIMARY KEY,
    duplicate_count INTEGER NOT NULL CHECK (duplicate_count == 0)
);

-- Preflight 1: Verify uniqueness in evidence_files (case_id, evidence_id)
INSERT INTO _val_preflight_check (assertion_name, duplicate_count)
SELECT 'evidence_files (case_id, evidence_id)', COUNT(*) FROM (
    SELECT 1 FROM evidence_files GROUP BY case_id, evidence_id HAVING COUNT(*) > 1
);

-- Preflight 2: Verify uniqueness in claims (case_id, claim_id)
INSERT INTO _val_preflight_check (assertion_name, duplicate_count)
SELECT 'claims (case_id, claim_id)', COUNT(*) FROM (
    SELECT 1 FROM claims GROUP BY case_id, claim_id HAVING COUNT(*) > 1
);

-- Preflight 3: Verify uniqueness in events (case_id, event_id)
INSERT INTO _val_preflight_check (assertion_name, duplicate_count)
SELECT 'events (case_id, event_id)', COUNT(*) FROM (
    SELECT 1 FROM events GROUP BY case_id, event_id HAVING COUNT(*) > 1
);

-- Preflight 4: Verify uniqueness in raw_records (case_id, raw_record_id)
INSERT INTO _val_preflight_check (assertion_name, duplicate_count)
SELECT 'raw_records (case_id, raw_record_id)', COUNT(*) FROM (
    SELECT 1 FROM raw_records GROUP BY case_id, raw_record_id HAVING COUNT(*) > 1
);

DROP TABLE _val_preflight_check;

-- Tracking table for composite indexes created by migration 007
CREATE TABLE IF NOT EXISTS case_legal_index_ownership (
    index_name TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

-- Composite unique indexes on existing tables to support composite foreign keys.
-- Only records in case_legal_index_ownership if the index does not already exist.
INSERT OR IGNORE INTO case_legal_index_ownership (index_name, created_at)
SELECT 'uq_cases_case_id', strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_cases_case_id');

CREATE UNIQUE INDEX IF NOT EXISTS uq_cases_case_id
    ON cases (case_id);

INSERT OR IGNORE INTO case_legal_index_ownership (index_name, created_at)
SELECT 'uq_evidence_files_case_evidence', strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_evidence_files_case_evidence');

CREATE UNIQUE INDEX IF NOT EXISTS uq_evidence_files_case_evidence
    ON evidence_files (case_id, evidence_id);

INSERT OR IGNORE INTO case_legal_index_ownership (index_name, created_at)
SELECT 'uq_claims_case_claim', strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_claims_case_claim');

CREATE UNIQUE INDEX IF NOT EXISTS uq_claims_case_claim
    ON claims (case_id, claim_id);

INSERT OR IGNORE INTO case_legal_index_ownership (index_name, created_at)
SELECT 'uq_events_case_event', strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_events_case_event');

CREATE UNIQUE INDEX IF NOT EXISTS uq_events_case_event
    ON events (case_id, event_id);

INSERT OR IGNORE INTO case_legal_index_ownership (index_name, created_at)
SELECT 'uq_raw_records_case_raw', strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_raw_records_case_raw');

CREATE UNIQUE INDEX IF NOT EXISTS uq_raw_records_case_raw
    ON raw_records (case_id, raw_record_id);

----------------------------------------------------------------------
-- 1. case_legal_mappings
-- Captures statutory provisions mapped to this case with full frozen snapshots
-- and canonical temporal assessment results and inputs.
----------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_legal_mappings (
    mapping_id                      TEXT    NOT NULL PRIMARY KEY CHECK (length(trim(mapping_id)) > 0),
    case_id                         TEXT    NOT NULL CHECK (length(trim(case_id)) > 0),
    legal_id                        TEXT    NOT NULL CHECK (length(trim(legal_id)) > 0),
    legal_version_id                TEXT    NOT NULL CHECK (length(trim(legal_version_id)) > 0),
    corpus_version                  TEXT    NOT NULL CHECK (length(trim(corpus_version)) > 0),
    snapshot_created_at             TEXT    NOT NULL CHECK (length(trim(snapshot_created_at)) > 0),
    act_name                        TEXT    NOT NULL,
    act_number                      TEXT,
    act_year                        INTEGER,
    section_number                  TEXT    NOT NULL,
    provision_title                 TEXT    NOT NULL,
    statutory_text                  TEXT    NOT NULL,
    statutory_text_hash             TEXT    NOT NULL CHECK (length(statutory_text_hash) = 64),
    source_doc_id                   TEXT    NOT NULL CHECK (length(trim(source_doc_id)) > 0),
    source_document_sha256          TEXT    NOT NULL CHECK (length(source_document_sha256) = 64),
    source_uri                      TEXT    NOT NULL CHECK (length(trim(source_uri)) > 0),
    enactment_date                  TEXT,
    effective_from                  TEXT,
    effective_to                    TEXT,
    statutory_status                TEXT    NOT NULL CHECK (
                                    statutory_status IN ('IN_FORCE', 'SUPERSEDED', 'STRUCK_DOWN', 'REPEALED')),
    case_temporal_status            TEXT    CHECK (
                                    case_temporal_status IS NULL OR case_temporal_status IN (
                                    'CURRENT_IN_FORCE', 'NOT_COMMENCED_ON_DATE', 'HISTORICAL_SUPERSEDED',
                                    'HISTORICAL_STRUCK_DOWN', 'UNRESOLVED_TRANSITIONAL', 'HUMAN_REVIEW_REQUIRED')),
    temporal_proceeding_date        TEXT,
    temporal_proceeding_type        TEXT    CHECK (
                                    temporal_proceeding_type IS NULL OR temporal_proceeding_type IN (
                                    'INVESTIGATION', 'TRIAL', 'INQUIRY')),
    temporal_conduct_date           TEXT,
    temporal_proceeding_institution_date TEXT,
    temporal_pending_at_commencement INTEGER CHECK (
                                    temporal_pending_at_commencement IS NULL OR temporal_pending_at_commencement IN (0, 1)),
    temporal_transitional_facts_json TEXT NOT NULL DEFAULT '{}',
    temporal_explanation            TEXT    NOT NULL DEFAULT '',
    temporal_unresolved_facts_json       TEXT NOT NULL DEFAULT '[]',
    relevance_score                 REAL    CHECK (
                                    relevance_score IS NULL OR (relevance_score >= 0.0 AND relevance_score <= 1.0)),
    coverage_summary                TEXT    NOT NULL DEFAULT '',
    caveat_notes                    TEXT    NOT NULL DEFAULT '',
    mapping_source                  TEXT    NOT NULL CHECK (
                                    mapping_source IN ('MANUAL_EXAMINER', 'DISCOVERY_CANDIDATE')),
    mapping_status                  TEXT    NOT NULL DEFAULT 'ACTIVE' CHECK (
                                    mapping_status IN ('ACTIVE', 'ARCHIVED')),
    last_reviewed                   TEXT    NOT NULL,
    created_by                      TEXT    NOT NULL CHECK (length(trim(created_by)) > 0),
    created_at                      TEXT    NOT NULL,
    updated_at                      TEXT    NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases (case_id) ON DELETE CASCADE,
    UNIQUE (case_id, mapping_id),
    UNIQUE (case_id, legal_id, legal_version_id)
);

CREATE INDEX IF NOT EXISTS idx_case_legal_mappings_case
    ON case_legal_mappings (case_id, relevance_score DESC);

CREATE INDEX IF NOT EXISTS idx_case_legal_mappings_legal
    ON case_legal_mappings (legal_id, legal_version_id);

----------------------------------------------------------------------
-- 2. case_legal_element_evaluations
-- Evaluates statutory elements per mapped provision against forensic findings.
----------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_legal_element_evaluations (
    evaluation_id                   TEXT    NOT NULL PRIMARY KEY CHECK (length(trim(evaluation_id)) > 0),
    case_id                         TEXT    NOT NULL CHECK (length(trim(case_id)) > 0),
    mapping_id                      TEXT    NOT NULL CHECK (length(trim(mapping_id)) > 0),
    element_key                     TEXT    NOT NULL CHECK (length(trim(element_key)) > 0),
    element_name                    TEXT    NOT NULL,
    element_description             TEXT    NOT NULL,
    element_category                TEXT    NOT NULL CHECK (
                                    element_category IN ('ACTUS_REUS', 'MENS_REA', 'TECHNICAL_CONDITION',
                                                        'PROCEDURAL', 'JURISDICTIONAL', 'EVIDENTIARY')),
    requires_human_judgment         INTEGER NOT NULL CHECK (requires_human_judgment IN (0, 1)),
    ordinal                         INTEGER NOT NULL DEFAULT 1,
    assessment_status               TEXT    NOT NULL DEFAULT 'NOT_ASSESSED' CHECK (
                                    assessment_status IN ('SUPPORTED', 'CONTRADICTED', 'INSUFFICIENT_EVIDENCE', 'NOT_ASSESSED')),
    assessment_notes                TEXT    NOT NULL DEFAULT '',
    evaluator_id                    TEXT    NOT NULL CHECK (length(trim(evaluator_id)) > 0),
    evaluated_at                    TEXT    NOT NULL,
    FOREIGN KEY (case_id, mapping_id) REFERENCES case_legal_mappings (case_id, mapping_id) ON DELETE CASCADE,
    UNIQUE (case_id, evaluation_id),
    UNIQUE (mapping_id, element_key)
);

CREATE INDEX IF NOT EXISTS idx_case_element_eval_mapping
    ON case_legal_element_evaluations (mapping_id, ordinal);

CREATE INDEX IF NOT EXISTS idx_case_element_eval_status
    ON case_legal_element_evaluations (case_id, assessment_status);

----------------------------------------------------------------------
-- 3. case_legal_element_evidence
-- Grounds evaluations in case evidence files, claims, events, and raw records.
-- Enforces ON DELETE RESTRICT on targets to prevent accidental loss of provenance.
-- Prohibits sentinel values in ID columns to prevent collision with NULL normalization.
----------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_legal_element_evidence (
    link_id                         TEXT    NOT NULL PRIMARY KEY CHECK (length(trim(link_id)) > 0),
    case_id                         TEXT    NOT NULL CHECK (length(trim(case_id)) > 0),
    evaluation_id                   TEXT    NOT NULL CHECK (length(trim(evaluation_id)) > 0),
    evidence_id                     TEXT    NOT NULL CHECK (length(trim(evidence_id)) > 0),
    claim_id                        TEXT    CHECK (
                                    claim_id IS NULL OR (
                                        length(trim(claim_id)) > 0 AND claim_id NOT IN ('<NULL_CLAIM>', '__NULL_CLAIM__')
                                    )),
    event_id                        TEXT    CHECK (
                                    event_id IS NULL OR (
                                        length(trim(event_id)) > 0 AND event_id NOT IN ('<NULL_EVENT>', '__NULL_EVENT__')
                                    )),
    raw_record_id                   TEXT    CHECK (
                                    raw_record_id IS NULL OR (
                                        length(trim(raw_record_id)) > 0 AND raw_record_id NOT IN ('<NULL_RAW>', '__NULL_RAW__')
                                    )),
    role                            TEXT    NOT NULL DEFAULT 'SUPPORTING' CHECK (
                                    role IN ('SUPPORTING', 'CONTRADICTING', 'CONTEXTUAL')),
    relevance_explanation           TEXT    NOT NULL DEFAULT '',
    created_by                      TEXT    NOT NULL CHECK (length(trim(created_by)) > 0),
    created_at                      TEXT    NOT NULL,
    FOREIGN KEY (case_id, evaluation_id) REFERENCES case_legal_element_evaluations (case_id, evaluation_id) ON DELETE CASCADE,
    FOREIGN KEY (case_id, evidence_id) REFERENCES evidence_files (case_id, evidence_id) ON DELETE RESTRICT,
    FOREIGN KEY (case_id, claim_id) REFERENCES claims (case_id, claim_id) ON DELETE RESTRICT,
    FOREIGN KEY (case_id, event_id) REFERENCES events (case_id, event_id) ON DELETE RESTRICT,
    FOREIGN KEY (case_id, raw_record_id) REFERENCES raw_records (case_id, raw_record_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_case_element_evidence_eval
    ON case_legal_element_evidence (evaluation_id);

CREATE INDEX IF NOT EXISTS idx_case_element_evidence_claim
    ON case_legal_element_evidence (case_id, claim_id);

-- Enforceable Unique Expression Index with Reserved Sentinels:
-- Prevents duplicate links even when nullable target identifiers are NULL.
CREATE UNIQUE INDEX IF NOT EXISTS uq_case_element_evidence_target
    ON case_legal_element_evidence (
        evaluation_id,
        evidence_id,
        COALESCE(claim_id, '<NULL_CLAIM>'),
        COALESCE(event_id, '<NULL_EVENT>'),
        COALESCE(raw_record_id, '<NULL_RAW>'),
        role
    );

----------------------------------------------------------------------
-- 4. case_legal_audit_history
-- Append-only audit trail recording every legal mapping, evaluation, and evidence link event.
-- References cases ON DELETE RESTRICT: direct SQL deletion of the parent case is blocked
-- while audit records exist, preserving audit immutability without execution-order assumptions.
----------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_legal_audit_history (
    audit_id                        TEXT    NOT NULL PRIMARY KEY CHECK (length(trim(audit_id)) > 0),
    case_id                         TEXT    NOT NULL CHECK (length(trim(case_id)) > 0),
    mapping_id                      TEXT,
    evaluation_id                   TEXT,
    link_id                         TEXT,
    action                          TEXT    NOT NULL CHECK (
                                    action IN ('MAPPING_CREATED', 'MAPPING_UPDATED', 'MAPPING_ARCHIVED', 'MAPPING_DELETED',
                                               'ELEMENT_ASSESSED', 'EVIDENCE_LINKED', 'EVIDENCE_UNLINKED')),
    actor_id                        TEXT    NOT NULL CHECK (length(trim(actor_id)) > 0),
    previous_state_json             TEXT,
    new_state_json                  TEXT    NOT NULL,
    reason                          TEXT    NOT NULL DEFAULT '',
    timestamp                       TEXT    NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases (case_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_case_legal_audit_case
    ON case_legal_audit_history (case_id, timestamp DESC);

-- Trigger: Prevent updates on audit log
CREATE TRIGGER IF NOT EXISTS trg_prevent_case_legal_audit_update
BEFORE UPDATE ON case_legal_audit_history
BEGIN
    SELECT RAISE(FAIL, 'case_legal_audit_history records are immutable and cannot be updated');
END;

-- Trigger: Prevent deletions on audit log
CREATE TRIGGER IF NOT EXISTS trg_prevent_case_legal_audit_delete
BEFORE DELETE ON case_legal_audit_history
BEGIN
    SELECT RAISE(FAIL, 'case_legal_audit_history is immutable: audit records cannot be deleted via SQL');
END;
