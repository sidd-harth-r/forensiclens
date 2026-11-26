"""
Hash-Chained Immutable Forensic Audit Service (FR-23).

Appends canonical SHA-256 hash-chained records into `audit_records` for every
material forensic operation and provides deterministic chain verification to
detect record modification, deletion, insertion, or reordering.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

GENESIS_PREV_HASH = "0" * 64


def _canonical_json(metadata: Optional[dict[str, Any]]) -> str:
    return json.dumps(metadata or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _compute_record_hash(
    *,
    case_id: str,
    sequence_no: int,
    event_type: str,
    actor_id: Optional[str],
    object_type: Optional[str],
    object_id: Optional[str],
    metadata_json: str,
    prev_hash: Optional[str],
    created_at: str,
) -> str:
    canonical = "|".join(
        [
            case_id,
            str(sequence_no),
            event_type,
            actor_id or "",
            object_type or "",
            object_id or "",
            metadata_json,
            prev_hash or GENESIS_PREV_HASH,
            created_at,
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditService:
    """Case-scoped hash-chained audit writer and verifier."""

    @staticmethod
    def record_event(
        conn: sqlite3.Connection,
        case_id: str,
        *,
        event_type: str,
        actor_id: str = "system",
        object_type: Optional[str] = None,
        object_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        conn.row_factory = sqlite3.Row
        now_utc = datetime.now(timezone.utc).isoformat()
        audit_id = f"AUD_{uuid.uuid4().hex[:16].upper()}"
        meta_json = _canonical_json(metadata)

        with conn:
            last_row = conn.execute(
                """
                SELECT sequence_no, record_hash
                FROM audit_records
                WHERE case_id = ?
                ORDER BY sequence_no DESC
                LIMIT 1
                """,
                (case_id,),
            ).fetchone()
            seq_no = int(last_row["sequence_no"]) + 1 if last_row else 1
            prev_hash = str(last_row["record_hash"]) if last_row else GENESIS_PREV_HASH

            rec_hash = _compute_record_hash(
                case_id=case_id,
                sequence_no=seq_no,
                event_type=event_type,
                actor_id=actor_id,
                object_type=object_type,
                object_id=object_id,
                metadata_json=meta_json,
                prev_hash=prev_hash,
                created_at=now_utc,
            )

            conn.execute(
                """
                INSERT INTO audit_records (
                    audit_id, case_id, sequence_no, event_type, actor_id,
                    object_type, object_id, metadata_json, prev_hash, record_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    case_id,
                    seq_no,
                    event_type,
                    actor_id,
                    object_type,
                    object_id,
                    meta_json,
                    prev_hash,
                    rec_hash,
                    now_utc,
                ),
            )

        return {
            "auditId": audit_id,
            "caseId": case_id,
            "sequenceNo": seq_no,
            "eventType": event_type,
            "actorId": actor_id,
            "objectType": object_type,
            "objectId": object_id,
            "prevHash": prev_hash,
            "recordHash": rec_hash,
            "createdAt": now_utc,
        }

    @staticmethod
    def list_records(
        conn: sqlite3.Connection,
        case_id: str,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT audit_id, case_id, sequence_no, event_type, actor_id,
                   object_type, object_id, metadata_json, prev_hash, record_hash, created_at
            FROM audit_records
            WHERE case_id = ?
            ORDER BY sequence_no ASC
            LIMIT ?
            """,
            (case_id, max(1, min(limit, 1000))),
        ).fetchall()
        items = []
        for r in rows:
            try:
                meta = json.loads(r["metadata_json"])
            except Exception:
                meta = {}
            items.append(
                {
                    "auditId": r["audit_id"],
                    "caseId": r["case_id"],
                    "sequenceNo": int(r["sequence_no"]),
                    "eventType": r["event_type"],
                    "actorId": r["actor_id"],
                    "objectType": r["object_type"],
                    "objectId": r["object_id"],
                    "metadata": meta,
                    "prevHash": r["prev_hash"],
                    "recordHash": r["record_hash"],
                    "createdAt": r["created_at"],
                }
            )
        return items

    @staticmethod
    def verify_chain(conn: sqlite3.Connection, case_id: str) -> dict[str, Any]:
        """
        Verify entire case hash chain sequentially. Detects modified fields/metadata,
        deleted gaps, inserted gaps, or reordered rows.
        """
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT audit_id, case_id, sequence_no, event_type, actor_id,
                   object_type, object_id, metadata_json, prev_hash, record_hash, created_at
            FROM audit_records
            WHERE case_id = ?
            ORDER BY rowid ASC
            """,
            (case_id,),
        ).fetchall()

        anomalies: list[dict[str, Any]] = []
        expected_seq = 1
        expected_prev = GENESIS_PREV_HASH
        head_hash = GENESIS_PREV_HASH

        for row in rows:
            seq = int(row["sequence_no"])
            aid = row["audit_id"]

            if seq != expected_seq:
                anomalies.append(
                    {
                        "auditId": aid,
                        "sequenceNo": seq,
                        "issue": "SEQUENCE_DISCONTINUITY_OR_REORDER",
                        "expectedSequenceNo": expected_seq,
                        "actualSequenceNo": seq,
                    }
                )

            if (row["prev_hash"] or "") != expected_prev:
                anomalies.append(
                    {
                        "auditId": aid,
                        "sequenceNo": seq,
                        "issue": "PREV_HASH_LINK_MISMATCH",
                        "expectedPrevHash": expected_prev,
                        "actualPrevHash": row["prev_hash"],
                    }
                )

            recomputed = _compute_record_hash(
                case_id=row["case_id"],
                sequence_no=seq,
                event_type=row["event_type"],
                actor_id=row["actor_id"],
                object_type=row["object_type"],
                object_id=row["object_id"],
                metadata_json=row["metadata_json"],
                prev_hash=row["prev_hash"],
                created_at=row["created_at"],
            )
            if recomputed != row["record_hash"]:
                anomalies.append(
                    {
                        "auditId": aid,
                        "sequenceNo": seq,
                        "issue": "RECORD_HASH_TAMPER_DETECTED",
                        "expectedRecordHash": recomputed,
                        "storedRecordHash": row["record_hash"],
                    }
                )

            expected_seq = seq + 1
            expected_prev = row["record_hash"]
            head_hash = row["record_hash"]

        return {
            "caseId": case_id,
            "valid": len(anomalies) == 0,
            "recordCount": len(rows),
            "headHash": head_hash,
            "anomalies": anomalies,
        }
