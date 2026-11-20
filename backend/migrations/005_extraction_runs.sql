-- ForensicLens Migration 005: extraction_runs
-- Migration: 005_extraction_runs.sql
-- Database target: SQLite 3.35+
-- Specification: Step 10 Phase B1 — Extraction-run provenance
--
-- Adds an append-only provenance record for every claim-extraction attempt
-- (completed or failed) and links extracted claims to the run that produced them.
--
-- Compatibility:
--   * Purely additive: one new table, one new NULLABLE column on claims, indexes
--     and triggers. No table rebuild, no change to existing rows.
--   * Claims extracted before this migration keep extraction_run_id = NULL,
--     meaning "extracted before extraction-run provenance was recorded".
--   * Code that does not know about extraction runs keeps working: the new
--     claims column is nullable and defaults to NULL.
--
-- Design notes:
--   * A run row is written exactly once, when the run has finished (COMPLETED or
--     FAILED), and is immutable afterwards. Mutable job state for a future
--     asynchronous job API belongs in a separate jobs table, not here.
--   * raw_output_text is NULL unless raw-output retention is explicitly enabled;
--     raw_output_sha256 and result_json are always recorded when output exists.

CREATE TABLE IF NOT EXISTS extraction_runs (
    extraction_run_id         TEXT    NOT NULL PRIMARY KEY,
    case_id                   TEXT    NOT NULL REFERENCES cases (case_id),
    investigation_id          TEXT,
    status                    TEXT    NOT NULL CHECK (status IN ('COMPLETED', 'FAILED')),
    error_category            TEXT,
    error_message             TEXT,
    query_text                TEXT    NOT NULL,
    query_sha256              TEXT    NOT NULL,
    retrieval_mode            TEXT,
    retrieval_limit           INTEGER,
    provider                  TEXT    NOT NULL,
    model_identifier          TEXT,
    model_sha256              TEXT,
    model_file_name           TEXT,
    model_size_bytes          INTEGER,
    runtime_version           TEXT,
    extraction_method         TEXT,
    prompt_version            TEXT    NOT NULL,
    output_schema_version     TEXT    NOT NULL,
    extraction_config_json    TEXT    NOT NULL DEFAULT '{}',
    evidence_candidate_count  INTEGER NOT NULL DEFAULT 0 CHECK (evidence_candidate_count >= 0),
    evidence_included_count   INTEGER NOT NULL DEFAULT 0 CHECK (evidence_included_count >= 0),
    evidence_omitted_count    INTEGER NOT NULL DEFAULT 0 CHECK (evidence_omitted_count >= 0),
    evidence_truncated_count  INTEGER NOT NULL DEFAULT 0 CHECK (evidence_truncated_count >= 0),
    claims_extracted_count    INTEGER NOT NULL DEFAULT 0 CHECK (claims_extracted_count >= 0),
    claims_rejected_count     INTEGER NOT NULL DEFAULT 0 CHECK (claims_rejected_count >= 0),
    warnings_json             TEXT    NOT NULL DEFAULT '[]',
    raw_output_sha256         TEXT,
    raw_output_chars          INTEGER,
    raw_output_text           TEXT,
    result_json               TEXT,
    started_at                TEXT    NOT NULL,
    completed_at              TEXT    NOT NULL,
    CHECK (status = 'FAILED' OR error_category IS NULL)
);

CREATE INDEX IF NOT EXISTS idx_extraction_runs_case_started
    ON extraction_runs (case_id, started_at);

ALTER TABLE claims ADD COLUMN extraction_run_id TEXT REFERENCES extraction_runs (extraction_run_id);

CREATE INDEX IF NOT EXISTS idx_claims_extraction_run
    ON claims (extraction_run_id);

-- Extraction runs are append-only audit records.
CREATE TRIGGER IF NOT EXISTS trg_prevent_extraction_run_update
BEFORE UPDATE ON extraction_runs
BEGIN
    SELECT RAISE(FAIL, 'extraction_runs records are immutable and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_prevent_extraction_run_delete
BEFORE DELETE ON extraction_runs
BEGIN
    SELECT RAISE(FAIL, 'extraction_runs table is append-only: records are immutable and cannot be deleted');
END;

-- Once a claim is linked to its extraction run, the link cannot be changed.
CREATE TRIGGER IF NOT EXISTS trg_prevent_claim_run_relink
BEFORE UPDATE OF extraction_run_id ON claims
WHEN OLD.extraction_run_id IS NOT NULL
BEGIN
    SELECT RAISE(FAIL, 'claims.extraction_run_id is immutable once set');
END;
