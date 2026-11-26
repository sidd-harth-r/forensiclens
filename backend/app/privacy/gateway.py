"""
Privacy & Pseudonymization Gateway Service (FR-30).

Implements configurable case privacy tiers L0..L3:
- L0: Unredacted (requires explicit confirmation timestamp `l0_confirmed_at`)
- L1: PII / credentials masked (default balanced forensic mode)
- L2: L1 + usernames, hostnames, and public IPs pseudonymized consistently
- L3: Maximum masking across all IPs, users, hosts, and sensitive PII
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.privacy.detector import detect_pii_spans
from app.privacy.vault import CasePrivacyVault

VALID_PRIVACY_LEVELS = {"L0", "L1", "L2", "L3"}
DEFAULT_PRIVACY_LEVEL = "L2"


def get_case_privacy_config(conn: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT case_id, level, l0_confirmed_at, updated_at FROM privacy_configs WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    if row is None:
        return {
            "caseId": case_id,
            "level": DEFAULT_PRIVACY_LEVEL,
            "l0ConfirmedAt": None,
            "updatedAt": None,
            "isDefault": True,
        }
    return {
        "caseId": row["case_id"],
        "level": row["level"],
        "l0ConfirmedAt": row["l0_confirmed_at"],
        "updatedAt": row["updated_at"],
        "isDefault": False,
    }


def set_case_privacy_config(
    conn: sqlite3.Connection,
    case_id: str,
    *,
    level: str,
    confirm_l0: bool = False,
) -> dict[str, Any]:
    lvl = (level or "").strip().upper()
    if lvl not in VALID_PRIVACY_LEVELS:
        raise ValueError(f"Unsupported privacy level '{level}'. Expected one of L0, L1, L2, L3.")

    now = datetime.now(timezone.utc).isoformat()
    l0_ts: Optional[str] = None
    if lvl == "L0":
        if not confirm_l0:
            raise ValueError(
                "Privacy level L0 exposes unredacted raw PII/secrets and requires explicit confirmation (confirmL0=true)."
            )
        l0_ts = now

    with conn:
        conn.execute(
            """
            INSERT INTO privacy_configs (case_id, level, l0_confirmed_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(case_id) DO UPDATE SET
                level = excluded.level,
                l0_confirmed_at = excluded.l0_confirmed_at,
                updated_at = excluded.updated_at
            """,
            (case_id, lvl, l0_ts, now),
        )
    return get_case_privacy_config(conn, case_id)


class PrivacyGateway:
    """
    Transforms forensic evidence text according to configured privacy level (L0-L3)
    using a case-consistent reversible encrypted token vault.
    """

    def __init__(self, level: str = DEFAULT_PRIVACY_LEVEL) -> None:
        lvl = (level or DEFAULT_PRIVACY_LEVEL).strip().upper()
        if lvl not in VALID_PRIVACY_LEVELS:
            raise ValueError(f"Invalid privacy level '{level}'.")
        self.level = lvl

    def pseudonymize_text(
        self,
        text: str,
        *,
        case_id: str,
        case_dir: Optional[Path] = None,
        known_users: Optional[list[str]] = None,
        known_hosts: Optional[list[str]] = None,
        vault: Optional[CasePrivacyVault] = None,
    ) -> tuple[str, dict[str, Any]]:
        """
        Pseudonymize `text` deterministically under `self.level`.
        Returns (transformed_text, telemetry_summary_without_raw_pii).
        """
        if self.level == "L0" or not text:
            return text, {"level": self.level, "redactionsApplied": 0, "categories": {}}

        active_vault = vault or CasePrivacyVault(case_id, case_dir=case_dir)
        spans = detect_pii_spans(
            text,
            level=self.level,
            known_users=known_users,
            known_hosts=known_hosts,
        )
        if not spans:
            return text, {"level": self.level, "redactionsApplied": 0, "categories": {}}

        parts: list[str] = []
        cursor = 0
        cat_counts: dict[str, int] = {}
        for sp in spans:
            parts.append(text[cursor : sp.start])
            token = active_vault.tokenize(sp.category, sp.value)
            parts.append(token)
            cursor = sp.end
            cat_counts[sp.category] = cat_counts.get(sp.category, 0) + 1
        parts.append(text[cursor:])

        return "".join(parts), {
            "level": self.level,
            "redactionsApplied": len(spans),
            "categories": cat_counts,
        }

    def reidentify_text(
        self,
        text: str,
        *,
        case_id: str,
        case_dir: Optional[Path] = None,
        authorized: bool = False,
        vault: Optional[CasePrivacyVault] = None,
    ) -> tuple[str, int]:
        if not authorized:
            raise PermissionError("Explicit authorization is required to re-identify pseudonymized tokens.")
        active_vault = vault or CasePrivacyVault(case_id, case_dir=case_dir)
        return active_vault.reidentify(text)
