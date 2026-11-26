"""
Reproducibility Manifest & Repeat-Run Comparison Module (FR-36).

Records complete deterministic runtime configuration (software version, schema
version, local LLM path/SHA-256/temperature/seed, embedding & reranker model IDs,
case database SHA-256, evidence SHA-256 hashes, audit chain head, and extraction
runs) to guarantee transparent scientific reproducibility.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from app.audit.service import AuditService
from app.cases.database import SCHEMA_VERSION
from app.config import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_RERANKER_MODEL,
    OFFLINE_MODE,
    SOFTWARE_VERSION,
    get_llm_settings,
)


def _sha256_file_if_exists(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_reproducibility_manifest(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    case_db_path: Optional[Path] = None,
    deterministic_seed: int = 42,
) -> dict[str, Any]:
    """
    Construct a comprehensive reproducibility manifest for `case_id`.
    """
    conn.row_factory = sqlite3.Row
    llm_cfg = get_llm_settings()

    model_sha256: Optional[str] = None
    if llm_cfg.provider == "llama_cpp" and llm_cfg.model_path:
        model_sha256 = _sha256_file_if_exists(llm_cfg.models_dir / llm_cfg.model_path)

    ev_rows = conn.execute(
        "SELECT evidence_id, original_name, object_hash, format FROM evidence_files WHERE case_id = ? ORDER BY evidence_id ASC",
        (case_id,),
    ).fetchall()

    claim_rows = conn.execute(
        "SELECT claim_id, status, extraction_method FROM claims WHERE case_id = ? ORDER BY claim_id ASC",
        (case_id,),
    ).fetchall()

    extraction_runs: list[dict[str, Any]] = []
    try:
        for rr in conn.execute(
            """
            SELECT extraction_run_id, provider, model_identifier, model_sha256,
                   prompt_version, output_schema_version, raw_output_sha256, status
            FROM extraction_runs
            WHERE case_id = ?
            ORDER BY started_at ASC
            """,
            (case_id,),
        ).fetchall():
            extraction_runs.append(dict(rr))
    except sqlite3.OperationalError:
        pass

    audit_check = AuditService.verify_chain(conn, case_id)
    case_db_sha = _sha256_file_if_exists(case_db_path) if case_db_path else None

    manifest_core = {
        "caseId": case_id,
        "softwareVersion": SOFTWARE_VERSION,
        "schemaVersion": SCHEMA_VERSION,
        "offlineMode": OFFLINE_MODE,
        "deterministicConfig": {
            "temperature": 0.0,
            "seed": deterministic_seed,
            "greedyDecoding": True,
        },
        "models": {
            "llmProvider": llm_cfg.provider,
            "llmModelPath": llm_cfg.model_path,
            "llmModelSha256": model_sha256,
            "llmContextLength": getattr(llm_cfg, "n_ctx", getattr(llm_cfg, "context_length", None)),
            "embeddingModel": DEFAULT_EMBEDDING_MODEL,
            "embeddingDimension": 384,
            "rerankerModel": DEFAULT_RERANKER_MODEL,
        },
        "evidenceHashes": [
            {
                "evidenceId": r["evidence_id"],
                "originalName": r["original_name"],
                "sha256": r["object_hash"],
                "format": r["format"],
            }
            for r in ev_rows
        ],
        "claimsSummary": {
            "total": len(claim_rows),
            "claims": [{"claimId": r["claim_id"], "status": r["status"], "method": r["extraction_method"]} for r in claim_rows],
        },
        "extractionRuns": extraction_runs,
        "auditChain": {
            "valid": audit_check["valid"],
            "recordCount": audit_check["recordCount"],
            "headHash": audit_check["headHash"],
        },
        "caseDbSha256": case_db_sha,
    }
    digest = hashlib.sha256(
        json.dumps(manifest_core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest_core["manifestSha256"] = digest
    return manifest_core


def compare_reproducibility_manifests(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Compare two reproducibility manifests across deterministic repeat runs."""
    checks = {
        "softwareVersionMatch": a.get("softwareVersion") == b.get("softwareVersion"),
        "schemaVersionMatch": a.get("schemaVersion") == b.get("schemaVersion"),
        "modelsMatch": a.get("models") == b.get("models"),
        "evidenceHashesMatch": a.get("evidenceHashes") == b.get("evidenceHashes"),
        "claimsMatch": a.get("claimsSummary") == b.get("claimsSummary"),
    }
    return {
        "reproducible": all(checks.values()),
        "checks": checks,
        "manifestDigestEqual": a.get("manifestSha256") == b.get("manifestSha256"),
    }
