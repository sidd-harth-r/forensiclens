"""
SQLite-Backed Investigation & Job State Manager (FR-13).

Manages asynchronous/pollable investigation workflow jobs using the case database's
`investigations` and `jobs` tables cleanly, supporting stage heartbeats, explicit
errors, retries, and complete provenance.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Optional


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobManager:
    """Case-scoped SQLite persistence manager for investigations and background jobs."""

    def create_investigation(
        self,
        conn: sqlite3.Connection,
        case_id: str,
        *,
        query_text: str,
        privacy_level: str = "L1",
        query_ir: Optional[dict[str, Any]] = None,
        intent: Optional[str] = None,
        job_type: str = "INVESTIGATION",
    ) -> dict[str, str]:
        inv_id = f"INV_{uuid.uuid4().hex[:12].upper()}"
        job_id = f"JOB_{uuid.uuid4().hex[:12].upper()}"
        now = _now_utc()
        ir_json = json.dumps(query_ir) if query_ir is not None else None
        allowed_job_types = {"INVESTIGATION", "INGESTION", "INDEX_REBUILD", "REPORT", "BENCHMARK"}
        normalized_job_type = job_type if job_type in allowed_job_types else "INVESTIGATION"
        normalized_priv = privacy_level if privacy_level in {"L0", "L1", "L2", "L3"} else "L1"

        with conn:
            conn.execute(
                """
                INSERT INTO investigations (
                    investigation_id, case_id, query_text, query_ir_json, intent,
                    privacy_level, status, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (inv_id, case_id, query_text, ir_json, intent, normalized_priv, "QUEUED", now),
            )
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, case_id, investigation_id, job_type, status,
                    progress_stage, attempt, started_at, heartbeat_at, finished_at,
                    error_code, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, NULL, ?, NULL, NULL, ?)
                """,
                (job_id, case_id, inv_id, normalized_job_type, "QUEUED", "QUEUED", now, now),
            )
        return {"investigationId": inv_id, "jobId": job_id}

    def update_stage(
        self,
        conn: sqlite3.Connection,
        job_id: str,
        stage: str,
        *,
        status: str = "RUNNING",
        investigation_id: Optional[str] = None,
        query_ir: Optional[dict[str, Any]] = None,
        intent: Optional[str] = None,
    ) -> None:
        now = _now_utc()
        with conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?,
                    progress_stage = ?,
                    started_at = COALESCE(started_at, ?),
                    heartbeat_at = ?
                WHERE job_id = ?
                """,
                (status, stage, now, now, job_id),
            )
            if investigation_id:
                if query_ir is not None:
                    conn.execute(
                        """
                        UPDATE investigations
                        SET status = ?, query_ir_json = ?, intent = COALESCE(?, intent)
                        WHERE investigation_id = ?
                        """,
                        (status, json.dumps(query_ir), intent, investigation_id),
                    )
                else:
                    conn.execute(
                        "UPDATE investigations SET status = ? WHERE investigation_id = ?",
                        (status, investigation_id),
                    )

    def complete_job(
        self,
        conn: sqlite3.Connection,
        job_id: str,
        investigation_id: Optional[str] = None,
    ) -> None:
        now = _now_utc()
        with conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'COMPLETED', progress_stage = 'COMPLETED',
                    heartbeat_at = ?, finished_at = ?, error_code = NULL
                WHERE job_id = ?
                """,
                (now, now, job_id),
            )
            if investigation_id:
                conn.execute(
                    "UPDATE investigations SET status = 'COMPLETED', completed_at = ? WHERE investigation_id = ?",
                    (now, investigation_id),
                )

    def fail_job(
        self,
        conn: sqlite3.Connection,
        job_id: str,
        error_code: str,
        *,
        stage: str = "FAILED",
        investigation_id: Optional[str] = None,
    ) -> None:
        now = _now_utc()
        with conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'FAILED', progress_stage = ?,
                    heartbeat_at = ?, finished_at = ?, error_code = ?
                WHERE job_id = ?
                """,
                (stage, now, now, error_code[:128], job_id),
            )
            if investigation_id:
                conn.execute(
                    "UPDATE investigations SET status = 'FAILED', completed_at = ? WHERE investigation_id = ?",
                    (now, investigation_id),
                )

    def increment_retry(self, conn: sqlite3.Connection, job_id: str) -> int:
        now = _now_utc()
        with conn:
            conn.execute(
                """
                UPDATE jobs
                SET attempt = attempt + 1, status = 'QUEUED', progress_stage = 'RETRY_QUEUED',
                    heartbeat_at = ?, error_code = NULL, finished_at = NULL
                WHERE job_id = ?
                """,
                (now, job_id),
            )
        row = conn.execute("SELECT attempt FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return int(row[0]) if row else 1

    def get_investigation_status(
        self,
        conn: sqlite3.Connection,
        case_id: str,
        investigation_id: str,
    ) -> Optional[dict[str, Any]]:
        conn.row_factory = sqlite3.Row
        inv = conn.execute(
            """
            SELECT investigation_id, case_id, query_text, query_ir_json, intent,
                   privacy_level, status, created_at, completed_at
            FROM investigations
            WHERE case_id = ? AND investigation_id = ?
            """,
            (case_id, investigation_id),
        ).fetchone()
        if not inv:
            return None

        job = conn.execute(
            """
            SELECT job_id, job_type, status, progress_stage, attempt,
                   started_at, heartbeat_at, finished_at, error_code, created_at
            FROM jobs
            WHERE case_id = ? AND investigation_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (case_id, investigation_id),
        ).fetchone()

        parsed_ir = None
        if inv["query_ir_json"]:
            try:
                parsed_ir = json.loads(inv["query_ir_json"])
            except Exception:
                parsed_ir = None

        return {
            "investigationId": inv["investigation_id"],
            "caseId": inv["case_id"],
            "queryText": inv["query_text"],
            "queryIR": parsed_ir,
            "intent": inv["intent"],
            "privacyLevel": inv["privacy_level"],
            "status": inv["status"],
            "createdAt": inv["created_at"],
            "completedAt": inv["completed_at"],
            "job": {
                "jobId": job["job_id"],
                "jobType": job["job_type"],
                "status": job["status"],
                "progressStage": job["progress_stage"],
                "attempt": job["attempt"],
                "startedAt": job["started_at"],
                "heartbeatAt": job["heartbeat_at"],
                "finishedAt": job["finished_at"],
                "errorCode": job["error_code"],
            }
            if job
            else None,
        }
